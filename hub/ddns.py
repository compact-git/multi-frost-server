"""ダイナミック DNS(マイクラ専用)。

マイクラを「ポート開放」で公開するときに、参加者が入る名前(マイクラの設定の「公開する名前」)へ、
いまのグローバル IP アドレスを知らせる。作りは VPN Frost SE(lib/vfse/dyndns.py、MIT・© compact)と同じ:
- mydns   … MyDNS.jp(おすすめ)
- duckdns … DuckDNS
- cloudflare … Cloudflare で管理している自分のドメイン(API トークン)。A・AAAA を作る・書き換える(プロキシは必ずオフ)
- dyndns2 … No-IP・Dynu など(dyndns2 方式)。IPv4 だけ
- url     … サービスが案内する「更新用の URL」を開く({ip} / {ipv6} を置き換える。IPv4 用は 1 行に 1 つ、いくつでも)
- none    … 使わない

通知するのは「マイクラが ON・公開のしかたがポート開放・VPN Frost SE が入っていない」ときだけ。
VPN Frost SE が入っているあいだは、ダイナミック DNS は VPN Frost SE の受け持ち(同じ名前を 2 か所から通知しない)。
そのあいだも、ここの設定は消さずに残す(VPN Frost SE を外したら、そのまま元どおり使える)。
設定は cfg["mc_ddns"]、結果は STATE_DIR/mc-ddns.json。パスワード・トークンは画面に返さない。
"""
import base64
import datetime
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from core import STATE_DIR, load_config, module_cfg, save_config

SERVICES = ("mydns", "duckdns", "cloudflare", "dyndns2", "url", "none")
NOTIFY_INTERVAL = 3600          # IP が変わらなくても 1 時間ごとに通知する
CHECK_EVERY = 300               # 確かめるのは 5 分ごと
IP_CHECK_URLS = ["https://api.ipify.org", "https://ipv4.icanhazip.com", "https://checkip.amazonaws.com"]
IP6_CHECK_URLS = ["https://api6.ipify.org", "https://ipv6.icanhazip.com"]
MYDNS_NOTIFY = {"ipv4": "https://ipv4.mydns.jp/login.html", "ipv6": "https://ipv6.mydns.jp/login.html"}
DUCKDNS_UPDATE = "https://www.duckdns.org/update"
CF_API = "https://api.cloudflare.com/client/v4"
DYNDNS2_PRESETS = {"noip": "dynupdate.no-ip.com", "dynu": "api.dynu.com"}
SUFFIX_HINTS = (
    ("mydns.jp", "mydns", ""),
    ("duckdns.org", "duckdns", ""),
    (".ddns.net", "dyndns2", "noip"), (".hopto.org", "dyndns2", "noip"), (".zapto.org", "dyndns2", "noip"),
    (".sytes.net", "dyndns2", "noip"), (".myftp.org", "dyndns2", "noip"), (".servebeer.com", "dyndns2", "noip"),
    (".dynu.net", "dyndns2", "dynu"), (".freeddns.org", "dyndns2", "dynu"), (".mywire.org", "dyndns2", "dynu"),
)
STATUS = os.path.join(STATE_DIR, "mc-ddns.json")
SECRETS = ("mydns_password", "duckdns_token", "cloudflare_token", "dyndns2_password")
_LOCK = threading.Lock()


# ---------------------------------------------------------------- 設定
def _migrate(cfg):
    """前の DDNS カード(modules.ddns.settings)の設定を移す。1 回だけ。"""
    old = ((cfg.get("modules") or {}).get("ddns") or {})
    s = old.get("settings") or {}
    on = bool(old.get("enabled"))
    urls = "\n".join(u.strip() for u in (s.get("custom_urls") or "").splitlines() if u.strip())
    d = {"mydns_id": s.get("mydns_id", ""), "mydns_password": s.get("mydns_password", ""),
         "ipv6": bool(s.get("mydns_ipv6")), "url4": urls}
    if on and d["mydns_id"] and d["mydns_password"]:
        d["service"] = "mydns"
    elif on and urls:
        d["service"] = "url"
    else:
        d["service"] = "none"
    d["migrated_urls"] = bool(urls and d["service"] == "mydns")   # MyDNS と URL の両方を使っていた
    return d


