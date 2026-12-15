"""ラジオ(Radi Frost の Pi サーバー版)。

- radiko の認証・局一覧・番組表を Pi 側で取得(Pi が日本国内にあれば地域判定は自宅エリア)
- ライブ聴取: Pi が受信した AAC をそのままブラウザへ中継(再エンコードなし)
- 予約録音: 番組表から選択/キーワード自動予約。同じ番組の重複予約は不可(登録順優先)
- 録音失敗時は放送終了後にタイムフリーで取り直す
- タイムフリー:過去 7 日の番組を聴く(Pi・ブラウザ)・保存する(無料の範囲=住んでいるエリアの局だけ。
  無料版は聴ける時間に上限がある。取れないときは radiko の応答から理由を出す)
- 保存先: データ保存先/radio(NAS・Nextcloud・メディアサーバーから見える)。録音の保存先(クラウドストレージ・NAS)を選ぶと、終わるたびにそこへ移す
"""
import base64
import datetime as dt
import json
import os
import re
import secrets
import subprocess
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import hlspull
from core import data_root, load_config, module_cfg, save_config, STATE_DIR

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
        # ts_in_ng:自分のエリアから聴くときのタイムフリーの印。0 = 聴ける、1 = 一部が配信停止、2 = 全部が配信停止。
        # 1 も実際には聴けないことが多いので、0 以外は「タイムフリーの対象外」として押せないようにする
        ng = (p.findtext("ts_in_ng") or "0").strip()
        out.append({"station": sid, "ft": p.get("ft"), "to": p.get("to"),
                    "tf_ng": ng not in ("", "0"), "tf_ng_kind": "part" if ng == "1" else ("all" if ng not in ("", "0") else ""),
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
    return _mark_ng(_cached(f"pg:{sid}:{date}", 1800, fetch))


# 実際に試して radiko が配信を返さなかった番組(局:開始:終了 → 時刻)。番組表で押せないボタンにする
_TF_NG = {}


def _mark_ng(progs):
    now = time.time()
    for k in [k for k, v in _TF_NG.items() if now - v > 6 * 3600]:
        _TF_NG.pop(k, None)
    if not _TF_NG:
        return progs
    out = []
    for p in progs:
        if f"{p.get('station')}:{p.get('ft')}:{p.get('to')}" in _TF_NG and not p.get("tf_ng"):
            p = dict(p, tf_ng=True, tf_ng_kind="all")
        out.append(p)
    return out


class TFUnavailable(RuntimeError):
    """この番組はタイムフリーで聴けない(待っても変わらない)"""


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


# タイムフリーの再生リストを作る先(局ごとの stream XML の timefree="1")。
# 旧来の v2 の ts/playlist.m3u8 は今は 400/404 を返すため使わない
_TF_LATER = ("https://c-rpaa.smartstream.ne.jp", "https://si-c-radiko.smartstream.ne.jp",
             "https://tf-f-rpaa-radiko.smartstream.ne.jp", "https://tf-c-rpaa-radiko.smartstream.ne.jp",
             "https://si-f-radiko.smartstream.ne.jp", "https://rpaa.smartstream.ne.jp")
_TF_LIVE_ONLY = ("https://c-radiko.smartstream.ne.jp",)


def _tf_bases(sid):
    def fetch():
        raw, _ = _get(f"https://radiko.jp/v3/station/stream/pc_html5/{sid}.xml")
        root = ET.fromstring(raw)
        out = []
        for u in root.iter("url"):
            pcu = (u.findtext("playlist_create_url") or "").strip()
            if u.get("timefree") == "1" and pcu and pcu not in out and not pcu.startswith(_TF_LIVE_ONLY):
                out.append(pcu)
        # 安定して取れる配信元を先に、つまずきやすい配信元は後ろに
        out.sort(key=lambda x: x.startswith(_TF_LATER))
        return out
    return _cached("tfbases:" + sid, 6 * 3600, fetch)


def _tf_sec(ft, to):
    return max(0, int((_ts(to) - _ts(ft)).total_seconds()))


def timefree_urls(sid, ft, to, pos=0):
    """タイムフリーの再生リスト URL の候補。pos 秒目から(取り直しのときに続きから頼む)。"""
    seek = (_ts(ft) + dt.timedelta(seconds=int(pos))).strftime("%Y%m%d%H%M%S")
    q = {"station_id": sid, "start_at": ft, "ft": ft, "end_at": to, "to": to, "seek": seek,
         "l": "15", "type": "b"}
    out = []
    for b in _tf_bases(sid):
        q["lsid"] = secrets.token_hex(16)
        out.append(b + ("&" if "?" in b else "?") + urllib.parse.urlencode(q))
    if not out:
        raise RuntimeError("この局のタイムフリーの配信先が見つかりません")
    return out


TF_DAYS = 7


def tf_parse(target):
    """「局:開始:終了」(例 TBS:20261213010000:20261213030000)を分ける。"""
    m = re.fullmatch(r"([A-Z0-9\-_]+):(\d{14}):(\d{14})", target or "")
    if not m:
        raise ValueError("bad timefree target")
    return m.group(1), m.group(2), m.group(3)


def tf_status(target):
    """画面用:聴けるなら {"ok": True}、だめなら理由と、ずっとだめ(ng)かどうか。"""
    try:
        tf_check(*tf_parse(target))
        return {"ok": True}
    except TFUnavailable as e:
        return {"ok": False, "ng": True, "error": str(e)}
    except (RuntimeError, OSError) as e:
        return {"ok": False, "ng": False, "error": str(e)}


def tf_check(sid, ft, to):
    """タイムフリーで取れるかを radiko に確かめる。取れなければ理由つきで RuntimeError。"""
    if not re.fullmatch(r"[A-Z0-9\-_]+", sid) or not re.fullmatch(r"\d{14}", ft) or not re.fullmatch(r"\d{14}", to):
        raise ValueError("bad program")
    now = dt.datetime.now()
    if _ts(to) > now:
        raise RuntimeError("まだ終わっていない番組です。終わってから聴けます(録音は「予約」で)")
    if _ts(ft) < now - dt.timedelta(days=TF_DAYS):
        raise TFUnavailable("タイムフリーで聴けるのは、放送から 7 日以内の番組です")
    if sid not in [x["id"] for x in stations()["stations"]]:
        raise TFUnavailable("住んでいるエリアの外の局です(無料のタイムフリーは、エリアの中の局だけです)")
    prog = _find_prog(sid, ft)
    if prog and prog.get("tf_ng"):
        raise TFUnavailable("この番組はタイムフリーの対象外です(権利の都合で配信されていません)")
    codes = []
    for retry in (False, True):
        token, area = auth(retry)
        for url in timefree_urls(sid, ft, to):
            req = urllib.request.Request(url, headers={"User-Agent": UA, "X-Radiko-AuthToken": token,
                                                       "X-Radiko-AreaId": area})
            try:
                with urllib.request.urlopen(req, timeout=15) as r:
                    text = r.read(20000).decode("utf-8", errors="replace")
                if "#EXTM3U" in text:
                    return True
                codes.append("not-m3u")
            except urllib.error.HTTPError as e:
                body = e.read(300).decode("utf-8", errors="replace")
                log(f"タイムフリー {sid} {ft}: {url.split('?')[0]} HTTP {e.code} {body[:120]}")
                codes.append(e.code)
            except OSError as e:
                log(f"タイムフリー {sid} {ft}: {url.split('?')[0]} {e}")
                codes.append("net")
        if 401 not in codes:
            break
    if 403 in codes:
        raise RuntimeError("radiko が聴くことを認めませんでした。無料で聴ける時間の上限に達したか、"
                           "エリアの外の扱いになっている可能性があります")
    if codes and all(c in (400, 404) for c in codes):
        _TF_NG[f"{sid}:{ft}:{to}"] = time.time()
        raise TFUnavailable("radiko がこの番組の配信を返しませんでした(権利の都合で配信されていない番組の可能性があります)")
    if "net" in codes:
        raise RuntimeError("radiko につながりませんでした。少し待ってからもう一度試してください")
    raise RuntimeError(f"radiko が受け付けませんでした({', '.join(str(c) for c in codes[:3])})")


def _find_prog(sid, ft):
    """番組表から、その局・開始時刻の番組を探す(見つからなければ None)。"""
    try:
        for p in programs(sid, radiko_date(_ts(ft))):
            if p["ft"] == ft:
                return p
    except Exception:  # noqa: BLE001
        pass
    return None


def tf_puller(sid, ft, to):
    # タイムフリーは番組の頭から終わりまで取る(取り直しは続きの位置から)
    return hlspull.Puller(sid, lambda force: auth(force), create=lambda pos: timefree_urls(sid, ft, to, pos),
                          ua=UA, log=lambda m: log(f"{sid}: {m}"), limit=_tf_sec(ft, to))


def open_timefree(target, fmt="mp3"):
    """タイムフリーの番組をブラウザへ流す(open_live と同じ形)。"""
    sid, ft, to = tf_parse(target)
    tf_check(sid, ft, to)
    if fmt == "aac":
        out, ctype = ["-c:a", "copy", "-f", "adts"], "audio/aac"
    else:
        out, ctype = ["-c:a", "libmp3lame", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-f", "mp3"], "audio/mpeg"
    feed = Feed(tf_puller(sid, ft, to), ["-vn", *out, "pipe:1"], f"タイムフリー {sid}")
    return feed, ctype


_HLS_OPTS = None


def hls_opts():
    """新しい ffmpeg は再生リスト内のファイル名の形を厳しく確認するので、radiko 向けに緩める。"""
    global _HLS_OPTS
    if _HLS_OPTS is None:
        try:
            h = subprocess.run(["ffmpeg", "-hide_banner", "-h", "demuxer=hls"], capture_output=True,
                               text=True, timeout=10).stdout
        except Exception:  # noqa: BLE001
            h = ""
        opts = []
        if "allowed_extensions" in h:
            opts += ["-allowed_extensions", "ALL"]
        if "extension_picky" in h:
            opts += ["-extension_picky", "0"]
        _HLS_OPTS = opts
    return list(_HLS_OPTS)


def media_playlist(url):
    """外側の再生リスト(master)を自分で読み、内側の再生リスト(medialist?session=…)のアドレスを返す。
    radiko の内側のアドレスは .m3u8 で終わらないため、ffmpeg にたどらせると読み込みに失敗する。"""
    token, _ = auth()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "X-Radiko-AuthToken": token})
    with urllib.request.urlopen(req, timeout=15) as r:
        text = r.read(20000).decode("utf-8", errors="replace")
    if "#EXT-X-STREAM-INF" not in text:
        return url  # すでに内側の再生リスト
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF"):
            for nxt in lines[i + 1:]:
                if nxt.strip() and not nxt.startswith("#"):
                    return urllib.parse.urljoin(url, nxt.strip())
    raise RuntimeError("再生リストの中身が読めませんでした")


def ffmpeg_input(url):
    token, _ = auth()
    media = media_playlist(url)
    # 内側の再生リストは拡張子がないので、HLS として読むよう明示する
    return [*hls_opts(), "-headers", f"X-Radiko-AuthToken: {token}\r\n", "-user_agent", UA,
            "-f", "hls", "-i", media]


def diagnose(url):
    """再生できなかったとき、radiko が実際に返した中身をログに残す(原因の切り分け用)。"""
    try:
        token, area = auth()
        log(f"診断: 地域 {area}, ffmpeg の追加設定 {' '.join(hls_opts()) or 'なし'}")
        target = url
        for depth in range(3):
            req = urllib.request.Request(target, headers={"User-Agent": UA, "X-Radiko-AuthToken": token})
            try:
                with urllib.request.urlopen(req, timeout=15) as r:
                    code, ctype, body = r.status, r.headers.get("Content-Type", ""), r.read(4000)
            except urllib.error.HTTPError as e:
                code, ctype, body = e.code, e.headers.get("Content-Type", ""), e.read(1000)
            text = body.decode("utf-8", errors="replace")
            short = text[:300].replace("\n", " | ")
            log(f"診断{depth + 1}: HTTP {code} {ctype} {target.split('?')[0]} → {short}")
            if code != 200 or "#EXTM3U" not in text:
                return
            nxt = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("#")]
            if not nxt:
                return
            target = urllib.parse.urljoin(target, nxt[0])
            if "#EXT-X-STREAM-INF" not in text:
                log(f"診断: 最初の部品 {target.split('?')[0][-80:]}")
                return
    except Exception as e:  # noqa: BLE001
        log(f"診断失敗: {e}")


