"""マイクラサーバー(Paper + Geyser/Floodgate、itzg/minecraft-server)。

- 公開のしかた: playit.gg 中継(自宅の IP を隠す・既定)/ ポート開放 + DDNS / 家の中だけ
- ホワイトリストを基本にし、配信中の「参加者受付」で一時的に外せる(時間で自動で戻す・入った人を自動登録)
- プラグイン: .jar の追加、Modrinth からの検索・追加(サーバーの版に合うものだけ)
- 操作は RCON(コンテナの 25575 番を Pi の中だけに公開)
"""
import calendar
import glob
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import tarfile
import threading
import time
import urllib.parse
import urllib.request

import yamlmerge
from core import KIT_DIR, STATE_DIR, VERSIONS, data_root, load_config, module_cfg, save_config, sh

CONTAINER = "mfs-minecraft"
RCON_PORT = 25575
MC_UID = 1000                     # コンテナの中でサーバーが動くユーザー
STATE = os.path.join(STATE_DIR, "minecraft")
RECRUIT_FILE = os.path.join(STATE, "recruit.json")
GEYSER_URLS = [
    "https://download.geysermc.org/v2/projects/geyser/versions/latest/builds/latest/downloads/spigot",
    "https://download.geysermc.org/v2/projects/floodgate/versions/latest/builds/latest/downloads/spigot",
]
RECOMMENDED = [("luckperms", "LuckPerms", "権限の管理"), ("coreprotect", "CoreProtect", "荒らしの記録・巻き戻し"),
               ]   # Chunky(事前生成)は「事前生成」の設定で自動で入れる(mcpregen)
DEFAULTS = {"version": "LATEST", "difficulty": "normal", "gamemode": "survival", "view_distance": 6,
            "sim_distance": 4, "pregen": True, "pregen_radius": 4000, "border": False, "max_players": 10, "bedrock": True, "publish": "playit",
            "motd": "Multi Frost Server", "backup_daily": True, "backup_keep": 7, "via": True}
# 新しい版のマイクラ(ViaVersion)・古い版のマイクラ(ViaBackwards)からも入れるようにするプラグイン。
# Modrinth からサーバーの版に合うものを起動のたびに取ってくる(外したときは自動で消える)
VIA_PROJECTS = ["viaversion", "viabackwards"]
_lock = threading.Lock()


def settings(cfg=None):
    cfg = cfg or load_config()
    s = module_cfg(cfg, "minecraft")["settings"]
    return {**DEFAULTS, **{k: v for k, v in s.items() if v not in (None, "")}}


def data_dir(cfg=None):
    return os.path.join(data_root(cfg, "minecraft"), "minecraft")


def backup_dir(cfg=None):
    return os.path.join(data_root(cfg, "minecraft"), "minecraft-backups")


def mem_total_gb():
    """Pi のメモリ(GB、四捨五入。8GB の Pi は 7.9 → 8)。"""
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            kb = int(re.search(r"MemTotal:\s+(\d+)", f.read()).group(1))
    except (OSError, AttributeError):
        return 4
    return max(1, round(kb / 1024 / 1024))


def memory_range():
    """マイクラに渡せるメモリ(GB)の範囲とおすすめ。ほかの機能のために最低 2GB は残す。"""
    total = mem_total_gb()
    lo = 1 if total <= 3 else 2
    hi = max(lo, total - 2)
    rec = 6 if total >= 16 else 4 if total >= 8 else 2 if total >= 4 else 1
    return {"min": lo, "max": hi, "recommended": min(max(rec, lo), hi), "total": total}


def clean_memory(v):
    """メモリ欄の値を「4G」の形にそろえる(「4」「4G」「4GB」「4096M」なども読む)。空ならおすすめ値を使う。"""
    r = memory_range()
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([gGmM]?)[bB]?\s*", str(v or ""))
    if not m:
        return ""
    n = float(m.group(1))
    if m.group(2).lower() == "m" or (not m.group(2) and n >= 256):
        n = n / 1024
    n = int(round(n))
    return f"{min(max(n, r['min']), r['max'])}G"


def default_memory():
    return f"{memory_range()['recommended']}G"


def _q(v):
    """env ファイル用(シングルクォートで囲む)。"""
    return "'" + str(v).replace("'", "").replace("\n", " ") + "'"


def env_values(cfg):
    s = settings(cfg)
    m = module_cfg(cfg, "minecraft")["settings"]
    if not m.get("rcon_password"):
        m["rcon_password"] = secrets.token_urlsafe(18)
        save_config(cfg)
    plugins = GEYSER_URLS if s.get("bedrock") else []
    return {
        "MC_IMAGE": VERSIONS.get("MINECRAFT_IMAGE", "itzg/minecraft-server:latest"),
        "PLAYIT_IMAGE": VERSIONS.get("PLAYIT_IMAGE", "ghcr.io/playit-cloud/playit-agent:latest"),
        "MC_VERSION": _q(s["version"]), "MC_MEMORY": _q(clean_memory(s.get("memory")) or default_memory()),
        "MC_MOTD": _q(s["motd"]), "MC_DIFFICULTY": _q(s["difficulty"]), "MC_MODE": _q(s["gamemode"]),
        "MC_VIEW": int(s["view_distance"]), "MC_SIM": int(s["sim_distance"]), "MC_MAX": int(s["max_players"]),
        "MC_PLUGINS": _q(",".join(plugins)), "MC_RCON_PASSWORD": _q(m["rcon_password"]),
        "PLAYIT_SECRET": _q((s.get("playit_key") or "").strip()),
        "MC_MODRINTH": _q(",".join((VIA_PROJECTS if s.get("via", True) else [])
                                   + (["chunky"] if s.get("pregen", True) and not _manual_chunky(cfg) else []))),
        # 1.21.2 からの「人がいないとサーバーを止める」は、人がいない間の事前生成を止めてしまうので使わない
        "MC_PAUSE_EMPTY": 0 if s.get("pregen", True) else 60,
    }


