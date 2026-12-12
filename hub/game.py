"""レトロゲーム機(RetroArch + Debian の libretro コア)。

- 機能の ON / OFF … RetroArch とコアを入れる / 外す(ROM・セーブは残す)
- 電源の ON / OFF … Pi の HDMI にゲーム画面を出す / 消す(systemd の mfs-game.service)
電源 ON の間は HDMI の音をゲームが使うので、ラジオの「Pi 本体で再生」は止めてブラウザ出力にする。
"""
import glob
import json
import os
import re
import shutil
import subprocess
import time
import urllib.request
import zipfile

from core import STATE_DIR, KIT_DIR, data_root, load_config, module_cfg, run, sh

UNIT = "mfs-game.service"
UNIT_PATH = "/etc/systemd/system/" + UNIT
USER = "mfsgame"
HOME = "/var/lib/mfs-game"   # 管理画面の状態フォルダ(root 専用)の外に置く
CFG_DIR = os.path.join(HOME, ".config", "retroarch")
BASE_CFG = os.path.join(CFG_DIR, "retroarch.cfg")
MFS_CFG = os.path.join(CFG_DIR, "mfs.cfg")
PKG_LIST = os.path.join(STATE_DIR, "game", "packages.json")
USER_CORES = os.path.join(HOME, "cores")     # libretro の配布元から取ってきたコア
USER_INFO = os.path.join(HOME, "info")
SYS_CORE_DIRS = ["/usr/lib/aarch64-linux-gnu/libretro", "/usr/lib/arm-linux-gnueabihf/libretro",
             "/usr/lib/x86_64-linux-gnu/libretro", "/usr/lib/libretro"]
CORE_DIRS = [USER_CORES] + SYS_CORE_DIRS

# Debian に無い(または古い)ので、libretro の配布元(buildbot)から取ってくるコア
BUILDBOT = "https://buildbot.libretro.com"
EXTRA_CORES = [
    ("mupen64plus_next", "NINTENDO64"),
    ("mednafen_pce_fast", "PCエンジン"),
    ("pcsx_rearmed", "プレイステーション(Pi 向けに軽いもの)"),
    ("fbneo", "NEOGEO・アーケード"),
    ("mame2003_plus", "MAME(Pi 向けの MAME 2003-Plus)"),
]

# Debian に入っていれば入れるコア(無いものは飛ばす)
WANT_PACKAGES = ["libretro-nestopia", "libretro-snes9x", "libretro-gambatte", "libretro-mgba",
                 "libretro-genesisplusgx", "libretro-beetle-pce-fast", "libretro-beetle-psx",
                 "libretro-beetle-wswan", "libretro-desmume", "libretro-bsnes-mercury-balanced",
                 "libretro-mupen64plus-next", "libretro-core-info", "retroarch-assets",
                 "mesa-vulkan-drivers", "fonts-ipafont-gothic", "bluez"]