# ---------------------------------------------------------------- 自前受信 → ffmpeg
def _bases(sid):
    def fetch():
        raw, _ = _get(f"https://radiko.jp/v3/station/stream/pc_html5/{sid}.xml")
        root = ET.fromstring(raw)
        return [u.findtext("playlist_create_url") for u in root.iter("url")
                if u.get("timefree") == "0" and u.get("areafree") == "0" and u.findtext("playlist_create_url")]
    return lambda: _cached("bases:" + sid, 6 * 3600, fetch)


def make_puller(sid, back=15, create=None):
    return hlspull.Puller(sid, lambda force: auth(force), bases=None if create else _bases(sid),
                          create=create, back=back, ua=UA, log=lambda m: log(f"{sid}: {m}"))


class Feed:
    """Puller の ADTS を ffmpeg の標準入力へ流し続ける(Popen と同じように扱える)。"""

    def __init__(self, puller, out_args, label, stdout=subprocess.PIPE):
        self.puller = puller
        self.proc = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-f", "aac", "-i", "pipe:0", *out_args],
                                     stdin=subprocess.PIPE, stdout=stdout, stderr=subprocess.PIPE)
        _drain_stderr(self.proc, label)
        self.stdout = self.proc.stdout
        self.diag_sid = None
        threading.Thread(target=self._feed, daemon=True).start()

    def _feed(self):
        try:
            for chunk in self.puller:
                self.proc.stdin.write(chunk)
                self.proc.stdin.flush()
        except (BrokenPipeError, ValueError, OSError):
            pass
        finally:
            try:
                self.proc.stdin.close()
            except OSError:
                pass

    def poll(self):
        return self.proc.poll()

    def wait(self, timeout=None):
        return self.proc.wait(timeout=timeout)

    def finish(self, timeout=30):
        """受信を止め、ffmpeg にファイルを閉じさせる(録音の終わり)。"""
        self.puller.stop()
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            return self.proc.wait()

    def terminate(self):
        self.puller.stop()
        self.proc.terminate()

    def kill(self):
        self.puller.stop()
        self.proc.kill()


