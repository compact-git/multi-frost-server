"""VPN(VPN Frost SE = VPN Frost Server)との同居。

VPN Frost SE は別のキット(compact-git/vpn-frost-server)。ここでは
  - 導入(導入スクリプトをそのまま動かす。端末がないので「ブラウザで設定」の形で終わる)
  - 設定コード・開くアドレスを記録から拾って、カードに目立つように出す
  - 有効 / 無効(VPN Frost SE のユニットと strongSwan を止める・動かす。ファイルは残す)
  - 取り外し(VPN Frost SE の uninstall.sh)
  - Docker の FORWARD(DROP)で VPN の端末の通信が落ちないよう、DOCKER-USER に許可を入れる
  - MyDNS の通知を VPN Frost SE が受け持っているかの判定(DDNS カードで二重に通知しない)
だけを受け持つ。VPN の設定そのもの(ユーザー・証明書など)は VPN Frost SE の画面で行う。

/etc/vpn-frost-se/config.json には管理パスワードも入っているので、ここで読むのは
mydns.enabled・pool・tap・tap_subnet・dns・web_port・mode だけ。ほかは画面にもログにも出さない。
"""
import ipaddress
import json
import os
import re
import subprocess
import threading
import time

from core import LOG_DIR, STATE_DIR, VERSIONS, run, sh

APP = "/opt/vpn-frost-se"
CFG = "/etc/vpn-frost-se/config.json"
SETUP = "/var/lib/vpn-frost-se/setup.json"
NOTE = os.path.join(STATE_DIR, "vpn-setup.json")          # 設定コード(ブラウザでの初期設定が終わるまで)
UNITS_SAVED = os.path.join(STATE_DIR, "vpn-units.json")   # 無効にしたときに止めたユニット
UNITS = ["vfse-web", "vfse-net", "vfse-sync.timer", "vfse-watchdog.timer", "vfse-mydns.timer",
         "vfse-dnsmasq", "vfse-wifi-watch", "strongswan"]
DOCKER_TOOL = "/opt/multi-frost-server/tools/mfs-docker-vpn"


# ---------------------------------------------------------------- 読み取り
def installed():
    return os.path.isfile(os.path.join(APP, "VERSION"))


