"""Wi-Fi の状態表示と切断対策の設定、DNS(名前解決)の確認と予備 DNS の設定。"""
import glob
import json
import os
import socket
import subprocess

from core import STATE_DIR, is_physical, sh

GUARD_CONF = "/etc/multi-frost-server/wifi-guard.conf"
CHIP_CONF = "/etc/modprobe.d/mfs-brcmfmac.conf"
CHIP_OPT = "options brcmfmac roamoff=1 feature_disable=0x82000"
AUTO_MARK = "# mfs-wifi-guard auto"
AUTO_FAILED = "/var/lib/multi-frost-server/wifi-chip-auto-failed"
CMDLINE = "/boot/firmware/cmdline.txt"
CMDLINE_OPT = "brcmfmac.feature_disable=0x82000"


def _guard_enabled():
    try:
        with open(GUARD_CONF, encoding="utf-8") as f:
            return "ENABLED=1" in f.read()
    except FileNotFoundError:
        return False


def chip_fix_files():
    out = []
    try:
        with open(CMDLINE, encoding="utf-8", errors="ignore") as fh:
            if CMDLINE_OPT in fh.read():
                out.append(CMDLINE)
    except OSError:
        pass
    for f in glob.glob("/etc/modprobe.d/*.conf"):
        try:
            with open(f, encoding="utf-8", errors="ignore") as fh:
                if "feature_disable=0x82000" in fh.read():
                    out.append(f)
        except OSError:
            pass
    return out


def status():
    st = {"iface": os.path.isdir("/sys/class/net/wlan0"), "guard": _guard_enabled(), "guard_locked": guard_locked(),
          "chip_fix": chip_fix_files(), "chip_loaded": os.path.isdir("/sys/module/brcmfmac")}
    try:
        with open(CHIP_CONF, encoding="utf-8") as f:
            st["chip_auto"] = AUTO_MARK in f.read()
    except OSError:
        st["chip_auto"] = False
    for line in sh(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL,SECURITY", "dev", "wifi"]).splitlines():
        parts = line.split(":")
        if parts and parts[0] == "yes" and len(parts) >= 4:
            st.update(ssid=parts[1], signal=parts[2], security=parts[3])
    st["powersave"] = sh(["iw", "dev", "wlan0", "get", "power_save"]).split(":")[-1].strip() or None
    st["wired"] = "eth0" in sh(["ip", "-4", "route", "show", "default"])
    # WIRES-X Pi キットと同じ判定: 認証の時間切れ(status_code=16)が 3 回以上
    log = sh(["journalctl", "-b", "--no-pager", "-o", "cat", "-g",
              "ASSOC-REJECT bssid=00:00:00:00:00:00 status_code=16"])
    st["rej16"] = len([x for x in log.splitlines() if "status_code=16" in x])
    try:
        with open(os.path.join(STATE_DIR, "wifi-guard.json"), encoding="utf-8") as f:
            st["counts"] = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        st["counts"] = None
    return st


def guard_locked():
    """VPN Frost SE が入っているあいだは、見張りをオフにできない。
    VPN Frost SE(v0.3.5 から)の見張りは、mfs-wifi-guard が有効なら何もしないので、
    こちらを止めると、どちらも見張らなくなる。"""
    import vpn
    return vpn.installed()


def ensure_guard():
    """管理画面の起動時と VPN の導入のあと:VPN Frost SE があれば、見張りを必ずオンにしておく。"""
    if not guard_locked():
        return
    changed = not _guard_enabled()
    if changed:
        set_guard(True, force=True)
    subprocess.run(["systemctl", "enable", "--now", "mfs-wifi-guard.service"], capture_output=True)
    if changed:   # 設定ファイルは見張りが起動するときに読むので、読み直させる
        subprocess.run(["systemctl", "restart", "mfs-wifi-guard.service"], capture_output=True)


def set_guard(on, force=False):
    if not on and not force and guard_locked():
        raise PermissionError("VPN Frost SE が入っているあいだは、VPN を保つため、見張りはオフにできません")
    os.makedirs(os.path.dirname(GUARD_CONF), exist_ok=True)
    with open(GUARD_CONF, "w", encoding="utf-8") as f:
        f.write(f"ENABLED={1 if on else 0}\nINTERVAL=30\nAUTO_CHIP=1\n")


def set_chip_fix(on):
    """WPA2(または WPA2/WPA3 混在)のルーター向け。WPA3 専用ルーターではつながらなくなる。再起動で反映。"""
    try:
        os.remove(AUTO_FAILED)   # 手で切り替えたら、自動の判断もやり直す
    except OSError:
        pass
    if on:
        # 手で ON にしたものは見張りが自動で外さない(目印を付けずに書き直す)
        if not chip_fix_files() or os.path.exists(CHIP_CONF):
            with open(CHIP_CONF, "w", encoding="utf-8") as f:
                f.write(CHIP_OPT + "\n")
    else:
        if os.path.exists(CHIP_CONF):
            os.remove(CHIP_CONF)   # 利用者が自分で入れた別ファイルには触れない
        try:  # 準備ツールが cmdline.txt に入れた分を外す(1 行のまま)
            with open(CMDLINE, encoding="utf-8") as fh:
                line = fh.read().strip()
            new = " ".join(w for w in line.split() if w != CMDLINE_OPT)
            if new != line:
                with open(CMDLINE, "w", encoding="utf-8") as fh:
                    fh.write(new + "\n")
        except OSError:
            pass
    subprocess.run(["update-initramfs", "-u"], capture_output=True)


# ---------------------------------------------------------------- DNS
# 予備の DNS は「ルーターの DNS で名前が引けないあいだだけ」足す本当の予備にする。
#  - ふだんから足しておくと、DHCP の接続では 1.1.1.1 がルーターの DNS より先に使われ、
#    同じ Pi の広告ブロックや、ルーターが知っている家の中の名前が Pi 自身から引けなくなるため
#  - 足すときは今の DNS の後ろに足し(+ipv4.dns)、外すときは足した 2 つだけを外す(固定 IP の DNS を消さない)
FALLBACK = ["1.1.1.1", "8.8.8.8"]
FALLBACK_DNS = " ".join(FALLBACK)
TEST_HOSTS = ["registry-1.docker.io", "ghcr.io", "radiko.jp"]


def _active_connections():
    out = []
    for line in sh(["nmcli", "-t", "-f", "NAME,TYPE,DEVICE", "connection", "show", "--active"]).splitlines():
        parts = line.rsplit(":", 2)
        if len(parts) == 3 and parts[1] in ("802-11-wireless", "802-3-ethernet") and is_physical(parts[2]):
            out.append({"name": parts[0].replace("\\:", ":"), "type": parts[1], "device": parts[2]})
    return out


def _conn_dns(name):
    return sh(["nmcli", "-g", "ipv4.dns", "connection", "show", name]).replace(",", " ").split()


def fallback_active():
    return any(d in _conn_dns(c["name"]) for c in _active_connections() for d in FALLBACK)


def _set_fallback(on):
    """接続に予備の DNS を足す・外す(足した 2 つだけ)。"""
    for c in _active_connections():
        cur = _conn_dns(c["name"])
        if on:
            args = [x for d in FALLBACK if d not in cur for x in ("+ipv4.dns", d)]
        else:
            args = [x for d in FALLBACK if d in cur for x in ("-ipv4.dns", d)]
        if not args:
            continue
        subprocess.run(["nmcli", "connection", "modify", c["name"], *args], capture_output=True)
        # 接続を切らずに反映。できなければ接続し直す
        if subprocess.run(["nmcli", "device", "reapply", c["device"]], capture_output=True).returncode != 0:
            subprocess.run(["nmcli", "connection", "up", c["name"]], capture_output=True)


def router_dns():
    """予備を除いた、ふだんの DNS(ルーターが配るもの・固定 IP で入れたもの)。"""
    out = []
    for c in _active_connections():
        for line in sh(["nmcli", "-g", "IP4.DNS", "device", "show", c["device"]]).replace("|", "\n").splitlines():
            ip = line.strip()
            if ip and ip not in FALLBACK and ip not in out:
                out.append(ip)
    return out


def _query(server, host="radiko.jp", timeout=2.5, edns=False):
    """DNS サーバーに直接たずねて、答えが返るか(予備を使わずに、ふだんの DNS が生きているかを見る)。
    edns=True は拡張付き(EDNS)でたずねる。rclone など Go のプログラムはこの形でたずね、FORMERR だと名前を引けない。"""
    import random
    import struct
    qid = random.randint(0, 0xFFFF)
    q = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 1 if edns else 0)
    q += b"".join(bytes([len(p)]) + p.encode() for p in host.split(".")) + b"\0" + struct.pack(">HH", 1, 1)
    if edns:
        q += b"\0" + struct.pack(">HHIH", 41, 1232, 0, 0)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
            so.settimeout(timeout)
            so.sendto(q, (server, 53))
            r = so.recv(1500)
        return len(r) >= 12 and struct.unpack(">H", r[:2])[0] == qid and (r[3] & 0x0F) == 0 and struct.unpack(">H", r[6:8])[0] > 0
    except OSError:
        return False


