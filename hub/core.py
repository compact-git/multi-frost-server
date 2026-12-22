"""Multi Frost Server — 共通部品(設定・認証・ジョブ・システム情報)。標準ライブラリのみ。"""
import hashlib
import hmac
import json
import re
import os
import secrets
import shutil
import subprocess
import threading
import time
import uuid

KIT_DIR = os.environ.get("MFS_KIT_DIR", "/opt/multi-frost-server")
STATE_DIR = os.environ.get("MFS_STATE_DIR", "/var/lib/multi-frost-server")
# キットの記録(openmediavault の WriteCache で /var/log がメモリ上になっても消えない場所)
LOG_DIR = os.path.join(STATE_DIR, "logs")
CONFIG_PATH = os.path.join(STATE_DIR, "config.json")
DEFAULT_DATA_ROOT = "/srv/multi-frost-server"

_lock = threading.RLock()


# ---------------------------------------------------------------- versions
def read_versions():
    path = os.path.join(KIT_DIR, "versions.lock")
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    except FileNotFoundError:
        pass
    return out


VERSIONS = read_versions()


# ---------------------------------------------------------------- キットの種類(エディション)
# 1 つのリポジトリから、Multi と単独キット(IRL・MC・Patrol)を出し分ける。種類と置き場所は install.sh が
# 状態フォルダに書く(2 回目以降の更新でも同じ種類を保つ)。置き場所・名前・コンテナ名は Multi と同じなので、
# Pi の単独キットの上で install.sh --edition multi をすれば、設定とデータを残したまま Multi になる。
EDITIONS = {
    "multi":  {"name": "Multi Frost Server",  "brand": ("Multi Frost", "Server"), "modules": None},
    "irl":    {"name": "IRL Frost Server",    "brand": ("IRL Frost", "Server"),   "modules": ["irl"]},
    "mc":     {"name": "MC Frost Server",     "brand": ("MC Frost", "Server"),    "modules": ["minecraft"]},
    "patrol": {"name": "Patrol Frost Server", "brand": ("Patrol Frost", "Server"), "modules": ["patrol"]},
}
EDITION_FILE = os.path.join(STATE_DIR, "edition")
PLATFORM_FILE = os.path.join(STATE_DIR, "platform")


def _read_word(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def edition():
    e = os.environ.get("MFS_EDITION") or _read_word(EDITION_FILE)
    return e if e in EDITIONS else "multi"


def is_pi_hw():
    try:
        with open("/proc/device-tree/model", encoding="utf-8", errors="ignore") as f:
            return "raspberry pi" in f.read().lower()
    except OSError:
        return False


def platform():
    """pi(Raspberry Pi OS、SD 準備ツールから)か linux(Ubuntu / Debian のパソコン・サーバー、一行コマンドから)。"""
    p = os.environ.get("MFS_PLATFORM") or _read_word(PLATFORM_FILE)
    if p in ("pi", "linux"):
        return p
    return "pi" if is_pi_hw() else "linux"


def kit_name():
    return EDITIONS[edition()]["name"]


def edition_modules():
    """この種類で出すカード(None は全部)。"""
    return EDITIONS[edition()]["modules"]


# ---------------------------------------------------------------- config
DEFAULT_CONFIG = {
    "admin": None,              # {"salt":..., "hash":...}
    "lang": "auto",
    "data_root": DEFAULT_DATA_ROOT,
    "modules": {},              # id -> {"enabled": bool, "settings": {...}}
    "secret": None,
}


def load_config():
    with _lock:
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                cfg = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            cfg = {}
        merged = json.loads(json.dumps(DEFAULT_CONFIG))
        merged.update(cfg)
        if not merged.get("secret"):
            merged["secret"] = secrets.token_hex(32)
            save_config(merged)
        return merged


def save_config(cfg):
    with _lock:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, CONFIG_PATH)


def module_cfg(cfg, mid):
    m = cfg["modules"].setdefault(mid, {})
    m.setdefault("enabled", False)
    m.setdefault("settings", {})
    return m


# 保存先を機能ごとに選べるもの(機能 ID → 保存先の中のフォルダ名)
STORAGE_MODULES = {"tv": "tv", "cloud": "cloud", "immich": "immich", "radio": "radio", "media": "media", "game": "game", "minecraft": "minecraft", "assistant": "assistant"}


