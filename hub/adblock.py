"""広告ブロック(Pi-hole v6)。

- リストは Pi-hole の gravity.db に直接登録し(このキットが入れた分は comment='mfs')、pihole -g で反映する
- 統計・一時停止は Pi-hole の API(/api/auth で得たセッション)を使う
"""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

from core import STATE_DIR, load_config, module_cfg, run, sh

CONTAINER = "mfs-pihole"
API = "http://127.0.0.1:8053/api"
# Firebog の3つの組み合わせ(多いほど強く止めるが、見たいページまで止まることが増える)
FIREBOG = {
    "tick": "https://v.firebog.net/hosts/lists.php?type=tick",        # おすすめ(約30件)。誤ブロックが少ない
    "nocross": "https://v.firebog.net/hosts/lists.php?type=nocross",  # 標準(約45件)。たまに許可の手直しが要る
    "all": "https://v.firebog.net/hosts/lists.php?type=all",          # すべて(約55件)。強力。こまめな手直しが要る
}
FIREBOG_NAMES = {"tick": "おすすめ(Ticked)", "nocross": "標準(Non-crossed)", "all": "すべて(All)"}


def firebog_level(s):
    v = s.get("firebog", "tick")
    if v is True or v in ("true", "on", None, ""):
        return "tick"       # 以前の「使う / 使わない」の設定から
    if v is False or v in ("false", "off", "none"):
        return "off"
    return v if v in FIREBOG else "tick"
UPSTREAMS = {
    "google": "8.8.8.8;8.8.4.4",
    "cloudflare": "1.1.1.1;1.0.0.1",
    "quad9": "9.9.9.9;149.112.112.112",
}
_sid = {"sid": None, "t": 0}


def settings():
    return module_cfg(load_config(), "adblock")["settings"]


def upstreams(s=None):
    s = s or settings()
    key = s.get("upstream") or "google"
    if key == "custom":
        custom = ";".join(x.strip() for x in (s.get("upstream_custom") or "").replace(",", ";").split(";") if x.strip())
        return custom or UPSTREAMS["google"]
    return UPSTREAMS.get(key, UPSTREAMS["google"])


def port53_users():
    out = sh(["ss", "-lnupH", "sport = :53"]) + "\n" + sh(["ss", "-lntpH", "sport = :53"])
    users = set()
    for line in out.splitlines():
        if "users:((" in line:
            users.add(line.split('users:(("', 1)[1].split('"', 1)[0])
    return sorted(users - {"pihole-FTL"})


RESOLVED_CONF = "/etc/systemd/resolved.conf.d/multi-frost-server-pihole.conf"
# Pi 自身の名前解決は、Pi-hole を先に・予備に 1.1.1.1(ルーターだけに頼らない)。
# ルーターの DNS には、拡張付きの問い合わせ(EDNS)に FORMERR を返す機種があり(例: YAMAHA RTX1210)、
# rclone など Go のプログラムがそこで止まって名前を引けなくなるため
RESOLVED_TEXT = ("# Multi Frost Server: 広告ブロック(Pi-hole)が 53 番を使うため\n[Resolve]\nDNSStubListener=no\n"
                 "# Pi 自身の名前解決は Pi-hole を先に、予備に 1.1.1.1\nDNS=127.0.0.1 1.1.1.1\n")
RESOLV_LINK_SAVE = os.path.join(STATE_DIR, "adblock", "resolv-conf-target")


def free_port53(job=None):
    """systemd-resolved が 53 番を使っている場合は、その受け口(127.0.0.53 の DNS スタブ)だけを止める。
    名前解決そのものは続けて使えるよう、/etc/resolv.conf を実際の DNS サーバーの一覧へ向け直す。"""
    if "systemd-resolve" not in " ".join(port53_users()):
        return
    if job:
        job.write("systemd-resolved の DNS の受け口(53 番)を止めて、Pi-hole に譲ります")
    os.makedirs(os.path.dirname(RESOLVED_CONF), exist_ok=True)
    with open(RESOLVED_CONF, "w", encoding="utf-8") as f:
        f.write(RESOLVED_TEXT)
    rc = "/etc/resolv.conf"
    if os.path.islink(rc) and "stub-resolv.conf" in os.readlink(rc):
        os.makedirs(os.path.dirname(RESOLV_LINK_SAVE), exist_ok=True)
        with open(RESOLV_LINK_SAVE, "w", encoding="utf-8") as f:
            f.write(os.readlink(rc))
        os.remove(rc)
        os.symlink("/run/systemd/resolve/resolv.conf", rc)
    subprocess.run(["systemctl", "restart", "systemd-resolved"], capture_output=True)
    for _ in range(10):
        if "systemd-resolve" not in " ".join(port53_users()):
            break
        time.sleep(1)