# 機種: (フォルダ名, 表示名, RetroArch のプレイリスト名, コアの候補, 拡張子)
SYSTEMS = [
    ("nes", "ファミコン", "Nintendo - Nintendo Entertainment System",
     ["nestopia_libretro.so", "fceumm_libretro.so"], ".nes .fds .zip"),
    ("snes", "スーパーファミコン", "Nintendo - Super Nintendo Entertainment System",
     ["snes9x_libretro.so", "bsnes_mercury_balanced_libretro.so"], ".sfc .smc .zip"),
    ("gb", "ゲームボーイ", "Nintendo - Game Boy", ["gambatte_libretro.so", "mgba_libretro.so"], ".gb .zip"),
    ("gbc", "ゲームボーイカラー", "Nintendo - Game Boy Color", ["gambatte_libretro.so", "mgba_libretro.so"], ".gbc .zip"),
    ("gba", "ゲームボーイアドバンス", "Nintendo - Game Boy Advance", ["mgba_libretro.so"], ".gba .zip"),
    ("n64", "NINTENDO64", "Nintendo - Nintendo 64",
     ["mupen64plus_next_libretro.so", "parallel_n64_libretro.so"], ".n64 .z64 .v64 .zip"),
    ("nds", "ニンテンドーDS", "Nintendo - Nintendo DS", ["desmume_libretro.so", "desmume2015_libretro.so"], ".nds .zip"),
    ("megadrive", "メガドライブ", "Sega - Mega Drive - Genesis", ["genesis_plus_gx_libretro.so"], ".md .gen .smd .bin .zip"),
    ("mastersystem", "セガ・マークIII / マスターシステム", "Sega - Master System - Mark III",
     ["genesis_plus_gx_libretro.so"], ".sms .zip"),
    ("gamegear", "ゲームギア", "Sega - Game Gear", ["genesis_plus_gx_libretro.so"], ".gg .zip"),
    ("pcengine", "PCエンジン", "NEC - PC Engine - TurboGrafx 16",
     ["mednafen_pce_fast_libretro.so", "beetle_pce_fast_libretro.so"], ".pce .cue .chd .zip"),
    ("psx", "プレイステーション", "Sony - PlayStation",
     ["pcsx_rearmed_libretro.so", "mednafen_psx_libretro.so", "beetle_psx_libretro.so"], ".cue .chd .pbp .m3u"),
    ("neogeo", "NEOGEO", "SNK - Neo Geo", ["fbneo_libretro.so"], ".zip .7z"),
    ("arcade", "アーケード(MAME)", "MAME", ["mame2003_plus_libretro.so", "fbneo_libretro.so"], ".zip .7z"),
    ("wonderswan", "ワンダースワン", "Bandai - WonderSwan",
     ["mednafen_wswan_libretro.so", "beetle_wswan_libretro.so"], ".ws .wsc .zip"),
]
SYS_IDS = [s[0] for s in SYSTEMS]
NAME_RE = re.compile(r"^[^/\\\x00]{1,200}$")


# ---------------------------------------------------------------- 場所
def game_root(cfg=None):
    return os.path.join(data_root(cfg, "game"), "game")


def rom_dir(sys_id=None, cfg=None):
    d = os.path.join(game_root(cfg), "roms")
    return os.path.join(d, sys_id) if sys_id else d


def installed():
    return shutil.which("retroarch") is not None


def core_path(names):
    for d in CORE_DIRS:
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
    return None


def is_on():
    try:
        r = subprocess.run(["systemctl", "is-active", UNIT], capture_output=True, text=True)
    except FileNotFoundError:
        return False
    return r.stdout.strip() in ("active", "activating")


# ---------------------------------------------------------------- 導入 / 削除
def _available(pkg):
    out = subprocess.run(["apt-cache", "policy", pkg], capture_output=True, text=True).stdout
    m = re.search(r"Candidate:\s*(\S+)", out)
    return bool(m and m.group(1) != "(none)")


def install(job):
    run("apt-get update", job, check=False)
    want = ["retroarch"] + [p for p in WANT_PACKAGES if _available(p)]
    skipped = [p for p in WANT_PACKAGES if p not in want]
    job.write("入れるもの: " + " ".join(want))
    if skipped:
        job.write("この OS に無いため飛ばすもの: " + " ".join(skipped))
    run(["bash", "-c", "DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends " + " ".join(want)], job)
    os.makedirs(os.path.dirname(PKG_LIST), exist_ok=True)
    with open(PKG_LIST, "w", encoding="utf-8") as f:
        json.dump(want, f)
    if subprocess.run(["id", USER], capture_output=True).returncode != 0:
        run(["useradd", "--system", "--home-dir", HOME, "--create-home", "--shell", "/usr/sbin/nologin", USER], job)
    groups = [g for g in ("video", "render", "input", "audio") if subprocess.run(["getent", "group", g], capture_output=True).returncode == 0]
    run(["usermod", "-a", "-G", ",".join(groups), USER], job)
    prepare_dirs()
    write_unit()
    run("systemctl daemon-reload", job, check=False)
    fetch_cores(job)
    job.write("レトロゲームを入れました。ROM はカードの「ROM」から追加し、「電源」を ON にすると TV に映ります")