def data_root(cfg=None, mid=None):
    """保存先。機能ごとの指定があればそれ、なければ共通の保存先。"""
    cfg = cfg or load_config()
    if mid:
        own = ((cfg.get("modules") or {}).get(mid) or {}).get("settings", {}).get("data_root")
        if own:
            return own
    return cfg.get("data_root") or DEFAULT_DATA_ROOT


# ---------------------------------------------------------------- auth
def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
    return {"salt": salt, "hash": h.hex()}


def check_password(pw, rec):
    if not rec:
        return False
    h = hash_password(pw, rec["salt"])["hash"]
    return hmac.compare_digest(h, rec["hash"])


class Sessions:
    TTL = 60 * 60 * 24 * 14

    def __init__(self):
        self._s = {}
        self._fails = {}

    def create(self):
        tok = secrets.token_urlsafe(32)
        self._s[tok] = time.time() + self.TTL
        return tok

    def valid(self, tok):
        exp = self._s.get(tok or "")
        if not exp:
            return False
        if exp < time.time():
            self._s.pop(tok, None)
            return False
        return True

    def drop(self, tok):
        self._s.pop(tok or "", None)

    # 簡易ブルートフォース対策(IPごとに 10 回失敗で 5 分待ち)
    def blocked(self, ip):
        n, until = self._fails.get(ip, (0, 0))
        return until > time.time()

    def fail(self, ip):
        n, until = self._fails.get(ip, (0, 0))
        n += 1
        self._fails[ip] = (n, time.time() + 300 if n >= 10 else 0)

    def ok(self, ip):
        self._fails.pop(ip, None)


SESSIONS = Sessions()


# ---------------------------------------------------------------- jobs
class Job:
    def __init__(self, title):
        self.id = uuid.uuid4().hex[:12]
        self.title = title
        self.log = []
        self.state = "running"   # running / done / error
        self.started = time.time()

    def write(self, line):
        line = str(line).rstrip()
        if line:
            self.log.append(line)
            if len(self.log) > 2000:
                self.log = self.log[-2000:]

    def as_dict(self):
        return {"id": self.id, "title": self.title, "state": self.state,
                "log": self.log[-400:], "started": self.started}


JOBS = {}


def start_job(title, fn, *args):
    job = Job(title)
    JOBS[job.id] = job

    def run():
        try:
            fn(job, *args)
            job.state = "done"
        except Exception as e:  # noqa: BLE001
            job.write(f"ERROR: {e}")
            job.state = "error"
    threading.Thread(target=run, daemon=True).start()
    # 古いジョブを掃除
    for jid in [k for k, v in JOBS.items() if v.state != "running" and time.time() - v.started > 86400]:
        JOBS.pop(jid, None)
    return job


def run(cmd, job=None, check=True, env=None, cwd=None, timeout=None):
    """コマンドを実行し、出力をジョブログへ流す。"""
    if job:
        job.write("$ " + (cmd if isinstance(cmd, str) else " ".join(cmd)))
    p = subprocess.Popen(cmd, shell=isinstance(cmd, str), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, env=env, cwd=cwd)
    out = []
    start = time.time()
    for line in p.stdout:
        out.append(line)
        if job:
            job.write(line)
        if timeout and time.time() - start > timeout:
            p.kill()
            break
    rc = p.wait()
    if check and rc != 0:
        raise RuntimeError(f"command failed ({rc})")
    return rc, "".join(out)


def sh(cmd, default=""):
    try:
        return subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception:  # noqa: BLE001
        return default


# ---------------------------------------------------------------- system
def pi_model():
    try:
        with open("/proc/device-tree/model", encoding="utf-8", errors="ignore") as f:
            return f.read().strip("\x00\n ")
    except FileNotFoundError:
        pass
    # Pi 以外(Linux 版):機種名(DMI)と CPU の種類
    name = (_read_word("/sys/devices/virtual/dmi/id/product_name") or "").strip()
    if name.lower() in ("", "to be filled by o.e.m.", "system product name", "default string"):
        name = ""
    arch = sh("uname -m")
    return f"{name} ({arch})" if name else arch


