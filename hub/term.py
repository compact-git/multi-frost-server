"""管理画面のターミナル(SSH の代わり)。

Pi の一般ユーザーとしてログインした端末(PTY)を、WebSocket でブラウザの xterm.js につなぐ。
入力を待つコマンド・sudo・su・nano なども、そのまま使える。
開くたびに管理パスワードが必要(1回だけ使える合言葉を発行し、30秒以内に WebSocket でつなぐ)。
"""
import base64
import errno
import fcntl
import hashlib
import json
import os
import pty
import pwd
import secrets
import select
import signal
import struct
import termios
import threading
import time

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
TOKENS = {}          # 合言葉 → (ユーザー名, 期限)
_lock = threading.Lock()


def users():
    """ログインできる一般ユーザー(UID 1000〜59999、シェルあり)。"""
    res = []
    for u in sorted(pwd.getpwall(), key=lambda x: x.pw_uid):
        if 1000 <= u.pw_uid < 60000 and u.pw_shell.endswith(("bash", "sh", "zsh", "fish")):
            res.append(u.pw_name)
    return res


def issue(user):
    if user not in users():
        raise RuntimeError("そのユーザーではログインできません")
    tok = secrets.token_urlsafe(24)
    with _lock:
        now = time.time()
        for k in [k for k, v in TOKENS.items() if v[1] < now]:
            TOKENS.pop(k, None)
        TOKENS[tok] = (user, now + 30)
    return tok


def take(tok):
    with _lock:
        v = TOKENS.pop(tok or "", None)
    if not v or v[1] < time.time():
        return None
    return v[0]