def settings(cfg=None):
    cfg = cfg or load_config()
    d = dict(cfg.get("mc_ddns") or _migrate(cfg))
    if d.get("service") not in SERVICES:
        d["service"] = "none"
    for k, v in (("mydns_id", ""), ("mydns_password", ""), ("duckdns_token", ""), ("cloudflare_token", ""),
                 ("dyndns2_server", DYNDNS2_PRESETS["noip"]), ("dyndns2_user", ""), ("dyndns2_password", ""),
                 ("url4", ""), ("url6", ""), ("ipv6", False)):
        d.setdefault(k, v)
    return d


def fqdn(cfg=None):
    """参加者が入る名前(マイクラの「公開する名前」から、ポート番号などを外したもの)。"""
    cfg = cfg or load_config()
    v = (module_cfg(cfg, "minecraft")["settings"].get("public_name") or "").strip()
    v = re.sub(r"(?i)^[a-z]+://", "", v).split("/")[0].strip()
    return v.rsplit(":", 1)[0] if v.count(":") == 1 else v


def guess(name):
    f = (name or "").lower()
    for suf, svc, preset in SUFFIX_HINTS:
        if f.endswith(suf):
            return svc, preset
    return "", ""


def duck_domain(name):
    f = (name or "").lower()
    return f[:-len(".duckdns.org")].split(".")[-1] if f.endswith(".duckdns.org") else ""


def configured(d, name):
    s = d["service"]
    if s == "mydns":
        return bool(d["mydns_id"] and d["mydns_password"])
    if s == "duckdns":
        return bool(d["duckdns_token"] and duck_domain(name))
    if s == "cloudflare":
        return bool(d["cloudflare_token"] and "." in (name or "") and not _is_ip(name))
    if s == "dyndns2":
        return bool(d["dyndns2_server"] and d["dyndns2_user"] and d["dyndns2_password"] and name)
    if s == "url":
        return bool(d["url4"].strip() or d["url6"].strip())
    return False


def _is_ip(s):
    import ipaddress
    try:
        ipaddress.ip_address(s or "")
        return True
    except ValueError:
        return False


def _mask_url(u):
    return u.split("?", 1)[0] + ("?●●●●" if "?" in u else "")


def blocked():
    """ダイナミック DNS を使えない理由(使えるなら "")。"""
    import vpn
    if vpn.installed():
        return "vfse"
    return ""


def active(cfg=None):
    """いま通知する条件がそろっているか(マイクラが ON・ポート開放・VPN Frost SE なし)。"""
    cfg = cfg or load_config()
    m = module_cfg(cfg, "minecraft")
    return bool(m["enabled"] and m["settings"].get("publish") == "port" and not blocked())


def _status():
    try:
        with open(STATUS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_status(st):
    os.makedirs(os.path.dirname(STATUS), exist_ok=True)
    tmp = STATUS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, STATUS)


def view():
    """画面向け(パスワード・トークンは返さない)。"""
    cfg = load_config()
    d, name = settings(cfg), fqdn(cfg)
    out = {"service": d["service"], "name": name, "ipv6": bool(d["ipv6"]),
           "mydns_id": d["mydns_id"], "mydns_has_password": bool(d["mydns_password"]),
           "duckdns_has_token": bool(d["duckdns_token"]), "cloudflare_has_token": bool(d["cloudflare_token"]),
           "dyndns2_server": d["dyndns2_server"], "dyndns2_user": d["dyndns2_user"],
           "dyndns2_has_password": bool(d["dyndns2_password"]),
           "url4": "\n".join(_mask_url(u) for u in d["url4"].splitlines() if u.strip()),
           "url4_set": bool(d["url4"].strip()), "url6": _mask_url(d["url6"]) if d["url6"] else "", "url6_set": bool(d["url6"]),
           "configured": configured(d, name), "active": active(cfg), "blocked": blocked(),
           "guess": guess(name)[0], "guess_preset": guess(name)[1], "migrated_urls": bool(d.get("migrated_urls")),
           "status": _status()}
    if out["blocked"] == "vfse":
        import vpn
        info = vpn._vfse_status() or {}
        out["vfse_fqdn"] = info.get("fqdn", "")
        out["vfse_ddns"] = info.get("ddns") or None
    return out


