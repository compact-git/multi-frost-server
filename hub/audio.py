"""Pi の音声出力:Pi から音を出す仕組みをまとめる(標準の音声出力先・AirPlay・Bluetooth)。

- 標準の音声出力先は ALSA の「mfs_out」という名前にまとめる。HDMI 以外(USB・3.5mm)は dmix で
  いくつもの音を同時に鳴らせる(ラジオ・音楽・AirPlay・Bluetooth が取り合わない)。HDMI は混ぜられないので直接。
- AirPlay の受け手は shairport-sync、Bluetooth の受け手は bluealsa(A2DP)+ bluealsa-aplay。
  ペアリングは bt-agent(暗証番号なしで受け付ける)。受け付けるのは「ペアリングを受け付ける」を押した 2 分間だけ。
"""
import os
import re
import shutil
import socket
import subprocess
import threading
import time

from core import load_config, module_cfg, run

ALSA_CONF = "/etc/alsa/conf.d/60-mfs-out.conf"
SHAIRPORT_CONF = "/etc/shairport-sync.conf"
APT = ["alsa-utils", "shairport-sync", "bluez", "bluez-tools"]
APT_OPTIONAL = ["bluez-alsa-utils"]
UNITS = {"btsink": "mfs-btsink", "btagent": "mfs-btagent"}
PAIR = {"until": 0}


def settings(cfg=None):
    s = module_cfg(cfg or load_config(), "audio")["settings"]
    return {"device": s.get("device", ""), "name": (s.get("name") or default_name()).strip()[:40],
            "airplay": bool(s.get("airplay", True)), "bluetooth": bool(s.get("bluetooth", True)),
            "tv_audio": s.get("tv_audio", "hdmi")}


def default_name():
    h = socket.gethostname()
    return "Multi Frost" if h in ("raspberrypi", "localhost", "") else h


def enabled(cfg=None):
    return module_cfg(cfg or load_config(), "audio")["enabled"]


# ---------------------------------------------------------------- 標準の音声出力先(mfs_out)
def devices():
    import radio
    return radio.audio_devices(shared=False)


def _pick_device(dev):
    """空なら、USB の機器 → 3.5mm → HDMI の順に選ぶ。"""
    devs = devices()
    if dev and any(d["id"] == dev for d in devs):
        return dev
    usb = [d for d in devs if "usb" in d["name"].lower() or "USB" in d["name"]]
    plain = [d for d in devs if not d["id"].startswith("hdmi:")]
    return (usb or plain or devs or [{"id": "default"}])[0]["id"]


def write_alsa(cfg=None):
    dev = _pick_device(settings(cfg)["device"])
    m = re.search(r"CARD=([^,]+)", dev)
    card = m.group(1) if m else "0"
    if dev.startswith("hdmi:") or not m:   # HDMI は混ぜられない(そのまま渡す)
        text = f'pcm.mfs_out {{\n    type plug\n    slave.pcm "{dev}"\n}}\n'
    else:
        text = f"""pcm.mfs_out {{
    type plug
    slave.pcm "mfs_dmix"
}}
pcm.mfs_dmix {{
    type dmix
    ipc_key 5151
    ipc_perm 0666
    slave {{
        pcm "hw:CARD={card},DEV=0"
        rate 48000
        period_size 1024
        buffer_size 8192
    }}
}}
ctl.mfs_out {{
    type hw
    card "{card}"
}}
"""
    os.makedirs(os.path.dirname(ALSA_CONF), exist_ok=True)
    head = "# Multi Frost Server が書き出す「Pi の音声出力」(標準の音声出力先)。管理画面で変えると上書きします\n"
    with open(ALSA_CONF, "w", encoding="utf-8") as f:
        f.write(head + text)
    return dev


def out_device(cfg=None):
    """ほかの機能が「標準の音声出力先」で鳴らすときの ALSA の名前。"""
    return "mfs_out" if enabled(cfg) and os.path.exists(ALSA_CONF) else "default"


