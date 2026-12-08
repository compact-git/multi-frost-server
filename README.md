# Multi Frost Serverv0.1.0

Raspberry Pi 5(Pi 4 も可)1台に、次の機能をまとめて載せるキットです。
機能はどれも、ブラウザの管理画面から ON / OFF できます。

| 機能 | 中身 | 開くアドレス |
|---|---|---|
| VPN | VPN Frost Server(SoftEther + strongSwan IKEv2)と同居 | VPN Frost Server 側の画面 |
| 広告ブロック | Pi-hole v6 | `http://<Pi>:8053/admin/` |
| NAS | openmediavault 8 | `http://<Pi>:8080` |
| 地デジ | Mirakurun + EPGStation(PX-S1UD + B-CAS カードリーダー) | `http://<Pi>:8888` |
| メディアサーバー | Jellyfin | `http://<Pi>:8096` |
| オンラインストレージ | Nextcloud(WebDAV 対応) | `http://<Pi>:8081` |
| ラジオ | Radi Frost の Pi サーバー版(radiko 聴取・予約録音・Google ドライブ保存) | 管理画面の「ラジオ」 |
| Cloudflare Tunnel | cloudflared | — |
| DDNS | MyDNS ほか | — |

管理画面は `http://<Piの名前>.local/` で開きます。予備として 8090 番ポートでも開けます。

各機能のカードの右上には、動かし方の印が出ます。

- **Docker**:Docker のコンテナで動く機能(広告ブロック・地デジ・メディアサーバー・オンラインストレージ・Cloudflare Tunnel)。OFF にするとコンテナを止めます。データは残ります。
- **System**:Pi に直接入る機能(VPN・NAS・ラジオ・DDNS)。OS や管理画面の一部として動きます。

---

## 1. 必要なもの

- Raspberry Pi 5(8GB 以上を推奨)。Pi 4 でも動きます。
- Raspberry Pi OS Lite **64bit**(Debian 13 trixie)。openmediavault 8 が trixie 専用のためです。
- 地デジを使う場合:PX-S1UD と、B-CAS カードとカードリーダー
- 保存用に USB の SSD か HDD を推奨します。microSD だけでも動きますが、録画や Nextcloud の書き込みで microSD が早く傷みます。

## 2. 導入手順(ターミナルは使いません)

1. Raspberry Pi Imager で Raspberry Pi OS Lite 64bit を書き込みます。ユーザー名・Wi-Fi・タイムゾーンなどは、Imager の「OS のカスタマイズ」で設定します。
2. 書き込みが終わったら、SD カード(SSD)を挿したまま、`sd-setup` フォルダの準備ツールを実行します。
   - **Windows**:`MFS-SD-Setup.bat` をダブルクリックします。カードを選んで「書き込む」を押します。
   - **Mac / Linux**:`sh mfs-sd-setup.sh /Volumes/bootfs` を実行します(Linux では `/media/<ユーザー名>/bootfs`)。
   - このツールは、Imager が作った `user-data` に自動セットアップの行を追記するだけです。Imager で設定した内容はそのまま残り、bootfs にファイルは増えません。
3. Pi に挿して電源を入れます。初回起動時にキットが自動で導入されます(10〜20分)。ネットワークがつながるまで、最大15分待ってから取得を始めます。
4. ブラウザで `http://<Piの名前>.local/` を開き、管理パスワードを決めます。
5. 使いたい機能のスイッチを ON にします。

導入の記録は `/var/log/multi-frost-server-install.log` に残ります。

初回起動中は、Pi につないだ画面に進み具合が `[multi-frost-server]` で始まる行で出ます(英語表示)。

| 表示 | 意味 |
|---|---|
| `waiting for network...` / `no network yet (n/90)` | ネットワーク待ち。続く場合は Wi-Fi を確認 |
| `installing (10-20 min)` | 導入中 |
| `DONE: open http://<名前>.local/` | 完了 |
| `gave up: no network` | 15分待ってもつながらなかった。表示されるコマンドで後から導入できます |
| `install FAILED` | 導入に失敗。記録を確認 |

### キットの更新・修復

管理画面の「設定 → キットの更新」で、GitHub の最新のタグに更新できます。同じ版の入れ直し(修復)もできます。
更新中は、管理画面が一度再起動します。記録は `/var/log/multi-frost-server-update.log` に残ります。

### ネットワーク(DNS)