def save(data):
    """画面からの保存。VPN Frost SE が入っているあいだは断る(呼ぶ側で 409)。"""
    if blocked():
        raise PermissionError("vfse")
    cfg = load_config()
    d, name = settings(cfg), fqdn(cfg)
    svc = data.get("service")
    if svc not in SERVICES:
        raise ValueError("サービスの選び方が正しくありません")
    d["service"] = svc
    for k in ("mydns_id", "dyndns2_server", "dyndns2_user"):
        if k in data:
            d[k] = str(data[k] or "").strip()
    for k in SECRETS:                    # 空のままなら今の値のまま
        if (data.get(k) or "").strip():
            d[k] = data[k].strip()
    for k in ("url4", "url6"):           # 伏せて出したもの(●●●●)がそのまま返ってきたら、今の値のまま
        if k in data and "●" not in (data.get(k) or ""):
            d[k] = "\n".join(u.strip() for u in (data[k] or "").splitlines() if u.strip())
    d["ipv6"] = bool(data.get("ipv6")) and svc in ("mydns", "duckdns", "cloudflare", "url")
    if svc == "cloudflare" and (not name or "." not in name or _is_ip(name)):
        raise ValueError("Cloudflare を使うときは、マイクラの「公開する名前」を自分のドメインの名前(例: mc.example.com)にしてください(IP アドレスでは使えません)")
    if svc == "cloudflare" and not d["cloudflare_token"]:
        raise ValueError("Cloudflare の API トークンを入れてください")
    if svc == "duckdns" and not name.lower().endswith(".duckdns.org"):
        raise ValueError("DuckDNS を使うときは、マイクラの「公開する名前」を 〇〇.duckdns.org にしてください")
    if svc == "url":
        for u in d["url4"].splitlines() + ([d["url6"]] if d["url6"] else []):
            if not re.match(r"(?i)^https?://", u):
                raise ValueError("更新用の URL は https:// か http:// で始めてください")
    d.pop("migrated_urls", None)
    cfg["mc_ddns"] = d
    save_config(cfg)
    return view()