def _manual_chunky(cfg=None):
    """以前「おすすめ」から入れた Chunky(plugins に直に置いた jar)があれば、二重に入れない。"""
    try:
        return any(n.lower().startswith("chunky") and n.endswith(".jar")
                   for n in os.listdir(os.path.join(data_dir(cfg), "plugins")))
    except OSError:
        return False


DIST_V = 2   # 描画・処理距離の初期値を変えた版(2:描画 6・処理 4)。上がったら、自分で変えた値も一度だけ上書きする


def migrate_distances():
    """描画 6・処理 4 への切り替え(2026-12、利用者の決定:すでに変えた値も上書き)。
    サーバーを作り直す必要があるので、人がいないとき(か止まっているとき)にする。済んだら True。"""
    cfg = load_config()
    m = module_cfg(cfg, "minecraft")["settings"]
    if int(m.get("dist_v") or 0) >= DIST_V:
        return True
    if not module_cfg(cfg, "minecraft")["enabled"]:
        m.update(view_distance=6, sim_distance=4, dist_v=DIST_V)
        save_config(cfg)
        return True
    o = online()
    if o and o["count"]:
        return False
    m.update(view_distance=6, sim_distance=4, dist_v=DIST_V)
    save_config(cfg)
    import modules
    cfg = load_config()
    prepare(cfg)
    modules.write_env("minecraft", {**modules.common_env(cfg, "minecraft"), **env_values(cfg)})
    modules.compose(None, "minecraft", "up", "-d", "--remove-orphans")
    return True


def compose_files(for_up, cfg=None):
    """playit.gg を使うときだけ、中継プログラムの定義を足す(止めるときは常に足して一緒に止める)。"""
    base = os.path.join(KIT_DIR, "modules", "minecraft")
    files = [os.path.join(base, "compose.yml")]
    if not for_up or settings(cfg).get("publish") == "playit":
        files.append(os.path.join(base, "playit.yml"))
    return files


def prepare(cfg):
    s = settings(cfg)
    if not module_cfg(cfg, "minecraft")["settings"].get("eula"):
        raise RuntimeError("先に「設定」で Minecraft の利用規約(EULA)に同意してください")
    if s.get("publish") == "playit" and not (s.get("playit_key") or "").strip():
        raise RuntimeError("公開のしかたが playit.gg です。先に「設定」に playit.gg の SECRET_KEY を貼り付けてください"
                           "(家の中だけで遊ぶ場合は、公開のしかたを「家の中だけ」にします)")
    d = data_dir(cfg)
    os.makedirs(os.path.join(d, "plugins"), exist_ok=True)
    os.makedirs(backup_dir(cfg), exist_ok=True)
    os.makedirs(STATE, exist_ok=True)
    _check_version(cfg)
    geyser_nethernet(d)
    apply_playit_geyser(cfg, reload=False)
    _chown_tree(d)


GEYSER_CFG = ("plugins", "Geyser-Spigot", "config.yml")


def playit_geyser_values(cfg=None):
    """設定に貼られた playit.gg の「Configuration help → Geyser」の内容を、書き込むキーと値にする。"""
    s = settings(cfg)
    if s.get("publish") != "playit":
        return {}
    v = yamlmerge.flatten(s.get("playit_geyser") or "")
    if v and not any(k[0] in ("bedrock", "java", "remote") for k in v):
        v = {("bedrock",) + k: x for k, x in v.items()}   # bedrock: の中身だけ貼られた場合
    return v


def apply_playit_geyser(cfg=None, reload=True):
    """Geyser の設定に playit.gg の NetherNet 用設定(NXS シグナリングとトークン)を書き込む。
    Geyser の設定ファイルは初回起動で作られるので、無ければ何もしない(後でまた呼ばれる)。"""
    vals = playit_geyser_values(cfg)
    if not vals:
        return False
    p = os.path.join(data_dir(cfg), *GEYSER_CFG)
    try:
        with open(p, encoding="utf-8") as f:
            txt = f.read()
    except OSError:
        return False
    new = yamlmerge.merge(txt, vals)
    if new == txt:
        return False
    with open(p, "w", encoding="utf-8") as f:
        f.write(new)
    if reload:
        try:
            rcon("geyser reload")
        except RuntimeError:
            pass   # 止まっていれば、次の起動で読み込まれる
    return True


NXS_STATE = ("plugins", "Geyser-Spigot", "nethernet", "provider-state", "provider-state.json")
_JOIN = {"t": 0, "v": None}


def nxs_token(cfg=None):
    """貼られた playit.gg の Geyser 設定のトークン(変わったかどうかを見るためだけに使う)。"""
    v = playit_geyser_values(cfg)
    for k, x in v.items():
        if k[-1] == "token":
            return x.strip().strip("'\"")
    return ""


def geyser_join():
    """Geyser が playit.gg に登録した参加アドレス(ログの「Players can join at https://名前:ポート」)。
    playit.gg 側の登録が古いトンネルに結びついたままだと、ここがカードの統合版アドレスと食い違う。"""
    if time.time() - _JOIN["t"] < 60:
        return _JOIN["v"]
    v = None
    try:
        r = subprocess.run(["docker", "logs", "--tail", "5000", CONTAINER], capture_output=True, text=True,
                           timeout=15)
        found = re.findall(r"Players can join at https?://([A-Za-z0-9.-]+):(\d+)", r.stdout + r.stderr)
        if found:
            v = {"host": found[-1][0], "port": int(found[-1][1])}
    except Exception:  # noqa: BLE001
        v = None
    _JOIN.update(t=time.time(), v=v)
    return v


