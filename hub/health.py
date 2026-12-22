"""フリーズの見張り(設定と状態)。見張りそのものは tools/mfs-health(mfs-health.service)。

- ON:Pi の部品の watchdog(systemd の RuntimeWatchdogSec=15s。systemd が止まると約 15 秒で再起動)と、
  mfs-health(使えない状態が続いたら、録画などを待ってから再起動)
- カーネルの異常(panic・oops)は、いつも 10 秒後に再起動(ON / OFF に関係なく)
- コンテナごとのメモリ管理(memory cgroup)が無効な Pi では、起動設定(cmdline.txt)で有効にする
  (Docker の mem_limit や、メモリを使いすぎたコンテナの見分けに要る。反映には Pi の再起動が 1 回要る)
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


CMDLINES = ["/boot/firmware/cmdline.txt", "/boot/cmdline.txt"]
CG_FLAG = "/var/lib/multi-frost-server/reboot-memory-cgroup"


def memory_cgroup_active():
    try:
        with open("/sys/fs/cgroup/cgroup.controllers", encoding="utf-8") as f:
            return "memory" in f.read().split()
    except OSError:
        return True   # cgroup v1 など:分からないときは触らない


def ensure_memory_cgroup():
    """memory cgroup を起動設定で有効にする(Raspberry Pi のカーネルは既定で無効のことがある)。
    書き換えたら、再起動が要ることを印のファイルで知らせる。"""
    if memory_cgroup_active():
        try:
            os.remove(CG_FLAG)
        except OSError:
            pass
        return False
    for path in CMDLINES:
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            line = f.read().strip()
        words = [w for w in line.split() if w != "cgroup_disable=memory"]
        for w in ("cgroup_enable=memory", "cgroup_memory=1"):
            if w not in words:
                words.append(w)
        new = " ".join(words)
        if new != line:
            if not os.path.exists(path + ".mfs-orig"):
                with open(path + ".mfs-orig", "w", encoding="utf-8") as f:
                    f.write(line + "\n")
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                f.write(new + "\n")
            os.replace(path + ".tmp", path)
        os.makedirs(os.path.dirname(CG_FLAG), exist_ok=True)
        with open(CG_FLAG, "w", encoding="utf-8") as f:
            f.write(path + "\n")
        return True
    return False


def reboot_needed():
    """キットの設定を反映するのに Pi の再起動が要るもの。"""
    return ["memory_cgroup"] if os.path.exists(CG_FLAG) and not memory_cgroup_active() else []


def unclean():
    """前回の起動が正常に終わらなかったとき(固まって watchdog がリセットした・電源が落ちたなど)の直前の状態。3 日以内だけ。"""
    import time
    u = _read(STATE).get("unclean") or None
    if not u:
        return None
    try:
        if time.time() - time.mktime(time.strptime(u["time"], "%Y-%m-%d %H:%M:%S")) > 3 * 86400:
            return None
    except (KeyError, ValueError, TypeError):
        return None
    snap = u.get("snap") or {}
    if snap.get("top"):   # 前の版で記録した docker:<id> も、名前と機能に読み替える
        snap["top"] = [resolve_top(x) for x in snap["top"]]
    return u


def resolve_top(x):
    """["docker:<id か 名前>", MB(, 機能)] → ["docker:<名前>", MB, 機能]。"""
    import glob
    n = x[0]
    if not n.startswith("docker:") or len(x) > 2:
        return x
    cid = n[7:]
    for p in glob.glob(f"/var/lib/docker/containers/{cid}*/config.v2.json")[:1] if all(c in "0123456789abcdef" for c in cid) else []:
        try:
            with open(p, encoding="utf-8") as f:
                c = json.load(f)
            proj = ((c.get("Config") or {}).get("Labels") or {}).get("com.docker.compose.project", "")
            return ["docker:" + (c.get("Name") or "").lstrip("/"), x[1], proj[4:] if proj.startswith("mfs-") else ""]
        except (OSError, ValueError):
            pass
    return x


def apply():
    import core
    if core.platform() != "pi":   # Linux 版:OS の起動設定・watchdog・カーネルの設定には手を出さない
        return
    try:
        ensure_memory_cgroup()
    except Exception:  # noqa: BLE001
        pass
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
            "pending": pend, "unclean": unclean(), "reboot_needed": reboot_needed(),
            "memory_cgroup": memory_cgroup_active()}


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
    return {"pending": pending(), "last": last, "unclean": unclean(), "reboot_needed": reboot_needed()}


def pending():
    """画面の帯用(家族向けのページにも出す)。"""
    p = _read(PENDING) or None
    if p:
        p["text"] = REASONS.get(p.get("reason"), p.get("reason"))
    return p


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "apply":
    apply()
