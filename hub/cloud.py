"""クラウドストレージを rclone で Pi のフォルダとしてつなぐ(同じサービスの複数登録可)。

- 対応: Google ドライブ / OneDrive / Dropbox / Box / pCloud(ブラウザで許可)、
        MEGA / Filen(メール・パスワード)、Nextcloud / ownCloud / InfiniCLOUD / その他の WebDAV
- つないだフォルダ: Pi では /srv/mfs-cloud/<名前>、Jellyfin では /data/srv/mfs-cloud/<名前>
- 既定は読み書き可能。画面で読み取り専用に切り替えられる
- 起動時に自動でつなぐ(systemd: mfs-cloud@<名前>.service)

rclone.conf は項目ごとに書き換える(rclone がトークンを自動更新して書き戻すため、ファイル全体は作り直さない)。
"""
import base64
import configparser
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from core import load_config, run, save_config, sh

CONF_DIR = "/etc/multi-frost-server"
RCLONE_CONF = os.path.join(CONF_DIR, "rclone.conf")
MOUNT_ROOT = "/srv/mfs-cloud"
CACHE_DIR = "/var/cache/mfs-cloud"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")
_conf_lock = threading.Lock()

# ------------------------------------------------------------------ サービスの定義
PROVIDERS = {
    "gdrive":      {"label": "Google ドライブ", "type": "drive", "auth": "oauth", "oauth": "drive",
                    "opts": {"scope": "drive"}, "fields": ["gclient"]},
    "onedrive":    {"label": "OneDrive", "type": "onedrive", "auth": "oauth", "oauth": "onedrive"},
    "dropbox":     {"label": "Dropbox", "type": "dropbox", "auth": "oauth", "oauth": "dropbox"},
    "box":         {"label": "Box", "type": "box", "auth": "oauth", "oauth": "box",
                    "opts": {"box_sub_type": "user"}},
    "pcloud":      {"label": "pCloud", "type": "pcloud", "auth": "oauth", "oauth": "pcloud",
                    "fields": ["region"]},
    "mega":        {"label": "MEGA", "type": "mega", "auth": "password", "fields": ["user", "password", "twofa"],
                    "map": {"user": "user", "password": "pass", "twofa": "2fa"}},
    "filen":       {"label": "Filen", "type": "filen", "auth": "filen",
                    "fields": ["user", "password", "twofa", "api_key"]},
    "nextcloud":   {"label": "Nextcloud", "type": "webdav", "auth": "password", "opts": {"vendor": "nextcloud"},
                    "fields": ["url", "user", "password"], "map": {"url": "url", "user": "user", "password": "pass"}},
    "owncloud":    {"label": "ownCloud", "type": "webdav", "auth": "password", "opts": {"vendor": "owncloud"},
                    "fields": ["url", "user", "password"], "map": {"url": "url", "user": "user", "password": "pass"}},
    "infinicloud": {"label": "InfiniCLOUD", "type": "webdav", "auth": "password", "opts": {"vendor": "other"},
                    "fields": ["url", "user", "password"], "map": {"url": "url", "user": "user", "password": "pass"}},
    "smb":         {"label": "SMB(家の NAS・Windows の共有フォルダ)", "type": "smb", "auth": "password",
                    "fields": ["host", "share", "user", "password", "domain", "smb1"],
                    "map": {"host": "host", "user": "user", "password": "pass", "domain": "domain"}},
    "webdav":      {"label": "その他の WebDAV", "type": "webdav", "auth": "password", "opts": {"vendor": "other"},
                    "fields": ["url", "user", "password"], "map": {"url": "url", "user": "user", "password": "pass"}},
}
SECRET_KEYS = {"pass", "password", "api_key", "2fa"}   # rclone.conf に難読化して書く項目

UNIT_TEXT = """[Unit]
Description=Multi Frost Server cloud mount (%i)
After=network-online.target
Wants=network-online.target

[Service]
Type=notify
EnvironmentFile=/etc/multi-frost-server/cloud-%i.env
ExecStartPre=/usr/local/lib/multi-frost-server/cloud-prestart %i ${MFS_MOUNT}
ExecStart=/usr/bin/env rclone mount mfs-%i:${MFS_PATH} ${MFS_MOUNT} --config /etc/multi-frost-server/rclone.conf \\
  --allow-other --gid 33 --umask 0002 $MFS_RO --vfs-cache-mode full --vfs-cache-max-size ${MFS_CACHE}G --vfs-cache-max-age 168h \\
  --vfs-write-back 10s --dir-cache-time 1h --cache-dir /var/cache/mfs-cloud/%i --transfers 4 --checkers 8 \\
  --contimeout 15s --timeout 30s --low-level-retries 3 --log-level NOTICE
ExecStop=/bin/fusermount3 -uz ${MFS_MOUNT}
Restart=on-failure
RestartSec=30
TimeoutStopSec=120

[Install]
WantedBy=multi-user.target
"""


