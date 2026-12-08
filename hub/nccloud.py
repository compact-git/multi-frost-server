"""Nextcloud の補助: スマホアプリ用のアドレス・ログイン用 QR、IP が変わったときの trusted_domains の追加。"""
import base64
import json
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request

from core import load_config, module_cfg, sh

CONTAINER = "mfs-nextcloud"
PORT = 8081
_last = {"wanted": None}


def _ipv4s():
    return [a for a in sh("hostname -I").split() if ":" not in a]


def addresses(cfg=None):
    cfg = cfg or load_config()
    s = module_cfg(cfg, "cloud")["settings"]
    urls = [f"http://{ip}:{PORT}" for ip in _ipv4s()]
    urls.append(f"http://{sh('hostname')}.local:{PORT}")
    import modules
    pub = [s["public_host"].strip().removeprefix("https://").removeprefix("http://").rstrip("/")] if s.get("public_host") else []
    for h in reversed(list(dict.fromkeys(pub + modules.tunnel_host_list(cfg, "cloud")))):
        urls.insert(0, "https://" + h)
    return {"urls": urls, "user": s.get("admin_user", "")}


def running():
    r = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", CONTAINER], capture_output=True, text=True)
    return r.stdout.strip() == "true"


def occ(*args, env=None):
    cmd = ["docker", "exec", "-u", "www-data"]
    for k, v in (env or {}).items():
        cmd += ["-e", f"{k}={v}"]
    return subprocess.run([*cmd, CONTAINER, "php", "occ", *args], capture_output=True, text=True, timeout=120)


# ---------------------------------------------------------------- trusted_domains
def wanted_domains(cfg=None):
    cfg = cfg or load_config()
    s = module_cfg(cfg, "cloud")["settings"]
    host = (s.get("public_host") or "").strip().removeprefix("https://").removeprefix("http://").rstrip("/")
    import modules
    tunnel = modules.tunnel_host_list(cfg, "cloud")   # Cloudflare Tunnel カードで「Nextcloud」に向けた名前
    return [d for d in dict.fromkeys(["localhost", sh("hostname") + ".local", *_ipv4s(), host, *tunnel]) if d]


def sync_domains(force=False):
    """足りない名前・アドレスを trusted_domains に足す(古いものは消さない)。"""
    cfg = load_config()
    if not module_cfg(cfg, "cloud")["enabled"]:
        return None
    want = wanted_domains(cfg)
    if not force and _last["wanted"] == want:
        return None
    if not running():
        return None
    r = occ("config:system:get", "trusted_domains", "--output=json")
    if r.returncode != 0:
        return None      # まだ初期設定中など
    try:
        data = json.loads(r.stdout or "[]")
    except json.JSONDecodeError:
        return None
    items = data.items() if isinstance(data, dict) else enumerate(data or [])
    cur = {int(k): v for k, v in items if str(k).isdigit()}
    nxt = max(cur, default=-1) + 1        # 番号が飛んでいても、既存の項目を上書きしない
    added = []
    for d in want:
        if d not in cur.values():
            if occ("config:system:set", "trusted_domains", str(nxt), f"--value={d}").returncode == 0:
                cur[nxt] = d
                nxt += 1
                added.append(d)
    _last["wanted"] = want
    return added


# ---------------------------------------------------------------- 外部ストレージ(クラウドストレージを Nextcloud に表示)
_ext_lock = threading.Lock()


def wanted_external(cfg=None):
    """「保存先 → クラウドストレージ」でつないだものを、Nextcloud の外部ストレージとして見せる一覧。"""
    cfg = cfg or load_config()
    s = module_cfg(cfg, "cloud")["settings"]
    if s.get("show_clouds") is False:
        return {}
    import cloud
    return {cloud.mount_path(e): {"name": e["name"], "readonly": bool(e.get("readonly"))} for e in cloud.entries(cfg)}


