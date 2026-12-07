"""外部 WebDAV(InfiniCLOUD など)を rclone で Pi のフォルダとしてつなぐ。

- つないだフォルダ: /srv/mfs-webdav/<名前>(Jellyfin からは /data/srv/mfs-webdav/<名前>)
- 既定は読み取り専用。一度読んだファイルは Pi にキャッシュする(再生やサムネイル作成で毎回取り直さない)
- 起動時に自動でつなぐ(systemd: mfs-webdav@<名前>.service)
"""
import os
import re
import subprocess

from core import load_config, run, save_config, sh

CONF_DIR = "/etc/multi-frost-server"
RCLONE_CONF = os.path.join(CONF_DIR, "rclone.conf")
MOUNT_ROOT = "/srv/mfs-webdav"
CACHE_DIR = "/var/cache/mfs-webdav"
UNIT = "mfs-webdav@.service"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")

UNIT_TEXT = """[Unit]
Description=Multi Frost Server WebDAV mount (%i)
After=network-online.target
Wants=network-online.target

[Service]
Type=notify
EnvironmentFile=/etc/multi-frost-server/webdav-%i.env
ExecStartPre=/bin/mkdir -p /srv/mfs-webdav/%i
ExecStart=/usr/bin/rclone mount mfs-%i: /srv/mfs-webdav/%i --config /etc/multi-frost-server/rclone.conf \\
  --allow-other $MFS_RO --vfs-cache-mode full --vfs-cache-max-size ${MFS_CACHE}G --vfs-cache-max-age 168h \\
  --dir-cache-time 1h --cache-dir /var/cache/mfs-webdav/%i --transfers 2 --checkers 4 --low-level-retries 10 \\
  --log-level NOTICE
ExecStop=/bin/fusermount3 -uz /srv/mfs-webdav/%i
Restart=on-failure
RestartSec=30

[Install]
WantedBy=multi-user.target
"""


def _entries(cfg=None):
    cfg = cfg or load_config()
    return cfg.setdefault("webdav", [])


def _obscure(password):
    p = subprocess.run(["rclone", "obscure", "-"], input=password, capture_output=True, text=True)
    if p.returncode != 0 or not p.stdout.strip():
        p = subprocess.run(["rclone", "obscure", password], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("rclone が使えません。「設定 → キットの更新」で入れ直してください")
    return p.stdout.strip()


def _write_conf(entries):
    os.makedirs(CONF_DIR, exist_ok=True)
    lines = []
    for e in entries:
        lines += [f"[mfs-{e['name']}]", "type = webdav", f"url = {e['url']}", "vendor = other",
                  f"user = {e['user']}", f"pass = {e['pass']}", ""]
    with open(RCLONE_CONF, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    os.chmod(RCLONE_CONF, 0o600)


def _write_env(e):
    with open(os.path.join(CONF_DIR, f"webdav-{e['name']}.env"), "w", encoding="utf-8") as f:
        f.write(f"MFS_RO={'--read-only' if e.get('readonly', True) else ''}\n")
        f.write(f"MFS_CACHE={int(e.get('cache_gb') or 10)}\n")


def _ensure_unit():
    path = f"/etc/systemd/system/{UNIT}"
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == UNIT_TEXT:
                return
    except FileNotFoundError:
        pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(UNIT_TEXT)
    subprocess.run(["systemctl", "daemon-reload"], capture_output=True)


def mounted(name):
    return subprocess.run(["mountpoint", "-q", os.path.join(MOUNT_ROOT, name)]).returncode == 0


def status():
    out = []
    for e in _entries():
        out.append({"name": e["name"], "url": e["url"], "user": e["user"], "readonly": e.get("readonly", True),
                    "cache_gb": e.get("cache_gb", 10), "mounted": mounted(e["name"]),
                    "path": f"/data/srv/mfs-webdav/{e['name']}",
                    "state": sh(["systemctl", "is-active", f"mfs-webdav@{e['name']}"])})
    return {"rclone": bool(sh("command -v rclone")), "entries": out}


def _recreate_viewers(job):
    """Jellyfin / Nextcloud が新しいマウントを見られるよう、動いていれば作り直す(設定は変わらない)。"""
    import modules
    cfg = load_config()
    for mid in ("media", "cloud"):
        if cfg["modules"].get(mid, {}).get("enabled") and os.path.exists(modules.env_path(mid)):
            modules.compose(job, mid, "up", "-d")


def add(job, data):
    name = (data.get("name") or "").strip().lower()
    url = (data.get("url") or "").strip()
    user = (data.get("user") or "").strip()
    password = data.get("password") or ""
    if not NAME_RE.match(name):
        raise RuntimeError("名前は半角の英小文字・数字・ハイフンで付けてください(例: infinicloud)")
    if not url.startswith("https://") and not url.startswith("http://"):
        raise RuntimeError("接続先は https:// から始まるアドレスを入れてください")
    if not url.endswith("/"):
        url += "/"
    cfg = load_config()
    entries = _entries(cfg)
    old = next((e for e in entries if e["name"] == name), None)
    if not password and not old:
        raise RuntimeError("パスワード(InfiniCLOUD はアプリパスワード)を入れてください")
    e = {"name": name, "url": url, "user": user,
         "pass": _obscure(password) if password else old["pass"],
         "readonly": bool(data.get("readonly", True)),
         "cache_gb": max(1, min(500, int(data.get("cache_gb") or 10)))}
    entries[:] = [x for x in entries if x["name"] != name] + [e]
    _write_conf(entries)
    _write_env(e)
    job.write(f"接続テスト: {url}")
    rc, out = run(["rclone", "lsd", f"mfs-{name}:", "--config", RCLONE_CONF, "--max-depth", "1",
                   "--contimeout", "15s", "--timeout", "30s", "--low-level-retries", "1"], job, check=False)
    if rc != 0:
        if "401" in out or "Unauthorized" in out:
            raise RuntimeError("認証に失敗しました。ユーザー ID(大文字・小文字の違い)とアプリパスワードを確認してください。"
                               "再発行した直後は数分待ってから試してください")
        raise RuntimeError("接続できませんでした。接続先のアドレスを確認してください")
    save_config(cfg)
    _ensure_unit()
    os.makedirs(os.path.join(MOUNT_ROOT, name), exist_ok=True)
    os.makedirs(os.path.join(CACHE_DIR, name), exist_ok=True)
    unit = f"mfs-webdav@{name}"
    run(["systemctl", "enable", unit], job, check=False)
    run(["systemctl", "restart", unit], job)
    if not mounted(name):
        raise RuntimeError("マウントできませんでした。下の記録を確認してください")
    job.write(f"つなぎました: /srv/mfs-webdav/{name}")
    _recreate_viewers(job)
    job.write(f"Jellyfin では /data/srv/mfs-webdav/{name} を、Nextcloud の外部ストレージでは /srv/mfs-webdav/{name} を指定します")


def remove(job, name):
    cfg = load_config()
    entries = _entries(cfg)
    unit = f"mfs-webdav@{name}"
    run(["systemctl", "disable", "--now", unit], job, check=False)
    entries[:] = [x for x in entries if x["name"] != name]
    _write_conf(entries)
    save_config(cfg)
    try:
        os.remove(os.path.join(CONF_DIR, f"webdav-{name}.env"))
    except FileNotFoundError:
        pass
    run(["rm", "-rf", os.path.join(CACHE_DIR, name)], job, check=False)
    try:
        os.rmdir(os.path.join(MOUNT_ROOT, name))
    except OSError:
        pass
    job.write("外しました(InfiniCLOUD 上のファイルはそのままです)")
