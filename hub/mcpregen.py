"""マイクラのワールドの事前生成(Chunky)。

歩いたときにその場で地形を作ると Pi では固まりやすいので、人がいないあいだに Chunky で先に作っておく。
- 中心は (0, 0)、形は四角。半径は設定(既定 4,000 ブロック)
- 人が入ってきたら一時停止、いなくなって 2 分たったら続きから
- ワールドの端(ワールドボーダー)は既定では作らない(配信者が「端を広げる」ことを分かっていなくても困らないように)。
  そのかわり、誰かが事前生成の範囲の外へ出たら覚えておき、誰もいないときにその分を作り足す(上限 MAX_RADIUS)
- 端を作る設定のときは、事前生成と同じ大きさのワールドボーダーを置く
"""
import json
import math
import os
import re
import time

from core import load_config, module_cfg

import minecraft

FILE = os.path.join(minecraft.STATE, "pregen.json")
RADII = [2000, 3000, 4000, 6000, 8000]
DEFAULT_RADIUS = 4000
MAX_RADIUS = 8000           # 作り足しの上限(半径 8,000 = 約 100 万チャンク。これより先はその場で作る)
MARGIN = 300                # 範囲の端からこれより内側まで来たら「外に出そう」とみなす
STEP = 1000                 # 作り足すときの刻み
IDLE_SEC = 120              # 人がいなくなってから続きを始めるまで
POS_EVERY = 60              # 人がいるとき、場所を見る間隔
NO_BORDER = 59999968        # 端を外すとき(マイクラの既定の大きさ。直径)


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(d):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, FILE)


def conf(cfg=None):
    s = minecraft.settings(cfg)
    try:
        r = int(s.get("pregen_radius") or DEFAULT_RADIUS)
    except (TypeError, ValueError):
        r = DEFAULT_RADIUS
    r = max(500, min(r, MAX_RADIUS))
    return {"on": bool(s.get("pregen", True)), "radius": r, "border": bool(s.get("border", False))}


def wanted_radius(cfg=None):
    """作っておきたい半径(設定の半径か、範囲の外へ出た人がいたときに広げた半径の大きいほう)。"""
    c = conf(cfg)
    if c["border"]:
        return c["radius"]
    return max(c["radius"], int(_load().get("grow_to") or 0))


class NoChunky(Exception):
    """Chunky がまだ入っていない(設定を変えたあと、再起動前)。"""


def _progress():
    """(進み具合 %, 残り時間の文字, 速さ cps) か、動いていなければ None。"""
    out = minecraft.rcon("chunky progress")[0]
    if re.search(r"unknown|incomplete command", out, re.I):
        raise NoChunky()
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", out)
    if not m:
        return None
    eta = re.search(r"ETA:?\s*([0-9:]+)", out)
    rate = re.search(r"([0-9.]+)\s*cps", out)
    return float(m.group(1)), (eta.group(1) if eta else ""), (float(rate.group(1)) if rate else 0.0)


def _start(radius):
    minecraft.rcon("chunky world world", "chunky shape square", "chunky center 0 0",
                   f"chunky radius {int(radius)}", "chunky start", "chunky confirm")
    # 前の作業が残っていると start は「確認して」と返すので confirm で新しく始める(作ってあるチャンクは飛ばす)


def _border(c):
    if c["border"]:
        minecraft.rcon("worldborder center 0 0", f"worldborder set {int(c['radius']) * 2}")
    else:
        minecraft.rcon(f"worldborder set {NO_BORDER}")


def _far_point(names):
    """オーバーワールドにいる人のうち、中心から(四角で)いちばん遠い距離。"""
    far = 0
    for n in names:
        try:
            dim, pos = minecraft.rcon(f"data get entity {n} Dimension", f"data get entity {n} Pos")
        except RuntimeError:
            return far
        if "overworld" not in dim:
            continue
        nums = re.findall(r"(-?\d+(?:\.\d+)?)d", pos)
        if len(nums) >= 3:
            far = max(far, abs(float(nums[0])), abs(float(nums[2])))
    return int(far)