def sync_external(force=False):
    """外部ストレージのアプリを有効にし、キットが管理する分(/srv/mfs-cloud/…)を足したり消したりする。
    利用者が Nextcloud の画面で自分で足した外部ストレージには触らない。"""
    cfg = load_config()
    if not module_cfg(cfg, "cloud")["enabled"]:
        return None
    want = wanted_external(cfg)
    key = json.dumps(want, sort_keys=True)
    if not force and _last.get("ext") == key:
        return None
    if not running():
        return None
    import cloud
    with _ext_lock:
        if want and occ("app:enable", "files_external").returncode != 0:
            return None      # まだ初期設定中など
        r = occ("files_external:list", "--output=json")
        if r.returncode != 0:
            if not want:
                _last["ext"] = key
            return None
        try:
            mounts = json.loads(r.stdout or "[]")
        except json.JSONDecodeError:
            return None
        admin = module_cfg(cfg, "cloud")["settings"].get("admin_user", "")
        have = {}
        for m in mounts:
            d = ((m.get("configuration") or {}).get("datadir") or "").rstrip("/")
            if m.get("storage", "").endswith("Local") and any(d.startswith(r + "/") for r in cloud.MANAGED_ROOTS):
                have[d] = m
        changes = []
        for d, m in have.items():
            if d not in want:
                occ("files_external:delete", "--yes", str(m["mount_id"]))
                changes.append("-" + d)
        for d, w in want.items():
            m = have.get(d)
            if not m:
                r = occ("files_external:create", "/" + w["name"], "local", "null::null", "-c", f"datadir={d}")
                mid = re.search(r"(\d+)\s*$", (r.stdout or "").strip())
                if r.returncode != 0 or not mid:
                    continue
                mid = mid.group(1)
                if admin:
                    occ("files_external:applicable", "--add-user", admin, mid)
                changes.append("+" + d)
            else:
                mid = str(m["mount_id"])
                if bool((m.get("options") or {}).get("readonly")) == w["readonly"]:
                    continue
            occ("files_external:option", mid, "readonly", "true" if w["readonly"] else "false")
        _last["ext"] = key
        return changes


def sync_external_soon():
    threading.Thread(target=lambda: sync_external(force=True), daemon=True).start()


def start():
    def loop():
        time.sleep(60)   # 起動直後は Docker の立ち上がりを待つ
        while True:
            for fn in (sync_domains, sync_external):
                try:
                    fn()
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(120)
    threading.Thread(target=loop, daemon=True).start()


# ---------------------------------------------------------------- スマホ用のログイン QR
def _check_login(user, password):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/remote.php/dav/files/{urllib.request.quote(user)}/",
                                 method="PROPFIND", headers={"Depth": "0", "Host": "localhost"})
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode())
    try:
        urllib.request.urlopen(req, timeout=20)
        return True
    except urllib.error.HTTPError as e:
        return e.code not in (401, 403)
    except OSError:
        raise RuntimeError("Nextcloud に接続できません。起動しているか確認してください")


def app_login(user, password, server):
    cfg = load_config()
    s = module_cfg(cfg, "cloud")["settings"]
    user = (user or "").strip()
    if not user:
        raise RuntimeError("Nextcloud のユーザー名を入れてください")
    if not password and user == s.get("admin_user"):
        password = s.get("admin_password", "")
    if not password:
        raise RuntimeError("そのユーザーのパスワードを入れてください")
    if server not in addresses(cfg)["urls"]:
        raise RuntimeError("アドレスが正しくありません")
    if not running():
        raise RuntimeError("Nextcloud が動いていません")
    if not _check_login(user, password):
        raise RuntimeError("ユーザー名かパスワードが違います")
    env = {"NC_PASS": password}
    r = occ("user:auth-tokens:add", "--password-from-env", "--name=Multi Frost Server (mobile)", user, env=env)
    if r.returncode != 0:
        r = occ("user:auth-tokens:add", "--password-from-env", user, env=env)
    if r.returncode != 0:
        raise RuntimeError("アプリ用パスワードを作れませんでした: " + (r.stderr or r.stdout).strip()[-300:])
    lines = [x.strip() for x in r.stdout.splitlines() if x.strip()]
    token = lines[-1] if lines else ""
    if not token or " " in token:
        raise RuntimeError("アプリ用パスワードを読み取れませんでした: " + r.stdout.strip()[-200:])
    return {"user": user, "server": server, "token": token,
            "login": f"nc://login/user:{user}&password:{token}&server:{server}"}
