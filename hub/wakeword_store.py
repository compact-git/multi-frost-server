"""呼びかけ言葉の一覧と学習の管理(標準ライブラリだけ。管理画面と常駐プログラムの両方から使う)。

学習は管理画面とは別の systemd のユニット(mfs-ww-train)で動かすので、ブラウザを閉じても、
管理画面を更新・再起動しても止まらない。止めるのは「中断」を押したときだけ。
Pi の再起動などで途中で止まった場合は、見張りが続きから再開する。
"""
import json
import os
import re
import shutil
import subprocess
import time
import uuid

from core import KIT_DIR, data_root, load_config, save_config

PRESETS = ["フロスト", "キット", "セバスチャン", "アスラーダ"]   # 「ジャービス」は英語の Hey Jarvis があるので外した
BUILTIN = [{"id": "builtin:hey_jarvis", "name": "Hey Jarvis(英語・すぐ使える)", "phrase": "Hey Jarvis", "kind": "builtin"}]
UNIT = "mfs-ww-train"
TRAIN = os.path.join(KIT_DIR, "tools", "mfs-ww-train")
PY = "/opt/mfs-assistant/bin/python"


def base_dir(cfg=None):
    return os.path.join(data_root(cfg, "assistant"), "assistant")


def model_dir(ident, cfg=None):
    if not re.fullmatch(r"[a-z0-9-]{3,40}", ident or ""):
        raise RuntimeError("呼びかけ言葉の指定が正しくありません")
    return os.path.join(base_dir(cfg), "wakewords", ident)


def _list(cfg):
    lst = cfg.setdefault("assistant_wakewords", [])
    # 候補から外した言葉:学習済み・録音ありなら自分で登録した言葉として残し、何もなければ一覧から外す
    for w in [x for x in lst if x.get("preset") and x.get("phrase") not in PRESETS]:
        d = model_dir(w["id"], cfg)
        if os.path.exists(os.path.join(d, "model.npz")) or os.path.isdir(os.path.join(d, "user")):
            w.pop("preset", None)
        else:
            lst.remove(w)
            st = cfg.get("modules", {}).get("assistant", {}).get("settings", {})
            if st.get("wakeword") == w["id"]:
                st["wakeword"] = "builtin:hey_jarvis"
    have = {x.get("phrase") for x in lst if x.get("preset")}
    ids = {x.get("id") for x in lst}
    for i, p in enumerate(PRESETS):
        if p not in have:
            pid = f"preset-{i + 1}"
            while pid in ids:
                pid += "x"
            lst.append({"id": pid, "name": p, "phrase": p, "preset": True})
            ids.add(pid)
    # 候補は決まった順に、自分で登録した言葉はその後に
    order = {p: i for i, p in enumerate(PRESETS)}
    lst.sort(key=lambda x: (0, order[x["phrase"]]) if x.get("preset") else (1, 0))
    return lst