# ------------------------------------------------------------------ rclone の場所と難読化
def rclone_bin():
    for p in ("/usr/local/bin/rclone", "/usr/bin/rclone"):
        if os.path.exists(p):
            return p
    return "rclone"


def rclone_version():
    out = sh([rclone_bin(), "version"])
    m = re.search(r"rclone v?(\d+)\.(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def obscure(value):
    p = subprocess.run([rclone_bin(), "obscure", "-"], input=value, capture_output=True, text=True)
    if p.returncode != 0 or not p.stdout.strip():
        p = subprocess.run([rclone_bin(), "obscure", value], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("rclone が使えません。「設定 → キットの更新」で入れ直してください")
    return p.stdout.strip()


# ------------------------------------------------------------------ rclone.conf(項目ごとに更新)
def _read_conf():
    cp = configparser.RawConfigParser()
    cp.optionxform = str
    if os.path.exists(RCLONE_CONF):
        with open(RCLONE_CONF, encoding="utf-8") as f:
            cp.read_file(f)
    return cp


def _write_conf(cp):
    os.makedirs(CONF_DIR, exist_ok=True)
    buf = io.StringIO()
    cp.write(buf)
    tmp = RCLONE_CONF + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(buf.getvalue())
    os.chmod(tmp, 0o600)
    os.replace(tmp, RCLONE_CONF)


def set_section(name, values):
    with _conf_lock:
        cp = _read_conf()
        sec = f"mfs-{name}"
        if cp.has_section(sec):
            cp.remove_section(sec)
        cp.add_section(sec)
        for k, v in values.items():
            if v is not None and v != "":
                cp.set(sec, k, str(v))
        _write_conf(cp)


def get_section(name):
    cp = _read_conf()
    sec = f"mfs-{name}"
    return dict(cp.items(sec)) if cp.has_section(sec) else {}


def drop_section(name):
    with _conf_lock:
        cp = _read_conf()
        if cp.remove_section(f"mfs-{name}"):
            _write_conf(cp)


# ------------------------------------------------------------------ 登録の一覧
def entries(cfg=None):
    cfg = cfg or load_config()
    return cfg.setdefault("cloud", [])


def mount_path(e):
    return e.get("mount") or os.path.join(MOUNT_ROOT, e["name"])


def jellyfin_path(e):
    return "/data" + mount_path(e)   # /srv/... → /data/srv/...


def _run_limited(cmd, secs):
    """詰まったマウントでは stat なども返ってこない(D 状態)ので、待ちきれなければ放っておく。
    戻り値: 終了コード。時間切れは None。"""
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return 1
    try:
        return p.wait(secs)
    except subprocess.TimeoutExpired:
        try:
            p.kill()
        except OSError:
            pass
        threading.Thread(target=p.wait, daemon=True).start()   # 戻ってきたら片付ける
        return None


STUCK = {}   # 名前 → 続けて応答しなかった回数


def mounted(e):
    if STUCK.get(e["name"], 0) >= 1:
        return False
    return _run_limited(["mountpoint", "-q", mount_path(e)], 5) == 0


def _watch_once():
    threading.Thread(target=deliver_leftovers, daemon=True).start()
    for e in entries():
        unit = unit_name(e)
        if sh(["systemctl", "is-active", unit]) != "active":
            STUCK.pop(e["name"], None)
            continue
        path = mount_path(e)
        if _run_limited(["stat", "-c", "%i", path], 15) == 0:
            STUCK.pop(e["name"], None)
            continue
        n = STUCK[e["name"]] = STUCK.get(e["name"], 0) + 1
        if n < 2:
            continue
        # 2 回続けて応答なし → 外して(遅延アンマウント)つなぎ直す
        subprocess.run(["logger", "-t", "mfs-cloud", f"{e['name']}: mount not responding, remounting"],
                       capture_output=True)
        if e.get("smb1"):
            _run_limited(["umount", "-l", path], 20)
        else:
            _run_limited(["fusermount3", "-uz", path], 20)
        _run_limited(["systemctl", "restart", unit], 120)
        STUCK[e["name"]] = 0


def watch():
    """クラウドのマウントが詰まったら自動でつなぎ直す(1 分ごと)。"""
    def loop():
        time.sleep(120)
        while True:
            try:
                _watch_once()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(60)
    threading.Thread(target=loop, daemon=True).start()


def status():
    out = []
    for e in entries():
        p = PROVIDERS.get(e["provider"], {})
        out.append({"name": e["name"], "provider": e["provider"], "label": p.get("label", e["provider"]),
                    "auth": p.get("auth"), "readonly": e.get("readonly", False), "cache_gb": e.get("cache_gb", 10),
                    "mounted": mounted(e), "path": mount_path(e), "jellyfin": jellyfin_path(e),
                    "state": sh(["systemctl", "is-active", unit_name(e)]), "smb1": bool(e.get("smb1")),
                    "summary": e.get("summary", ""), "leftover": leftover_count(e["name"])})
    providers = [{"id": k, "label": v["label"], "auth": v["auth"], "fields": v.get("fields", [])}
                 for k, v in PROVIDERS.items()]
    return {"rclone": rclone_version() >= (1, 73), "rclone_version": ".".join(map(str, rclone_version())),
            "entries": out, "providers": providers, "oauth": oauth_state()}


# ------------------------------------------------------------------ ブラウザでの許可(OAuth)
# rclone authorize を Pi で動かし、許可後にブラウザが開こうとした(開けなかった)アドレスを
# 利用者に貼り付けてもらい、そのアドレスを Pi の中で rclone に渡す。
OAUTH = {}


def oauth_state():
    s = OAUTH.get("cur")
    if not s:
        return None
    return {"provider": s["provider"], "auth_url": s.get("auth_url"), "error": s.get("error"),
            "started": s["started"]}


GCLIENT_RE = re.compile(r"^[\w-]+\.apps\.googleusercontent\.com$")


def own_client(provider, client_id, client_secret):
    """自分で作った OAuth クライアント(rclone 共用のものが混んで rate_limit_exceeded になるとき用)。"""
    cid, sec = (client_id or "").strip(), (client_secret or "").strip()
    if not cid and not sec:
        return None
    if provider != "gdrive":
        return None
    if not GCLIENT_RE.match(cid) or not sec:
        raise RuntimeError("クライアント ID(…apps.googleusercontent.com)とクライアント シークレットを両方入れてください")
    return cid, sec


def oauth_start(provider, client_id="", client_secret=""):
    p = PROVIDERS.get(provider)
    if not p or p["auth"] != "oauth":
        raise RuntimeError("このサービスはブラウザでの許可を使いません")
    own = own_client(provider, client_id, client_secret)
    oauth_cancel()
    proc = subprocess.Popen([rclone_bin(), "authorize", p["oauth"], *(own or ()), "--auth-no-open-browser"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    s = {"provider": provider, "proc": proc, "lines": [], "started": time.time(), "own": own}
    OAUTH["cur"] = s

    def reader():
        for line in proc.stdout:
            s["lines"].append(line.rstrip("\n"))
    threading.Thread(target=reader, daemon=True).start()
    local = None
    for _ in range(100):
        m = re.search(r"(http://(?:127\.0\.0\.1|localhost):53682/auth\?state=[\w-]+)", "\n".join(s["lines"]))
        if m:
            local = m.group(1)
            break
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    if not local:
        oauth_cancel()
        raise RuntimeError("許可の準備ができませんでした: " + " / ".join(s["lines"][-3:]))

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    try:
        urllib.request.build_opener(NoRedirect).open(local, timeout=10)
        raise RuntimeError("許可のページを取得できませんでした")
    except urllib.error.HTTPError as e:
        auth_url = e.headers.get("Location")
    if not auth_url:
        oauth_cancel()
        raise RuntimeError("許可のページを取得できませんでした")
    s["auth_url"] = auth_url
    return {"auth_url": auth_url}


def oauth_cancel():
    s = OAUTH.pop("cur", None)
    if s and s["proc"].poll() is None:
        s["proc"].kill()


def _parse_token(text):
    """rclone authorize の出力からトークン(JSON 文字列)を取り出す。"""
    m = re.search(r"--->\s*(.+?)\s*<---", text, re.S)
    if not m:
        return None
    blob = m.group(1).strip()
    if blob.startswith("{"):
        return blob
    try:   # 新しい rclone は {"token": "..."} を base64 にしたものを出す
        data = json.loads(base64.b64decode(blob + "=" * (-len(blob) % 4)))
        tok = data.get("token")
        return tok if isinstance(tok, str) else json.dumps(tok)
    except (ValueError, json.JSONDecodeError):
        return None


def oauth_finish(pasted):
    """許可後にブラウザが開けなかったアドレス(http://127.0.0.1:53682/?code=…)を Pi の rclone に渡す。"""
    s = OAUTH.get("cur")
    if not s:
        raise RuntimeError("先に「許可を始める」を押してください")
    u = urllib.parse.urlparse(pasted.strip())
    q = urllib.parse.parse_qs(u.query)
    if "code" not in q:
        raise RuntimeError("貼り付けたアドレスに許可のコード(code=)がありません。許可した後のアドレスを丸ごと貼り付けてください")
    local = f"http://127.0.0.1:53682{u.path or '/'}?{u.query}"
    try:
        urllib.request.urlopen(local, timeout=30).read()
    except urllib.error.HTTPError:
        pass
    except urllib.error.URLError as e:
        raise RuntimeError(f"許可の受け取りに失敗しました({e.reason})。もう一度「許可を始める」からやり直してください")
    for _ in range(300):
        if s["proc"].poll() is not None:
            break
        time.sleep(0.1)
    text = "\n".join(s["lines"])
    token = _parse_token(text)
    OAUTH.pop("cur", None)
    if not token:
        raise RuntimeError("トークンを受け取れませんでした: " + " / ".join(s["lines"][-3:]))
    return token, q


# ------------------------------------------------------------------ Filen(メール・パスワードから API キーを取得)
FILEN_GATEWAY = "https://gateway.filen.io"


def _filen_post(path, body, api_key=None):
    h = {"Content-Type": "application/json"}
    if api_key:
        h["Authorization"] = "Bearer " + api_key
    req = urllib.request.Request(FILEN_GATEWAY + path, data=json.dumps(body).encode(), headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except json.JSONDecodeError:
            return {"status": False, "message": f"HTTP {e.code}"}


def filen_api_key(email, password, twofa=""):
    info = _filen_post("/v3/auth/info", {"email": email})
    if not info.get("status"):
        raise RuntimeError("Filen: " + str(info.get("message") or "アカウント情報を取得できません"))
    ver = int(info["data"].get("authVersion", 2))
    salt = info["data"].get("salt", "")
    if ver == 2:
        derived = hashlib.pbkdf2_hmac("sha512", password.encode(), salt.encode(), 200000, 64).hex()
    elif ver == 3:
        try:
            from argon2.low_level import Type, hash_secret_raw
        except ImportError as e:
            raise RuntimeError("Filen の新しい認証方式に必要な部品がありません。「キットの更新」で入れ直してください") from e
        derived = hash_secret_raw(password.encode(), bytes.fromhex(salt), time_cost=3, memory_cost=65536,
                                  parallelism=4, hash_len=64, type=Type.ID, version=19).hex()
    else:
        raise RuntimeError(f"Filen の認証方式 {ver} には対応していません。API キーを直接入れてください")
    login_pw = hashlib.sha512(derived[len(derived) // 2:].encode()).hexdigest()
    r = _filen_post("/v3/login", {"email": email, "password": login_pw,
                                  "twoFactorCode": twofa.strip() or "XXXXXX", "authVersion": ver})
    if not r.get("status") or not r.get("data", {}).get("apiKey"):
        msg = str(r.get("message") or r.get("code") or "ログインできません")
        if "2fa" in msg.lower() or "two" in msg.lower():
            msg += "(2段階認証のコードを入れてください)"
        raise RuntimeError("Filen: " + msg)
    return r["data"]["apiKey"]


# ------------------------------------------------------------------ つなぐ前の片付けと、取り残しの送り直し
# つながっていない間に、つなぎ先のフォルダ(Pi のディスク)へ書かれたものがあると、rclone はつなぐのを断る。
# → つなぐ前に脇(LEFTOVER)へよけてからつなぎ、つながったら見張りがクラウドへ送る(一度切れると戻れない、を防ぐ)
PRESTART = "/usr/local/lib/multi-frost-server/cloud-prestart"
LEFTOVER = "/var/lib/multi-frost-server/cloud-leftover"
PRESTART_TEXT = """#!/bin/sh
# Multi Frost Server: クラウド・NAS をつなぐ前の片付け(引数: 名前 つなぎ先)
m="$2"
umount -l "$m" 2>/dev/null          # 前に落ちて残った「つながっていないマウント」を外す
mountpoint -q "$m" && exit 0
mkdir -p "$m" || exit 1
if [ -n "$(ls -A "$m" 2>/dev/null)" ]; then
  d="/var/lib/multi-frost-server/cloud-leftover/$1/$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$d" && find "$m" -mindepth 1 -maxdepth 1 -exec mv -t "$d" {} +
  echo "つなぐ前のフォルダに、つながっていない間に書かれたものがあったので $d によけました(つながったらクラウドへ送ります)"
fi
exit 0
"""


def _ensure_prestart():
    try:
        with open(PRESTART, encoding="utf-8") as f:
            if f.read() == PRESTART_TEXT:
                return False
    except FileNotFoundError:
        pass
    os.makedirs(os.path.dirname(PRESTART), exist_ok=True)
    with open(PRESTART, "w", encoding="utf-8") as f:
        f.write(PRESTART_TEXT)
    os.chmod(PRESTART, 0o755)
    return True


def leftover_count(name):
    n = 0
    for _r, _d, files in os.walk(os.path.join(LEFTOVER, name)):
        n += len(files)
    return n


_LEFT_LOCK = threading.Lock()


def deliver_leftovers():
    """よけておいた取り残しを、つながったクラウドへ送る(同じ名前があれば上書きしない)。送れたら消す。"""
    if not os.path.isdir(LEFTOVER) or not _LEFT_LOCK.acquire(blocking=False):
        return
    try:
        for e in entries():
            base = os.path.join(LEFTOVER, e["name"])
            if not os.path.isdir(base) or e.get("readonly") or not mounted(e):
                continue
            for batch in sorted(os.listdir(base)):
                src = os.path.join(base, batch)
                r = subprocess.run(["cp", "-rn", "--", src + "/.", mount_path(e) + "/"], capture_output=True, text=True, timeout=6 * 3600)
                msg = f"{e['name']}: つながっていない間の取り残し({batch})を" + ("クラウドへ送りました" if r.returncode == 0 else "送れませんでした: " + r.stderr.strip()[-200:])
                subprocess.run(["logger", "-t", "mfs-cloud", msg], capture_output=True)
                if r.returncode != 0:
                    break
                shutil.rmtree(src, ignore_errors=True)
            try:
                os.rmdir(base)
            except OSError:
                pass
    except Exception:  # noqa: BLE001
        pass
    finally:
        _LEFT_LOCK.release()


# ------------------------------------------------------------------ 登録・変更・削除
def _ensure_unit():
    path = "/etc/systemd/system/mfs-cloud@.service"
    changed = _ensure_prestart()
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == UNIT_TEXT:
                return changed
    except FileNotFoundError:
        pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(UNIT_TEXT)
    subprocess.run(["systemctl", "daemon-reload"], capture_output=True)
    return True


# ------------------------------------------------------------------ 古い NAS(SMB1)
# rclone は SMB2/3 だけなので、SMB1 しか話せない NAS は OS の CIFS でつなぐ(家の中だけで使う前提)
CIFS_UNIT_TEXT = """[Unit]
Description=Multi Frost Server SMB1 mount (%i)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
EnvironmentFile=/etc/multi-frost-server/cifs-%i.env
ExecStartPre=/usr/local/lib/multi-frost-server/cloud-prestart %i ${MFS_MOUNT}
ExecStart=/bin/mount -t cifs ${MFS_SRC} ${MFS_MOUNT} -o ${MFS_OPTS}
ExecStop=/bin/umount -l ${MFS_MOUNT}
Restart=on-failure
RestartSec=60

[Install]
WantedBy=multi-user.target
"""


def unit_name(e):
    return f"mfs-cifs@{e['name']}" if e.get("smb1") else f"mfs-cloud@{e['name']}"


def _cifs_cred_path(name):
    return os.path.join(CONF_DIR, f"cifs-{name}.cred")


def _cifs_read_cred(name):
    d = {}
    try:
        with open(_cifs_cred_path(name), encoding="utf-8") as f:
            for line in f:
                k, _, v = line.rstrip("\n").partition("=")
                d[k] = v
    except FileNotFoundError:
        pass
    return d


def _cifs_setup(job, e, user, password, domain):
    if not shutil.which("mount.cifs"):
        job.write("SMB1 でつなぐための部品(cifs-utils)を入れています")
        run(["bash", "-c", "DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends cifs-utils"], job)
    os.makedirs(CONF_DIR, exist_ok=True)
    cred = _cifs_cred_path(e["name"])
    fd = os.open(cred, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"username={user}\npassword={password}\n" + (f"domain={domain}\n" if domain else ""))
    opts = ["vers=1.0", f"credentials={cred}", "uid=0", "gid=33", "file_mode=0664", "dir_mode=0775",
            "iocharset=utf8", "noserverino", "nounix", "ro" if e.get("readonly") else "rw"]
    with open(os.path.join(CONF_DIR, f"cifs-{e['name']}.env"), "w", encoding="utf-8") as f:
        f.write(f"MFS_SRC=//{e['host']}/{e['path']}\n")
        f.write(f"MFS_MOUNT={mount_path(e)}\n")
        f.write(f"MFS_OPTS={','.join(opts)}\n")
    path = "/etc/systemd/system/mfs-cifs@.service"
    _ensure_prestart()
    try:
        with open(path, encoding="utf-8") as f:
            same = f.read() == CIFS_UNIT_TEXT
    except FileNotFoundError:
        same = False
    if not same:
        with open(path, "w", encoding="utf-8") as f:
            f.write(CIFS_UNIT_TEXT)
        subprocess.run(["systemctl", "daemon-reload"], capture_output=True)


def _cifs_error(text):
    low = text.lower()
    if "error(13)" in low or "permission denied" in low:
        return "NAS へのログインに失敗しました。ユーザー名・パスワードを確認してください"
    if "error(2)" in low or "no such file" in low:
        return "共有フォルダが見つかりません。共有フォルダ名を確認してください"
    if "error(112)" in low or "host is down" in low or "error(113)" in low or "error(110)" in low:
        return "NAS につながりません。IP アドレスと、NAS の電源・ファイル共有の設定を確認してください"
    if "error(95)" in low or "not supported" in low or "error(22)" in low:
        return "この Pi の OS では SMB1 が使えないようです(カーネルで SMB1 が無効になっています)"
    return "つなげませんでした。上の記録を確認してください"


def _write_env(e):
    os.makedirs(CONF_DIR, exist_ok=True)
    with open(os.path.join(CONF_DIR, f"cloud-{e['name']}.env"), "w", encoding="utf-8") as f:
        f.write(f"MFS_MOUNT={mount_path(e)}\n")
        f.write(f"MFS_PATH={e.get('path', '')}\n")
        f.write(f"MFS_RO={'--read-only' if e.get('readonly') else ''}\n")
        f.write(f"MFS_CACHE={int(e.get('cache_gb') or 10)}\n")


def _test(job, name, path=""):
    rc, out = run([rclone_bin(), "lsd", f"mfs-{name}:{path}", "--config", RCLONE_CONF, "--max-depth", "1",
                   "--contimeout", "20s", "--timeout", "60s", "--low-level-retries", "2"], job, check=False)
    if rc != 0:
        low = out.lower()
        if "logon_failure" in low or "access_denied" in low:
            raise RuntimeError("NAS へのログインに失敗しました。ユーザー名・パスワードを確認してください")
        if "bad_network_name" in low or "directory not found" in low:
            raise RuntimeError("共有フォルダが見つかりません。共有フォルダ名を確認してください(空にすると、全部の共有フォルダが見えます)")
        if "connection refused" in low or "i/o timeout" in low or "no route" in low:
            raise RuntimeError("NAS につながりません。IP アドレスと、NAS の SMB(ファイル共有)が有効かを確認してください")
        if "401" in out or "unauthorized" in low or "invalid_grant" in low or "login" in low and "fail" in low:
            raise RuntimeError("認証に失敗しました。ID・パスワード(アプリパスワード)を確認してください")
        if "no such host" in low or "lookup" in low:
            raise RuntimeError("接続先が見つかりません。アドレスを確認してください")
        raise RuntimeError("接続できませんでした。上の記録を確認してください")


def _recreate_viewers(job):
    """Jellyfin / Nextcloud が新しいマウントを見られるよう、動いていれば作り直す(設定やデータは変わらない)。"""
    import modules
    cfg = load_config()
    for mid in ("media", "cloud"):
        if cfg["modules"].get(mid, {}).get("enabled") and os.path.exists(modules.env_path(mid)):
            modules.compose(job, mid, "up", "-d")


def _start(job, e):
    os.makedirs(mount_path(e), exist_ok=True)
    if e.get("smb1"):
        unit = unit_name(e)
        run(["systemctl", "enable", unit], job, check=False)
        rc, out = run(["systemctl", "restart", unit], job, check=False)
        if not mounted(e):
            _, log = run(["journalctl", "-u", unit, "-n", "15", "--no-pager"], job, check=False)
            raise RuntimeError(_cifs_error(out + "\n" + log))
        return
    _ensure_unit()
    _write_env(e)
    os.makedirs(os.path.join(CACHE_DIR, e["name"]), exist_ok=True)
    unit = f"mfs-cloud@{e['name']}"
    run(["systemctl", "enable", unit], job, check=False)
    run(["systemctl", "restart", unit], job)
    for _ in range(20):
        if mounted(e):
            break
        time.sleep(1)
    if not mounted(e):
        run(["journalctl", "-u", unit, "-n", "15", "--no-pager"], job, check=False)
        raise RuntimeError("つなげませんでした。上の記録を確認してください")


def add(job, data):
    provider = data.get("provider", "")
    p = PROVIDERS.get(provider)
    if not p:
        raise RuntimeError("サービスを選んでください")
    if rclone_version() < (1, 73):
        raise RuntimeError("rclone が古いため使えません。「設定 → キットの更新」で最新版に更新してください")
    name = (data.get("name") or "").strip().lower()
    if not NAME_RE.match(name):
        raise RuntimeError("名前は半角の英小文字・数字・ハイフンで付けてください(例: gdrive-family)")
    cfg = load_config()
    lst = entries(cfg)
    old = next((x for x in lst if x["name"] == name), None)
    if old and old["provider"] != provider:
        raise RuntimeError("その名前は別のサービスで使っています。別の名前にしてください")
    prev = get_section(name)
    values = {"type": p["type"], **p.get("opts", {})}
    summary = ""

    if p["auth"] == "oauth":
        if data.get("oauth_url"):
            own = (OAUTH.get("cur") or {}).get("own")
            job.write("許可の結果を受け取っています")
            token, q = oauth_finish(data["oauth_url"])
            values["token"] = token
            # 自分のクライアントで許可したトークンは、同じクライアントでないと更新できない
            if own:
                values["client_id"], values["client_secret"] = own
        elif prev.get("token"):
            values["token"] = prev["token"]
            if prev.get("client_id"):
                values["client_id"], values["client_secret"] = prev["client_id"], prev.get("client_secret", "")
        else:
            raise RuntimeError("先に「許可を始める」でサービスの許可を済ませてください")
        if provider == "onedrive":
            tok = json.loads(values["token"])
            req = urllib.request.Request("https://graph.microsoft.com/v1.0/me/drive",
                                         headers={"Authorization": "Bearer " + tok["access_token"]})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    d = json.loads(r.read())
                values["drive_id"], values["drive_type"] = d["id"], d.get("driveType", "personal")
                summary = d.get("owner", {}).get("user", {}).get("displayName", "")
            except Exception:  # noqa: BLE001
                if prev.get("drive_id"):
                    values["drive_id"], values["drive_type"] = prev["drive_id"], prev.get("drive_type", "personal")
                else:
                    raise RuntimeError("OneDrive のドライブ情報を取得できませんでした。もう一度許可からやり直してください")
        if provider == "pcloud":
            host = None
            if data.get("oauth_url"):
                host = (urllib.parse.parse_qs(urllib.parse.urlparse(data["oauth_url"]).query).get("hostname") or [None])[0]
            values["hostname"] = host or ("eapi.pcloud.com" if data.get("region") == "eu" else
                                          prev.get("hostname") or "api.pcloud.com")
    elif p["auth"] == "filen":
        email = (data.get("user") or "").strip()
        if not email:
            raise RuntimeError("メールアドレスを入れてください")
        pw = data.get("password") or ""
        api_key = (data.get("api_key") or "").strip()
        if not pw and not prev:
            raise RuntimeError("パスワードを入れてください")
        values["email"] = email
        values["password"] = obscure(pw) if pw else prev.get("password")
        if api_key:
            values["api_key"] = obscure(api_key)
        elif pw:
            job.write("Filen にログインして API キーを取得しています")
            values["api_key"] = obscure(filen_api_key(email, pw, data.get("twofa") or ""))
        else:
            values["api_key"] = prev.get("api_key")
        summary = email
    else:   # ID とパスワード
        fmap = p.get("map", {})
        for field, key in fmap.items():
            v = (data.get(field) or "").strip() if field != "password" else (data.get(field) or "")
            if field == "host" and v:
                v = re.sub(r"^(smb:|\\\\|//)+", "", v.replace("\\", "/")).strip("/").split("/")[0]
                if not re.fullmatch(r"[A-Za-z0-9.\-_:\[\]]+", v):
                    raise RuntimeError("NAS の IP アドレス(例: 192.168.1.20)か名前を入れてください")
            if field == "url" and v:
                if not v.startswith(("https://", "http://")):
                    raise RuntimeError("接続先は https:// から始まるアドレスを入れてください")
                if not v.endswith("/"):
                    v += "/"
            if key in SECRET_KEYS:
                v = obscure(v) if v else prev.get(key)
            if not v and key == "pass" and provider == "smb" and data.get("smb1") in (True, "true", "on", "1"):
                continue   # 古い NAS 用は、空ならこれまでのパスワードを使う(_add_smb1 で確かめる)
            if not v and key in ("url", "host", "user", "pass"):
                raise RuntimeError("接続先・ユーザー・パスワードを入れてください")
            if v:
                values[key] = v
        summary = data.get("user") or prev.get("user", "")

    e = {"name": name, "provider": provider,
         "readonly": bool(data.get("readonly", False)),
         "cache_gb": max(1, min(500, int(data.get("cache_gb") or 10))),
         "summary": summary or (old or {}).get("summary", "")}
    if old and old.get("mount"):
        e["mount"] = old["mount"]
    if provider == "smb":
        share = (data.get("share") or "").replace("\\", "/").strip().strip("/")
        if not share:   # \\192.168.1.20\video のように、アドレス欄に共有フォルダ名まで貼られた場合
            parts = re.sub(r"^(smb:|//)+", "", (data.get("host") or "").replace("\\", "/")).strip("/").split("/", 1)
            share = parts[1].strip("/") if len(parts) > 1 else ""
        if share and not re.fullmatch(r"[^\x00-\x1f:*?\"<>|]+", share):
            raise RuntimeError("共有フォルダ名に使えない文字があります")
        e["path"] = share
        e["summary"] = values.get("host", "") + ("/" + share if share else "")
        if data.get("smb1") in (True, "true", "on", "1"):
            return _add_smb1(job, cfg, lst, old, e, values, data)
    if old and old.get("smb1"):   # 古い NAS 用のつなぎ方から切り替えた
        _drop_cifs(job, old)
    set_section(name, values)
    job.write(f"接続テスト: {p['label']}")
    try:
        _test(job, name, e.get("path", ""))
    except RuntimeError:
        if prev:
            set_section(name, prev)   # 失敗したら元の設定に戻す
        else:
            drop_section(name)
        raise
    lst[:] = [x for x in lst if x["name"] != name] + [e]
    save_config(cfg)
    _start(job, e)
    job.write(f"つなぎました: {mount_path(e)}({'読み取り専用' if e['readonly'] else '読み書き可能'})")
    _recreate_viewers(job)
    job.write(f"Jellyfin では {jellyfin_path(e)} を指定します(Nextcloud には「{name}」というフォルダで自動で表示されます)")
    _nc_sync()


def _add_smb1(job, cfg, lst, old, e, values, data):
    if not e["path"]:
        raise RuntimeError("古い NAS(SMB1)でつなぐときは、共有フォルダ名を入れてください")
    prev = _cifs_read_cred(e["name"]) if old and old.get("smb1") else {}
    password = data.get("password") or prev.get("password", "")
    if not password:
        raise RuntimeError("パスワードを入れてください")
    if old and not old.get("smb1"):   # rclone でつないでいたものから切り替えた
        run(["systemctl", "disable", "--now", f"mfs-cloud@{e['name']}"], job, check=False)
        drop_section(e["name"])
    e["smb1"], e["host"] = True, values["host"]
    job.write("SMB1(古い NAS 用)でつなぎます。家の中の NAS だけに使ってください")
    _cifs_setup(job, e, values.get("user", ""), password, values.get("domain", ""))
    try:
        _start(job, e)
    except RuntimeError:
        if not (old and old.get("smb1")):
            _drop_cifs(job, e)
        raise
    lst[:] = [x for x in lst if x["name"] != e["name"]] + [e]
    save_config(cfg)
    job.write(f"つなぎました: {mount_path(e)}({'読み取り専用' if e['readonly'] else '読み書き可能'})")
    _recreate_viewers(job)
    job.write(f"Jellyfin では {jellyfin_path(e)} を指定します(Nextcloud には「{e['name']}」というフォルダで自動で表示されます)")
    _nc_sync()


def _drop_cifs(job, e):
    run(["systemctl", "disable", "--now", f"mfs-cifs@{e['name']}"], job, check=False)
    for f in (_cifs_cred_path(e["name"]), os.path.join(CONF_DIR, f"cifs-{e['name']}.env")):
        try:
            os.remove(f)
        except FileNotFoundError:
            pass


def set_mode(job, name, readonly):
    cfg = load_config()
    e = next((x for x in entries(cfg) if x["name"] == name), None)
    if not e:
        raise RuntimeError("見つかりません")
    e["readonly"] = bool(readonly)
    save_config(cfg)
    if e.get("smb1"):
        c = _cifs_read_cred(name)
        _cifs_setup(job, e, c.get("username", ""), c.get("password", ""), c.get("domain", ""))
    else:
        job.write("書き込み待ちのファイルを送ってから切り替えます")
    _start(job, e)
    job.write("読み取り専用にしました" if readonly else "読み書き可能にしました")
    _nc_sync()


def remove(job, name):
    cfg = load_config()
    lst = entries(cfg)
    e = next((x for x in lst if x["name"] == name), None)
    if e and e.get("smb1"):
        _drop_cifs(job, e)
    else:
        run(["systemctl", "disable", "--now", f"mfs-cloud@{name}"], job, check=False)
    drop_section(name)
    lst[:] = [x for x in lst if x["name"] != name]
    save_config(cfg)
    try:
        os.remove(os.path.join(CONF_DIR, f"cloud-{name}.env"))
    except FileNotFoundError:
        pass
    run(["rm", "-rf", os.path.join(CACHE_DIR, name)], job, check=False)
    if e:
        try:
            os.rmdir(mount_path(e))
        except OSError:
            pass
    job.write("外しました(クラウド上のファイルはそのままです)")
    _nc_sync()


MANAGED_ROOTS = (MOUNT_ROOT, "/srv/mfs-webdav")


def _nc_sync():
    """Nextcloud の外部ストレージにも反映する(Nextcloud が動いていれば)。"""
    try:
        import nccloud
        nccloud.sync_external_soon()
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ v0.2.11(外部 WebDAV)からの移行
def migrate():
    # つなぎ方(マウントの設定)が新しくなっていたら、つないでいるものを入れ直す
    if entries() and _ensure_unit():
        for e in entries():
            if not e.get("smb1"):
                subprocess.run(["systemctl", "try-restart", f"mfs-cloud@{e['name']}"], capture_output=True)
    cfg = load_config()
    old = cfg.get("webdav")
    if not old:
        return
    lst = entries(cfg)
    for w in old:
        if any(x["name"] == w["name"] for x in lst):
            continue
        lst.append({"name": w["name"], "provider": "infinicloud" if "teracloud" in w.get("url", "")
                    or "infini-cloud" in w.get("url", "") else "webdav",
                    "readonly": w.get("readonly", True), "cache_gb": w.get("cache_gb", 10),
                    "mount": f"/srv/mfs-webdav/{w['name']}", "summary": w.get("user", "")})
        subprocess.run(["systemctl", "disable", "--now", f"mfs-webdav@{w['name']}"], capture_output=True)
        e = lst[-1]
        _ensure_unit()
        _write_env(e)
        subprocess.run(["systemctl", "enable", "--now", f"mfs-cloud@{w['name']}"], capture_output=True)
    cfg.pop("webdav", None)
    save_config(cfg)
