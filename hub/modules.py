"""機能モジュールの定義と ON/OFF 処理。"""
import base64
import io
import json
import time
import os
import re
import secrets
import shutil
import subprocess
import threading
import urllib.request
import zipfile

from core import (write_container_resolv, KIT_DIR, STATE_DIR, VERSIONS, data_root, is_pi5, load_config,
                  module_cfg, run, save_config, sh)

# 各モジュールの表示順・種別・ポート
MODULES = [
    {"id": "vpn",    "kind": "external", "port": None},
    {"id": "adblock", "kind": "compose", "port": 8053, "path": "/admin/"},
    {"id": "nas",    "kind": "omv",      "port": 8080},
    {"id": "tv",     "kind": "compose",  "port": 8888},
    {"id": "media",  "kind": "compose",  "port": 8096},
    {"id": "music",  "kind": "compose",  "port": 8095},
    {"id": "irl",    "kind": "compose",  "port": None},
    {"id": "patrol", "kind": "compose",  "port": 8585},
    {"id": "immich", "kind": "compose",  "port": 2283},
    {"id": "cloud",  "kind": "compose",  "port": 8081},
    {"id": "radio",  "kind": "internal", "port": None},
    {"id": "game",   "kind": "internal", "port": None},
    {"id": "audio",  "kind": "internal", "port": None},
    {"id": "assistant", "kind": "internal", "port": None},
    {"id": "minecraft", "kind": "compose", "port": None},
    {"id": "tunnel", "kind": "compose",  "port": None},
    # DDNS はカードをなくし、マイクラの設定の中へ(ポート開放で公開するとき専用。hub/ddns.py)
]
MODULE_IDS = [m["id"] for m in MODULES]


def visible_ids():
    """このキットの種類で画面に出すカード(Multi は全部、単独キットはその機能だけ)。"""
    import core
    keep = core.edition_modules()
    return list(MODULE_IDS) if keep is None else [i for i in MODULE_IDS if i in keep]


def mdef(mid):
    for m in MODULES:
        if m["id"] == mid:
            return m
    raise KeyError(mid)


# ================================================================ docker helpers
def compose_cmd():
    if subprocess.run(["docker", "compose", "version"], capture_output=True).returncode == 0:
        return ["docker", "compose"]
    return ["docker-compose"]


def mirror_name(image):
    """chinachu/mirakurun:4.0 -> ghcr.io/compact-git/multi-frost-server-mirror/chinachu-mirakurun:4.0"""
    name, _, tag = image.rpartition(":") if ":" in image.split("/")[-1] else (image, "", "latest")
    return f"{VERSIONS.get('MIRROR_REGISTRY')}/{name.replace('/', '-')}:{tag}"


def ensure_image(job, image):
    """上流から取得し、失敗したらミラーから取得して元の名前を付け直す。"""
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode == 0:
        return
    rc, out = run(["docker", "pull", image], job, check=False)
    if rc == 0:
        return
    dns_msg = ("名前解決(DNS)に失敗しました。ルーターの DNS が不調です。"
               "「設定 → ネットワーク」で「予備の DNS を使う」を ON にしてから、もう一度 ON にしてください")
    dns_words = ("misbehaving", "no such host", "i/o timeout", "Temporary failure in name resolution",
                 "Name or service not known", "connection refused")
    if "lookup " in out and any(w in out for w in dns_words):
        if "Temporary failure" in out:
            raise RuntimeError("名前解決(DNS)ができません。ネットワークが切れているか、DNS の設定がありません。"
                               "「設定 → ネットワーク」で状態を確認し、「予備の DNS を使う」を ON にしてから、もう一度 ON にしてください")
        raise RuntimeError(dns_msg)
    alt = mirror_name(image)
    job.write(f"上流から取得できないため、ミラーを使います: {alt}")
    rc, out = run(["docker", "pull", alt], job, check=False)
    if rc != 0:
        raise RuntimeError("ミラーからも取得できませんでした")
    run(["docker", "tag", alt, image], job)


def env_path(mid):
    return os.path.join(STATE_DIR, "env", f"{mid}.env")


def write_env(mid, values):
    os.makedirs(os.path.dirname(env_path(mid)), exist_ok=True)
    with open(env_path(mid), "w", encoding="utf-8") as f:
        for k, v in values.items():
            f.write(f"{k}={v}\n")
    os.chmod(env_path(mid), 0o600)


def compose(job, mid, *args):
    write_container_resolv()   # ホストのネットワークで動くコンテナ用の DNS
    files = [os.path.join(KIT_DIR, "modules", mid, "compose.yml")]
    if mid == "minecraft":      # playit.gg の中継は、使うときだけ足す(止めるときは一緒に止める)
        import minecraft
        files = minecraft.compose_files(for_up=bool(args) and args[0] in ("up", "start", "restart"))
    if mid == "irl":            # SRTLA の受け口は、使うときだけ足す
        import irl
        files = irl.compose_files(for_up=bool(args) and args[0] in ("up", "start", "restart"))
    if mid == "patrol":         # Patrol Frost Server のソースに入っている compose.yml をそのまま使う
        import patrol
        files = [patrol.compose_file()]
    if mid == "immich":         # AI(顔・言葉での検索)は使うときだけ足す
        import immich
        files = immich.compose_files(os.path.join(KIT_DIR, "modules", "immich"))
    base = compose_cmd() + ["--env-file", env_path(mid)]
    for f in files:
        base += ["-f", f]
    base += ["-p", f"mfs-{mid}"]
    return run(base + list(args), job)


def tunnel_token(text):
    """貼り付けられた文字(トークンだけ、またはインストール用のコマンド丸ごと)からトークンを取り出して確かめる。"""
    text = (text or "").strip()
    if not text:
        raise RuntimeError("Cloudflare Tunnel のトークンを貼り付けてください")
    cands = re.findall(r"eyJ[A-Za-z0-9+/_\-]+=*", text)
    for tok in sorted(cands, key=len, reverse=True):
        data = None
        for dec in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                data = json.loads(dec(tok.rstrip("=") + "=" * (-len(tok.rstrip("=")) % 4)))
                break
            except (ValueError, json.JSONDecodeError):
                continue
        if isinstance(data, dict) and data.get("a") and data.get("t") and data.get("s"):
            return tok
    raise RuntimeError("Cloudflare Tunnel のトークンが正しくありません。Cloudflare の画面に出る eyJ で始まる長い文字列"
                       "(またはそれを含むコマンド全体)を、途中で切れないようにコピーして貼り付けてください")


TUNNEL_TARGETS = {"dash": 80, "cloud": 8081, "immich": 2283, "patrol": 8585, "media": 8096, "tv": 8888, "other": None}


def tunnel_hosts(value):
    """Tunnel カードの「公開ホスト名」の一覧を確かめて整える。[{host, target}]"""
    try:
        rows = json.loads(value) if isinstance(value, str) else value
    except json.JSONDecodeError:
        raise RuntimeError("公開ホスト名の一覧を読めませんでした")
    res = []
    for r in rows or []:
        h = str((r or {}).get("host", "")).strip().lower()
        h = re.sub(r"^https?://", "", h).split("/")[0]
        if not h:
            continue
        if not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+", h):
            raise RuntimeError(f"ホスト名が正しくありません: {h}")
        tg = r.get("target") if r.get("target") in TUNNEL_TARGETS else "other"
        if h not in [x["host"] for x in res]:
            res.append({"host": h, "target": tg})
    return res


# 外から使うことの多い機能(カードの ID → Cloudflare Tunnel の公開先の名前)
OUTSIDE_TARGETS = {"immich": "immich", "cloud": "cloud", "media": "media", "patrol": "patrol"}


def tunnel_host_list(cfg, target=None):
    rows = (module_cfg(cfg, "tunnel")["settings"].get("hosts") or [])
    return [r["host"] for r in rows if target is None or r.get("target") == target]


def container_logs(mid, n=60):
    """その機能のコンテナのログ(動かないときの原因を見る)。"""
    res = []
    for c in project_containers(mid):
        out = subprocess.run(["docker", "logs", "--tail", str(n), c["name"]], capture_output=True, text=True)
        res.append({"name": c["name"], "state": c["state"], "status": c["status"],
                    "log": (out.stdout + out.stderr).strip().splitlines()[-n:]})
    return res