# ---------------------------------------------------------------- live(ブラウザ)
def _drain_stderr(proc, label):
    def run():
        for line in proc.stderr:
            line = line.decode(errors="replace").strip()
            if line:
                log(f"{label}: {line[:200]}")
    threading.Thread(target=run, daemon=True).start()


def open_live(sid, fmt="mp3"):
    """ブラウザへ流すストリームの ffmpeg プロセスと Content-Type を返す。
    mp3: どのブラウザでも再生できる(Pi で MP3 に変換、負荷はごくわずか)
    aac: 変換なし(ブラウザによっては再生できない)"""
    if not re.fullmatch(r"[A-Z0-9\-_]+", sid):
        raise ValueError("bad station")
    if fmt == "aac":
        out, ctype = ["-c:a", "copy", "-f", "adts"], "audio/aac"
    else:
        out, ctype = ["-c:a", "libmp3lame", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-f", "mp3"], "audio/mpeg"
    feed = Feed(make_puller(sid), ["-vn", *out, "pipe:1"], f"ライブ {sid}")
    feed.diag_sid = sid
    return feed, ctype


def diagnose_station(sid):
    """局の再生リストから診断する(診断が必要なときだけ URL を作る)。"""
    try:
        diagnose(live_url(sid))
    except Exception as e:  # noqa: BLE001
        log(f"診断失敗: {e}")


# ---------------------------------------------------------------- Pi 本体で再生
LOCAL = {"proc": None, "what": None, "device": None, "volume": 80, "started": None}
_LOCAL_LOCK = threading.RLock()   # 再生ボタンの連打などで 2 つ同時に始まらないようにする
_LOCAL_ALL = []                   # これまでに始めた Pi 再生(取りこぼしを止めるため)


def audio_devices(shared=True):
    """/proc/asound/cards から出力先を作る(HDMI は hdmi: プラグイン、それ以外は plughw:)。
    「Pi の音声出力」を使っているときは、その標準の音声出力先(mfs_out)を先頭に置く。"""
    devs = []
    if shared:
        try:
            import audio
            if audio.out_device() == "mfs_out":
                devs.append({"id": "mfs_out", "name": "Pi の音声出力(標準の音声出力先)"})
        except Exception:  # noqa: BLE001
            pass
    try:
        with open("/proc/asound/cards", encoding="utf-8", errors="ignore") as f:
            for line in f:
                m = re.match(r"\s*\d+\s+\[(\S+)\s*\]:\s*(\S+)\s*-\s*(.+)", line)
                if not m:
                    continue
                cid, driver, name = m.group(1), m.group(2), m.group(3).strip()
                if "hdmi" in driver.lower():
                    devs.append({"id": f"hdmi:CARD={cid},DEV=0", "name": f"HDMI ({name})"})
                else:
                    devs.append({"id": f"plughw:CARD={cid},DEV=0", "name": name})
    except FileNotFoundError:
        pass
    return devs


def local_status():
    p = LOCAL["proc"]
    playing = bool(p and p.poll() is None)
    what = LOCAL["what"] if playing else None
    if not playing and _stray_alsa_ffmpeg():   # 見失った再生が鳴っていても「停止」を押せるようにする
        playing, what = True, LOCAL["what"] or {"kind": "live", "target": "?"}
    return {"playing": playing, "what": what, "device": LOCAL["device"],
            "volume": LOCAL["volume"], "devices": audio_devices(), "game_on": game_on()}


def game_on():
    """レトロゲームの電源が ON の間は、HDMI の音をゲームが使う(ラジオはブラウザで再生する)。"""
    try:
        import game
        return game.installed() and game.is_on()
    except Exception:  # noqa: BLE001
        return False


def _stray_alsa_ffmpeg():
    """ALSA へ出力している ffmpeg(このキットの Pi 再生)を探す。管理画面の再起動などで見失ったものも含む。"""
    pids = []
    for d in os.listdir("/proc"):
        if not d.isdigit() or int(d) == os.getpid():
            continue
        try:
            with open(f"/proc/{d}/cmdline", "rb") as f:
                args = f.read().split(b"\0")
        except OSError:
            continue
        if any(b"mfs-say-" in a for a in args):   # AI アシスタントの読み上げは対象外
            continue
        if args and os.path.basename(args[0]) == b"ffmpeg" and b"alsa" in args:
            i = args.index(b"alsa")
            if i > 0 and args[i - 1] == b"-f":
                pids.append(int(d))
    return pids


def local_stop():
    with _LOCAL_LOCK:
        procs = [p for p in _LOCAL_ALL + [LOCAL["proc"]] if p]
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
        _LOCAL_ALL.clear()
        LOCAL["proc"] = None
        # 見失った再生も止める(止めないと HDMI が「使用中」のままになり、次の再生もできない)
        for pid in _stray_alsa_ffmpeg():
            try:
                os.kill(pid, 15)
            except OSError:
                pass
        deadline = time.time() + 3
        while _stray_alsa_ffmpeg() and time.time() < deadline:
            time.sleep(0.2)
        for pid in _stray_alsa_ffmpeg():
            try:
                os.kill(pid, 9)
            except OSError:
                pass


def local_play(kind, target, device=None, volume=80, title=None):
    """kind: live(target=局ID)/ file(target=録音ファイル名)/ timefree(target=局:開始:終了)"""
    if game_on():
        raise RuntimeError("レトロゲームを使用中のため、Pi 本体では再生できません。ブラウザで再生してください")
    if kind == "timefree":
        tf_check(*tf_parse(target))      # 取れないときは、ここで理由を出す
    with _LOCAL_LOCK:
        return _local_play(kind, target, device, volume, title)


DUCK = {"what": None}


def duck(on):
    """AI アシスタントが話す間だけ、Pi 再生を止めて、終わったら同じものを再生し直す。"""
    if on:
        st = local_status()
        if st["playing"] and LOCAL["what"]:
            DUCK["what"] = dict(LOCAL["what"], device=LOCAL["device"], volume=LOCAL["volume"])
            local_stop()
    else:
        w, DUCK["what"] = DUCK["what"], None
        if w and w.get("kind") == "live":   # 録音ファイルは頭からになるので、生放送だけ戻す
            try:
                local_play("live", w["target"], w.get("device"), w.get("volume", 80))
            except Exception as e:  # noqa: BLE001
                log(f"AI アシスタントのあとの再開に失敗: {e}")


def _local_play(kind, target, device, volume, title=None):
    local_stop()
    devs = audio_devices()
    if not devs:
        raise RuntimeError("Pi に音声の出力先がありません(HDMI でテレビ・モニターにつなぐか、USB スピーカーを挿してください)")
    device = device if device in [d["id"] for d in devs] else devs[0]["id"]
    volume = max(0, min(150, int(volume)))
    try:
        import audio
        audio.wake_volume(device)   # USB スピーカーの音量が 0% / 消音のままだと無音になる
    except Exception as e:  # noqa: BLE001
        log(f"音量の確認に失敗: {e}")
    url = None
    out = ["-vn", "-af", f"volume={volume / 100:.2f}", "-ac", "2", "-ar", "48000", "-f", "alsa", device]
    if kind == "live":
        if not re.fullmatch(r"[A-Z0-9\-_]+", target):
            raise ValueError("bad station")
        url = target
        proc = Feed(make_puller(target), out, f"Pi 再生 {target}", stdout=subprocess.DEVNULL)
    elif kind == "timefree":
        sid, ft, to = tf_parse(target)
        proc = Feed(tf_puller(sid, ft, to), out, f"Pi 再生 タイムフリー {sid}", stdout=subprocess.DEVNULL)
    else:
        path = find_rec(target)
        if not path:
            raise RuntimeError("ファイルがありません")
        proc = subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, *out],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        _drain_stderr(proc, f"Pi 再生 {os.path.basename(target)}")
    label = target
    _LOCAL_ALL.append(proc)
    what = {"kind": kind, "target": label}
    if title:
        what["title"] = str(title)[:200]
    LOCAL.update(proc=proc, what=what, device=device, volume=volume, started=time.time())
    time.sleep(4 if kind in ("live", "timefree") else 1.5)
    if proc.poll() is not None:
        if url:
            diagnose_station(url)
        raise RuntimeError("再生を始められませんでした。ラジオの「ログ」を確認してください"
                           "(「Device or resource busy」と出ている場合は、ほかのアプリが同じ出力先を使っています)")
    return local_status()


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