# ---------------------------------------------------------------- 通信
def _get(url, headers=None, timeout=20, data=None, method=None):
    h = {"User-Agent": "multi-frost-server"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h, data=data, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


# ---------------------------------------------------------------- Cloudflare(VPN Frost SE の lib/vfse/dyndns.py と同じ作り)
def _cf(token, method, path, body=None):
    """Cloudflare の API を呼ぶ。失敗したら RuntimeError(Cloudflare の理由つき)。"""
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    try:
        _code, text = _get(CF_API + path, headers=headers, data=data, method=method, timeout=30)
    except urllib.error.HTTPError as e:      # 4xx も本文の JSON から理由を取る
        text = e.read().decode("utf-8", "replace")
    try:
        j = json.loads(text)
    except ValueError:
        raise RuntimeError("Cloudflare: %s" % text[:60])
    if not j.get("success"):
        errs = j.get("errors") or [{}]
        raise RuntimeError("Cloudflare: %s" % (errs[0].get("message") or "error")[:80])
    return j.get("result")


def cf_zone(token, name):
    """名前(mc.example.co.jp)が入っているゾーンの ID。後ろから順に探す(利用者にゾーン ID を入れさせない)。"""
    parts = (name or "").strip(".").lower().split(".")
    for i in range(len(parts) - 1):
        res = _cf(token, "GET", "/zones?" + urllib.parse.urlencode({"name": ".".join(parts[i:])}))
        if res:
            return res[0]["id"]
    raise RuntimeError("Cloudflare: zone not found for %s" % name)


def cf_set(token, name, rtype, content, ttl=1):
    """name の rtype(A・AAAA)のレコードを content にする(なければ作る)。プロキシ(オレンジの雲)は必ずオフ。
    戻り値: "ok"(プロキシをオフにしたときは "ok proxy-off")"""
    zid = cf_zone(token, name)
    recs = _cf(token, "GET", "/zones/%s/dns_records?%s" % (zid, urllib.parse.urlencode({"type": rtype, "name": name})))
    body = {"type": rtype, "name": name, "content": content, "ttl": ttl, "proxied": False}
    if not recs:
        _cf(token, "POST", "/zones/%s/dns_records" % zid, body)
        return "ok"
    r = recs[0]
    if r.get("content") == content and not r.get("proxied"):
        return "ok"
    _cf(token, "PATCH", "/zones/%s/dns_records/%s" % (zid, r["id"]), body)
    return "ok proxy-off" if r.get("proxied") else "ok"


def _basic(user, pw):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


def public_ip(v6=False):
    for u in (IP6_CHECK_URLS if v6 else IP_CHECK_URLS):
        try:
            st, body = _get(u, timeout=10)
            ip = body.strip()
            if st == 200 and ((":" in ip) if v6 else ip.count(".") == 3):
                return ip
        except Exception:  # noqa: BLE001
            continue
    return ""


def _send(d, name, kind, ip):
    s = d["service"]
    if s == "mydns":
        code, body = _get(MYDNS_NOTIFY[kind], headers=_basic(d["mydns_id"], d["mydns_password"]))
        ok = code == 200 and "login failed" not in body.lower()
        return ok, "ok" if ok else "failed"
    if s == "duckdns":
        q = {"domains": duck_domain(name), "token": d["duckdns_token"]}
        if kind == "ipv6":
            q["ipv6"] = ip
        else:
            q["ip"] = ""
        code, body = _get(DUCKDNS_UPDATE + "?" + urllib.parse.urlencode(q))
        ok = code == 200 and body.strip().startswith("OK")
        return ok, "ok" if ok else (body.strip()[:40] or "failed")
    if s == "cloudflare":
        if not ip:
            return False, "no ip"
        return True, cf_set(d["cloudflare_token"], name, "AAAA" if kind == "ipv6" else "A", ip)
    if s == "dyndns2":
        if kind == "ipv6":
            return True, "skip"
        q = urllib.parse.urlencode({"hostname": name, "myip": ip})
        code, body = _get(f"https://{d['dyndns2_server'].strip().strip('/')}/nic/update?{q}",
                          headers=_basic(d["dyndns2_user"], d["dyndns2_password"]))
        word = body.strip().split(" ")[0].lower() if body.strip() else ""
        ok = code == 200 and word in ("good", "nochg")
        return ok, "ok" if ok else (body.strip()[:40] or "failed")
    if s == "url":
        urls = [u for u in d["url4"].splitlines() if u.strip()] if kind == "ipv4" else ([d["url6"]] if d["url6"] else [])
        if not urls:
            return True, "skip"
        bad = []
        for u in urls:
            u = u.replace("{ip}", ip if kind == "ipv4" else "").replace("{ipv6}", ip if kind == "ipv6" else "")
            try:
                code, _ = _get(u)
            except Exception as e:  # noqa: BLE001
                code = str(e)[:40]
            if code != 200:
                bad.append(f"{u.split('/')[2]}: {code}")
        return not bad, "ok" if not bad else "; ".join(bad)
    return True, "skip"


def notify(force=False):
    """必要なときだけ通知する(IP が変わった・前回失敗した・サービスを変えた・前回の成功から 1 時間)。"""
    with _LOCK:
        cfg = load_config()
        if not active(cfg) and not force:
            return _status()
        if blocked():
            return _status()
        d, name = settings(cfg), fqdn(cfg)
        if d["service"] == "none" or not configured(d, name):
            return _status()
        st = _status()
        ip = public_ip()
        ip6 = public_ip(v6=True) if d["ipv6"] else ""
        now = time.time()
        due = (force or not st.get("ok") or st.get("service") != d["service"] or ip != st.get("ip")
               or ip6 != st.get("ip6", "") or now - st.get("last", 0) >= NOTIFY_INTERVAL)
        if not due:
            return st
        results, ok = {}, True
        for k in ["ipv4"] + (["ipv6"] if d["ipv6"] else []):
            try:
                good, msg = _send(d, name, k, ip6 if k == "ipv6" else ip)
            except Exception as e:  # noqa: BLE001
                good, msg = False, f"error: {str(e)[:80]}"
            results[k] = msg
            ok &= good
        st = {"service": d["service"], "ok": ok, "ip": ip, "ip6": ip6, "last": now if ok else st.get("last", 0),
              "time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "results": results}
        _save_status(st)
        return st


def loop():
    while True:
        try:
            notify()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(CHECK_EVERY)


def start():
    threading.Thread(target=loop, daemon=True).start()