def is_pi5():
    return "Raspberry Pi 5" in pi_model() or "Compute Module 5" in pi_model()


def system_status():
    st = {"model": pi_model(), "hostname": sh("hostname"), "kit": VERSIONS.get("KIT_VERSION", "?"),
          "edition": edition(), "platform": platform(), "kit_name": kit_name()}
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            st["temp"] = round(int(f.read()) / 1000, 1)
    except (FileNotFoundError, ValueError):
        st["temp"] = None
    try:
        st["load"] = os.getloadavg()[0]
    except OSError:
        st["load"] = None
    mem = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                mem[k] = int(v.split()[0])
        st["mem_total"] = mem.get("MemTotal", 0) * 1024
        st["mem_used"] = (mem.get("MemTotal", 0) - mem.get("MemAvailable", 0)) * 1024
    except FileNotFoundError:
        pass
    root = data_root()
    probe = root if os.path.exists(root) else "/"
    du = shutil.disk_usage(probe)
    st["disk_path"] = probe
    st["disk_total"], st["disk_used"] = du.total, du.used
    th = sh("vcgencmd get_throttled") if platform() == "pi" else ""
    st["throttled"] = th.split("=")[-1] if "=" in th else None
    st["ips"] = sh("hostname -I").split()
    root_src = sh("findmnt -no SOURCE /")
    st["boot_sd"] = "mmcblk" in root_src and platform() == "pi"
    return st


def list_disks():
    raw = sh(["lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,TYPE,MOUNTPOINT,FSTYPE,LABEL,UUID,MODEL"])
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    out = []

    def walk(devs, model=""):
        for d in devs:
            m = d.get("model") or model
            if d.get("type") == "part" or (d.get("type") == "disk" and d.get("fstype")):
                out.append({"path": d.get("path"), "size": d.get("size"), "fstype": d.get("fstype"),
                            "label": d.get("label"), "uuid": d.get("uuid"),
                            "mount": d.get("mountpoint"), "model": m})
            walk(d.get("children") or [], m)
    walk(data.get("blockdevices", []))
    root_src = sh("findmnt -no SOURCE /")
    for d in out:
        d["system"] = bool(d["mount"] in ("/", "/boot", "/boot/firmware") or d["path"] == root_src)
        # 起動用の領域(bootfs)とスワップは、保存先の画面には出さない
        d["hidden"] = bool(d["mount"] in ("/boot", "/boot/firmware") or (d.get("label") or "").lower() == "bootfs"
                           or d.get("fstype") == "swap" or d["mount"] == "[SWAP]" or (d["path"] or "").startswith("/dev/zram"))
    return out


def mount_disk(job, path, uuid_, fstype, label):
    """既存のパーティションを /srv/mfs-<名前> に自動マウント(フォーマットはしない)。"""
    if fstype not in ("ext4", "xfs", "btrfs", "exfat", "ntfs", "vfat"):
        raise RuntimeError(f"未対応のファイルシステム: {fstype}")
    name = "".join(c for c in (label or uuid_[:8]) if c.isalnum() or c in "-_") or uuid_[:8]
    mp = f"/srv/mfs-{name}"
    os.makedirs(mp, exist_ok=True)
    opts = "defaults,nofail,x-systemd.device-timeout=10s"
    if fstype in ("exfat", "vfat", "ntfs"):
        opts += ",uid=1000,gid=100,umask=002"
    fs = "ntfs3" if fstype == "ntfs" else fstype
    line = f"UUID={uuid_} {mp} {fs} {opts} 0 2  # multi-frost-server\n"
    with open("/etc/fstab", encoding="utf-8") as f:
        if f"UUID={uuid_} " in f.read():
            job.write("fstab に登録済みです")
        else:
            with open("/etc/fstab", "a", encoding="utf-8") as fa:
                fa.write(line)
            job.write("fstab に追加: " + line.strip())
    run("systemctl daemon-reload", job, check=False)
    run(["mount", mp], job)
    return mp


# ---------------------------------------------------------------- キットの更新
def _vkey(tag):
    import re as _re
    return tuple(int(x) for x in _re.findall(r"\d+", tag)[:3]) or (0,)