def project_containers(mid):
    out = sh(["docker", "ps", "-a", "--filter", f"label=com.docker.compose.project=mfs-{mid}",
              "--format", "{{json .}}"])
    res = []
    for line in out.splitlines():
        try:
            c = json.loads(line)
            res.append({"name": c.get("Names"), "state": c.get("State"), "status": c.get("Status")})
        except json.JSONDecodeError:
            pass
    return res


def common_env(cfg, mid=None):
    return {"TZ": "Asia/Tokyo", "MFS_DATA": data_root(cfg, mid), "MFS_STATE": STATE_DIR}


# ================================================================ 地デジ
TV_STATE = os.path.join(STATE_DIR, "tv")
FIRMWARE = "/lib/firmware/isdbt_rio.inp"
# OS の配布(Ubuntu の linux-firmware など)は圧縮して置くことがある。カーネルはどれでも読める
FIRMWARE_ANY = [FIRMWARE, FIRMWARE + ".zst", FIRMWARE + ".xz"]
OLD_DRIVER_PAGE = "https://plex-net.co.jp/old-driver/"   # メーカーの旧ドライバのページ(手で取るとき)


def firmware_ok():
    return any(os.path.exists(p) for p in FIRMWARE_ANY)


TUNER_IDS = ("3275:0080", "0511:0045")     # PX-S1UD V2.0 / 初代
DVB_DEV = "/dev/dvb/adapter0/frontend0"


def tuner_usb():
    """チューナーの USB の場所(sysfs の名前 3-2.2 など)。見つからなければ None。"""
    base = "/sys/bus/usb/devices"
    try:
        names = os.listdir(base)
    except OSError:
        return None
    for n in names:
        try:
            with open(os.path.join(base, n, "idVendor")) as f:
                v = f.read().strip()
            with open(os.path.join(base, n, "idProduct")) as f:
                pr = f.read().strip()
        except OSError:
            continue
        if f"{v}:{pr}" in TUNER_IDS:
            return n
    return None


def tv_check():
    usb = sh("lsusb")
    tuner = bool(tuner_usb()) or any(i in usb for i in TUNER_IDS) or "PX-S1UD" in usb
    dvb = os.path.exists(DVB_DEV)
    return {
        "tuner": tuner,
        "dvb": dvb,
        "stuck": tuner and not dvb,      # USB には見えているのに、使える状態になっていない(つなぎ直しで戻る)
        "firmware": firmware_ok(),
        "reader": bool(re.search(r"(Smart ?Card|SCR3310|NTT|ACR|Reader|CCID|076b:|04e6:)", usb, re.I)),
        "model": "Pi 5" if is_pi5() else "Pi 4 以前",
    }


BCAS_ATR = "3B F0 12 00 FF 91 81 B1"   # B-CAS カードの ATR(カードが名乗る最初の情報)の頭


def tv_card_test():
    """カードの読み取りテスト:地デジのコンテナの中で、カードリーダーと B-CAS カードを確かめる。
    返り値 result: ok(B-CAS を認識)/ other(カードはあるが B-CAS ではないかも)/ nocard / noreader / stopped"""
    c = "mfs-mirakurun"
    r = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", c], capture_output=True, text=True)
    if r.stdout.strip() != "true":
        return {"result": "stopped"}
    # 前の版で作ったコンテナには pcsc-tools が無いので、その場で入れる(作り直すと Dockerfile のものになる)
    subprocess.run(["docker", "exec", c, "sh", "-c", "command -v pcsc_scan >/dev/null || (apt-get update -qq && "
                    "DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends pcsc-tools >/dev/null)"],
                   capture_output=True, timeout=300)
    r = subprocess.run(["docker", "exec", c, "timeout", "6", "pcsc_scan", "-n"], capture_output=True, text=True, timeout=30)
    out = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", r.stdout + r.stderr)    # 色の指定を取る
    readers = sorted(set(re.findall(r"Reader \d+: (.+)", out)))
    atr = (re.findall(r"ATR: ([0-9A-F ]+)", out) or [""])[-1].strip()
    if not readers:
        res = "noreader"
    elif atr:
        res = "ok" if atr.upper().startswith(BCAS_ATR) else "other"
    else:
        res = "nocard"
    return {"result": res, "readers": readers, "atr": atr, "log": out[-1500:]}


def install_firmware_bytes(job, blob):
    if blob[:2] == b"PK":     # メーカーの zip のまま取り込んだとき
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            names = [n for n in z.namelist() if n.lower().endswith("isdbt_rio.inp")]
            if not names:
                raise RuntimeError("zip の中に isdbt_rio.inp がありません(PX-S1UD のドライバの zip か確かめてください)")
            blob = z.read(names[0])
            job.write(f"zip から {names[0]} を取り出しました")
    if len(blob) < 1024:
        raise RuntimeError("ファイルが小さすぎます(isdbt_rio.inp ではないようです)")
    try:
        with open(FIRMWARE, "rb") as f:
            if f.read() == blob:
                job.write(f"{FIRMWARE} は同じものが入っています(何もしません)")
                return
    except OSError:
        pass
    with open(FIRMWARE, "wb") as f:
        f.write(blob)
    job.write(f"{FIRMWARE} に配置しました ({len(blob)} bytes)")
    _after_firmware(job)


def _after_firmware(job):
    """ファームウェアを置いたあと:チューナーがもう使える状態なら何もしない(ドライバだけを入れ直すと、
    PX-S1UD は応答しなくなり、抜き差しが要る)。使えない状態なら、つなぎ直しを試す。"""
    if os.path.exists(DVB_DEV):
        job.write("チューナーは使える状態なので、そのままにします(新しいファームウェアは、次にチューナーをつなぎ直したときから使われます)")
        return
    if tuner_usb():
        reconnect_tuner(job)
    else:
        job.write("チューナーが見つかりません。USB に差すと、自動でファームウェアが読み込まれます")


def _usb_reset(dev, job):
    """USB のリセット(機器を一度つなぎ直したのと同じ合図)。電源は切らない。"""
    import fcntl
    base = f"/sys/bus/usb/devices/{dev}"
    with open(base + "/busnum") as f:
        bus = int(f.read())
    with open(base + "/devnum") as f:
        num = int(f.read())
    path = f"/dev/bus/usb/{bus:03d}/{num:03d}"
    job.write(f"USB のリセット: {dev}({path})")
    with open(path, "wb") as f:
        fcntl.ioctl(f, 0x5514)      # USBDEVFS_RESET


def _root_usb_paths():
    """システムのディスク(/ と /boot/firmware)がつながっている USB の場所。電源を切ってはいけない。"""
    out = set()
    for mnt in ("/", "/boot/firmware"):
        src = sh(f"findmnt -no SOURCE {mnt}").strip()
        if not src.startswith("/dev/"):
            continue
        disk = sh(f"lsblk -no PKNAME {src}").strip() or os.path.basename(src)
        real = os.path.realpath(f"/sys/block/{disk}")
        for part in real.split("/"):
            if re.match(r"^\d+-[\d.]+$", part):
                out.add(part)
    return out


def _port_power_cycle(dev, job):
    """ハブが「差し込み口ごとの電源」に対応しているときだけ、チューナーの差し込み口の電源を入れ直す(uhubctl)。
    システムのディスクと同じ差し込み口・まとめて切れるハブ(ganged)では行わない。"""
    if "-" not in dev:
        return False
    hub, port = dev.rsplit(".", 1) if "." in dev else dev.split("-", 1)    # 3-2.2 → ハブ 3-2 の 2 番 / 3-1 → ルート 3 の 1 番
    roots = _root_usb_paths()
    # 同じハブにシステムのディスクがあるときはしない(「差し込み口ごと」と名乗っていても、実際はまとめて切れるハブがある)
    if any(r == hub or r.startswith(hub + ".") or r.rsplit(".", 1)[0] == hub or "." not in r and "." not in dev
           and r.split("-")[0] == hub for r in roots):
        job.write("システムのディスクと同じハブにつながっているので、電源の入れ直しはしません(ディスクの電源まで切れるおそれがあるため)")
        return False
    if not shutil.which("uhubctl"):
        run("DEBIAN_FRONTEND=noninteractive apt-get install -y uhubctl", job, check=False, timeout=300)
    if not shutil.which("uhubctl"):
        return False
    info = sh(f"uhubctl -l {hub}")
    if "ppps" not in info:
        job.write(f"ハブ {hub} は差し込み口ごとの電源の入れ直しに対応していません")
        return False
    job.write(f"ハブ {hub} の差し込み口 {port} の電源を入れ直します")
    run(f"uhubctl -l {hub} -p {port} -a cycle -d 3", job, check=False, timeout=60)
    return True


