"""Pi のテレビ(HDMI)に映す:地デジ(EPGStation)の番組と録画を mpv で再生する。
Jellyfin の動画は Jellyfin MPV Shim(Jellyfin アプリの「再生先」に Pi が出る)で映す。

HDMI の取り合い:レトロゲーム・この再生・Jellyfin MPV Shim は、先に使っているほうを優先する
(あとから使おうとしたほうに「使用中」と返す)。
"""
import glob
import json
import os
import shutil
import socket
import subprocess
import threading
import time

from core import STATE_DIR, is_pi5, load_config, module_cfg, run

SOCK = "/run/mfs-pitv.sock"
P = {"proc": None, "what": None}
LOCK = threading.Lock()
EPG = "http://127.0.0.1:8888/api"


# ---------------------------------------------------------------- HDMI を使っているのはだれか
def _drm_users():
    """/dev/dri/card* を開いているプロセス(コマンド名)。"""
    cards = {os.path.realpath(p) for p in glob.glob("/dev/dri/card*")}
    users = set()
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                try:
                    if os.path.realpath(f"/proc/{pid}/fd/{fd}") in cards:
                        with open(f"/proc/{pid}/comm", encoding="utf-8") as f:
                            users.add((int(pid), f.read().strip()))
                        break
                except OSError:
                    continue
        except OSError:
            continue
    return users


def busy(exclude=None):
    """HDMI を使っているもの:game / pitv / jellyfin / None"""
    try:
        import game
        if exclude != "game" and game.installed() and game.is_on():
            return "game"
    except Exception:  # noqa: BLE001
        pass
    if exclude != "pitv" and playing():
        return "pitv"
    if exclude != "jellyfin":
        jf = shim_pid()
        if jf and any(pid == jf for pid, _ in _drm_users()):
            return "jellyfin"
    return None


BUSY_MSG = {"game": "レトロゲームがテレビを使っています(電源を OFF にしてから)",
            "pitv": "地デジ・録画をテレビで再生しています(止めてから)",
            "jellyfin": "Jellyfin の動画をテレビで再生しています(止めてから)"}


def free(what):
    """HDMI を使っているものを止める(家族向けのページの「止めて使う」)。"""
    if what == "game":
        import game
        return game.power(False)
    if what == "pitv":
        return stop()
    if what == "jellyfin":
        # Jellyfin MPV Shim を起動し直すと、再生が止まる(Jellyfin の再生先には、すぐ戻る)
        subprocess.run(["systemctl", "restart", SHIM_UNIT], capture_output=True, timeout=30)
        return {"ok": True}
    raise RuntimeError("止めるものがわかりません")


# ---------------------------------------------------------------- mpv(地デジ・録画)
def installed():
    return bool(shutil.which("mpv"))


def install(job):
    run("DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends mpv", job)


def playing():
    p = P["proc"]
    return bool(p and p.poll() is None)


def _ipc(*cmd):
    try:
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(2)
        s.connect(SOCK)
        s.sendall((json.dumps({"command": list(cmd)}) + "\n").encode())
        data = s.recv(65536).decode("utf-8", "replace")
        s.close()
        for line in data.splitlines():
            j = json.loads(line)
            if "error" in j:
                return j
    except (OSError, ValueError):
        return None
    return None


def _get(prop):
    r = _ipc("get_property", prop)
    return r.get("data") if r and r.get("error") == "success" else None


def stop():
    with LOCK:
        p = P["proc"]
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        P["proc"], P["what"] = None, None
    return status()