def _arch():
    # 64bit カーネルでも OS が 32bit のことがあるので、パッケージの種類で決める
    try:
        a = subprocess.run(["dpkg", "--print-architecture"], capture_output=True, text=True).stdout.strip()
    except FileNotFoundError:
        a = ""
    a = a or os.uname().machine
    return {"arm64": "aarch64", "aarch64": "aarch64", "amd64": "x86_64", "x86_64": "x86_64",
            "armhf": "armv7-neon-hf", "armv7l": "armv7-neon-hf"}.get(a, a)


def _download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "multi-frost-server"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


def fetch_cores(job):
    """NINTENDO64・PCエンジン・プレイステーション・NEOGEO・MAME のコアを libretro の配布元から入れる(更新も同じ)。"""
    os.makedirs(USER_CORES, exist_ok=True)
    arch, ok, ng = _arch(), [], []
    tmp = os.path.join(HOME, ".dl")
    os.makedirs(tmp, exist_ok=True)
    for name, label in EXTRA_CORES:
        so = f"{name}_libretro.so"
        url = f"{BUILDBOT}/nightly/linux/{arch}/latest/{so}.zip"
        z = os.path.join(tmp, so + ".zip")
        try:
            job.write(f"取得中: {label}({so})")
            _download(url, z)
            with zipfile.ZipFile(z) as zf:
                member = next(n for n in zf.namelist() if n.endswith(so))
                with zf.open(member) as src, open(os.path.join(USER_CORES, so + ".new"), "wb") as dst:
                    shutil.copyfileobj(src, dst)
            os.replace(os.path.join(USER_CORES, so + ".new"), os.path.join(USER_CORES, so))
            ok.append(label)
        except Exception as e:  # noqa: BLE001
            ng.append(f"{label}({e})")
        finally:
            if os.path.exists(z):
                os.remove(z)
    # コアの説明ファイル(.info)。無いと RetroArch がコアの名前や対応する拡張子を出せない
    try:
        z = os.path.join(tmp, "info.zip")
        _download(f"{BUILDBOT}/assets/frontend/info.zip", z)
        os.makedirs(USER_INFO, exist_ok=True)
        with zipfile.ZipFile(z) as zf:
            for n in zf.namelist():
                if n.endswith(".info") and "/" not in n.strip("/"):
                    with zf.open(n) as src, open(os.path.join(USER_INFO, os.path.basename(n)), "wb") as dst:
                        shutil.copyfileobj(src, dst)
        os.remove(z)
    except Exception as e:  # noqa: BLE001
        job.write(f"コアの説明ファイルは取れませんでした({e})")
    shutil.rmtree(tmp, ignore_errors=True)
    subprocess.run(["chown", "-R", f"{USER}:{USER}", HOME], capture_output=True)
    if ok:
        job.write("入れたコア: " + "、".join(ok))
    if ng:
        job.write("WARN: 取れなかったコア: " + "、".join(ng))
    if is_on():
        job.write("いま電源が ON なので、新しいコアは電源を入れ直すと使えます")
    return {"ok": ok, "ng": ng}


def link_system_cores():
    """Debian のコアも同じフォルダから見えるようにリンクする(RetroArch はコアのフォルダを 1 つしか持てない)。"""
    os.makedirs(USER_CORES, exist_ok=True)
    for d in SYS_CORE_DIRS:
        for p in glob.glob(os.path.join(d, "*_libretro.so")):
            dst = os.path.join(USER_CORES, os.path.basename(p))
            if not os.path.exists(dst):
                if os.path.islink(dst):
                    os.remove(dst)
                os.symlink(p, dst)
    # 説明ファイルも同じく、取ってきたもの優先で Debian のものを足す
    os.makedirs(USER_INFO, exist_ok=True)
    for p in glob.glob("/usr/share/libretro/info/*.info"):
        dst = os.path.join(USER_INFO, os.path.basename(p))
        if not os.path.exists(dst):
            if os.path.islink(dst):
                os.remove(dst)
            os.symlink(p, dst)