def nxs_reset(job=None):
    """統合版(NetherNet)の playit.gg への登録をやり直す。
    Geyser は登録番号を provider-state.json に保存して使い回すので、playit.gg のエージェントやトンネルを
    作り直しても古いトンネルに結びついたままになる。サーバーを止めてこのファイルを退避し、起動し直す
    (止めずに消すと、止めるときに Geyser が書き戻す)。"""
    def say(m):
        if job:
            job.write(m)
    cfg = load_config()
    p = os.path.join(data_dir(cfg), *NXS_STATE)
    running = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", CONTAINER], capture_output=True,
                             text=True).stdout.strip() == "true"
    if running:
        say("サーバーを止めています…")
        subprocess.run(["docker", "stop", "-t", "60", CONTAINER], capture_output=True, timeout=120)
    if os.path.exists(p):
        os.replace(p, p + time.strftime(".%Y%m%d-%H%M%S.old"))
        say("統合版の登録情報を退避しました")
    try:
        apply_playit_geyser(cfg, reload=False)
    except Exception:  # noqa: BLE001
        pass
    if running:
        subprocess.run(["docker", "start", CONTAINER], capture_output=True, timeout=120)
        say("サーバーを起動しています(1〜2分後に、新しい登録で統合版から入れます)")
    _JOIN.update(t=0, v=None)
    return {"ok": True}


def geyser_nethernet(d=None):
    """統合版 26.60(2026年10月)から RakNet では参加できないので、Geyser を NetherNet で待たせる。
    新しく作られる設定は最初から nethernet だが、古い設定に raknet が残っていたら書き換える。"""
    p = os.path.join(d or data_dir(), "plugins", "Geyser-Spigot", "config.yml")
    try:
        with open(p, encoding="utf-8") as f:
            txt = f.read()
    except OSError:
        return False
    new = re.sub(r'(?m)^(\s*transport:\s*)["\']?(raknet|both)["\']?\s*$', r"\1nethernet", txt)
    if new == txt:
        return False
    with open(p, "w", encoding="utf-8") as f:
        f.write(new)
    return True


def _chown_tree(path):
    for dp, dn, fn in os.walk(path):
        for n in [dp] + [os.path.join(dp, x) for x in fn]:
            try:
                if os.stat(n).st_uid != MC_UID:
                    os.chown(n, MC_UID, MC_UID)
            except OSError:
                pass


# ---------------------------------------------------------------- RCON
class Rcon:
    def __init__(self, password, port=RCON_PORT, timeout=5):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self._id = 0
        if self._send(3, password)[0] == -1:
            self.s.close()
            raise RuntimeError("RCON のパスワードが違います")

    def _recv(self):
        raw = b""
        while len(raw) < 4:
            c = self.s.recv(4 - len(raw))
            if not c:
                raise ConnectionError("closed")
            raw += c
        n = struct.unpack("<i", raw)[0]
        body = b""
        while len(body) < n:
            c = self.s.recv(n - len(body))
            if not c:
                raise ConnectionError("closed")
            body += c
        rid, typ = struct.unpack("<ii", body[:8])
        return rid, typ, body[8:-2].decode("utf-8", "replace")

    def _send(self, typ, text):
        self._id += 1
        data = struct.pack("<ii", self._id, typ) + text.encode("utf-8") + b"\x00\x00"
        self.s.sendall(struct.pack("<i", len(data)) + data)
        rid, _t, body = self._recv()
        if typ == 3 and _t == 0:          # 一部のサーバーは空の応答を先に返す
            rid, _t, body = self._recv()
        return rid, body

    def cmd(self, text):
        return self._send(2, text)[1]

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


def rcon(*commands):
    pw = module_cfg(load_config(), "minecraft")["settings"].get("rcon_password")
    if not pw:
        raise RuntimeError("サーバーがまだ作られていません")
    try:
        r = Rcon(pw)
    except OSError:
        raise RuntimeError("サーバーが動いていないか、起動中です(初回は数分かかります)")
    try:
        return [re.sub(r"§.", "", r.cmd(c)) for c in commands]
    finally:
        r.close()


def online():
    try:
        out = rcon("list")[0]
    except RuntimeError:
        return None
    m = re.search(r"(\d+)\D+(\d+)[^:]*:(.*)", out)
    if not m:
        return {"count": 0, "max": 0, "players": []}
    names = [n.strip() for n in m.group(3).split(",") if n.strip()]
    return {"count": int(m.group(1)), "max": int(m.group(2)), "players": names}


