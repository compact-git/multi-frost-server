# Patrol Frost Server(キット版)

家族それぞれのメールボックスを数分おきに見回って、迷惑メールを片付けるキットです。Multi Frost Server の「迷惑メール監視」だけを入れたものです。中身は [compact-git/patrol-frost-server](https://github.com/compact-git/patrol-frost-server) で、最新の版をキットが自動で追います(データはそのまま)。

- 家族が個人用画面(`http://<機械>:8585/`)に自分のメールアドレスとパスワードで入り、IMAP か POP を選んで、迷惑メールの扱いとルールを決めます。メールソフトやスマホの設定は変えません
- Gmail はアプリパスワード。Microsoft のアカウント(Outlook.com など)には対応していません
- ON にしたら、すぐに管理者画面(`/admin`)で管理パスワードを決めてください(最初に開いた人が決められるため)

## Pi 版(Raspberry Pi 4 / 5)

1. Raspberry Pi Imager で Raspberry Pi OS Lite **64bit**(Debian 13)を書き込みます(ユーザー名・Wi-Fi などは「OS のカスタマイズ」で)。
2. [リリース](https://github.com/compact-git/multi-frost-server/releases/latest) から `patrol-frost-server-sd-setup-v<版>.zip` を取り、展開して準備ツールを実行します。
   - Windows:`Patrol-SD-Setup.bat` をダブルクリック
   - Mac / Linux:`sh mfs-sd-setup.sh /Volumes/bootfs`
3. Pi に挿して電源を入れると、Patrol Frost Server が自動で入ります(10〜20 分)。`http://<Pi の名前>.local/` を開いて管理パスワードを決めます。
4. 管理画面で、有線 LAN・Wi-Fi の切り替えや、Wi-Fi が切れたときの立て直しも設定できます。
5. あとから Multi Frost Server に切り替えるときは、Pi で `curl -fsSL https://raw.githubusercontent.com/compact-git/multi-frost-server/main/install.sh | sudo bash -s -- --edition multi` を実行します(設定とデータはそのまま)。

## Linux 版(Ubuntu 22.04 以降・Debian 12 以降、x86_64 / arm64)

```
curl -fsSL https://raw.githubusercontent.com/compact-git/multi-frost-server/main/install.sh | sudo bash -s -- --edition patrol
```

- 版を決めて入れるときは `--tag v<版>` を付けます。管理画面のポートは 80 番(使われていれば 8088 番。`--port 番号` で指定もできます)。予備として 8090 番でも開けます。
- ネットワーク・ファイアウォールの設定は変えません(OS に任せます)。ufw などを使っているときは、管理画面と下のポートを自分で開けてください。
- Docker を入れます(入っていればそれを使います)。`/opt/multi-frost-server`・`/var/lib/multi-frost-server`・`/srv/multi-frost-server` を使います。
- Linux 版は Multi Frost Server には切り替えられません。

## 更新

管理画面の「設定 → キットの更新」から。入れたキットの種類のまま更新されます。更新の内容にこのキットに関係する変更がないときは、そう表示します(更新しなくてもかまいません)。

## AI で見分ける・要約(Patrol v1.3.0)

点数だけでは見逃しがちな、銀行・通販・宅配などを名乗るフィッシングを、文面を読む AI で拾います。

- **Pi の上の AI**(無料・メールを外に出さない):キットの「迷惑メール監視」カードの設定で「Pi の上の AI」を「使う」にして、Patrol の管理者画面の「AI」タブでモデルを取得します。メモリ 4GB 以上・64bit の機械だけ。1 通 20〜60 秒かかります
- **クラウドの AI**(Gemini・Groq の無料枠):Patrol の管理者画面の「AI」タブで API キーを入れます。家族それぞれが、メールの中身を送ることに同意したときだけ使えます
- 家族は個人用画面の「AI」タブで選び、「試す」で今の判定と AI の判定を比べられます。毎日 7 時と 18 時に、届いたメールの要約も作れます(画面と、IMAP なら受信箱)

## 外から使うには

- **VPN** でつなぐのが安心です
- インターネットに出すときは、メールのパスワードを受け取る画面なので、必ず https を通してください(Cloudflare Tunnel など)

Copyright (c) compact — MIT License