def uninstall(job):
    power(False)
    try:
        with open(PKG_LIST, encoding="utf-8") as f:
            pkgs = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        pkgs = ["retroarch"]
    # 他でも使う可能性のあるもの(フォント・Vulkan)は残す
    pkgs = [p for p in pkgs if p not in ("mesa-vulkan-drivers", "fonts-ipafont-gothic", "bluez")]
    run(["bash", "-c", "DEBIAN_FRONTEND=noninteractive apt-get purge -y " + " ".join(pkgs)], job, check=False)
    run("apt-get autoremove -y", job, check=False)
    shutil.rmtree(USER_CORES, ignore_errors=True)
    shutil.rmtree(USER_INFO, ignore_errors=True)
    if os.path.exists(UNIT_PATH):
        os.remove(UNIT_PATH)
        run("systemctl daemon-reload", job, check=False)
    job.write(f"RetroArch を外しました(ROM・セーブデータは {game_root()} に残っています)")


def write_unit():
    with open(UNIT_PATH, "w", encoding="utf-8") as f:
        f.write(f"""[Unit]
Description=Multi Frost Server retro game console (HDMI)
After=systemd-user-sessions.service multi-frost-server-hub.service
Conflicts=getty@tty1.service

[Service]
User={USER}
PAMName=login
TTYPath=/dev/tty1
TTYReset=yes
TTYVHangup=yes
StandardInput=tty
StandardOutput=journal
StandardError=journal
Environment=HOME={HOME}
ExecStart={KIT_DIR}/tools/mfs-game-run
ExecStopPost=+/bin/systemctl --no-block start getty@tty1.service
Restart=no
""")


def prepare_dirs(cfg=None):
    cfg = cfg or load_config()
    root = game_root(cfg)
    for sub in ["bios", "saves", "states", "playlists", "screenshots"]:
        os.makedirs(os.path.join(root, sub), exist_ok=True)
    for sid in SYS_IDS:
        os.makedirs(rom_dir(sid, cfg), exist_ok=True)
    os.makedirs(CFG_DIR, exist_ok=True)
    subprocess.run(["chown", "-R", f"{USER}:{USER}", HOME], capture_output=True)
    # ROM は読むだけ。セーブ等は書けるように
    for sub in ["bios", "saves", "states", "playlists", "screenshots"]:
        subprocess.run(["chown", "-R", f"{USER}:{USER}", os.path.join(root, sub)], capture_output=True)


# ---------------------------------------------------------------- 設定・プレイリスト
SYS_ASSETS = "/usr/share/libretro/assets"
JA_ASSETS = os.path.join(HOME, "assets-ja")
# メニューの文字に使われるフォント(英字だけのものが多い)。日本語フォントに差し替える
FONT_DIRS = ("ozone", "xmb", "glui", "pkg", "fonts")
FALLBACKS = ("fallback-font.ttf", "chinese-fallback-font.ttf")


def ja_font():
    for pat in ("/usr/share/fonts/**/ipagp.ttf", "/usr/share/fonts/**/ipag.ttf", "/usr/share/fonts/**/ipag*.ttf",
                "/usr/share/fonts/**/DroidSansFallbackFull.ttf", "/usr/share/fonts/**/NotoSansCJK*.tt[cf]"):
        hit = sorted(glob.glob(pat, recursive=True))
        if hit:
            return hit[0]
    return ""


def build_ja_assets(font):
    """RetroArch の素材フォルダの写しを作り、メニューのフォントだけ日本語フォントに差し替える。
    Ozone / XMB / GLUI の標準フォントは英字しか無く、日本語が豆腐(□)になるため。
    素材は本体を指すリンクで写すので、容量はほとんど使わない。"""
    shutil.rmtree(JA_ASSETS, ignore_errors=True)
    os.makedirs(JA_ASSETS)
    for name in os.listdir(SYS_ASSETS):
        src, dst = os.path.join(SYS_ASSETS, name), os.path.join(JA_ASSETS, name)
        if name not in FONT_DIRS or not os.path.isdir(src):
            os.symlink(src, dst)
            continue
        for dp, dn, fn in os.walk(src, followlinks=True):
            rel = os.path.relpath(dp, src)
            od = os.path.join(dst, rel) if rel != "." else dst
            os.makedirs(od, exist_ok=True)
            for f in fn:
                target = font if f.lower().endswith((".ttf", ".otf", ".ttc")) else os.path.join(dp, f)
                os.symlink(target, os.path.join(od, f))
    pkg = os.path.join(JA_ASSETS, "pkg")
    os.makedirs(pkg, exist_ok=True)
    for f in FALLBACKS:
        p = os.path.join(pkg, f)
        if os.path.lexists(p):
            os.remove(p)
        os.symlink(font, p)
    return JA_ASSETS