def tick(cfg):
    """minecraft.start() のループから 30 秒ごとに呼ぶ。"""
    c = conf(cfg)
    d = _load()
    now = time.time()
    o = minecraft.online()
    if o is None:                       # サーバーが止まっている・起動中
        d["server"] = "down"
        _save(d)
        return
    d["server"] = "up"
    # ワールドの端(設定が変わったときだけ送る)
    bkey = f"{c['border']}:{c['radius']}"
    if d.get("border_applied") != bkey:
        try:
            _border(c)
            d["border_applied"] = bkey
        except RuntimeError:
            pass
    if not c["on"]:
        if d.get("phase") in ("running",):
            try:
                minecraft.rcon("chunky pause")
            except RuntimeError:
                pass
        d["phase"] = "off"
        _save(d)
        return
    want = wanted_radius(cfg)
    if d.get("phase") in ("off", "no_plugin") or (d.get("phase") == "done" and int(d.get("done_radius") or 0) < want):
        d["phase"] = "todo"
    d.setdefault("phase", "todo")
    people = o["count"]
    if people:
        d["last_people"] = now
        # 範囲の外へ出そうな人がいるか(端を作らないときだけ)
        if not c["border"] and now - float(d.get("pos_at") or 0) >= POS_EVERY:
            d["pos_at"] = now
            far = _far_point(o["players"])
            if far:
                d["far"] = max(int(d.get("far") or 0), far)
                have = max(int(d.get("done_radius") or 0), int(d.get("radius") or 0), c["radius"])
                if far > have - MARGIN and have < MAX_RADIUS:
                    grow = min(MAX_RADIUS, int(math.ceil((far + STEP) / STEP) * STEP))
                    if grow > int(d.get("grow_to") or 0):
                        d["grow_to"] = grow
                        d["outside_at"] = now
    idle = not people and now - float(d.get("last_people") or 0) >= IDLE_SEC
    try:
        prog = _progress()
        if d["phase"] == "todo":
            if idle:
                _start(want)
                d.update(phase="running", radius=want, started=now, pct=0.0, tries=0)
        elif d["phase"] == "running":
            if people:
                minecraft.rcon("chunky pause")
                d["phase"] = "paused"
            elif prog:
                d["pct"], d["eta"], d["cps"] = prog
                d["tries"] = 0
            else:                        # 動いていない = 終わった・サーバーが再起動した
                if float(d.get("pct") or 0) >= 98:
                    d.update(phase="done", done_radius=int(d.get("radius") or want), done_at=now, pct=100.0, eta="")
                else:
                    d["tries"] = int(d.get("tries") or 0) + 1
                    if d["tries"] <= 2:
                        minecraft.rcon("chunky continue")
                    else:                # 続きが無い = 最初から(作ってあるチャンクは飛ばすので速い)
                        _start(int(d.get("radius") or want))
                        d["tries"] = 0
        elif d["phase"] == "paused":
            if idle:
                minecraft.rcon("chunky continue")
                d["phase"] = "running"
                d["tries"] = 0
    except NoChunky:
        d["phase"] = "no_plugin"
    except RuntimeError:
        pass
    _save(d)


def status(cfg=None):
    c = conf(cfg)
    d = _load()
    have = int(d.get("done_radius") or 0)
    st = {**c, "phase": d.get("phase", "todo" if c["on"] else "off"), "pct": d.get("pct", 0),
          "eta": d.get("eta", ""), "cps": d.get("cps", 0), "working_radius": d.get("radius") or c["radius"],
          "done_radius": have, "want": wanted_radius(cfg), "max_radius": MAX_RADIUS}
    if not c["border"] and d.get("outside_at") and time.time() - float(d["outside_at"]) < 7 * 86400 \
            and int(d.get("grow_to") or 0) > have:
        st["outside"] = {"far": d.get("far"), "grow_to": d.get("grow_to")}
    if not c["border"] and int(d.get("far") or 0) > MAX_RADIUS:
        st["beyond_max"] = True
    return st


def reset_grow():
    """設定の半径を変えたときは、作り足しの記録を消す(作ってある範囲はそのまま)。"""
    d = _load()
    d.pop("grow_to", None)
    d.pop("outside_at", None)
    d.pop("far", None)
    _save(d)
