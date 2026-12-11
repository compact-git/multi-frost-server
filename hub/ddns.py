"""DDNS 更新(MyDNS / 任意の更新 URL)。Hub 内のスレッドで定期実行する。"""
import base64
import threading
import time
import urllib.request

from core import load_config, module_cfg

LAST = {"time": None, "result": None}


def update_once():
    cfg = load_config()
    m = module_cfg(cfg, "ddns")
    s = m["settings"]
    results = []
    import vpn
    if s.get("mydns_id") and s.get("mydns_password") and vpn.mydns_active():
        # 両方で通知すると二重になる。VPN Frost SE は Let's Encrypt の DNS 認証にも MyDNS を使うので、そちらに任せる
        results.append("MyDNS: VPN Frost SE が通知しています(ここでは通知しません)")
    elif s.get("mydns_id") and s.get("mydns_password"):
        auth = base64.b64encode(f"{s['mydns_id']}:{s['mydns_password']}".encode()).decode()
        hosts = ["https://ipv4.mydns.jp/login.html"]
        if s.get("mydns_ipv6"):
            hosts.append("https://ipv6.mydns.jp/login.html")
        for url in hosts:
            try:
                req = urllib.request.Request(url, headers={"Authorization": "Basic " + auth})
                code = urllib.request.urlopen(req, timeout=30).status
                results.append(f"MyDNS {url.split('//')[1].split('.')[0]}: {'OK' if code == 200 else code}")
            except Exception as e:  # noqa: BLE001
                results.append(f"MyDNS: 失敗 ({e})")
    for url in (s.get("custom_urls") or "").splitlines():
        url = url.strip()
        if url.startswith("https://") or url.startswith("http://"):
            try:
                code = urllib.request.urlopen(url, timeout=30).status
                results.append(f"{url.split('/')[2]}: {code}")
            except Exception as e:  # noqa: BLE001
                results.append(f"{url.split('/')[2]}: 失敗 ({e})")
    LAST["time"] = time.time()
    LAST["result"] = results or ["設定がありません"]
    return LAST


def loop():
    while True:
        try:
            cfg = load_config()
            m = module_cfg(cfg, "ddns")
            if m["enabled"]:
                update_once()
            interval = int(m["settings"].get("interval_min") or 60)
        except Exception:  # noqa: BLE001
            interval = 60
        time.sleep(max(10, interval) * 60)


def start():
    threading.Thread(target=loop, daemon=True).start()
