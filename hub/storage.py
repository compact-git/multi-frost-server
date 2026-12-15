"""機能ごとの保存先(地デジ・Nextcloud・ラジオ・メディア)。

指定しない機能は共通の保存先を使う。変更時に「今のデータも移す」を選ぶと、
機能を止めてからコピーし(古い場所のデータは残す)、新しい場所で起動し直す。
"""
import os
import subprocess
import shutil

import modules
from core import (DEFAULT_DATA_ROOT, STORAGE_MODULES, data_root, list_disks, load_config, module_cfg,
                  run, save_config)


def valid_path(path):
    path = os.path.normpath(path or "")
    ok = path == DEFAULT_DATA_ROOT or path.startswith(("/srv/", "/mnt/", "/media/"))
    if not ok or ".." in path.split("/"):
        raise RuntimeError("/srv /mnt /media 配下のみ指定できます")
    return path


def _usage(path):
    p = path
    while p and not os.path.exists(p):
        p = os.path.dirname(p)
    try:
        u = shutil.disk_usage(p or "/")
        return {"total": u.total, "free": u.free}
    except OSError:
        return {"total": None, "free": None}


# ---------------------------------------------------------------- 保存先の候補(利用者が登録したフォルダ)
ROOTS = ("/srv", "/mnt", "/media")
NET_FSTYPES = ("cifs", "smb3", "smbfs", "nfs", "nfs4", "fuse.rclone", "rclone", "fuse.sshfs", "davfs", "fuse.davfs")
# ネットワーク越し(クラウド・キット外の NAS)の保存先では、途中で切れると壊れやすい機能
FRAGILE = {"cloud", "minecraft", "tv"}


def usage(path):
    return _usage(path)


def is_sd(path):
    """microSD(mmcblk)の上か。"""
    try:
        src = subprocess.run(["findmnt", "-no", "SOURCE", "--target", path], capture_output=True, text=True,
                             timeout=5).stdout.strip()
    except Exception:  # noqa: BLE001
        return False
    return "mmcblk" in src


