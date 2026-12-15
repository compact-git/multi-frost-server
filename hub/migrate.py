"""外付けのディスクへの引っ越し:microSD で動いている今の環境を、USB や HAT(NVMe)でつないだ外付けのディスク(SSD・HDD・NVMe など。
microSD 以外なら何でも候補にする)に OS ごと移す。

dd でディスクを丸ごと写すと、動いている最中のファイル(Docker のデータベースなど)が壊れた状態で写ることがあるので、
次のやり方にしている(rpi-clone と同じ考え方):
  1. SSD に、microSD と同じ形の区画を作る(起動用の FAT は同じ大きさ、OS の区画は SSD いっぱいまで=サイズ調整)
  2. 起動用の区画をコピーし、OS の区画は rsync で写す(1 回目は動かしたまま、2 回目は Docker などを止めて差分だけ)
  3. SSD 側の cmdline.txt と fstab を SSD の区画(PARTUUID)に書き換える
  4. (選んだとき)起動の順番を「SSD → microSD」にする(EEPROM の BOOT_ORDER)
終わったら、電源を切って microSD を抜く(抜かなくても SSD から起動する)。
"""
import json
import os
import re
import shutil
import subprocess
import time

from core import run

MNT = "/mnt/mfs-migrate"
EXCLUDES = ["/dev/*", "/proc/*", "/sys/*", "/run/*", "/tmp/*", "/mnt/*", "/media/*", "/lost+found",
            "/var/swap", "/swapfile", "/var/cache/apt/archives/*.deb", "/var/lib/docker/tmp/*",
            "/var/lib/multi-frost-server/migrate-last.json"]   # 写している最中の「写しています」を SSD に持ち込まない


def _lsblk():
    r = subprocess.run(["lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,SIZE,MODEL,SERIAL,TRAN,RM,ROTA,MOUNTPOINTS,FSTYPE,LABEL,PKNAME"],
                       capture_output=True, text=True, timeout=15)
    return json.loads(r.stdout or "{}").get("blockdevices", [])


def _flag(v):
    return v in (True, 1, "1", "true")


def _src_of(path):
    r = subprocess.run(["findmnt", "-n", "-o", "SOURCE", path], capture_output=True, text=True, timeout=5)
    return r.stdout.strip()


def _disk_of(part):
    r = subprocess.run(["lsblk", "-n", "-o", "PKNAME", part], capture_output=True, text=True, timeout=5)
    return "/dev/" + r.stdout.strip().splitlines()[0] if r.stdout.strip() else ""


def _used_bytes():
    u = shutil.disk_usage("/").used
    try:
        u += shutil.disk_usage("/boot/firmware").used
    except OSError:
        pass
    return u


def _mounts(dev):
    out = []
    for c in [dev] + dev.get("children", []):
        out += [m for m in (c.get("mountpoints") or []) if m]
    return out


