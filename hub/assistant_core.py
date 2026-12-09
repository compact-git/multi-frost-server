"""AI アシスタントの中身(音声認識・対話 AI・音声合成)。標準ライブラリだけで書き、管理画面と常駐プログラムの両方から使う。

- 音声認識: Groq(whisper-large-v3-turbo)
- 対話 AI: Groq(groq/compound。検索つき)/ Google Gemini(Google 検索つき、使えなければ検索なし)
- 音声合成: Edge-TTS(edge-tts コマンド)。日本語と英語を文ごとに読み分ける
会話は一時的に覚えるだけで、保存は利用者が「文字で保存」を押したときだけ。
"""
import datetime as dt
import json
import os
import re
import subprocess
import threading
import urllib.error
import urllib.request
import uuid

from core import STATE_DIR, load_config, module_cfg

VENV = "/opt/mfs-assistant"
EDGE_TTS = os.path.join(VENV, "bin", "edge-tts")
USAGE = os.path.join(STATE_DIR, "assistant-usage.json")
SCREEN_MARK = "[[SCREEN]]"

DEFAULTS = {
    "llm": "groq",                      # groq / gemini
    "groq_model": "groq/compound",
    "gemini_model": "gemini-flash-latest",
    "lang_llm": "same",                 # 語学の質問だけ別の AI にする: same / gemini / groq
    "stt_model": "whisper-large-v3-turbo",
    "voice_ja": "ja-JP-NanamiNeural",
    "voice_en": "en-US-JennyNeural",
    "mic": "", "speaker": "",
    "wakeword": "builtin:hey_jarvis",
    "threshold": 0.6,
    "duck_radio": True,
}

SYSTEM_PROMPT = (
    "あなたは優秀なリサーチアシスタント兼語学教師です。ユーザーの質問に対して、必要であれば検索を使って最新の正確な情報を調べて答えてください。"
    "音声会話なので、返答は長くなりすぎないよう3文〜4文程度で簡潔に要約してください。"
    "ユーザーが英語で話しかけた場合は英語で、日本語で話しかけた場合や解説を求めた場合は日本語(または日英混在)で分かりやすく答えてください。"
    "読み上げるので、見出し・箇条書き・表・URL・絵文字・記号の装飾は使わず、話し言葉の文章だけで答えてください。"
    "ただし、ユーザーが画面に表示するよう求めたときや、手順が長いなど声だけでは説明しきれないときに限り、"
    f"声で読む要点のあとに改行して「{SCREEN_MARK}」と書き、その後ろに画面用の詳しい説明(手順・出典 URL など)を書いてください。"
    "その場合、声の部分の最後に「詳しくは画面に出しました。」と添えてください。それ以外のときは画面用の部分を書かないでください。"
)


def settings(cfg=None):
    cfg = cfg or load_config()
    return {**DEFAULTS, **module_cfg(cfg, "assistant")["settings"]}


# ---------------------------------------------------------------- 無料枠の使用回数(中身は残さず、回数だけ)
_ulock = threading.Lock()


def _today():
    return dt.date.today().isoformat()


def usage():
    try:
        with open(USAGE, encoding="utf-8") as f:
            u = json.load(f)
    except (OSError, ValueError):
        u = {}
    if u.get("date") != _today():
        u = {"date": _today(), "stt": 0, "llm": 0, "tts": 0}
    return u