def write_config(cfg=None):
    cfg = cfg or load_config()
    s = module_cfg(cfg, "game")["settings"]
    root = game_root(cfg)
    link_system_cores()
    core_dir = USER_CORES
    assets = SYS_ASSETS
    font = ja_font()
    has_assets = os.path.isdir(os.path.join(SYS_ASSETS, "ozone")) or os.path.isdir(os.path.join(SYS_ASSETS, "xmb"))
    menu = "ozone" if os.path.isdir(os.path.join(SYS_ASSETS, "ozone")) else ("xmb" if has_assets else "rgui")
    if has_assets and font:
        try:
            assets = build_ja_assets(font)
        except OSError:
            assets = SYS_ASSETS
    # RGUI(素材なし)や日本語フォントが無いときは日本語を表示できないので、英語にする
    lang = "1" if (menu != "rgui" and font) else "0"
    keys = {
        "libretro_directory": core_dir, "libretro_info_path": USER_INFO,
        "assets_directory": assets, "rgui_browser_directory": rom_dir(cfg=cfg),
        "system_directory": os.path.join(root, "bios"), "savefile_directory": os.path.join(root, "saves"),
        "savestate_directory": os.path.join(root, "states"), "playlist_directory": os.path.join(root, "playlists"),
        "screenshot_directory": os.path.join(root, "screenshots"),
        "menu_driver": menu, "video_fullscreen": "true", "input_driver": "udev", "input_joypad_driver": "udev",
        "audio_driver": "alsa", "audio_device": s.get("audio_device", ""),
        "input_menu_toggle_gamepad_combo": "4",          # START + SELECT でメニュー
        "menu_show_core_updater": "false", "menu_show_online_updater": "false",
        "user_language": lang,                           # 1 = 日本語
        "video_font_path": font, "xmb_font": font, "pause_nonactive": "false",
        "config_save_on_exit": "true",
    }
    if not os.path.exists(BASE_CFG):
        os.makedirs(CFG_DIR, exist_ok=True)
        with open(BASE_CFG, "w", encoding="utf-8") as f:
            f.write("# Multi Frost Server\n")
    with open(MFS_CFG, "w", encoding="utf-8") as f:
        f.write("# Multi Frost Server が電源 ON のたびに書き直す設定\n")
        for k, v in keys.items():
            f.write(f'{k} = "{v}"\n')
    write_playlists(cfg)
    subprocess.run(["chown", "-R", f"{USER}:{USER}", HOME], capture_output=True)


def _roms(sid, exts, cfg=None):
    d = rom_dir(sid, cfg)
    try:
        names = sorted(os.listdir(d), key=str.lower)
    except FileNotFoundError:
        return []
    return [n for n in names if os.path.isfile(os.path.join(d, n)) and os.path.splitext(n)[1].lower() in exts.split()]


def write_playlists(cfg=None):
    pdir = os.path.join(game_root(cfg), "playlists")
    os.makedirs(pdir, exist_ok=True)
    for sid, _label, pl, cores, exts in SYSTEMS:
        path = os.path.join(pdir, pl + ".lpl")
        cp = core_path(cores)
        files = _roms(sid, exts, cfg)
        if sid == "psx":   # .cue と同名の .bin は 1 本として扱う(.bin は一覧に出さない)
            files = [f for f in files if not f.lower().endswith(".bin")]
        if not cp or not files:
            if os.path.exists(path):
                os.remove(path)
            continue
        items = [{"path": os.path.join(rom_dir(sid, cfg), f), "label": os.path.splitext(f)[0],
                  "core_path": cp, "core_name": "DETECT", "crc32": "DETECT", "db_name": pl + ".lpl"} for f in files]
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": "1.5", "default_core_path": cp, "default_core_name": "",
                       "label_display_mode": 0, "right_thumbnail_mode": 0, "left_thumbnail_mode": 0,
                       "sort_mode": 0, "items": items}, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- 電源
