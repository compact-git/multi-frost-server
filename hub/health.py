"""フリーズの見張り(設定と状態)。見張りそのものは tools/mfs-health(mfs-health.service)。

- ON:Pi の部品の watchdog(systemd の RuntimeWatchdogSec=15s。systemd が止まると約 15 秒で再起動)と、
  mfs-health(使えない状態が続いたら、録画などを待ってから再起動)
- カーネルの異常(panic・oops)は、いつも 10 秒後に再起動(ON / OFF に関係なく)
"""
import json
import os
import subprocess
import sys

CONF = "/etc/multi-frost-server/health.json"
STATE = "/var/lib/multi-frost-server/health.json"
PENDING = "/run/mfs-health/pending.json"
WD_CONF = "/etc/systemd/system.conf.d/90-mfs-watchdog.conf"
SYSCTL = "/etc/sysctl.d/90-mfs-panic.conf"
REASONS = {"memory": "メモリ不足で処理が進まなかった", "hub": "管理画面が応答しなかった",
           "network": "ネットワークが長く切れていた"}


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def enabled():
    return _read(CONF).get("enabled", True)


def apply():
    on = enabled()
    os.makedirs(os.path.dirname(SYSCTL), exist_ok=True)
    with open(SYSCTL, "w", encoding="utf-8") as f:
        f.write("# Multi Frost Server: カーネルの異常で止まったら 10 秒後に再起動\nkernel.panic = 10\nkernel.panic_on_oops = 1\n")
    subprocess.run(["sysctl", "-q", "-p", SYSCTL], capture_output=True)
    want = "[Manager]\nRuntimeWatchdogSec=15s\nRebootWatchdogSec=2min\n" if on else None
    try:
        with open(WD_CONF, encoding="utf-8") as f:
            cur = f.read()
    except OSError:
        cur = None
    if want != cur:
        if want:
            os.makedirs(os.path.dirname(WD_CONF), exist_ok=True)
            with open(WD_CONF, "w", encoding="utf-8") as f:
                f.write(want)
        else:
            try:
                os.remove(WD_CONF)
            except OSError:
                pass
        subprocess.run(["systemctl", "daemon-reexec"], capture_output=True)   # watchdog の設定を読み直す


def set_enabled(on):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    with open(CONF, "w", encoding="utf-8") as f:
        json.dump({"enabled": bool(on)}, f)
    apply()
    return status()


def status():
    s = _read(STATE)
    import time
    day = time.strftime("%Y-%m-%d")
    last = s.get("last") or None
    if last:
        last = {**last, "text": REASONS.get(last.get("reason"), last.get("reason"))}
    wd = subprocess.run(["systemctl", "show", "-p", "RuntimeWatchdogUSec", "--value"],
                        capture_output=True, text=True).stdout.strip()
    pend = _read(PENDING) or None
    if pend:
        pend["text"] = REASONS.get(pend.get("reason"), pend.get("reason"))
    return {"enabled": enabled(), "last": last,
            "today": len([x for x in s.get("reboots", []) if x.get("time", "").startswith(day)]),
            "hw_watchdog": bool(wd) and wd not in ("0", "infinity"), "hw_watchdog_value": wd,
            "active": subprocess.run(["systemctl", "is-active", "--quiet", "mfs-health.service"]).returncode == 0,
            "pending": pend}


def home():
    """ホームの帯用:待っている再起動と、3 日以内に見張りがした再起動。"""
    import time
    last = _read(STATE).get("last") or None
    if last:
        try:
            if time.time() - time.mktime(time.strptime(last["time"], "%Y-%m-%d %H:%M:%S")) > 3 * 86400:
                last = None
        except (KeyError, ValueError):
            last = None
    if last:
        last = {**last, "text": REASONS.get(last.get("reason"), last.get("reason"))}
    return {"pending": pending(), "last": last}


def pending():
    """画面の帯用(家族向けのページにも出す)。"""
    p = _read(PENDING) or None
    if p:
        p["text"] = REASONS.get(p.get("reason"), p.get("reason"))
    return p


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "apply":
    apply()
