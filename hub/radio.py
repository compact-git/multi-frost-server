"""ラジオ(Radi Frost の Pi サーバー版)。

- radiko の認証・局一覧・番組表を Pi 側で取得(Pi が日本国内にあれば地域判定は自宅エリア)
- ライブ聴取: Pi が受信した AAC をそのままブラウザへ中継(再エンコードなし)
- 予約録音: 番組表から選択/キーワード自動予約。同じ番組の重複予約は不可(登録順優先)
- 録音失敗時は放送終了後にタイムフリーで取り直す
- 保存先: データ保存先/radio(NAS・Nextcloud・メディアサーバーから見える)+ 任意で Google ドライブ
"""
import base64
import datetime as dt
import json
import os
import re
import secrets
import subprocess
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET

import gdrive
from core import STATE_DIR, data_root, load_config, module_cfg

AUTHKEY = "bcd151073c03b352e1ef2fd66c32209da9ca0afa"  # radiko HTML5 プレーヤー公開鍵
UA = "Mozilla/5.0 (X11; Linux aarch64) MultiFrostServer"
RSTATE = os.path.join(STATE_DIR, "radio")
RES_PATH = os.path.join(RSTATE, "reservations.json")
KW_PATH = os.path.join(RSTATE, "keywords.json")
_lock = threading.RLock()
_auth = {"token": None, "area": None, "time": 0}
_cache = {}
LOG = []


def log(msg):
    LOG.append(f"{dt.datetime.now():%m/%d %H:%M:%S} {msg}")
    del LOG[:-200]


def settings():
    return module_cfg(load_config(), "radio")["settings"]