def reconnect_tuner(job):
    """チューナーをつなぎ直す(抜き差しできない人向け):地デジを止める → USB のリセット →
    (対応ハブなら)差し込み口の電源の入れ直し → 使える状態を確かめて地デジを起こす。"""
    dev = tuner_usb()
    if not dev:
        raise RuntimeError("チューナーが USB に見つかりません。差さっているか、別の差し込み口で試してください")
    running = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", "mfs-mirakurun"],
                             capture_output=True, text=True).stdout.strip() == "true"
    if running:
        job.write("地デジ(Mirakurun)をいったん止めます")
        subprocess.run(["docker", "stop", "mfs-mirakurun"], capture_output=True, timeout=120)
    ok = False
    try:
        for step in ("reset", "power"):
            try:
                if step == "reset":
                    _usb_reset(dev, job)
                elif not _port_power_cycle(dev, job):
                    break
            except OSError as e:
                job.write(f"  できませんでした({e})")
                continue
            for _ in range(15):
                time.sleep(1)
                if os.path.exists(DVB_DEV):
                    ok = True
                    break
            if ok:
                break
            dev = tuner_usb() or dev
    finally:
        if running:
            subprocess.run(["docker", "start", "mfs-mirakurun"], capture_output=True, timeout=120)
            job.write("地デジ(Mirakurun)を起動し直しました")
    if ok:
        job.write("チューナーが使える状態に戻りました")
        return
    raise RuntimeError("ソフトでは戻せませんでした。チューナーを USB から抜いて 10 秒待ち、差し直してください"
                       "(Pi を再起動しても USB の電源は切れないことが多いので、抜き差しか、Pi の電源を一度切ってください)")


def _firmware_from_os(job):
    """1. OS のパッケージから入れる(Debian・Raspberry Pi OS:non-free-firmware の firmware-siano。Ubuntu:linux-firmware)。"""
    if firmware_ok():
        return True
    if shutil.which("apt-get"):
        job.write("OS のパッケージ(firmware-siano)から入れます")
        run("DEBIAN_FRONTEND=noninteractive apt-get install -y firmware-siano", job, check=False, timeout=600)
        if not firmware_ok():
            job.write("見つからないので、パッケージの一覧を更新してもう一度試します")
            run("apt-get update", job, check=False, timeout=600)
            run("DEBIAN_FRONTEND=noninteractive apt-get install -y firmware-siano", job, check=False, timeout=600)
        if not firmware_ok():
            run("DEBIAN_FRONTEND=noninteractive apt-get install -y linux-firmware", job, check=False, timeout=900)   # Ubuntu
    return firmware_ok()


def _firmware_from_maker(job):
    """2. メーカー(PLEX)の配布の zip から取り出す。URL は versions.lock(移ったら足す)。"""
    urls = [u.strip() for u in (VERSIONS.get("PXS1UD_DRIVER_URLS") or VERSIONS.get("PXS1UD_DRIVER_URL") or "").split(",") if u.strip()]
    alt = VERSIONS.get("SENSITIVE_MIRROR_URL")
    if alt and urls:
        urls.append(alt.rstrip("/") + "/" + os.path.basename(urls[0]))
    for url in urls:
        job.write(f"メーカー配布のドライバを取得: {url}")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "multi-frost-server"})
            blob = urllib.request.urlopen(req, timeout=60).read()
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                names = [n for n in z.namelist() if n.lower().endswith("isdbt_rio.inp")]
                if not names:
                    job.write("  この zip には isdbt_rio.inp がありません")
                    continue
                install_firmware_bytes(job, z.read(names[0]))
                return True
        except Exception as e:  # noqa: BLE001
            job.write(f"  取得できませんでした({e})")
    return False


def fetch_firmware(job):
    """チューナーのファームウェア(isdbt_rio.inp)を入れる:メーカーの配布 → OS のパッケージ → 手で取り込む案内。
    メーカーの Ver.1.0.1(89,812 バイト)が、PX-S1UD で広く使われてきたもの。OS のパッケージ(firmware-siano、85,840 バイト)は
    中身が違うので、メーカーから取れないときだけ使う。"""
    if _firmware_from_maker(job):
        return
    job.write("メーカーから取れなかったので、OS のパッケージを試します(メーカーの配布と中身が違うため、受信できるか確かめてください)")
    if _firmware_from_os(job):
        p = next(p for p in FIRMWARE_ANY if os.path.exists(p))
        job.write(f"{p} を使います(OS のパッケージ)")
        _after_firmware(job)
        return
    raise RuntimeError("取得できませんでした。メーカーの旧ドライバのページ(" + OLD_DRIVER_PAGE + ")から"
                       "「PX-S1UD Windows7/Vista/XP 32bit/64bit ドライバ」の zip を落とし、中の isdbt_rio.inp を"
                       "「ファイルを選んで取り込む」で入れてください(zip のままでも取り込めます)")


def tv_presets():
    """Pi 5 はソフトウェア(libx264)、Pi 4 はハードウェア(h264_v4l2m2m)でエンコード。"""
    if is_pi5():
        v720 = "-c:v libx264 -preset veryfast -tune zerolatency -vf yadif,scale=-2:720 -b:v 3000k -maxrate 3500k -bufsize 6000k -g 60"
        v480 = "-c:v libx264 -preset veryfast -tune zerolatency -vf yadif,scale=-2:480 -b:v 1200k -maxrate 1500k -bufsize 3000k -g 60"
        v1080 = "-c:v libx264 -preset superfast -tune zerolatency -vf yadif -b:v 6000k -maxrate 7000k -bufsize 12000k -g 60"
    else:
        v720 = "-c:v h264_v4l2m2m -pix_fmt yuv420p -vf yadif,scale=-2:720 -b:v 3000k -g 60"
        v480 = "-c:v h264_v4l2m2m -pix_fmt yuv420p -vf yadif,scale=-2:480 -b:v 1200k -g 60"
        v1080 = None
    return v720, v480, v1080