「設定 → ネットワーク」で、使用中の DNS サーバーと、Docker Hub・GitHub・radiko の名前解決ができるかを確認できます。
ルーターの DNS が不調(`server misbehaving` など)で取得に失敗するときは、「予備の DNS を使う」を ON にします。使用中の接続に 1.1.1.1 / 8.8.8.8 を足し、ルーターの DNS もそのまま使います。この設定は再起動後も残ります。
機能を ON にしたときに名前解決で失敗した場合は、画面にこの操作の案内が出ます。

### 保守用コマンド(SSH を使わずに保守する)

「設定 → 保守用コマンド」に複数行のコマンドを書くと、1行ずつ順に root 権限で実行し、結果を下の窓に表示します。

- `cd` や変数は次の行へ引き継がれます。行末が `\` の行は次の行とつながります。
- 「エラーで止める」が ON だと、失敗した行で止まります。実行中は「止める」で中断できます。
- 入力を待つコマンドは使えません(`apt` には `-y` を付けます)。
- 実行のたびに管理パスワードの入力が必要です。履歴はブラウザに20件まで残ります。

### SSH について(openmediavault を入れた後)

openmediavault は、SSH でログインできる人を `_ssh` グループの所属者に絞ります。OMV の導入スクリプトがこのグループに足すのは「pi」という名前のユーザーと、sudo で実行した人だけです。そのため、Imager で別の名前のユーザーを作っていると、パスワードが合っていても SSH で拒否されます。

このキットでは、NAS の導入直後と管理画面の起動時に、一般ユーザー(UID 1000 以上)を `_ssh` に自動で追加して元に戻します。

Docker は、Pi(arm64)向けに Docker 公式のリポジトリから入れます。取得できない場合は、Debian 版(`docker.io` と `docker-cli`)を入れます。

## 2.5 Wi-Fi の切断対策

サーバーには有線 LAN をおすすめします。Wi-Fi で使う場合に備えて、次の3段構えの対策を入れています。

| 対策 | 内容 | 入るタイミング |
|---|---|---|
| 省電力を切る | Pi の Wi-Fi は、省電力中に応答しなくなることがあります。NetworkManager と `iw` の両方で省電力を切ります | 初回起動の最初(準備ツール)と導入時 |
| 認証タイムアウト対策 | Pi の Wi-Fi 部品(brcmfmac)が認証で時間切れ(`status_code=16`)になり、つながらなくなる問題への対策です。`feature_disable=0x82000` を設定します(WIRES-X Pi キットと同じ対処)。準備ツールは bootfs の `cmdline.txt` に `brcmfmac.feature_disable=0x82000` を書き足すので、初回起動の最初からドライバがこの設定で読み込まれます。**初期状態では入れません。** Pi 5(BCM4345/6、2024年10月版ファームウェア)と WPA2 のルーターの組み合わせで、入れると逆に `status_code=16` でつながらなくなる例を確認したためです。入れずにつながらない場合だけ、準備ツールのチェックで入れます(WPA3 だけのルーターでは使えません) | 準備ツールでチェックした場合だけ、初回起動の最初から |
| 見張りと自動復旧 | 30秒ごとにゲートウェイへ ping を送ります。続けて失敗したら、再接続 → NetworkManager の再起動 → ドライバの読み直し の順に自動で直します | 導入後。常に動作 |

- 管理画面の「設定 → Wi-Fi」で、接続先・電波・省電力の状態・自動復旧の回数を確認できます。
- 認証タイムアウト対策と見張りは、その画面で ON / OFF できます。
- 時間切れ(`status_code=16`)がこの起動中に3回以上起きると、画面に「対策を切り替えて再起動する」ことをすすめる表示が出ます。
- 初回起動でつながらず `gave up` と出た場合は、Pi にログインして、対策を外す(または入れる)操作をしてから再起動し、表示されたコマンドで導入します。

## 3. 機能ごとの説明

### 地デジ(Pi 5 でのスムーズな視聴)

- Pi 5 にはハードウェアのエンコーダーがありません。代わりに CPU で変換します(libx264)。Raspberry Pi 公式の資料では、Pi 5 は 1080p30 の H.264 を CPU だけでリアルタイムに変換できます。PX-S1UD は1チューナーなので、同時に変換するのは1本です。
- 視聴方法は次の2通りです。
  - **ブラウザで見る**:720p(標準)、480p(モバイル回線向け)、1080p の中から選びます。インターレースを解除して H.264 に変換します。
  - **アプリで見る**:「無変換」を選ぶと、VLC などで放送の TS をそのまま再生します。最高画質で、Pi の負荷はほぼゼロです。
- Pi 4 では、ハードウェアエンコーダー(h264_v4l2m2m)を自動で使います。
- 初回の流れ:ON にする → ファームウェアを入れる(「メーカーから取得」または「ファイルを選んで取り込む」)→ チャンネルスキャン。
- B-CAS は、Mirakurun コンテナの中で pcscd を動かして読みます。そのため、Pi 本体の pcscd は止めてあります。

### 広告ブロック(Pi-hole)

家庭内の DNS サーバーとして、広告や追跡のドメインへの問い合わせを止めます。Pi-hole v6 を Docker で動かします(ホストのネットワークで動かし、端末ごとの記録を正しく取ります)。

1. カードの「設定」で Pi-hole の管理パスワードを決めて保存し、ON にします。
2. ON にすると、ブロックリストを登録して読み込みます(数分かかります)。
   - 初期値は Firebog のおすすめリスト(チェック付き)です。追加のリストも画面で登録できます。キットが登録したリストは、設定を変えると自動で入れ替わります。Pi-hole の画面で自分で足したリストには触れません。
3. ルーターで Pi の IP アドレスを固定(DHCP の予約)し、ルーターの DNS サーバーを Pi の IP アドレスに設定します。これで家中の端末で広告が止まります。

- 問い合わせ先の DNS は Google(初期値)・Cloudflare・Quad9・自分で指定から選べます。
- カードに今日の問い合わせ数・ブロック数・ブロック対象のドメイン数を表示します。「5分止める」で一時停止、「リストを今すぐ更新」でリストを読み直します。
- Pi-hole が止まっても Pi 自身は名前解決できるよう、ON にしたときに「予備の DNS」(「設定 → ネットワーク」)も有効にします。
- **広告ブロックを OFF にする前に、ルーターの DNS を元に戻してください。** 戻さずに止めると、家中の端末がインターネットにつながらなくなります(OFF にするときに確認を出します)。
- YouTube の広告は、動画と同じドメインから配信されるため DNS では止められません(参考にした構成の YouTube 用スクリプトは入れていません)。
- ルーターが IPv6 の DNS を配っていると、端末が Pi-hole を通らないことがあります。その場合はルーターの IPv6 の DNS 設定も確認してください。
- ルーターで 53 番ポートを外に転送しないでください(誰でも使える DNS サーバーになってしまいます)。

### NAS(openmediavault 8)

- 初めて ON にしたときに openmediavault をインストールします(20〜40分)。
- Pi のネットワーク設定を書き換えないオプション(`-n`)を付けて導入します。導入後は OMV の画面を 8080 番ポートへ移します。
- OMV は、導入中に 80 番ポートを使おうとします。その間だけ管理画面が 8090 番へ移り、画面も自動で切り替わります。
- OMV の「compose」プラグインは入れないでください。Docker の管理が二重になります。
- OMV の画面のポートは、OMV の今の設定を読み出してポートだけを書き換える方法で 8080 番へ移します。移せなかった場合は、NAS のカードに「8080 番へ移す(修復)」ボタンが出ます。管理画面の起動時に OMV が 80 番を使っていると、自動で修復します。
- 管理画面は、80 番が使えないあいだは 8090 番で動き、80 番が空きしだい取り直します。

### メディアサーバー(Kodi について)

- Kodi は、テレビにつないで使う再生アプリです。Pi をサーバー専用にし、別の端末からブラウザで再生するという今回の前提では、Kodi はサーバーになれません。
- そこで、ブラウザで再生できるメディアサーバーとして **Jellyfin** を使います。
- 再生できる場所は、保存先(録画・ラジオ・メディア)、NAS のディスク(`/srv`)、Nextcloud のファイルです。
- Kodi を使いたい場合は、Kodi 側に「Jellyfin for Kodi」アドオンを入れると同じライブラリを再生できます。Kodi から WebDAV(Nextcloud)を直接開くこともできます。

### 保存先(機能ごと)

「保存先」タブで、地デジの録画・Nextcloud・ラジオの録音・メディア置き場の保存先を、それぞれ別のディスクにできます。openmediavault でマウントしたディスク(`/srv/dev-disk-by-uuid-…`)も選べます。

- 指定しない機能は「共通の保存先」を使います(初期値 `/srv/multi-frost-server`)。
- 実際のフォルダは「保存先/<機能のフォルダ>」です(`tv` / `cloud` / `radio` / `media`)。各カードにも今の保存先を表示します。
- 変更時に「今のデータも移す」を選ぶと、機能をいったん止めてデータをコピーし(持ち主や権限もそのまま)、新しい場所で起動し直します。移動先の空きが足りないときは止めます。ラジオは録音中には移せません。
- 古い場所のデータは安全のため残します。新しい場所で問題がないことを確かめてから消してください。
- 移さずに変えると、新しい場所で空の状態から使います。
- Jellyfin からは、どの保存先も見えます(`/data/srv/…`、`/data/mnt/…`、`/data/media/…`)。
- Nextcloud の保存フォルダは、NAS の共有フォルダとして直接触らないでください(Nextcloud が変更に気付かず表示がずれます)。NAS のフォルダを Nextcloud で見たいときは、Nextcloud の「外部ストレージ」で NAS のフォルダを登録します。

### クラウドストレージ

「保存先 → クラウドストレージ」で、クラウドストレージを Pi のフォルダとしてつなぎます。接続には rclone を使います(公式版 v1.76.0 を版・チェックサム固定で導入。Debian 版は古く Filen などに未対応のため)。同じサービスを何件でも登録できます(名前は登録ごとに別にします)。

| サービス | つなぎ方 |
|---|---|
| Google ドライブ / OneDrive / Dropbox / Box / pCloud | ブラウザで許可(下記) |
| MEGA | メールアドレス・パスワード(2段階認証のコード) |
| Filen | メールアドレス・パスワード(2段階認証のコード)。Pi が Filen にログインして API キーを取得 |
| Nextcloud / ownCloud / InfiniCLOUD / その他の WebDAV | 接続先・ユーザー・パスワード |

- つないだフォルダ:Pi では `/srv/mfs-cloud/<名前>`、Jellyfin では `/data/srv/mfs-cloud/<名前>`。Jellyfin の「メディアライブラリを追加」や、Nextcloud の「外部ストレージ」(ローカル、`/srv/mfs-cloud/<名前>`)に登録できます。
- **既定は読み書き可能**です。一覧のスイッチで、登録ごとに読み取り専用へ切り替えられます。読み書き可能のときは、Pi・Jellyfin・Nextcloud からクラウドのファイルを変更・削除できます。
- 一度読んだファイルは Pi に一時保存(キャッシュ。上限は画面で指定、既定 10GB、7日で消去)します。書き込みは Pi に一度保存してから、10秒後にクラウドへ送ります。
- Pi の起動時に自動でつなぎます(`mfs-cloud@<名前>.service`)。サービスのトークンは rclone が自動で更新します。
- openmediavault の共有フォルダには使えません(OMV が管理していないマウントのため)。
- Jellyfin は最初の読み込みでファイルの中身を確かめ、サムネイルを作ります。写真や動画が多いと、最初だけクラウドから大量のダウンロードが発生します。

**ブラウザで許可するサービス**(Google ドライブ・OneDrive・Dropbox・Box・pCloud)

1. 「許可を始める」を押し、表示されたリンクを開いて、ログイン・許可します。
2. 許可した後のページは「接続できません」などと表示されます(Pi の中で受け取る仕組みのため)。そのページのアドレスバーのアドレス(`http://127.0.0.1:53682/?state=…&code=…`)を丸ごとコピーして、画面に貼り付けます。
3. 「接続テストしてつなぐ」を押します。

