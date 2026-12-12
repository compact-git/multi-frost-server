"""Pi 本体の IP アドレス(DHCP / 固定)。

適用は「仮」の状態で行い、新しいアドレスで管理画面を開いて確定しないと 2 分後に元へ戻す
(アドレスを間違えても、つながらなくなることを防ぐ)。
"""
import ipaddress
import os
import secrets
import subprocess
import threading
import time

from core import is_physical, sh

CONFIRM_SEC = 120
CLOUD_INIT_NET_OFF = "/etc/cloud/cloud.cfg.d/99-multi-frost-server-network.cfg"
FALLBACK = {"1.1.1.1", "8.8.8.8"}
PENDING = {}
LAST = {"error": None}   # 直前の仮の変更が失敗・時間切れになった理由
_lock = threading.Lock()


def _nm(*args):
    return subprocess.run(["nmcli", *args], capture_output=True, text=True)


def _get(name, fields):
    out = sh(["nmcli", "-g", fields, "connection", "show", name])
    vals = out.split("\n")
    return dict(zip(fields.split(","), vals + [""] * (len(fields.split(",")) - len(vals))))


def connections():
    res = []
    for line in sh(["nmcli", "-t", "-f", "NAME,TYPE,DEVICE", "connection", "show", "--active"]).splitlines():
        parts = line.rsplit(":", 2)
        if len(parts) != 3 or parts[1] not in ("802-3-ethernet", "802-11-wireless"):
            continue
        name, typ, dev = parts[0].replace("\\:", ":"), parts[1], parts[2]
        if not is_physical(dev):      # Docker の veth などは出さない
            continue
        conf = _get(name, "ipv4.method,ipv4.addresses,ipv4.gateway,ipv4.dns")
        live = sh(["nmcli", "-g", "IP4.ADDRESS,IP4.GATEWAY,IP4.DNS", "device", "show", dev]).split("\n")
        addr = (live[0] if live else "").split("|")[0].strip()
        res.append({"name": name, "device": dev, "type": "wifi" if typ == "802-11-wireless" else "wired",
                    "method": "manual" if conf.get("ipv4.method") == "manual" else "auto",
                    "address": addr.split("/")[0] if addr else "", "prefix": int(addr.split("/")[1]) if "/" in addr else 24,
                    "gateway": live[1].strip() if len(live) > 1 else "",
                    "dns": [d.strip() for d in (live[2] if len(live) > 2 else "").split("|") if d.strip()]})
    return {"connections": res, "pending": pending_info(), "last_error": last_error()}


def pending_info():
    p = PENDING.get("cur")
    if not p:
        return None
    return {"name": p["name"], "address": p.get("address"), "left": max(0, int(p["deadline"] - time.time()))}


def last_error():
    return LAST.get("error")


def _validate(mode, address, prefix, gateway, dns, current):
    if mode == "auto":
        return None
    try:
        ip = ipaddress.IPv4Address(address)
        prefix = int(prefix)
        net = ipaddress.IPv4Network(f"{address}/{prefix}", strict=False)
        gw = ipaddress.IPv4Address(gateway)
    except (ValueError, TypeError):
        raise RuntimeError("IP アドレス・プレフィックス(例: 24)・ゲートウェイを正しく入れてください")
    if not 8 <= prefix <= 30:
        raise RuntimeError("プレフィックスは 8〜30 にしてください(家庭では通常 24)")
    if gw not in net:
        raise RuntimeError(f"ゲートウェイ {gw} が {net} の範囲外です")
    if ip in (net.network_address, net.broadcast_address) or ip == gw:
        raise RuntimeError("その IP アドレスは使えません(ネットワーク・ブロードキャスト・ゲートウェイと同じ)")
    if str(ip) != current and subprocess.run(["ping", "-c", "1", "-W", "1", str(ip)],
                                             capture_output=True).returncode == 0:
        raise RuntimeError(f"{ip} はすでにほかの機器が使っています。別のアドレスにしてください")
    servers = [d for d in (dns or "").replace(",", " ").split() if d]
    for d in servers:
        try:
            ipaddress.IPv4Address(d)
        except ValueError:
            raise RuntimeError(f"DNS のアドレスが正しくありません: {d}")
    return {"address": f"{ip}/{prefix}", "gateway": str(gw), "dns": servers or [str(gw)]}


def _apply_values(name, method, addresses, gateway, dns):
    _nm("connection", "modify", name, "ipv4.method", method, "ipv4.addresses", addresses,
        "ipv4.gateway", gateway, "ipv4.dns", dns)
    _nm("connection", "up", name)