def count(kind):
    with _ulock:
        u = usage()
        u[kind] = u.get(kind, 0) + 1
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(USAGE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(u, f)
        os.replace(USAGE + ".tmp", USAGE)


# ---------------------------------------------------------------- HTTP
def _post(url, body, headers, timeout=60):
    req = urllib.request.Request(url, data=body, headers={"User-Agent": "multi-frost-server", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        raise ApiError(e.code, detail) from None


class ApiError(RuntimeError):
    def __init__(self, code, detail):
        self.code, self.detail = code, detail
        msg = {401: "API キーが正しくありません", 403: "この API キーでは使えません",
               429: "無料枠の上限に達したか、短い時間に使いすぎました。しばらく待ってください"}.get(code, f"API エラー {code}")
        super().__init__(f"{msg}({detail[:160]})" if code not in (401, 429) else msg)


def _multipart(fields, files):
    b = uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        out += f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    for k, (name, data, ctype) in files.items():
        out += f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{name}\"\r\nContent-Type: {ctype}\r\n\r\n".encode()
        out += data + b"\r\n"
    out += f"--{b}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={b}"


# ---------------------------------------------------------------- 音声認識
def stt(audio, filename="voice.wav", s=None):
    s = s or settings()
    key = (s.get("groq_key") or "").strip()
    if not key:
        raise RuntimeError("Groq の API キーが設定されていません")
    ctype = "audio/wav" if filename.endswith(".wav") else "audio/webm"
    body, ct = _multipart({"model": s["stt_model"], "response_format": "verbose_json", "temperature": "0"},
                          {"file": (filename, audio, ctype)})
    r = _post("https://api.groq.com/openai/v1/audio/transcriptions", body,
              {"Authorization": f"Bearer {key}", "Content-Type": ct})
    count("stt")
    return (r.get("text") or "").strip(), (r.get("language") or "")


# ---------------------------------------------------------------- 対話 AI
def _groq_chat(messages, s):
    key = (s.get("groq_key") or "").strip()
    if not key:
        raise RuntimeError("Groq の API キーが設定されていません")
    body = json.dumps({"model": s["groq_model"], "messages": messages, "temperature": 0.5}).encode()
    r = _post("https://api.groq.com/openai/v1/chat/completions", body,
              {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, timeout=90)
    return r["choices"][0]["message"]["content"]


def _gemini_chat(messages, s):
    key = (s.get("gemini_key") or "").strip()
    if not key:
        raise RuntimeError("Gemini の API キーが設定されていません")
    sys_txt = "\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
                for m in messages if m["role"] != "system"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{s['gemini_model']}:generateContent"
    base = {"contents": contents, "systemInstruction": {"parts": [{"text": sys_txt}]}}
    hdr = {"x-goog-api-key": key, "Content-Type": "application/json"}
    try:   # まず Google 検索つきで。無料枠で使えないモデルなら検索なしでやり直す
        r = _post(url, json.dumps({**base, "tools": [{"google_search": {}}]}).encode(), hdr, timeout=90)
    except ApiError as e:
        if e.code not in (400, 403, 429):
            raise
        r = _post(url, json.dumps(base).encode(), hdr, timeout=90)
    parts = ((r.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts)


LANG_HINT = re.compile(r"(英語|英文|発音|文法|単語|翻訳|訳して|english|grammar|pronunc|translate|how do you say)", re.I)


def chat(history, text, s=None):
    """history: [{"role","content"}](一時的な会話の記憶)。返り値: 声で読む部分, 画面用の部分"""
    s = s or settings()
    llm = s["llm"]
    if s.get("lang_llm") in ("gemini", "groq") and LANG_HINT.search(text):
        llm = s["lang_llm"]
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history[-12:] + [{"role": "user", "content": text}]
    out = _gemini_chat(messages, s) if llm == "gemini" else _groq_chat(messages, s)
    count("llm")
    return split_screen(out)


def split_screen(text):
    text = (text or "").strip()
    if SCREEN_MARK in text:
        speech, screen = text.split(SCREEN_MARK, 1)
        return _clean_speech(speech), screen.strip()
    return _clean_speech(text), ""


def _clean_speech(t):
    t = re.sub(r"https?://\S+", "", t)                       # URL は読まない
    t = re.sub(r"[*_#`>|]+", "", t)                          # マークダウンの記号
    t = re.sub(r"\[(\d+)\]", "", t)                          # 出典番号
    return re.sub(r"[ \t]+", " ", t).strip()


# ---------------------------------------------------------------- 音声合成(日本語と英語を読み分け)
JA = re.compile(r"[぀-ヿ㐀-鿿ｦ-ﾟ]")


def split_lang(text):
    parts = [p for p in re.split(r"(?<=[。！？!?\.\n])\s*", text) if p.strip()]
    out = []
    for p in parts:
        lang = "ja" if JA.search(p) else "en"
        if out and out[-1][0] == lang:
            out[-1] = (lang, out[-1][1] + " " + p)
        else:
            out.append((lang, p))
    return out


def tts_files(text, outdir, s=None):
    """読み上げ用の mp3 を言語ごとに作る。返り値: [ファイル]"""
    s = s or settings()
    files = []
    for i, (lang, chunk) in enumerate(split_lang(text)):
        voice = s["voice_ja"] if lang == "ja" else s["voice_en"]
        path = os.path.join(outdir, f"say-{i}.mp3")
        r = subprocess.run([EDGE_TTS, "--voice", voice, "--text", chunk, "--write-media", path],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or not os.path.exists(path):
            raise RuntimeError("音声合成(Edge-TTS)に失敗しました: " + (r.stderr or "")[-200:])
        files.append(path)
    count("tts")
    return files


def check_keys(s=None):
    """「確認」ボタン用。キーが使えるかだけを、ほとんど無料枠を使わずに確かめる。"""
    s = s or settings()
    res = {}
    for name, url, hdr in (
        ("groq", "https://api.groq.com/openai/v1/models", {"Authorization": f"Bearer {(s.get('groq_key') or '').strip()}"}),
        ("gemini", "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
         {"x-goog-api-key": (s.get("gemini_key") or "").strip()}),
    ):
        if not (s.get(f"{name}_key") or "").strip():
            res[name] = "none"
            continue
        try:
            urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "multi-frost-server", **hdr}), timeout=20).read(200)
            res[name] = "ok"
        except urllib.error.HTTPError as e:
            res[name] = "bad" if e.code in (400, 401, 403) else f"err{e.code}"
        except OSError:
            res[name] = "net"
    return res