**InfiniCLOUD の場合**:マイページで「外部アプリ接続」を ON にすると、接続先(`https://○○.teracloud.jp/dav/` など。人ごとに違う)とアプリパスワードが表示されます。ログイン用のパスワードでは接続できません。ID は大文字・小文字を区別します。アプリパスワードを再発行した直後は、使えるようになるまで数分かかることがあります。

v0.2.11 の「外部 WebDAV」で登録したものは、自動でこの一覧に移ります(つないだフォルダの場所 `/srv/mfs-webdav/<名前>` は変わりません)。

### オンラインストレージ(Nextcloud)

- 管理者のユーザー名とパスワードを設定してから ON にします。この2つは初回の起動時だけ使われます。
- NAS のフォルダは、Nextcloud の「外部ストレージ」アプリで `/srv/...` を指定すると見えるようになります。

### ラジオ(Radi Frost の Pi サーバー版)

- radiko の認証は Pi が行います。Pi が自宅にあれば、自宅のエリアで聴けます。
- 受信は Radi Frost Web と同じ方式です(`hub/hlspull.py`)。内側の再生リストを繰り返し読み、音声データは「ヘッダーなし → 認証ヘッダー付き」の順に試してうまくいった方を覚え、ID3 付き AAC と MPEG-TS の両方から AAC だけを取り出します。録音の開始が遅れても、radiko の窓(最大 300 秒)の範囲で番組の頭から取ります。
- ライブ:再生先を「このブラウザ」と「Pi 本体」から選べます。
  - **このブラウザ**:MP3(どのブラウザでも再生できる。Pi で変換)と AAC(無変換。ブラウザによっては再生できない)から選べます。
  - **Pi 本体**:HDMI(テレビ・モニター)または USB スピーカーから音を出します。出力先と音量を選べ、録音済みの番組も Pi で再生できます。
  - 再生できないときは、原因がラジオ設定欄の「ログ」に出ます。