def tv_audio_device(cfg=None):
    """Pi のテレビ(HDMI)で映すときの音の出し先(mpv 用)。"""
    s = settings(cfg)
    if s["tv_audio"] == "speaker" and enabled(cfg):
        return "alsa/mfs_out"
    hd = connected_hdmi() or next((d["id"] for d in devices() if d["id"].startswith("hdmi:")), "")
    return f"alsa/{hd}" if hd else "auto"


def connected_hdmi():
    """テレビがつながっている HDMI 端子の音の出し先。Pi 4/5 は HDMI が 2 つあり、音は映像と同じ端子からしか出ない。
    /sys/class/drm の HDMI-A-1 / HDMI-A-2 が vc4hdmi0 / vc4hdmi1 に当たる。わからなければ空。"""
    import glob
    hdmis = [d["id"] for d in devices() if d["id"].startswith("hdmi:")]
    for path in sorted(glob.glob("/sys/class/drm/card*-HDMI-A-*/status")):
        try:
            with open(path, encoding="utf-8") as f:
                if f.read().strip() != "connected":
                    continue
        except OSError:
            continue
        n = int(re.search(r"HDMI-A-(\d+)", path).group(1)) - 1
        for d in hdmis:
            if re.search(rf"CARD=vc4hdmi{n},", d):
                return d
    return ""


# ---------------------------------------------------------------- USB スピーカーの音量
# USB のスピーカーは、Linux では再生の音量が 0% や消音で始まることがある(Windows は自分で整えるので鳴る)。
# エラーにならずに無音になるので、鳴らす前に 0% / 消音なら上げておく(利用者が下げた音量は触らない)
_WOKE = {}


def _card_of(dev):
    if dev in ("mfs_out", "default", "", None):
        try:
            dev = _pick_device(settings()["device"]) if enabled() else ""
        except Exception:  # noqa: BLE001
            return ""
    if not dev or dev.startswith(("hdmi:", "bluealsa")):
        return ""
    m = re.search(r"CARD=([^,]+)", dev)
    return m.group(1) if m else ""