def add_timefree(p, source="manual"):
    """タイムフリーの番組を保存する(予約の一覧に「タイムフリー」として入れ、すぐ取りに行く)。"""
    sid, ft, to = str(p.get("station") or ""), str(p.get("ft") or ""), str(p.get("to") or "")
    tf_check(sid, ft, to)
    with _lock:
        res = reservations()
        for r in res:
            if r["station"] == sid and r["ft"] == ft:
                if r["state"] in ("waiting", "recording") or (r["state"] == "done" and find_rec(r.get("file", ""))):
                    raise RuntimeError("この番組は、もう保存してあるか、保存中です")
        res = [r for r in res if not (r["station"] == sid and r["ft"] == ft)]   # 失敗した前のものは置き換える
        res.append({"id": secrets.token_hex(6), "station": sid, "ft": ft, "to": to,
                    "title": str(p.get("title") or "")[:200], "pfm": str(p.get("pfm") or "")[:200],
                    "source": source, "kind": "timefree", "state": "waiting", "saved_at": time.time()})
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
def final_dir():
    """「機能ごとの保存先(ラジオ)」の中の録音のフォルダ(最終的な置き場所)。"""
    return os.path.join(data_root(mid="radio"), "radio")


def _remote():
    """保存先がクラウド・キット外の NAS か。"""
    import storage
    return storage.place_kind(data_root(mid="radio")) == "net"