def power(on):
    if not on:
        if is_on():
            subprocess.run(["systemctl", "stop", UNIT], capture_output=True)
        return status_power()
    if not installed():
        raise RuntimeError("レトロゲームがまだ入っていません。先にカードのスイッチで ON にしてください")
    import pitv
    b = pitv.busy(exclude="game")      # テレビ(HDMI)は、先に使っているほうを優先
    if b:
        raise RuntimeError(pitv.BUSY_MSG[b])
    import radio
    radio.local_stop()            # HDMI の音をゲームに渡す
    write_config()
    if not os.path.exists(UNIT_PATH):
        write_unit()
        subprocess.run(["systemctl", "daemon-reload"], capture_output=True)
    subprocess.run(["systemctl", "reset-failed", UNIT], capture_output=True)
    r = subprocess.run(["systemctl", "start", UNIT], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("起動できませんでした: " + (r.stderr.strip() or "不明なエラー"))
    time.sleep(3)
    if not is_on():
        raise RuntimeError("起動してすぐに止まりました。カードの「ログ」を確認してください")
    return status_power()


def status_power():
    return {"on": is_on()}


def log(n=60):
    return sh(["journalctl", "-u", UNIT, "-n", str(n), "--no-pager", "-o", "cat"]).splitlines()


# ---------------------------------------------------------------- ROM
def systems(cfg=None):
    res = []
    for sid, label, _pl, cores, exts in SYSTEMS:
        files = []
        for n in sorted(os.listdir(rom_dir(sid, cfg)), key=str.lower) if os.path.isdir(rom_dir(sid, cfg)) else []:
            p = os.path.join(rom_dir(sid, cfg), n)
            if os.path.isfile(p):
                files.append({"name": n, "size": os.path.getsize(p)})
        res.append({"id": sid, "label": label, "exts": exts, "core": bool(core_path(cores)), "files": files})
    return res


def _rom_path(sid, name, cfg=None):
    if sid not in SYS_IDS and sid != "bios":
        raise ValueError("機種が正しくありません")
    name = os.path.basename(name or "")
    if not NAME_RE.match(name) or name in (".", ".."):
        raise ValueError("ファイル名が正しくありません")
    d = os.path.join(game_root(cfg), "bios") if sid == "bios" else rom_dir(sid, cfg)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, name)


def save_rom(sid, name, stream, length):
    path = _rom_path(sid, name)
    st = os.statvfs(os.path.dirname(path))
    if length > st.f_bavail * st.f_frsize - 200 * 1024 * 1024:
        raise RuntimeError("保存先の空きが足りません")
    tmp = path + ".part"
    left = length
    with open(tmp, "wb") as f:
        while left > 0:
            chunk = stream.read(min(1024 * 1024, left))
            if not chunk:
                break
            f.write(chunk)
            left -= len(chunk)
    if left:
        os.remove(tmp)
        raise RuntimeError("送信が途中で切れました")
    os.replace(tmp, path)
    if sid == "bios":
        subprocess.run(["chown", f"{USER}:{USER}", path], capture_output=True)
    return {"ok": True}


def delete_rom(sid, name):
    path = _rom_path(sid, name)
    if os.path.isfile(path):
        os.remove(path)
    return {"ok": True}


def bios_files():
    d = os.path.join(game_root(), "bios")
    return sorted(n for n in os.listdir(d) if os.path.isfile(os.path.join(d, n))) if os.path.isdir(d) else []


def status(cfg):
    return {"installed": installed(), "power": is_on(), "systems": systems(cfg), "bios": bios_files(),
            "rom_dir": rom_dir(cfg=cfg)}


# ---------------------------------------------------------------- Bluetooth コントローラー
MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")


def _bt(*args, timeout=15):
    try:
        r = subprocess.run(["bluetoothctl", *args], capture_output=True, text=True, timeout=timeout)
        return r.stdout
    except FileNotFoundError:
        raise RuntimeError("Bluetooth の部品(bluez)が入っていません。レトロゲームを OFF → ON にすると入ります")
    except subprocess.TimeoutExpired as e:
        return e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")


