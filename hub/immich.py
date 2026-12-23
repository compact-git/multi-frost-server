"""写真・動画のバックアップ:Immich。

スマホのアプリから写真・動画を自動でバックアップし、Google フォトのように見る・探す。
- 写真・動画は保存先(機能ごとに選べる)の immich フォルダ、データベースは Pi の中(/var/lib/multi-frost-server/immich)
- AI(顔の見分け・言葉での検索)は、メモリ 4GB 以上の Pi では初期値 ON、4GB 未満では OFF(利用者の決定)
- NAS にすでにある写真のフォルダを「外部ライブラリ」として読むだけで見せられる(/external)
"""
import os
import secrets

from core import STATE_DIR, VERSIONS, data_root, load_config, module_cfg, save_config

DIR = os.path.join(STATE_DIR, "immich")
PORT = 2283
ML_MIN_MB = 3500          # これ以上(4GB のモデル以上)なら AI を初期値で入れる。4GB の Pi は 3.7GB ほどに見える
DEFAULTS = {"ml": "", "external": ""}


def _mem_mb():
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for ln in f:
                if ln.startswith("MemTotal:"):
                    return int(ln.split()[1]) // 1024
    except OSError:
        pass
    return 0


def settings(cfg=None):
    s = module_cfg(cfg or load_config(), "immich")["settings"]
    return {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS}}


def ml_default():
    return _mem_mb() >= ML_MIN_MB


def ml_on(cfg=None):
    v = settings(cfg)["ml"]
    if v in ("on", "off"):
        return v == "on"
    return ml_default()


def upload_dir(cfg=None):
    return os.path.join(data_root(cfg, "immich"), "immich")


def external_dir(cfg=None):
    e = (settings(cfg)["external"] or "").strip()
    return e if e and os.path.isabs(e) else ""


def compose_files(base):
    files = [os.path.join(base, "compose.yml")]
    if ml_on():
        files.append(os.path.join(base, "ml.yml"))
    return files


def ensure_password(cfg):
    m = module_cfg(cfg, "immich")["settings"]
    if not m.get("db_password"):
        m["db_password"] = secrets.token_hex(16)   # 英数字だけ(公式の注意どおり)
        save_config(cfg)
    return m["db_password"]


def env(cfg):
    s = module_cfg(cfg, "immich")["settings"]
    mem = _mem_mb()
    ext = external_dir(cfg) or os.path.join(DIR, "no-external")
    return {
        "IMMICH_VERSION": VERSIONS.get("IMMICH_VERSION", "v4"),
        "IMMICH_DB_IMAGE": VERSIONS.get("IMMICH_DB_IMAGE", ""),
        "IMMICH_REDIS_IMAGE": VERSIONS.get("IMMICH_REDIS_IMAGE", ""),
        "IMMICH_DB_PASSWORD": s.get("db_password", ""),
        "IMMICH_UPLOAD": upload_dir(cfg),
        "IMMICH_EXTERNAL": ext,
        "IMMICH_ML": "true" if ml_on(cfg) else "false",
        "IMMICH_DB_STORAGE": "SSD",
        # メモリの上限(ほかの機能と一緒に動くので、Pi のメモリに合わせて控えめに)
        "IMMICH_SERVER_MEM": "1536m" if mem >= 7000 else "1g",
        "IMMICH_ML_MEM": "2g" if mem >= 7000 else "1536m",
    }


def apply(job, cfg):
    import modules
    ensure_password(cfg)
    cfg = load_config()
    for d in (upload_dir(cfg), os.path.join(DIR, "postgres"), os.path.join(DIR, "model-cache"), os.path.join(DIR, "cache"),
              os.path.join(DIR, "no-external")):
        os.makedirs(d, exist_ok=True)
    if not ml_on(cfg):
        job.write("AI(顔の見分け・言葉での検索)は使わない設定です(メモリ 4GB 未満の Pi の初期値。設定で ON にできます)")
    modules.write_env("immich", {**modules.common_env(cfg, "immich"), **env(cfg)})
    job.write("Immich を起動します(はじめはイメージの取得に数分〜十数分かかります)")
    rc = modules.compose(job, "immich", "up", "-d", "--remove-orphans")
    if rc and rc[0] != 0:
        raise RuntimeError("Immich を起動できませんでした(コンテナのログを見てください)")
    job.write(f"http://<Pi>:{PORT}/ を開いて、はじめに管理者のアカウントを作ってください")


def status(cfg=None):
    cfg = cfg or load_config()
    return {"port": PORT, "ml": ml_on(cfg), "ml_default": ml_default(), "ml_setting": settings(cfg)["ml"],
            "mem_mb": _mem_mb(), "upload": upload_dir(cfg), "external": external_dir(cfg),
            "version": VERSIONS.get("IMMICH_VERSION", "")}


def refresh_on_start(cfg):
    """管理画面の起動時:キットの更新で Immich の版やデータベースのイメージが変わっていたら、作り直す
    (例: v0.9.103 で v2.7.5 → v4.0.1、Postgres 14 → 19)。"""
    import modules
    try:
        with open(modules.env_path("immich"), encoding="utf-8") as f:
            have = dict(l.rstrip("\n").split("=", 1) for l in f if "=" in l)
    except FileNotFoundError:
        return
    want = env(cfg)
    if all(have.get(k) == want.get(k) for k in ("IMMICH_VERSION", "IMMICH_DB_IMAGE", "IMMICH_REDIS_IMAGE")):
        return
    from core import start_job

    def run(job):
        job.write(f"Immich を {have.get('IMMICH_VERSION', '?')} から {want['IMMICH_VERSION']} に更新します。"
                  "データベースの移し替えがあるときは、数分かかることがあります")
        apply(job, load_config())
    start_job("immich:update", run)
