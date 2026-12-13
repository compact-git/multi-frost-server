"""AI アシスタント(オマケ機能)の導入・状態・操作。管理画面(標準ライブラリだけ)から使う。

常駐プログラム(tools/mfs-assistant)と呼びかけ言葉の学習(tools/mfs-ww-train)は、
/opt/mfs-assistant の Python(openWakeWord・webrtcvad・edge-tts 入り)で動かす。
マイク・スピーカーは、このカードだけの設定(USB・HDMI・Bluetooth ヘッドセット)。
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid

import assistant_core as ac
import wakeword_store as ws
from core import KIT_DIR, STATE_DIR, data_root, load_config, module_cfg, run

VENV = ac.VENV
UNIT = "mfs-assistant"
UNIT_PATH = f"/etc/systemd/system/{UNIT}.service"
RUN = "/run/mfs-assistant"
APT = ["alsa-utils", "ffmpeg", "python3-venv", "bluez"]
APT_OPTIONAL = ["bluez-alsa-utils"]          # Bluetooth ヘッドセット(通話用の方式 HFP)
PIP = ["onnxruntime", "numpy", "scipy", "tqdm", "requests", "scikit-learn", "edge-tts", "webrtcvad-wheels"]
OWW = "openwakeword==0.6.0"
BLUEALSA_DROPIN = "/etc/systemd/system/bluealsa.service.d/mfs.conf"


def installed():
    return os.path.exists(os.path.join(VENV, "bin", "edge-tts")) and os.path.exists(UNIT_PATH)


def write_unit():
    port = os.environ.get("MFS_PORT", "80")
    text = f"""[Unit]
Description=Multi Frost Server AI assistant
After=sound.target network-online.target bluetooth.target
Wants=network-online.target

[Service]
Environment=MFS_KIT_DIR={KIT_DIR}
Environment=MFS_STATE_DIR={STATE_DIR}
Environment=MFS_PORT={port}
ExecStart={VENV}/bin/python {KIT_DIR}/tools/mfs-assistant
Restart=always
RestartSec=5
RuntimeDirectory=mfs-assistant
RuntimeDirectoryPreserve=yes
Nice=-2