- 予約:番組表から選んで予約します。キーワードでの自動予約もでき、6時間ごとに1週間分の番組表を確認します。同じ番組の重複予約はできません(先に登録した方が残ります)。
- 録音が途中で切れた場合は、放送終了後にタイムフリーで取り直します。
- 保存先は「データの保存先/radio」です。NAS・Nextcloud・Jellyfin からも見えます。
- **Google ドライブ保存は GAS 不要です。** 「接続」を押して表示されたコードを google.com/device に入力するだけで使えます。保存範囲は「このアプリが作ったファイルだけ」(drive.file)なので、ドライブの他のファイルには触れません。

### Cloudflare Tunnel

- 利用者は Cloudflare の画面でトンネルを作り、表示されたトークンを管理画面に貼り付けます。
- 公開ホスト名の宛先は `http://localhost:<ポート>` で指定します。管理画面のカードに対応表があります。
- **Tunnel にできないこと**
  - VPN(IKEv2 の UDP 500/4500)は通せません。VPN 用には DDNS とポート開放が引き続き必要です。
  - Cloudflare の CDN 規約では、無料プランでの動画配信が制限されています。テレビ視聴や Jellyfin の再生は VPN 経由にしてください。
  - 無料プランでは、1回のアップロードが 100MB までです。Nextcloud の公式アプリは分割して送るので問題ありません。ブラウザから大きいファイルを送ると失敗することがあります。