# ---------------------------------------------------------------- WebSocket(最小限)
class WS:
    def __init__(self, rfile, wfile):
        self.r, self.w = rfile, wfile
        self.wlock = threading.Lock()
        self.closed = False

    @staticmethod
    def accept_key(key):
        return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()

    def _read(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.r.read(n - len(buf))
            if not chunk:
                raise ConnectionError("closed")
            buf += chunk
        return buf

    def recv(self):
        """(opcode, data) を返す。分割されたフレームはつなげる。"""
        msg, first_op = b"", None
        while True:
            b1, b2 = self._read(2)
            fin, op = b1 & 0x80, b1 & 0x0F
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._read(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._read(8))[0]
            if ln > 4 * 1024 * 1024:
                raise ConnectionError("too large")
            mask = self._read(4) if b2 & 0x80 else None
            data = bytearray(self._read(ln))
            if mask:
                for i in range(len(data)):
                    data[i] ^= mask[i % 4]
            if op == 9:                      # ping → pong
                self.send(bytes(data), 10)
                continue
            if op == 10:
                continue
            if op == 8:
                return 8, bytes(data)
            if op != 0:
                first_op = op
            msg += data
            if fin:
                return first_op or 2, bytes(msg)

    def send(self, data, op=2):
        if self.closed:
            return
        if isinstance(data, str):
            data = data.encode()
        n = len(data)
        head = bytes([0x80 | op])
        if n < 126:
            head += bytes([n])
        elif n < 65536:
            head += bytes([126]) + struct.pack(">H", n)
        else:
            head += bytes([127]) + struct.pack(">Q", n)
        with self.wlock:
            try:
                self.w.write(head + data)
                self.w.flush()
            except OSError:
                self.closed = True

    def close(self):
        self.send(b"", 8)
        self.closed = True


# ---------------------------------------------------------------- 端末
def _set_size(fd, cols, rows):
    cols, rows = max(10, min(500, int(cols))), max(3, min(300, int(rows)))
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


LOGIN_CMDS = [
    ("login", lambda u: ["/bin/login", "-f", u]),        # ふつうのログイン(お知らせ表示など、SSH と同じ)
    ("runuser", lambda u: ["/usr/sbin/runuser", "-l", u]),  # login が使えない環境の代わり
    ("su", lambda u: ["/bin/su", "-", u]),
]
LAST = []   # 直近のうまくいかなかった理由(管理画面のログに出す)


def _spawn(cmd):
    pid, fd = pty.fork()
    if pid == 0:   # 子: その一般ユーザーでログイン(パスワードは管理画面で確認済み)
        env = {"TERM": "xterm-256color", "LANG": os.environ.get("LANG", "C.UTF-8"), "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"}
        try:
            os.execve(cmd[0], cmd, env)
        except OSError as e:
            os.write(2, f"exec {cmd[0]}: {e}\r\n".encode())
        os._exit(127)
    return pid, fd


def _reap(pid, wait=2.0):
    end = time.time() + wait
    while time.time() < end:
        try:
            p, st = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            return None
        if p:
            return os.waitstatus_to_exitcode(st)
        time.sleep(0.05)
    return None


def serve(ws, user, cols=100, rows=30):
    cur = {"pid": None, "fd": None}
    state = {"done": False}

    def run_attempts():
        for i, (name, mk) in enumerate(LOGIN_CMDS):
            if ws.closed:
                return
            pid, fd = _spawn(mk(user))
            cur.update(pid=pid, fd=fd)
            _set_size(fd, cols, rows)
            t0, got = time.time(), b""
            early = {"code": None}
            while not ws.closed:
                r, _, _ = select.select([fd], [], [], 1.0)
                if not r:
                    continue
                try:
                    data = os.read(fd, 65536)
                except OSError as e:
                    if e.errno == errno.EIO:
                        # login は起動直後に端末を一度切り離す(vhangup)ため、一瞬だけ EIO になる。
                        # 子がまだ動いていれば、少し待って読み直す
                        try:
                            wp, wst = os.waitpid(pid, os.WNOHANG)
                            alive = wp == 0
                            if not alive:
                                early["code"] = os.waitstatus_to_exitcode(wst)
                        except ChildProcessError:
                            alive = False
                        if alive and time.time() - t0 < 10:
                            time.sleep(0.1)
                            continue
                        break
                    raise
                if not data:
                    break
                if len(got) < 4096:
                    got += data
                ws.send(data, 2)
            code = _reap(pid)
            if code is None:
                code = early["code"]
            try:
                os.close(fd)
            except OSError:
                pass
            quick = time.time() - t0 < 3
            if ws.closed:
                return
            if quick and i + 1 < len(LOGIN_CMDS):   # すぐに終わった = ログインできなかった。次の方法を試す
                why = f"{name} がすぐに終了しました(終了コード {code})"
                LAST.append(f"{time.strftime('%H:%M:%S')} {user}: {why}: {got[-300:].decode('utf-8', 'replace').strip()}")
                del LAST[:-20]
                ws.send(json.dumps({"t": "info", "msg": why + "。別の方法でログインします"}, ensure_ascii=False), 1)
                continue
            if quick:
                ws.send(json.dumps({"t": "error", "msg": f"ログインできませんでした({name} 終了コード {code})"}, ensure_ascii=False), 1)
            return

    def pump():
        try:
            run_attempts()
        except Exception as e:  # noqa: BLE001
            ws.send(json.dumps({"t": "error", "msg": f"端末の読み取りでエラー: {e}"}, ensure_ascii=False), 1)
        finally:
            state["done"] = True
            ws.send(json.dumps({"t": "exit"}), 1)
            ws.close()

    th = threading.Thread(target=pump, daemon=True)
    th.start()
    try:
        while not ws.closed:   # ブラウザの入力 → 端末
            op, data = ws.recv()
            if op == 8:
                break
            fd = cur["fd"]
            if fd is None:
                continue
            try:
                if op == 1:
                    try:
                        m = json.loads(data.decode("utf-8", "replace"))
                    except json.JSONDecodeError:
                        continue
                    if m.get("t") == "in":
                        os.write(fd, m.get("d", "").encode("utf-8"))
                    elif m.get("t") == "resize":
                        cols, rows = m.get("cols", 100), m.get("rows", 30)
                        _set_size(fd, cols, rows)
                else:
                    os.write(fd, data)
            except OSError:
                pass     # 切り替え中など
    except (ConnectionError, OSError):
        pass
    finally:
        ws.closed = True
        pid = cur["pid"]
        if pid:
            try:
                os.killpg(os.getpgid(pid), signal.SIGHUP)
            except OSError:
                pass
            if _reap(pid) is None:
                try:
                    os.kill(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
                except OSError:
                    pass
        th.join(timeout=3)
