"""Wi-Fi の状態表示と切断対策の設定。"""
import glob
import json
import os
import subprocess

from core import STATE_DIR, sh

GUARD_CONF = "/etc/multi-frost-server/wifi-guard.conf"
CHIP_CONF = "/etc/modprobe.d/mfs-brcmfmac.conf"
CHIP_OPT = "options brcmfmac feature_disable=0x82000"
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
        f.write(f"ENABLED={1 if on else 0}\nINTERVAL=30\n")


def set_chip_fix(on):
    """WPA2(または WPA2/WPA3 混在)のルーター向け。WPA3 専用ルーターではつながらなくなる。再起動で反映。"""
    if on:
        if not chip_fix_files():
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