def progress(ident, cfg=None):
    try:
        with open(os.path.join(model_dir(ident, cfg), "progress.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def unit_active():
    r = subprocess.run(["systemctl", "is-active", UNIT], capture_output=True, text=True)
    return r.stdout.strip() in ("active", "activating")


def timer_active():
    r = subprocess.run(["systemctl", "is-active", UNIT + ".timer"], capture_output=True, text=True)
    return r.stdout.strip() == "active"


def listing(cfg=None):
    cfg = cfg or load_config()
    lst = _list(cfg)
    run = cfg.get("assistant_training") or {}
    out = list(BUILTIN)
    for w in lst:
        d = model_dir(w["id"], cfg)
        ready = os.path.exists(os.path.join(d, "model.npz"))
        p = progress(w["id"], cfg)
        st = "ready" if ready else "none"
        if run.get("id") == w["id"]:
            st = "training" if unit_active() else ("scheduled" if timer_active() else ("paused" if not ready else st))
        elif p.get("error") and not ready:
            st = "error"
        out.append({**w, "kind": "preset" if w.get("preset") else "custom", "state": st,
                    "percent": p.get("percent", 0), "step": p.get("step", ""), "error": p.get("error", ""),
                    "eta": p.get("eta", ""), "user_samples": len(user_samples(w["id"], cfg))})
    return out


def user_samples(ident, cfg=None):
    d = os.path.join(model_dir(ident, cfg), "user")
    try:
        return sorted(f for f in os.listdir(d) if f.endswith((".wav", ".webm", ".ogg")))
    except FileNotFoundError:
        return []


def add(name, phrase):
    phrase = re.sub(r"\s+", " ", (phrase or "").strip())
    if not 2 <= len(phrase) <= 30:
        raise RuntimeError("呼びかけ言葉は 2〜30 文字で入れてください")
    cfg = load_config()
    lst = _list(cfg)
    ident = "ww-" + uuid.uuid4().hex[:8]
    lst.append({"id": ident, "name": (name or "").strip()[:30] or phrase, "phrase": phrase})
    save_config(cfg)
    return ident


def rename(ident, name):
    cfg = load_config()
    for w in _list(cfg):
        if w["id"] == ident:
            w["name"] = (name or "").strip()[:30] or w["phrase"]
    save_config(cfg)


def remove(ident):
    cfg = load_config()
    if (cfg.get("assistant_training") or {}).get("id") == ident:
        cancel()
    lst = _list(cfg)
    w = next((x for x in lst if x["id"] == ident), None)
    if not w:
        return
    shutil.rmtree(model_dir(ident, cfg), ignore_errors=True)
    if not w.get("preset"):
        lst.remove(w)
    cfg = load_config()
    cfg["assistant_wakewords"] = lst
    st = cfg.get("modules", {}).get("assistant", {}).get("settings", {})
    if st.get("wakeword") == ident:
        st["wakeword"] = "builtin:hey_jarvis"
    save_config(cfg)


def save_user_sample(ident, data, ext="webm"):
    d = os.path.join(model_dir(ident), "user")
    os.makedirs(d, exist_ok=True)
    if len(user_samples(ident)) >= 30:
        raise RuntimeError("録音は 30 回までです")
    name = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4] + "." + ext
    with open(os.path.join(d, name), "wb") as f:
        f.write(data)
    return len(user_samples(ident))


def start(ident, when="now"):
    """学習を始める(when: now / night)。別のユニットで動かす。"""
    if unit_active() or timer_active():
        raise RuntimeError("ほかの呼びかけ言葉を学習中です。終わるか中断してから始めてください")
    cfg = load_config()
    w = next((x for x in _list(cfg) if x["id"] == ident), None)
    if not w:
        raise RuntimeError("その呼びかけ言葉はありません")
    if not os.path.exists(PY):
        raise RuntimeError("先に AI アシスタントを ON にしてください")
    d = model_dir(ident, cfg)
    os.makedirs(d, exist_ok=True)
    cfg["assistant_training"] = {"id": ident, "started": time.time(), "when": when}
    save_config(cfg)
    args = ["systemd-run", f"--unit={UNIT}", "--collect", "--property=Nice=15", "--property=IOSchedulingClass=idle",
            f"--setenv=MFS_KIT_DIR={KIT_DIR}"]
    if when == "night":
        args += ["--on-calendar=*-*-* 01:00:00", "--timer-property=Persistent=false"]
    args += [PY, TRAIN, "--dir", d, "--phrase", w["phrase"], "--base", base_dir(cfg)]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        cfg = load_config()
        cfg.pop("assistant_training", None)
        save_config(cfg)
        raise RuntimeError("学習を始められませんでした: " + (r.stderr or r.stdout)[-200:])
    return listing()


def cancel():
    subprocess.run(["systemctl", "stop", UNIT + ".timer", UNIT], capture_output=True)
    subprocess.run(["systemctl", "reset-failed", UNIT], capture_output=True)
    cfg = load_config()
    cfg.pop("assistant_training", None)
    save_config(cfg)


def watch():
    """見張り(1 分ごと):学習中だったのに止まっていたら(Pi の再起動など)、続きから再開する。終わっていれば片付ける。"""
    cfg = load_config()
    run = cfg.get("assistant_training")
    if not run or unit_active() or timer_active():
        return
    ident = run["id"]
    p = progress(ident, cfg)
    if p.get("done") or p.get("error") or os.path.exists(os.path.join(model_dir(ident, cfg), "model.npz")):
        cfg.pop("assistant_training", None)
        save_config(cfg)
        return
    if run.get("restarts", 0) >= 3:
        cfg.pop("assistant_training", None)
        save_config(cfg)
        return
    run["restarts"] = run.get("restarts", 0) + 1
    save_config(cfg)
    w = next((x for x in _list(cfg) if x["id"] == ident), None)
    if w:
        subprocess.run(["systemd-run", f"--unit={UNIT}", "--collect", "--property=Nice=15",
                        f"--setenv=MFS_KIT_DIR={KIT_DIR}", PY, TRAIN, "--dir", model_dir(ident, cfg),
                        "--phrase", w["phrase"], "--base", base_dir(cfg)], capture_output=True)


def import_model(ident, data):
    """Colab などで作ったモデル(model.npz)を取り込む。"""
    import io
    import zipfile
    if not data.startswith(b"PK"):
        raise RuntimeError("model.npz ではないようです")
    zipfile.ZipFile(io.BytesIO(data)).namelist()   # 壊れていないか
    d = model_dir(ident)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "model.npz"), "wb") as f:
        f.write(data)
    cfg = load_config()
    w = next((x for x in _list(cfg) if x["id"] == ident), {})
    with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"phrase": w.get("phrase", ident), "threshold": 0.6, "imported": True}, f, ensure_ascii=False)