def render_epgstation_config(cfg):
    v720, v480, v1080 = tv_presets()
    a = "-c:a aac -ar 48000 -b:a 160k -ac 2"
    hls = ("%FFMPEG% -re -i pipe:0 -sn -threads 0 -ignore_unknown -max_muxing_queue_size 1024 "
           "-f hls -hls_time 2 -hls_list_size 10 -hls_allow_cache 1 "
           "-hls_segment_filename %streamFileDir%/stream%streamNum%-%09d.ts -hls_flags delete_segments "
           "{a} {v} -flags +loop-global_header %OUTPUT%")
    m2ts = "%FFMPEG% -re -i pipe:0 -sn -threads 0 -ignore_unknown -max_muxing_queue_size 1024 {a} {v} -y -f mpegts pipe:1"
    rec_hls = ("%FFMPEG% -i pipe:0 -sn -threads 0 -ignore_unknown -max_muxing_queue_size 1024 "
               "-f hls -hls_time 3 -hls_list_size 0 -hls_allow_cache 1 "
               "-hls_segment_filename %streamFileDir%/stream%streamNum%-%09d.ts "
               "{a} {v} -flags +loop-global_header %OUTPUT%")

    def q(s):
        return "'" + s.replace("'", "''") + "'"

    live_hls = [("720p", v720), ("480p", v480)] + ([("1080i→1080p", v1080)] if v1080 else [])
    lines = [
        "port: 8888",
        "mirakurunPath: http://127.0.0.1:40772/",
        "dbtype: sqlite",
        "sqlite:",
        "    extensions: []",
        "    regexp: false",
        "epgUpdateIntervalTime: 10",
        "conflictPriority: 1",
        "recPriority: 2",
        "recordedFormat: '%YEAR%年%MONTH%月%DAY%日%HOUR%時%MIN%分-%TITLE%'",
        "recordedFileExtension: .m2ts",
        "recorded:",
        "    - name: recorded",
        "      path: '%ROOT%/recorded'",
        "thumbnail: '%ROOT%/thumbnail'",
        "thumbnailSize: 480x270",
        "thumbnailPosition: 5",
        "ffmpeg: /usr/bin/ffmpeg",
        "ffprobe: /usr/bin/ffprobe",
        "encodeProcessNum: 1",
        "concurrentEncodeNum: 1",
        "encode:",                      # 録画のあと MP4 も作る(カードの設定で自動、または EPGStation の画面で選ぶ)
        f"    - name: {ENC_MODE}",
        "      cmd: '%NODE% /app/data/mfs-enc.cjs'",
        "      suffix: .mp4",
        f"      rate: {4.0 if is_pi5() else 2.0}",
        "urlscheme:",
        "    m2ts:",
        "        ios: vlc-x-callback://x-callback-url/stream?url=PROTOCOL://ADDRESS",
        "        android: intent://ADDRESS#Intent;package=org.videolan.vlc;type=video;scheme=PROTOCOL;S.browser_fallback_url=https%3A%2F%2Fplay.google.com%2Fstore%2Fapps%2Fdetails%3Fid%3Dorg.videolan.vlc;end",
        "        mac: vlc://PROTOCOL://ADDRESS",
        "        win: vlc://PROTOCOL://ADDRESS",
        "    video:",
        "        ios: vlc-x-callback://x-callback-url/stream?url=PROTOCOL://ADDRESS",
        "        android: intent://ADDRESS#Intent;package=org.videolan.vlc;type=video;scheme=PROTOCOL;S.browser_fallback_url=https%3A%2F%2Fplay.google.com%2Fstore%2Fapps%2Fdetails%3Fid%3Dorg.videolan.vlc;end",
        "        mac: vlc://PROTOCOL://ADDRESS",
        "        win: vlc://PROTOCOL://ADDRESS",
        "    download:",
        "        ios: vlc-x-callback://x-callback-url/download?url=PROTOCOL://ADDRESS&filename=FILENAME",
        "stream:",
        "    live:",
        "        ts:",
        "            m2ts:",
        "                - name: 無変換(アプリ向け・最高画質)",
        "                - name: 720p",
        "                  cmd: " + q(m2ts.format(a=a, v=v720)),
        # ブラウザでの視聴は HLS だけ(iPhone の Safari でも見られる)。書いておかないと EPGStation が
        # 見本の M2TS-LL・WebM・MP4 を足し、ブラウザでの初期値が M2TS-LL になる。M2TS は外部アプリ(VLC)用
        "            m2tsll: []",
        "            webm: []",
        "            mp4: []",
        "            hls:",
    ]
    for name, v in live_hls:
        lines += [f"                - name: {name}", "                  cmd: " + q(hls.format(a=a, v=v))]
    lines += ["    recorded:", "        ts:", "            webm: []", "            mp4: []", "            hls:"]
    for name, v in [("720p", v720), ("480p", v480)]:
        lines += [f"                - name: {name}", "                  cmd: " + q(rec_hls.format(a=a, v=v))]
    order = [int(x) for x in (module_cfg(cfg, "tv")["settings"].get("channel_order") or []) if str(x).isdigit()]
    if order:   # 番組表のチャンネル順(カードで並べ替えたもの)。書いていないチャンネルは、その後ろに元の順で並ぶ
        lines += ["channelOrder:"] + [f"    - {x}" for x in order]
    path = os.path.join(TV_STATE, "epgstation", "config.yml")
    os.makedirs(os.path.join(TV_STATE, "epgstation", "data"), exist_ok=True)
    with open(os.path.join(TV_STATE, "epgstation", "data", "mfs-enc.cjs"), "w", encoding="utf-8") as f:
        f.write(ENC_JS.replace("__VIDEO__", json.dumps(MP4_V_PI5 if is_pi5() else MP4_V_PI4)))
    text = "\n".join(lines) + "\n"
    try:
        with open(path, encoding="utf-8") as f:
            changed = f.read() != text
    except OSError:
        changed = True
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return changed


# 録画のあとに作る MP4(H.264・720p)。Pi 5 は CPU(libx264)、Pi 4 はハードウェア(h264_v4l2m2m)
ENC_MODE = "MP4(H.264・720p)"
MP4_V_PI5 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
MP4_V_PI4 = ["-c:v", "h264_v4l2m2m", "-pix_fmt", "yuv420p", "-b:v", "3000k"]
ENC_JS = r"""// Multi Frost Server が作る、EPGStation の MP4 変換(録画のあと)。書き換えてもキットが上書きします
const { spawn } = require('child_process');
const ffmpeg = process.env.FFMPEG || '/usr/bin/ffmpeg';
const height = parseInt(process.env.VIDEORESOLUTION, 10) || 1080;
const dual = parseInt(process.env.AUDIOCOMPONENTTYPE, 10) === 2;
const args = ['-y', '-analyzeduration', '10M', '-probesize', '32M'];
if (dual) args.push('-dual_mono_mode', 'main');
args.push('-i', process.env.INPUT, '-movflags', 'faststart', '-sn', '-ignore_unknown', '-max_muxing_queue_size', '1024',
  '-vf', height > 720 ? 'yadif,scale=-2:720' : 'yadif', '-aspect', '16:9', ...__VIDEO__,
  '-c:a', 'aac', '-ar', '48000', '-b:a', '160k', '-ac', '2', '-f', 'mp4', process.env.OUTPUT);
const child = spawn(ffmpeg, args);
child.stderr.on('data', d => process.stderr.write(d));
child.on('error', e => { console.error(e); process.exitCode = 1; });
child.on('close', code => { process.exitCode = code; });
process.on('SIGINT', () => child.kill('SIGINT'));
"""


# ---------------------------------------------------------------- Windows で VLC を開く準備(vlc:// を VLC へ渡す)
VLC_OPEN_PS1 = r"""# Multi Frost Server: ブラウザの vlc://(アドレス)を受け取り、VLC で開く
param([string]$u)
$u = $u -replace '^vlc:/*', ''
if ($u -match '^https?%3A') { $u = [uri]::UnescapeDataString($u) }
if ($u -match '^(https?):?/+(.*)$') { $u = $Matches[1] + '://' + $Matches[2] }
$cands = @()
foreach ($k in 'HKLM:\SOFTWARE\VideoLAN\VLC', 'HKLM:\SOFTWARE\WOW6432Node\VideoLAN\VLC') {
  $p = (Get-ItemProperty $k -ErrorAction SilentlyContinue).'(default)'
  if ($p) { $cands += $p }
}
$cands += "$env:ProgramFiles\VideoLAN\VLC\vlc.exe", "${env:ProgramFiles(x86)}\VideoLAN\VLC\vlc.exe", "$env:LOCALAPPDATA\Programs\VideoLAN\VLC\vlc.exe"
$vlc = $cands | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $vlc) {
  Add-Type -AssemblyName PresentationFramework
  [System.Windows.MessageBox]::Show("VLC が見つかりません。VLC を入れてから、もう一度お試しください。", "Multi Frost Server") | Out-Null
  Start-Process 'https://www.videolan.org/vlc/'
  exit 1
}
Start-Process -FilePath $vlc -ArgumentList ('"' + $u + '"')
"""

VLC_SETUP_CMD = r"""@echo off
setlocal
echo Multi Frost Server: ブラウザの「外部アプリで再生」を VLC で開けるようにします。
echo (このパソコンの、今のユーザーだけに登録します。管理者の権限はいりません)
echo.
set "DIR=%LOCALAPPDATA%\MultiFrostServer"
if not exist "%DIR%" mkdir "%DIR%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[IO.File]::WriteAllBytes('%DIR%\vlc-open.ps1',[Convert]::FromBase64String('__B64__'))"
if errorlevel 1 goto fail
reg add "HKCU\Software\Classes\vlc" /ve /d "URL:VLC (Multi Frost Server)" /f >nul || goto fail
reg add "HKCU\Software\Classes\vlc" /v "URL Protocol" /d "" /f >nul || goto fail
reg add "HKCU\Software\Classes\vlc\shell\open\command" /ve /d "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File \"%DIR%\vlc-open.ps1\" \"%%1\"" /f >nul || goto fail
set "FOUND="
if exist "%ProgramFiles%\VideoLAN\VLC\vlc.exe" set FOUND=1
if exist "%ProgramFiles(x86)%\VideoLAN\VLC\vlc.exe" set FOUND=1
echo 登録しました。EPGStation の「外部アプリで再生」で VLC が開きます。
echo 初回はブラウザが「アプリを開きますか」と聞くので、「開く」を選んでください(「常に許可」にすると次から聞かれません)。
if not defined FOUND echo ※ VLC が見つかりませんでした。https://www.videolan.org/vlc/ から VLC を入れてください。
echo.
pause
exit /b 0
:fail
echo 登録できませんでした。
pause
exit /b 1
"""

