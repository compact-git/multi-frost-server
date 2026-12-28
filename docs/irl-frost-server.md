# IRL Frost Server

外出先のスマホ(PRISM Live・Moblin・IRL Pro など)から RTMP・SRT・SRTLA で送った映像を受けて、家のパソコンの OBS へ渡すキットです。Multi Frost Server の「IRL 配信の中継」だけを入れたものです。

- 電波が弱い・切れたときは、OBS の場面を「IRL LIVE / IRL LOW / IRL BRB」に自動で切り替えます(NOALBS 相当。OBS が配信中か録画中のときだけ)
- スマホが止まっても OBS への出口を閉じないので、OBS のメディアソースが切れたままになりません
- 切り替えのたびに OBS WebSocket の CustomEvent(`source: "multi-frost-server", type: "irl"`)を流します(Cast Frost Web などが受け取れます)
- 使い方の詳細は [README の IRL 配信の中継](../README.md) と、管理画面のカードの「使い方」を見てください

## Pi 版(Raspberry Pi 4 / 5)

1. Raspberry Pi Imager で Raspberry Pi OS Lite **64bit**(Debian 13)を書き込みます(ユーザー名・Wi-Fi などは「OS のカスタマイズ」で)。
2. [リリース](https://github.com/compact-git/multi-frost-server/releases/latest) から `irl-frost-server-sd-setup-v<版>.zip` を取り、展開して準備ツールを実行します。
   - Windows:`IRL-SD-Setup.bat` をダブルクリック
   - Mac / Linux:`sh mfs-sd-setup.sh /Volumes/bootfs`
3. Pi に挿して電源を入れると、IRL Frost Server が自動で入ります(10〜20 分)。`http://<Pi の名前>.local/` を開いて管理パスワードを決めます。
4. 管理画面で、有線 LAN・Wi-Fi の切り替えや、Wi-Fi が切れたときの立て直しも設定できます。
5. あとから Multi Frost Server に切り替えるときは、Pi で `curl -fsSL https://raw.githubusercontent.com/compact-git/multi-frost-server/main/install.sh | sudo bash -s -- --edition multi` を実行します(設定とデータはそのまま)。

## Linux 版(Ubuntu 22.04 以降・Debian 12 以降、x86_64 / arm64)

```
curl -fsSL https://raw.githubusercontent.com/compact-git/multi-frost-server/main/install.sh | sudo bash -s -- --edition irl
```

- 版を決めて入れるときは `--tag v<版>` を付けます。管理画面のポートは 80 番(使われていれば 8088 番。`--port 番号` で指定もできます)。予備として 8090 番でも開けます。
- ネットワーク・ファイアウォールの設定は変えません(OS に任せます)。ufw などを使っているときは、管理画面と下のポートを自分で開けてください。
- Docker を入れます(入っていればそれを使います)。`/opt/multi-frost-server`・`/var/lib/multi-frost-server`・`/srv/multi-frost-server` を使います。
- Linux 版は Multi Frost Server には切り替えられません。

## 更新

管理画面の「設定 → キットの更新」から。入れたキットの種類のまま更新されます。更新の内容にこのキットに関係する変更がないときは、そう表示します(更新しなくてもかまいません)。

## 外から使うには

- **ポート開放**:ルーターで、このキットを入れた機械へ転送します。PRISM Live など RTMP だけなら **TCP 1935** だけ。SRT を使うなら **UDP 8890**、SRTLA(回線を束ねる)を使うなら **UDP 5000** も
- **映像の形式**:映像の形式は H.264 を前提にしています。アプリの設定が HEVC(H.265)になっている場合は、H.264 に変えてください。
- **VPN**:VPN でつないで送るなら転送は要りません(ただし回線の切り替えに弱いので、外では直接送るのがおすすめ)
- 外向きのアドレスは、カードの設定「外からのアドレス」(ダイナミック DNS の名前など)に入れます。Pi に VPN Frost SE が入っていれば、その名前を使います

Copyright (c) compact — MIT License