def _vtuple(v):
    m = re.fullmatch(r"(\d+(?:\.\d+)*)", (v or "").strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def _check_version(cfg=None):
    """版を止めるとき、今のワールドより古い版は指定できない(起動しなくなる)。"""
    want = (settings(cfg).get("version") or "LATEST").strip()
    if want.upper() == "LATEST":
        return
    if not re.fullmatch(r"[0-9A-Za-z.\-_]{2,32}", want):
        raise RuntimeError("版の書き方が正しくありません(例: 26.3)")
    cur = server_version(cfg)
    a, b = _vtuple(want), _vtuple(cur if cur and cur != want else "")
    if a and b and a < b:
        raise RuntimeError(f"今のワールドは {cur} です。それより古い {want} には戻せません(戻すときはバックアップから)")


def server_version(cfg=None):
    """/data にある paper-<版>-<ビルド>.jar から、実際の版を読む。"""
    jars = sorted(glob.glob(os.path.join(data_dir(cfg), "paper-*.jar")), key=os.path.getmtime)
    if jars:
        m = re.match(r"paper-(.+)-\d+\.jar$", os.path.basename(jars[-1]))
        if m:
            return m.group(1)
    v = settings(cfg).get("version")
    return v if v and v.upper() != "LATEST" else None


# ---------------------------------------------------------------- ホワイトリスト
def whitelist():
    try:
        with open(os.path.join(data_dir(), "whitelist.json"), encoding="utf-8") as f:
            return sorted((e.get("name", "") for e in json.load(f)), key=str.lower)
    except (OSError, json.JSONDecodeError):
        return []


def wl_add(name, bedrock=False):
    name = name.strip().lstrip(".")
    if not re.fullmatch(r"[A-Za-z0-9_ ]{2,32}", name):
        raise RuntimeError("名前が正しくありません")
    if bedrock:
        if not settings().get("bedrock"):
            raise RuntimeError("統合版の受け入れが OFF です")
        sname = "." + name.replace(" ", "_")
        uuid = bedrock_uuid(sname)
        if not uuid:
            # 名前(ゲーマータグ)での追加は、Floodgate が「Unable to find user in our cache」で失敗することがある
            # (空白入りのゲーマータグなど)。一度入ったことがあれば、その記録の UUID で追加できる
            raise RuntimeError("この統合版の人は、まだサーバーに入ったことがないので追加できません。"
                               "一度サーバーに入ってもらってから追加してください(「参加者受付」中に入ってもらうと、"
                               "受付の終わりに自動で追加されます)")
        ok = _bedrock_add(sname, uuid)
        return {"result": f"{sname} を追加しました" if ok else f"{sname} を追加できませんでした"}
    out = rcon(f"whitelist add {name}")[0]
    return {"result": out}


_JOIN_BE = re.compile(r"Floodgate player logged in as (\.[^\s]+) joined \(UUID: ([0-9a-fA-F-]{36})\)")
_JOIN_ANY = re.compile(r"(?:System chat: |\]: )(\.?[A-Za-z0-9_]{2,32}) joined the game")


def _log_joins(since=None, tail=None):
    """サーバーの記録から、入った人の名前と、統合版の人の Floodgate の UUID を拾う。
    30 秒ごとの「いま誰がいるか」の確認だけだと、短い時間で抜けた人を取りこぼすため。"""
    cmd = ["docker", "logs"]
    if since:
        cmd += ["--since", str(int(since))]
    if tail:
        cmd += ["--tail", str(tail)]
    try:
        r = subprocess.run(cmd + [CONTAINER], capture_output=True, text=True, timeout=30)
        text = r.stdout + r.stderr
    except Exception:  # noqa: BLE001
        return [], {}
    names, uuids = [], {}
    for line in text.splitlines():
        m = _JOIN_BE.search(line)
        if m:
            uuids[m.group(1)] = m.group(2).lower()
            if m.group(1) not in names:
                names.append(m.group(1))
            continue
        m = _JOIN_ANY.search(line)
        if m and m.group(1) not in names:
            names.append(m.group(1))
    return names, uuids


def bedrock_uuid(sname):
    """統合版の人(.付きの名前)の Floodgate の UUID。サーバーの記録と usercache.json から探す。"""
    low = sname.lower()
    try:
        with open(os.path.join(data_dir(), "usercache.json"), encoding="utf-8") as f:
            for e in json.load(f):
                if (e.get("name") or "").lower() == low and e.get("uuid"):
                    return e["uuid"].lower()
    except (OSError, ValueError):
        pass
    _, uuids = _log_joins(tail=50000)
    for n, u in uuids.items():
        if n.lower() == low:
            return u
    return None


def _bedrock_add(sname, uuid):
    """統合版の人を UUID でホワイトリストに入れる。Floodgate で入らなければ whitelist.json に直接書く。"""
    try:
        rcon(f"fwhitelist add {uuid}")
    except RuntimeError:
        pass
    p = os.path.join(data_dir(), "whitelist.json")

    def listed():
        try:
            with open(p, encoding="utf-8") as f:
                return any((e.get("uuid") or "").lower() == uuid for e in json.load(f))
        except (OSError, ValueError):
            return False
    time.sleep(1.5)
    if listed():
        return True
    try:
        with open(p, encoding="utf-8") as f:
            wl = json.load(f)
    except (OSError, ValueError):
        wl = []
    if not any((e.get("uuid") or "").lower() == uuid for e in wl):
        wl.append({"uuid": uuid, "name": sname})
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(wl, f, indent=2, ensure_ascii=False)
        os.replace(p + ".tmp", p)
        try:
            os.chown(p, MC_UID, MC_UID)
        except OSError:
            pass
    try:
        rcon("whitelist reload")
    except RuntimeError:
        pass
    return listed()


def wl_remove(name):
    if name.startswith("."):
        out = rcon(f"fwhitelist remove {name[1:]}")[0]
    else:
        out = rcon(f"whitelist remove {name}")[0]
    return {"result": out}


# ---------------------------------------------------------------- 参加者受付(ホワイトリストを一時的に外す)
def _rload():
    try:
        with open(RECRUIT_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _rsave(d):
    os.makedirs(STATE, exist_ok=True)
    with open(RECRUIT_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)


def recruit_status():
    d = _rload()
    if not d.get("open"):
        return {"open": False}
    return {"open": True, "until": d.get("until", 0), "left": max(0, int(d["until"] - time.time())) if d.get("until") else None,
            "autoadd": d.get("autoadd", True), "joined": d.get("joined", [])}


def recruit_open(minutes=60, autoadd=True):
    with _lock:
        rcon("whitelist off", "say 参加者受付を始めました(ホワイトリストを一時的に外しています)")
        minutes = int(minutes or 0)
        _rsave({"open": True, "until": time.time() + minutes * 60 if minutes > 0 else 0,
                "autoadd": bool(autoadd), "joined": [], "started": time.time()})
    return recruit_status()


def recruit_close():
    with _lock:
        d = _rload()
        if not d.get("open"):
            return {"open": False, "added": []}
        _track(d, logs=True)
        added, failed = [], []
        try:
            cmds = ["whitelist on"]
            bedrock = []
            if d.get("autoadd"):
                listed = set(n.lower() for n in whitelist())
                for n in d.get("joined", []):
                    if n.lower() in listed:
                        continue
                    if n.startswith("."):
                        bedrock.append(n)     # 統合版の人は UUID で(名前での追加は失敗することがある)
                    else:
                        cmds.append(f"whitelist add {n}")
                        added.append(n)
            cmds += ["whitelist reload", "say 参加者受付を終了しました"]
            rcon(*cmds)
            uuids = d.get("uuids", {})
            for n in bedrock:
                u = uuids.get(n) or bedrock_uuid(n)
                if u and _bedrock_add(n, u):
                    added.append(n)
                else:
                    failed.append(n)
        except RuntimeError:
            pass   # サーバーが止まっていても、次の起動でホワイトリストは ON に戻る
        _rsave({"open": False, "last_added": added, "last_failed": failed})
    return {"open": False, "added": added, "failed": failed}


def _wl_flag():
    """server.properties の white-list の値(True/False)。読めなければ None。"""
    try:
        with open(os.path.join(data_dir(), "server.properties"), encoding="utf-8") as f:
            for line in f:
                if line.startswith("white-list="):
                    return line.split("=", 1)[1].strip().lower() == "true"
    except OSError:
        pass
    return None


def _ensure_wl_off():
    """参加者受付中なのにホワイトリストが ON に戻っていたら(サーバーの再起動や更新で戻る)、もう一度外す。"""
    if _wl_flag() is False:
        return False
    try:
        rcon("whitelist off")
        return True
    except RuntimeError:
        return False   # まだ起動中。30 秒後にもう一度試す


def _track(d, logs=False):
    """受付中に入った人を記録する。いまいる人に加えて、サーバーの記録(受付を始めてから)も見る。"""
    o = online()
    if o:
        for n in o["players"]:
            if n not in d.setdefault("joined", []):
                d["joined"].append(n)
    if logs or time.time() - d.get("logs_at", 0) > 25:
        names, uuids = _log_joins(since=d.get("started") or (time.time() - 3600))
        for n in names:
            if n not in d.setdefault("joined", []):
                d["joined"].append(n)
        d.setdefault("uuids", {}).update(uuids)
        d["logs_at"] = time.time()


# ---------------------------------------------------------------- プラグイン
def plugins_dir():
    return os.path.join(data_dir(), "plugins")


def plugins():
    d = plugins_dir()
    via = settings().get("via", True)
    res = []
    for p in sorted(glob.glob(os.path.join(d, "*.jar")), key=lambda x: os.path.basename(x).lower()):
        n = os.path.basename(p)
        # キットが入れて、起動のたびに取り直すもの(ここで消しても次の起動でまた入る)
        managed = "geyser" if re.match(r"(?i)(geyser|floodgate)", n) else \
            ("via" if via and re.match(r"(?i)via(version|backwards)", n) else False)
        res.append({"name": n, "size": os.path.getsize(p), "managed": managed})
    return res


def _safe_jar(name):
    name = os.path.basename(name or "")
    if not re.fullmatch(r"[^/\\\x00]{1,150}\.jar", name):
        raise ValueError(".jar ファイルを選んでください")
    return os.path.join(plugins_dir(), name)


def save_plugin(name, stream, length):
    if length > 200 * 1024 * 1024:
        raise RuntimeError("ファイルが大きすぎます")
    path = _safe_jar(name)
    os.makedirs(plugins_dir(), exist_ok=True)
    tmp = path + ".part"
    left = length
    with open(tmp, "wb") as f:
        while left > 0:
            c = stream.read(min(1024 * 1024, left))
            if not c:
                break
            f.write(c)
            left -= len(c)
    if left:
        os.remove(tmp)
        raise RuntimeError("送信が途中で切れました")
    with open(tmp, "rb") as f:
        if f.read(2) != b"PK":
            os.remove(tmp)
            raise RuntimeError(".jar ファイルではありません")
    os.replace(tmp, path)
    os.chown(path, MC_UID, MC_UID)
    return {"ok": True, "restart": True}


def delete_plugin(name):
    p = _safe_jar(name)
    if os.path.isfile(p):
        os.remove(p)
    return {"ok": True, "restart": True}


UA = {"User-Agent": "compact-git/multi-frost-server (Raspberry Pi kit)"}


def _get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return json.load(r)


def modrinth_search(query):
    ver = server_version()
    facets = [["project_type:plugin"], ["categories:paper"]]
    if ver:
        facets.append([f"versions:{ver}"])
    url = "https://api.modrinth.com/v2/search?" + urllib.parse.urlencode(
        {"query": query or "", "limit": 15, "index": "relevance", "facets": json.dumps(facets)})
    hits = _get_json(url).get("hits", [])
    return {"version": ver, "hits": [{"slug": h.get("slug"), "title": h.get("title"), "desc": h.get("description", ""),
                                      "downloads": h.get("downloads", 0), "icon": h.get("icon_url") or ""} for h in hits]}


def modrinth_install(slug):
    if not re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", slug or ""):
        raise ValueError("bad slug")
    ver = server_version()
    if not ver:
        raise RuntimeError("サーバーの版がまだわかりません。一度サーバーを起動してから追加してください")
    url = (f"https://api.modrinth.com/v2/project/{slug}/version?"
           + urllib.parse.urlencode({"loaders": json.dumps(["paper", "spigot", "bukkit"]), "game_versions": json.dumps([ver])}))
    versions = _get_json(url)
    if not versions:
        raise RuntimeError(f"このサーバーの版({ver})に対応した版がありません")
    versions.sort(key=lambda v: (v.get("version_type") != "release", v.get("date_published", "")), reverse=False)
    rel = [v for v in versions if v.get("version_type") == "release"] or versions
    rel.sort(key=lambda v: v.get("date_published", ""), reverse=True)
    v = rel[0]
    f = next((x for x in v.get("files", []) if x.get("primary")), (v.get("files") or [None])[0])
    if not f or not f.get("url", "").startswith("https://cdn.modrinth.com/"):
        raise RuntimeError("ダウンロード先が見つかりません")
    path = _safe_jar(f["filename"])
    os.makedirs(plugins_dir(), exist_ok=True)
    # 同じプラグインの古い版は消す
    for old in glob.glob(os.path.join(plugins_dir(), "*.jar")):
        if os.path.basename(old).lower().startswith(slug.lower()) and old != path:
            os.remove(old)
    with urllib.request.urlopen(urllib.request.Request(f["url"], headers=UA), timeout=120) as r, open(path + ".part", "wb") as out:
        shutil.copyfileobj(r, out)
    os.replace(path + ".part", path)
    os.chown(path, MC_UID, MC_UID)
    return {"ok": True, "file": f["filename"], "version": v.get("version_number"), "restart": True}


# ---------------------------------------------------------------- バックアップ
WORLD_DIRS = ["world", "world_nether", "world_the_end"]


def backups():
    d = backup_dir()
    return [{"name": os.path.basename(p), "size": os.path.getsize(p)}
            for p in sorted(glob.glob(os.path.join(d, "*.tar.gz")), reverse=True)]


def backup(job=None, prune=True, suffix=""):
    def w(msg):
        if job:
            job.write(msg)
    src = data_dir()
    os.makedirs(backup_dir(), exist_ok=True)
    live = True
    try:
        rcon("save-off", "save-all flush")
        time.sleep(3)
    except RuntimeError:
        live = False   # 止まっていればそのまま固める
    name = time.strftime("%Y%m%d-%H%M%S") + suffix + ".tar.gz"
    path = os.path.join(backup_dir(), name)
    try:
        with tarfile.open(path + ".part", "w:gz") as t:
            for d in WORLD_DIRS + ["whitelist.json", "ops.json", "banned-players.json", "server.properties"]:
                p = os.path.join(src, d)
                if os.path.exists(p):
                    t.add(p, arcname=d)
        os.replace(path + ".part", path)
    finally:
        if live:
            try:
                rcon("save-on")
            except RuntimeError:
                pass
    if prune:
        keep = int(settings().get("backup_keep") or 7)
        for old in [b["name"] for b in backups()][keep:]:
            os.remove(os.path.join(backup_dir(), old))
    w(f"バックアップしました: {path}")
    return {"ok": True, "name": name}


RESTORE_TOP = set(WORLD_DIRS) | {"whitelist.json", "ops.json", "banned-players.json", "server.properties"}


def restore(job, name):
    """バックアップからワールド(とホワイトリストなど)を戻す。戻す前の状態も念のためバックアップしておく。"""
    name = os.path.basename(name or "")
    path = os.path.join(backup_dir(), name)
    if not name.endswith(".tar.gz") or not os.path.isfile(path):
        raise RuntimeError("そのバックアップは見つかりません")
    with tarfile.open(path, "r:gz") as t:
        members = t.getmembers()
    for m in members:   # 中身を確かめる(想定外の場所へ書き出さない)
        top = m.name.split("/")[0]
        if m.name.startswith("/") or ".." in m.name.split("/") or top not in RESTORE_TOP \
                or not (m.isfile() or m.isdir()):
            raise RuntimeError(f"このバックアップには戻せないものが入っています({m.name})")
    tops = {m.name.split("/")[0] for m in members}
    if not tops & set(WORLD_DIRS):
        raise RuntimeError("このバックアップにはワールドが入っていません")
    try:
        if _rload().get("open"):
            recruit_close()
    except Exception:  # noqa: BLE001
        pass
    job.write("サーバーを止めています(遊んでいる人は切断されます)")
    try:
        rcon("say 1分以内にサーバーを止めて、バックアップから戻します", "save-all flush")
        time.sleep(5)
    except RuntimeError:
        pass
    subprocess.run(["docker", "stop", "-t", "60", CONTAINER], capture_output=True)
    job.write("念のため、戻す前の状態もバックアップします")
    backup(job, prune=False, suffix="-before-restore")
    d = data_dir()
    for top in tops:
        p = os.path.join(d, top)
        if os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p)
        elif os.path.lexists(p):
            os.remove(p)
    job.write(f"戻しています: {name}")
    with tarfile.open(path, "r:gz") as t:
        try:
            t.extractall(d, members=members, filter="data")
        except TypeError:   # 古い Python
            t.extractall(d, members=members)
    _chown_tree(d)
    subprocess.run(["docker", "start", CONTAINER], capture_output=True)
    job.write("戻しました。サーバーを起動しています(1〜2分かかります)")
    return {"ok": True}


# ---------------------------------------------------------------- 状態・見張り
def _clean_addr(v):
    """貼られたアドレスから http:// や末尾の / などを取り除く。"""
    v = (v or "").strip()
    v = re.sub(r"(?i)^[a-z]+://", "", v).split("/")[0].strip()
    return v


def _split_bedrock(v, default_port=19132):
    """統合版は「アドレス」と「ポート」を別々の欄に入れるので分けておく(host:port / host / port どちらでも)。"""
    v = re.sub(r"(?i)^[a-z]+://", "", (v or "").strip()).replace(" ", "")
    m = re.fullmatch(r"(.+?)[:/](\d{1,5})/?", v)
    v = v.split("/")[0]
    if m:
        return m.group(1), int(m.group(2))
    return v, default_port


def addresses(cfg=None):
    cfg = cfg or load_config()
    s = settings(cfg)
    ips = [a for a in sh("hostname -I").split() if ":" not in a]
    lan = ips[0] if ips else sh("hostname") + ".local"
    res = {"lan_java": f"{lan}:25565", "lan_bedrock": lan, "lan_bedrock_port": 19132,
           "public_java": "", "public_bedrock": "", "public_bedrock_port": 19132}
    if s["publish"] == "playit":
        res["public_java"] = _clean_addr(s.get("addr_java", ""))
        if s.get("bedrock") and (s.get("addr_bedrock") or "").strip():
            res["public_bedrock"], res["public_bedrock_port"] = _split_bedrock(s["addr_bedrock"])
    elif s["publish"] == "port":
        name = _clean_addr(s.get("public_name"))
        if name:
            res["public_java"] = name
            res["public_bedrock"] = name if s.get("bedrock") else ""
    return res


_PLAYIT = {"t": 0, "v": None}


def playit_state():
    """playit.gg につながっているか:"ok" / "offline"(中継サーバーに届かない) / "stopped" / None(わからない)。
    2026-12 の障害:playit.gg が割り当てた中継サーバーに家の回線から届かず、ずっと offline のことがあった
    (エージェントを作り直すと直った)。ログにこの失敗が続いていたら知らせる。"""
    if time.time() - _PLAYIT["t"] < 60:
        return _PLAYIT["v"]
    v = None
    try:
        r = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", "mfs-playit"],
                           capture_output=True, text=True, timeout=10)
        if r.returncode != 0 or r.stdout.strip() != "true":
            v = "stopped"
        else:
            lg = subprocess.run(["docker", "logs", "--since", "4m", "mfs-playit"], capture_output=True, text=True,
                                timeout=10)
            text = lg.stdout + lg.stderr
            fails = len(re.findall(r"failed to start playit agent|timeout waiting for pong", text))
            # 起動して 4 分たっていなければ判断しない
            up = subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}", "mfs-playit"],
                                capture_output=True, text=True, timeout=10).stdout.strip()[:19]
            started = calendar.timegm(time.strptime(up, "%Y-%m-%dT%H:%M:%S")) if up else 0
            if fails >= 3 and time.time() - started > 240:
                v = "offline"
            elif time.time() - started > 120:
                v = "ok"
    except Exception:  # noqa: BLE001
        v = None
    _PLAYIT.update(t=time.time(), v=v)
    return v