VLC_UNINSTALL_CMD = r"""@echo off
reg delete "HKCU\Software\Classes\vlc" /f >nul 2>&1
rmdir /s /q "%LOCALAPPDATA%\MultiFrostServer" >nul 2>&1
echo 登録を取り消しました。
pause
"""

VLC_README = r"""Multi Frost Server: Windows で「外部アプリで再生」を VLC で開く準備

1. VLC を入れておきます(https://www.videolan.org/vlc/)。
2. この zip を展開して、「setup.cmd」をダブルクリックします。
   「Windows によって PC が保護されました」と出たら、「詳細情報」→「実行」を押します。
3. EPGStation の設定で「外部アプリで開く」を ON にして、番組を再生します。
   初回はブラウザが「アプリを開きますか」と聞くので「開く」を選びます。

取り消すときは「uninstall.cmd」をダブルクリックします。
登録は、このパソコンの今のユーザーだけです(vlc:// のリンクを VLC へ渡す小さなスクリプトを
%LOCALAPPDATA%\MultiFrostServer に置きます)。

© compact
"""


def vlc_windows_zip():
    ps1 = b"\xef\xbb\xbf" + VLC_OPEN_PS1.replace("\n", "\r\n").encode("utf-8")   # Windows PowerShell 向けに BOM 付き
    setup = VLC_SETUP_CMD.replace("__B64__", base64.b64encode(ps1).decode())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("setup.cmd", setup.replace("\n", "\r\n").encode("cp932"))
        z.writestr("uninstall.cmd", VLC_UNINSTALL_CMD.replace("\n", "\r\n").encode("cp932"))
        z.writestr("README.txt", VLC_README.replace("\n", "\r\n").encode("utf-8-sig"))
    return buf.getvalue()


EPG_API = "http://127.0.0.1:8888/api"


def _epg(path, body=None):
    req = urllib.request.Request(EPG_API + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"} if body is not None else {},
                                 method="GET" if body is None else "POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8") or "null")


def tv_channels():
    """番組表のチャンネル(EPGStation から)と、保存してある並び順。"""
    order = [int(x) for x in (module_cfg(load_config(), "tv")["settings"].get("channel_order") or [])]
    chs = _epg("/channels") or []
    chs = [{"id": c["id"], "name": c.get("name", ""), "type": c.get("channelType", ""),
            "key": c.get("remoteControlKeyId"), "service": c.get("serviceId")} for c in chs]
    pos = {cid: i for i, cid in enumerate(order)}
    chs.sort(key=lambda c: (pos.get(c["id"], len(pos)), ))   # 保存した順を先に(残りは EPGStation の順のまま)
    return {"channels": chs, "custom": bool(order)}


def tv_set_channel_order(job, order):
    cfg = load_config()
    module_cfg(cfg, "tv")["settings"]["channel_order"] = [int(x) for x in order]
    save_config(cfg)
    render_epgstation_config(cfg)
    job.write("番組表のチャンネル順を書き込みました。EPGStation を再起動します(数十秒)")
    run(["docker", "restart", "mfs-epgstation"], job, check=False)
    job.write("完了しました。番組表を開き直すと、新しい順で並びます")


def tv_auto_encode():
    """「録画が終わったら MP4 も作る」:新しく終わった録画を、EPGStation の変換の順番待ちに入れる。"""
    cfg = load_config()
    m = module_cfg(cfg, "tv")
    st = m["settings"]
    if not m["enabled"] or not st.get("encode_mp4"):
        return
    since = float(st.get("encode_since") or 0)      # ON にした時より後に始まった録画だけ
    done_path = os.path.join(TV_STATE, "auto-encoded.json")
    try:
        with open(done_path, encoding="utf-8") as f:
            done = set(json.load(f))
    except (OSError, ValueError):
        done = set()
    recs = (_epg("/recorded?isHalfWidth=true&limit=30&offset=0") or {}).get("records", [])
    added = False
    for r in recs:
        if r["id"] in done or r.get("isRecording") or r.get("isEncoding") or r.get("startAt", 0) / 1000 < since:
            continue
        files = r.get("videoFiles") or []
        ts = next((v for v in files if v.get("type") == "ts"), None)
        done.add(r["id"])
        added = True
        if not ts or any(v.get("type") == "encoded" for v in files):
            continue
        try:
            _epg("/encode", {"recordedId": r["id"], "sourceVideoFileId": ts["id"], "isSaveSameDirectory": True,
                             "mode": ENC_MODE, "removeOriginal": bool(st.get("encode_delete_ts"))})
        except Exception as e:  # noqa: BLE001
            done.discard(r["id"])    # 次の回にもう一度
            print(f"MP4 の変換を追加できませんでした({r.get('name')}): {e}", flush=True)
    if added:
        with open(done_path, "w", encoding="utf-8") as f:
            json.dump(sorted(done)[-500:], f)


def compose_refresh():
    """管理画面の起動時:キットの更新で compose.yml が変わった機能(ON のもの)だけ、コンテナを作り直す。
    (例: v0.9.51 で Music Assistant にメモリと CPU の上限を付けた)"""
    import hashlib

    def loop():
        time.sleep(40)
        cfg = load_config()
        for mid in ("music",):
            try:
                if not module_cfg(cfg, mid)["enabled"] or not os.path.exists(env_path(mid)):
                    continue
                with open(os.path.join(KIT_DIR, "modules", mid, "compose.yml"), "rb") as f:
                    h = hashlib.sha256(f.read()).hexdigest()
                mark = os.path.join(STATE_DIR, mid, "compose.sha256")
                try:
                    with open(mark, encoding="utf-8") as f:
                        if f.read().strip() == h:
                            continue
                except FileNotFoundError:
                    pass
                if mid == "music":   # 新しく足したコンテナ(PO Token サーバー)の値も env に入れる
                    import music
                    write_env(mid, {**common_env(cfg, mid), **music.env(cfg)})
                    try:
                        ensure_image(None, music.pot_image(cfg))
                    except Exception:  # noqa: BLE001
                        pass   # 取れなければ compose が取りに行く
                if compose(None, mid, "up", "-d")[0] == 0:
                    os.makedirs(os.path.dirname(mark), exist_ok=True)
                    with open(mark, "w", encoding="utf-8") as f:
                        f.write(h + "\n")
            except Exception:  # noqa: BLE001
                pass
        try:
            if module_cfg(cfg, "immich")["enabled"]:
                import immich
                immich.refresh_on_start(cfg)
        except Exception as e:  # noqa: BLE001
            print("immich refresh:", e, flush=True)
    threading.Thread(target=loop, daemon=True).start()


def tv_start():
    """管理画面の起動時:EPGStation の設定を今のキットの内容で書き直し(変わっていれば EPGStation を再起動)、
    録画のあとの MP4 変換を見張る。"""
    def loop():
        time.sleep(20)
        try:
            cfg = load_config()
            if module_cfg(cfg, "tv")["enabled"] and render_epgstation_config(cfg):
                subprocess.run(["docker", "restart", "mfs-epgstation"], capture_output=True, timeout=120)
        except Exception:  # noqa: BLE001
            pass
        while True:
            try:
                tv_auto_encode()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(120)
    threading.Thread(target=loop, daemon=True).start()


TUNERS_YML = """- name: PX-S1UD
  types:
    - GR
  command: dvbv5-zap -a 0 -c /opt/dvbconf/conf/dvbv5_channels_isdbt.conf -r -P <channel>
  dvbDevicePath: /dev/dvb/adapter0/dvr0
  decoder: arib-b25-stream-test
  isDisabled: false
"""