def tmp_root():
    """一時保存の場所(ローカルだけ)。指定がなければ「共通の保存先」(それもネット越しなら Pi の中)。"""
    import storage
    r = (settings().get("tmp_root") or "").strip()
    if r and os.path.isdir(r) and storage.place_kind(r) == "local":
        return r
    common = data_root()
    if storage.place_kind(common) == "local":
        return common
    return os.path.join(STATE_DIR, "radio")


def use_tmp():
    return _remote() and settings().get("tmp_local", True) is not False


def keep_sent():
    """一時保存の録音を、保存先へ送り終えたあとも残すか(既定は消す)。"""
    return settings().get("tmp_keep", False) is True


def tmp_base():
    """一時保存先(のルート)。選んだフォルダそのもの。自動のときは、その中の radio-temp。"""
    r = tmp_root()
    if (settings().get("tmp_root") or "").strip() == r or r == os.path.join(STATE_DIR, "radio"):
        return r
    return os.path.join(r, "radio-temp")


PENDING_NAME = "未移動"


def sent_dir():
    """送り終えて残しておく録音の場所 = 一時保存先のルート(キットは管理しない)。"""
    d = tmp_base()
    os.makedirs(d, exist_ok=True)
    return d


def _legacy_pending():
    """v0.9.73 までの未移動の録音の置き場所(残っていれば、続けて送る)。"""
    d = os.path.join(tmp_root(), "radio-tmp")
    return [d] if use_tmp() and os.path.isdir(d) and d != rec_dir() else []


def _pending_dir():
    return os.path.join(tmp_base(), PENDING_NAME)


def _final_offline():
    import storage
    return storage.offline(final_dir())


def _fallback_pending():
    """一時保存 OFF でも、保存先のクラウドがつながっていない間に録った分は「未移動」に入れてある。"""
    d = _pending_dir()
    try:
        return not use_tmp() and os.path.isdir(d) and any(is_audio(n) for n in os.listdir(d))
    except OSError:
        return False


def rec_dir():
    """録音中に書く場所。保存先がクラウドなどで一時保存が ON なら、ローカルの一時保存。
    一時保存が OFF でも、保存先のクラウドがつながっていなければ「未移動」へ(つながっていないフォルダには書かない)。"""
    d = _pending_dir() if use_tmp() or _final_offline() else final_dir()   # 未移動は一時保存先の「未移動」フォルダ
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
    _RECORDING_NOW.add(out)
    _update(r["id"], state="recording", file=os.path.basename(out))
    log(f"録音開始: {r['station']} {r['title']}")
    # 開始が遅れても、radiko の窓(最大 300 秒)の範囲で番組の頭から取る
    late = (dt.datetime.now() - ft).total_seconds()
    feed = Feed(make_puller(r["station"], back=late + 5),
                ["-vn", "-c:a", "copy", "-bsf:a", "aac_adtstoasc", "-metadata", f"title={r['title']}",
                 "-metadata", f"artist={r.get('pfm', '')}", "-y", out], f"録音 {r['station']}",
                stdout=subprocess.DEVNULL)
    end_at = to + dt.timedelta(seconds=tail)
    while dt.datetime.now() < end_at and feed.poll() is None:
        time.sleep(1)
    rc = feed.finish()
    expected = (to - ft).total_seconds()
    ok = rc == 0 and os.path.exists(out) and os.path.getsize(out) > expected * 4000  # 48kbps 程度を下限
    if not ok:
        diagnose_station(r["station"])
        log(f"ライブ録音が不完全のため、タイムフリーで取り直します: {r['title']}")
        time.sleep(max(0, (to - dt.datetime.now()).total_seconds()) + 120)
        try:
            rc = tf_fetch(r["station"], r["ft"], r["to"], out, title=r["title"], pfm=r.get("pfm", ""))
        except Exception as e:  # noqa: BLE001
            log(f"タイムフリーでの取り直し失敗: {r['title']}: {e}")
            rc = 1
        ok = rc == 0 and os.path.exists(out) and os.path.getsize(out) > 0
    _finish(r, out, ok)


