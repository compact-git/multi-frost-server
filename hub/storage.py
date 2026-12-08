"""機能ごとの保存先(地デジ・Nextcloud・ラジオ・メディア)。

指定しない機能は共通の保存先を使う。変更時に「今のデータも移す」を選ぶと、
機能を止めてからコピーし(古い場所のデータは残す)、新しい場所で起動し直す。
"""
import os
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


def overview():
    cfg = load_config()
    common = data_root(cfg)
    rows = []
    for mid, sub in STORAGE_MODULES.items():
        m = module_cfg(cfg, mid)
        path = data_root(cfg, mid)
        rows.append({"id": mid, "sub": sub, "path": path, "folder": os.path.join(path, sub),
                     "custom": bool(m["settings"].get("data_root")), "enabled": m["enabled"], **_usage(path)})
    cands = []
    for d in list_disks():
        if d.get("mount") and not d.get("system") and d["mount"].startswith(("/srv/", "/mnt/", "/media/")):
            cands.append({"path": os.path.join(d["mount"], "multi-frost-server"),
                          "label": d.get("label") or d.get("model") or d["path"], **_usage(d["mount"])})
    return {"common": common, "common_usage": _usage(common), "rows": rows, "candidates": cands}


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