def _auto_on():
    from core import load_config
    return bool(load_config().get("dns_fallback_auto", False))


def fallback_check():
    """自動の予備:ふだんの DNS で引けないあいだだけ予備を足し、引けるようになったら外す。"""
    if not _auto_on():
        return
    servers = router_dns()
    ok = any(_query(sv) and _query(sv, edns=True) for sv in servers) if servers else False
    act = fallback_active()
    if not ok and not act:
        _set_fallback(True)
    elif ok and act:
        _set_fallback(False)


def fallback_watch():
    import threading
    import time
    from core import load_config, save_config

    def loop():
        time.sleep(30)
        try:   # 前の版(いつも足しておく形)で ON にしていた → 自動に切り替える
            cfg = load_config()
            if "dns_fallback_auto" not in cfg:
                cfg["dns_fallback_auto"] = fallback_active()
                save_config(cfg)
        except Exception:  # noqa: BLE001
            pass
        while True:
            try:
                fallback_check()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(180)
    threading.Thread(target=loop, daemon=True).start()


def dns_status():
    servers = []
    try:
        with open("/etc/resolv.conf", encoding="utf-8") as f:
            servers = [l.split()[1] for l in f if l.startswith("nameserver") and len(l.split()) > 1]
    except OSError:
        pass
    tests = {}
    for h in TEST_HOSTS:
        try:
            socket.getaddrinfo(h, 443, proto=socket.IPPROTO_TCP)
            tests[h] = True
        except OSError:
            tests[h] = False
    conns = _active_connections()
    return {"servers": servers, "tests": tests, "fallback": _auto_on(), "fallback_active": fallback_active(),
            "connections": [c["name"] for c in conns]}


def set_fallback_dns(on):
    """「予備の DNS を自動で使う」の切り替え。オフにしたら、足していた予備も外す。"""
    from core import load_config, save_config
    if not _active_connections():
        raise RuntimeError("使用中のネットワーク接続がありません")
    cfg = load_config()
    cfg["dns_fallback_auto"] = bool(on)
    save_config(cfg)
    if on:
        fallback_check()
    else:
        _set_fallback(False)
    return dns_status()
