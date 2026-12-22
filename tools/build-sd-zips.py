#!/usr/bin/env python3
"""SD カード準備ツールの zip を、キットの種類ごとに作る(release.yml と手元の両方で使う)。

使い方: python3 tools/build-sd-zips.py <出力フォルダ>
  sd-setup/ の中身を、種類(multi / irl / mc / patrol)ごとに書き換えて zip にする。
  版は sd-setup の TAG と versions.lock の KIT_VERSION がそろっていることを確かめる(ずれていたら止める)。
"""
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SD = os.path.join(ROOT, "sd-setup")
KITS = {
    # 種類: (表示名, zip の名前の頭, Windows で押すファイルの名前)
    "multi":  ("Multi Frost Server",  "multi-frost-server",  "MFS-SD-Setup.bat"),
    "irl":    ("IRL Frost Server",    "irl-frost-server",    "IRL-SD-Setup.bat"),
    "mc":     ("MC Frost Server",     "mc-frost-server",     "MC-SD-Setup.bat"),
    "patrol": ("Patrol Frost Server", "patrol-frost-server", "Patrol-SD-Setup.bat"),
}


def kit_version():
    with open(os.path.join(ROOT, "versions.lock"), encoding="utf-8") as f:
        m = re.search(r"^KIT_VERSION=(\S+)", f.read(), re.M)
    return "v" + m.group(1)


def check(tag):
    with open(os.path.join(SD, "mfs-sd-setup.ps1"), encoding="utf-8-sig") as f:
        ps = f.read().replace("\r", "")
    with open(os.path.join(SD, "mfs-sd-setup.sh"), encoding="utf-8") as f:
        sh = f.read()
    errs = []
    if not re.search(rf"^\$Tag = '{re.escape(tag)}'$", ps, re.M):
        errs.append(f"mfs-sd-setup.ps1 の版が {tag} ではありません")
    if not re.search(rf"^TAG={re.escape(tag)}$", sh, re.M):
        errs.append(f"mfs-sd-setup.sh の版が {tag} ではありません")
    with open(os.path.join(ROOT, "install.sh"), encoding="utf-8") as f:
        if not re.search(rf"^DEFAULT_TAG={re.escape(tag)}$", f.read(), re.M):
            errs.append(f"install.sh の DEFAULT_TAG が {tag} ではありません")
    return errs


def build(out):
    tag = kit_version()
    errs = check(tag)
    if errs:
        sys.exit("\n".join(errs))
    os.makedirs(out, exist_ok=True)
    made = []
    for ed, (name, prefix, bat) in KITS.items():
        path = os.path.join(out, f"{prefix}-sd-setup-{tag}.zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for fn in sorted(os.listdir(SD)):
                src = os.path.join(SD, fn)
                with open(src, "rb") as f:
                    data = f.read()
                if fn == "mfs-sd-setup.ps1":
                    data = data.replace(b"$Edition = 'multi'", f"$Edition = '{ed}'".encode())
                    data = data.replace(b"$KitName = 'Multi Frost Server'", f"$KitName = '{name}'".encode())
                elif fn == "mfs-sd-setup.sh":
                    data = data.replace(b"\nED=multi\n", f"\nED={ed}\n".encode())
                    data = data.replace(b'\nKNAME="Multi Frost Server"\n', f'\nKNAME="{name}"\n'.encode())
                elif fn == "MFS-SD-Setup.bat":
                    data = data.replace(b"Multi Frost Server", name.encode())
                    fn = bat
                info = zipfile.ZipInfo(fn, date_time=(2020, 1, 1, 0, 0, 0))
                info.external_attr = (0o755 if fn.endswith(".sh") else 0o644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, data)
        made.append(path)
        # 書き換えが効いたか確かめる
        with zipfile.ZipFile(path) as z:
            ps = z.read("mfs-sd-setup.ps1").decode("utf-8-sig")
            shs = z.read("mfs-sd-setup.sh").decode("utf-8")
            assert f"$Edition = '{ed}'" in ps and f"\nED={ed}\n" in shs, f"{ed} の書き換えに失敗しました"
    return made


if __name__ == "__main__":
    for p in build(sys.argv[1] if len(sys.argv) > 1 else "."):
        print(p)