_NET = {"t": 0, "v": None}
_REST = {"since": 0, "until": 0, "last": 0}
REST_AFTER = 15 * 60      # つながらない状態がこれだけ続いたら、playit をしばらく休ませる
REST_FOR = 10 * 60        # 休ませる長さ
REST_EVERY = 60 * 60      # 休ませるのは 1 時間に 1 回まで


def _tcp_ok(host, port, timeout=6):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def playit_net(cfg=None):
    """playit.gg につながらないとき、どこで止まっているかを Pi から確かめる(5 分に 1 回まで)。
    - api: playit.gg の本体(api.playit.gg)に届くか
    - tunnel: 中継サーバー(参加アドレスの〜.tun.ply.gg)に届くか
    本体に届くのに中継サーバーに届かないときは、家のネットワーク機器(Wi-Fi のアクセスポイントやルーター)で
    返事が止まっていることがある(2026-12 に実例。家の他の機器からは届き、アクセスポイントの再起動で直った)。"""
    if time.time() - _NET["t"] < 300 or _NET.get("busy"):
        return _NET["v"]
    _NET["busy"] = True
    threading.Thread(target=_playit_net_check, args=(cfg,), daemon=True).start()
    return _NET["v"]


def _playit_net_check(cfg=None):
    try:
        _NET.update(v=_playit_net_measure(cfg), t=time.time())
    finally:
        _NET["busy"] = False


