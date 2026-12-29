#!/usr/bin/env python3
"""Multi Frost Server — 管理 Web UI(Hub)。標準ライブラリのみで動く。

起動: python3 app.py  (既定 0.0.0.0:80、root 権限で動かす)
"""
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core  # noqa: E402
import ddns  # noqa: E402
import health  # noqa: E402
import modules  # noqa: E402
import netcfg  # noqa: E402
import netlink  # noqa: E402
import game  # noqa: E402
import nccloud  # noqa: E402
import minecraft  # noqa: E402
import term  # noqa: E402
import radio  # noqa: E402
import storage  # noqa: E402
import adblock  # noqa: E402
import assistant  # noqa: E402
import audio  # noqa: E402
import family  # noqa: E402
import music  # noqa: E402
import irl  # noqa: E402
import patrol  # noqa: E402
import pitv  # noqa: E402
import assistant_core  # noqa: E402
import wakeword_store  # noqa: E402
import cloud  # noqa: E402
import wifi  # noqa: E402
from core import JOBS, SESSIONS, load_config, module_cfg, save_config, start_job  # noqa: E402

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
COOKIE = "mfs_session"

SETTING_KEYS = {
    "cloud": {"admin_user", "admin_password", "public_host", "show_clouds"},
    "tunnel": {"token", "hosts_json"},
    "radio": {"buffer_sec"},
    "tv": {"encode_mp4", "encode_delete_ts"},
    "audio": {"device", "name", "airplay", "bluetooth", "tv_audio"},
    "music": {"dirs"},
    "patrol": {"dns_forward", "profile", "ai"},
    "immich": {"ml", "external"},
    "irl": {"srtla", "obs_host", "obs_port", "obs_password", "auto_switch", "only_streaming", "scene_live", "scene_low",
            "scene_brb", "low_kbps", "low_sec", "brb_sec", "back_sec", "media_source", "public_host"},
    "adblock": {"password", "upstream", "upstream_custom", "firebog", "custom_lists", "hagezi", "hagezi_tif", "hagezi_popupads", "hagezi_fake",
                "native_amazon", "native_apple", "native_samsung", "native_winoffice", "native_lgwebos", "native_xiaomi",
                "native_tiktok", "native_huawei", "native_roku", "native_vivo", "native_oppo"},
    "game": {"audio_device"},
    "assistant": {"llm", "groq_key", "gemini_key", "groq_model", "gemini_model", "lang_llm", "stt_model",
                  "voice_ja", "voice_en", "mic", "speaker", "wakeword", "threshold", "duck_radio", "follow_sec", "lang", "web_reply",
                  "mail_preset", "smtp_host", "smtp_port", "mail_user", "mail_pass", "mail_to"},
    "minecraft": {"eula", "version", "memory", "motd", "difficulty", "gamemode", "view_distance", "sim_distance",
                  "max_players", "bedrock", "publish", "playit_key", "playit_geyser", "addr_java", "addr_bedrock", "public_name",
                  "backup_daily", "backup_keep", "via", "pregen", "pregen_radius", "border"},
}


