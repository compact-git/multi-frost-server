"""広告ブロック(Pi-hole v6)。

- リストは Pi-hole の gravity.db に直接登録し(このキットが入れた分は comment='mfs')、pihole -g で反映する
- 統計・一時停止は Pi-hole の API(/api/auth で得たセッション)を使う
"""
import json
import subprocess
import time
import urllib.error
import urllib.request

from core import load_config, module_cfg, run, sh

CONTAINER = "mfs-pihole"
API = "http://127.0.0.1:8053/api"
FIREBOG_TICK = "https://v.firebog.net/hosts/lists.php?type=tick"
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


# ------------------------------------------------------------------ リスト
def wanted_lists(job=None):
    s = settings()
    urls = []
    if s.get("firebog", True):
        try:
            with urllib.request.urlopen(FIREBOG_TICK, timeout=30) as r:
                urls += [l.strip() for l in r.read().decode("utf-8", "replace").splitlines()
                         if l.strip().startswith(("http://", "https://"))]
            if job:
                job.write(f"Firebog のおすすめリスト: {len(urls)} 件")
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