def wake_volume(dev, level="80%"):
    """dev(plughw:CARD=… / mfs_out など)のカードの再生の音量が 0% か消音なら上げる。何をしたかを返す。"""
    card = _card_of(dev)
    if not card or not shutil.which("amixer") or time.time() - _WOKE.get(card, 0) < 60:
        return []
    _WOKE[card] = time.time()
    try:
        r = subprocess.run(["amixer", "-c", card, "scontents"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return []
    done = []
    for block in re.split(r"(?m)^Simple mixer control ", r.stdout)[1:]:
        m = re.match(r"'([^']+)',(\d+)", block)
        if not m or "pvolume" not in block and "pswitch" not in block:
            continue
        ctl = f"{m.group(1)},{m.group(2)}"
        lines = [ln for ln in block.splitlines() if "Playback" in ln and "[" in ln]
        pcts = [int(x) for ln in lines for x in re.findall(r"\[(\d+)%\]", ln)]
        off = any("[off]" in ln for ln in lines)
        args = []
        if "pvolume" in block and pcts and max(pcts) == 0:
            args.append(level)
        if off:
            args.append("unmute")
        if args:
            subprocess.run(["amixer", "-q", "-c", card, "sset", ctl, *args], capture_output=True, timeout=5)
            done.append(f"{card} {m.group(1)} {' '.join(args)}")
    if done:
        subprocess.run(["alsactl", "store", card], capture_output=True, timeout=10)   # 再起動後もそのまま
    return done


_PREFER = ("Master", "PCM", "Speaker", "Headphone", "Digital")


def _volume_ctl(card):
    """そのカードで、再生の音量を変えられる部品(名前, 今の %)を 1 つ選ぶ。"""
    r = subprocess.run(["amixer", "-c", card, "scontents"], capture_output=True, text=True, timeout=5)
    found = []
    for block in re.split(r"(?m)^Simple mixer control ", r.stdout)[1:]:
        m = re.match(r"'([^']+)',(\d+)", block)
        if not m or "pvolume" not in block:
            continue
        pcts = [int(x) for ln in block.splitlines() if "Playback" in ln for x in re.findall(r"\[(\d+)%\]", ln)]
        found.append((f"{m.group(1)},{m.group(2)}", m.group(1), max(pcts) if pcts else 0))
    found.sort(key=lambda x: _PREFER.index(x[1]) if x[1] in _PREFER else len(_PREFER))
    return found[0] if found else None


def get_volume(dev):
    card = _card_of(dev)
    if not card or not shutil.which("amixer"):
        return {"ok": False, "reason": "hdmi" if (dev or "").startswith("hdmi:") else "none"}
    c = _volume_ctl(card)
    return {"ok": True, "card": card, "control": c[1], "pct": c[2]} if c else {"ok": False, "reason": "none"}


def set_volume(dev, pct):
    card = _card_of(dev)
    c = _volume_ctl(card) if card and shutil.which("amixer") else None
    if not c:
        raise RuntimeError("この出力先は、ここでは音量を変えられません(HDMI はテレビ側で調整してください)")
    pct = max(5, min(100, int(float(pct))))   # 0% は「鳴らす前に上げる」と食い違うので 5% まで
    subprocess.run(["amixer", "-q", "-c", card, "sset", c[0], f"{pct}%", "unmute"], capture_output=True, timeout=5)
    subprocess.run(["alsactl", "store", card], capture_output=True, timeout=10)   # 再起動後もそのまま
    _WOKE[card] = time.time()
    return get_volume(dev)


def test_speaker():
    wake_volume(out_device())
    r = subprocess.run(["speaker-test", "-D", out_device(), "-t", "sine", "-f", "660", "-l", "1", "-p", "1"],
                       capture_output=True, text=True, timeout=15)
    if r.returncode != 0:
        raise RuntimeError("鳴らせませんでした: " + (r.stderr or r.stdout)[-200:])
    return {"ok": True}


# ---------------------------------------------------------------- AirPlay(shairport-sync)
def write_shairport(cfg=None):
    s = settings(cfg)
    port = os.environ.get("MFS_PORT", "80")
    hook = (f"/usr/bin/curl -s -m 5 -X POST -H 'X-MFS: 1' "
            f"http://127.0.0.1:{port}/api/internal/audio-start?src=airplay")
    name = s["name"].replace('"', "")
    text = f"""// Multi Frost Server が書き出す AirPlay の設定。管理画面で変えると上書きします
general = {{
    name = "{name}";
    output_backend = "alsa";
}};
alsa = {{
    output_device = "mfs_out";
}};
sessioncontrol = {{
    run_this_before_play_begins = "{hook}";
    wait_for_completion = "no";
}};
"""
    with open(SHAIRPORT_CONF, "w", encoding="utf-8") as f:
        f.write(text)


# ---------------------------------------------------------------- Bluetooth(A2DP の受け手)
def write_bt_units():
    aplay = shutil.which("bluealsa-aplay") or "/usr/bin/bluealsa-aplay"
    agent = shutil.which("bt-agent") or "/usr/bin/bt-agent"
    with open(f"/etc/systemd/system/{UNITS['btsink']}.service", "w", encoding="utf-8") as f:
        f.write(f"""[Unit]
Description=Multi Frost Server Bluetooth speaker (A2DP sink)
After=bluealsa.service sound.target
Requires=bluealsa.service

[Service]
ExecStart={aplay} --profile-a2dp -D mfs_out
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
""")
    with open(f"/etc/systemd/system/{UNITS['btagent']}.service", "w", encoding="utf-8") as f:
        f.write(f"""[Unit]
Description=Multi Frost Server Bluetooth pairing agent (no PIN)
After=bluetooth.service
Requires=bluetooth.service

[Service]
ExecStart={agent} -c NoInputNoOutput
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
""")


def _bt(*args, timeout=10):
    try:
        return subprocess.run(["bluetoothctl", *args], capture_output=True, text=True, timeout=timeout).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""


def pairing_open(seconds=120):
    """「ペアリングを受け付ける」:決まった時間だけ、スマホの一覧に Pi が出るようにする。"""
    if not (enabled() and settings()["bluetooth"]):
        raise RuntimeError("Bluetooth で受ける設定が OFF です")
    _bt("power", "on")
    _bt("system-alias", settings()["name"])
    _bt("discoverable-timeout", str(seconds))
    _bt("pairable", "on")
    _bt("discoverable", "on")
    PAIR["until"] = time.time() + seconds

    def watch():
        while time.time() < PAIR["until"]:
            for mac in re.findall(r"Device ([0-9A-F:]{17})", _bt("devices", "Paired")):
                _bt("trust", mac)          # 次からは選ぶだけでつながるように
            time.sleep(3)
        _bt("discoverable", "off")
        PAIR["until"] = 0
    threading.Thread(target=watch, daemon=True).start()
    return {"ok": True, "seconds": seconds}


def pairing_left():
    return max(0, int(PAIR["until"] - time.time()))


# ---------------------------------------------------------------- 導入・反映
def install(job):
    job.write("Pi の音声出力に必要なものを入れます(AirPlay・Bluetooth)")
    run("DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends " + " ".join(APT), job)
    for p in APT_OPTIONAL:
        rc, _ = run(f"DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends {p}", job, check=False)
        if rc != 0:
            job.write(f"WARN: {p} を入れられませんでした(Bluetooth で受ける機能は使えません)")
    apply(job)


def apply(job=None):
    """設定を書き出して、各サービスを ON/OFF する。"""
    cfg = load_config()
    s = settings(cfg)
    dev = write_alsa(cfg)
    if job:
        job.write(f"標準の音声出力先: {dev}")
    for x in wake_volume(dev):
        if job:
            job.write(f"音量が 0% / 消音だったので上げました: {x}")
    write_shairport(cfg)
    if shutil.which("bluealsa"):
        import assistant
        assistant.setup_bluealsa()          # A2DP(受ける)も受け持たせる
        write_bt_units()
    subprocess.run(["systemctl", "daemon-reload"], capture_output=True)

    def svc(unit, on):
        subprocess.run(["systemctl", "enable" if on else "disable", "--now", unit], capture_output=True)
        if on:
            subprocess.run(["systemctl", "restart", unit], capture_output=True)
    svc("shairport-sync", s["airplay"])
    bt_ok = bool(shutil.which("bluealsa-aplay"))
    svc(UNITS["btsink"], s["bluetooth"] and bt_ok)
    svc(UNITS["btagent"], s["bluetooth"] and bt_ok)
    if s["bluetooth"]:
        _bt("system-alias", s["name"])
    # 標準の音声出力先を使う機能(音楽)も、新しい出し先で鳴らし直す
    subprocess.run(["systemctl", "try-restart", "mfs-squeezelite", "mfs-jfshim"], capture_output=True)


def uninstall(job):
    for u in ("shairport-sync", UNITS["btsink"], UNITS["btagent"]):
        subprocess.run(["systemctl", "disable", "--now", u], capture_output=True)
    for u in UNITS.values():
        try:
            os.remove(f"/etc/systemd/system/{u}.service")
        except FileNotFoundError:
            pass
    try:
        os.remove(ALSA_CONF)
    except FileNotFoundError:
        pass
    subprocess.run(["systemctl", "daemon-reload"], capture_output=True)
    job.write("止めました(入れたパッケージはそのままです)")


def _active(unit):
    return _is_active(unit)


def status(cfg=None):
    s = settings(cfg)
    bt = []
    try:
        import game
        bt = [d for d in game.bt_status().get("devices", []) if d.get("audio") or not d.get("gamepad")]
    except Exception:  # noqa: BLE001
        pass
    return {"settings": s, "devices": devices(), "device_used": _pick_device(s["device"]),
            "airplay_active": _active("shairport-sync"), "bt_active": _active(UNITS["btsink"]),
            "bt_ok": bool(shutil.which("bluealsa-aplay")), "bt_devices": bt, "pairing_left": pairing_left()}


def _is_active(unit):
    try:
        return subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True,
                              timeout=10).stdout.strip() == "active"
    except (OSError, subprocess.SubprocessError):
        return False