_TF_SEM = threading.Semaphore(2)   # タイムフリーの保存は同時に 2 つまで
# radiko のタイムフリーは、1 つの再生リストからは放送と同じ速さでしか取れない。
# 番組を TF_CHUNK 秒ずつに分け、それぞれ再生位置(seek)を変えて TF_PAR 本同時に取り、最後につなぐ
TF_CHUNK = 600
TF_PAR = 3


def tf_fetch(sid, ft, to, out, title="", pfm="", progress=None):
    """タイムフリーの番組を分けて同時に取り、out(m4a)にする。ffmpeg の終了コードを返す。"""
    import hashlib
    import tempfile
    from concurrent.futures import ThreadPoolExecutor
    total = _tf_sec(ft, to)
    chunks = [(o, min(TF_CHUNK, total - o)) for o in range(0, total, TF_CHUNK)]
    work = tempfile.mkdtemp(prefix=".tf-", dir=os.path.dirname(out))
    done = [0.0] * len(chunks)
    info = [None] * len(chunks)
    lock = threading.Lock()
    last = [-1]

    def report():
        if not progress:
            return
        pct = int(min(99, sum(done) * 100 / max(1, total)))
        with lock:
            if pct == last[0]:
                return
            last[0] = pct
        try:
            progress(pct)
        except Exception:  # noqa: BLE001
            pass

    def one(i):
        off, ln = chunks[i]
        pl = hlspull.Puller(sid, lambda force: auth(force), create=lambda pos: timefree_urls(sid, ft, to, off + pos),
                            ua=UA, log=lambda m: log(f"{sid} {off // 60} 分〜: {m}"), limit=ln)
        segs = []
        path = os.path.join(work, f"{i:04d}.aac")
        deadline = time.time() + ln * 1.5 + 600
        with open(path, "wb") as f:
            for fr in pl:
                f.write(fr)
                segs.append((hashlib.md5(fr).hexdigest(), len(fr)))
                done[i] = min(ln, pl.pos)
                report()
                if time.time() > deadline:
                    pl.stop()
                    break
        if pl.pos < ln - 20 and not pl.ended:
            raise RuntimeError(f"{off // 60} 分からの部分を取れませんでした")
        done[i] = ln
        report()
        info[i] = (path, segs)

    try:
        with ThreadPoolExecutor(TF_PAR) as ex:
            for f in [ex.submit(one, i) for i in range(len(chunks))]:
                f.result()
        # つなぐ:次の部分の頭が前の部分の終わりと同じ区切り(同じ音)なら、重ならないよう飛ばす
        joined = os.path.join(work, "all.aac")
        with open(joined, "wb") as w:
            prev = set()
            for path, segs in info:
                skip = 0
                for h, n in segs[:12]:
                    if h not in prev:
                        break
                    skip += n
                with open(path, "rb") as f:
                    f.seek(skip)
                    shutil.copyfileobj(f, w)
                prev = {h for h, _ in segs[-12:]}
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "aac", "-i", joined, "-vn", "-c:a", "copy",
                            "-bsf:a", "aac_adtstoasc", "-metadata", f"title={title}", "-metadata", f"artist={pfm}",
                            "-y", out], capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            log(f"タイムフリーの保存(まとめる段階)失敗: {r.stderr[-200:]}")
        return r.returncode
    finally:
        shutil.rmtree(work, ignore_errors=True)




def _record_tf(r):
    """タイムフリーの番組を保存する(放送の長さより速く取れる)。"""
    with _TF_SEM:
        ft, to = _ts(r["ft"]), _ts(r["to"])
        out = os.path.join(rec_dir(), f"{r['ft'][:8]}_{r['ft'][8:12]}_{r['station']}_{_safe(r['title'])}.m4a")
        _RECORDING_NOW.add(out)
        _update(r["id"], state="recording", file=os.path.basename(out))
        log(f"タイムフリーの保存開始: {r['station']} {r['title']}")
        try:
            tf_check(r["station"], r["ft"], r["to"])
        except Exception as e:  # noqa: BLE001
            _RECORDING_NOW.discard(out)
            _update(r["id"], state="failed", error=str(e))
            log(f"タイムフリーの保存失敗: {r['title']}: {e}")
            return
        try:
            rc = tf_fetch(r["station"], r["ft"], r["to"], out, title=r["title"], pfm=r.get("pfm", ""),
                          progress=lambda pct: _update(r["id"], progress=pct))
        except Exception as e:  # noqa: BLE001
            log(f"タイムフリーの保存失敗: {r['title']}: {e}")
            rc = 1
        expected = (to - ft).total_seconds()
        ok = rc == 0 and os.path.exists(out) and os.path.getsize(out) > expected * 4000
        if not ok and os.path.exists(out):
            try:
                os.remove(out)
            except OSError:
                pass
        _finish(r, out, ok, err="" if ok else "途中までしか取れませんでした。無料で聴ける時間の上限に達したか、"
                                                "通信が切れた可能性があります。ラジオの「ログ」を確認してください")


