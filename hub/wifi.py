"""Wi-Fi の状態表示と切断対策の設定、DNS(名前解決)の確認と予備 DNS の設定。"""
import glob
import json
import os
import socket
import subprocess

from core import STATE_DIR, sh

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
    st = {"iface": os.path.isdir("/sys/class/net/wlan0"), "guard": _guard_enabled(),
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


def set_guard(on):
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
FALLBACK_DNS = "1.1.1.1 8.8.8.8"
TEST_HOSTS = ["registry-1.docker.io", "ghcr.io", "radiko.jp"]


def _active_connections():
    out = []
    for line in sh(["nmcli", "-t", "-f", "NAME,TYPE,DEVICE", "connection", "show", "--active"]).splitlines():
        parts = line.rsplit(":", 2)
        if len(parts) == 3 and parts[1] in ("802-11-wireless", "802-3-ethernet"):
            out.append({"name": parts[0].replace("\\:", ":"), "type": parts[1], "device": parts[2]})
    return out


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
    fallback = any(FALLBACK_DNS.split()[0] in sh(["nmcli", "-g", "ipv4.dns", "connection", "show", c["name"]])
                   for c in conns)
    return {"servers": servers, "tests": tests, "fallback": fallback,
            "connections": [c["name"] for c in conns]}


def set_fallback_dns(on):
    """使用中の接続に予備の DNS を足す(ルーターの DNS もそのまま使う)。設定は再起動後も残る。"""
    conns = _active_connections()
    if not conns:
        raise RuntimeError("使用中のネットワーク接続がありません")
    for c in conns:
        subprocess.run(["nmcli", "connection", "modify", c["name"], "ipv4.dns", FALLBACK_DNS if on else ""],
                       capture_output=True)
        # 接続を切らずに反映。できなければ接続し直す
        if subprocess.run(["nmcli", "device", "reapply", c["device"]], capture_output=True).returncode != 0:
            subprocess.run(["nmcli", "connection", "up", c["name"]], capture_output=True)
    return dns_status()