def _mounts():
    res = []
    try:
        with open("/proc/mounts", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 3:
                    res.append((parts[1].replace("\\040", " "), parts[2]))
    except OSError:
        pass
    return res


def offline(path):
    """クラウド・NAS のつなぎ先の中の場所で、いまつながっていないか。
    つながっていないときに書くと、Pi のディスクの同じ名前のフォルダに入ってしまい、そのせいで次につなげなくなる。"""
    import cloud
    path = os.path.normpath(path or "/")
    mps = {mp for mp, _t in _mounts()}
    for r in cloud.MANAGED_ROOTS:
        if path.startswith(r + "/"):
            return os.path.join(r, path[len(r) + 1:].split("/")[0]) not in mps
    return False


def place_kind(path):
    """"net"(クラウド・ネットワーク越しの NAS)か "local"(Pi に直接つないだディスク・openmediavault)。"""
    import cloud
    path = os.path.normpath(path or "/")
    if any(path == r or path.startswith(r + "/") for r in cloud.MANAGED_ROOTS):
        return "net"
    best, fs = "", ""
    for mp, typ in _mounts():
        if (path == mp or path.startswith(mp.rstrip("/") + "/")) and len(mp) > len(best):
            best, fs = mp, typ
    return "net" if fs in NET_FSTYPES or fs.startswith("fuse.rclone") else "local"


def _seed(cfg):
    """以前の版から上げたとき:これまで選べたディスクと、使っている保存先を候補に入れておく。"""
    lst = []
    for mid in STORAGE_MODULES:
        p = module_cfg(cfg, mid)["settings"].get("data_root")
        if p and not any(x["path"] == p for x in lst):
            lst.append({"name": os.path.basename(p.rstrip("/")) or p, "path": p})
    for d in list_disks():
        if d.get("mount") and not d.get("system") and not d.get("hidden") and d["mount"].startswith(("/srv/", "/mnt/", "/media/")):
            p = os.path.join(d["mount"], "multi-frost-server")
            if not any(x["path"] == p for x in lst):
                lst.append({"name": d.get("label") or d.get("model") or d["path"], "path": p})
    cfg["storage_places"] = lst
    save_config(cfg)


def places(cfg=None):
    cfg = cfg or load_config()
    if "storage_places" not in cfg:
        _seed(cfg)
    out = []
    for pl in cfg.get("storage_places") or []:
        out.append({**pl, "kind": place_kind(pl["path"]), "exists": os.path.isdir(pl["path"]), **_usage(pl["path"])})
    return out


def add_place(name, path):
    path = valid_path(path)
    if path == DEFAULT_DATA_ROOT:
        raise RuntimeError("共通の保存先と同じ場所です")
    if not os.path.isdir(path):
        raise RuntimeError("そのフォルダはありません")
    name = (name or "").strip()[:40] or os.path.basename(path) or path
    cfg = load_config()
    lst = cfg.setdefault("storage_places", [])
    if any(os.path.normpath(x["path"]) == path for x in lst):
        raise RuntimeError("そのフォルダはもう登録してあります")
    lst.append({"name": name, "path": path})
    save_config(cfg)
    return places(cfg)


def remove_place(path):
    path = os.path.normpath(path or "")
    cfg = load_config()
    used = [mid for mid in STORAGE_MODULES if os.path.normpath(module_cfg(cfg, mid)["settings"].get("data_root") or "") == path]
    if used:
        raise RuntimeError("この候補を使っている機能があります。先にその機能の保存先を変えてください")
    cfg["storage_places"] = [x for x in cfg.get("storage_places") or [] if os.path.normpath(x["path"]) != path]
    save_config(cfg)
    return places(cfg)


def browse(path=""):
    """フォルダ選びの画面用。/srv・/mnt・/media の中だけをたどれる。"""
    import cloud
    if not path:
        items = [{"name": r, "path": r} for r in ROOTS if os.path.isdir(r)]
        short = []
        for d in list_disks():
            if d.get("mount") and not d.get("system") and d["mount"].startswith(tuple(r + "/" for r in ROOTS)):
                short.append({"name": f"💽 {d.get('label') or d.get('model') or d['path']}", "path": d["mount"], "kind": "local"})
        for e in cloud.entries():
            mp = cloud.mount_path(e)
            if os.path.isdir(mp):
                short.append({"name": f"☁ {e['name']}", "path": mp, "kind": "net"})
        return {"path": "", "parent": None, "dirs": short + items, "can_create": False}
    path = os.path.normpath(path)
    if path not in ROOTS:
        path = valid_path(path)
    if not os.path.isdir(path):
        raise RuntimeError("そのフォルダはありません")
    dirs = []
    try:
        for n in sorted(os.listdir(path), key=str.lower):
            p = os.path.join(path, n)
            if not n.startswith(".") and os.path.isdir(p) and not os.path.islink(p):
                dirs.append({"name": n, "path": p})
    except PermissionError:
        pass
    parent = os.path.dirname(path)
    return {"path": path, "parent": parent if parent not in ("/", "") and parent.startswith(ROOTS) else "",
            "dirs": dirs[:500], "can_create": path not in ROOTS, "kind": place_kind(path), **_usage(path)}


def mkdir(path, name):
    path = os.path.normpath(path or "")
    if path not in ROOTS:
        path = valid_path(path)
    name = (name or "").strip()
    if not name or name in (".", "..") or "/" in name or "\\" in name or len(name) > 100 or name.startswith("."):
        raise RuntimeError("フォルダ名に使えない文字があります")
    if path in ROOTS:
        raise RuntimeError("ここには作れません。ディスクやクラウドの中を開いてから作ってください")
    new = os.path.join(path, name)
    if os.path.exists(new):
        raise RuntimeError("同じ名前のものがあります")
    os.mkdir(new, 0o775)
    return browse(path)


def overview():
    cfg = load_config()
    common = data_root(cfg)
    rows = []
    for mid, sub in STORAGE_MODULES.items():
        m = module_cfg(cfg, mid)
        path = data_root(cfg, mid)
        rows.append({"id": mid, "sub": sub, "path": path, "folder": os.path.join(path, sub),
                     "custom": bool(m["settings"].get("data_root")), "enabled": m["enabled"], **_usage(path)})
    for r in rows:
        r["kind"] = place_kind(r["path"]) if r["custom"] else "local"
    cands = [{"path": p["path"], "label": p["name"], "kind": p["kind"], "total": p.get("total"), "free": p.get("free")}
             for p in places(cfg)]
    return {"common": common, "common_usage": _usage(common), "rows": rows, "candidates": cands,
            "fragile": sorted(FRAGILE)}


def change(job, mid, path, move):
    if mid not in STORAGE_MODULES:
        raise RuntimeError("この機能は保存先を選べません")
    sub = STORAGE_MODULES[mid]
    cfg = load_config()
    m = module_cfg(cfg, mid)
    old = data_root(cfg, mid)
    new = valid_path(path) if path else data_root(cfg)
    if os.path.normpath(old) == os.path.normpath(new):
        if not path:
            m["settings"].pop("data_root", None)
            save_config(cfg)
        job.write("保存先は変わりません")
        return
    src, dst = os.path.join(old, sub), os.path.join(new, sub)
    enabled = m["enabled"]
    kind = modules.mdef(mid)["kind"]
    if move and os.path.isdir(src):
        if mid == "game":
            import game
            if game.is_on():
                raise RuntimeError("レトロゲームの電源が ON のため移せません。電源を OFF にしてからやり直してください")
        if mid == "radio":
            import radio
            if any(r["state"] == "recording" for r in radio.reservations()):
                raise RuntimeError("録音中のため移せません。録音が終わってからやり直してください")
        need = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(src) for f in fs
                   if os.path.isfile(os.path.join(dp, f)))
        free = _usage(new)["free"] or 0
        job.write(f"移すデータ: {need / 1e9:.2f} GB / 移動先の空き: {free / 1e9:.2f} GB")
        if need > free * 0.95:
            raise RuntimeError("移動先の空きが足りません")
        if enabled and kind == "compose" and os.path.exists(modules.env_path(mid)):
            job.write("コピーのため、いったん止めます")
            modules.compose(job, mid, "stop")
        os.makedirs(dst, exist_ok=True)
        run(["rsync", "-aHAX", "--info=stats1", src + "/", dst + "/"], job)
        job.write(f"コピーしました。古い場所のデータ({src})は残してあります。確認後に消してください")
    else:
        os.makedirs(dst, exist_ok=True)
        if not move:
            job.write("データは移していません。新しい場所で空の状態から使います")
    m = module_cfg(cfg := load_config(), mid)
    if path:
        m["settings"]["data_root"] = new
    else:
        m["settings"].pop("data_root", None)
    save_config(cfg)
    job.write(f"保存先を変更しました: {dst}")
    if enabled and kind == "compose":
        job.write("新しい保存先で起動し直します")
        modules.enable(job, mid)