def _playit_net_measure(cfg=None):
    cfg = cfg or load_config()
    a = addresses(cfg)
    targets = []
    if a.get("public_bedrock"):
        targets.append((a["public_bedrock"], int(a.get("public_bedrock_port") or 19132)))
    if a.get("public_java"):
        targets.append((a["public_java"].split(":")[0], 443))
    api = _tcp_ok("api.playit.gg", 443)
    tunnel = any(_tcp_ok(h, p) for h, p in targets) if targets else None
    wifi = False
    try:
        dev = re.search(r"\bdev\s+(\S+)", sh("ip route get 1.1.1.1"))
        wifi = bool(dev and os.path.isdir(f"/sys/class/net/{dev.group(1)}/wireless"))
    except Exception:  # noqa: BLE001
        pass
    if not api:
        kind = "internet"      # Pi からインターネットに出られていない
    elif tunnel is False:
        kind = "home"          # 本体には届くが中継サーバーに届かない(家のネットワーク機器)
    else:
        kind = "playit"        # どちらにも届く(エージェントの不調・playit.gg 側)
    return {"kind": kind, "api": api, "tunnel": tunnel, "wifi": wifi}


def playit_rest_tick(cfg):
    """つながらない状態が続くときは、playit を少し休ませてからやり直させる
    (つながらないまま呼びかけを続けると、家のネットワーク機器の負担になることがあるため)。"""
    now = time.time()
    if _REST["until"]:
        if now >= _REST["until"]:
            _REST.update(until=0, since=0)
            subprocess.run(["docker", "start", "mfs-playit"], capture_output=True, timeout=60)
            _PLAYIT.update(t=0)
        return
    st = playit_state()
    if st != "offline":
        _REST["since"] = 0
        return
    if not _REST["since"]:
        _REST["since"] = now
    elif now - _REST["since"] > REST_AFTER and now - _REST["last"] > REST_EVERY:
        subprocess.run(["docker", "stop", "-t", "10", "mfs-playit"], capture_output=True, timeout=60)
        _REST.update(until=now + REST_FOR, last=now)
        _NET.update(t=0)