def play(kind, ident, title=""):
    """kind: live(チャンネル ID)/ recorded(録画の動画ファイル ID)"""
    if not installed():
        raise RuntimeError("テレビに映す機能がまだ入っていません(管理画面の地デジのカードで ON にしてください)")
    b = busy(exclude="pitv")
    if b:
        raise RuntimeError(BUSY_MSG[b])
    import audio
    import radio
    if kind == "live":
        mode = 0 if is_pi5() else 1      # Pi 5 は無変換(MPEG-2 を CPU で)、Pi 4 は 720p(H.264 をハードウェアで)
        url = f"{EPG}/streams/live/{int(ident)}/m2ts?mode={mode}"
    else:
        url = f"{EPG}/videos/{int(ident)}"
    stop()
    if audio.tv_audio_device().endswith("mfs_out") is False:
        radio.local_stop()                # HDMI の音を使うので、ラジオの Pi 再生は止める
    args = ["mpv", "--no-terminal", "--fs", "--vo=gpu", "--gpu-context=drm", "--hwdec=auto-safe",
            "--deinterlace=yes", f"--audio-device={audio.tv_audio_device()}", f"--input-ipc-server={SOCK}",
            "--cache=yes", "--demuxer-max-bytes=64MiB", "--force-seekable=yes", "--idle=no", url]
    with LOCK:
        P["proc"] = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.PIPE)
        P["what"] = {"kind": kind, "id": ident, "title": title, "t": time.time()}
    time.sleep(1.5)
    if not playing():
        err = P["proc"].stderr.read().decode("utf-8", "replace")[-300:] if P["proc"] else ""
        P["proc"] = None
        raise RuntimeError("テレビに映せませんでした: " + err)
    return status()


def control(action, value=None):
    if not playing():
        return status()
    if action == "pause":
        _ipc("cycle", "pause")
    elif action == "seek":
        _ipc("seek", float(value or 0), "relative")
    elif action == "volume":
        _ipc("set_property", "volume", max(0, min(130, int(value or 80))))
    return status()


def status():
    on = playing()
    return {"playing": on, "what": P["what"] if on else None,
            "paused": bool(_get("pause")) if on else False, "volume": _get("volume") if on else None,
            "pos": _get("time-pos") if on else None, "dur": _get("duration") if on else None,
            "busy": busy(exclude="pitv"), "installed": installed()}


def epg(path):
    import urllib.request
    with urllib.request.urlopen(EPG + path, timeout=15) as r:
        return json.loads(r.read().decode("utf-8") or "null")


def channels():
    return [{"id": c["id"], "name": c.get("name", ""), "type": c.get("channelType", "")} for c in (epg("/channels") or [])]


def recorded(limit=40):
    out = []
    for r in (epg(f"/recorded?isHalfWidth=true&limit={limit}&offset=0") or {}).get("records", []):
        files = r.get("videoFiles") or []
        f = next((v for v in files if v.get("type") == "encoded"), None) or next((v for v in files if v.get("type") == "ts"), None)
        if f and not r.get("isRecording"):
            out.append({"id": f["id"], "name": r.get("name", ""), "startAt": r.get("startAt"),
                        "channel": r.get("channelId")})
    return out


# ---------------------------------------------------------------- Jellyfin MPV Shim(Jellyfin アプリの「再生先」)
SHIM_VENV = "/opt/mfs-jfshim"
SHIM_HOME = os.path.join(STATE_DIR, "jfshim")
SHIM_UNIT = "mfs-jfshim"


def shim_installed():
    return os.path.exists(os.path.join(SHIM_VENV, "bin", "jellyfin-mpv-shim"))


def shim_pid():
    try:
        r = subprocess.run(["systemctl", "show", "-p", "MainPID", "--value", SHIM_UNIT], capture_output=True, text=True)
        return int(r.stdout.strip()) or None
    except (OSError, ValueError):
        return None


