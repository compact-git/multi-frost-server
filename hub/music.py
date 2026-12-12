"""音楽(Music Assistant)。NAS の曲を、Pi のスピーカー(Squeezelite)や開いている端末で聴く。

Music Assistant 自体は Docker(modules/music/compose.yml)。Pi のスピーカーは Squeezelite で、
「Pi の音声出力」の標準の音声出力先(mfs_out)から鳴らす。
"""
import os
import shutil
import subprocess

from core import load_config, module_cfg, run

UNIT = "mfs-squeezelite"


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
