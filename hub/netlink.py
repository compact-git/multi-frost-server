"""有線 LAN と Wi-Fi の使い分け、Wi-Fi の接続先の選択。

- 接続のしかた: auto(両方。有線を優先)/ wired(有線だけ。Wi-Fi は切る)/ wifi(Wi-Fi だけ。有線は使わない)
- Wi-Fi の接続先: 近くのネットワークを探して選ぶ・パスワードを入れてつなぐ・保存済みを切り替える・削除する
どれも「仮」で切り替え、2 分以内に新しいアドレスで確定しないと元に戻す(netcfg.provisional)。
パスワードはコマンドの引数に載せず、NetworkManager の設定ファイル(root だけ読める)に直接書く。
"""
import os
import re
import subprocess
import time
import uuid

import netcfg
from core import load_config, save_config, sh

NM_DIR = "/etc/NetworkManager/system-connections"
WIFI_DEV = "wlan0"
METRIC = {"eth": 100, "wifi": 600}


def _nm(*args, check=False):
    r = subprocess.run(["nmcli", *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip() or "nmcli エラー")
    return r


def _split(line):
    """nmcli -t の 1 行を分ける(\\: はそのまま文字として扱う)。"""
    return [x.replace("\x00", ":") for x in line.replace("\\:", "\x00").split(":")]


def profiles():
    res = []
    for line in sh(["nmcli", "-t", "-f", "NAME,UUID,TYPE,DEVICE,AUTOCONNECT", "connection", "show"]).splitlines():
        p = _split(line)
        if len(p) < 5 or p[2] not in ("802-3-ethernet", "802-11-wireless"):
            continue
        if p[3] and not _physical(p[3]):   # Docker の veth などの、その場で作られた接続は出さない
            continue
        item = {"name": p[0], "uuid": p[1], "type": "wifi" if p[2] == "802-11-wireless" else "eth",
                "device": p[3], "active": bool(p[3]), "autoconnect": p[4] == "yes"}
        if item["type"] == "wifi":
            item["ssid"] = sh(["nmcli", "-g", "802-11-wireless.ssid", "connection", "show", "uuid", p[1]]).strip()
            pr = sh(["nmcli", "-g", "connection.autoconnect-priority", "connection", "show", "uuid", p[1]]).strip()
            item["priority"] = int(pr) if pr.lstrip("-").isdigit() else 0
        res.append(item)
    return res


def _ipv4(dev):
    out = sh(["ip", "-4", "-o", "addr", "show", "dev", dev]) if dev else ""
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out)
    return m.group(1) if m else None


def _physical(dev):
    """実物の部品があるアダプターか(Docker の veth・docker0・br-*・VPN の tap は device を持たない)。"""
    return os.path.exists(f"/sys/class/net/{dev}/device")


PREFER = {"eth": "eth0", "wifi": "wlan0"}   # VPN Frost SE との取り決め:Multi Frost Server が受け持つのは eth0 と wlan0