def status():
    """画面向け:今どこから起動しているかと、移せる先の候補。"""
    root = _src_of("/")
    boot_disk = _disk_of(root) if root.startswith("/dev/") else ""
    used = _used_bytes()
    cands = []
    for d in _lsblk():
        if d.get("type") != "disk" or d["path"] == boot_disk or d["name"].startswith(("mmcblk", "zram", "loop", "ram")):
            continue
        mps = _mounts(d)
        busy = [m for m in mps if not m.startswith("/media/")]      # 自動でつながれた /media だけなら外して使える
        speed = ""
        try:
            sysp = os.path.realpath(f"/sys/block/{d['name']}/device")
            while sysp and sysp != "/":
                if os.path.exists(sysp + "/speed"):
                    with open(sysp + "/speed") as f:
                        speed = f.read().strip()
                    break
                sysp = os.path.dirname(sysp)
        except OSError:
            pass
        tran = d.get("tran") or ("nvme" if d["name"].startswith("nvme") else "")
        rm, rota = _flag(d.get("rm")), _flag(d.get("rota"))
        kind = "nvme" if tran == "nvme" else "rm" if rm else "hdd" if rota else "ssd"   # 種類(画面の表示と注意)
        cands.append({"kind": kind, "usb_speed": speed, "path": d["path"], "model": (d.get("model") or "").strip(), "size": int(d.get("size") or 0),
                      "tran": d.get("tran") or ("nvme" if d["name"].startswith("nvme") else ""),
                      "mounts": mps, "busy": busy, "enough": int(d.get("size") or 0) > used * 1.1 + 600 * 1024 ** 2,
                      "parts": [{"path": c["path"], "fstype": c.get("fstype") or "", "label": c.get("label") or "",
                                 "size": int(c.get("size") or 0)} for c in d.get("children", [])]})
    model = ""
    try:
        with open("/proc/device-tree/model", encoding="utf-8", errors="replace") as f:
            model = f.read().strip("\x00 \n")
    except OSError:
        pass
    lr = last()
    if lr and lr.get("state") == "running" and not _RUNNING:
        if boot_disk and "mmcblk" not in boot_disk:
            # SSD などから起動している:これは写している最中に SSD へ一緒に写った記録(v0.9.86 までの引っ越し)。
            # 引っ越しは microSD 起動のときしか動かないので、ここで「写しています」なら写し終えて起動できたということ
            lr = {**lr, "state": "booted", "log": []}
        else:
            lr["state"] = "interrupted"     # 管理画面の再起動などで途中で止まった
    return {"last": lr, "running": _RUNNING, "boot_order": (bo := current_boot_order() if (lr and lr.get("state") in ("done", "booted")) or "mmcblk" not in boot_disk else ""),
            "boot_order_text": order_text(bo), "sd_first": sd_first(bo), "root": root, "boot_disk": boot_disk, "from_sd": "mmcblk" in boot_disk, "used": used,
            "pi5": "Pi 5" in model, "model": model, "targets": cands}


# ---------------------------------------------------------------- 実行
def _sh(job, cmd, check=True):
    rc, out = run(cmd, job, check=False)
    if check and rc != 0:
        raise RuntimeError(f"失敗しました: {' '.join(cmd) if isinstance(cmd, list) else cmd}")
    return rc, out


def _part(dev, n):
    return f"{dev}p{n}" if re.search(r"\d$", dev) else f"{dev}{n}"


def _rsync(job, src, dst, extra=(), tries=4):
    """rsync。途中で止まっても、続きから写し直す(写し終えたファイルは飛ばすので、だんだん早く終わる)。"""
    for i in range(tries):
        try:
            return _rsync_once(job, src, dst, extra)
        except DiskFull:
            raise                  # 写し直しても同じなので、すぐ止める
        except RuntimeError as e:
            if i == tries - 1:
                raise
            job.write(f"{e}。続きから写し直します({i + 2} 回目)")
            time.sleep(10)


class DiskFull(RuntimeError):
    pass


def _used(path):
    st = os.statvfs(path)
    return (st.f_blocks - st.f_bfree) * st.f_frsize


