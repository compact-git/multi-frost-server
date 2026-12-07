"""Google ドライブ保存(OAuth デバイスコード方式・drive.file 範囲)。

利用者の作業は「表示されたコードを google.com/device に入力する」だけ。
クライアント ID は配布者(compact)が Google Cloud で 1 回だけ作り brand.json に入れる。
drive.file 範囲なので、このアプリが作ったファイル以外は読めない・触れない。
"""
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from core import KIT_DIR, STATE_DIR

TOKEN_PATH = os.path.join(STATE_DIR, "gdrive.json")
SCOPE = "https://www.googleapis.com/auth/drive.file"
PENDING = {}
_lock = threading.Lock()


def client():
    try:
        with open(os.path.join(KIT_DIR, "hub", "brand.json"), encoding="utf-8") as f:
            b = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        b = {}
    return b.get("google_client_id", ""), b.get("google_client_secret", "")


def _post(url, data):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b"{}")


def load_token():
    try:
        with open(TOKEN_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_token(t):
    with open(TOKEN_PATH, "w", encoding="utf-8") as f:
        json.dump(t, f)
    os.chmod(TOKEN_PATH, 0o600)


def status():
    cid, _ = client()
    t = load_token()
    return {"configured": bool(cid), "connected": bool(t and t.get("refresh_token")),
            "pending": {k: v for k, v in PENDING.items() if k != "device_code"} if PENDING else None}


def start_link():
    cid, secret = client()
    if not cid:
        raise RuntimeError("配布元のクライアント ID が未設定です(brand.json)")
    r = _post("https://oauth2.googleapis.com/device/code", {"client_id": cid, "scope": SCOPE})
    if "device_code" not in r:
        raise RuntimeError(r.get("error_description") or r.get("error") or "開始できませんでした")
    PENDING.clear()
    PENDING.update({"user_code": r["user_code"], "url": r.get("verification_url", "https://www.google.com/device"),
                    "expires": time.time() + int(r.get("expires_in", 1800)), "device_code": r["device_code"]})
    interval = int(r.get("interval", 5))

    def poll():
        while PENDING and time.time() < PENDING["expires"]:
            time.sleep(interval)
            t = _post("https://oauth2.googleapis.com/token", {
                "client_id": cid, "client_secret": secret, "device_code": PENDING.get("device_code", ""),
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
            if "access_token" in t:
                t["expires_at"] = time.time() + int(t.get("expires_in", 3600)) - 60
                save_token(t)
                PENDING.clear()
                return
            if t.get("error") not in ("authorization_pending", "slow_down"):
                PENDING.clear()
                return
        PENDING.clear()
    threading.Thread(target=poll, daemon=True).start()
    return {"user_code": PENDING["user_code"], "url": PENDING["url"]}


def disconnect():
    t = load_token()
    if t and t.get("refresh_token"):
        try:
            _post("https://oauth2.googleapis.com/revoke", {"token": t["refresh_token"]})
        except Exception:  # noqa: BLE001
            pass
    try:
        os.remove(TOKEN_PATH)
    except FileNotFoundError:
        pass


def access_token():
    with _lock:
        t = load_token()
        if not t:
            raise RuntimeError("Google ドライブに接続していません")
        if time.time() < t.get("expires_at", 0):
            return t["access_token"]
        cid, secret = client()
        r = _post("https://oauth2.googleapis.com/token", {
            "client_id": cid, "client_secret": secret, "refresh_token": t["refresh_token"],
            "grant_type": "refresh_token"})
        if "access_token" not in r:
            raise RuntimeError("トークン更新に失敗: " + str(r.get("error")))
        t["access_token"] = r["access_token"]
        t["expires_at"] = time.time() + int(r.get("expires_in", 3600)) - 60
        save_token(t)
        return t["access_token"]


def _api(method, url, body=None, headers=None):
    h = {"Authorization": "Bearer " + access_token()}
    h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    if data:
        h["Content-Type"] = "application/json; charset=UTF-8"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r, r.read()


def ensure_folder(name):
    t = load_token() or {}
    folders = t.setdefault("folders", {})
    if name in folders:
        return folders[name]
    _, raw = _api("POST", "https://www.googleapis.com/drive/v3/files?fields=id",
                  {"name": name, "mimeType": "application/vnd.google-apps.folder"})
    fid = json.loads(raw)["id"]
    t = load_token()
    t.setdefault("folders", {})[name] = fid
    save_token(t)
    return fid


def upload(path, folder="Multi Frost Server", mime="audio/mp4"):
    fid = ensure_folder(folder)
    size = os.path.getsize(path)
    r, _ = _api("POST", "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable",
                {"name": os.path.basename(path), "parents": [fid]},
                {"X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(size)})
    loc = urllib.parse.urlparse(r.headers["Location"])
    conn = http.client.HTTPSConnection(loc.netloc, timeout=300)
    conn.putrequest("PUT", loc.path + "?" + loc.query)
    conn.putheader("Content-Length", str(size))
    conn.putheader("Content-Type", mime)
    conn.endheaders()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            conn.send(chunk)
    resp = conn.getresponse()
    body = resp.read()
    if resp.status not in (200, 201):
        raise RuntimeError(f"アップロード失敗 {resp.status}: {body[:200]!r}")
    return json.loads(body).get("id")
