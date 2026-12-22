#!/usr/bin/env python3
"""取扱説明書サイトを組み立てる: src/pages/*.html(本文)に、共通の帯と足もとを付けて dist/ に書き出し、
Cloudflare Pages にそのまま上げられる zip(入れ子なし)を作る。

使い方: python3 site/build.py   → site/dist/ と site/multi-frost-server-guide-site_v<版>.zip
"""
import html
import os
import re
import shutil
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
DIST = os.path.join(HERE, "dist")
ROOT = os.path.dirname(HERE)

PAGES = [  # (ファイル, 帯の名前)
    ("index.html", "ホーム"),
    ("setup.html", "導入する"),
    ("features.html", "機能の説明"),
    ("outside.html", "家の外から使う"),
    ("family.html", "家族で使う"),
    ("kits.html", "単独キット"),
    ("trouble.html", "困ったとき"),
]
RELEASES = "https://github.com/compact-git/multi-frost-server/releases/latest"


def kit_version():
    with open(os.path.join(ROOT, "versions.lock"), encoding="utf-8") as f:
        return re.search(r"^KIT_VERSION=(\S+)", f.read(), re.M).group(1)


def page(fname, body, title, desc):
    nav = "".join(f'<a href="{f}"{" class=\"on\"" if f == fname else ""}>{n}</a>' for f, n in PAGES)
    full = "Multi Frost Server" + ("" if fname == "index.html" else " — " + title)
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(full)}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="icon" href="icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="top"><div class="in">
  <a class="brand" href="index.html"><img src="icon.svg" alt=""><span>Multi Frost Server<small>取扱説明書</small></span></a>
  <nav class="nav">{nav}<a class="dl" href="{RELEASES}" data-dl>ダウンロード</a></nav>
</div></header>
<main>
{body.strip()}
</main>
<footer>
  <p>自己責任でお使いください。サポートは行っていません。</p>
  <p>Raspberry Pi Ltd・openmediavault・Pi-hole・Jellyfin・Nextcloud・EPGStation・Music Assistant・Cloudflare・SoftEther VPN Project・strongSwan Project などとは関係ありません。</p>
  <p>© compact ・ <a href="licenses.html">ライセンス</a></p>
</footer>
<script src="site.js"></script>
</body>
</html>
"""


def main():
    ver = kit_version()
    shutil.rmtree(DIST, ignore_errors=True)
    os.makedirs(DIST)
    for f in ("style.css", "site.js", "icon.svg"):
        shutil.copy(os.path.join(SRC, f), DIST)
    for fname, name in PAGES:
        with open(os.path.join(SRC, "pages", fname), encoding="utf-8") as f:
            text = f.read()
        m = re.match(r"<!--\s*desc:\s*(.*?)\s*-->\s*", text, re.S)
        desc = m.group(1) if m else "Multi Frost Server の取扱説明書"
        body = text[m.end():] if m else text
        body = body.replace("{{RELEASES}}", RELEASES).replace("{{VERSION}}", "v" + ver)
        with open(os.path.join(DIST, fname), "w", encoding="utf-8") as f:
            f.write(page(fname, body, name, desc))
    # ライセンスの一覧(帯には出さない。足もとからだけ)。管理画面と同じ hub/static/licenses.json から作る
    import json
    with open(os.path.join(ROOT, "hub", "static", "licenses.json"), encoding="utf-8") as f:
        lic = json.load(f)
    rows = "".join(f"<tr><td>{html.escape(x['name'])}</td><td>{html.escape(x['license'])}</td><td>{html.escape(x['use'])}</td></tr>"
                   for x in lic)
    body = f"""<h1>ライセンス</h1>
<p class="muted">Multi Frost Server と、キットが導入するソフトウェアのライセンスです。キットに含めているのは、管理画面で使う qrcode-generator と xterm.js だけで、ほかは導入のときに各配布元から取得します。各ソフトウェアのライセンスは、それぞれの配布元に従います。</p>
<div class="tbl"><table><tr><th>ソフトウェア</th><th>ライセンス</th><th>使うところ</th></tr>{rows}</table></div>
<p class="muted">この取扱説明書サイトは © compact です。radiko・Minecraft・Groq・Gemini・Microsoft Edge の読み上げなどの外部サービスは、それぞれの利用規約に従います。openWakeWord の公開モデルは非商用ライセンスです。</p>"""
    with open(os.path.join(DIST, "licenses.html"), "w", encoding="utf-8") as f:
        f.write(page("licenses.html", body, "ライセンス", "Multi Frost Server と導入するソフトウェアのライセンス"))
    out = os.path.join(HERE, f"multi-frost-server-guide-site_v{ver}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(DIST)):
            z.write(os.path.join(DIST, f), f)     # 入れ子にしない(展開すると index.html が直下)
    with open(os.path.join(HERE, "README.txt"), encoding="utf-8") as f:
        readme = f.read().replace("{VER}", "v" + ver)
    with open(os.path.join(HERE, f"multi-frost-server-guide-site_v{ver}_README.txt"), "w", encoding="utf-8") as f:
        f.write(readme)
    print(out)


if __name__ == "__main__":
    main()