def version():
    try:
        with open(os.path.join(APP, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def waiting():
    """ブラウザでの初期設定を待っている。"""
    return installed() and os.path.isfile(SETUP)


def configured():
    return installed() and os.path.isfile(CFG) and not os.path.isfile(SETUP)


def _cfg():
    """config.json から、必要な値だけを取り出す(パスワードなどは持ち出さない)。"""
    try:
        with open(CFG, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        return {}
    my = c.get("mydns") if isinstance(c.get("mydns"), dict) else {}
    return {"mydns": bool(my.get("enabled")), "pool": str(c.get("pool") or ""),
            "tap": str(c.get("tap", "vfse") or ""), "tap_subnet": str(c.get("tap_subnet") or ""),
            "dns": [str(x) for x in (c.get("dns") or []) if isinstance(x, str)],
            "web_port": int(c.get("web_port") or 0) or None, "mode": str(c.get("mode") or "new")}


def ui_port():
    return _cfg().get("web_port") or int(VERSIONS.get("VPN_FROST_UI_PORT") or 9443)


def _active(unit):
    return sh(["systemctl", "is-active", unit]) == "active"


def mydns_active():
    """VPN Frost SE が MyDNS に通知している(設定で ON、かつ通知のタイマーが動いている)。"""
    return installed() and _cfg().get("mydns", False) and _active("vfse-mydns.timer")


def lan_ip():
    """Pi の LAN のアドレス(既定の経路の送り元)。VPN の tap などのアドレスを選ばないように。"""
    m = re.search(r"\bsrc (\d+\.\d+\.\d+\.\d+)", sh("ip -4 route get 1.1.1.1"))
    if m:
        return m.group(1)
    ips = [x for x in sh("hostname -I").split() if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", x)]
    return ips[0] if ips else ""


_INFO = {"t": 0, "v": {}}


def _vfse_status():
    """`vfse status` の結果(1 分ためる)。証明書の残り日数・つながっている端末の数など。"""
    if time.time() - _INFO["t"] < 60:
        return _INFO["v"]
    v = {}
    try:
        r = subprocess.run(["/usr/local/sbin/vfse", "status"], capture_output=True, text=True, timeout=20)
        j = json.loads(r.stdout)
        cert = j.get("cert") if isinstance(j.get("cert"), dict) else {}
        sas = j.get("ikev2_sessions")
        v = {"fqdn": j.get("fqdn") or "", "hub": j.get("hub") or "",
             "cert_mode": cert.get("mode") or "", "cert_days": cert.get("days_left"),
             "sessions": len(sas) if isinstance(sas, list) else (sas if isinstance(sas, int) else None),
             "ddns": j.get("ddns") if isinstance(j.get("ddns"), dict) else None}   # v0.3.7〜(秘密の値は入っていない)
    except Exception:  # noqa: BLE001
        pass
    _INFO.update(t=time.time(), v=v)
    return v


_RDNS = {"t": 0, "v": []}


def router_dns():
    """ルーター(DHCP)がいま配っている DNS(VPN Frost SE の調べ方をそのまま使う。10 分ためる)。"""
    if time.time() - _RDNS["t"] < 600:
        return _RDNS["v"]
    v = []
    try:
        r = subprocess.run(["python3", "-c", "import sys; sys.path.insert(0, '/opt/vpn-frost-se/lib'); "
                            "from vfse import dhcpdns; print(','.join(dhcpdns.lookup(use_cache=False)))"],
                           capture_output=True, text=True, timeout=15)
        v = [x for x in r.stdout.strip().split(",") if x]
    except Exception:  # noqa: BLE001
        pass
    _RDNS.update(t=time.time(), v=v)
    return v


def note():
    try:
        with open(NOTE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def status(adblock_on=False):
    inst = installed()
    st = {"installed": inst, "version": version() if inst else "",
          "configured": configured(), "waiting": waiting(),
          "ui_port": ui_port(), "install_url": VERSIONS.get("VPN_FROST_INSTALL_URL") or "",
          "lan_ip": lan_ip()}
    if st["waiting"]:
        if not os.path.exists(NOTE):
            _note_from_log()
        n = note()
        st["setup_code"] = n.get("code", "")
        st["setup_urls"] = n.get("urls", [])
    elif os.path.exists(NOTE):
        try:
            os.remove(NOTE)          # 初期設定が終わったら、控えておいたコードは消す
        except OSError:
            pass
    if st["configured"]:
        c = _cfg()
        st["running"] = _active("strongswan") or _active("vfse-net")
        st["mydns"] = c.get("mydns", False)
        st.update(_vfse_status())
        # VPN Frost SE は、初期設定のときにルーター(DHCP)が配っていた DNS を覚えて、そのまま VPN の端末に配る。
        # ふつうはルーターが Pi(広告ブロック)を配っているので何もしなくてよいが、初期設定のあとで
        # ルーターの DNS を Pi に変えたときは、覚えている DNS が古いままになる。そのときだけ案内する。
        ip = st["lan_ip"]
        st["dns_hint"] = bool(adblock_on and ip and ip not in c.get("dns", []) and ip in router_dns())
    return st


# ---------------------------------------------------------------- 導入・有効・無効・取り外し
INSTALL_LOG = os.path.join(LOG_DIR, "vpn-install.log")   # /var/log は WriteCache で消えることがある
INSTALL_UNIT = "mfs-vpn-install"


def _save_note(text):
    """導入の記録から、開くアドレスと設定コードを拾って控える(0600)。"""
    codes = re.findall(r"\|\s*(\d{4}-\d{4})\s*\|", text) or re.findall(r"\b(\d{4}-\d{4})\b", text)
    urls = []
    for u in re.findall(r"https://[0-9.]+:\d+/", text):
        if u not in urls:
            urls.append(u)
    if not codes:
        return False
    os.makedirs(STATE_DIR, exist_ok=True)
    fd = os.open(NOTE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"code": codes[-1], "urls": urls[:4], "time": time.time()}, f)
    return True


def _note_from_log():
    """管理画面が途中で再起動して(キットの更新など)、コードを控えそこねたとき用。"""
    try:
        with open(INSTALL_LOG, encoding="utf-8", errors="replace") as f:
            _save_note(f.read()[-20000:])
    except OSError:
        pass


def install(job):
    url = VERSIONS.get("VPN_FROST_INSTALL_URL")
    if not url:
        raise RuntimeError("VPN Frost SE の導入スクリプトの場所が決まっていません(versions.lock)")
    if not re.fullmatch(r"https://[A-Za-z0-9./_\-]+", url):
        raise RuntimeError("導入スクリプトの場所が正しくありません(versions.lock)")
    job.write("VPN Frost SE を入れます。SoftEther VPN をソースから組み立てるので、Pi 5 で 10 分前後かかります。")
    # 管理画面の外(別のサービス)で動かす:途中でキットの更新などで管理画面が再起動しても、導入は止まらない
    if _active(INSTALL_UNIT):
        job.write("前に始めた導入がまだ動いています。その続きを表示します。")
    else:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(INSTALL_LOG, "w", encoding="utf-8"):
            pass
        subprocess.run(["systemctl", "reset-failed", INSTALL_UNIT], capture_output=True)
        r = subprocess.run(["systemd-run", f"--unit={INSTALL_UNIT}", "--collect", "--setenv=HOME=/root",
                            f"--property=StandardOutput=append:{INSTALL_LOG}",
                            f"--property=StandardError=append:{INSTALL_LOG}", "--property=StandardInput=null",
                            "/bin/bash", "-c", f"wget -qO /tmp/vpn-frost-install '{url}' && exec bash /tmp/vpn-frost-install"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("導入を始められませんでした: " + (r.stderr or r.stdout).strip()[-300:])
    pos = 0
    time.sleep(1)
    while True:
        chunk = ""
        try:
            with open(INSTALL_LOG, encoding="utf-8", errors="replace") as f:
                f.seek(pos)
                chunk = f.read()
                pos = f.tell()
            for ln in chunk.splitlines():
                job.write(re.sub(r"\x1b\[[0-9;]*m", "", ln))
        except OSError:
            pass
        if not _active(INSTALL_UNIT) and not chunk:
            break
        time.sleep(2)
    res = sh(["systemctl", "show", "-p", "Result", "--value", INSTALL_UNIT])
    if not installed():
        raise RuntimeError("VPN Frost SE を入れられませんでした。上の記録を確認してください" + (f"({res})" if res else ""))
    if waiting():
        if _save_note("\n".join(job.log[-400:])):
            job.write("入りました。VPN のカードに出ている「設定コード」と「開くアドレス」で、ブラウザでの設定を続けてください。")
        else:
            job.write("入りました。設定コードを記録から拾えませんでした。カードの「設定コードを出し直す」を押してください。")
    else:
        job.write("入りました(設定済みだったので、更新になりました)")
    docker_rules()
    import wifi
    wifi.ensure_guard()   # VPN Frost SE は、Wi-Fi の見張りを Multi Frost Server に任せる


def new_code(job):
    """設定コードを忘れたとき:同じ導入をもう一度動かすと、新しいコードが出る(設定済みなら更新になるだけ)。"""
    if configured():
        raise RuntimeError("初期設定は済んでいます。VPN Frost SE の画面でログインしてください")
    install(job)


def enable(job):
    if not installed():
        install(job)
        return
    try:
        with open(UNITS_SAVED, encoding="utf-8") as f:
            units = json.load(f)
    except (OSError, ValueError):
        units = [u for u in UNITS if sh(["systemctl", "is-enabled", u]) in ("enabled", "disabled")]
        if _cfg().get("mode") == "new":
            units.append("vpnserver")
    for u in units:
        run(["systemctl", "enable", "--now", u], job, check=False)
    try:
        os.remove(UNITS_SAVED)
    except OSError:
        pass
    docker_rules()
    job.write("VPN を動かしました")


def disable(job):
    """VPN を止める(VPN Frost SE と strongSwan。SoftEther は、VPN Frost SE が新しく入れたものだけ)。
    設定・証明書・ユーザーは残す。"""
    if not installed():
        return
    units = [u for u in UNITS if sh(["systemctl", "is-enabled", u]) == "enabled" or _active(u)]
    if _cfg().get("mode") == "new" and (sh(["systemctl", "is-enabled", "vpnserver"]) == "enabled" or _active("vpnserver")):
        units.append("vpnserver")
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(UNITS_SAVED, "w", encoding="utf-8") as f:
        json.dump(units, f)
    for u in units:
        run(["systemctl", "disable", "--now", u], job, check=False)
    docker_rules()
    job.write("VPN を止めました(設定・証明書・ユーザーは残っています。ON にすると元どおり動きます)")


def uninstall(job, purge=False):
    if not installed():
        raise RuntimeError("VPN Frost SE は入っていません")
    run(["bash", os.path.join(APP, "uninstall.sh"), *(["--purge"] if purge else [])], job)
    for p in (NOTE, UNITS_SAVED):
        try:
            os.remove(p)
        except OSError:
            pass
    docker_rules()
    job.write("VPN Frost SE を外しました。SoftEther VPN 本体とユーザーは残っています"
              + ("" if purge else "(設定・証明書も残っているので、もう一度入れると元どおりになります)"))


# ---------------------------------------------------------------- Docker と VPN の中継
def docker_rules():
    """Docker は FORWARD を DROP にするので、VPN の端末の範囲を DOCKER-USER で通す(tools/mfs-docker-vpn)。"""
    if os.path.exists(DOCKER_TOOL):
        subprocess.run(["python3", DOCKER_TOOL], capture_output=True, timeout=60)


def ranges():
    """VPN の端末の範囲(IKEv2 の pool。SoftEther の方式を使うなら tap_subnet も)。止めているときは空。"""
    if not configured() or not (_active("strongswan") or _active("vfse-net")):
        return []
    c = _cfg()
    out = []
    for n in (c.get("pool"), c.get("tap_subnet") if c.get("tap") else ""):
        try:
            if n:
                out.append(str(ipaddress.ip_network(n, strict=False)))
        except ValueError:
            pass
    return sorted(set(out))


def watch():
    """VPN Frost SE の画面で範囲が変わっても追いつくよう、5 分ごとに DOCKER-USER を合わせる。"""
    def loop():
        time.sleep(60)
        while True:
            try:
                if installed() or os.path.exists(UNITS_SAVED):
                    docker_rules()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(300)
    threading.Thread(target=loop, daemon=True).start()