def playit_rest_left():
    return max(0, int(_REST["until"] - time.time())) if _REST["until"] else 0


def playit_update():
    """playit のプログラムを、1 日 1 回、最新にする(新しければ playit のコンテナだけ作り直す)。"""
    from core import VERSIONS
    import modules
    img = VERSIONS.get("PLAYIT_IMAGE", "ghcr.io/playit-cloud/playit-agent:latest")
    before = subprocess.run(["docker", "image", "inspect", "-f", "{{.Id}}", img], capture_output=True, text=True,
                            timeout=30).stdout.strip()
    if subprocess.run(["docker", "pull", "-q", img], capture_output=True, timeout=600).returncode != 0:
        return False
    after = subprocess.run(["docker", "image", "inspect", "-f", "{{.Id}}", img], capture_output=True, text=True,
                           timeout=30).stdout.strip()
    if after and after != before:
        modules.compose(None, "minecraft", "up", "-d", "playit")
        return True
    return False


def status(cfg):
    st = {"addresses": addresses(cfg), "recruit": recruit_status(), "version": server_version(cfg),
          "memory_default": default_memory(), "memory_range": memory_range()}
    if module_cfg(cfg, "minecraft")["enabled"]:
        st["online"] = online()
        st["whitelist"] = whitelist()
        import mcpregen
        st["pregen"] = mcpregen.status(cfg)
        s = settings(cfg)
        if s.get("publish") == "playit":
            st["playit"] = playit_state()
            rest = playit_rest_left()
            if rest:
                st["playit"], st["playit_rest"] = "resting", rest
            if st["playit"] in ("offline", "resting"):
                st["playit_net"] = playit_net()
            if s.get("bedrock") and s.get("playit_geyser"):
                j = geyser_join()
                if j:
                    st["geyser_join"] = j
                    pub = st["addresses"].get("public_bedrock") or ""
                    st["geyser_mismatch"] = bool(pub) and pub.lower() != j["host"].lower()
    return st