def apply(name, mode, address="", prefix=24, gateway="", dns=""):
    conns = {c["name"]: c for c in connections()["connections"]}
    if name not in conns:
        raise RuntimeError("その接続は見つかりません")
    cur = conns[name]
    v = _validate(mode, address, prefix, gateway, dns, cur["address"])
    old = _get(name, "ipv4.method,ipv4.addresses,ipv4.gateway,ipv4.dns")
    # 予備の DNS(1.1.1.1 / 8.8.8.8)を使っている場合はそのまま残す
    keep_fallback = [d for d in (old.get("ipv4.dns") or "").replace(",", " ").split() if d in FALLBACK]
    if v:
        new = ("manual", v["address"], v["gateway"], " ".join(dict.fromkeys(v["dns"] + keep_fallback)))
        new_addr = v["address"].split("/")[0]
    else:
        new = ("auto", "", "", " ".join(keep_fallback))
        new_addr = None
    return provisional(lambda: _apply_values(name, *new),
                       lambda: _apply_values(name, old.get("ipv4.method") or "auto", old.get("ipv4.addresses", ""),
                                             old.get("ipv4.gateway", ""), old.get("ipv4.dns", "")),
                       new_addr, name, old_address=cur["address"])


def provisional(do, undo, address=None, label="", old_address=None):
    """変更を「仮」で行い、CONFIRM_SEC 秒以内に新しいアドレスから確定しなければ undo で元に戻す。
    do が例外を出した(つながらなかった)場合は、すぐに元へ戻す。"""
    if PENDING.get("cur"):
        raise RuntimeError("確定待ちの変更があります。確定するか、元に戻るのを待ってください")
    token = secrets.token_urlsafe(16)
    PENDING["cur"] = {"token": token, "name": label, "address": address, "old": old_address,
                      "deadline": time.time() + CONFIRM_SEC + 3, "error": None}

    def worker():
        time.sleep(1.5)   # 画面へ返事をしてから切り替える
        try:
            do()
        except Exception as e:  # noqa: BLE001
            with _lock:
                if PENDING.get("cur", {}).get("token") == token:
                    PENDING.pop("cur")
                    LAST["error"] = str(e)
            try:
                undo()
            except Exception:  # noqa: BLE001
                pass
            return
        while time.time() < PENDING.get("cur", {}).get("deadline", 0):
            if PENDING.get("cur", {}).get("token") != token:
                return       # 確定済み
            time.sleep(1)
        with _lock:
            if PENDING.get("cur", {}).get("token") != token:
                return
            PENDING.pop("cur")
        LAST["error"] = "時間内に確定されなかったため、元の設定に戻しました"
        try:
            undo()
        except Exception:  # noqa: BLE001
            pass
    LAST["error"] = None
    threading.Thread(target=worker, daemon=True).start()
    host = sh("hostname")
    return {"token": token, "address": address, "host": f"{host}.local", "seconds": CONFIRM_SEC}


def pending_public():
    """ログイン前の画面にも出す、確定待ちの情報(合言葉は含めない)。"""
    p = PENDING.get("cur")
    if not p:
        return {"pending": False}
    return {"pending": True, "left": max(0, int(p["deadline"] - time.time())), "address": p.get("address")}


def host_ok(host):
    """この管理画面が「元のアドレス以外」から開かれていれば、新しい設定でつながっている証拠になる。"""
    p = PENDING.get("cur")
    if not p:
        return False
    h = (host or "").strip().lower()
    h = h[1:h.index("]")] if h.startswith("[") and "]" in h else h.rsplit(":", 1)[0] if h.count(":") == 1 else h
    if not h:
        return False
    if p.get("address") and h == p["address"]:
        return True
    if h.endswith(".local"):
        return True
    return bool(p.get("old")) and h != p["old"]


def confirm(token=None, host=None):
    with _lock:
        p = PENDING.get("cur")
        ok = p and ((token and secrets.compare_digest(p["token"], token)) or (not token and host_ok(host)))
        if not ok:
            if p and not token:
                raise RuntimeError("この画面は元のアドレスで開かれています。新しいアドレスで管理画面を開いてから確定してください")
            raise RuntimeError("確定できる変更がありません(時間切れで元に戻った可能性があります)")
        PENDING.pop("cur")
    # Nextcloud に新しいアドレスを登録する(少し待ってから)
    def nc():
        time.sleep(5)
        try:
            import nccloud
            nccloud.sync_domains(force=True)
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=nc, daemon=True).start()
    # 初回起動用の仕組み(cloud-init)がネットワーク設定を書き換えないようにする
    try:
        os.makedirs(os.path.dirname(CLOUD_INIT_NET_OFF), exist_ok=True)
        with open(CLOUD_INIT_NET_OFF, "w", encoding="utf-8") as f:
            f.write("# Multi Frost Server: IP アドレスは管理画面で設定する\nnetwork: {config: disabled}\n")
    except OSError:
        pass
    return {"ok": True}
