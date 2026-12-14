"""ブースター:一時的に重いときに、メモリを空けて、いらないファイルを片づける(ワンボタン)。
動いている機能は止めない。消すのは、消しても困らないもの(キャッシュ・古いログ・使っていない Docker の残り)だけ。"""
import glob
import os
import shutil
import subprocess
import time

from core import STATE_DIR


def _mem():
    m = {}
    with open("/proc/meminfo") as f:
        for ln in f:
            k, v = ln.split(":", 1)
            m[k] = int(v.split()[0]) * 1024
    return m


def _free_disk(path="/"):
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return 0


def _gb(n):
    return f"{n / 1024 ** 3:.2f} GB"


def _mb(n):
    return f"{n / 1024 ** 2:.0f} MB"


def _sh(job, cmd, timeout=300):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (r.stdout + r.stderr).strip().splitlines()
        return r.returncode, out
    except (OSError, subprocess.SubprocessError) as e:
        job.write(f"  ({' '.join(cmd[:2])} はできませんでした: {e})")
        return 1, []


def _old_files(pattern, days):
    lim = time.time() - days * 86400
    out = []
    for p in glob.glob(pattern):
        try:
            if os.path.getmtime(p) < lim:
                out.append(p)
        except OSError:
            pass
    return out


def run(job):
    m0, d0 = _mem(), _free_disk("/")
    job.write(f"始める前: 使えるメモリ {_gb(m0['MemAvailable'])} / スワップ使用 {_mb(m0['SwapTotal'] - m0['SwapFree'])}"
              f" / microSD などの空き {_gb(d0)}")

    # 1) ファイルの片づけ
    job.write("古いログ(システムの記録)を小さくしています")
    _sh(job, ["journalctl", "--vacuum-size=200M", "--vacuum-time=14d"])
    job.write("パッケージのダウンロードの残りを消しています")
    _sh(job, ["apt-get", "clean"])
    if shutil.which("docker"):
        job.write("Docker の使っていない残り(名前のないイメージ・作業用キャッシュ)を消しています")
        _sh(job, ["docker", "image", "prune", "-f"], timeout=600)
        _sh(job, ["docker", "builder", "prune", "-f"], timeout=600)
    n = 0
    for p in _old_files("/tmp/*", 3) + _old_files("/var/tmp/*", 7):
        try:
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
            n += 1
        except OSError:
            pass
    # キットの作業の残り(タイムフリーの保存を途中で止めたときの .tf-* など、1 日以上前のもの)
    left = []
    for pat in (os.path.join(STATE_DIR, "*", ".tf-*"), os.path.join(STATE_DIR, "*", "*", ".tf-*"),
                "/srv/*/radio-temp/*/.tf-*", "/srv/*/*/radio-temp/*/.tf-*"):
        left += _old_files(pat, 1)
    for p in left:
        shutil.rmtree(p, ignore_errors=True)
        n += 1
    if n:
        job.write(f"一時ファイルを {n} 個消しました(数日前より古いものだけ)")

    # 2) メモリ
    job.write("ディスクに書き残しを書き出して、メモリのキャッシュを空けています")
    os.sync()
    for path, val in (("/proc/sys/vm/drop_caches", "3"), ("/proc/sys/vm/compact_memory", "1")):
        try:
            with open(path, "w") as f:
                f.write(val)
        except OSError:
            pass
    m = _mem()
    used_swap = m["SwapTotal"] - m["SwapFree"]
    if used_swap > 50 * 1024 ** 2:
        if m["MemAvailable"] > used_swap + 512 * 1024 ** 2:
            job.write(f"スワップ({_mb(used_swap)})をメモリに戻しています(少し時間がかかります)")
            _sh(job, ["swapoff", "-a"], timeout=900)
            _sh(job, ["swapon", "-a"])
        else:
            job.write("スワップはメモリに戻せる余裕がないので、そのままにしました")

    # 3) キットの中でメモリを使いすぎているもの(AI アシスタントは止めずに入れ直すだけ)
    try:
        r = subprocess.run(["systemctl", "show", "-p", "MemoryCurrent", "--value", "mfs-assistant.service"],
                           capture_output=True, text=True, timeout=5)
        cur = int((r.stdout or "0").strip() or 0) if (r.stdout or "").strip().isdigit() else 0
        if cur > 500 * 1024 ** 2:
            job.write(f"AI アシスタントが {_mb(cur)} 使っていたので、入れ直しました")
            subprocess.run(["systemctl", "restart", "mfs-assistant.service"], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass

    m1, d1 = _mem(), _free_disk("/")
    job.write(f"終わったあと: 使えるメモリ {_gb(m1['MemAvailable'])}"
              f"({'+' if m1['MemAvailable'] >= m0['MemAvailable'] else ''}{_mb(m1['MemAvailable'] - m0['MemAvailable'])})"
              f" / microSD などの空き {_gb(d1)}({'+' if d1 >= d0 else ''}{_mb(d1 - d0)})")
    # まだ重いときの手がかり:メモリを多く使っているもの
    try:
        r = subprocess.run(["ps", "-eo", "rss=,comm=", "--sort=-rss"], capture_output=True, text=True, timeout=5)
        top = [ln.split(None, 1) for ln in r.stdout.strip().splitlines()[:5]]
        job.write("いまメモリを多く使っているもの: " + "、".join(f"{c} {_mb(int(s) * 1024)}" for s, c in top if s.isdigit()))
    except (OSError, subprocess.SubprocessError):
        pass
    job.write("動いている機能は止めていません。それでも重いときは、上の一覧で多く使っているものを確かめてください")