class Handler(BaseHTTPRequestHandler):
    server_version = "MultiFrostServer"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------ utils
    def log_message(self, fmt, *args):  # 静かにする
        pass

    def client_ip(self):
        return self.headers.get("CF-Connecting-IP") or self.client_address[0]

    def session(self):
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return c[COOKIE].value if COOKIE in c else None

    def authed(self):
        return SESSIONS.valid(self.session())

    def send_json(self, obj, code=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def err(self, msg, code=400):
        self.send_json({"error": str(msg)}, code)

    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1024 * 1024:
            raise ValueError("too large")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw or b"{}")

    def body_raw(self, limit):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("too large")
        return self.rfile.read(n)

    def send_index(self, page="index.html"):
        """index.html の /static/… に版番号を付けて返す(キットを更新したら必ず新しい画面のファイルを読む)。"""
        with open(os.path.join(STATIC, page), encoding="utf-8") as f:
            html = f.read()
        # 画面の色は、別のファイルにせず <head> に埋め込む(Pi や VPN が遅くて theme.js だけ読めないと、
        # 標準の色に戻り、色のボタンも効かなくなっていた)
        try:
            with open(os.path.join(STATIC, "theme.js"), encoding="utf-8") as f:
                theme = f.read().replace("</script", "<\\/script")
            html = html.replace('<script src="/static/theme.js"></script>', "<script>" + theme + "</script>")
        except OSError:
            pass
        # キットの種類:名前を差し替え、その種類で使わない欄(data-ed)・Pi 専用の欄(data-plat="pi")を隠す
        ed, plat = core.edition(), core.platform()
        b1, b2 = core.EDITIONS[ed]["brand"]
        html = html.replace("<title>Multi Frost Server</title>", f"<title>{core.kit_name()}</title>")
        html = html.replace("<span>Multi Frost <b>Server</b></span>", f"<span>{b1} <b>{b2}</b></span>")
        css = f'[data-ed]:not([data-ed~="{ed}"]){{display:none!important}}'
        if plat != "pi":
            css += '[data-plat="pi"]{display:none!important}'
        html = html.replace("</head>", f'<style>{css}</style><script>window.MFS_ED="{ed}";window.MFS_PLAT="{plat}";'
                                       f'window.MFS_NAME="{core.kit_name()}";</script></head>', 1)
        v = re.sub(r"[^\w.-]", "", str(core.VERSIONS.get("KIT_VERSION") or "0"))
        html = re.sub(r'((?:src|href)="/static/[^"?]+\.(?:js|css))"', rf'\1?v={v}"', html)
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, ctype=None, download_name=None):
        size = os.path.getsize(path)
        ctype = ctype or mimetypes.guess_type(path)[0] or "application/octet-stream"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        code = 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else end
                else:
                    start = max(0, size - int(m.group(2)))
                code = 206
        end = min(end, size - 1)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if path.startswith(STATIC):
            # 画面のファイルは毎回確かめさせる(更新後に古い画面が残ると、ボタンや欄が出ないことがある。
            # Cloudflare Tunnel 経由だと Cloudflare にも残るため)
            self.send_header("Cache-Control", "no-cache")
        if download_name:
            from urllib.parse import quote
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(download_name)}")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(256 * 1024, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    # ------------------------------------------------------------ ターミナル(WebSocket)
    def term_ws(self, q):
        # 合言葉(管理パスワード確認後に発行、1回限り・30秒)と、同じサイトからの接続かを確かめる
        if self.headers.get("Upgrade", "").lower() != "websocket" or not self.headers.get("Sec-WebSocket-Key"):
            return self.err("websocket only", 400)
        origin = urlparse(self.headers.get("Origin", "")).netloc
        problem = None
        if not origin or origin != self.headers.get("Host", ""):
            problem = f"別のサイトからの接続は受け付けません(Origin: {origin or 'なし'} / Host: {self.headers.get('Host', '')})"
        user = None if problem else term.take(q.get("token"))
        if not problem and not user:
            problem = "接続の合言葉が使えませんでした(30秒を過ぎたか、使用済み)。もう一度、管理パスワードを入れて接続してください"
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", term.WS.accept_key(self.headers["Sec-WebSocket-Key"]))
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True
        ws = term.WS(self.rfile, self.wfile)
        if problem:    # 理由を画面に出してから閉じる(HTTP のエラーのままだとブラウザが理由を見せないため)
            sys.stderr.write(f"terminal: refused: {problem}\n")
            ws.send(json.dumps({"t": "error", "msg": problem}, ensure_ascii=False), 1)
            ws.close()
            return
        try:
            term.serve(ws, user, q.get("cols", 100), q.get("rows", 30))
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"terminal: error: {e!r}\n")
            ws.send(json.dumps({"t": "error", "msg": f"端末を開けませんでした: {e}"}, ensure_ascii=False), 1)
            ws.close()

    def route_family(self, method, p, q):
        if not family.allowed(self):
            if p == "/family":
                body = ("<!DOCTYPE html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                        "<title>Multi Frost Server</title><body style='font-family:sans-serif;padding:24px'>"
                        "<p>このページは、家の Wi-Fi・LAN(または VPN)につないでいるときだけ開けます。</p>").encode()
                self.send_response(403)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                return self.wfile.write(body)
            return self.err("家の中からだけ使えます", 403)
        hide = set(family.settings()["hide"])
        need = lambda fid: fid not in hide   # noqa: E731
        if method == "GET":
            if p == "/family":
                return self.send_index("family.html")
            if p == "/api/family/state":
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0] if not (self.headers.get("Host") or "").startswith("[") \
                    else (self.headers.get("Host") or "").split("]")[0] + "]"
                if not family.hostname_ok(host):
                    host = family._lan_ip()
                return self.send_json(family.state(self, host))
            if p.startswith("/api/family/radio/") and need("radio") and module_cfg(load_config(), "radio")["enabled"]:
                sub = p[len("/api/family/radio/"):]
                if sub == "stations":
                    return self.send_json(radio.stations())
                if sub == "programs":
                    return self.send_json(radio.programs(q.get("station", ""), q.get("date")))
                if sub == "recordings":
                    return self.send_json(radio.recordings())
                if sub == "local":
                    st = radio.local_status()
                    return self.send_json({k: st[k] for k in ("playing", "what", "volume", "game_on")})
                m = re.fullmatch(r"live/([A-Z0-9\-_]+)", sub)
                if m:
                    return self.stream_live(m.group(1), q.get("fmt", "mp3"))
                if sub == "tf":   # タイムフリーをこの端末で聴く
                    return self.stream_live(q.get("target", ""), q.get("fmt", "mp3"), timefree=True)
                if sub == "keywords":
                    return self.send_json(radio.keywords() if family.settings()["radio_reserve"] else [])
                if sub == "reserved":   # これから録音する予約の一覧
                    return self.send_json(family.radio_reserved() if family.settings()["radio_reserve"] else [])
                if sub == "saves":   # タイムフリーの保存の状態(最近のもの)
                    return self.send_json(family.radio_saves())
                m = re.fullmatch(r"file/(.+)", sub)
                if m:
                    f = radio.find_rec(os.path.basename(unquote(m.group(1))))
                    return self.send_file(f, radio.audio_type(f)) if f else self.err("not found", 404)
            if p.startswith("/api/family/pitv") and need("tv"):
                if p == "/api/family/pitv":
                    return self.send_json(pitv.status())
                if p == "/api/family/pitv/channels":
                    return self.send_json(pitv.channels())
                if p == "/api/family/pitv/recorded":
                    return self.send_json(pitv.recorded())
            return self.err("not found", 404)
        d = self.body_json()
        if p == "/api/family/radio/local" and need("radio"):
            if d.get("action") == "stop":
                radio.local_stop()
            else:
                radio.local_play(d.get("kind", "live"), d.get("target", ""), None, d.get("volume", 80), d.get("title"))
            st = radio.local_status()
            return self.send_json({k: st[k] for k in ("playing", "what", "volume", "game_on")})
        if p == "/api/family/radio/keywords" and need("radio"):
            return self.send_json(family.radio_keywords(d.get("keywords", [])))
        if p == "/api/family/radio/tf-check" and need("radio"):
            return self.send_json(radio.tf_status(d.get("target", "")))
        if p == "/api/family/radio/tf-save" and need("radio"):
            return self.send_json({"ok": family.radio_tf_save(d)})
        if p == "/api/family/radio/reserve" and need("radio"):
            ok = family.radio_reserve(d)
            return self.send_json({"ok": ok}) if ok else self.err("重複している、または終了済みの番組です")
        if p == "/api/family/game" and need("game"):
            return self.send_json(family.game_power(bool(d.get("on"))))
        if p == "/api/family/hdmi-free":   # テレビ(HDMI)を使っているものを止める
            what = d.get("what")
            if what not in ("game", "pitv", "jellyfin") or pitv.busy() != what:
                return self.err("いまは使われていません")
            return self.send_json(pitv.free(what))
        if p == "/api/family/adblock" and need("adblock"):
            import adblock
            return self.send_json(adblock.pause(300 if d.get("pause") else 0))
        if p == "/api/family/pair" and need("speaker"):
            if not family.settings()["bt_pair"]:
                return self.err("家族向けのページからのペアリングは、管理者が止めています")
            return self.send_json(audio.pairing_open())
        if p == "/api/family/pitv" and need("tv"):
            act = d.get("action")
            if act == "play":
                return self.send_json(pitv.play(d.get("kind", "live"), d.get("id", 0), d.get("title", "")))
            if act == "stop":
                return self.send_json(pitv.stop())
            return self.send_json(pitv.control(act, d.get("value")))
        return self.err("not found", 404)

    def assistant_ws(self, q):
        if self.headers.get("Upgrade", "").lower() != "websocket" or not self.headers.get("Sec-WebSocket-Key"):
            return self.err("websocket only", 400)
        if urlparse(self.headers.get("Origin", "")).netloc != self.headers.get("Host", ""):
            return self.err("forbidden", 403)
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", term.WS.accept_key(self.headers["Sec-WebSocket-Key"]))
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True
        assistant.stream_session(term.WS(self.rfile, self.wfile), q.get("fmt", "webm"))

    # ------------------------------------------------------------ GET
    def do_GET(self):
        u = urlparse(self.path)
        p = u.path
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if p == "/" or p == "/index.html":
                return self.send_index()
            if p.startswith("/static/"):
                f = os.path.normpath(os.path.join(STATIC, p[len("/static/"):]))
                if not f.startswith(STATIC) or not os.path.isfile(f):
                    return self.err("not found", 404)
                return self.send_file(f)
            if p == "/api/term/ws":
                return self.term_ws(q)
            if p == "/family" or p.startswith("/api/family/"):   # 家族向けのページ(ログインなし・家の中だけ)
                return self.route_family("GET", p, q)
            if p == "/api/me":
                cfg = load_config()
                return self.send_json({"setup": cfg["admin"] is None, "logged_in": self.authed(),
                                       "lang": cfg.get("lang", "auto"), "kit": core.VERSIONS.get("KIT_VERSION"),
                                       "edition": core.edition(), "platform": core.platform(), "kit_name": core.kit_name(),
                                       "net_pending": netcfg.pending_public()})
            if not self.authed():
                return self.err("login required", 401)
            return self.route_get(p, q)
        except BrokenPipeError:
            pass
        except Exception as e:  # noqa: BLE001
            try:
                self.err(e, 500)
            except Exception:  # noqa: BLE001
                pass

    def route_get(self, p, q):
        cfg = load_config()
        if p == "/api/status":
            return self.send_json({"system": core.system_status(), "data_root": core.data_root(cfg),
                                   "modules": [modules.status(m, cfg) for m in modules.visible_ids()],
                                   "ui": cfg.get("ui") or {}, "health": health.home()})
        m = re.fullmatch(r"/api/module/(\w+)/logs", p)
        if m and m.group(1) in modules.MODULE_IDS:
            return self.send_json(modules.container_logs(m.group(1)))
        m = re.fullmatch(r"/api/module/(\w+)/uninstall", p)
        if m and m.group(1) in modules.MODULE_IDS:   # アンインストールの前の確かめ(ほかの機能への影響・消すもの)
            import uninstall
            return self.send_json(uninstall.check(m.group(1)))
        m = re.fullmatch(r"/api/jobs/(\w+)", p)
        if m:
            j = JOBS.get(m.group(1))
            return self.send_json(j.as_dict()) if j else self.err("no job", 404)
        if p == "/api/activity":   # 画面上部の「実行中の作業」
            tr = cfg.get("assistant_training")
            act = [{"id": j.id, "title": j.title, "state": j.state} for j in JOBS.values() if j.state == "running"]
            if tr:
                st = assistant.status(cfg, full=False)["training"]
                act.append({"id": "ww-train", "name": "assistant:train", "label": st.get("name", ""),
                            "percent": st.get("percent", 0), "eta": st.get("eta", ""), "step": st.get("step", ""),
                            "scheduled": not st.get("running"), "state": "running"})
            return self.send_json(act)
        if p == "/api/jobs":
            return self.send_json([j.as_dict() for j in JOBS.values() if j.state == "running"])
        if p == "/api/disks":
            return self.send_json(core.list_disks())
        if p == "/api/storage":
            return self.send_json(storage.overview())
        if p == "/api/storage/browse":
            return self.send_json(storage.browse(q.get("path", "")))
        if p == "/api/tv/files":
            d = os.path.join(modules.TV_STATE, "mirakurun", "config")
            out = {}
            for n in ("tuners.yml", "channels.yml"):
                try:
                    with open(os.path.join(d, n), encoding="utf-8") as f:
                        out[n] = f.read()
                except FileNotFoundError:
                    out[n] = ""
            return self.send_json(out)
        # ---- radio
        if p == "/api/radio/stations":
            return self.send_json(radio.stations())
        if p == "/api/radio/programs":
            return self.send_json(radio.programs(q.get("station", ""), q.get("date")))
        m = re.fullmatch(r"/api/radio/live/([A-Z0-9\-_]+)", p)
        if m:
            return self.stream_live(m.group(1), q.get("fmt", "mp3"))
        if p == "/api/radio/tf":   # タイムフリーをブラウザで聴く(target=局:開始:終了)
            return self.stream_live(q.get("target", ""), q.get("fmt", "mp3"), timefree=True)
        if p == "/api/radio/reservations":
            return self.send_json(radio.reservations())
        if p == "/api/radio/keywords":
            return self.send_json(radio.keywords())
        if p == "/api/radio/recordings":
            return self.send_json(radio.recordings())
        if p == "/api/radio/log":
            return self.send_json(radio.LOG[-100:])
        if p == "/api/radio/local":
            return self.send_json(radio.local_status())
        if p == "/api/term/users":
            return self.send_json({"users": term.users()})
        m = re.fullmatch(r"/api/radio/file/(.+)", p)
        if m:
            name = os.path.basename(unquote(m.group(1)))
            f = radio.find_rec(name)
            if not f:
                return self.err("not found", 404)
            return self.send_file(f, radio.audio_type(f), name if q.get("dl") else None)
        if p == "/api/radio/dest":
            return self.send_json(radio.dest_status())
        if p == "/api/migrate":   # SSD への引っ越し(起動しているディスクと、移せる先)
            import migrate
            return self.send_json(migrate.status())
        if p == "/api/mc/ddns":   # マイクラのダイナミック DNS(パスワード・トークンは返さない)
            return self.send_json(ddns.view())
        if p == "/api/health":
            return self.send_json(health.status())
        if p == "/api/wifi":
            return self.send_json(wifi.status())
        if p == "/api/dns":
            return self.send_json(wifi.dns_status())
        if p == "/api/net":
            return self.send_json(netcfg.connections())
        if p == "/api/link":
            return self.send_json(netlink.status())
        if p == "/api/link/scan":
            return self.send_json(netlink.scan())
        if p == "/api/mc/logs":
            return self.send_json(minecraft.logs())
        if p == "/api/mc/plugins":
            return self.send_json({"plugins": minecraft.plugins(), "version": minecraft.server_version(),
                                   "recommended": minecraft.RECOMMENDED})
        if p == "/api/mc/backups":
            return self.send_json(minecraft.backups())
        if p == "/api/mc/modrinth":
            return self.send_json(minecraft.modrinth_search(q.get("q", "")))
        if p == "/api/game/bt":
            return self.send_json(game.bt_status())
        if p == "/api/tv/channels":
            try:
                return self.send_json(modules.tv_channels())
            except Exception:  # noqa: BLE001
                return self.err("EPGStation からチャンネルを取れませんでした。地デジを ON にして、チャンネルスキャンを済ませてください")
        if p == "/api/family-settings":
            return self.send_json(family.settings(cfg))
        if p == "/api/tv/vlc-windows.zip":   # Windows で「外部アプリで再生」を VLC で開く準備
            blob = modules.vlc_windows_zip()
            name = f"vlc-link-setup-v{core.VERSIONS.get('KIT_VERSION', '0')}.zip"
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(len(blob)))
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.end_headers()
            self.wfile.write(blob)
            return
        if p == "/api/assistant":
            return self.send_json(assistant.status(cfg, full=not q.get("lite")))
        if p == "/api/assistant/ws":    # ブラウザで聞き取りを続ける
            return self.assistant_ws(q)
        if p == "/api/assistant/models":
            return self.send_json(assistant_core.list_models())
        m = re.fullmatch(r"/api/assistant/audio/([\w.-]+)", p)
        if m:
            f = assistant.web_audio_path(m.group(1))
            return self.send_file(f, "audio/mpeg") if f else self.err("not found", 404)
        if p == "/api/game/log":
            return self.send_json(game.log())
        if p == "/api/game/power":
            return self.send_json(game.status_power())
        if p == "/api/cloud":
            return self.send_json(cloud.status())
        if p == "/api/system/latest":
            try:
                latest = core.latest_tag()
            except Exception as e:  # noqa: BLE001
                return self.err(f"確認できませんでした: {e}", 502)
            cur = "v" + core.VERSIONS.get("KIT_VERSION", "0")
            newer = bool(latest) and core._vkey(latest) > core._vkey(cur)
            aff = core.latest_affects(cur, latest) if newer and core.edition() != "multi" else None
            return self.send_json({"current": cur, "latest": latest, "newer": newer, "affects": aff,
                                   "kit_name": core.kit_name(), "docker": modules.docker_ready()})
        return self.err("not found", 404)

    def stream_live(self, sid, fmt, timefree=False):
        try:
            proc, ctype = radio.open_timefree(sid, fmt) if timefree else radio.open_live(sid, fmt)
        except RuntimeError as e:
            return self.err(str(e), 409)
        first = proc.stdout.read(4096)
        if not first:
            proc.kill()
            time.sleep(0.3)
            if not timefree:
                radio.diagnose_station(getattr(proc, "diag_sid", "") or sid)
            return self.err("受信できませんでした。ラジオの「ログ」を確認してください", 502)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            self.wfile.write(first)
            while True:
                chunk = proc.stdout.read(4096)
                if not chunk:
                    break
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.kill()

    # ------------------------------------------------------------ POST / DELETE
    def do_POST(self):
        self.handle_write("POST")

    def do_DELETE(self):
        self.handle_write("DELETE")

    def handle_write(self, method):
        p = urlparse(self.path).path
        # CSRF 対策: 独自ヘッダー必須(他サイトのフォームからは送れない)
        if self.headers.get("X-MFS") != "1":
            return self.err("bad request", 403)
        try:
            if p == "/api/setup":
                cfg = load_config()
                if cfg["admin"] is not None:
                    return self.err("already set up", 403)
                pw = self.body_json().get("password", "")
                if len(pw) < 8:
                    return self.err("パスワードは8文字以上にしてください")
                cfg["admin"] = core.hash_password(pw)
                save_config(cfg)
                return self.login_ok()
            if p == "/api/login":
                ip = self.client_ip()
                if SESSIONS.blocked(ip):
                    return self.err("しばらく待ってから再度お試しください", 429)
                if core.check_password(self.body_json().get("password", ""), load_config()["admin"]):
                    SESSIONS.ok(ip)
                    return self.login_ok()
                SESSIONS.fail(ip)
                time.sleep(1)
                return self.err("パスワードが違います", 401)
            if p == "/api/logout":
                SESSIONS.drop(self.session())
                return self.send_json({"ok": True}, headers={
                    "Set-Cookie": f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})
            if p == "/api/net/confirm":
                return self.send_json(netcfg.confirm(self.body_json().get("token") or None, self.headers.get("Host", "")))
            if p.startswith("/api/family/"):
                return self.route_family(method, p, {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()})
            if p == "/api/internal/audio-start":   # AirPlay などが鳴り始めた(あとから鳴らしたほうを優先)
                if self.headers.get("CF-Connecting-IP") or self.client_address[0] not in ("127.0.0.1", "::1"):
                    return self.err("forbidden", 403)
                radio.local_stop()
                return self.send_json({"ok": True})
            if p == "/api/internal/radio-duck":   # AI アシスタント(Pi の中)からだけ
                if self.headers.get("CF-Connecting-IP") or self.client_address[0] not in ("127.0.0.1", "::1"):
                    return self.err("forbidden", 403)
                on = parse_qs(urlparse(self.path).query).get("on", ["0"])[0] == "1"
                radio.duck(on)
                return self.send_json({"ok": True})
            if not self.authed():
                return self.err("login required", 401)
            return self.route_write(method, p)
        except Exception as e:  # noqa: BLE001
            return self.err(e, 500)

    def route_assistant(self, p):
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        ctype = self.headers.get("Content-Type", "")
        if p == "/api/assistant/talk":
            return self.send_json(assistant.talk(self.body_raw(8 * 1024 * 1024), ctype))
        if p == "/api/assistant/sample":
            ext = "webm" if "webm" in ctype else ("ogg" if "ogg" in ctype else "wav")
            return self.send_json({"count": wakeword_store.save_user_sample(q.get("id", ""), self.body_raw(4 * 1024 * 1024), ext)})
        if p == "/api/assistant/import":
            wakeword_store.import_model(q.get("id", ""), self.body_raw(32 * 1024 * 1024))
            return self.send_json({"ok": True})
        d = self.body_json()
        if p == "/api/assistant/keys":
            s = assistant_core.settings()
            for k in ("groq_key", "gemini_key"):   # 保存前に試すとき
                v = (d.get(k) or "").strip()
                if v and v != "********":
                    s[k] = v
            return self.send_json(assistant_core.check_keys(s))
        if p == "/api/assistant/models":
            s = assistant_core.settings()
            for k in ("groq_key", "gemini_key"):
                v = (d.get(k) or "").strip()
                if v and v != "********":
                    s[k] = v
            return self.send_json(assistant_core.list_models(s))
        if p == "/api/assistant/mailtest":   # 保存前の入力でも試せる
            s = assistant_core.settings()
            for k in ("mail_preset", "smtp_host", "smtp_port", "mail_user", "mail_pass", "mail_to"):
                if k in d and d[k] != "********":
                    s[k] = str(d[k]).strip()
            if not assistant_core.mail_ok(s):
                return self.err("送信サーバー・アドレス・パスワードを入れてください")
            to = assistant_core.send_mail(s, f"{assistant_core.sender_name(s)}より:テスト送信",
                                          "Multi Frost Server の AI アシスタントからのテスト送信です。\n"
                                          "このメールが届いていれば、詳しい説明やリンクをメールで受け取れます。\n")
            return self.send_json({"ok": True, "to": to})
        if p == "/api/audio/volume":   # 出力先の機器の音量(pct が無ければ今の値を返すだけ)
            import audio
            if d.get("pct") is not None:
                return self.send_json(audio.set_volume(d.get("dev", ""), d.get("pct")))
            return self.send_json(audio.get_volume(d.get("dev", "")))
        if p == "/api/assistant/test":
            if d.get("kind") == "mic":
                return self.send_json(assistant.test_mic(d.get("dev", "")))
            return self.send_json(assistant.test_speaker(d.get("dev", "")))
        if p == "/api/assistant/save":
            return self.send_json(assistant.save_text())
        if p == "/api/assistant/clear":
            assistant.clear()
            return self.send_json({"ok": True})
        if p == "/api/assistant/ww":
            act, ident = d.get("action"), d.get("id", "")
            if act == "add":
                ident = wakeword_store.add(d.get("name", ""), d.get("phrase", ""))
                return self.send_json({"id": ident, "list": wakeword_store.listing()})
            if act == "rename":
                wakeword_store.rename(ident, d.get("name", ""))
            elif act == "remove":
                wakeword_store.remove(ident)
            elif act == "select":
                if ident not in [w["id"] for w in wakeword_store.listing()]:
                    return self.err("その呼びかけ言葉はありません")
                cfg = load_config()
                module_cfg(cfg, "assistant")["settings"]["wakeword"] = ident
                save_config(cfg)
            elif act == "start":
                wakeword_store.start(ident, "night" if d.get("when") == "night" else "now")
            elif act == "cancel":
                wakeword_store.cancel()
            elif act == "record":
                return self.send_json({"count": assistant.record_sample_pi(ident), "list": wakeword_store.listing()})
            else:
                return self.err("bad action")
            return self.send_json({"list": wakeword_store.listing()})
        return self.err("not found", 404)

    def login_ok(self):
        tok = SESSIONS.create()
        return self.send_json({"ok": True}, headers={
            "Set-Cookie": f"{COOKIE}={tok}; Path=/; Max-Age={SESSIONS.TTL}; HttpOnly; SameSite=Strict"})

    def route_write(self, method, p):
        if p == "/api/migrate/bootorder":   # 起動の順番だけ SSD を先にする
            import migrate
            first = "sd" if self.body_json().get("first") == "sd" else "ssd"
            return self.send_json({"job": start_job("起動の順番", lambda job: migrate.boot_order_only(job, first)).id})
        if p == "/api/migrate":   # SSD への引っ越しを始める(移す先の中身はすべて消える)
            import migrate
            d = self.body_json()
            tgt, bo = str(d.get("target", "")), d.get("boot_order", True) is not False
            if not tgt.startswith("/dev/"):
                return self.err("移す先のドライブを選んでください", 400)
            return self.send_json({"job": start_job("外付けのディスクへの引っ越し", lambda job: migrate.run_migrate(job, tgt, bo)).id})
        if p == "/api/boost":   # ブースター(メモリを空ける・いらないファイルを片づける)
            import boost
            return self.send_json({"job": start_job("ブースター", boost.run).id})
        m = re.fullmatch(r"/api/module/(\w+)/uninstall", p)
        if m and m.group(1) in modules.MODULE_IDS:
            import uninstall
            mid, with_data = m.group(1), bool(self.body_json().get("data"))
            return self.send_json({"job": start_job(f"{mid}:uninstall", lambda job: uninstall.run_uninstall(job, mid, with_data)).id})
        m = re.fullmatch(r"/api/module/(\w+)/(enable|disable|settings)", p)
        if m:
            mid, act = m.groups()
            if mid not in modules.MODULE_IDS:
                return self.err("unknown module", 404)
            if act == "settings":
                data = self.body_json()
                cfg = load_config()
                s = module_cfg(cfg, mid)["settings"]
                if mid == "tv" and data.get("encode_mp4") and not s.get("encode_mp4"):
                    s["encode_since"] = time.time()    # ON にした後の録画から MP4 を作る
                if mid == "music" and isinstance(data.get("dirs"), str):   # 音楽フォルダーの一覧(JSON の文字列で届く)
                    try:
                        data["dirs"] = [x for x in json.loads(data["dirs"]) if isinstance(x, str) and x.startswith("/")]
                    except ValueError:
                        data.pop("dirs")
                irl_before = bool(s.get("srtla"))
                if mid == "minecraft":
                    if "memory" in data:   # GB の整数だけ(範囲外は直す)
                        data["memory"] = minecraft.clean_memory(data["memory"])
                    mc_before = (minecraft.nxs_token(cfg), (s.get("playit_key") or "").strip())
                    if "pregen_radius" in data and str(data["pregen_radius"]) != str(s.get("pregen_radius", "")):
                        import mcpregen
                        mcpregen.reset_grow()     # 半径を決め直したら、作り足しの記録は消す(作ってある範囲はそのまま)
                for k, v in data.items():
                    if k in SETTING_KEYS.get(mid, set()) and v != "********":
                        if k == "hosts_json":     # Cloudflare Tunnel の公開ホスト名の一覧
                            s["hosts"] = modules.tunnel_hosts(v)
                            continue
                        s[k] = v
                save_config(cfg)
                if mid in ("tunnel", "cloud"):   # 公開ホスト名を Nextcloud の信頼済みドメインへ(少し後で)
                    threading.Thread(target=lambda: nccloud.sync_domains(force=True), daemon=True).start()
                if mid == "cloud":
                    nccloud.sync_external_soon()
                if mid == "minecraft" and module_cfg(cfg, "minecraft")["enabled"]:
                    after = (minecraft.nxs_token(cfg), (module_cfg(cfg, "minecraft")["settings"].get("playit_key") or "").strip())
                    if mc_before[0] and after != mc_before and all(after):
                        # playit.gg の Geyser 設定や SECRET_KEY を貼り替えた = エージェントやトンネルを作り直したとき。
                        # Geyser の古い登録が残ると統合版が古いトンネルに結びついたままになるので、登録をやり直す
                        threading.Thread(target=minecraft.nxs_reset, daemon=True).start()
                if mid == "irl" and module_cfg(cfg, "irl")["enabled"]:
                    if bool(module_cfg(cfg, "irl")["settings"].get("srtla")) != irl_before:   # SRTLA の ON/OFF はコンテナを足す・外す
                        return self.send_json({"ok": True, "job": start_job("irl:apply", lambda job: irl.apply(job, load_config())).id})
                    else:
                        irl.write_conf(cfg)
                if mid == "immich" and module_cfg(cfg, "immich")["enabled"]:   # AI の ON/OFF・外部ライブラリをコンテナへ
                    import immich
                    return self.send_json({"ok": True, "job": start_job("immich:apply", lambda job: immich.apply(job, load_config())).id})
                if mid == "patrol" and module_cfg(cfg, "patrol")["enabled"]:   # DNS の転送先・メモリの設定をコンテナへ
                    return self.send_json({"ok": True, "job": start_job("patrol:apply", lambda job: patrol.apply(job, load_config())).id})
                if mid == "audio" and module_cfg(cfg, "audio")["enabled"]:   # 出し先・名前・AirPlay・Bluetooth を反映
                    def _apply():
                        audio.apply()
                        if module_cfg(load_config(), "music")["enabled"]:
                            music.write_unit()
                            subprocess.run(["systemctl", "restart", music.UNIT], capture_output=True)
                    threading.Thread(target=_apply, daemon=True).start()
                return self.send_json({"ok": True})
            fn = modules.enable if act == "enable" else modules.disable
            job = start_job(f"{mid}:{act}", fn, mid)
            return self.send_json({"job": job.id})
        if p == "/api/ui":   # ホームのカードの並び順・詰め方(どの端末から見ても同じにする)
            d = self.body_json()
            cfg = load_config()
            ui = dict(cfg.get("ui") or {})
            if isinstance(d.get("order"), list):
                # カードの ID と、見出し("h:@決まった見出し" / "h:利用者が付けた見出し"、40 文字まで)
                ui["order"] = [x for x in d["order"] if isinstance(x, str)
                               and (x in modules.MODULE_IDS or (x.startswith("h:") and 2 < len(x) <= 42))][:80]
            if isinstance(d.get("hidden"), list):
                # 隠したカード・見出し(並びの中の場所は order が覚えている)
                ui["hidden"] = [x for x in d["hidden"] if isinstance(x, str)
                                and (x in modules.MODULE_IDS or (x.startswith("h:") and 2 < len(x) <= 42))][:80]
            for k in ("packed", "fold_off"):
                if k in d:
                    ui[k] = bool(d[k])
            cfg["ui"] = ui
            save_config(cfg)
            return self.send_json(ui)
        if p == "/api/lang":
            cfg = load_config()
            cfg["lang"] = self.body_json().get("lang", "auto")
            save_config(cfg)
            return self.send_json({"ok": True})
        if p == "/api/password":
            d = self.body_json()
            cfg = load_config()
            if not core.check_password(d.get("old", ""), cfg["admin"]):
                return self.err("現在のパスワードが違います", 401)
            if len(d.get("new", "")) < 8:
                return self.err("パスワードは8文字以上にしてください")
            cfg["admin"] = core.hash_password(d["new"])
            save_config(cfg)
            return self.send_json({"ok": True})
        if p == "/api/data_root":
            path = os.path.normpath(self.body_json().get("path", ""))
            if not (path == core.DEFAULT_DATA_ROOT or path.startswith("/srv/") or path.startswith("/mnt/")
                    or path.startswith("/media/")):
                return self.err("/srv /mnt /media 配下のみ指定できます")
            os.makedirs(path, exist_ok=True)
            cfg = load_config()
            cfg["data_root"] = path
            save_config(cfg)
            return self.send_json({"ok": True, "note": "有効中の機能は OFF→ON で新しい保存先を使います"})
        if p == "/api/storage/places":
            d = self.body_json()
            if d.get("action") == "remove":
                return self.send_json(storage.remove_place(d.get("path", "")))
            return self.send_json(storage.add_place(d.get("name", ""), d.get("path", "")))
        if p == "/api/storage/mkdir":
            d = self.body_json()
            return self.send_json(storage.mkdir(d.get("path", ""), d.get("name", "")))
        if p == "/api/storage":
            d = self.body_json()
            return self.send_json({"job": start_job("storage:change", storage.change, d.get("module", ""),
                                                    d.get("path", ""), bool(d.get("move"))).id})
        if p == "/api/disks/mount":
            d = self.body_json()
            disk = next((x for x in core.list_disks() if x["path"] == d.get("path")), None)
            if not disk or disk["system"] or disk["mount"]:
                return self.err("このディスクはマウントできません")
            job = start_job("mount", core.mount_disk, disk["path"], disk["uuid"], disk["fstype"], disk["label"])
            return self.send_json({"job": job.id})
        # ---- 地デジ
        if p == "/api/tv/firmware":
            blob = self.body_raw(4 * 1024 * 1024)
            job = start_job("tv:firmware", modules.install_firmware_bytes, blob)
            return self.send_json({"job": job.id})
        if p == "/api/cloud":
            d = self.body_json()
            if method == "DELETE":
                return self.send_json({"job": start_job("cloud:remove", cloud.remove, d.get("name", "")).id})
            return self.send_json({"job": start_job("cloud:add", cloud.add, d).id})
        if p == "/api/cloud/oauth/start":
            d = self.body_json()
            return self.send_json(cloud.oauth_start(d.get("provider", ""), d.get("client_id", ""), d.get("client_secret", "")))
        if p == "/api/cloud/oauth/cancel":
            cloud.oauth_cancel()
            return self.send_json({"ok": True})
        if p == "/api/cloud/mode":
            d = self.body_json()
            return self.send_json({"job": start_job("cloud:mode", cloud.set_mode, d.get("name", ""),
                                                    bool(d.get("readonly"))).id})
        if p == "/api/adblock/apply":
            return self.send_json({"job": start_job("adblock:apply", modules.enable, "adblock").id})
        if p == "/api/adblock/update":
            return self.send_json({"job": start_job("adblock:lists", adblock.sync_lists).id})
        if p == "/api/irl/obs_test":   # OBS につないで、場面とメディアソースの一覧を出す
            try:
                return self.send_json(irl.obs_test(self.body_json()))
            except irl.OBSError as e:
                return self.err(str(e), 400)
        if p == "/api/irl/regen":      # スマホから送るときのパスワードを作り直す
            irl.regen_password()
            return self.send_json({"ok": True})
        if p == "/api/adblock/pause":
            return self.send_json(adblock.pause(int(self.body_json().get("seconds") or 0)))
        if p == "/api/nas/fix":
            return self.send_json({"job": start_job("nas:port-fix", lambda job: modules.omv_set_port(job, 8080)).id})
        if p == "/api/system/hostname":
            import hostname
            name = (self.body_json().get("name") or "").strip().lower()
            err = hostname.check_name(name)
            if err:
                return self.err(err)
            return self.send_json({"job": start_job("system:hostname", hostname.rename, name).id})
        if p == "/api/tv/reconnect":
            return self.send_json({"job": start_job("tv:reconnect", modules.reconnect_tuner).id})
        if p == "/api/tv/firmware/fetch":
            return self.send_json({"job": start_job("tv:firmware", modules.fetch_firmware).id})
        if p == "/api/audio/test":
            return self.send_json(audio.test_speaker())
        if p == "/api/audio/pair":
            return self.send_json(audio.pairing_open())
        if p == "/api/audio/bt-remove":
            return self.send_json(game.bt_remove(self.body_json().get("mac", "")))
        if p == "/api/media/shim":
            d = self.body_json()
            if d.get("action") == "off":
                pitv.shim_off()
                return self.send_json({"ok": True})
            if not d.get("username"):
                return self.err("Jellyfin のユーザー名を入れてください")
            job = start_job("media:pi-tv", pitv.shim_setup, "http://127.0.0.1:8096", d.get("username", ""),
                            d.get("password", ""), audio.settings()["name"])
            return self.send_json({"job": job.id})
        if p == "/api/tv/pitv-install":
            job = start_job("tv:pi-tv", pitv.install)
            return self.send_json({"job": job.id})
        if p == "/api/family-settings":
            d = self.body_json()
            cfg = load_config()
            f = dict(cfg.get("family") or {})
            for k in ("enabled", "radio_reserve", "bt_pair"):
                if k in d:
                    f[k] = bool(d[k])
            if isinstance(d.get("hide"), list):
                f["hide"] = [x for x in d["hide"] if x in family.FEATURES]
            if isinstance(d.get("order"), list):
                f["order"] = [x for x in d["order"] if x in family.FEATURES]
            cfg["family"] = f
            save_config(cfg)
            return self.send_json(family.settings(cfg))
        if p == "/api/tv/channel-order":
            order = self.body_json().get("order") or []
            if not isinstance(order, list) or not all(isinstance(x, int) for x in order):
                return self.err("bad order")
            job = start_job("tv:channel-order", modules.tv_set_channel_order, order)
            return self.send_json({"job": job.id})
        if p == "/api/tv/cardtest":
            return self.send_json(modules.tv_card_test())
        if p == "/api/tv/scan":
            return self.send_json({"job": start_job("tv:scan", modules.channel_scan).id})
        if p == "/api/tv/files":
            d = self.body_json()
            base = os.path.join(modules.TV_STATE, "mirakurun", "config")
            for n in ("tuners.yml", "channels.yml"):
                if n in d:
                    with open(os.path.join(base, n), "w", encoding="utf-8") as f:
                        f.write(d[n])
            subprocess.run(["docker", "restart", "mfs-mirakurun"], capture_output=True)
            return self.send_json({"ok": True})
        # ---- ラジオ
        if p == "/api/radio/reservations":
            d = self.body_json()
            if method == "DELETE":
                radio.remove_reservation(d.get("id", ""))
                return self.send_json({"ok": True})
            ok = radio.add_reservation(d)
            return self.send_json({"ok": ok}) if ok else self.err("重複している、または終了済みの番組です")
        if p == "/api/radio/tf-check":   # タイムフリーで聴けるか(だめなら理由)
            return self.send_json(radio.tf_status(self.body_json().get("target", "")))
        if p == "/api/radio/timefree":   # タイムフリーの番組を保存
            return self.send_json({"ok": radio.add_timefree(self.body_json(), "manual")})
        if p == "/api/radio/keywords":
            radio.set_keywords(self.body_json().get("keywords", []))
            threading.Thread(target=radio.apply_keywords, daemon=True).start()
            return self.send_json({"ok": True})
        if p == "/api/radio/recordings" and method == "DELETE":
            radio.delete_rec(self.body_json().get("name", ""))
            return self.send_json({"ok": True})
        if p == "/api/radio/dest":
            d = self.body_json()
            return self.send_json(radio.set_dest(d.get("dest", ""), d.get("folder", "")))
        if p == "/api/radio/tmp":
            d = self.body_json()
            return self.send_json(radio.set_tmp(d.get("on", True), d.get("root", ""), d.get("keep")))
        if p == "/api/radio/local":
            d = self.body_json()
            if d.get("action") == "stop":
                radio.local_stop()
                return self.send_json(radio.local_status())
            return self.send_json(radio.local_play(d.get("kind", "live"), d.get("target", ""),
                                                   d.get("device"), d.get("volume", 80), d.get("title")))
        # ---- ターミナル(開くたびに管理パスワードの再入力が必要)
        if p == "/api/term/open":
            d = self.body_json()
            if not core.check_password(d.get("password", ""), load_config()["admin"]):
                time.sleep(1)
                return self.err("管理パスワードが違います", 403)
            return self.send_json({"token": term.issue(d.get("user", ""))})
        # ---- VPN(VPN Frost SE)
        if p == "/api/vpn/code":      # 設定コードを忘れたとき:同じ導入をもう一度動かす
            import vpn
            return self.send_json({"job": start_job("vpn:code", vpn.new_code).id})
        if p == "/api/vpn/uninstall":
            import vpn
            d = self.body_json()

            def _rm(job, purge=bool(d.get("purge"))):
                vpn.uninstall(job, purge)
                cfg = load_config()
                module_cfg(cfg, "vpn")["enabled"] = False
                save_config(cfg)
            return self.send_json({"job": start_job("vpn:uninstall", _rm).id})
        # ---- DDNS
        if p == "/api/mc/ddns":
            try:
                return self.send_json(ddns.save(self.body_json()))
            except PermissionError:
                return self.err("ダイナミック DNS は VPN Frost SE が受け持っています。VPN Frost SE の管理画面の「設定」で変えてください", 409)
            except ValueError as e:
                return self.err(str(e), 400)
        if p == "/api/mc/ddns/notify":
            if ddns.blocked():
                return self.err("ダイナミック DNS は VPN Frost SE が受け持っています", 409)
            return self.send_json(ddns.notify(force=True))
        # ---- Wi-Fi
        if p == "/api/health":
            return self.send_json(health.set_enabled(bool(self.body_json().get("enabled"))))
        if p == "/api/wifi":
            d = self.body_json()
            if "guard" in d:
                try:
                    wifi.set_guard(bool(d["guard"]))
                except PermissionError as e:
                    return self.err(e, 409)
            if "chip_fix" in d:
                wifi.set_chip_fix(bool(d["chip_fix"]))
            return self.send_json(wifi.status())
        if p == "/api/dns":
            return self.send_json(wifi.set_fallback_dns(bool(self.body_json().get("fallback"))))
        if p == "/api/game/power":
            return self.send_json(game.power(bool(self.body_json().get("on"))))
        if p == "/api/game/cores":   # NINTENDO64・PS・NEOGEO・MAME などのコアを取得・更新
            if not game.installed():
                return self.err("先にレトロゲームを ON にして RetroArch を入れてください")
            return self.send_json({"job": start_job("game:cores", game.fetch_cores).id})
        # ---- マイクラ
        if p == "/api/mc/cmd":
            c = (self.body_json().get("command") or "").strip().lstrip("/")
            if not c or "\n" in c:
                return self.err("コマンドを入れてください")
            return self.send_json({"result": minecraft.rcon(c)[0]})
        if p == "/api/mc/whitelist":
            d = self.body_json()
            if d.get("action") == "remove":
                return self.send_json(minecraft.wl_remove(d.get("name", "")))
            return self.send_json(minecraft.wl_add(d.get("name", ""), bool(d.get("bedrock"))))
        if p == "/api/mc/recruit":
            d = self.body_json()
            if d.get("open"):
                return self.send_json(minecraft.recruit_open(d.get("minutes", 60), d.get("autoadd", True)))
            return self.send_json(minecraft.recruit_close())
        if p == "/api/mc/plugin":
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            if method == "DELETE":
                return self.send_json(minecraft.delete_plugin(q.get("name", "")))
            return self.send_json(minecraft.save_plugin(q.get("name", ""), self.rfile, int(self.headers.get("Content-Length") or 0)))
        if p == "/api/mc/modrinth":
            return self.send_json(minecraft.modrinth_install(self.body_json().get("slug", "")))
        if p == "/api/mc/backup":
            return self.send_json({"job": start_job("minecraft:backup", minecraft.backup).id})
        if p == "/api/mc/restore":
            name = self.body_json().get("name", "")
            return self.send_json({"job": start_job("minecraft:restore", minecraft.restore, name).id})
        if p == "/api/mc/restart":
            return self.send_json({"job": start_job("minecraft:restart", minecraft.restart).id})
        if p == "/api/mc/nxs-reset":   # 統合版の playit.gg への登録をやり直す
            return self.send_json({"job": start_job("minecraft:nxs-reset", minecraft.nxs_reset).id})
        if p == "/api/game/bt":
            d = self.body_json()
            act = d.get("action")
            kind = "headset" if d.get("kind") == "headset" else "controller"
            if act == "scan":
                return self.send_json({"found": game.bt_scan(kind=kind)})
            if act == "pair":
                return self.send_json(game.bt_pair(d.get("mac", ""), kind))
            if act == "connect":
                return self.send_json(game.bt_connect(d.get("mac", "")))
            if act == "remove":
                return self.send_json(game.bt_remove(d.get("mac", "")))
            return self.err("bad action")
        if p.startswith("/api/assistant/"):
            return self.route_assistant(p)
        if p == "/api/game/rom":
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            if method == "DELETE":
                return self.send_json(game.delete_rom(q.get("sys", ""), q.get("name", "")))
            n = int(self.headers.get("Content-Length") or 0)
            return self.send_json(game.save_rom(q.get("sys", ""), q.get("name", ""), self.rfile, n))
        if p == "/api/cloud/applogin":
            d = self.body_json()
            return self.send_json(nccloud.app_login(d.get("user", ""), d.get("password", ""), d.get("server", "")))
        if p == "/api/link/mode":
            return self.send_json(netlink.set_mode(self.body_json().get("mode", "")))
        if p == "/api/link/connect":
            d = self.body_json()
            return self.send_json(netlink.connect(d.get("ssid", ""), d.get("password", ""), bool(d.get("hidden")),
                                                  d.get("security", "")))
        if p == "/api/link/forget":
            return self.send_json(netlink.forget(self.body_json().get("name", "")))
        if p == "/api/net/apply":
            d = self.body_json()
            return self.send_json(netcfg.apply(d.get("name", ""), d.get("mode", "auto"), d.get("address", ""),
                                               d.get("prefix", 24), d.get("gateway", ""), d.get("dns", "")))
        # ---- キットの更新
        if p == "/api/system/update":
            core.start_update(self.body_json().get("tag", ""))
            return self.send_json({"ok": True})
        # ---- 電源
        if p in ("/api/system/reboot", "/api/system/shutdown"):
            cmd = "reboot" if p.endswith("reboot") else "poweroff"
            threading.Timer(2, lambda: subprocess.run(["systemctl", cmd])).start()
            return self.send_json({"ok": True})
        return self.err("not found", 404)


