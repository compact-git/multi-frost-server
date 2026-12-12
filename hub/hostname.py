"""ホスト名(Pi の名前)の確認と変更。

openmediavault は、ホスト名が 15 文字を超えると Windows のファイル共有(SMB/CIFS)を有効にできない
(NetBIOS 名の上限。OMV の SMB の設定は、OMV が記録しているホスト名の長さを見て止める)。
SMB の設定に別名(netbios name)を書いても、この確認は通らない。そこで、長いときは NAS のカードで知らせ、
ここから短い名前に変えられるようにする。

OMV の「ネットワーク → 全般」でホスト名を変えて「適用」すると、OMV のネットワーク設定(systemd-networkd)まで
書き出され、キットが使う NetworkManager の設定とぶつかって通信が切れるおそれがある。
ここでは OMV の記録(conf.system.network.dns)を直接書き換え、hostname / hosts / postfix(と、使っていれば samba)
だけを反映する。avahi の設定も OMV に書き直させない(OMV は自分が記録している機器だけに絞って書き、
Wi-Fi でつないでいる Pi では「名前.local」が引けなくなる。実機で確認)。

Raspberry Pi OS の cloud-init は、起動のたびに user-data のホスト名へ戻すことがあるので、
bootfs の user-data も書き換える(念のため preserve_hostname も入れる)。
"""
import json
import os
import re
import shutil
import socket
import time
import xml.etree.ElementTree as ET

from core import run, sh

SMB_MAX = 15
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
USER_DATA = ["/boot/firmware/user-data", "/boot/user-data"]
CLOUD_CFG = "/etc/cloud/cloud.cfg.d/99-multi-frost-hostname.cfg"
OMV_XML = "/etc/openmediavault/config.xml"
_omv_cache = {"mtime": None, "v": None}


def current():
    return sh("hostname") or socket.gethostname()


def _omv_xml_read():
    """OMV の記録(config.xml)から (ホスト名, SMB が有効か) を読む。OMV が無ければ (None, False)。"""
    try:
        mt = os.path.getmtime(OMV_XML)
    except OSError:
        return None, False
    if _omv_cache["mtime"] != mt:
        v = (None, False)
        try:
            root = ET.parse(OMV_XML).getroot()
            h = root.findtext(".//system/network/dns/hostname")
            smb = (root.findtext(".//services/smb/enable") or "0").strip()
            v = ((h or "").strip() or None, smb in ("1", "true"))
        except (ET.ParseError, OSError):
            pass
        _omv_cache.update(mtime=mt, v=v)
    return _omv_cache["v"]


def suggest(name):
    """15 文字以内の候補。後ろの「-○○」から削り、だめなら 15 文字で切る。"""
    name = (name or "").strip().lower()
    if len(name) <= SMB_MAX:
        return name
    parts = name.split("-")
    while len(parts) > 1 and len("-".join(parts)) > SMB_MAX:
        parts.pop()
    s = "-".join(parts)
    if len(s) > SMB_MAX:
        s = s[:SMB_MAX]
    return s.strip("-") or "multi-frost"


def check_name(name):
    """使えない名前なら理由(日本語)、使えれば None。"""
    if not name:
        return "名前を入力してください"
    if len(name) > SMB_MAX:
        return f"{SMB_MAX} 文字以内にしてください(今は {len(name)} 文字)"
    if not NAME_RE.match(name):
        return "使えるのは半角の英小文字・数字・ハイフン(-)だけです(ハイフンは先頭と末尾に置けません)"
    if name.isdigit():
        return "数字だけの名前は使えません"
    if name in ("localhost", "local"):
        return f"「{name}」は使えません"
    return None


def status():
    h = current()
    omv_name, _ = _omv_xml_read()
    names = [h] + ([omv_name] if omv_name and omv_name != h else [])
    return {"name": h, "length": len(h), "max": SMB_MAX, "omv_name": omv_name,
            "smb_ok": all(len(n) <= SMB_MAX for n in names), "suggest": suggest(h)}


def _replace_in_user_data(text, old, new):
    """user-data の hostname: と fqdn: の行だけを書き換える(改行の形はそのまま)。"""
    out, changed = [], False
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        eol = line[len(body):]
        m = re.match(r"^(hostname|fqdn)(\s*:\s*)([\"']?)([^\"'\s#]+)\3(\s*(?:#.*)?)$", body)
        if m:
            key, sep, q, val, rest = m.groups()
            if val == old:
                val, changed = new, True
            elif key == "fqdn" and val.startswith(old + "."):
                val, changed = new + val[len(old):], True
            body = f"{key}{sep}{q}{val}{q}{rest}"
        out.append(body + eol)
    return "".join(out), changed


