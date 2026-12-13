"""radiko の HLS を自前で受信して AAC(ADTS)を取り出す(Radi Frost Web の radiko.js / adts.js / scheduler.js を移植)。

- 内側の再生リスト(medialist?session=…)を繰り返し読み、新しい音声データだけを順に取る
- 音声データの取り方は「ヘッダーなし → 認証ヘッダー付き」の順に試し、うまくいった方を覚える
- 音声データ(ID3 + ADTS、または MPEG-TS)から ADTS フレームだけを取り出して連結する
"""
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

FALLBACK_PLAYLIST = "https://si-f-radiko.smartstream.ne.jp/so/playlist.m3u8"
RATES = [96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350]
SEG_MODES = ["plain", "hdr"]
CAP = {"seg": None}   # うまくいった音声データの取り方を覚える


class AuthExpired(Exception):
    pass


# ------------------------------------------------------------------ ADTS
def _frame_len(b, pos, end):
    if pos + 7 > end:
        return -1
    if b[pos] != 0xFF or (b[pos + 1] & 0xF6) != 0xF0:
        return -1
    if ((b[pos + 2] >> 2) & 0x0F) > 12:
        return -1
    ln = ((b[pos + 3] & 0x03) << 11) | (b[pos + 4] << 3) | ((b[pos + 5] & 0xE0) >> 5)
    return -1 if ln < 7 else ln


def _split(b, off, end):
    out = bytearray()
    p = off
    while p < end:
        ln = _frame_len(b, p, end)
        if ln < 0 or p + ln > end:
            p += 1
            continue
        if p + ln < end - 7 and _frame_len(b, p + ln, end) < 0:
            p += 1
            continue
        out += b[p:p + ln]
        p += ln
    return bytes(out)


def _demux_ts(ts):
    chunks, pes = [], None
    pmt_pid = audio_pid = -1

    def flush():
        if pes is None:
            return
        b = b"".join(pes)
        if len(b) >= 9 and b[0] == 0 and b[1] == 0 and b[2] == 1:
            hl = 9 + b[8]
            if hl < len(b):
                chunks.append(b[hl:])

    p = 0
    while p + 188 <= len(ts):
        if ts[p] != 0x47:
            p += 188
            continue
        pusi = (ts[p + 1] & 0x40) != 0
        pid = ((ts[p + 1] & 0x1F) << 8) | ts[p + 2]
        afc = (ts[p + 3] >> 4) & 0x03
        q = p + 4
        if afc in (2, 3):
            q += 1 + ts[q]
        end = p + 188
        if afc == 2 or q >= end:
            p += 188
            continue
        if pid == 0 and pusi:
            s = q + 1 + ts[q]
            sec = ((ts[s + 1] & 0x0F) << 8) | ts[s + 2]
            e = min(s + 3 + sec - 4, end)
            i = s + 8
            while i + 4 <= e:
                if ((ts[i] << 8) | ts[i + 1]) != 0:
                    pmt_pid = ((ts[i + 2] & 0x1F) << 8) | ts[i + 3]
                    break
                i += 4
        elif pid == pmt_pid and pusi and audio_pid < 0:
            s = q + 1 + ts[q]
            sec = ((ts[s + 1] & 0x0F) << 8) | ts[s + 2]
            info = ((ts[s + 10] & 0x0F) << 8) | ts[s + 11]
            i = s + 12 + info
            e = min(s + 3 + sec - 4, end)
            while i + 5 <= e:
                typ = ts[i]
                epid = ((ts[i + 1] & 0x1F) << 8) | ts[i + 2]
                es_len = ((ts[i + 3] & 0x0F) << 8) | ts[i + 4]
                if typ == 0x0F and audio_pid < 0:
                    audio_pid = epid
                i += 5 + es_len
        elif pid == audio_pid:
            if pusi:
                flush()
                pes = []
            if pes is not None:
                pes.append(ts[q:end])
        p += 188
    flush()
    return b"".join(chunks)


def adts_from_segment(seg):
    if len(seg) > 188 * 2 and seg[0] == 0x47 and seg[188] == 0x47:
        es = _demux_ts(seg)
        return _split(es, 0, len(es))
    p = 0
    while p + 10 <= len(seg) and seg[p:p + 3] == b"ID3":
        size = ((seg[p + 6] & 0x7F) << 21) | ((seg[p + 7] & 0x7F) << 14) | ((seg[p + 8] & 0x7F) << 7) | (seg[p + 9] & 0x7F)
        footer = (seg[p + 5] & 0x10) != 0
        p += 10 + size + (10 if footer else 0)
    if p >= len(seg):
        return b""
    return _split(seg, p, len(seg))


# ------------------------------------------------------------------ 再生リスト
def parse_playlist(text, base):
    pl = {"variant": None, "target": 5.0, "ended": False, "segs": []}
    next_variant, dur = False, 0.0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-STREAM-INF"):
            next_variant = True
        elif line.startswith("#EXT-X-TARGETDURATION:"):
            try:
                pl["target"] = float(line[22:]) or 5.0
            except ValueError:
                pass
        elif line.startswith("#EXTINF:"):
            try:
                dur = float(line[8:].split(",")[0]) or 5.0
            except ValueError:
                dur = 5.0
        elif line.startswith("#EXT-X-ENDLIST"):
            pl["ended"] = True
        elif not line.startswith("#"):
            absu = urllib.parse.urljoin(base, line)
            if next_variant:
                pl["variant"] = pl["variant"] or absu
                next_variant = False
            else:
                pl["segs"].append({"url": absu, "dur": dur if dur > 0 else 5.0})
                dur = 0.0
    return pl