def _rsync_once(job, src, dst, extra=()):
    """rsync。進み具合は「SSD に写した量 ÷ microSD で使っている量」で、作業の窓に 5% ごとに出す
    (rsync 自身の % は、ファイルの一覧を少しずつ読むと当てにならないため)。
    -S:中身が空っぽの大きなファイル(sparse。/var/log/lastlog など)を、空っぽのまま写す。
    付けないと、見かけの大きさのまま書いて SSD があふれる(実機で 31 GB → 164 GB いっぱいになった)。"""
    cmd = ["rsync", "-aAXHxS", "--numeric-ids", "--delete", *extra, src, dst]
    job.write("$ " + " ".join(cmd))
    total = max(1, _used(src.rstrip("/") or "/"))
    base = _used(dst)
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    errs = []

    import threading

    def reader():
        for ln in p.stdout:
            ln = ln.strip()
            if ln:
                errs.append(ln)
                if len(errs) <= 30:
                    job.write("  " + ln[:200])
    th = threading.Thread(target=reader, daemon=True)
    th.start()
    last = -5
    while p.poll() is None:
        time.sleep(15)
        try:
            done = _used(dst)
        except OSError:
            continue
        pct = int(min(100, done * 100 / total))
        if pct >= last + 5:
            last = pct
            job.write(f"  コピー 約 {pct}%({done / 1e9:.1f} / {total / 1e9:.1f} GB)")
        # 写した量が、元の量よりずっと多い:どこかで思わぬ大きなものを写している。SSD があふれる前に止める
        if done - base > total * 1.3 + 2 * 1024 ** 3:
            p.kill()
            th.join(5)
            raise DiskFull(f"写した量({done / 1e9:.0f} GB)が、microSD で使っている量({total / 1e9:.0f} GB)をずっと超えたので止めました")
    th.join(5)
    rc = p.returncode
    if rc not in (0, 24):     # 24 = コピー中にファイルが消えた(動いているので普通にある)
        if any("No space left" in e for e in errs):
            raise DiskFull("移す先のディスクがいっぱいになりました")
        tail = subprocess.run(["bash", "-c", "dmesg -T | tail -n 8"], capture_output=True, text=True).stdout.strip()
        if tail:
            job.write("  (直前のカーネルの記録)\n" + "\n".join("  " + x for x in tail.splitlines()))
        raise RuntimeError(f"コピーが途中で止まりました(rsync {rc})")


def _set_boot_order(job, pi5, nvme, sd_first=False):
    """EEPROM の起動の順番を「SSD(NVMe / USB)→ microSD」に(sd_first なら microSD が先=初期値に戻す)。"""
    if not shutil.which("rpi-eeprom-config"):
        job.write("rpi-eeprom-config が無いので、起動の順番は変えませんでした")
        return
    r = subprocess.run(["rpi-eeprom-config"], capture_output=True, text=True, timeout=30)
    conf = r.stdout
    # BOOT_ORDER は「右の桁から」試す(1 = microSD、4 = USB、6 = NVMe、f = 最初から繰り返す)。
    # Pi 5 の初期値 0xf461 は microSD → NVMe → USB なので、そのままだと microSD から起動してしまう
    if sd_first:
        order = "0xf461" if pi5 else "0xf41"     # 初期値:microSD → (NVMe →) USB
    elif pi5:
        order = "0xf146" if nvme else "0xf164"   # NVMe → USB → microSD / USB → NVMe → microSD
    else:
        order = "0xf14"                          # Pi 4: USB → microSD
    lines = [ln for ln in conf.splitlines() if not ln.startswith("BOOT_ORDER=") and not (nvme and ln.startswith("PCIE_PROBE="))]
    lines.append(f"BOOT_ORDER={order}")
    if pi5 and nvme:
        lines.append("PCIE_PROBE=1")          # HAT+ に対応していない NVMe の基板でも見つけるように
    tmp = "/tmp/mfs-eeprom.conf"
    with open(tmp, "w") as f:
        f.write("\n".join(lines) + "\n")
    rc, _ = _sh(job, ["rpi-eeprom-config", "--apply", tmp], check=False)
    if rc == 0:
        job.write(f"起動の順番を「{order_text(order)}」にしました(次の再起動から)")
    else:
        job.write("起動の順番は変えられませんでした")


_BOOT_NAMES = {"1": "microSD", "4": "USB", "6": "NVMe", "2": "ネットワーク", "5": "USB(Pi 4 の場合 USB-C)", "7": "USB 2.0", "e": "停止"}


def order_text(order):
    """BOOT_ORDER(右の桁から試す)を「microSD → NVMe → USB」のような順に。"""
    d = (order or "").lower().replace("0x", "")
    names = [_BOOT_NAMES.get(c, c) for c in reversed(d) if c != "f"]
    return " → ".join(names)


def sd_first(order):
    d = (order or "").lower().replace("0x", "")
    return bool(d) and d[-1] == "1"


LAST = "/var/lib/multi-frost-server/migrate-last.json"
_RUNNING = False