def _fix_user_data(job, old, new):
    for p in USER_DATA:
        if not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            job.write(f"{p} を読めませんでした: {e}")
            continue
        text2, changed = _replace_in_user_data(text, old, new)
        if not changed:
            job.write(f"{p} には元の名前の行がありませんでした(変更なし)")
            continue
        bak = p + ".mfs-bak"
        if not os.path.exists(bak):
            shutil.copyfile(p, bak)
        tmp = p + ".mfs-tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text2)
        os.replace(tmp, p)
        job.write(f"{p} のホスト名を書き換えました(元の内容は {os.path.basename(bak)})")
    # user-data が見つからない構成でも、起動時に元の名前へ戻さないようにする
    if os.path.isdir(os.path.dirname(CLOUD_CFG)):
        with open(CLOUD_CFG, "w", encoding="utf-8") as f:
            f.write("# Multi Frost Server: 管理画面で変えたホスト名を、起動時に元へ戻さない\npreserve_hostname: true\n")


def _fix_etc_hosts(old, new):
    try:
        with open("/etc/hosts", encoding="utf-8") as f:
            lines = f.read().splitlines(keepends=True)
    except OSError:
        return
    pat = re.compile(r"(?<![\w.-])" + re.escape(old) + r"(?![\w-])")
    out = [pat.sub(new, ln) if not ln.lstrip().startswith("#") else ln for ln in lines]
    if not any(re.match(r"^\s*127\.0\.1\.1\s", ln) for ln in out):
        out.append(f"127.0.1.1\t{new}\n")
    with open("/etc/hosts", "w", encoding="utf-8") as f:
        f.writelines(out)


def rename(job, new):
    new = (new or "").strip().lower()
    err = check_name(new)
    if err:
        raise RuntimeError(err)
    old = current()
    omv_name, smb_on = _omv_xml_read()
    if new == old and omv_name in (None, new):
        job.write("今と同じ名前です。変更はありません")
        return
    job.write(f"ホスト名を「{old}」から「{new}」に変えます")

    # 1. 起動のたびに cloud-init が元の名前へ戻さないように
    _fix_user_data(job, old, new)

    # 2. OMV が入っていれば OMV の記録を書き換えて、名前にかかわる部分だけ反映する
    if shutil.which("omv-confdbadm") and omv_name is not None:
        raw = sh(["omv-confdbadm", "read", "conf.system.network.dns"])
        try:
            dns = json.loads(raw)
        except json.JSONDecodeError:
            raise RuntimeError("openmediavault のホスト名の記録を読めませんでした") from None
        dns["hostname"] = new
        run(["omv-confdbadm", "update", "conf.system.network.dns", json.dumps(dns)], job)
        run("omv-salt deploy run hostname hosts", job, check=False)
    if current() != new:
        run(["hostnamectl", "set-hostname", new], job)
        _fix_etc_hosts(old, new)
    if current() != new:
        raise RuntimeError("ホスト名を変えられませんでした。上の記録を確認してください")
    if shutil.which("omv-salt") and omv_name is not None:
        # avahi は OMV に書き直させない(OMV は自分の記録にある機器(多くは eth0)だけに絞って書くため、
        # Wi-Fi でつないでいると「名前.local」が引けなくなる)。avahi は下で再起動するだけにする
        states = "postfix" + (" samba" if smb_on else "")
        run(f"omv-salt deploy run {states}", job, check=False)

    # 3. Nextcloud の「信頼するドメイン」に新しい名前を足す(使っていれば)
    try:
        import nccloud
        nccloud.sync_domains(force=True)
    except Exception:  # noqa: BLE001
        pass

    # 4. 新しい名前を家のネットワークに知らせる(最後に。古い名前で開いている画面がここで切れることがある)
    run(["systemctl", "restart", "avahi-daemon"], job, check=False)
    time.sleep(2)
    job.write(f"変更しました。管理画面は http://{new}.local/ で開きます(ログインし直してください)")
    job.write("古い名前をブックマークや他の機器(Windows のネットワークドライブ、Jellyfin のアプリなど)に"
              "登録していれば、新しい名前に直してください")