### DDNS

- MyDNS のマスターID とパスワードを入れておくと、既定で60分ごとに通知します。IPv6 にも対応しています。
- DuckDNS などの更新 URL も、1行に1つずつ追加できます。

## 4. ポート割り当て(VPN Frost Server への引き継ぎ用)

| ポート | 使う機能 |
|---|---|
| 80 / 8090 | 管理画面(8090 は予備) |
| 53(TCP/UDP) | 広告ブロック(Pi-hole の DNS) |
| 8053 | 広告ブロック(Pi-hole の画面) |
| 8080 | openmediavault |
| 8081 | Nextcloud |
| 8096 | Jellyfin |
| 8888 | EPGStation |
| 40772 | Mirakurun |
| 8443 | VPN Frost Server の管理画面(予約) |
| 443 / 992 / 1194 / 5555, UDP 500 / 4500 | SoftEther・IKEv2(VPN Frost Server 側) |

VPN Frost Server 側で決めてほしいこと:

- 導入スクリプトの URL(`versions.lock` の `VPN_FROST_INSTALL_URL`)
- 管理画面のポート(80 番は避ける)
- 導入済みかどうかの判定方法(今は `/opt/vpn-frost-server` があるか、または `vpn-frost*` の systemd ユニットがあるかで判定)
- MyDNS の更新をどちらが受け持つか(両方で動かすと二重になります)

## 5. 検証済み環境のミラー

`.github/workflows/mirror.yml` を手動で実行すると、次の場所に保全します。毎月1日には自動でも実行します。

- **Docker イメージ**:`versions.lock` にある全イメージを、`ghcr.io/compact-git/multi-frost-server-mirror/...` へマルチアーキテクチャのまま複製します。導入時に上流から取得できなかった場合は、自動でここから取得します。
- **ソース・配布物**:`tools/mirror-sources.txt` にある Mirakurun・EPGStation・dvbconf-for-isdb・OMV 導入スクリプトなどを、Releases の `mirror-<日付>` と `mirror-latest` に保存します。
- 権利面で公開しにくい部品(PX-S1UD のファームウェア、B25 デコーダー)には、リストで `sensitive` 印を付けています。リポジトリ変数 `MIRROR_SENSITIVE=true` にしたときだけ保存します。公開リポジトリには置かず、非公開の保管先を使うことを勧めます。その保管先の URL は `versions.lock` の `SENSITIVE_MIRROR_URL` に入れます。

