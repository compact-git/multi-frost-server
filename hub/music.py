"""音楽(Music Assistant)。NAS の曲を、Pi のスピーカー(Squeezelite)や開いている端末で聴く。

Music Assistant 自体は Docker(modules/music/compose.yml)。Pi のスピーカーは Squeezelite で、
「Pi の音声出力」の標準の音声出力先(mfs_out)から鳴らす。
"""
import json
import os
import re
import shutil
import subprocess
import urllib.request

from core import load_config, module_cfg, run

UNIT = "mfs-squeezelite"
MA_CONTAINER = "mfs-music-assistant"
POT_CONTAINER = "mfs-music-pot"
POT_URL = "http://127.0.0.1:4416"


# ------------------------------------------------------------------ YouTube Music の PO Token サーバー
# Music Assistant は YouTube Music を足すときに、PO Token の部品(bgutil-ytdlp-pot-provider)を最新に入れ、
# 127.0.0.1:4416 のサーバーに問い合わせる。部品とサーバーの版が食い違うと動かないので、見張りが合わせる。
def pot_image(cfg=None):
    from core import VERSIONS
    tag = module_cfg(cfg or load_config(), "music")["settings"].get("pot_tag") or "latest"
    return f"{VERSIONS.get('POT_IMAGE_REPO', 'brainicism/bgutil-ytdlp-pot-provider')}:{tag}"


def env(cfg):
    """compose に渡す値(Music Assistant と PO Token サーバーの image)。"""
    from core import VERSIONS
    return {"MUSIC_ASSISTANT_IMAGE": VERSIONS["MUSIC_ASSISTANT_IMAGE"], "POT_IMAGE": pot_image(cfg)}


def plugin_version():
    """Music Assistant の中に入っている PO Token の部品の版(まだ入っていなければ "")。"""
    r = subprocess.run(["docker", "exec", MA_CONTAINER, "sh", "-c",
                        "find / -xdev -maxdepth 8 -type d -name 'bgutil_ytdlp_pot_provider-*.dist-info' 2>/dev/null | head -1"],
                       capture_output=True, text=True, timeout=90)
    m = re.search(r"bgutil_ytdlp_pot_provider-([0-9][0-9A-Za-z.]*)\.dist-info", r.stdout)
    return m.group(1) if m else ""


def server_version():
    try:
        with urllib.request.urlopen(POT_URL + "/ping", timeout=5) as r:
            return str(json.loads(r.read().decode() or "{}").get("version") or "")
    except Exception:  # noqa: BLE001
        return ""


def pot_sync():
    """部品とサーバーの版が違えば、サーバーを部品と同じ版にする(版の付いた image が無ければ latest のまま)。"""
    import modules
    from core import save_config
    cfg = load_config()
    if not module_cfg(cfg, "music")["enabled"]:
        return
    plug = plugin_version()
    if not plug:
        return
    srv = server_version()
    st = module_cfg(cfg, "music")["settings"]
    if srv == plug or (st.get("pot_tag") == plug and srv):
        return
    st["pot_tag"] = plug
    save_config(cfg)
    try:
        modules.ensure_image(None, pot_image(cfg))
    except Exception:  # noqa: BLE001
        st["pot_tag"] = ""       # その版の image が無い → latest に戻す
        save_config(cfg)
    modules.write_env("music", {**modules.common_env(cfg, "music"), **env(cfg)})
    modules.compose(None, "music", "up", "-d", "po-token")
    subprocess.run(["logger", "-t", "mfs-music", f"PO Token server {srv or '?'} -> {pot_image(cfg)} (plugin {plug})"],
                   capture_output=True)


def pot_watch():
    """起動の 3 分後と、30 分ごとに版を合わせる(YouTube Music を足したとき・Music Assistant の更新のあと)。"""
    import threading
    import time

    def loop():
        time.sleep(180)
        while True:
            try:
                pot_sync()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(1800)
    threading.Thread(target=loop, daemon=True).start()


def pot_status():
    r = subprocess.run(["docker", "inspect", "-f", "{{.State.Status}}", POT_CONTAINER], capture_output=True, text=True)
    return {"state": r.stdout.strip() or "none", "version": server_version(), "url": POT_URL}



def settings(cfg=None):
    s = module_cfg(cfg or load_config(), "music")["settings"]
    return {"dirs": [d for d in (s.get("dirs") or []) if isinstance(d, str) and d.startswith("/")]}


def write_unit():
    import audio
    sq = shutil.which("squeezelite") or "/usr/bin/squeezelite"
    name = audio.settings()["name"]
    with open(f"/etc/systemd/system/{UNIT}.service", "w", encoding="utf-8") as f:
        f.write(f"""[Unit]
Description=Multi Frost Server Pi speaker for Music Assistant (Squeezelite)
After=sound.target network-online.target

[Service]
ExecStart={sq} -n "{name}" -o {audio.out_device()} -s 127.0.0.1 -C 5
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
""")
    subprocess.run(["systemctl", "daemon-reload"], capture_output=True)


def install_host(job):
    run("DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends squeezelite", job)
    # Debian の squeezelite の自動起動は止める(キットの設定で、名前と出し先を決めて動かす)
    subprocess.run(["systemctl", "disable", "--now", "squeezelite"], capture_output=True)
    write_unit()
    run(["systemctl", "enable", "--now", UNIT], job, check=False)
    subprocess.run(["systemctl", "restart", UNIT], capture_output=True)


def uninstall_host():
    subprocess.run(["systemctl", "disable", "--now", UNIT], capture_output=True)
    try:
        os.remove(f"/etc/systemd/system/{UNIT}.service")
    except FileNotFoundError:
        pass
    subprocess.run(["systemctl", "daemon-reload"], capture_output=True)


def status(cfg=None):
    return {"dirs": settings(cfg)["dirs"],
            "speaker_active": _is_active(UNIT)}


def _is_active(unit):
    try:
        return subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True,
                              timeout=10).stdout.strip() == "active"
    except (OSError, subprocess.SubprocessError):
        return False
