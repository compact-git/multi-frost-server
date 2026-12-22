"""機能のアンインストール:止めて、入れたもの・設定・(選べば)保存データまで消す。
消す前に、ほかのどの機能に響くかを調べて画面に出す(impacts)。"""
import os
import shutil
import subprocess

from core import STATE_DIR, data_root, load_config, module_cfg, run, save_config

import modules


def _enabled(cfg):
    return {mid for mid in modules.MODULE_IDS if module_cfg(cfg, mid)["enabled"]}


def _name(mid):
    return "m_" + mid      # 画面側で t() にかける


# ---------------------------------------------------------------- 消すもの
def state_paths(mid, cfg):
    """キットが作った設定・作業用のもの(必ず消す)。"""
    p = {
        "adblock": [os.path.join(STATE_DIR, "adblock")],
        "cloud": [os.path.join(STATE_DIR, "cloud")],
        "tv": [os.path.join(STATE_DIR, "tv")],
        "media": [os.path.join(STATE_DIR, "media"), os.path.join(STATE_DIR, "jfshim")],
        "music": [os.path.join(STATE_DIR, "music")],
        "irl": [os.path.join(STATE_DIR, "irl")],
        "patrol": [os.path.join(STATE_DIR, "patrol")],
        "immich": [os.path.join(STATE_DIR, "immich")],
        "minecraft": [os.path.join(STATE_DIR, "minecraft")],
        "radio": [os.path.join(STATE_DIR, "radio")],
        "game": [os.path.join(STATE_DIR, "game"), "/var/lib/mfs-game"],
        "assistant": ["/opt/mfs-assistant", os.path.join(STATE_DIR, "assistant-usage.json")],
    }.get(mid, [])
    env = modules.env_path(mid)
    return [x for x in p + [env] if os.path.exists(x)]


def data_paths(mid, cfg):
    """利用者のデータ(録画・ワールド・ファイルなど)。チェックを入れたときだけ消す。"""
    root = data_root(cfg, mid)
    if mid == "radio":
        import radio
        p = [radio.final_dir()]
        try:
            p.append(radio.tmp_base())
        except Exception:  # noqa: BLE001
            pass
    elif mid == "game":
        import game
        p = [game.game_root(cfg)]
    else:
        p = {"cloud": ["cloud"], "immich": ["immich"], "tv": ["tv"], "media": ["media"], "minecraft": ["minecraft"],
             "assistant": ["assistant"]}.get(mid)
        p = [os.path.join(root, x) for x in p] if p else []
    return [x for x in p if os.path.exists(x)]


def _safe(path):
    """消してよい場所か(ルートや保存先そのものなどは消さない)。"""
    r = os.path.realpath(path)
    bad = {"/", "/srv", "/mnt", "/media", "/home", "/var", "/var/lib", "/opt", "/etc", "/usr", STATE_DIR,
           os.path.realpath(data_root(load_config()))}
    return r not in bad and r.count("/") >= 2


def _rm(job, path):
    if not _safe(path):
        job.write(f"消さずに残しました(大事な場所のため): {path}")
        return
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
        job.write(f"消しました: {path}")
    except OSError as e:
        job.write(f"消せませんでした: {path}({e})")