SERVERS = {}
_PENDING = set()


def serve(port):
    """そのポートで待ち受ける。他のプログラムが使っていれば、空くまで裏で待ち続ける。"""
    if port in SERVERS or port in _PENDING:
        return
    _PENDING.add(port)

    def attempt():
        warned = False
        while port not in SERVERS:
            try:
                srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
            except OSError:
                if not warned:
                    print(f"port {port} busy, waiting", flush=True)
                    warned = True
                time.sleep(10)
                continue
            srv.daemon_threads = True
            SERVERS[port] = srv
            _PENDING.discard(port)
            print(f"Multi Frost Server Hub listening on :{port}", flush=True)
            srv.serve_forever()
    threading.Thread(target=attempt, daemon=True).start()


def release_main():
    srv = SERVERS.pop(MAIN_PORT, None)
    if srv:
        srv.shutdown()
        srv.server_close()


MAIN_PORT = int(os.environ.get("MFS_PORT", "80"))
ALT_PORT = int(os.environ.get("MFS_ALT_PORT", "8090"))


def main():
    ed, plat = core.edition(), core.platform()
    multi = ed == "multi"
    print(f"{core.kit_name()} ({ed}/{plat}) v{core.VERSIONS.get('KIT_VERSION')}", file=sys.stderr)
    if multi:
        core.ensure_ssh_group()
        threading.Thread(target=cloud.migrate, daemon=True).start()   # v0.2.11 の外部 WebDAV から移行
        cloud.watch()   # 詰まったクラウドのマウントをつなぎ直す
    if plat == "pi":
        import vpn
        vpn.watch()     # VPN の端末の通信を Docker に落とされないよう、DOCKER-USER を合わせる
        threading.Thread(target=wifi.ensure_guard, daemon=True).start()   # VPN Frost SE があれば Wi-Fi の見張りは必ずオン
        wifi.fallback_watch()   # 予備の DNS は、ふだんの DNS で引けないあいだだけ
    if multi:
        radio.start()
    if ed in ("multi", "mc"):
        ddns.start()
    if multi:
        try:
            adblock.ensure_host_dns()   # 広告ブロックを使っているとき、Pi 自身の名前解決を Pi-hole → 1.1.1.1 に
        except Exception:  # noqa: BLE001
            pass

        def ab_lists_check():
            # リストの設定(キットの既定を含む)が前回の反映と違えば、読み込み直す(v0.9.107 で HaGeZi を足したとき など)
            time.sleep(120)
            try:
                if module_cfg(load_config(), "adblock")["enabled"] and adblock.lists_changed() and adblock.status().get("running"):
                    start_job("adblock:lists", adblock.sync_lists)
            except Exception:  # noqa: BLE001
                pass
        threading.Thread(target=ab_lists_check, daemon=True).start()
    try:
        core.write_container_resolv()   # ホストのネットワークで動くコンテナ用の DNS(起動中のコンテナにも反映)
    except Exception:  # noqa: BLE001
        pass
    if multi:
        nccloud.start()
    if ed in ("multi", "mc"):
        minecraft.start()
    if multi:
        modules.tv_start()
    modules.compose_refresh()
    if ed in ("multi", "patrol"):
        patrol.start()       # 迷惑メール監視:Patrol Frost Server の版が上がったら入れ直す
    if ed in ("multi", "irl"):
        irl.start()          # IRL 配信:受信の見張りと OBS の場面の自動切り替え
    if multi:
        music.pot_watch()   # YouTube Music の PO Token サーバーの版を、Music Assistant の部品に合わせる
        assistant.start()
    modules.PORT80["release"] = release_main
    modules.PORT80["reclaim"] = lambda: serve(MAIN_PORT)
    serve(MAIN_PORT)
    serve(ALT_PORT)   # 予備(OMV 導入中や 80 番が使えないとき用)
    if not multi:
        while True:
            time.sleep(3600)
    # OMV の画面が 80 番を使っていたら(ポート移動の失敗)、8080 番へ移して管理画面が 80 番を取り直す
    if modules.omv_needs_fix():
        start_job("nas:port-fix", lambda job: modules.omv_set_port(job, 8080))
    # 前の版で入れた openmediavault にも、同居のための調整を入れる(すでに入っていれば何もしない)
    if modules.omv_installed():
        def coexist():
            try:
                modules.omv_coexist()
                time.sleep(120)   # 起動の直後に nginx が止まった場合に備えて、少し待ってもう一度見る
                modules._logdir_dropins()
            except Exception as e:  # noqa: BLE001
                print("omv_coexist:", e, file=sys.stderr)
        threading.Thread(target=coexist, daemon=True).start()
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