## 6. 配布者(compact)が一度だけやること

1. リポジトリ `compact-git/multi-frost-server` は作成済みです。`versions.lock` の `KIT_VERSION` を上げたコミットを main に送ると、GitHub Actions(`.github/workflows/release.yml`)がタグ `v<版>` とリリースを自動で作り、準備ツールの zip を添付します。準備ツール(ps1 / sh)の版がずれていると止まります。
2. Google Cloud で「テレビと入力が限定されたデバイス」用の OAuth クライアントを作ります。スコープは `drive.file` だけにします。作った ID とシークレットを `hub/brand.json` に書きます。利用者側の作業は不要です。
3. mirror ワークフローを1回実行します。GHCR のパッケージは非公開で作られるので、各パッケージの設定で「Public」に切り替えます。

## 7. 実機での確認が必要な項目(v0.5.0 時点で未検証)

この版は、手元の Linux 環境で管理画面の動作、生成する設定ファイルの形式、Mac / Linux 版準備ツールでの user-data 追記(3つの書式)だけを確認しています。Pi 5 の実機では、次の項目を確認してください。

- [ ] Windows の準備ツール(`MFS-SD-Setup.bat`)での user-data 追記と、初回起動での自動導入
- [ ] Pi OS Lite trixie での `install.sh`(`docker.io` / `docker-compose` パッケージ)
- [ ] Wi-Fi の見張り(切断 → 自動復旧)
- [ ] 広告ブロック(Pi-hole)の起動・リスト登録・ルーターの DNS を向けたときのブロック
- [ ] クラウドストレージ(各サービス)のマウントと、Jellyfin からの再生(ブラウザでの許可・Filen の API キー取得を含む)
- [ ] PX-S1UD の認識(smsusb ドライバ + `isdbt_rio.inp`)
- [ ] Mirakurun 4.0.0-beta.18 + dvbv5-zap + dvbconf のチャンネル名と、チャンネルスキャンの結果
- [ ] コンテナ内 pcscd + arib-b25-stream-test による B-CAS での解除
- [ ] EPGStation の版(`versions.lock` に v2.10.0-debian と書いた行は要確認)と、Pi 5 での 720p / 1080p 変換時の CPU 負荷・遅延
- [ ] openmediavault 8 の導入(`-n -r`)と、8080 番への移動(`omv-rpc WebGui setSettings`)
- [ ] Nextcloud と Cloudflare Tunnel を組み合わせたときの https 判定
- [x] radiko の認証と再生リストの取得(v0.2.7 の診断で、Pi から HTTP 200 の再生リストが返ることを確認)
- [ ] radiko のライブ(ブラウザ / Pi 本体)・予約録音・タイムフリーでの取り直し
- [ ] Google ドライブのデバイスコード接続(クライアント ID の設定後)

## 8. 名前・場所の一覧

| 項目 | 値 |
|---|---|
| リポジトリ | compact-git/multi-frost-server |
| 導入先 | /opt/multi-frost-server |
| 設定・状態 | /var/lib/multi-frost-server |
| データ保存先(初期値) | /srv/multi-frost-server |
| 自動起動 | multi-frost-server-hub.service / mfs-wifi-guard.service |
| コンテナ名 | mfs-〇〇(例: mfs-mirakurun) |
| イメージのミラー | ghcr.io/compact-git/multi-frost-server-mirror |
| 導入ログ | /var/log/multi-frost-server-install.log |

## 9. ファイル構成

```
install.sh              導入スクリプト(cloud-init から実行)
versions.lock           版の固定とミラー先
hub/                    管理画面(Python 標準ライブラリのみ。外部パッケージ不要)
  app.py core.py modules.py radio.py hlspull.py gdrive.py ddns.py wifi.py cloud.py adblock.py storage.py console.py brand.json static/
modules/<機能>/compose.yml   各機能の Docker 定義(地デジは Dockerfile も)
systemd/                管理画面の自動起動
sd-setup/               SD カード準備ツール(Windows / Mac / Linux)と追記する行の部品
tools/mfs-wifi-guard    Wi-Fi の見張り
tools/mirror-sources.txt, .github/workflows/mirror.yml   ミラー
LICENSE(MIT, Copyright (c) compact)  THIRD_PARTY.md
```

本キットはサポートしません。自己責任でご利用ください。