def start():
    def loop():
        last_backup_day = None
        last_playit_day = None
        migrated = False
        while True:
            try:
                cfg = load_config()
                if module_cfg(cfg, "minecraft")["enabled"]:
                    try:
                        apply_playit_geyser(cfg)   # 初回起動で Geyser の設定ができたら書き込んで読み直す
                    except Exception:  # noqa: BLE001
                        pass
                    d = _rload()
                    if d.get("open"):
                        if d.get("until") and time.time() >= d["until"]:
                            recruit_close()
                        else:
                            _ensure_wl_off()
                            _track(d)
                            with _lock:
                                cur = _rload()
                                if cur.get("open"):
                                    cur["joined"] = d.get("joined", [])
                                    cur["uuids"] = d.get("uuids", {})
                                    cur["logs_at"] = d.get("logs_at", 0)
                                    _rsave(cur)
                    if not migrated:
                        try:
                            migrated = migrate_distances()
                            cfg = load_config()
                        except Exception:  # noqa: BLE001
                            pass
                    try:
                        import mcpregen
                        mcpregen.tick(cfg)       # 事前生成(人がいないあいだに Chunky で)
                    except Exception:  # noqa: BLE001
                        pass
                    s = settings(cfg)
                    if s.get("publish") == "playit":
                        try:
                            playit_rest_tick(cfg)
                        except Exception:  # noqa: BLE001
                            pass
                    now = time.localtime()
                    if s.get("publish") == "playit" and now.tm_hour == 4 and last_playit_day != now.tm_yday:
                        last_playit_day = now.tm_yday
                        try:
                            playit_update()
                        except Exception:  # noqa: BLE001
                            pass
                    if s.get("backup_daily") and now.tm_hour == 5 and last_backup_day != now.tm_yday:
                        last_backup_day = now.tm_yday
                        backup()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(30)
    threading.Thread(target=loop, daemon=True).start()


def logs(n=80):
    return sh(["docker", "logs", "--tail", str(n), CONTAINER]).splitlines()


def restart(job):
    try:
        if _rload().get("open"):
            recruit_close()
    except Exception:  # noqa: BLE001
        pass
    # 設定(版・メモリなど)の変更も反映させるため、設定を書き直してから作り直す(ワールドやプラグインはそのまま)
    import modules
    cfg = load_config()
    prepare(cfg)
    modules.write_env("minecraft", {**modules.common_env(cfg, "minecraft"), **env_values(load_config())})
    modules.compose(job, "minecraft", "up", "-d", "--remove-orphans", "--force-recreate")
    job.write("再起動しました(起動まで1〜2分かかります。版を上げたときは、ダウンロードでもう少しかかります)")