def _finish(r, out, ok, err=""):
    if not ok:
        _RECORDING_NOW.discard(out)
        _update(r["id"], state="failed", **({"error": err} if err else {}))
        log(f"録音失敗: {r['title']}")
        return
    _update(r["id"], state="done", error="")
    log(f"録音完了: {os.path.basename(out)}")
    _RECORDING_NOW.discard(out)
    if sending():
        try:
            if _deliver(out):
                log(f"保存先へ移しました: {os.path.basename(out)}")
            else:
                log("保存先がつながっていないため、Pi に残しました(つながったら自動で移します)")
        except Exception as e:  # noqa: BLE001
            log(f"保存先へ移せませんでした(Pi に残し、あとでもう一度試します): {e}")


# ---------------------------------------------------------------- 録音の送り先
# 保存先(機能ごとの保存先)がクラウド・キット外の NAS で、一時保存が ON のときは、
# まずローカルの一時保存に録音し、終わったら保存先へ移す。移し終えるまで一時保存の録音は消さない。
# 移せなかったもの(保存先が外れている・通信が切れたなど)は、見張りが後で送り直す。
# (v0.9.64 までの「ラジオの中の録音の保存先(rec_dest)」は、残っていれば今までどおり送る)
_RECORDING_NOW = set()
_DELIVER_LOCK = threading.Lock()


def dest_info():
    """(表示名, クラウドの登録 or None, フォルダ名)。v0.9.64 までの設定(rec_dest)用。"""
    import cloud
    s = settings()
    name = s.get("rec_dest") or ""
    e = next((x for x in cloud.entries() if x["name"] == name), None) if name else None
    folder = _safe(s.get("rec_folder") or s.get("drive_folder") or "Radi Frost")
    return name, e, folder


def _reachable(path, secs=10):
    """保存先が応答するか(詰まったクラウドで固まらないよう、時間を区切る)。
    つながっていないクラウドのフォルダは作らない(作ると Pi のディスクに入り、次につなげなくなる)。"""
    import storage
    if storage.offline(path):
        return False
    res = {}

    def chk():
        try:
            os.makedirs(path, exist_ok=True)
            res["ok"] = os.path.isdir(path)
        except OSError:
            res["ok"] = False
    t = threading.Thread(target=chk, daemon=True)
    t.start()
    t.join(secs)
    return res.get("ok", False)


def dest_dir():
    """送り先のフォルダ(送らなくてよい・つながっていなければ None)。"""
    import cloud
    if use_tmp() or _fallback_pending():
        fd = final_dir()
        return fd if _reachable(fd) else None
    name, e, folder = dest_info()
    if not e or e.get("readonly") or not cloud.mounted(e):
        return None
    return os.path.join(cloud.mount_path(e), folder)


def sending():
    """送る仕組みが働いているか(一時保存 ON、または v0.9.64 までの送り先が残っている)。"""
    return use_tmp() or bool(dest_info()[1]) or _fallback_pending()


def dest_status():
    import cloud
    import storage
    name, e, folder = dest_info()
    tr = tmp_root()
    sd = storage.is_sd(tr)
    st = {"remote": _remote(), "tmp_local": settings().get("tmp_local", True) is not False,
          "tmp_root": tmp_base(), "tmp_pending_dir": os.path.join(tmp_base(), PENDING_NAME), "tmp_root_set": settings().get("tmp_root") or "", "tmp_sd": sd, "tmp_keep": keep_sent(),
          "tmp_free": storage.usage(tr).get("free"), "final": final_dir(),
          "pending": len(_pending_files()) if sending() else 0,
          "legacy": f"{name}/{folder}" if e else ""}
    return st


def set_tmp(on, root, keep=None):
    """一時保存の ON / OFF と場所(ローカルだけ)、送り終えたものを残すか。"""
    import storage
    root = (root or "").strip()
    if root and (not os.path.isdir(root) or storage.place_kind(root) != "local"):
        raise RuntimeError("一時保存には、Pi に直接つないだディスクのフォルダを選んでください")
    cfg = load_config()
    st = module_cfg(cfg, "radio")["settings"]
    st["tmp_local"], st["tmp_root"] = bool(on), root
    if keep is not None:
        st["tmp_keep"] = bool(keep)
    save_config(cfg)
    threading.Thread(target=deliver_pending, daemon=True).start()
    return dest_status()


def set_dest(dest, folder):
    """v0.9.64 までの送り先をやめる(空で呼ぶ)。新しく設定はしない。"""
    cfg = load_config()
    st = module_cfg(cfg, "radio")["settings"]
    if not (dest or "").strip():
        for k in ("rec_dest", "rec_folder", "drive_upload", "drive_delete_local"):
            st.pop(k, None)
        save_config(cfg)
    return dest_status()


def _pending_dirs():
    d = _pending_dir()
    return [d] + _legacy_pending() if use_tmp() or _fallback_pending() else [rec_dir()] + _legacy_pending()


def _pending_files():
    out = []
    for d in _pending_dirs():
        out += [os.path.join(d, n) for n in sorted(os.listdir(d))
                if is_audio(n) and not n.startswith(".") and os.path.join(d, n) not in _RECORDING_NOW]
    return out