[Install]
WantedBy=multi-user.target
"""
    with open(UNIT_PATH, "w", encoding="utf-8") as f:
        f.write(text)


def install(job):
    job.write("AI アシスタントに必要なものを入れます(数分〜10 分ほど)")
    run("DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends " + " ".join(APT), job)
    for p in APT_OPTIONAL:
        rc, _ = run(f"DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends {p}", job, check=False)
        if rc != 0:
            job.write(f"WARN: {p} を入れられませんでした(Bluetooth ヘッドセットは使えません。USB マイクは使えます)")
    if not os.path.exists(os.path.join(VENV, "bin", "python")):
        run(["python3", "-m", "venv", VENV], job)
    pip = os.path.join(VENV, "bin", "pip")
    run([pip, "install", "--upgrade", "--no-cache-dir", "pip"], job, check=False)
    run([pip, "install", "--no-cache-dir", *PIP], job)
    run([pip, "install", "--no-cache-dir", "--no-deps", OWW], job)
    job.write("音の特徴のモデルと、すぐ使える英語の呼びかけ言葉(Hey Jarvis)を取ってきます")
    run([os.path.join(VENV, "bin", "python"), "-c",
         "from openwakeword.utils import download_models; download_models(model_names=['hey_jarvis'])"], job)
    setup_bluealsa(job)
    write_unit()
    run("systemctl daemon-reload", job, check=False)
    run(["systemctl", "enable", "--now", UNIT], job, check=False)
    job.write("入れました。カードの「設定」で Groq の API キーと、マイク・スピーカーを選んでください")


def setup_bluealsa(job=None):
    """Bluetooth ヘッドセットのマイクを使うため、bluealsa に通話用の方式(HFP / HSP)も受け持たせる。"""
    exe = shutil.which("bluealsa")
    if not exe:
        return
    os.makedirs(os.path.dirname(BLUEALSA_DROPIN), exist_ok=True)
    with open(BLUEALSA_DROPIN, "w", encoding="utf-8") as f:
        f.write(f"[Service]\nExecStart=\nExecStart={exe} -p a2dp-source -p a2dp-sink -p hfp-ag -p hsp-ag\n")
    subprocess.run(["systemctl", "daemon-reload"], capture_output=True)
    subprocess.run(["systemctl", "enable", "--now", "bluealsa"], capture_output=True)
    subprocess.run(["systemctl", "restart", "bluealsa"], capture_output=True)


def uninstall(job):
    ws.cancel()
    run(["systemctl", "disable", "--now", UNIT], job, check=False)
    for p in (UNIT_PATH, BLUEALSA_DROPIN):
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
    run("systemctl daemon-reload", job, check=False)
    shutil.rmtree(VENV, ignore_errors=True)
    job.write("外しました(呼びかけ言葉のモデルと、保存した会話はそのままです)")


def restart():
    subprocess.run(["systemctl", "restart", UNIT], capture_output=True)


# ---------------------------------------------------------------- 機器(このカードだけの設定)
def _cards():
    out = []
    try:
        with open("/proc/asound/cards", encoding="utf-8", errors="ignore") as f:
            for line in f:
                m = re.match(r"\s*(\d+)\s+\[(\S+)\s*\]:\s*(\S+)\s*-\s*(.+)", line)
                if m:
                    out.append({"num": m.group(1), "id": m.group(2), "driver": m.group(3), "name": m.group(4).strip()})
    except FileNotFoundError:
        pass
    return out


def _has(num, kind):
    """kind: 'c'(録音)/ 'p'(再生)"""
    try:
        return any(re.fullmatch(rf"pcm\d+{kind}", n) for n in os.listdir(f"/proc/asound/card{num}"))
    except FileNotFoundError:
        return False


def _bt_devices():
    """つながっている Bluetooth ヘッドセット(bluealsa の通話用の方式)。"""
    if not shutil.which("bluealsa-aplay"):
        return []
    r = subprocess.run(["bluealsa-aplay", "-L"], capture_output=True, text=True, timeout=10)
    out = []
    for line in r.stdout.splitlines():
        m = re.match(r"bluealsa:DEV=([0-9A-F:]{17}),PROFILE=sco", line.strip(), re.I)
        if m:
            name = next((d["name"] for d in __import__("game").bt_status().get("devices", []) if d["mac"] == m.group(1).upper()), m.group(1))
            out.append({"id": f"bluealsa:DEV={m.group(1)},PROFILE=sco", "name": f"Bluetooth ヘッドセット({name})"})
    return out


def devices():
    mics, spk = [], []
    for c in _cards():
        usb = "usb" in c["driver"].lower() or "USB" in c["name"]
        label = ("USB: " if usb else "") + c["name"]
        if _has(c["num"], "c"):
            mics.append({"id": f"plughw:CARD={c['id']},DEV=0", "name": label})
        if _has(c["num"], "p"):
            if "hdmi" in c["driver"].lower() or "vc4hdmi" in c["id"].lower():
                spk.append({"id": f"hdmi:CARD={c['id']},DEV=0", "name": f"HDMI({c['name']})"})
            else:
                spk.append({"id": f"plughw:CARD={c['id']},DEV=0", "name": label})
    bt = _bt_devices()
    try:
        import audio
        if audio.out_device() == "mfs_out":
            spk.insert(0, {"id": "mfs_out", "name": "Pi の音声出力(標準の音声出力先)"})
    except Exception:  # noqa: BLE001
        pass
    return {"mics": mics + bt, "speakers": spk + bt}


def test_speaker(dev):
    """スピーカーのテスト:短い音を鳴らす。"""
    import audio
    audio.wake_volume(dev)
    r = subprocess.run(["speaker-test", "-D", dev or "default", "-t", "sine", "-f", "660", "-l", "1", "-p", "1"],
                       capture_output=True, text=True, timeout=15)
    if r.returncode != 0:
        raise RuntimeError("鳴らせませんでした: " + (r.stderr or r.stdout)[-200:])
    return {"ok": True}


def test_mic(dev, seconds=3):
    """マイクのテスト:3 秒録って、音の大きさを返す(録音は残さない)。"""
    if is_active():
        subprocess.run(["systemctl", "stop", UNIT], capture_output=True)   # マイクを空ける
        time.sleep(1)
    try:
        r = subprocess.run(["arecord", "-q", "-D", dev or "default", "-f", "S16_LE", "-r", "16000", "-c", "1",
                            "-d", str(seconds), "-t", "raw"], capture_output=True, timeout=seconds + 8)
        if r.returncode != 0 or not r.stdout:
            raise RuntimeError("録音できませんでした: " + r.stderr.decode("utf-8", "replace")[-200:])
        import array
        a = array.array("h", r.stdout)
        peak = max(abs(x) for x in a) / 32768
        return {"ok": True, "peak": round(peak, 3)}
    finally:
        if module_cfg(load_config(), "assistant")["enabled"]:
            subprocess.run(["systemctl", "start", UNIT], capture_output=True)


def record_sample_pi(ident, seconds=2):
    """呼びかけ言葉の録音(Pi のマイクで)。ボタンを押したらすぐ言ってもらう。"""
    dev = ac.settings().get("mic") or "default"
    was = is_active()
    if was:
        subprocess.run(["systemctl", "stop", UNIT], capture_output=True)
        time.sleep(0.8)
    try:
        r = subprocess.run(["arecord", "-q", "-D", dev, "-f", "S16_LE", "-r", "16000", "-c", "1", "-d", str(seconds), "-t", "wav"],
                           capture_output=True, timeout=seconds + 8)
        if r.returncode != 0 or len(r.stdout) < 1000:
            raise RuntimeError("録音できませんでした: " + r.stderr.decode("utf-8", "replace")[-200:])
        return ws.save_user_sample(ident, r.stdout, "wav")
    finally:
        if was:
            subprocess.run(["systemctl", "start", UNIT], capture_output=True)


# ---------------------------------------------------------------- 状態
def is_active():
    return subprocess.run(["systemctl", "is-active", UNIT], capture_output=True, text=True).stdout.strip() == "active"


def daemon_state():
    try:
        with open(os.path.join(RUN, "state.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


WEB_TURNS = []       # ブラウザから話した分(一時的)
WEB_HIST = []


def status(cfg=None, full=True):
    """full=False はホームのカード用(軽い)。機器や呼びかけ言葉の一覧は設定を開いたときだけ。"""
    cfg = cfg or load_config()
    s = ac.settings(cfg)
    d = daemon_state()
    turns = sorted(d.get("turns", []) + WEB_TURNS, key=lambda x: x.get("t", 0))[-10:]
    sd = data_root(cfg, "assistant")
    tr = cfg.get("assistant_training")
    st = {"installed": installed(), "active": is_active(), "state": d.get("state", ""), "error": d.get("error", ""), "follow": bool(d.get("follow")),
          "wakeword_label": d.get("wakeword", ""), "turns": turns, "usage": ac.usage(),
          "training": ({**tr, **{k: v for k, v in ws.progress(tr["id"], cfg).items() if k in ("percent", "step", "eta", "error")},
                        "name": next((w["name"] for w in ws._list(cfg) if w["id"] == tr["id"]), tr["id"]),
                        "running": ws.unit_active()} if tr else None),
          "keys": {"groq": bool(s.get("groq_key")), "gemini": bool(s.get("gemini_key"))},
          "mail": ac.mail_ok(s), "sender": ac.sender_name(s, cfg),
          "data_dir": os.path.join(sd, "assistant"), "data_on_sd": _on_sd(sd)}
    if full:
        on = module_cfg(cfg, "assistant")["enabled"]
        st.update(devices=devices() if on else {"mics": [], "speakers": []}, wakewords=ws.listing(cfg),
                  bt=__import__("game").bt_status() if on else {"available": False, "devices": []},
                  presets=ws.PRESETS)
    return st


def _on_sd(path):
    """保存先が起動用の microSD(rootfs と同じディスク)か。"""
    p = path
    while p and not os.path.exists(p):
        p = os.path.dirname(p)
    try:
        return os.stat(p or "/").st_dev == os.stat("/").st_dev
    except OSError:
        return True


def clear():
    WEB_TURNS.clear()
    WEB_HIST.clear()
    os.makedirs(RUN, exist_ok=True)
    with open(os.path.join(RUN, "cmd"), "w", encoding="utf-8") as f:
        f.write("clear")


def save_text():
    """「文字で保存」:いまの会話を文字だけで保存する(声は残さない)。"""
    st = status(full=False)
    if not st["turns"]:
        raise RuntimeError("保存する会話がありません")
    d = os.path.join(st["data_dir"], "conversations")
    os.makedirs(d, exist_ok=True)
    name = time.strftime("%Y%m%d-%H%M%S") + ".txt"
    lines = []
    for t in st["turns"]:
        lines.append(time.strftime("%Y-%m-%d %H:%M", time.localtime(t.get("t", 0))))
        if t.get("heard"):
            lines.append("あなた: " + t["heard"])
        if t.get("reply"):
            lines.append("AI: " + t["reply"])
        if t.get("screen"):
            lines.append("(画面)\n" + t["screen"])
        if t.get("mail"):
            lines.append("(メールで送りました)" + t["mail"])
        if t.get("error"):
            lines.append("(エラー) " + t["error"])
        lines.append("")
    with open(os.path.join(d, name), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return {"ok": True, "path": os.path.join(d, name)}


# ---------------------------------------------------------------- ブラウザから話す(Tunnel = https のときだけ)
WEB_AUDIO = os.path.join(RUN, "web")


def talk(audio, mime="audio/webm"):
    s = ac.settings()
    ext = "webm" if "webm" in mime else ("ogg" if "ogg" in mime else ("mp4" if "mp4" in mime else "wav"))
    text, _ = ac.stt(audio, f"voice.{ext}", s)
    if not text:
        return {"heard": "", "reply": "", "screen": "", "audio": []}
    speech, screen = ac.chat(WEB_HIST, text, s)
    WEB_HIST.extend([{"role": "user", "content": text}, {"role": "assistant", "content": speech + ("\n" + screen if screen else "")}])
    del WEB_HIST[:-24]
    speech, screen, mail = ac.deliver(text, speech, screen, s)   # メールを設定していれば、詳しい説明はメールで
    WEB_TURNS.append({"t": time.time(), "heard": text, "reply": speech, "screen": screen, "mail": mail, "web": True})
    del WEB_TURNS[:-10]
    os.makedirs(WEB_AUDIO, exist_ok=True)
    for f in os.listdir(WEB_AUDIO):      # 古い読み上げ・録音は消す
        p = os.path.join(WEB_AUDIO, f)
        try:
            if time.time() - os.path.getmtime(p) > 600:
                shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        except OSError:
            pass
    where = s.get("web_reply") or "browser"
    tid = uuid.uuid4().hex[:10]
    tmp = os.path.join(WEB_AUDIO, "mfs-say-" + tid)   # 「mfs-say-」はラジオの後片付けの対象外の印
    os.makedirs(tmp)
    files = ac.tts_files(speech, tmp, s)
    names = []
    if where in ("browser", "both"):
        for i, f in enumerate(files):
            n = f"{tid}-{i}.mp3"
            shutil.copy(f, os.path.join(WEB_AUDIO, n))
            names.append(n)
    if where in ("pi", "both"):
        threading.Thread(target=play_on_pi, args=(files, s, tmp), daemon=True).start()
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"heard": text, "reply": speech, "screen": screen, "mail": mail, "audio": names, "pi": where in ("pi", "both")}


_PI_PLAY = threading.Lock()


def play_on_pi(files, s, tmp=None):
    """ブラウザで聞いた答えを、Pi のスピーカー(このカードの設定)で鳴らす。"""
    import radio
    with _PI_PLAY:
        duck = s.get("duck_radio", True)
        if duck:
            radio.duck(True)
        try:
            for f in files:
                subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", f, "-ac", "2", "-ar", "48000",
                                "-f", "alsa", s.get("speaker") or "default"], timeout=180, capture_output=True)
        finally:
            if duck:
                radio.duck(False)
            if tmp:
                shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- ブラウザで聞き取りを続ける(画面を開いている間だけ)
STREAM = os.path.join(KIT_DIR, "tools", "mfs-ww-stream")


def stream_session(ws, fmt):
    """ws: term.WS。ブラウザのマイクの音を受けて、呼びかけ → 質問 → 答えを返す。"""
    if not installed():
        ws.send(json.dumps({"t": "error", "msg": "先に AI アシスタントを ON にしてください"}), 1)
        return ws.close()
    s = ac.settings()
    os.makedirs(WEB_AUDIO, exist_ok=True)
    sid = uuid.uuid4().hex[:8]
    pause = os.path.join(RUN, f"ws-{sid}.pause")
    proc = subprocess.Popen([os.path.join(VENV, "bin", "python"), STREAM, "--fmt", "webm" if fmt == "webm" else "mulaw",
                             "--ident", s.get("wakeword") or "builtin:hey_jarvis", "--threshold", str(s.get("threshold") or 0.6),
                             "--pause", pause, "--out", WEB_AUDIO],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env={**os.environ, "MFS_KIT_DIR": KIT_DIR})

    def events():
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            e = ev.get("e")
            if e in ("ready", "hit", "none"):
                ws.send(json.dumps({"t": e, "label": ev.get("label", "")}, ensure_ascii=False), 1)
            elif e == "utt":
                ws.send(json.dumps({"t": "think"}), 1)
                try:
                    with open(ev["path"], "rb") as f:
                        r = talk(f.read(), "audio/wav")
                    ws.send(json.dumps({"t": "answer", **r}, ensure_ascii=False), 1)
                    if not r.get("audio"):        # ブラウザで鳴らさないときは、すぐ聞き取りに戻る
                        _unpause(pause)
                except Exception as x:  # noqa: BLE001
                    ws.send(json.dumps({"t": "error", "msg": str(x)}, ensure_ascii=False), 1)
                    _unpause(pause)
                finally:
                    try:
                        os.remove(ev["path"])
                    except OSError:
                        pass
        err = proc.stderr.read().decode("utf-8", "replace")[-300:]
        if proc.wait() != 0 and err:
            ws.send(json.dumps({"t": "error", "msg": "聞き取りが止まりました: " + err}, ensure_ascii=False), 1)
        ws.close()
    threading.Thread(target=events, daemon=True).start()
    try:
        while not ws.closed:
            op, data = ws.recv()
            if op == 8:
                break
            if op == 1:                 # 文字:操作
                if data == b"resume":
                    _unpause(pause)
                continue
            try:
                proc.stdin.write(data)
                proc.stdin.flush()
            except OSError:
                break
    except ConnectionError:
        pass
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        _unpause(pause)
        ws.closed = True


def _unpause(path):
    try:
        os.remove(path)
    except OSError:
        pass


def web_audio_path(name):
    if not re.fullmatch(r"[0-9a-f]{10}-\d+\.mp3", name or ""):
        return None
    p = os.path.join(WEB_AUDIO, name)
    return p if os.path.isfile(p) else None


def start():
    def loop():
        time.sleep(30)
        while True:
            try:
                if module_cfg(load_config(), "assistant")["enabled"]:
                    ws.watch()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(60)
    threading.Thread(target=loop, daemon=True).start()