# ---------------------------------------------------------------- radiko API
def _get(url, headers=None, timeout=20):
    h = {"User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers


def auth(force=False):
    with _lock:
        if not force and _auth["token"] and time.time() - _auth["time"] < 50 * 60:
            return _auth["token"], _auth["area"]
        base = {"X-Radiko-App": "pc_html5", "X-Radiko-App-Version": "0.0.1",
                "X-Radiko-User": "dummy_user", "X-Radiko-Device": "pc"}
        _, h1 = _get("https://radiko.jp/v2/api/auth1", base)
        token = h1["X-Radiko-AuthToken"]
        off, ln = int(h1["X-Radiko-KeyOffset"]), int(h1["X-Radiko-KeyLength"])
        partial = base64.b64encode(AUTHKEY[off:off + ln].encode()).decode()
        body, _ = _get("https://radiko.jp/v2/api/auth2", {
            "X-Radiko-AuthToken": token, "X-Radiko-PartialKey": partial,
            "X-Radiko-User": "dummy_user", "X-Radiko-Device": "pc"})
        area = body.decode().split(",")[0].strip()
        if not area.startswith("JP"):
            raise RuntimeError("radiko の地域判定に失敗しました(国外 IP の可能性)")
        _auth.update(token=token, area=area, time=time.time())
        return token, area


def _cached(key, ttl, fn):
    v = _cache.get(key)
    if v and time.time() - v[0] < ttl:
        return v[1]
    data = fn()
    _cache[key] = (time.time(), data)
    return data


def stations():
    _, area = auth()

    def fetch():
        raw, _ = _get(f"https://radiko.jp/v3/station/list/{area}.xml")
        root = ET.fromstring(raw)
        return [{"id": s.findtext("id"), "name": s.findtext("name"),
                 "logo": s.findtext("logo") or ""} for s in root.iter("station")]
    return {"area": area, "stations": _cached("st:" + area, 6 * 3600, fetch)}


def radiko_date(t=None):
    t = t or dt.datetime.now()
    if t.hour < 5:
        t -= dt.timedelta(days=1)
    return t.strftime("%Y%m%d")


def _parse_progs(raw, sid):
    root = ET.fromstring(raw)
    out = []
    for p in root.iter("prog"):
        out.append({"station": sid, "ft": p.get("ft"), "to": p.get("to"),
                    "title": (p.findtext("title") or "").strip(),
                    "pfm": (p.findtext("pfm") or "").strip(),
                    "info": re.sub(r"<[^>]+>", "", p.findtext("info") or "")[:300]})
    return out


def programs(sid, date=None):
    date = date or radiko_date()
    if not re.fullmatch(r"[A-Z0-9\-_]+", sid) or not re.fullmatch(r"\d{8}", date):
        raise ValueError("bad station/date")

    def fetch():
        raw, _ = _get(f"https://radiko.jp/v3/program/station/date/{date}/{sid}.xml")
        return _parse_progs(raw, sid)
    return _cached(f"pg:{sid}:{date}", 1800, fetch)


def weekly(sid):
    def fetch():
        raw, _ = _get(f"https://radiko.jp/v3/program/station/weekly/{sid}.xml")
        return _parse_progs(raw, sid)
    return _cached(f"wk:{sid}", 3 * 3600, fetch)


def live_url(sid):
    def fetch():
        raw, _ = _get(f"https://radiko.jp/v3/station/stream/pc_html5/{sid}.xml")
        root = ET.fromstring(raw)
        for u in root.iter("url"):
            if u.get("timefree") == "0" and u.get("areafree") == "0":
                return u.findtext("playlist_create_url")
        raise RuntimeError("ストリーム URL が見つかりません")
    base = _cached("url:" + sid, 6 * 3600, fetch)
    return f"{base}?station_id={sid}&l=15&lsid={secrets.token_hex(16)}&type=b"


def timefree_url(sid, ft, to):
    return f"https://radiko.jp/v2/api/ts/playlist.m3u8?station_id={sid}&l=15&ft={ft}&to={to}"


def ffmpeg_input(url):
    token, _ = auth()
    return ["-headers", f"X-Radiko-AuthToken: {token}\r\n", "-user_agent", UA, "-i", url]


# ---------------------------------------------------------------- live
def open_live(sid):
    """ブラウザへ流す AAC(ADTS)ストリームの ffmpeg プロセスを返す。"""
    if not re.fullmatch(r"[A-Z0-9\-_]+", sid):
        raise ValueError("bad station")
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", *ffmpeg_input(live_url(sid)),
           "-vn", "-c:a", "copy", "-f", "adts", "pipe:1"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------- 予約
def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _save(path, data):
    os.makedirs(RSTATE, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def reservations():
    return _load(RES_PATH, [])


def add_reservation(p, source="manual"):
    with _lock:
        res = reservations()
        if any(r["station"] == p["station"] and r["ft"] == p["ft"] for r in res):
            return False  # 重複は登録順優先(後から来た方を捨てる)
        if p["to"] <= dt.datetime.now().strftime("%Y%m%d%H%M%S"):
            return False
        res.append({"id": secrets.token_hex(6), "station": p["station"], "ft": p["ft"], "to": p["to"],
                    "title": p.get("title", ""), "pfm": p.get("pfm", ""), "source": source,
                    "state": "waiting"})
        res.sort(key=lambda r: r["ft"])
        _save(RES_PATH, res)
        return True


def remove_reservation(rid):
    with _lock:
        _save(RES_PATH, [r for r in reservations() if r["id"] != rid or r["state"] == "recording"])


def _update(rid, **kw):
    with _lock:
        res = reservations()
        for r in res:
            if r["id"] == rid:
                r.update(kw)
        _save(RES_PATH, res)


def keywords():
    return _load(KW_PATH, [])


def set_keywords(kws):
    _save(KW_PATH, [k.strip() for k in kws if k.strip()][:50])


def apply_keywords():
    kws = keywords()
    if not kws:
        return 0
    n = 0
    for st in stations()["stations"]:
        try:
            for p in weekly(st["id"]):
                text = p["title"] + " " + p["pfm"]
                if any(k in text for k in kws) and add_reservation(p, "keyword"):
                    n += 1
        except Exception as e:  # noqa: BLE001
            log(f"番組表取得失敗 {st['id']}: {e}")
    if n:
        log(f"キーワード自動予約: {n} 件追加")
    return n


# ---------------------------------------------------------------- 録音
def rec_dir():
    d = os.path.join(data_root(), "radio")
    os.makedirs(d, exist_ok=True)
    return d


def _ts(s):
    return dt.datetime.strptime(s, "%Y%m%d%H%M%S")


def _safe(name):
    return re.sub(r'[\\/:*?"<>|\r\n]+', "_", name).strip()[:80] or "radio"


def _record(r):
    s = settings()
    tail = int(s.get("buffer_sec") or 30)
    ft, to = _ts(r["ft"]), _ts(r["to"])
    out = os.path.join(rec_dir(), f"{r['ft'][:8]}_{r['ft'][8:12]}_{r['station']}_{_safe(r['title'])}.m4a")
    dur = max(10, int((to - dt.datetime.now()).total_seconds()) + tail)
    _update(r["id"], state="recording", file=os.path.basename(out))
    log(f"録音開始: {r['station']} {r['title']}")
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *ffmpeg_input(live_url(r["station"])),
           "-t", str(dur), "-vn", "-c:a", "copy", "-bsf:a", "aac_adtstoasc",
           "-metadata", f"title={r['title']}", "-metadata", f"artist={r.get('pfm', '')}", out]
    rc = subprocess.run(cmd, capture_output=True).returncode
    expected = (to - ft).total_seconds()
    ok = rc == 0 and os.path.exists(out) and os.path.getsize(out) > expected * 4000  # 48kbps 程度を下限
    if not ok:
        log(f"ライブ録音が不完全のため、タイムフリーで取り直します: {r['title']}")
        time.sleep(max(0, (to - dt.datetime.now()).total_seconds()) + 120)
        cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
               *ffmpeg_input(timefree_url(r["station"], r["ft"], r["to"])),
               "-vn", "-c:a", "copy", "-bsf:a", "aac_adtstoasc",
               "-metadata", f"title={r['title']}", out]
        rc = subprocess.run(cmd, capture_output=True).returncode
        ok = rc == 0 and os.path.exists(out) and os.path.getsize(out) > 0
    if not ok:
        _update(r["id"], state="failed")
        log(f"録音失敗: {r['title']}")
        return
    _update(r["id"], state="done")
    log(f"録音完了: {os.path.basename(out)}")
    if s.get("drive_upload") and gdrive.status()["connected"]:
        try:
            gdrive.upload(out, folder=s.get("drive_folder") or "Radi Frost")
            log("Google ドライブへ保存しました")
            if s.get("drive_delete_local"):
                os.remove(out)
        except Exception as e:  # noqa: BLE001
            log(f"Google ドライブ保存失敗: {e}")