def _shim_conf(name):
    import audio
    os.makedirs(SHIM_HOME, exist_ok=True)
    conf = os.path.join(SHIM_HOME, "conf.json")
    try:
        with open(conf, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        c = {}
    # 名前は Jellyfin への通信の見出し(HTTP ヘッダー)にそのまま入るので、日本語などは % で表す
    # (そのままだと latin-1 で送れずログインに失敗する。Jellyfin 側で元の文字に戻して表示される)
    from urllib.parse import quote
    pname = name if name.isascii() else quote(name, safe=" ")
    # hwdec は Shim 3.x が受け付ける値(no / auto / auto-copy / over-1080p)にする
    c.update({"player_name": pname, "enable_gui": False, "fullscreen": True, "mpv_ext": False,
              "hwdec": "auto"})
    with open(conf, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=2)
    with open(os.path.join(SHIM_HOME, "mpv.conf"), "w", encoding="utf-8") as f:
        f.write("# Multi Frost Server が書き出す(Pi のテレビに映す)\nvo=gpu\ngpu-context=drm\nfs=yes\n"
                f"deinterlace=yes\naudio-device={audio.tv_audio_device()}\n")


def shim_setup(job, server, username, password, name):
    """Jellyfin の「再生先」に Pi を出す:mpv と Jellyfin MPV Shim を入れ、指定のアカウントでログインしておく。"""
    run("DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends mpv libmpv2 python3-venv", job)
    if not shim_installed():
        run(["python3", "-m", "venv", SHIM_VENV], job)
        # piwheels(Raspberry Pi OS の既定の取得先)は途中で切れることがあるので、やり直しを付け、
        # それでも失敗したら piwheels を使わず PyPI から入れ直す(jellyfin-mpv-shim は Pi 専用の部品ではない)
        pip = os.path.join(SHIM_VENV, "bin", "pip")
        opts = ["install", "--no-cache-dir", "--retries", "10", "--timeout", "60", "jellyfin-mpv-shim"]
        try:
            run([pip] + opts, job)
        except RuntimeError:
            job.write("piwheels から取れなかったので、PyPI から入れ直します…")
            run([pip] + opts, job, env=dict(os.environ, PIP_CONFIG_FILE=os.devnull))
    _shim_conf(name)
    subprocess.run(["systemctl", "stop", SHIM_UNIT], capture_output=True)
    # ログインできたかは出力の文言で見る(英語に固定)。3.x 以降は資格情報を cred.json ではなく
    # users.json に書くため、cred.json の更新だけを見ていると成功しても失敗扱いになっていた
    OK_MSGS = ("Successfully added server", "Successfully updated server credentials")
    NG_MSGS = ("Adding server failed", "Updating server credentials failed")
    job.write("Jellyfin にログインしています…")
    env = dict(os.environ, LANGUAGE="en", LC_ALL="C.UTF-8", LANG="C.UTF-8")
    p = subprocess.Popen([os.path.join(SHIM_VENV, "bin", "jellyfin-mpv-shim"), "--config", SHIM_HOME,
                          "--server", server, "--username", username, "--password", password],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    lines = []
    reader = threading.Thread(target=lambda: [lines.append(l.decode("utf-8", "replace")) for l in p.stdout], daemon=True)
    reader.start()
    ok = False
    for _ in range(60):
        time.sleep(1)
        text = "".join(lines)
        if any(m in text for m in OK_MSGS):
            ok = True
            time.sleep(2)
            break
        if any(m in text for m in NG_MSGS) or p.poll() is not None:
            break
    p.terminate()
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p.kill()
    reader.join(timeout=3)
    out = "".join(lines)
    if not ok:
        # 原因が追えるよう、警告・エラーの行と最後の部分をログに出す(パスワードは出さない)
        keys = ("WARNING", "ERROR", "CRITICAL", "Traceback", "Error", "failed")
        important = [l.rstrip() for l in out.splitlines() if any(k in l for k in keys)]
        detail = "\n".join(important[-15:]) + "\n----\n" + out[-800:]
        raise RuntimeError("Jellyfin にログインできませんでした(ユーザー名・パスワードを確かめてください)\n"
                           + (detail.replace(password, "****") if password else detail))
    write_shim_unit()
    run(["systemctl", "enable", "--now", SHIM_UNIT], job, check=False)
    job.write(f"できました。Jellyfin(スマホのアプリやブラウザ)で見たい作品を開き、画面の右上にあるキャストのボタン"
              f"(四角に電波のマーク)を押すと、再生先の一覧に「{name}」が出ます。選ぶと Pi のテレビで再生されます")


def write_shim_unit():
    with open(f"/etc/systemd/system/{SHIM_UNIT}.service", "w", encoding="utf-8") as f:
        f.write(f"""[Unit]
Description=Multi Frost Server Jellyfin MPV Shim (Pi TV)
After=network-online.target sound.target
Wants=network-online.target

[Service]
Environment=HOME={SHIM_HOME}
ExecStart={SHIM_VENV}/bin/jellyfin-mpv-shim --config {SHIM_HOME}
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
""")
    subprocess.run(["systemctl", "daemon-reload"], capture_output=True)


def shim_off():
    subprocess.run(["systemctl", "disable", "--now", SHIM_UNIT], capture_output=True)


def shim_status():
    return {"installed": shim_installed(),
            "active": _is_active(SHIM_UNIT),
            "logged_in": os.path.exists(os.path.join(SHIM_HOME, "cred.json"))}


def _is_active(unit):
    try:
        return subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True,
                              timeout=10).stdout.strip() == "active"
    except (OSError, subprocess.SubprocessError):
        return False