def prepare_tv(cfg):
    mc = os.path.join(TV_STATE, "mirakurun", "config")
    os.makedirs(mc, exist_ok=True)
    os.makedirs(os.path.join(TV_STATE, "mirakurun", "data"), exist_ok=True)
    tuners = os.path.join(mc, "tuners.yml")
    if not os.path.exists(tuners):
        with open(tuners, "w", encoding="utf-8") as f:
            f.write(TUNERS_YML)
    for d in ("recorded", "thumbnail"):
        os.makedirs(os.path.join(data_root(cfg, "tv"), "tv", d), exist_ok=True)
    os.makedirs(os.path.join(TV_STATE, "epgstation", "data"), exist_ok=True)
    os.makedirs(os.path.join(TV_STATE, "epgstation", "logs"), exist_ok=True)
    render_epgstation_config(cfg)


def channel_scan(job):
    job.write("地上波のチャンネルスキャンを開始します(10〜20分かかります)")
    run(["curl", "-sS", "-N", "-X", "PUT",
         "http://127.0.0.1:40772/api/config/channels/scan?type=GR&setDisabledOnAdd=false&refresh=true"],
        job, timeout=3600)
    run(["curl", "-sS", "-X", "POST", "http://127.0.0.1:40772/api/restart"], job, check=False)
    job.write("スキャン完了。番組表の取得には数分かかります")


# ================================================================ NAS (openmediavault)
def omv_installed():
    return shutil.which("omv-rpc") is not None


# OMV は導入中に nginx を 80 番で起動しようとするため、その間だけ Hub は 80 番を明け渡す
PORT80 = {"release": lambda: None, "reclaim": lambda: None}


def install_omv(job):
    url = VERSIONS.get("OMV_INSTALL_URL")
    job.write("導入中は管理画面を 8090 番ポートで表示します")
    PORT80["release"]()
    try:
        _install_omv(job, url)
    finally:
        PORT80["reclaim"]()


def listen_ports(proc_name):
    """そのプログラムが待ち受けている TCP ポートの一覧"""
    ports = set()
    for line in sh(["ss", "-ltnpH"]).splitlines():
        if f'"{proc_name}"' in line:
            addr = line.split()[3]
            try:
                ports.add(int(addr.rsplit(":", 1)[1]))
            except (ValueError, IndexError):
                pass
    return sorted(ports)