def boot_order_only(job, first="ssd"):
    """起動の順番だけ変える(first="ssd":SSD を先に / "sd":microSD を先に)。"""
    st = status()
    lr = st.get("last") or {}
    tgt = lr.get("target", "") or st.get("boot_disk", "")
    _set_boot_order(job, st["pi5"], tgt.startswith("/dev/nvme"), sd_first=(first == "sd"))
    job.write("電源を入れ直す(再起動する)と、" + ("microSD が挿してあれば microSD から" if first == "sd" else "外付けのディスクから") + "起動します")


def current_boot_order():
    try:
        r = subprocess.run(["rpi-eeprom-config"], capture_output=True, text=True, timeout=30)
        m = re.search(r"^BOOT_ORDER=(\S+)", r.stdout, re.M)
        return m.group(1) if m else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def last():
    try:
        with open(LAST, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def run_migrate(job, target, boot_order=True):
    """引っ越し。結果と作業の記録を LAST に残す(画面から、終わったあとも見られるように)。"""
    started = time.time()

    def keep(state, err=""):
        try:
            os.makedirs(os.path.dirname(LAST), exist_ok=True)
            with open(LAST, "w", encoding="utf-8") as f:
                json.dump({"state": state, "error": err, "target": target, "started": started, "ended": time.time(),
                           "log": job.log[-400:]}, f, ensure_ascii=False)
        except OSError:
            pass
    global _RUNNING
    if _RUNNING:
        raise RuntimeError("引っ越しは、もう動いています")
    _RUNNING = True
    keep("running")
    try:
        _run_migrate(job, target, boot_order)
    except Exception as e:  # noqa: BLE001
        job.write(f"止まりました: {e}")
        keep("error", str(e))
        raise
    finally:
        _RUNNING = False
    keep("done")


def _run_migrate(job, target, boot_order=True):
    st = status()
    if not st["from_sd"]:
        raise RuntimeError("いまは microSD から起動していません(もう外付けのディスクで動いています)")
    t = next((x for x in st["targets"] if x["path"] == target), None)
    if not t:
        raise RuntimeError("移す先のドライブが見つかりません")
    if t["busy"]:
        raise RuntimeError("移す先のドライブは使用中です(" + ", ".join(t["busy"]) + ")。NAS や保存先に使っているドライブには移せません")
    if not t["enough"]:
        raise RuntimeError("移す先のドライブの大きさが足りません")
    src = st["boot_disk"]
    job.write(f"{src} → {target}({t['model']}、{t['size'] / 1e9:.0f} GB)に移します")
    if t.get("usb_speed") and t["usb_speed"].isdigit() and int(t["usb_speed"]) < 5000:
        job.write(f"⚠ このディスクは USB 2.0 の速さ({t['usb_speed']} Mbps)でつながっています。写すのに時間がかかり、移しても速くなりません。"
                  "Pi の青い USB 3.0 の口に、ハブを通さず直接つなぐのがおすすめです")

    for pkg, cmd in (("rsync", "rsync"), ("dosfstools", "mkfs.vfat"), ("parted", "parted")):
        if not shutil.which(cmd):
            _sh(job, ["apt-get", "install", "-y", pkg])
    for m in t["mounts"]:
        _sh(job, ["umount", "-l", m], check=False)

    # 1) 区画:起動用は microSD と同じ大きさ、OS の区画は残りぜんぶ
    r = subprocess.run(["sfdisk", "-d", src], capture_output=True, text=True, timeout=30)
    m = re.search(r"^\S+1 : start=\s*(\d+), size=\s*(\d+)", r.stdout, re.M)
    boot_start, boot_size = (int(m.group(1)), int(m.group(2))) if m else (8192, 1048576)
    label = "gpt" if t["size"] > 2 * 1024 ** 4 else "dos"
    job.write("移す先のディスクの中身を消して、区画を作っています")
    _sh(job, ["wipefs", "-a", target])
    layout = (f"label: {label}\nunit: sectors\n"
              f"start={boot_start}, size={boot_size}, type={'uefi' if label == 'gpt' else 'c'}\n"
              f"start={boot_start + boot_size}, type={'linux' if label == 'gpt' else '83'}\n")
    p = subprocess.run(["sfdisk", target], input=layout, capture_output=True, text=True, timeout=60)
    job.write(p.stdout + p.stderr)
    if p.returncode != 0:
        raise RuntimeError("区画を作れませんでした")
    _sh(job, ["partprobe", target], check=False)
    _sh(job, ["udevadm", "settle"], check=False)
    time.sleep(2)
    p1, p2 = _part(target, 1), _part(target, 2)
    _sh(job, ["mkfs.vfat", "-F", "32", "-n", "bootfs", p1])
    _sh(job, ["mkfs.ext4", "-F", "-L", "rootfs", p2])

    # 2) コピー
    os.makedirs(MNT, exist_ok=True)
    _sh(job, ["mount", p2, MNT])
    try:
        os.makedirs(MNT + "/boot/firmware", exist_ok=True)
        _sh(job, ["mount", p1, MNT + "/boot/firmware"])
        ex = [f"--exclude={x}" for x in EXCLUDES]
        job.write("OS の区画を写しています(1 回目。動かしたままです。大きさによって数十分かかります)")
        _rsync(job, "/", MNT + "/", ex)
        job.write("Docker などを止めて、変わった分だけ写しています(2 回目。数分、機能が止まります)")
        stopped = []
        for u in ("docker.socket", "docker.service", "mfs-assistant.service"):
            if subprocess.run(["systemctl", "is-active", "--quiet", u]).returncode == 0:
                subprocess.run(["systemctl", "stop", u], timeout=180)
                stopped.append(u)
        try:
            subprocess.run(["sync"])
            _rsync(job, "/", MNT + "/", ex)
        finally:
            for u in reversed(stopped):
                subprocess.run(["systemctl", "start", u], timeout=180)
            job.write("止めたものを動かし直しました")
        job.write("起動用の区画を写しています")
        _rsync(job, "/boot/firmware/", MNT + "/boot/firmware/", ["--no-perms", "--no-owner", "--no-group"])

        # 3) SSD の区画を指すように書き換え
        def puuid(dev):
            return subprocess.run(["blkid", "-s", "PARTUUID", "-o", "value", dev], capture_output=True, text=True).stdout.strip()
        old1, old2 = puuid(_part(src, 1)), puuid(_part(src, 2))
        new1, new2 = puuid(p1), puuid(p2)
        job.write(f"起動の設定を移す先のディスクに向けています(PARTUUID {old2} → {new2})")
        cl = MNT + "/boot/firmware/cmdline.txt"
        with open(cl, encoding="utf-8") as f:
            s = f.read()
        s = re.sub(r"root=\S+", f"root=PARTUUID={new2}", s)
        with open(cl, "w", encoding="utf-8") as f:
            f.write(s)
        fs = MNT + "/etc/fstab"
        with open(fs, encoding="utf-8") as f:
            s = f.read()
        if old1:
            s = s.replace(old1, new1)
        if old2:
            s = s.replace(old2, new2)
        s = re.sub(r"^/dev/mmcblk0p1(\s)", f"PARTUUID={new1}\\1", s, flags=re.M)
        s = re.sub(r"^/dev/mmcblk0p2(\s)", f"PARTUUID={new2}\\1", s, flags=re.M)
        with open(fs, "w", encoding="utf-8") as f:
            f.write(s)
    finally:
        subprocess.run(["sync"])
        subprocess.run(["umount", MNT + "/boot/firmware"])
        subprocess.run(["umount", MNT])

    # 4) 起動の順番
    if boot_order:
        _set_boot_order(job, st["pi5"], t["tran"] == "nvme" or target.startswith("/dev/nvme"))
    job.write("引っ越しが終わりました。電源を切って microSD を抜き、電源を入れ直すと外付けのディスクから起動します"
              "(起動の順番を変えたときは、microSD を挿したままでも外付けのディスクが先に使われます)。"
              "microSD は、うまく動かなかったときの控えとして、しばらく取っておいてください")
