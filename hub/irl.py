"""IRL 配信の中継(MediaMTX)と、電波が切れたときの場面の自動切り替え(NOALBS と同じ仕組み)。

外にいる配信者のスマホ(PRISM Live・Moblin・IRL Pro・Larix など)から RTMP / SRT / SRTLA で Pi に送り、
家の PC の OBS が Pi から受けて、Cast Frost Web の字幕・効果と重ねて配信する。

- 受け口(MediaMTX、Docker):スマホは「irl」に送る。OBS は「obs」を読む。
  「irl」がつながると、MediaMTX が中で「irl」→「obs」へそのまま写す(再エンコードしない)。
  「obs」は always-available(送り元が切れても止まらない)。切れている間は MediaMTX の「STREAM IS OFFLINE」の映像が流れ、
  OBS のメディアソースはエラーにならず、つながり直したらすぐ映像が戻る。
  always-available は映像・音声の形式(コーデック・サンプリングレート・チャンネル数)が完全に一致しないと受け付けないので、
  届いた形式をキットが覚えて「obs」の設定に書く(違ったら書き直して MediaMTX に読み直させる)。スマホ→「irl」は形式を問わない。
- SRTLA(回線を束ねる):使うときだけ srtla_rec(OpenIRL/irlserver、AGPL-3.0)を Pi の上でソースから作って動かす。
  UDP 5000 で受け、SRT(8890)として MediaMTX に渡す。
- 自動の場面切り替え:MediaMTX の受信状態(つながっているか・ビットレート)を 1 秒ごとに見て、
  家の PC の OBS(obs-websocket v5)の場面を LIVE / LOW / BRB に切り替える。今の場面がその 3 つのどれかのときだけ切り替える
  (オープニング・エンディングなど、配信者が自分で選んだ場面は触らない)。
  状態が変わるたびに OBS の BroadcastCustomEvent で {"source":"multi-frost-server","type":"irl",...} を送る
  (OBS につないでいる Cast Frost Web などが受けて、効果の画面を出せる)。
設定は cfg["modules"]["irl"]["settings"]、MediaMTX の設定は STATE_DIR/irl/mediamtx.yml(キットが書く)。
"""
import base64
import hashlib
import ipaddress
import json
import os
import secrets
import socket
import struct
import subprocess
import threading
import time
import urllib.request

from core import KIT_DIR, STATE_DIR, VERSIONS, load_config, module_cfg, save_config, sh