# ------------------------------------------------------------------ 受信
class Puller:
    """ADTS バイト列を順に返す。stop() で止まる。
    auth: (force) -> (token, area) / bases: () -> [playlist_create_url, ...]
    create: タイムフリー用。(pos) -> [再生リスト URL, ...]。pos はここまで取った秒数で、
            取り直しのときに続きから頼むのに使う。最初の再生リストは全部取る
    limit: タイムフリーの番組の長さ(秒)。そこまで取ったら終わる
    back: 開始時に遡る秒数(15〜300、ライブの窓)"""

    def __init__(self, station, auth, bases=None, create=None, back=15, ua="Mozilla/5.0", log=None, limit=None):
        self.station, self.auth, self.bases, self.create = station, auth, bases, create
        self.back = int(min(300, max(15, back)))
        self.limit = limit
        self.pos = 0.0
        self.ua, self.log = ua, log or (lambda m: None)
        self._stop = threading.Event()
        self.bytes = 0
        self.ended = False

    def stop(self):
        self._stop.set()

    @property
    def stopped(self):
        return self._stop.is_set()

    def _hdr(self, token, area):
        h = {"User-Agent": self.ua, "X-Radiko-AuthToken": token}
        if area:
            h["X-Radiko-AreaId"] = area
        return h

    def _get(self, url, headers, binary=False):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.geturl(), r.read()
        except urllib.error.HTTPError as e:
            return e.code, url, e.read()

    def _session(self, token, area):
        """内側の再生リスト(チャンクリスト)の URL を作る"""
        if self.create:
            candidates = list(self.create(self.pos))
        else:
            bases = list(self.bases() if self.bases else [])
            if FALLBACK_PLAYLIST not in bases:
                bases.append(FALLBACK_PLAYLIST)
            candidates = [b + ("&" if "?" in b else "?") + urllib.parse.urlencode(
                {"station_id": self.station, "l": self.back, "lsid": secrets.token_hex(16), "type": "b"})
                for b in bases]
        for url in candidates:
            code, final, body = self._get(url, self._hdr(token, area))
            if code in (401, 403):
                raise AuthExpired()
            if code != 200:
                self.log(f"再生リスト HTTP {code}: {url.split('?')[0]}")
                continue
            text = body.decode("utf-8", errors="replace")
            pl = parse_playlist(text, final)
            if pl["variant"]:
                return pl["variant"], None
            if pl["segs"]:
                return final, text
        raise RuntimeError("ストリームが見つかりません")

    def _segment(self, url, token, area):
        saved = CAP["seg"]
        order = [saved] + [m for m in SEG_MODES if m != saved] if saved else SEG_MODES
        last = None
        for m in order:
            h = {"User-Agent": self.ua} if m == "plain" else self._hdr(token, area)
            try:
                code, _, body = self._get(url, h, binary=True)
            except OSError as e:
                last = e
                continue
            if code in (401, 403):
                last = code
                continue
            if code == 200:
                if CAP["seg"] != m:
                    CAP["seg"] = m
                    self.log(f"音声データの取り方: {'ヘッダーなし' if m == 'plain' else '認証ヘッダー付き'}")
                return body
            last = code
        self.log(f"音声データを取得できません ({last})")
        return None

    def __iter__(self):
        token, area = self.auth(False)
        seen, chunk, text, first, errors = set(), None, None, True, 0
        while not self.stopped:
            try:
                if chunk is None:
                    chunk, text = self._session(token, area)
                if text is None:
                    code, final, body = self._get(chunk, self._hdr(token, area))
                    if code in (401, 403):
                        raise AuthExpired()
                    if code != 200:
                        chunk = None
                        raise RuntimeError(f"チャンクリスト HTTP {code}")
                    text = body.decode("utf-8", errors="replace")
                pl = parse_playlist(text, chunk)
                text = None
                if first and self.create:
                    todo = list(pl["segs"])
                    first = False
                elif first:
                    todo, acc = [], 0.0
                    for s in reversed(pl["segs"]):
                        if todo and acc + s["dur"] > self.back + 0.5:
                            break
                        todo.insert(0, s)
                        acc += s["dur"]
                    first = False
                else:
                    todo = [s for s in pl["segs"] if s["url"] not in seen]
                for s in pl["segs"]:
                    seen.add(s["url"])
                if len(seen) > 400:
                    keep = list(seen)[-200:]
                    seen = set(keep)
                for s in todo:
                    if self.stopped:
                        return
                    if self.limit and self.pos >= self.limit:
                        self.ended = True
                        return
                    body = self._segment(s["url"], token, area)
                    self.pos += s["dur"]
                    if body:
                        frames = adts_from_segment(body)
                        if frames:
                            self.bytes += len(frames)
                            yield frames
                errors = 0
                if pl["ended"]:
                    self.ended = True
                    return
                self._stop.wait(0.3 if todo else max(1.0, pl["target"] * 0.5))
            except AuthExpired:
                self.log("認証が切れたため取り直します")
                token, area = self.auth(True)
                chunk, text = None, None
            except Exception as e:  # noqa: BLE001
                errors += 1
                self.log(f"再接続中… ({e})")
                chunk, text = None, None
                if errors > 30:
                    return
                self._stop.wait(min(10, errors))
