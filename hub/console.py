"""保守用コマンド窓: 複数行のコマンドを 1 行ずつ順に実行し、結果を表示する(root 権限)。

- 1 つの bash で順に実行するので、cd や変数は次の行へ引き継がれる
- 行末が「\\」の行は次の行とつなげる。空行と「#」で始まる行は飛ばす
- 入力を待つコマンドは使えない(標準入力は空)。apt は -y を付ける
"""
import os
import re
import shlex
import signal
import subprocess
import threading
import time

STATE = {"proc": None, "lines": [], "state": "idle", "started": None, "rc": None}
_lock = threading.Lock()
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\r")
MAX_LINES = 5000


def _push(line):
    STATE["lines"].append(ANSI.sub("", line.rstrip("\n")))
    if len(STATE["lines"]) > MAX_LINES:
        del STATE["lines"][: len(STATE["lines"]) - MAX_LINES]


def build_script(text, stop_on_error):
    joined, buf = [], ""
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw.endswith("\\"):
            buf += raw[:-1] + " "
            continue
        line = (buf + raw).strip()
        buf = ""
        if line and not line.startswith("#"):
            joined.append(line)
    parts = ["cd /root"]
    for line in joined:
        parts.append(f"printf '%s\\n' {shlex.quote('$ ' + line)}")
        parts.append(line)
        if stop_on_error:
            parts.append('__rc=$?; if [ $__rc -ne 0 ]; then echo "[終了コード $__rc のため、ここで止めました]"; exit $__rc; fi')
    return "\n".join(parts) + "\n", len(joined)


def run(text, stop_on_error=True):
    with _lock:
        if STATE["state"] == "running":
            raise RuntimeError("実行中です。止めるか終わるのを待ってください")
        script, n = build_script(text, stop_on_error)
        if n == 0:
            raise RuntimeError("実行するコマンドがありません")
        env = dict(os.environ, HOME="/root", TERM="dumb", DEBIAN_FRONTEND="noninteractive",
                   SYSTEMD_PAGER="", PAGER="cat", LANG="C.UTF-8")
        p = subprocess.Popen(["bash", "-c", script], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, errors="replace", env=env,
                             start_new_session=True)
        STATE.update(proc=p, lines=[], state="running", started=time.time(), rc=None)

    def reader():
        for line in p.stdout:
            _push(line)
        rc = p.wait()
        _push(f"[完了 終了コード {rc}]" if rc == 0 else f"[終了コード {rc}]")
        STATE.update(state="done", rc=rc, proc=None)
    threading.Thread(target=reader, daemon=True).start()


def stop():
    p = STATE.get("proc")
    if p and p.poll() is None:
        try:
            os.killpg(p.pid, signal.SIGTERM)
            time.sleep(1)
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        _push("[止めました]")


def status(since=0):
    lines = STATE["lines"]
    since = max(0, min(int(since), len(lines)))
    return {"state": STATE["state"], "rc": STATE["rc"], "total": len(lines), "lines": lines[since:]}
