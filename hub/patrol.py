"""迷惑メール監視(Patrol Frost Server、compact-git/patrol-frost-server)。

Patrol Frost Server の公開しているソース(versions.lock の PATROL_TAG の版)を Pi に置き、
同じ compose.yml を、Multi Frost Server 用の値(コンテナ名 mfs-patrol-*、データは状態フォルダ)で動かす。
画面は 8585 番だけ(個人用 / と管理者 /admin)。判定エンジン(rspamd・Unbound・Valkey)は Docker の内部だけ。
"""
import io
import json
import os
import re
import shutil
import tarfile
import threading
import time
import urllib.request

from core import STATE_DIR, VERSIONS, load_config, module_cfg

DIR = os.path.join(STATE_DIR, "patrol")
SRC = os.path.join(DIR, "src")           # 取ってきたソース(compose.yml・app・filter)
DATA = os.path.join(DIR, "data")         # アカウント・暗号化の鍵・学習データ
MARK = os.path.join(SRC, ".mfs-tag")     # 置いてあるソースの版
PORT = 8585
DEFAULTS = {"dns_forward": "", "profile": "", "ai": ""}
AI_MIN_MB = 3000          # Pi の上の AI(Ollama)は、メモリ 4GB 以上の Pi だけ


def repo():
    return VERSIONS.get("PATROL_REPO", "compact-git/patrol-frost-server")


LATEST = os.path.join(DIR, "latest.json")   # GitHub で見つけた最新の版(6 時間ごとに確かめる)
CHECK_EVERY = 6 * 3600
FALLBACK = "v1.0.0"


def _vt(t):
    m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", t or "")
    return tuple(int(x) for x in m.groups()) if m else None