# ---------------------------------------------------------------- 影響の確かめ
def impacts(mid, cfg=None):
    """この機能を消すと、ほかのどの機能に響くか。[{"module": id か "", "text_key": ..., "detail": ...}]"""
    cfg = cfg or load_config()
    on = _enabled(cfg)
    out = []

    def add(key, module="", detail=""):
        out.append({"module": module, "key": key, "detail": detail})

    if mid == "tunnel":
        rows = module_cfg(cfg, "tunnel")["settings"].get("hosts") or []
        tmap = {"dash": "", "cloud": "cloud", "immich": "immich", "patrol": "patrol", "media": "media", "tv": "tv"}
        for r in rows:
            tg = r.get("target")
            add("ui_imp_tunnel_host", tmap.get(tg, ""), r.get("host", "") + (f" → {tg}" if tg == "other" else ""))
        if module_cfg(cfg, "cloud")["settings"].get("public_host"):
            add("ui_imp_cloud_public", "cloud", module_cfg(cfg, "cloud")["settings"]["public_host"])
        if not rows:
            add("ui_imp_tunnel_none")
    elif mid == "vpn":
        add("ui_imp_vpn_outside")
        lan_only = [m for m in ("nas", "tv", "media", "music", "irl", "patrol", "immich", "radio", "cloud", "game", "assistant", "adblock")
                    if m in on]
        for m in lan_only:
            add("ui_imp_vpn_mod", m)
        if "minecraft" in on:
            add("ui_imp_vpn_mc", "minecraft")
        if module_cfg(cfg, "minecraft")["settings"].get("publish") == "port":
            add("ui_imp_vpn_mc_ddns", "minecraft")
    elif mid == "minecraft":
        import ddns
        d = ddns.settings(cfg)
        if module_cfg(cfg, "minecraft")["settings"].get("publish") == "port" and d["service"] != "none" and not ddns.blocked():
            add("ui_imp_mc_ddns", "", ddns.fqdn(cfg))
    elif mid == "adblock":
        add("ui_imp_adblock_router")
        if "vpn" in on:
            add("ui_imp_adblock_vpn", "vpn")
    elif mid == "audio":
        for m in ("assistant", "radio", "music", "game", "tv"):
            if m in on:
                add("ui_imp_audio", m)
    elif mid == "nas":
        add("ui_imp_nas_shares")
        root = os.path.realpath(data_root(cfg))
        users = [m for m in on if m != "nas" and os.path.realpath(data_root(cfg, m)).startswith("/srv/dev-disk")]
        if root.startswith("/srv/dev-disk") or users:
            add("ui_imp_nas_data", "", root)
    elif mid == "tv":
        if "media" in on:
            add("ui_imp_tv_media", "media")
    elif mid == "cloud":
        rows = [r for r in (module_cfg(cfg, "tunnel")["settings"].get("hosts") or []) if r.get("target") == "cloud"]
        for r in rows:
            add("ui_imp_cloud_tunnel", "tunnel", r.get("host", ""))
    elif mid == "assistant":
        pass
    if mid in ("tv", "media", "music", "radio", "cloud", "game", "immich"):
        add("ui_imp_family", mid)
    return out


def check(mid):
    cfg = load_config()
    return {"id": mid, "enabled": module_cfg(cfg, mid)["enabled"], "impacts": impacts(mid, cfg),
            "state": state_paths(mid, cfg), "data": data_paths(mid, cfg),
            "note": {"nas": "un_nas", "vpn": "un_vpn", "game": "un_game", "audio": "un_audio"}.get(mid, "")}


# ---------------------------------------------------------------- 実行
def run_uninstall(job, mid, with_data=False):
    cfg = load_config()
    kind = modules.mdef(mid)["kind"]
    st, dp = state_paths(mid, cfg), (data_paths(mid, cfg) if with_data else [])
    job.write("止めています")
    try:
        if mid == "vpn":
            import vpn
            if vpn.installed():
                vpn.uninstall(job, purge=with_data)
            else:
                modules.disable(job, mid)
        else:
            modules.disable(job, mid)
    except Exception as e:  # noqa: BLE001
        job.write(f"止めるときにエラーがありました(続けます): {e}")

    if kind == "compose":
        job.write("コンテナとイメージを消しています")
        cmd = modules.compose_cmd() + ["-p", f"mfs-{mid}", "down", "-v", "--rmi", "all", "--remove-orphans"]
        # compose.yml なしでも、プロジェクト名だけで残りを消せる
        files = [os.path.join(modules.KIT_DIR, "modules", mid, "compose.yml")]
        if mid == "patrol":    # Patrol Frost Server は取ってきたソースの compose.yml(組み立てたイメージも消す)
            import patrol
            files = [patrol.compose_file()]
        if os.path.exists(modules.env_path(mid)) and os.path.exists(files[0]):
            cmd = modules.compose_cmd() + ["--env-file", modules.env_path(mid), "-f", files[0],
                                           "-p", f"mfs-{mid}", "down", "-v", "--rmi", "all", "--remove-orphans"]
        run(cmd, job, check=False)
        for c in modules.project_containers(mid):   # 残ったもの(名前を変えたコンテナなど)
            subprocess.run(["docker", "rm", "-f", c["name"]], capture_output=True)
    if mid == "game":
        import game
        try:
            game.uninstall(job)     # 入れたパッケージも外す
        except Exception as e:  # noqa: BLE001
            job.write(f"RetroArch を外すときにエラー(続けます): {e}")
    if mid == "nas":
        job.write("openmediavault 本体は外しません(Pi のネットワーク・共有の設定と深く結びついているため)。止めた状態にしました")

    for p in st:
        _rm(job, p)
    for p in dp:
        _rm(job, p)

    cfg = load_config()
    (cfg.get("modules") or {}).pop(mid, None)    # 設定も消す(次に ON にするときは最初から)
    save_config(cfg)
    job.write("アンインストールしました" + ("(保存データも消しました)" if with_data else "(保存データは残してあります)"))