def recordings():
    d = rec_dir()
    files = []
    for name in sorted(os.listdir(d), reverse=True):
        if name.endswith(".m4a"):
            p = os.path.join(d, name)
            files.append({"name": name, "size": os.path.getsize(p), "mtime": os.path.getmtime(p)})
    return files


def scheduler():
    last_kw = 0
    while True:
        try:
            m = module_cfg(load_config(), "radio")
            if m["enabled"]:
                now = dt.datetime.now()
                nows = now.strftime("%Y%m%d%H%M%S")
                for r in reservations():
                    if r["state"] == "waiting" and r["ft"] <= (now + dt.timedelta(seconds=5)).strftime("%Y%m%d%H%M%S"):
                        if r["to"] <= nows:
                            _update(r["id"], state="missed")
                            continue
                        threading.Thread(target=_record, args=(r,), daemon=True).start()
                        _update(r["id"], state="recording")
                # 終わった予約は 7 日で掃除
                limit = (now - dt.timedelta(days=7)).strftime("%Y%m%d%H%M%S")
                with _lock:
                    res = reservations()
                    keep = [r for r in res if r["state"] in ("waiting", "recording") or r["to"] > limit]
                    if len(keep) != len(res):
                        _save(RES_PATH, keep)
                if time.time() - last_kw > 6 * 3600:
                    last_kw = time.time()
                    threading.Thread(target=apply_keywords, daemon=True).start()
        except Exception as e:  # noqa: BLE001
            log(f"スケジューラ: {e}")
        time.sleep(5)


def start():
    os.makedirs(RSTATE, exist_ok=True)
    # 再起動で「録音中」のまま残ったものを戻す
    with _lock:
        res = reservations()
        now = dt.datetime.now().strftime("%Y%m%d%H%M%S")
        for r in res:
            if r["state"] == "recording":
                r["state"] = "waiting" if r["to"] > now else "failed"
        _save(RES_PATH, res)
    threading.Thread(target=scheduler, daemon=True).start()