def latest_tag():
    import urllib.request
    repo = VERSIONS.get("KIT_REPO", "compact-git/multi-frost-server")
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/tags?per_page=100",
                                 headers={"User-Agent": "MultiFrostServer", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        tags = [t["name"] for t in json.loads(r.read()) if re.fullmatch(r"v?\d+\.\d+\.\d+", t["name"])]
    return max(tags, key=_vkey) if tags else None


# 単独キットの「新しい版があります」に添える、そのキットに関係する変更かどうかの判定(変わったファイルで見る)
COMMON_PATHS = ["install.sh", "systemd/", "hub/app.py", "hub/core.py", "hub/modules.py", "hub/health.py",
                "hub/storage.py", "hub/term.py", "hub/boost.py", "hub/uninstall.py", "hub/static/app.js",
                "hub/static/index.html", "hub/static/style.css", "hub/static/theme.js", "hub/static/i18n.js",
                "hub/static/term/", "tools/mfs-health"]
PI_PATHS = ["hub/netcfg.py", "hub/netlink.py", "hub/wifi.py", "hub/vpn.py", "hub/migrate.py",
            "tools/mfs-wifi-guard", "tools/mfs-docker-vpn"]
EDITION_PATHS = {
    "irl": ["hub/irl.py", "modules/irl/", "hub/static/cards2.js", "hub/static/howto.js"],
    "mc": ["hub/minecraft.py", "hub/mcpregen.py", "hub/ddns.py", "modules/minecraft/", "hub/static/howto.js"],
    "patrol": ["hub/patrol.py", "hub/static/cards2.js", "hub/static/howto.js"],
}


def affects(files, ed=None, plat=None):
    """files: [{"filename", "patch"}](GitHub の compare)。この種類に関係する変更があれば True。"""
    ed = ed or edition()
    plat = plat or platform()
    if ed == "multi":
        return True
    paths = COMMON_PATHS + EDITION_PATHS.get(ed, []) + (PI_PATHS if plat == "pi" else [])
    for f in files:
        name = f.get("filename", "")
        if name == "versions.lock":   # 版の番号(KIT_VERSION)だけの変更は数えない
            changed = [ln for ln in (f.get("patch") or "").splitlines()
                       if ln[:1] in "+-" and not ln.startswith(("+++", "---")) and "KIT_VERSION=" not in ln]
            if changed:
                return True
            continue
        if any(name == p or (p.endswith("/") and name.startswith(p)) for p in paths):
            return True
    return False


def latest_affects(cur, latest):
    """cur → latest で、このキットに関係する変更があるか(調べられなければ None)。"""
    import urllib.request
    repo = VERSIONS.get("KIT_REPO", "compact-git/multi-frost-server")
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{repo}/compare/{cur}...{latest}",
                                     headers={"User-Agent": "MultiFrostServer", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            files = json.loads(r.read()).get("files") or []
    except Exception:  # noqa: BLE001
        return None
    return affects(files)


def start_update(tag):
    """管理画面とは別のプロセスで更新する(更新の最後に管理画面が再起動するため)。"""
    import re as _re
    if not _re.fullmatch(r"v?\d+\.\d+\.\d+", tag or ""):
        raise ValueError("bad tag")
    repo = VERSIONS.get("KIT_REPO", "compact-git/multi-frost-server")
    script = (f"curl -fsSL https://raw.githubusercontent.com/{repo}/{tag}/install.sh -o /root/mfs-install.sh "
              f"&& bash /root/mfs-install.sh --tag {tag}")
    os.makedirs(LOG_DIR, exist_ok=True)
    subprocess.Popen(["systemd-run", "--unit", f"mfs-update-{int(time.time())}", "--collect",
                      "bash", "-c", script + f" >> {LOG_DIR}/update.log 2>&1"])


# ---------------------------------------------------------------- SSH(openmediavault 対策)
def ensure_ssh_group(job=None):
    """openmediavault は SSH を「_ssh」グループの人だけに絞る。導入スクリプトが足すのは
    pi と sudo で実行した人だけなので、Imager で作った一般ユーザー(UID 1000〜59999)を足して元に戻す。"""
    import grp
    import pwd
    try:
        members = set(grp.getgrnam("_ssh").gr_mem)
    except KeyError:
        return []  # OMV 未導入
    added = []
    for u in pwd.getpwall():
        if 1000 <= u.pw_uid < 60000 and u.pw_shell.endswith(("bash", "sh", "zsh")) and u.pw_name not in members:
            if subprocess.run(["usermod", "-a", "-G", "_ssh", u.pw_name], capture_output=True).returncode == 0:
                added.append(u.pw_name)
    if added and job:
        job.write("SSH でログインできるよう _ssh グループに追加: " + ", ".join(added))
    return added


# ---------------------------------------------------------------- コンテナ用の DNS
CONTAINER_RESOLV = os.path.join(STATE_DIR, "resolv.conf")


def _nameservers(text):
    return re.findall(r"^\s*nameserver\s+(\S+)", text or "", re.M)


def _dns_answers(server, timeout=1.5):
    """DNS サーバーに問い合わせて、答えが返るか(IPv4 だけ確かめる。IPv6 は入れたまま)。"""
    import random
    import socket
    import struct
    if ":" in server:
        return True
    qid = random.randint(0, 0xFFFF)
    q = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0) + b"\x05radio\x02jp\x00" + struct.pack(">HH", 1, 1)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
            so.settimeout(timeout)
            so.sendto(q, (server, 53))
            r = so.recv(1500)
        return len(r) >= 12 and struct.unpack(">H", r[:2])[0] == qid and (r[3] & 0x0F) in (0, 3)
    except OSError:
        return False


def write_container_resolv():
    """ホストのネットワークで動くコンテナ(cloudflared・Pi-hole・Jellyfin など)用の DNS の一覧を作る。
    systemd-resolved が「予備の DNS」だけで動いていると、コンテナに渡る一覧が空になり、
    コンテナが [::1]:53 に問い合わせて失敗するため、実際に使える DNS を必ず書いておく。"""
    servers = []
    for src in ("/run/systemd/resolve/resolv.conf", "/run/NetworkManager/no-stub-resolv.conf", "/etc/resolv.conf"):
        try:
            with open(src, encoding="utf-8") as f:
                servers += _nameservers(f.read())
        except OSError:
            pass
    servers += sh("nmcli -t -g IP4.DNS device show").replace("|", "\n").split()
    gw = re.search(r"default via (\S+)", sh("ip -4 route show default"))
    if gw:
        servers.append(gw.group(1))
    backup = ["1.1.1.1", "8.8.8.8"]
    cand = []
    for x in servers + backup:
        x = x.strip()
        if not x or x in cand or x.startswith("127.") or x in ("::1", "0.0.0.0") or not re.fullmatch(r"[0-9a-fA-F.:]+", x):
            continue
        cand.append(x)
    # 家の DNS(ルーター・Pi-hole など)を先に、予備を後ろに。実際に答えるものだけを入れる
    # (答えない DNS が先にあると、コンテナの名前解決が毎回待たされる。例: DNS を中継しない設定のルーター)
    home = [x for x in cand if x not in backup]
    good = [x for x in home if _dns_answers(x)] + [x for x in backup if _dns_answers(x)]
    if not good:
        good = home + backup      # どれも答えないとき(ネットワークが切れている)は、全部入れておく
    body = "# Multi Frost Server が作るコンテナ用の DNS(自動で書き直します)\n" + "".join(f"nameserver {x}\n" for x in good[:3]) \
        + "options timeout:2 attempts:2\n"
    os.makedirs(STATE_DIR, exist_ok=True)
    try:
        with open(CONTAINER_RESOLV, encoding="utf-8") as f:
            if f.read() == body:
                return CONTAINER_RESOLV
    except OSError:
        pass
    # コンテナに差し込んだファイルは、置き換えると中から見えなくなるため、同じファイルに上書きする
    with open(CONTAINER_RESOLV, "a+", encoding="utf-8") as f:
        f.seek(0)
        f.truncate()
        f.write(body)
    os.chmod(CONTAINER_RESOLV, 0o644)
    return CONTAINER_RESOLV


def is_physical(dev):
    """実物の部品があるネットワークのアダプターか。Docker の veth・docker0・br-*・VPN の tap などは device を持たない。
    (NetworkManager は Docker の veth も「有線(802-3-ethernet)」の接続として出すので、これで外す)"""
    return bool(dev) and os.path.exists(f"/sys/class/net/{dev}/device")