def _bt_script(steps, total=40):
    """bluetoothctl に、間を空けて順にコマンドを送る(ペアリングは同じ画面の中で続けて行う必要があるため)。"""
    p = subprocess.Popen(["bluetoothctl"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for cmd, wait in steps:
            p.stdin.write(cmd + "\n")
            p.stdin.flush()
            time.sleep(wait)
        p.stdin.write("quit\n")
        p.stdin.flush()
        out, _ = p.communicate(timeout=total)
    except (subprocess.TimeoutExpired, BrokenPipeError):
        p.kill()
        out = p.communicate()[0] or ""
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]|\x01|\x02", "", out)


def _bt_ready():
    for cmd in (["rfkill", "unblock", "bluetooth"], ["systemctl", "start", "bluetooth"]):
        try:
            subprocess.run(cmd, capture_output=True, timeout=15)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
    _bt("power", "on")


def _bt_info(mac):
    info = _bt("info", mac)
    get = lambda k: (re.search(rf"^\s*{k}:\s*(.+)$", info, re.M) or [None, ""])[1].strip()
    icon = get("Icon")
    return {"mac": mac, "name": get("Name") or get("Alias") or mac, "paired": get("Paired") == "yes",
            "trusted": get("Trusted") == "yes", "connected": get("Connected") == "yes",
            "gamepad": icon == "input-gaming" or bool(re.search(r"controller|gamepad|joy-?con|pro controller|xbox|dualsense|dualshock|8bitdo",
                                                                  get("Name"), re.I)),
            "audio": icon.startswith("audio") or bool(re.search(r"headset|headphone|earbud|buds|airpods|hands-?free|speaker|イヤホン|ヘッドセット",
                                                                 get("Name"), re.I))}


def _bt_list(paired_only=False):
    out = _bt("devices", "Paired") if paired_only else _bt("devices")
    res = []
    for line in out.splitlines():
        m = re.match(r"Device ([0-9A-F:]{17}) (.*)", line.strip())
        if m:
            res.append(_bt_info(m.group(1)))
    return res


def bt_status():
    if not shutil.which("bluetoothctl"):
        return {"available": False, "devices": []}
    powered = "Powered: yes" in _bt("show")
    return {"available": True, "powered": powered, "devices": [d for d in _bt_list(True)]}


def bt_scan(seconds=12, kind="controller"):
    _bt_ready()
    _bt("--timeout", str(seconds), "scan", "on", timeout=seconds + 5)
    found = [d for d in _bt_list() if not d["paired"] and d["name"] != d["mac"] and not re.fullmatch(r"[0-9A-F-]{17}", d["name"])]
    first = "audio" if kind == "headset" else "gamepad"
    found.sort(key=lambda d: (not d[first], d["name"].lower()))
    return found


def bt_pair(mac, kind="controller"):
    mac = (mac or "").upper()
    if not MAC_RE.match(mac):
        raise ValueError("bad address")
    _bt_ready()
    out = _bt_script([("agent NoInputNoOutput", 1), ("default-agent", 1), ("scan on", 6), (f"pair {mac}", 12),
                      (f"trust {mac}", 2), (f"connect {mac}", 8), ("scan off", 1)], total=60)
    d = _bt_info(mac)
    if not d["paired"]:
        tail = [x for x in out.splitlines() if "Failed" in x or "Error" in x or "error" in x][-2:]
        who = "ヘッドセット" if kind == "headset" else "コントローラー"
        raise RuntimeError(f"ペアリングできませんでした。{who}をペアリングの状態(ランプが速く点滅)にして、もう一度お試しください。"
                           + (" (" + " / ".join(tail) + ")" if tail else ""))
    return d


def bt_connect(mac):
    mac = (mac or "").upper()
    if not MAC_RE.match(mac):
        raise ValueError("bad address")
    _bt_ready()
    _bt("connect", mac, timeout=20)
    return _bt_info(mac)


def bt_remove(mac):
    mac = (mac or "").upper()
    if not MAC_RE.match(mac):
        raise ValueError("bad address")
    _bt("remove", mac)
    return {"ok": True}