def _deliver(path):
    """1 つの録音を保存先へ移す。うまくいけば Pi の録音を消して True。"""
    dd = dest_dir()
    if not dd:
        return False
    os.makedirs(dd, exist_ok=True)
    dst = os.path.join(dd, os.path.basename(path))
    tmp = dst + ".part"
    shutil.copyfile(path, tmp)
    if os.path.getsize(tmp) != os.path.getsize(path):
        os.remove(tmp)
        raise OSError("コピーの大きさが合いません")
    os.replace(tmp, dst)
    if use_tmp() and keep_sent():   # 送り終えたものを残す設定なら、送り直さないよう別のフォルダへ
        sd = sent_dir()   # 転送が済んだものは一時保存先のルートへ(キットは管理しない。一覧にも出さない)
        os.makedirs(sd, exist_ok=True)
        try:
            os.replace(path, os.path.join(sd, os.path.basename(path)))
        except OSError:
            shutil.move(path, os.path.join(sd, os.path.basename(path)))
    else:
        os.remove(path)
    return True


def deliver_pending():
    """Pi に残っている録音を保存先へ移す(見張りから定期的に呼ぶ)。"""
    if not sending() or not _DELIVER_LOCK.acquire(blocking=False):
        return
    name = "保存先"
    try:
        for p in _pending_files():
            try:
                if time.time() - os.path.getmtime(p) < 30:
                    continue   # 書き終わったばかり
                if _deliver(p):
                    log(f"{name}へ移しました: {os.path.basename(p)}")
                else:
                    break      # 保存先がつながっていない
            except Exception as ex:  # noqa: BLE001
                log(f"保存先へ移せませんでした(あとでもう一度試します): {os.path.basename(p)}: {ex}")
                break
    finally:
        _DELIVER_LOCK.release()


# 録音の一覧は、保存先のフォルダにある音声ファイルをそのまま出す(キットは録音の情報を別に持たない)。
# NAS・クラウドの側で消したもの・入れたものも、そのまま一覧に反映される
AUDIO_EXT = {".m4a": "audio/mp4", ".mp4": "audio/mp4", ".aac": "audio/aac", ".mp3": "audio/mpeg",
             ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".flac": "audio/flac",
             ".wav": "audio/wav", ".wma": "audio/x-ms-wma"}


def is_audio(name):
    return os.path.splitext(name or "")[1].lower() in AUDIO_EXT


def audio_type(name):
    return AUDIO_EXT.get(os.path.splitext(name or "")[1].lower(), "application/octet-stream")


def _list_dirs():
    """一覧に出すフォルダ:保存先(一時保存を使うときは保存先)と、まだ送っていない一時保存。"""
    return [d for d in ((dest_dir() if sending() else None), *_pending_dirs()) if d]


def delete_rec(name):
    """録音を消す(保存先と、まだ送っていない一時保存から)。"""
    name = os.path.basename(name or "")
    if not is_audio(name):
        return False
    done = False
    for d in _list_dirs():
        p = os.path.join(d, name)
        if os.path.isfile(p) and p not in _RECORDING_NOW:
            os.remove(p)
            done = True
    return done


def find_rec(name):
    """録音ファイルの場所(まだ送っていない一時保存 → 保存先)。"""
    name = os.path.basename(name or "")
    if not is_audio(name):
        return None
    for d in (*_pending_dirs(), dest_dir() if sending() else None):
        if d:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
    return None


def recordings():
    """録音の一覧:保存先のフォルダにある音声ファイル(+まだ保存先へ送っていない一時保存のもの)。"""
    files = {}
    snd = sending()
    dd = dest_dir() if snd else None
    if dd and os.path.isdir(dd):
        label = "" if use_tmp() else "/".join(dest_info()[0::2])
        for n in os.listdir(dd):
            if is_audio(n) and not n.startswith("."):
                p = os.path.join(dd, n)
                try:
                    files[n] = {"name": n, "size": os.path.getsize(p), "mtime": os.path.getmtime(p),
                                "where": "dest", "dest": label}
                except OSError:
                    pass
    for d in _pending_dirs():
        for n in os.listdir(d):
            if is_audio(n) and not n.startswith("."):
                p = os.path.join(d, n)
                try:
                    files[n] = {"name": n, "size": os.path.getsize(p), "mtime": os.path.getmtime(p), "where": "pi",
                                "pending": snd and p not in _RECORDING_NOW}
                except OSError:
                    pass
    return sorted(files.values(), key=lambda x: x["mtime"], reverse=True)


def scheduler():
    last_kw = 0
    last_deliver = 0
    while True:
        try:
            m = module_cfg(load_config(), "radio")
            if m["enabled"]:
                now = dt.datetime.now()
                nows = now.strftime("%Y%m%d%H%M%S")
                for r in reservations():
                    if r["state"] == "waiting" and r.get("kind") == "timefree":
                        _update(r["id"], state="recording")
                        threading.Thread(target=_record_tf, args=(r,), daemon=True).start()
                        continue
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
                    keep = [r for r in res if r["state"] in ("waiting", "recording") or r["to"] > limit
                            or (r.get("kind") == "timefree" and r.get("saved_at", 0) > time.time() - 7 * 86400)]
                    if len(keep) != len(res):
                        _save(RES_PATH, keep)
                if time.time() - last_deliver > 300:   # Pi に残った録音を保存先へ送り直す
                    last_deliver = time.time()
                    threading.Thread(target=deliver_pending, daemon=True).start()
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
                r["state"] = "waiting" if (r["to"] > now or r.get("kind") == "timefree") else "failed"
        _save(RES_PATH, res)
    threading.Thread(target=scheduler, daemon=True).start()