def ensure_host_dns():
    """以前の版で広告ブロックを入れた Pi も、Pi 自身の名前解決を Pi-hole → 1.1.1.1 に(起動のたびに確かめる)。"""
    try:
        with open(RESOLVED_CONF, encoding="utf-8") as f:
            if f.read() == RESOLVED_TEXT:
                return
    except FileNotFoundError:
        return      # 広告ブロックを使っていない
    with open(RESOLVED_CONF, "w", encoding="utf-8") as f:
        f.write(RESOLVED_TEXT)
    subprocess.run(["systemctl", "restart", "systemd-resolved"], capture_output=True)


def restore_port53():
    """広告ブロックを OFF にしたら、systemd-resolved の受け口を元に戻す。"""
    if not os.path.exists(RESOLVED_CONF):
        return
    os.remove(RESOLVED_CONF)
    try:
        with open(RESOLV_LINK_SAVE, encoding="utf-8") as f:
            target = f.read().strip()
        rc = "/etc/resolv.conf"
        if os.path.islink(rc):
            os.remove(rc)
            os.symlink(target, rc)
        os.remove(RESOLV_LINK_SAVE)
    except OSError:
        pass
    subprocess.run(["systemctl", "restart", "systemd-resolved"], capture_output=True)


# ------------------------------------------------------------------ リスト
def wanted_lists(job=None):
    s = settings()
    urls = []
    level = firebog_level(s)
    if level != "off":
        try:
            with urllib.request.urlopen(FIREBOG[level], timeout=30) as r:
                urls += [l.strip() for l in r.read().decode("utf-8", "replace").splitlines()
                         if l.strip().startswith(("http://", "https://"))]
            if job:
                job.write(f"Firebog のリスト「{FIREBOG_NAMES[level]}」: {len(urls)} 件")
        except Exception as e:  # noqa: BLE001
            if job:
                job.write(f"Firebog のリストを取得できませんでした({e})。前回の登録を使います")
            return None
    for l in (s.get("custom_lists") or "").splitlines():
        l = l.strip()
        if l.startswith(("http://", "https://")) and l not in urls:
            urls.append(l)
    return urls


def _sql(job, sql):
    return run(["docker", "exec", CONTAINER, "pihole-FTL", "sqlite3", "/etc/pihole/gravity.db", sql], job, check=False)


def sync_lists(job):
    urls = wanted_lists(job)
    if urls is not None:
        esc = lambda u: u.replace("'", "''")  # noqa: E731
        values = ",".join(f"('{esc(u)}',1,'mfs')" for u in urls)
        keep = ",".join(f"'{esc(u)}'" for u in urls) or "''"
        _sql(job, f"DELETE FROM adlist WHERE comment='mfs' AND address NOT IN ({keep});")
        if values:
            _sql(job, f"INSERT OR IGNORE INTO adlist (address, enabled, comment) VALUES {values};")
    job.write("リストを読み込み直しています(数分かかります)")
    run(["docker", "exec", CONTAINER, "pihole", "-g"], job, check=False, timeout=1800)
    job.write("リストを更新しました")


# ------------------------------------------------------------------ Pi-hole の API
def _api(method, path, body=None, auth=True):
    h = {"Content-Type": "application/json"}
    if auth:
        h["X-FTL-SID"] = _session()
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers=h, method=method)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"{}")


def _session():
    if _sid["sid"] and time.time() - _sid["t"] < 1500:
        return _sid["sid"]
    d = _api("POST", "/auth", {"password": settings().get("password", "")}, auth=False)
    sid = (d.get("session") or {}).get("sid")
    if not sid:
        raise RuntimeError("Pi-hole にログインできませんでした")
    _sid.update(sid=sid, t=time.time())
    return sid


def _call(method, path, body=None):
    try:
        return _api(method, path, body)
    except urllib.error.HTTPError as e:
        if e.code == 401:   # セッション切れ → 取り直して 1 回だけやり直す
            _sid["sid"] = None
            return _api(method, path, body)
        raise


def status():
    st = {"running": "running" in sh(["docker", "inspect", "-f", "{{.State.Status}}", CONTAINER]),
          "port53": port53_users(), "ips": sh("hostname -I").split()}
    if not st["running"]:
        return st
    try:
        s = _call("GET", "/stats/summary")
        q = s.get("queries", {})
        st.update(total=q.get("total"), blocked=q.get("blocked"), percent=q.get("percent_blocked"),
                  domains=(s.get("gravity") or {}).get("domains_being_blocked"),
                  clients=(s.get("clients") or {}).get("active"))
        b = _call("GET", "/dns/blocking")
        st.update(blocking=b.get("blocking"), timer=b.get("timer"))
    except Exception as e:  # noqa: BLE001
        st["error"] = str(e)
    return st


def pause(seconds):
    if seconds and seconds > 0:
        return _call("POST", "/dns/blocking", {"blocking": False, "timer": int(seconds)})
    return _call("POST", "/dns/blocking", {"blocking": True, "timer": None})