def devices():
    res = {}
    for line in sh(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"]).splitlines():
        p = _split(line)
        if len(p) >= 4 and p[1] in ("ethernet", "wifi") and _physical(p[0]):
            k = "eth" if p[1] == "ethernet" else "wifi"
            if k in res and (res[k]["device"] == PREFER[k] or
                             (p[0] != PREFER[k] and res[k]["state"].startswith("connected"))):
                continue
            res[k] = {"device": p[0], "state": p[2], "connection": p[3], "ip": _ipv4(p[0]),
                      "carrier": _carrier(p[0]) if k == "eth" else None}
    return res


def _carrier(dev):
    try:
        with open(f"/sys/class/net/{dev}/carrier", encoding="utf-8") as f:
            return f.read().strip() == "1"
    except OSError:
        return False


def radio_on():
    return sh(["nmcli", "radio", "wifi"]).strip() == "enabled"


def mode():
    return (load_config().get("net_mode") or "auto")


def status():
    return {"mode": mode(), "devices": devices(), "radio": radio_on(), "profiles": profiles(),
            "pending": netcfg.pending_info(), "last_error": netcfg.last_error()}


def scan():
    _nm("device", "wifi", "rescan", "ifname", WIFI_DEV)
    time.sleep(3)
    best = {}
    for line in sh(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,CHAN", "device", "wifi", "list", "ifname", WIFI_DEV]).splitlines():
        p = _split(line)
        if len(p) < 5 or not p[1]:
            continue
        sig = int(p[2]) if p[2].isdigit() else 0
        cur = best.get(p[1])
        if not cur or sig > cur["signal"]:
            best[p[1]] = {"ssid": p[1], "signal": sig, "security": p[3], "channel": p[4], "in_use": p[0] == "*",
                          "band": "5GHz" if p[4].isdigit() and int(p[4]) > 14 else "2.4GHz"}
        elif p[0] == "*":
            cur["in_use"] = True
    saved = {x.get("ssid") for x in profiles() if x["type"] == "wifi"}
    res = sorted(best.values(), key=lambda x: -x["signal"])
    for r in res:
        r["saved"] = r["ssid"] in saved
    return res


# ---------------------------------------------------------------- 接続のしかた
def _set_eth(enabled):
    for p in profiles():
        if p["type"] == "eth":
            _nm("connection", "modify", "uuid", p["uuid"], "connection.autoconnect", "yes" if enabled else "no",
                "ipv4.route-metric", str(METRIC["eth"]))
            if enabled:
                _nm("connection", "up", "uuid", p["uuid"])
    if not enabled:
        d = devices().get("eth")
        if d:
            _nm("device", "disconnect", d["device"])


def _set_wifi(enabled):
    if enabled:
        _nm("radio", "wifi", "on")
        for p in profiles():
            if p["type"] == "wifi":
                _nm("connection", "modify", "uuid", p["uuid"], "ipv4.route-metric", str(METRIC["wifi"]))
        _nm("device", "connect", WIFI_DEV)
    else:
        _nm("radio", "wifi", "off")


def _apply_mode(m):
    if m == "wired":
        _set_eth(True)
        _set_wifi(False)
    elif m == "wifi":
        _set_wifi(True)
        _wait_ip("wifi")
        _set_eth(False)
    else:
        _set_eth(True)
        _set_wifi(True)


def _wait_ip(kind, sec=40):
    for _ in range(sec):
        d = devices().get(kind)
        if d and d.get("ip"):
            return d["ip"]
        time.sleep(1)
    raise RuntimeError("つながりませんでした")


def set_mode(m):
    if m not in ("auto", "wired", "wifi"):
        raise ValueError("bad mode")
    cur = mode()
    devs = devices()
    eth, wifi = devs.get("eth"), devs.get("wifi")
    if m == "wired":
        if not eth or not eth.get("carrier"):
            raise RuntimeError("有線 LAN のケーブルがつながっていません。つないでから選んでください")
        address = eth.get("ip")
    elif m == "wifi":
        if not wifi:
            raise RuntimeError("この Pi には Wi-Fi がありません")
        if not wifi.get("ip"):
            raise RuntimeError("Wi-Fi がつながっていません。先に下の「Wi-Fi の接続先」でつないでから選んでください")
        address = wifi.get("ip")
    else:
        address = (eth or {}).get("ip") or (wifi or {}).get("ip")

    def do():
        _apply_mode(m)
        cfg = load_config()
        cfg["net_mode"] = m
        save_config(cfg)

    def undo():
        _apply_mode(cur)
        cfg = load_config()
        cfg["net_mode"] = cur
        save_config(cfg)
    old = {"wired": (wifi or {}).get("ip"), "wifi": (eth or {}).get("ip")}.get(m)
    return netcfg.provisional(do, undo, address, f"mode:{m}", old_address=old)


# ---------------------------------------------------------------- Wi-Fi の接続先
def _keyfile_escape(v):
    return v.replace("\\", "\\\\").replace(";", "\\;").replace("\n", "")


def _write_profile(ssid, password, hidden, security):
    name = "mfs-" + re.sub(r"[^A-Za-z0-9_.-]", "_", ssid)[:40]
    path = os.path.join(NM_DIR, name + ".nmconnection")
    sec = ""
    if password:
        key_mgmt = "sae" if ("WPA3" in security and "WPA2" not in security) else "wpa-psk"
        sec = f"\n[wifi-security]\nkey-mgmt={key_mgmt}\npsk={_keyfile_escape(password)}\n"
    body = (f"[connection]\nid={name}\nuuid={uuid.uuid4()}\ntype=wifi\ninterface-name={WIFI_DEV}\n"
            f"autoconnect=true\nautoconnect-priority=10\n\n"
            f"[wifi]\nmode=infrastructure\nssid={_keyfile_escape(ssid)}\nhidden={'true' if hidden else 'false'}\n"
            f"{sec}\n[ipv4]\nmethod=auto\nroute-metric={METRIC['wifi']}\n\n[ipv6]\nmethod=auto\n")
    existed = os.path.exists(path)
    old = None
    if existed:
        with open(path, encoding="utf-8") as f:
            old = f.read()
    os.makedirs(NM_DIR, exist_ok=True)
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(body)
    os.replace(path + ".tmp", path)
    _nm("connection", "reload")
    return name, path, old


def connect(ssid, password="", hidden=False, security=""):
    ssid = (ssid or "").strip("\n")
    if not 1 <= len(ssid.encode()) <= 32:
        raise RuntimeError("ネットワーク名(SSID)が正しくありません")
    if password and not 8 <= len(password) <= 63:
        raise RuntimeError("Wi-Fi のパスワードは 8〜63 文字です")
    if not radio_on() and mode() == "wired":
        raise RuntimeError("「有線だけ」になっています。先に接続のしかたを「自動」にしてください")
    devs = devices()
    prev = (devs.get("wifi") or {}).get("connection") or ""
    saved = {p.get("ssid"): p for p in profiles() if p["type"] == "wifi"}
    created = {}

    def do():
        _nm("radio", "wifi", "on")
        if password or ssid not in saved:
            name, path, old = _write_profile(ssid, password, hidden, security)
            created.update(name=name, path=path, old=old)
        else:
            name = saved[ssid]["name"]
        _nm("connection", "modify", "id", name, "connection.autoconnect-priority", "10")
        for p in profiles():   # 選んだもの以外は優先度を下げる(自動でこちらにつなぐ)
            if p["type"] == "wifi" and p["name"] != name:
                _nm("connection", "modify", "uuid", p["uuid"], "connection.autoconnect-priority", "0")
        r = _nm("connection", "up", "id", name)
        if r.returncode != 0:
            raise RuntimeError("つながりませんでした(パスワードやネットワーク名を確かめてください)")
        _wait_ip("wifi", 20)

    def undo():
        if created.get("path"):
            if created.get("old") is not None:
                with open(created["path"], "w", encoding="utf-8") as f:
                    f.write(created["old"])
            else:
                _nm("connection", "delete", "id", created["name"])
                if os.path.exists(created["path"]):
                    os.remove(created["path"])
            _nm("connection", "reload")
        if prev and prev != "--":
            _nm("connection", "modify", "id", prev, "connection.autoconnect-priority", "10")
            _nm("connection", "up", "id", prev)
    # Wi-Fi で管理画面を開いているときは、つながる先が変わるとアドレスも変わることがある
    via_wifi = mode() == "wifi" or not (devs.get("eth") or {}).get("ip")
    address = None if via_wifi else (devs.get("eth") or {}).get("ip")
    return netcfg.provisional(do, undo, address, f"wifi:{ssid}",
                              old_address=(devs.get("wifi") or {}).get("ip") if via_wifi else None)


def forget(name):
    p = next((x for x in profiles() if x["name"] == name and x["type"] == "wifi"), None)
    if not p:
        raise RuntimeError("見つかりません")
    if p["active"] and mode() == "wifi":
        raise RuntimeError("「Wi-Fi だけ」で使っている接続先は削除できません")
    _nm("connection", "delete", "uuid", p["uuid"], check=True)
    return {"ok": True}
