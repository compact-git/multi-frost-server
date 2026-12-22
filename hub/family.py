"""家族向けのページ(/family):ログインなしで、家族が普段使う画面への入り口と、いくつかの操作だけを出す。

- 家の中(LAN・VPN)から開いたときだけ使える(Cloudflare Tunnel など外からは開けない)。
- 出すのは「使える状態の機能」だけ。設定・パスワード・状態の詳しい中身は返さない。
"""
import ipaddress
import os
import re

import core
from core import load_config, module_cfg

FEATURES = ["tv", "media", "radio", "music", "photos", "speaker", "game", "adblock", "cloud", "nas", "mail"]


def settings(cfg=None):
    f = (cfg or load_config()).get("family") or {}
    order = [x for x in (f.get("order") or []) if x in FEATURES]
    order += [x for x in FEATURES if x not in order]      # 新しく増えた機能は後ろに
    return {"enabled": f.get("enabled", True), "hide": [x for x in (f.get("hide") or []) if x in FEATURES],
            "order": order,
            "radio_reserve": f.get("radio_reserve", True), "bt_pair": f.get("bt_pair", True)}


def is_lan(handler):
    """家の中(LAN・VPN・この Pi)からのアクセスか。Cloudflare Tunnel を通ったものは外とみなす。"""
    if handler.headers.get("CF-Connecting-IP") or handler.headers.get("CF-Ray"):
        return False
    try:
        ip = ipaddress.ip_address(handler.client_address[0].split("%")[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or ip.is_link_local


def allowed(handler):
    return settings()["enabled"] and is_lan(handler)


def _lan_ip():
    import vpn
    return vpn.lan_ip()     # 既定の経路の送り元(VPN の tap などのアドレスを選ばない)


def smb_shares():
    """openmediavault が書き出した Samba の設定から、共有フォルダーの名前を拾う。"""
    out = []
    try:
        with open("/etc/samba/smb.conf", encoding="utf-8", errors="ignore") as f:
            for m in re.finditer(r"^\[([^\]]+)\]", f.read(), re.M):
                n = m.group(1).strip()
                if n.lower() not in ("global", "homes", "printers", "print$"):
                    out.append(n)
    except OSError:
        pass
    return out


def state(handler, host):
    """家族向けのページに出す機能。host は開いているアドレスのホスト名(リンク作りに使う)。"""
    cfg = load_config()
    fs = settings(cfg)
    hide = set(fs["hide"])
    ip = _lan_ip() or host
    on = lambda mid: module_cfg(cfg, mid)["enabled"]   # noqa: E731
    items = []

    def add(fid, **kw):
        if fid not in hide:
            items.append({"id": fid, **kw})

    if on("tv"):
        import modules
        import pitv
        if os.path.exists(os.path.join(modules.TV_STATE, "mirakurun", "config", "channels.yml")):
            add("tv", url=f"http://{host}:8888/", pitv=pitv.installed())
    if on("media"):
        import pitv
        add("media", url=f"http://{host}:8096/", shim=pitv.shim_status()["active"])
    if on("radio"):
        add("radio", reserve=fs["radio_reserve"])
    if on("music"):
        import music
        add("music", url=f"http://{host}:8095/", speaker=music.status(cfg)["speaker_active"])
    if on("immich"):
        add("photos", url=f"http://{host}:2283/")
    if on("patrol"):
        add("mail", url=f"http://{host}:8585/")
    if on("audio"):
        import audio
        s = audio.settings(cfg)
        st = audio.status(cfg)
        if (s["airplay"] and st["airplay_active"]) or (s["bluetooth"] and st["bt_active"]):
            add("speaker", name=s["name"], airplay=s["airplay"] and st["airplay_active"],
                bluetooth=s["bluetooth"] and st["bt_active"], pair=fs["bt_pair"] and s["bluetooth"],
                pairing_left=st["pairing_left"])
    if on("game"):
        import game
        import pitv
        if game.installed():
            add("game", on=game.is_on(), busy=pitv.busy(exclude="game"))
    if on("adblock"):
        import adblock
        a = adblock.status()
        if a.get("running") and "blocking" in a:
            add("adblock", blocking=a.get("blocking"), timer=a.get("timer"))
    if on("cloud"):
        add("cloud", url=f"http://{host}:8081/")
    if on("nas"):
        shares = smb_shares()
        if shares:
            add("nas", ip=ip, shares=shares)
    rank = {x: i for i, x in enumerate(fs["order"])}
    items.sort(key=lambda x: rank.get(x["id"], 99))
    import health
    return {"items": items, "name": _pi_name(cfg), "reboot": health.pending()}


def _pi_name(cfg):
    try:
        import audio
        return audio.settings(cfg)["name"]
    except Exception:  # noqa: BLE001
        return "Multi Frost Server"


def hostname_ok(h):
    return bool(re.fullmatch(r"[A-Za-z0-9.\-]+|\[[0-9a-fA-F:]+\]", h or ""))


def game_power(on):
    import game
    import pitv
    if on:
        b = pitv.busy(exclude="game")
        if b:
            raise RuntimeError(pitv.BUSY_MSG[b])
    return game.power(on)


def radio_reserve(d):
    import radio
    if not settings()["radio_reserve"]:
        raise RuntimeError("家族向けのページからの予約は、管理者が止めています")
    p = {k: str(d.get(k) or "") for k in ("station", "ft", "to", "title", "pfm")}
    if not re.fullmatch(r"[A-Z0-9\-_]+", p["station"]) or not re.fullmatch(r"\d{14}", p["ft"]) \
            or not re.fullmatch(r"\d{14}", p["to"]):
        raise ValueError("bad program")
    p["title"], p["pfm"] = p["title"][:200], p["pfm"][:200]
    return radio.add_reservation(p, source="family")


def _need_reserve():
    if not settings()["radio_reserve"]:
        raise RuntimeError("家族向けのページからの予約・保存は、管理者が止めています")


def radio_keywords(kws):
    """キーワード自動予約の一覧を書き換える(管理画面と同じ一覧)。"""
    import threading
    import radio
    _need_reserve()
    if not isinstance(kws, list):
        raise ValueError("bad keywords")
    radio.set_keywords([str(k)[:60] for k in kws][:50])
    threading.Thread(target=radio.apply_keywords, daemon=True).start()
    return radio.keywords()


def radio_tf_save(d):
    """タイムフリーの番組を保存する。"""
    import radio
    _need_reserve()
    p = {k: str(d.get(k) or "") for k in ("station", "ft", "to", "title", "pfm")}
    p["title"], p["pfm"] = p["title"][:200], p["pfm"][:200]
    return radio.add_timefree(p, source="family")


def radio_reserved():
    """これから録音する予約(キーワード予約で入ったものも含む。放送の早い順に 50 件)。"""
    import radio
    out = [{"title": r.get("title", ""), "station": r["station"], "ft": r["ft"], "to": r["to"],
            "state": r["state"], "source": r.get("source", "")}
           for r in radio.reservations() if r.get("kind") != "timefree" and r["state"] in ("waiting", "recording")]
    out.sort(key=lambda x: x["ft"])
    return out[:50]


def radio_saves():
    """タイムフリーの保存の状態(新しい順に 20 件。家族向けに出すのは名前と状態だけ)。"""
    import radio
    out = [{"title": r.get("title", ""), "station": r["station"], "ft": r["ft"], "state": r["state"],
            "error": r.get("error", ""), "progress": r.get("progress")} for r in radio.reservations() if r.get("kind") == "timefree"]
    out.sort(key=lambda x: x["ft"], reverse=True)
    return out[:20]