DIR = os.path.join(STATE_DIR, "irl")
CONF = os.path.join(DIR, "mediamtx.yml")
API = "http://127.0.0.1:9930"
IN_PATH, OUT_PATH = "irl", "obs"
PORTS = {"rtmp": 1935, "srt": 8890, "srtla": 5000, "webrtc": 8889, "webrtc_udp": 8189, "hls": 8887, "rtsp": 8554}
SRTLA_IMAGE = "mfs-srtla"
PRIVATE = ["127.0.0.1/32", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7", "fe80::/10"]

DEFAULTS = {
    "publish_pass": "",          # スマホから送るときのパスワード(初めて有効にしたときに作る)
    "srtla": False,
    "obs_host": "", "obs_port": 4455, "obs_password": "",
    "auto_switch": True,
    # ふだんの配信の場面(よくある名前の「LIVE」など)を触らないよう、IRL 専用の名前にしておく
    "scene_live": "IRL LIVE", "scene_low": "IRL LOW", "scene_brb": "IRL BRB",
    "only_streaming": True,      # OBS が配信(または録画)しているときだけ切り替える
    "low_kbps": 800,             # これより低いと LOW
    "low_sec": 3,                # LOW になるまで続く秒数
    "brb_sec": 3,                # 切れて(または 0 に近くて)BRB になるまでの秒数
    "back_sec": 5,               # LIVE に戻るまで、良い状態が続く秒数
    "media_source": "",          # つながり直したときに頭出しし直す OBS のメディアソースの名前(空なら何もしない)
    "public_host": "",           # 外からスマホが送るときの名前(空ならダイナミック DNS の名前を案内する)
    "tracks": None,              # 覚えた形式(always-available 用)
}


def settings(cfg=None):
    s = module_cfg(cfg or load_config(), "irl")["settings"]
    out = dict(DEFAULTS)
    out.update({k: v for k, v in s.items() if v is not None or k == "tracks"})
    return out


def ensure_password(cfg):
    s = module_cfg(cfg, "irl")["settings"]
    if not s.get("publish_pass"):
        s["publish_pass"] = secrets.token_urlsafe(9).replace("-", "x").replace("_", "y")
        save_config(cfg)
    return s["publish_pass"]


# ------------------------------------------------------------------ MediaMTX の設定
DEFAULT_TRACKS = [{"codec": "H264"}, {"codec": "MPEG4Audio", "sampleRate": 48000, "channelCount": 2}]


def _yaml_str(v):
    return json.dumps(str(v), ensure_ascii=False)


def _ips(extra=()):
    try:
        import vpn
        vr = vpn.ranges()
    except Exception:  # noqa: BLE001
        vr = []
    return sorted(set(PRIVATE + list(vr) + list(extra)))


def render(cfg=None):
    s = settings(cfg)
    pw = s["publish_pass"]
    tracks = s.get("tracks") or DEFAULT_TRACKS
    tr = "\n".join(
        "      - codec: " + t["codec"] + ("".join(f"\n        {k}: {int(t[k])}" for k in ("sampleRate", "channelCount") if t.get(k)))
        for t in tracks)
    lan = ", ".join(_yaml_str(x) for x in _ips())
    relay = (f"ffmpeg -hide_banner -loglevel error -rtsp_transport tcp -i rtsp://127.0.0.1:{PORTS['rtsp']}/{IN_PATH} "
             f"-c copy -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:{PORTS['rtsp']}/{OUT_PATH}")
    return f"""# Multi Frost Server が書いています(手で直しても、設定を変えると上書きされます)
logLevel: info
logDestinations: [stdout]
readTimeout: 10s
writeTimeout: 10s

authMethod: internal
authInternalUsers:
  # スマホから送る(どこからでも、パスワードが要る)
  - user: irl
    pass: {_yaml_str(pw)}
    ips: []
    permissions:
      - action: publish
        path: {IN_PATH}
  # 家の中・VPN からは、パスワードなしで読める(OBS・確認用)
  - user: any
    pass:
    ips: [{lan}]
    permissions:
      - action: read
  # Pi の中:写す処理(irl → obs)と API
  - user: any
    pass:
    ips: ["127.0.0.1", "::1"]
    permissions:
      - action: publish
        path: {OUT_PATH}
      - action: read
      - action: api

api: true
apiAddress: 127.0.0.1:9930
metrics: false
pprof: false
playback: false

rtsp: true
rtspTransports: [tcp]
rtspAddress: 127.0.0.1:{PORTS['rtsp']}
rtmp: true
rtmpAddress: :{PORTS['rtmp']}
hls: true
hlsAddress: :{PORTS['hls']}
webrtc: true
webrtcAddress: :{PORTS['webrtc']}
webrtcLocalUDPAddress: :{PORTS['webrtc_udp']}
srt: true
srtAddress: :{PORTS['srt']}
moq: false

pathDefaults:
  source: publisher
  overridePublisher: true

paths:
  {IN_PATH}:
    runOnOnline: {relay}
    runOnOnlineRestart: true
  {OUT_PATH}:
    alwaysAvailable: true
    alwaysAvailableTracks:
{tr}
"""


def write_conf(cfg=None):
    os.makedirs(DIR, exist_ok=True)
    text = render(cfg)
    try:
        with open(CONF, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except FileNotFoundError:
        pass
    # 中身を上書きする(MediaMTX がファイルの変更を見て読み直す。置き換えるとコンテナの中で見失うので上書き)
    with open(CONF, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(CONF, 0o644)
    return True


def env(cfg):
    return {"MEDIAMTX_IMAGE": VERSIONS.get("MEDIAMTX_IMAGE", "bluenviron/mediamtx:1-ffmpeg"),
            "SRTLA_IMAGE": srtla_image(), "SRTLA_PORT": PORTS["srtla"], "SRT_PORT": PORTS["srt"]}


def compose_files(for_up, cfg=None):
    base = os.path.join(KIT_DIR, "modules", "irl")
    files = [os.path.join(base, "compose.yml")]
    if not for_up or settings(cfg).get("srtla"):
        files.append(os.path.join(base, "srtla.yml"))
    return files


# ------------------------------------------------------------------ SRTLA(使うときだけ Pi の上で作る)
def srtla_image():
    return f"{SRTLA_IMAGE}:{(VERSIONS.get('SRTLA_COMMIT') or 'latest')[:12]}"


def ensure_srtla(job):
    img = srtla_image()
    if subprocess.run(["docker", "image", "inspect", img], capture_output=True).returncode == 0:
        return
    repo = VERSIONS.get("SRTLA_REPO", "https://github.com/irlserver/srtla.git")
    commit = VERSIONS.get("SRTLA_COMMIT", "")
    job.write("SRTLA の受け口(srtla_rec)を Pi の上で作っています(初回だけ。数分かかります)")
    from core import run
    run(["docker", "build", "-t", img, f"{repo}#{commit}" if commit else repo], job)


# ------------------------------------------------------------------ MediaMTX の API
def _api(path):
    with urllib.request.urlopen(API + path, timeout=3) as r:
        return json.loads(r.read().decode() or "{}")


def path_info(name):
    try:
        return _api(f"/v3/paths/get/{name}")
    except Exception:  # noqa: BLE001
        return None


def _tracks_of(info):
    out = []
    for t in (info or {}).get("tracks2") or []:
        c = t.get("codec")
        p = t.get("codecProps") or {}
        if c in ("MPEG-4 Audio", "MPEG4Audio"):
            out.append({"codec": "MPEG4Audio", "sampleRate": p.get("sampleRate") or 48000, "channelCount": p.get("channelCount") or 2})
        elif c == "Opus":
            out.append({"codec": "Opus", "channelCount": p.get("channelCount") or 2})
        elif c in ("H264", "H265", "AV1", "VP9"):
            out.append({"codec": c})
    return out


# ------------------------------------------------------------------ OBS(obs-websocket v5)の小さな接続
class OBSError(Exception):
    pass


class OBS:
    """標準ライブラリだけの WebSocket(テキストの枠だけ)。1 回のつながりで何度も呼べる。"""

    def __init__(self, host, port, password, timeout=5):
        self.host, self.port, self.password, self.timeout = host, int(port or 4455), password or "", timeout
        self.sock = None
        self.n = 0
        self.events = []

    # --- 低いところ
    def _send(self, obj):
        data = json.dumps(obj).encode()
        hdr = bytearray([0x81])
        ln = len(data)
        if ln < 126:
            hdr.append(0x80 | ln)
        elif ln < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", ln)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", ln)
        mask = os.urandom(4)
        hdr += mask
        self.sock.sendall(bytes(hdr) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _recv_exact(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise OBSError("OBS との接続が切れました")
            buf += chunk
        return buf

    def _recv(self):
        while True:
            b1, b2 = self._recv_exact(2)
            op, ln = b1 & 0x0F, b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._recv_exact(8))[0]
            if b2 & 0x80:
                mask = self._recv_exact(4)
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(self._recv_exact(ln)))
            else:
                data = self._recv_exact(ln)
            if op == 0x8:
                raise OBSError("OBS が接続を閉じました(パスワードが違う可能性があります)")
            if op == 0x9:                 # ping → pong
                self.sock.sendall(bytes([0x8A, 0x80]) + os.urandom(4))
                continue
            if op in (0x1, 0x0):
                return json.loads(data.decode("utf-8", "replace"))

    # --- 手順
    def connect(self):
        if not self.host:
            raise OBSError("OBS の PC のアドレスが入っていません")
        try:
            self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError as e:
            raise OBSError(f"OBS({self.host}:{self.port})につながりません: {e.strerror or e}") from e
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET / HTTP/1.1\r\nHost: {self.host}:{self.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: obswebsocket.json\r\n\r\n")
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            c = self.sock.recv(1)
            if not c:
                raise OBSError("OBS の WebSocket が応答しません")
            head += c
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise OBSError("OBS の WebSocket サーバーではないようです(ポート番号を確かめてください)")
        hello = self._recv()
        d = hello.get("d") or {}
        ident = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = d.get("authentication")
        if auth:
            if not self.password:
                raise OBSError("OBS の WebSocket にパスワードが設定されています。キットにも同じパスワードを入れてください")
            secret = base64.b64encode(hashlib.sha256((self.password + auth["salt"]).encode()).digest()).decode()
            ident["authentication"] = base64.b64encode(hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
        self._send({"op": 1, "d": ident})
        msg = self._recv()
        if msg.get("op") != 2:
            raise OBSError("OBS に入れませんでした(パスワードが違う可能性があります)")
        return self

    def call(self, rtype, data=None):
        self.n += 1
        rid = f"mfs-{self.n}"
        self._send({"op": 6, "d": {"requestType": rtype, "requestId": rid, "requestData": data or {}}})
        while True:
            msg = self._recv()
            if msg.get("op") == 7 and (msg.get("d") or {}).get("requestId") == rid:
                d = msg["d"]
                st = d.get("requestStatus") or {}
                if not st.get("result"):
                    raise OBSError(f"OBS: {rtype}: {st.get('comment') or st.get('code')}")
                return d.get("responseData") or {}

    def close(self):
        try:
            if self.sock:
                self.sock.sendall(bytes([0x88, 0x80]) + os.urandom(4))
                self.sock.close()
        except OSError:
            pass
        self.sock = None


def obs_from(s):
    return OBS(s.get("obs_host", "").strip(), s.get("obs_port") or 4455, s.get("obs_password") or "")


def obs_test(data=None):
    """画面の「OBS につないで確かめる」:場面とメディアソースの一覧を返す。"""
    s = settings()
    if data:
        for k in ("obs_host", "obs_port", "obs_password"):
            if data.get(k) not in (None, "********"):
                s[k] = data[k]
    o = obs_from(s).connect()
    try:
        ver = o.call("GetVersion")
        scenes = [x.get("sceneName") for x in reversed(o.call("GetSceneList").get("scenes") or [])]
        inputs = o.call("GetInputList").get("inputs") or []
        media = [i.get("inputName") for i in inputs if i.get("inputKind") in ("ffmpeg_source", "vlc_source")]
        c = o.call("GetCurrentProgramScene")
        cur = c.get("currentProgramSceneName") or c.get("sceneName")
    finally:
        o.close()
    return {"ok": True, "obs": ver.get("obsVersion"), "ws": ver.get("obsWebSocketVersion"), "scenes": scenes,
            "media": media, "current": cur}


# ------------------------------------------------------------------ 見張りと切り替え(NOALBS と同じ考え方)
STATE = {"state": "off", "kbps": 0, "online": False, "since": 0, "obs": "", "obs_error": "", "scene": "",
         "last_switch": "", "tracks": [], "readers": 0, "time": 0}
_LOCK = threading.Lock()


def _event(o, s, state, kbps):
    try:
        o.call("BroadcastCustomEvent", {"eventData": {
            "source": "multi-frost-server", "type": "irl", "state": state, "kbps": int(kbps),
            "scene": {"live": s["scene_live"], "low": s["scene_low"], "brb": s["scene_brb"]}.get(state, ""),
            "time": int(time.time())}})
    except OBSError:
        pass


def _learn_tracks(info_in):
    """届いた形式を覚えて、「obs」の always-available の形式を合わせる(違うと写す処理が断られる)。"""
    tr = _tracks_of(info_in)
    if not tr:
        return
    cfg = load_config()
    s = module_cfg(cfg, "irl")["settings"]
    if s.get("tracks") == tr:
        return
    s["tracks"] = tr
    save_config(cfg)
    write_conf(cfg)
    subprocess.run(["logger", "-t", "mfs-irl", f"届いた形式に合わせました: {tr}"], capture_output=True)


def _loop():
    o = None
    prev = (None, 0.0)          # (inboundBytes, 時刻)
    want, want_since = "brb", 0.0
    applied = ""
    mismatch_since = 0.0
    last_beat = 0.0
    last_conf = 0.0
    while True:
        time.sleep(1)
        try:
            cfg = load_config()
            if module_cfg(cfg, "irl")["enabled"] and time.time() - last_conf > 300:
                last_conf = time.time()     # VPN の範囲などが変わっても追いつく(変わったときだけ書く)
                write_conf(cfg)
            if not module_cfg(cfg, "irl")["enabled"]:
                if o:
                    o.close()
                    o = None
                STATE.update(state="off", online=False, kbps=0)
                continue
            s = settings(cfg)
            now = time.time()
            info = path_info(IN_PATH)
            out = path_info(OUT_PATH)
            online = bool(info and (info.get("online") if "online" in info else info.get("ready")))
            ib = (info or {}).get("inboundBytes", (info or {}).get("bytesReceived", 0)) or 0
            kbps = 0.0
            if online and prev[0] is not None and now > prev[1] and ib >= prev[0]:
                kbps = (ib - prev[0]) * 8 / 1000 / (now - prev[1])
            prev = (ib if online else None, now)
            STATE["kbps"] = round(STATE["kbps"] * 0.5 + kbps * 0.5) if online else 0
            STATE.update(online=online, time=now, tracks=_tracks_of(info) if online else STATE.get("tracks", []),
                         readers=(out or {}).get("readerCount", 0))
            # 「obs」に写せていない(形式が違う)→ 形式を覚え直す
            out_online = bool(out and out.get("online"))
            if online and not out_online:
                mismatch_since = mismatch_since or now
                if now - mismatch_since > 6:
                    _learn_tracks(info)
                    mismatch_since = now + 20     # 読み直しを待つ
            else:
                mismatch_since = 0.0
            # 目指す状態
            k = STATE["kbps"]
            target = "brb" if not online or k < 50 else ("low" if k < float(s["low_kbps"] or 0) else "live")
            if target != want:
                want, want_since = target, now
            need = {"brb": s["brb_sec"], "low": s["low_sec"], "live": s["back_sec"]}.get(want, 3)
            if now - want_since >= float(need or 0) and STATE["state"] != want:
                STATE.update(state=want, since=now)
            if not s["auto_switch"] or not s["obs_host"]:
                STATE["obs"] = "" if not s["obs_host"] else "manual"
                if o:
                    o.close()
                    o = None
                continue
            if not o:
                try:
                    o = obs_from(s).connect()
                    STATE.update(obs="ok", obs_error="")
                    applied = ""
                except OBSError as e:
                    o = None
                    STATE.update(obs="ng", obs_error=str(e))
                    time.sleep(4)
                    continue
            try:
                if s.get("only_streaming"):
                    active = o.call("GetStreamStatus").get("outputActive") or o.call("GetRecordStatus").get("outputActive")
                    STATE["obs"] = "ok" if active else "idle"
                    if not active:
                        continue
                else:
                    STATE["obs"] = "ok"
                cur = o.call("GetCurrentProgramScene")
                cur = cur.get("currentProgramSceneName") or cur.get("sceneName") or ""
                STATE["scene"] = cur
                ours = {s["scene_live"]: "live", s["scene_low"]: "low", s["scene_brb"]: "brb"}
                st = STATE["state"]
                goal = {"live": s["scene_live"], "low": s["scene_low"], "brb": s["scene_brb"]}.get(st)
                if cur in ours and goal and cur != goal:
                    if st == "live" and ours.get(cur) == "brb" and s.get("media_source"):
                        try:   # つながり直したら、メディアソースを頭出しし直す(念のため)
                            o.call("TriggerMediaInputAction", {"inputName": s["media_source"],
                                                               "mediaAction": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART"})
                        except OBSError:
                            pass
                    o.call("SetCurrentProgramScene", {"sceneName": goal})
                    STATE["last_switch"] = f"{time.strftime('%H:%M:%S')} {cur} → {goal}"
                if st != applied or now - last_beat > 10:
                    _event(o, s, st, STATE["kbps"])
                    applied, last_beat = st, now
            except OBSError as e:
                STATE.update(obs="ng", obs_error=str(e))
                o.close()
                o = None
        except Exception as e:  # noqa: BLE001
            STATE["obs_error"] = str(e)[:200]
            try:
                if o:
                    o.close()
            except Exception:  # noqa: BLE001
                pass
            o = None
            time.sleep(3)


def start():
    threading.Thread(target=_loop, daemon=True).start()


# ------------------------------------------------------------------ 画面
def _lan_ip():
    ips = [a for a in sh("hostname -I").split() if ":" not in a]
    return ips[0] if ips else sh("hostname") + ".local"


def _public_name(s):
    if (s.get("public_host") or "").strip():
        return s["public_host"].strip()
    try:
        import vpn
        f = (vpn._vfse_status() or {}).get("fqdn")
        if f:
            return f
    except Exception:  # noqa: BLE001
        pass
    try:
        import ddns
        return ddns.fqdn() or ""
    except Exception:  # noqa: BLE001
        return ""


def urls(cfg=None):
    s = settings(cfg)
    pw, lan, pub = s["publish_pass"], _lan_ip(), _public_name(s)
    key = f"{IN_PATH}?user=irl&pass={pw}"

    def send(host):
        if not host:
            return None
        d = {"rtmp_server": f"rtmp://{host}:{PORTS['rtmp']}/", "rtmp_key": key,
             "rtmp_full": f"rtmp://{host}:{PORTS['rtmp']}/{key}",
             "srt": f"srt://{host}:{PORTS['srt']}?streamid=publish:{IN_PATH}:irl:{pw}"}
        if s.get("srtla"):
            d["srtla"] = f"srtla://{host}:{PORTS['srtla']}?streamid=publish:{IN_PATH}:irl:{pw}"
        return d
    return {"lan": send(lan), "public": send(pub), "public_host": pub, "lan_ip": lan,
            "obs": {"srt": f"srt://{lan}:{PORTS['srt']}?streamid=read:{OUT_PATH}",
                    "rtmp": f"rtmp://{lan}:{PORTS['rtmp']}/{OUT_PATH}",
                    "webrtc": f"http://{lan}:{PORTS['webrtc']}/{OUT_PATH}",
                    "hls": f"http://{lan}:{PORTS['hls']}/{OUT_PATH}/index.m3u8"},
            "ports": {"rtmp": PORTS["rtmp"], "srt": PORTS["srt"], "srtla": PORTS["srtla"] if s.get("srtla") else None}}


def status(cfg=None):
    cfg = cfg or load_config()
    s = settings(cfg)
    out = {k: STATE.get(k) for k in ("state", "kbps", "online", "obs", "obs_error", "scene", "last_switch", "tracks", "readers")}
    out["urls"] = urls(cfg) if module_cfg(cfg, "irl")["enabled"] else None
    out["has_obs_password"] = bool(s.get("obs_password"))
    out["srtla_built"] = subprocess.run(["docker", "image", "inspect", srtla_image()], capture_output=True).returncode == 0 \
        if s.get("srtla") else False
    return out


def apply(job, cfg):
    """有効にする・設定を変えたとき:設定ファイル・SRTLA・コンテナ。"""
    import modules
    ensure_password(cfg)
    write_conf(cfg)
    modules.write_env("irl", {**modules.common_env(cfg, "irl"), **env(cfg)})
    modules.ensure_image(job, env(cfg)["MEDIAMTX_IMAGE"])
    if settings(cfg).get("srtla"):
        ensure_srtla(job)
    modules.compose(job, "irl", "up", "-d", "--remove-orphans")


def regen_password():
    cfg = load_config()
    module_cfg(cfg, "irl")["settings"]["publish_pass"] = ""
    ensure_password(cfg)
    write_conf(cfg)


def is_ip(s):
    try:
        ipaddress.ip_address(s)
        return True
    except ValueError:
        return False