def omv_set_port(job, port=8080):
    """OMV の画面のポートを変える。今の設定を読み出してポートだけ書き換える(OMV の版による項目の違いに強い)。"""
    rc, out = run(["omv-rpc", "-u", "admin", "WebGui", "getSettings"], job, check=False)
    settings = None
    if rc == 0:
        try:
            settings = json.loads(out.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            settings = None
    if isinstance(settings, dict):
        settings["port"] = port
        rc, _ = run(["omv-rpc", "-u", "admin", "WebGui", "setSettings", json.dumps(settings)], job, check=False)
    if rc != 0 or not isinstance(settings, dict):
        job.write("読み出した設定で書き換えられなかったため、最小限の項目で設定します")
        minimal = {"port": port, "enablessl": False, "sslport": 8443, "forcesslonly": False,
                   "sslcertificateref": "", "timeout": 30}
        run(["omv-rpc", "-u", "admin", "WebGui", "setSettings", json.dumps(minimal)], job, check=False)
    run("omv-salt deploy run nginx", job, check=False)
    run("systemctl restart nginx", job, check=False)
    ports = listen_ports("nginx")
    job.write(f"nginx の待ち受けポート: {ports}")
    if port not in ports or 80 in ports:
        raise RuntimeError("OMV の画面を 8080 番へ移せませんでした。上の記録を確認してください")
    PORT80["reclaim"]()
    job.write(f"OMV の画面は http://<Piのアドレス>:{port} で開きます")


def omv_needs_fix():
    return omv_installed() and 80 in listen_ports("nginx")


def _install_omv(job, url):
    job.write("openmediavault 8 をインストールします(20〜40分ほどかかります)")
    job.write("ネットワーク設定は変更しない(-n)、自動再起動しない(-r)で実行します")
    omv_coexist(job)    # Samba の固定は、OMV の導入より前に入れておく
    run(f"wget -qO /tmp/omv-install {url} && bash /tmp/omv-install -n -r", job, timeout=7200)
    settings = {"port": 8080, "enablessl": False, "sslport": 8443, "forcesslonly": False,
                "sslcertificateref": "", "timeout": 30}
    run(["omv-rpc", "-u", "admin", "WebGui", "setSettings", json.dumps(settings)], job, check=False)
    run("omv-salt deploy run nginx", job, check=False)
    run("systemctl restart nginx", job, check=False)
    from core import ensure_ssh_group
    ensure_ssh_group(job)
    job.write("openmediavault の画面は 8080 番に移しました。完了後に一度再起動してください")


OMV_SERVICES = ["openmediavault-engined", "nginx", "php8.4-fpm", "smbd", "nmbd", "nfs-server"]


# ---- openmediavault をキットと同居させるための調整(導入時・有効化時・管理画面の起動時に、何度実行しても同じ結果)
SAMBA_PIN = "/etc/apt/preferences.d/mfs-samba.pref"
TMPFILES = "/etc/tmpfiles.d/mfs-omv.conf"
OMV_DEFAULT = "/etc/default/openmediavault"
# WriteCache(/var/log をメモリ上に置く OMV の機能)で、後から作られた記録のフォルダが再起動で消えることがある。
# FTP(proftpd)は記録のフォルダが無いと起動しないので、起動のたびに作り直す
TMPFILES_LINES = ["d /var/log/proftpd 0755 root adm -", "d /var/log/nginx 0755 root adm -", "d /var/log/samba 0755 root adm -"]
# nginx(OMV の画面)も記録のフォルダが無いと起動しない。起動の直前に systemd が作るようにする
# (起動時の tmpfiles より後に WriteCache が /var/log を入れ替えることがあるため、サービスごとに LogsDirectory を付ける)
LOGDIR_UNITS = {"nginx": "nginx", "proftpd": "proftpd", "smbd": "samba", "nmbd": "samba"}


def _write_if_changed(path, text):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def _physical_ifaces():
    """有線・無線の実際の機器(eth0・wlan0 など)。Docker や VPN の仮想の機器は除く。"""
    out = []
    for n in sorted(os.listdir("/sys/class/net")):
        if re.match(r"^(eth|en|wlan|wl)", n) and os.path.exists(f"/sys/class/net/{n}/device"):
            out.append(n)
    return out


def _avahi_ifaces(job=None):
    """OMV は avahi(名前.local)を、自分が記録している機器(多くは eth0)だけに絞って設定する。
    Wi-Fi でつないでいると「名前.local」が引けなくなるので、実際の機器をすべて指定しておく。"""
    want = _physical_ifaces()
    if not want or not os.path.exists(OMV_DEFAULT):
        return False
    with open(OMV_DEFAULT, encoding="utf-8") as f:
        text = f.read()
    m = re.search(r'^OMV_AVAHIDAEMON_ALLOW_INTERFACES="?([^"\n]*)"?[ \t]*$', text, re.M)
    have = [x for x in (m.group(1).split(",") if m else []) if x.strip()]
    if m and all(i in have for i in want):
        return False
    merged = ",".join(dict.fromkeys([*have, *want]))
    line = f'OMV_AVAHIDAEMON_ALLOW_INTERFACES="{merged}"'
    text = (text[:m.start()] + line + text[m.end():]) if m else (text.rstrip("\n") + "\n" + line + "\n")
    with open(OMV_DEFAULT, "w", encoding="utf-8") as f:
        f.write(text)
    if job:
        job.write(f"名前.local を知らせる機器を {merged} にしました")
    run("omv-salt stage run prepare", job, check=False)
    run("omv-salt deploy run avahi", job, check=False)
    return True


def omv_coexist(job=None):
    # Samba はバックポートから入れない(配布元の一覧が古いと、バックポートの Samba への更新で
    # openmediavault 本体が削除される計算になることがあったため)
    _write_if_changed(SAMBA_PIN, "# Multi Frost Server: Samba はバックポートから入れない(openmediavault が消されるのを防ぐ)\n"
                                 "Package: src:samba\nPin: release n=trixie-backports\nPin-Priority: -1\n")
    if _write_if_changed(TMPFILES, "# Multi Frost Server: WriteCache で消える記録のフォルダを、起動のたびに作る\n"
                                   + "\n".join(TMPFILES_LINES) + "\n"):
        run(["systemd-tmpfiles", "--create", TMPFILES], job, check=False)
    if omv_installed():
        _avahi_ifaces(job)
        _logdir_dropins(job)


def _logdir_dropins(job=None):
    changed = False
    for unit, d in LOGDIR_UNITS.items():
        if not os.path.exists(f"/usr/lib/systemd/system/{unit}.service") and not os.path.exists(f"/lib/systemd/system/{unit}.service"):
            continue
        changed |= _write_if_changed(f"/etc/systemd/system/{unit}.service.d/mfs-logdir.conf",
                                     "# Multi Frost Server: WriteCache で消えた記録のフォルダを、起動の直前に作る\n"
                                     f"[Service]\nLogsDirectory={d}\n")
    if changed:
        run("systemctl daemon-reload", job, check=False)
    # すでに止まっている nginx(OMV の画面)は、フォルダを作って起こす
    if subprocess.run(["systemctl", "is-failed", "--quiet", "nginx"]).returncode == 0:
        os.makedirs("/var/log/nginx", exist_ok=True)
        run("systemctl restart nginx", job, check=False)
        if job:
            job.write("止まっていた OMV の画面(nginx)を起動し直しました")


# ================================================================ VPN (VPN Frost SE。中身は vpn.py)
def vpn_status(cfg=None):
    import vpn
    cfg = cfg or load_config()
    return vpn.status(adblock_on=module_cfg(cfg, "adblock")["enabled"])


# ================================================================ enable / disable
def docker_ready():
    return shutil.which("docker") is not None


def enable(job, mid):
    if mdef(mid)["kind"] == "compose":
        if not docker_ready():
            raise RuntimeError("Docker が見つかりません。「設定 → キットの更新」で最新版に更新すると入ります")
        if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
            run("systemctl start docker", job, check=False)
            if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
                raise RuntimeError("Docker が動いていません。Pi を再起動するか「設定 → キットの更新」で修復してください")
    cfg = load_config()
    m = module_cfg(cfg, mid)
    s = m["settings"]
    root = data_root(cfg, mid)
    import storage
    if storage.offline(root):   # つながっていないクラウド・NAS のフォルダを作ると、Pi のディスクに書かれて次につなげなくなる
        raise RuntimeError(f"保存先({root})のクラウド・NAS がつながっていません。「保存先」でつながっているか確かめてください")
    os.makedirs(root, exist_ok=True)

    if mid == "tv":
        prepare_tv(cfg)
        write_env(mid, {**common_env(cfg, mid),
                        "MIRAKURUN_IMAGE": VERSIONS["MIRAKURUN_IMAGE"],
                        "EPGSTATION_IMAGE": VERSIONS["EPGSTATION_IMAGE"],
                        "DVBCONF_REPO": VERSIONS["DVBCONF_REPO"],
                        "DVBCONF_REF": VERSIONS["DVBCONF_REF"],
                        "ENC_DEVICE": "/dev/video11" if (not is_pi5() and os.path.exists("/dev/video11")) else "/dev/null"})
        for img in (VERSIONS["MIRAKURUN_IMAGE"], VERSIONS["EPGSTATION_IMAGE"]):
            ensure_image(job, img)
        compose(job, mid, "up", "-d", "--build")
        if not os.path.exists(os.path.join(TV_STATE, "mirakurun", "config", "channels.yml")) \
                or os.path.getsize(os.path.join(TV_STATE, "mirakurun", "config", "channels.yml")) < 20:
            job.write("初回のため、画面の「チャンネルスキャン」を実行してください")

    elif mid == "cloud":
        if not s.get("admin_user") or not s.get("admin_password"):
            raise RuntimeError("先に管理者ユーザー名とパスワードを設定してください")
        s.setdefault("db_password", secrets.token_urlsafe(24))
        s.setdefault("db_root_password", secrets.token_urlsafe(24))
        save_config(cfg)
        domains = " ".join(filter(None, ["localhost", sh("hostname") + ".local",
                                         *sh("hostname -I").split(), s.get("public_host", "")]))
        os.makedirs(os.path.join(root, "cloud", "data"), exist_ok=True)
        write_env(mid, {**common_env(cfg, mid),
                        "NEXTCLOUD_IMAGE": VERSIONS["NEXTCLOUD_IMAGE"],
                        "MARIADB_IMAGE": VERSIONS["MARIADB_IMAGE"],
                        "REDIS_IMAGE": VERSIONS["REDIS_IMAGE"],
                        "NC_ADMIN_USER": s["admin_user"], "NC_ADMIN_PASSWORD": s["admin_password"],
                        "DB_PASSWORD": s["db_password"], "DB_ROOT_PASSWORD": s["db_root_password"],
                        "NC_TRUSTED_DOMAINS": f'"{domains}"'})
        for img in (VERSIONS["NEXTCLOUD_IMAGE"], VERSIONS["MARIADB_IMAGE"], VERSIONS["REDIS_IMAGE"]):
            ensure_image(job, img)
        compose(job, mid, "up", "-d")
        job.write("初回起動は数分かかります。http://<Piのアドレス>:8081 で開きます")

    elif mid == "adblock":
        import adblock
        import wifi
        if not s.get("password"):
            raise RuntimeError("先に Pi-hole の管理パスワードを設定してください")
        adblock.free_port53(job)
        busy = adblock.port53_users()
        if busy:
            raise RuntimeError("DNS の 53 番ポートを別のプログラムが使っています: " + ", ".join(busy)
                               + "(「設定 → ターミナル」で sudo ss -lnup 'sport = :53' を実行すると詳しく確かめられます)")
        write_env(mid, {**common_env(cfg, mid), "PIHOLE_IMAGE": VERSIONS["PIHOLE_IMAGE"],
                        "PIHOLE_PASSWORD": "'" + s["password"].replace("'", "") + "'",
                        "PIHOLE_UPSTREAMS": "'" + adblock.upstreams(s) + "'"})
        os.makedirs(os.path.join(STATE_DIR, "adblock", "etc-pihole"), exist_ok=True)
        ensure_image(job, VERSIONS["PIHOLE_IMAGE"])
        compose(job, mid, "up", "-d")
        job.write("Pi-hole の起動を待っています")
        for _ in range(60):
            if subprocess.run(["curl", "-s", "-o", "/dev/null", "http://127.0.0.1:8053/api/info/login"]).returncode == 0:
                break
            time.sleep(3)
        adblock._sid["sid"] = None
        adblock.sync_lists(job)
        # Pi-hole が止まっても Pi 自身は名前解決できるよう、予備の DNS を足しておく
        try:
            wifi.set_fallback_dns(True)
            job.write("Pi 自身の「予備の DNS を自動で使う」を ON にしました(Pi-hole が止まって名前が引けないあいだだけ 1.1.1.1 / 8.8.8.8 を使います)")
        except Exception as e:  # noqa: BLE001
            job.write(f"予備の DNS を設定できませんでした: {e}")
        ips = " / ".join(sh("hostname -I").split()[:1])
        job.write(f"最後に、ルーターの DNS サーバーをこの Pi({ips})に設定すると、家中の端末で広告が止まります")

    elif mid == "media":
        os.makedirs(os.path.join(root, "media"), exist_ok=True)
        write_env(mid, {**common_env(cfg, mid), "JELLYFIN_IMAGE": VERSIONS["JELLYFIN_IMAGE"]})
        ensure_image(job, VERSIONS["JELLYFIN_IMAGE"])
        compose(job, mid, "up", "-d")

    elif mid == "minecraft":
        import minecraft
        minecraft.prepare(cfg)
        write_env(mid, {**common_env(cfg, mid), **minecraft.env_values(load_config())})
        ensure_image(job, VERSIONS.get("MINECRAFT_IMAGE", "itzg/minecraft-server:latest"))
        if minecraft.settings().get("publish") == "playit":
            ensure_image(job, VERSIONS.get("PLAYIT_IMAGE", "ghcr.io/playit-cloud/playit-agent:latest"))
        compose(job, mid, "up", "-d", "--remove-orphans")
        job.write("初回は Paper と Geyser / Floodgate の取得とワールドの生成で、数分かかります。カードの「ログ」で進み具合を見られます")

    elif mid == "tunnel":
        tok = tunnel_token(s.get("token") or "")
        write_env(mid, {**common_env(cfg, mid), "CLOUDFLARED_IMAGE": VERSIONS["CLOUDFLARED_IMAGE"],
                        "TUNNEL_TOKEN": tok})
        ensure_image(job, VERSIONS["CLOUDFLARED_IMAGE"])
        compose(job, mid, "up", "-d")

    elif mid == "nas":
        if not omv_installed():
            install_omv(job)
        for svc in OMV_SERVICES:
            run(["systemctl", "enable", "--now", svc], job, check=False)
        omv_coexist(job)
        job.write("openmediavault は http://<Piのアドレス>:8080 で開きます(初期ユーザー admin / openmediavault)")
        job.write("初期パスワードはすぐに変更してください。OMV の「compose」プラグインは入れないでください(Docker の管理が二重になります)")

    elif mid == "vpn":
        import vpn
        vpn.enable(job)

    elif mid == "game":
        import game
        if not game.installed():
            game.install(job)
        else:
            game.prepare_dirs(cfg)
            game.write_unit()
            run("systemctl daemon-reload", job, check=False)

    elif mid == "assistant":
        import assistant
        if not assistant.installed():
            assistant.install(job)
        else:
            assistant.write_unit()
            run("systemctl daemon-reload", job, check=False)
            run(["systemctl", "enable", "--now", "mfs-assistant"], job, check=False)

    elif mid == "audio":
        import audio
        audio.install(job)

    elif mid == "immich":
        import immich
        immich.apply(job, cfg)

    elif mid == "patrol":
        import patrol
        patrol.apply(job, cfg)
        job.write(f"はじめに管理者画面(http://<Pi>:{patrol.PORT}/admin)で管理パスワードを決めてください。"
                  "家族には個人用画面(カードの「開く」、家族向けのページにも出ます)を伝えます")

    elif mid == "irl":
        import irl
        irl.apply(job, cfg)
        job.write("スマホから送るアドレスと、OBS で受けるアドレスは、カードに出ています")

    elif mid == "music":
        import music
        os.makedirs(os.path.join(STATE_DIR, "music", "data"), exist_ok=True)
        write_env(mid, {**common_env(cfg, mid), **music.env(cfg)})
        ensure_image(job, VERSIONS["MUSIC_ASSISTANT_IMAGE"])
        ensure_image(job, music.pot_image(cfg))   # YouTube Music 用の PO Token サーバー
        compose(job, mid, "up", "-d")
        music.install_host(job)
        job.write("Music Assistant を開いて、最初の設定(管理者の作成・音楽フォルダー・Pi のスピーカー)をしてください。"
                  "手順はカードの「使い方」にあります")

    elif mid in ("radio", "ddns"):
        pass  # Hub 内で動く

    m["enabled"] = True
    save_config(cfg)
    job.write("有効にしました")


def disable(job, mid):
    cfg = load_config()
    m = module_cfg(cfg, mid)
    kind = mdef(mid)["kind"]
    if kind == "compose" and os.path.exists(env_path(mid)):
        compose(job, mid, "down")
        if mid == "adblock":
            import adblock
            adblock.restore_port53()
    elif mid == "nas" and omv_installed():
        for svc in OMV_SERVICES:
            run(["systemctl", "disable", "--now", svc], job, check=False)
    elif mid == "game":
        import game
        game.uninstall(job)
    elif mid == "assistant":
        import assistant
        assistant.uninstall(job)
    elif mid == "audio":
        import audio
        audio.uninstall(job)
    elif mid == "music":
        import music
        music.uninstall_host()
    elif mid == "vpn":
        import vpn
        vpn.disable(job)
    m["enabled"] = False
    save_config(cfg)
    job.write("無効にしました(保存データは残っています)")


_OMV_PW = {"t": 0, "v": "unknown"}


def omv_default_password():
    """openmediavault の管理者 admin が初期パスワード(openmediavault)のままか。
    ログインは試さず、Pi の中の保存済みのパスワード(暗号化されたもの)と照らし合わせる。返り値: default / changed / unknown"""
    if time.time() - _OMV_PW["t"] < 300:
        return _OMV_PW["v"]
    v = "unknown"
    try:
        with open("/etc/shadow", encoding="utf-8") as f:
            h = next((ln.split(":")[1] for ln in f if ln.startswith("admin:")), "")
        if h and h[0] == "$":
            r = subprocess.run(["perl", "-e", "print crypt($ARGV[0], $ARGV[1])", "openmediavault", h],
                               capture_output=True, text=True, timeout=20)
            if r.returncode == 0 and r.stdout.startswith("$"):
                v = "default" if r.stdout.strip() == h else "changed"
        elif h:
            v = "changed"    # 「!」や「*」:パスワードでは入れない状態
    except (OSError, subprocess.SubprocessError):
        pass
    _OMV_PW.update(t=time.time(), v=v)
    return v


def status(mid, cfg):
    m = module_cfg(cfg, mid)
    d = mdef(mid)
    st = {"id": mid, "enabled": m["enabled"], "kind": d["kind"], "port": d["port"],
          "settings": {k: ("********" if v and ("password" in k or k in ("token", "playit_key", "playit_geyser", "groq_key", "gemini_key", "mail_pass")) else v)
                       for k, v in m["settings"].items() if k not in ("db_password", "db_root_password")}}
    if d["kind"] == "compose":
        st["containers"] = project_containers(mid)
    if mid == "tv":
        st["check"] = tv_check()
    if mid == "nas":
        st["installed"] = omv_installed()
        st["web_ports"] = listen_ports("nginx") if st["installed"] else []
        st["needs_fix"] = 80 in st["web_ports"]
        st["default_pw"] = omv_default_password() if st["installed"] else "unknown"
        import hostname
        st["host"] = hostname.status()
    if mid == "vpn":
        st.update(vpn_status(cfg))
        if st.get("running"):
            st["enabled"] = True     # VPN Frost SE の Pi キットなどで、ここを通さずに入れて動いている
    from core import STORAGE_MODULES
    if mid in STORAGE_MODULES:
        st["data_root"] = data_root(cfg, mid)
        st["data_custom"] = bool(m["settings"].get("data_root"))
    if mid == "minecraft":
        import minecraft
        st["mc"] = minecraft.status(cfg)
    if mid == "game":
        import game
        st.update(game.status(cfg))
        st["audio_devices"] = __import__("radio").audio_devices()
    if mid == "assistant":
        import assistant
        st["ai"] = assistant.status(cfg, full=False)
    if mid == "audio" and m["enabled"]:
        import audio
        st["audio"] = audio.status(cfg)
    if mid == "music":
        import music
        st["music"] = music.status(cfg)
    if mid == "irl":
        import irl
        st["irl"] = irl.status(cfg)
    if mid == "patrol":
        import patrol
        st["patrol"] = patrol.status(cfg)
    if mid == "immich":
        import immich
        st["immich"] = immich.status(cfg)
    if mid in OUTSIDE_TARGETS:   # 家の外から使う道(VPN・Cloudflare Tunnel)があるか(カードに案内を出すため)
        tun = module_cfg(cfg, "tunnel")
        st["outside"] = {"vpn": bool(module_cfg(cfg, "vpn")["enabled"]),
                         "tunnel": tunnel_host_list(cfg, OUTSIDE_TARGETS[mid]) if tun["enabled"] else []}
    if mid == "media" and m["enabled"]:
        import pitv
        st["shim"] = pitv.shim_status()
    if mid == "tv" and m["enabled"]:
        import pitv
        st["pitv"] = {"installed": pitv.installed()}
    if mid == "cloud" and m["enabled"]:
        import nccloud
        st["mobile"] = nccloud.addresses(cfg)
    if mid == "adblock":
        st["path"] = d.get("path")
        if m["enabled"]:
            import adblock
            st["stats"] = adblock.status()
    return st