def _read_latest():
    try:
        with open(LATEST, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def latest_tag(refresh=False):
    """compact-git/patrol-frost-server のタグ(vX.Y.Z)のうち一番新しいもの。取れないときは前に見つけた版。"""
    d = _read_latest()
    if not refresh and d.get("tag") and time.time() - float(d.get("checked") or 0) < CHECK_EVERY:
        return d["tag"]
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{repo()}/tags?per_page=100",
                                     headers={"User-Agent": "multi-frost-server", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            names = [t.get("name", "") for t in json.load(r)]
        best = max((n for n in names if _vt(n)), key=_vt, default="")
        if best:
            d = {"tag": best, "checked": time.time()}
            os.makedirs(DIR, exist_ok=True)
            with open(LATEST + ".tmp", "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(LATEST + ".tmp", LATEST)
    except Exception:  # noqa: BLE001
        d["error_at"] = time.time()
    return d.get("tag") or src_tag() or FALLBACK


def follow():
    """versions.lock の PATROL_TAG が latest(既定)なら、GitHub の最新の版を自動で追う。"""
    return VERSIONS.get("PATROL_TAG", "latest").strip().lower() in ("", "latest")


def tag():
    if follow():
        return latest_tag()
    return VERSIONS.get("PATROL_TAG", FALLBACK)


def settings(cfg=None):
    s = module_cfg(cfg or load_config(), "patrol")["settings"]
    return {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS}}


def compose_file():
    return os.path.join(SRC, "compose.yml")


def src_tag():
    try:
        with open(MARK, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def fetch(job=None, force=False):
    """versions.lock の版のソースを置く(同じ版なら何もしない)。"""
    want = tag()
    if not force and src_tag() == want and os.path.exists(compose_file()):
        return False
    url = f"https://codeload.github.com/{repo()}/tar.gz/refs/tags/{want}"
    if job:
        job.write(f"Patrol Frost Server {want} を取得します")
    req = urllib.request.Request(url, headers={"User-Agent": "multi-frost-server"})
    with urllib.request.urlopen(req, timeout=120) as r:
        blob = r.read()
    tmp = SRC + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
        members = []
        for m in tf.getmembers():
            parts = m.name.split("/", 1)
            if len(parts) < 2 or not parts[1]:
                continue
            name = parts[1]
            if name.startswith("/") or ".." in name.split("/") or m.issym() or m.islnk() or m.isdev():
                continue          # 外へ出るもの・リンクは置かない
            m.name = name
            members.append(m)
        tf.extractall(tmp, members=members)
    if not os.path.exists(os.path.join(tmp, "compose.yml")):
        shutil.rmtree(tmp, ignore_errors=True)
        raise RuntimeError("取得したソースに compose.yml がありません")
    with open(os.path.join(tmp, ".mfs-tag"), "w", encoding="utf-8") as f:
        f.write(want + "\n")
    shutil.rmtree(SRC, ignore_errors=True)
    os.rename(tmp, SRC)
    return True


def _mem_mb():
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for ln in f:
                if ln.startswith("MemTotal:"):
                    return int(ln.split()[1]) // 1024
    except OSError:
        pass
    return 0


def profile(cfg=None):
    p = settings(cfg)["profile"]
    if p in ("standard", "lite"):
        return p
    return "lite" if 0 < _mem_mb() < 1500 else "standard"


def tunnel_published(cfg):
    """Cloudflare Tunnel で 8585 番を公開しているか(ログイン失敗の数え方を、中継の後ろ向けにする)。"""
    try:
        import modules
        return bool(module_cfg(cfg, "tunnel")["enabled"] and modules.tunnel_host_list(cfg, "patrol"))
    except Exception:  # noqa: BLE001
        return False


def env(cfg):
    s = settings(cfg)
    p = profile(cfg)
    mem = {"standard": ("256m", "640m", "192mb"), "lite": ("160m", "384m", "96mb")}[p]
    return {
        "TZ": "Asia/Tokyo",
        "PFS_PROJECT": "mfs-patrol",
        "PFS_PREFIX": "mfs-patrol",
        "PFS_DATA_DIR": DATA,
        "PFS_PORT": PORT,
        "PFS_BIND": "0.0.0.0",
        "PFS_ADMIN_PASSWORD": "",          # はじめて /admin を開いたときに、画面で決める
        "PFS_TRUST_PROXY": 1 if tunnel_published(cfg) else 0,
        "PFS_DNS_FORWARD": (s["dns_forward"] or "").strip(),
        "PFS_PROFILE": p,
        "PFS_APP_MEM": mem[0], "PFS_FILTER_MEM": mem[1], "PFS_VALKEY_MEM": mem[2],
        "PFS_IMAGE_TAG": tag(),
        # 管理者画面の「更新」ボタン:Patrol は data/app/update/request に札を置くだけ。Multi が入れ直す(watch_requests)
        "PFS_UPDATER": "multi",
        # Pi の上の AI(迷惑メールの判定・要約用の Ollama。Patrol v1.3.0 から)。カードで ON にしたときだけ動かす
        "COMPOSE_PROFILES": "ai" if ai_on(cfg) else "",
        "PFS_AI_MEM": "5g" if _mem_mb() >= 7000 else "3g",
        "PFS_AI_HINT": "multi",
    }


def ai_on(cfg=None):
    return settings(cfg)["ai"] == "on" and _mem_mb() >= AI_MIN_MB and os.uname().machine in ("aarch64", "x86_64")


def _port_users():
    """8585 番を外に出している、キットの外のコンテナ。[(名前, compose のプロジェクト, 作業フォルダ)]"""
    import subprocess
    out = subprocess.run(["docker", "ps", "--filter", f"publish={PORT}", "--format",
                          '{{.Names}}\t{{.Label "com.docker.compose.project"}}\t{{.Label "com.docker.compose.project.working_dir"}}'],
                         capture_output=True, text=True).stdout
    res = []
    for ln in out.splitlines():
        parts = (ln.split("\t") + ["", "", ""])[:3]
        if parts[1] != "mfs-patrol":
            res.append(tuple(parts))
    return res


def _is_standalone(name, project, wdir):
    if name == "pfs-app" or project == "patrol-frost":
        return True
    w = wdir or ""
    return bool(w) and os.path.exists(os.path.join(w, "compose.yml")) and os.path.isdir(os.path.join(w, "app", "patrol"))


def _has_accounts(d):
    return os.path.exists(os.path.join(d, "app", "patrol.db")) or os.path.exists(os.path.join(d, "app", "secret.key"))


def take_over(job, cfg):
    """単体で入れた Patrol Frost Server(install.sh、/opt/patrol-frost-server)が 8585 番を使っていたら、
    止めて、データ(アカウント・鍵・学習データ・管理パスワード)をキットへ引き継ぐ。元のフォルダは消さない。"""
    import subprocess
    from core import run
    users = _port_users()
    if not users:
        return
    others = [u for u in users if not _is_standalone(*u)]
    if others:
        raise RuntimeError(f"ポート {PORT} をほかのソフト({', '.join(u[0] for u in others)})が使っています。"
                           "そのソフトを止めるか、ポートを変えてから、もう一度 ON にしてください")
    for name, project, wdir in users:
        if job:
            job.write(f"単体で入れた Patrol Frost Server({name}、{wdir or '場所不明'})が動いているので、止めてキットに引き継ぎます")
        if wdir and os.path.exists(os.path.join(wdir, "compose.yml")):
            run(["docker", "compose", "-p", project or "patrol-frost", "down"], job, check=False, cwd=wdir)
        else:
            run(["docker", "rm", "-f", name], job, check=False)
            subprocess.run(["docker", "rm", "-f", name.rsplit("-", 1)[0] + "-filter"], capture_output=True)
        old = os.path.join(wdir, "data") if wdir else ""
        if old and _has_accounts(old) and not _has_accounts(DATA):
            if job:
                job.write(f"データを引き継ぎます({old} → {DATA}。元のデータは残します)")
            import modules
            if os.path.exists(env_path_safe()):
                modules.compose(job, "patrol", "down")       # 書きかけの学習データを入れ替えるため、キットの側も止める
            shutil.rmtree(DATA, ignore_errors=True)
            run(["cp", "-a", old, DATA], job)
        if job and wdir:
            job.write(f"単体版のフォルダ {wdir} はそのまま残しています。引き継ぎを確かめたら消してかまいません"
                      f"(sudo rm -rf {wdir})")


def env_path_safe():
    import modules
    return modules.env_path("patrol")


def apply(job, cfg):
    """有効にする・設定を変えた・版が上がったとき:ソースを置き、コンテナを作って起動する。"""
    import modules
    fetch(job)
    take_over(job, cfg)
    os.makedirs(os.path.join(DATA, "app"), exist_ok=True)
    os.makedirs(os.path.join(DATA, "filter"), exist_ok=True)
    modules.write_env("patrol", env(cfg))
    if job:
        job.write("コンテナを作って起動します(はじめては Pi の上で組み立てるため 10 分ほどかかります)")
    if not ai_on(cfg):
        import subprocess
        # AI を OFF にしたときは、AI のコンテナを止めて消す(取得したモデルは data/ai に残る)
        subprocess.run(["docker", "rm", "-f", "mfs-patrol-ai"], capture_output=True)
    elif job:
        job.write("Pi の上の AI(Ollama)も入れます。モデルは、Patrol の管理者画面の「AI」で取得してください")
    rc = modules.compose(job, "patrol", "up", "-d", "--build", "--remove-orphans")
    if rc and rc[0] != 0:
        raise RuntimeError("Patrol Frost Server のコンテナを起動できませんでした(コンテナのログを見てください)")


def status(cfg=None):
    cfg = cfg or load_config()
    d = _read_latest()
    return {"tag": tag(), "installed_tag": src_tag(), "follow": follow(), "checked": d.get("checked"), "profile": profile(cfg), "port": PORT,
            "trust_proxy": tunnel_published(cfg), "ai": ai_on(cfg), "ai_ok": _mem_mb() >= AI_MIN_MB, "mem_mb": _mem_mb(),
            "ai_supported": (_vt(src_tag()) or (0,)) >= (1, 3, 0)}


UPD = os.path.join(DATA, "app", "update")


def _upd_write(name, text, append=False):
    os.makedirs(UPD, exist_ok=True)
    p = os.path.join(UPD, name)
    if append:
        with open(p, "a", encoding="utf-8") as f:
            f.write(text)
    else:
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, p)
    os.chmod(p, 0o644)


def _upd_status(state, frm, to, started, message):
    d = {"state": state, "from": frm, "to": to, "started": started,
         "finished": 0 if state == "running" else int(time.time()), "message": message}
    _upd_write("status.json", json.dumps(d, ensure_ascii=False) + "\n")
    if state != "running":
        _upd_write("history.jsonl", json.dumps(d, ensure_ascii=False) + "\n", append=True)
        try:
            p = os.path.join(UPD, "history.jsonl")
            with open(p, encoding="utf-8") as f:
                lines = f.readlines()[-50:]
            _upd_write("history.jsonl", "".join(lines))
        except OSError:
            pass


def handle_request():
    """Patrol の管理者画面の「更新」ボタン(札)を受けて、最新の版で入れ直す。札の中身は使わない(いつも最新)。"""
    req = os.path.join(UPD, "request")
    if not os.path.exists(req):
        return
    try:
        os.remove(req)
    except OSError:
        return
    from core import start_job
    frm = (src_tag() or "").lstrip("v")
    started = int(time.time())
    _upd_status("running", frm, "", started, "更新しています")

    def run(job):
        try:
            cfg = load_config()
            if not module_cfg(cfg, "patrol")["enabled"]:
                raise RuntimeError("迷惑メール監視が OFF です")
            latest_tag(refresh=True)
            want = tag()
            if want == src_tag():
                job.write(f"今の版({want})が最新です")
                _upd_status("done", frm, want, started, "最新の版です(入れ直しはしません)")
                return
            job.write(f"Patrol Frost Server を {src_tag() or '?'} から {want} に更新します(Multi Frost Server の設定のまま)")
            apply(job, cfg)
            _upd_status("done", frm, want, started, "更新しました")
        except Exception as e:  # noqa: BLE001
            job.write(f"失敗しました:{e}")
            _upd_status("failed", frm, tag(), started, "更新に失敗しました。記録を確かめてください")
        finally:
            _upd_write("log.txt", "\n".join(job.log[-200:]) + "\n")
    start_job("patrol:update", run)


def start():
    """管理画面の起動時(迷惑メール監視):キットの更新で PATROL_TAG が上がっていたら、入れ直す(データはそのまま)。"""
    def loop():
        time.sleep(60)
        try:
            latest_tag(refresh=True)      # 起動したら(キットの更新のあとも)、6 時間の覚えを使わずに確かめ直す
        except Exception:  # noqa: BLE001
            pass
        while True:
            try:
                cfg = load_config()
                if module_cfg(cfg, "patrol")["enabled"] and src_tag():
                    if src_tag() != tag():        # 新しい版が出た(最新を追う)・versions.lock で版が変わった
                        old = _vt(src_tag())
                        if not old or not _vt(tag()) or _vt(tag()) > old or not follow():
                            apply(None, cfg)
                    else:   # Cloudflare Tunnel で公開した・やめたときは、ログイン失敗の数え方を合わせる
                        import modules
                        want = str(env(cfg)["PFS_TRUST_PROXY"])
                        have = ""
                        try:
                            with open(modules.env_path("patrol"), encoding="utf-8") as f:
                                have = next((ln.split("=", 1)[1].strip() for ln in f if ln.startswith("PFS_TRUST_PROXY=")), "")
                        except OSError:
                            pass
                        if have != want:
                            modules.write_env("patrol", env(cfg))
                            modules.compose(None, "patrol", "up", "-d")
            except Exception:  # noqa: BLE001
                pass
            time.sleep(300)
    threading.Thread(target=loop, daemon=True).start()

    def watch():
        # Patrol の管理者画面の「更新」ボタン(data/app/update/request)を 10 秒ごとに見る
        while True:
            try:
                if module_cfg(load_config(), "patrol")["enabled"]:
                    handle_request()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(10)
    threading.Thread(target=watch, daemon=True).start()
