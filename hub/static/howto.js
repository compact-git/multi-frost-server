// 各カードの「使い方」(かんたんな設定方法)。HTML で書く。
Object.assign(I18N.ja, {
howto:"📖 使い方",

howto_vpn:`<p>VPN は、別のキット「VPN Frost Server」で動かします。このカードは、入っているかどうかの表示と、その画面へのリンクだけです。</p>
<ol><li>VPN Frost Server を入れると、ここに「VPN Frost Server の画面」へのリンクが出ます。</li>
<li>VPN の設定(ユーザーの追加など)は、その画面で行います。</li></ol>`,

howto_adblock:`<ol>
<li>先に「設定 → ネットワーク」で、Pi の IP アドレスを固定にします(またはルーターで Pi のアドレスを予約します)。</li>
<li>このカードの「設定」で、Pi-hole の管理パスワードを決めて「保存」し、スイッチを ON にします。</li>
<li>ルーターの設定画面で、DHCP の「DNS サーバー」を Pi の IP アドレスにします。家中の端末で広告が止まります。<br>
ルーターを変えられない場合は、パソコンやスマホの Wi-Fi 設定で DNS を Pi の IP アドレスにすると、その端末だけ止まります。</li>
<li>見たいページが開かなくなったときは「5分止める」で一時停止できます。よく使うサイトが止まる場合は、Pi-hole の画面(「開く」)の「Domains」で許可します。</li></ol>
<p class="muted">OFF にする前に、ルーターの DNS を元に戻してください。戻さないと、家中の端末がインターネットにつながらなくなります。</p>`,

howto_nas:`<p><b>はじめに</b>:スイッチを ON にすると openmediavault(OMV)を入れます(10〜20分。途中で管理画面が 8090 番に移ります)。「開く」で OMV の画面を開き、ユーザー admin / パスワード openmediavault でログインし、右上のメニューからパスワードを変えます。<br>
OMV の画面では、設定を変えると上に黄色い帯が出ます。帯の ✓(適用)を押すと反映されます。</p>
<ol>
<li><b>ディスクをつなぐ</b>:USB ディスクを Pi に挿し、「ストレージ → ファイルシステム」で ＋ から、新しいディスクは「作成」(中身は消えます)、使っていたディスクは「マウント」を選びます。</li>
<li><b>共有フォルダーを作る</b>:「ストレージ → 共有フォルダー」で ＋ を押し、名前(例: share)と、①のファイルシステムを選んで保存します。</li>
<li><b>使う人を作る</b>:「ユーザー → ユーザー」で ＋ を押し、名前とパスワードを決めます。共有フォルダーの「権限」(鍵の印)で、その人に「読み書き」を付けます。</li>
<li><b>ネットワークで共有する</b>:「サービス → SMB/CIFS → 設定」で「有効」にして保存し、「サービス → SMB/CIFS → 共有」で ＋ から②の共有フォルダーを選んで保存します。</li></ol>
<p><b>他の端末から開く</b>(③のユーザー名とパスワードを入れます)</p>
<ul><li>Windows:エクスプローラーのアドレス欄に <code>\\\\Pi の IP アドレス\\share</code></li>
<li>Mac:Finder の「移動 → サーバへ接続」に <code>smb://Pi の IP アドレス/share</code></li>
<li>iPhone / iPad:「ファイル」アプリの右上「…」→「サーバへ接続」に <code>smb://Pi の IP アドレス</code></li>
<li>Android:SMB に対応したファイル管理アプリ(例: CX ファイルエクスプローラー)で「ネットワーク → LAN/SMB」に Pi の IP アドレスを入れます。</li></ul>
<p class="muted">録画やメディアを NAS のディスクに置きたい場合は、「保存先」タブの「機能ごとの保存先」でそのディスクを選びます。</p>`,

howto_tv:`<ol>
<li>PX-S1UD(チューナー)と B-CAS カードを挿したカードリーダーを Pi の USB に挿し、アンテナ線をつなぎます。</li>
<li>「ファームウェア」の「メーカーから取得」を押します(取得できない場合は、PLEX 社のドライバーに入っている <code>isdbt_rio.inp</code> を「ファイルを選んで取り込む」で送ります)。チューナー・ファームウェア・カードリーダーが OK になるのを確認します。</li>
<li>スイッチを ON にします(初回は数分〜十数分かかります)。</li>
<li>「チャンネルスキャン」を押し、終わるまで待ちます(10分前後)。</li>
<li>「開く」で EPGStation を開きます。番組表から録画予約ができ、「ライブ」でブラウザから見られます。<br>
Pi 5 は映像を Pi の CPU で変換するので、720p を選ぶと安定します。</li></ol>
<p class="muted">録画は「保存先」で選んだ場所の <code>tv</code> フォルダーに入り、メディアサーバー(Jellyfin)からも見られます。</p>`,

howto_media:`<ol>
<li>スイッチを ON にし、「開く」で Jellyfin を開きます。最初の画面で、言語と管理者のユーザー名・パスワードを決めます。</li>
<li><b>メディアを置く</b>:いちばん簡単なのは NAS の共有フォルダーを使う方法です。
<ul><li>「保存先」タブの「機能ごとの保存先」で、メディアサーバーの保存先を NAS のディスクにします。</li>
<li>OMV で、そのディスクの <code>media</code> フォルダーを共有フォルダーにし(作るときの「相対パス」を <code>media/</code> にする)、SMB で共有します(NAS カードの「使い方」参照)。</li>
<li>パソコンから、その共有フォルダーへ動画・音楽・写真をコピーします。</li></ul></li>
<li><b>ライブラリに登録する</b>:Jellyfin の「ダッシュボード → ライブラリ → ライブラリを追加」で種類(映画・番組・音楽など)を選び、フォルダーを指定します。<br>
フォルダーは、Pi の中の場所の先頭に <code>/data</code> を付けて入れます(各カードの下の「保存先」に Pi の中の場所が出ています)。
<ul><li>保存先が <code>/srv/multi-frost-server</code>(初期値)なら、メディアは <code>/data/srv/multi-frost-server/media</code></li>
<li>NAS のディスクなら <code>/data/srv/dev-disk-by-uuid-…/media</code></li>
<li>地デジの録画は <code>…/tv</code>、ラジオの録音は <code>…/radio</code></li>
<li>クラウドストレージは <code>/data/srv/mfs-cloud/&lt;名前&gt;</code></li></ul></li>
<li>見るときは、ブラウザのほか、Jellyfin アプリ(iPhone / Android / テレビ)や、Kodi の「Jellyfin for Kodi」アドオンが使えます。</li></ol>`,

howto_cloud:`<ol>
<li>「設定」で管理者のユーザー名とパスワードを決めて「保存」し、スイッチを ON にします。初回は起動に数分かかります。</li>
<li>「開く」で Nextcloud を開き、そのユーザー名とパスワードでログインします。家族の分は、右上のアイコン →「アカウント」で追加します。</li></ol>
<p><b>スマホの写真・動画のバックアップ(半自動)</b></p>
<ol>
<li>スマホに「Nextcloud」アプリを入れます(App Store / Google Play)。</li>
<li>このカードの「スマホアプリで使う → ログイン用 QR」で QR を作り、アプリのログイン画面の QR 読み取りで読みます。<br>
家の外でも送りたい場合は、アドレスに Cloudflare Tunnel の https のアドレスを選びます(家の中だけなら Pi の IP アドレスで十分です)。</li>
<li><b>iPhone</b>:アプリの「その他 → 設定 → 自動アップロード」で写真・動画を ON にします。iPhone の「設定 → 一般 → App のバックグラウンド更新」で Nextcloud を ON にします。<br>
iPhone はアプリを長く閉じていると送るのが止まるので、ときどき Nextcloud アプリを開いてください(開くと続きから送ります)。</li>
<li><b>Android</b>:アプリのメニュー →「自動アップロード」で、カメラのフォルダー(DCIM/Camera など)を ON にします。Android の設定で、Nextcloud を「電池の最適化」の対象から外すと、閉じていても送り続けます。<br>
「Wi-Fi のときだけ」「充電中だけ」も選べます。</li>
<li>送り先のフォルダーは、アプリの自動アップロードの設定で確認・変更できます。</li></ol>`,

howto_radio:`<ol>
<li>スイッチを ON にし、上の「ラジオ」タブを開きます。</li>
<li><b>聴く</b>:「再生先」で「このブラウザ」か「Pi 本体」(HDMI の TV や USB スピーカー)を選び、局を押します。</li>
<li><b>予約する</b>:「番組表」で局と日付を選び、番組の「予約」を押します。「キーワード自動予約」に出演者名などを1行ずつ書くと、見つかった番組を自動で予約します。</li>
<li><b>録音を聴く</b>:「録音済み」から、ブラウザで再生・ダウンロード、または Pi 本体で再生できます。</li>
<li><b>Google ドライブに保存</b>:ラジオの設定の「Google ドライブに接続」を押し、表示されたコードを google.com/device に入れます。</li></ol>
<p class="muted">レトロゲームの電源が ON の間は、Pi 本体では再生できません(ブラウザで再生します)。</p>`,

howto_game:`<ol>
<li><b>入れる</b>:スイッチを ON にすると、RetroArch と、この OS で使える各機種のエミュレーター(コア)を自動で入れます。コアは自分で追加する必要はありません。「ROM」の機種一覧で「エミュレーターなし」と出る機種は、今は使えません。</li>
<li><b>ROM を用意する</b>:ご自身が持っているソフトから、吸い出し機器(カートリッジ用の吸い出し器など)やパソコンのドライブで吸い出したファイルを使います。ディスクのソフトは <code>.cue</code> と <code>.bin</code>、または <code>.chd</code> にします。</li>
<li><b>ROM を入れる</b>:「ROM」で機種を選び、「ファイルを追加」で送ります(<code>.zip</code> のままでも使えます)。NAS の共有フォルダーから入れたい場合は、「保存先」でゲームの保存先を NAS のディスクにし、その中の <code>game/roms/&lt;機種&gt;</code> へコピーします。</li>
<li><b>BIOS を入れる</b>:必要な機種だけです。「ROM」の機種で「BIOS」を選び、次の名前のまま送ります(ご自身の本体から吸い出したもの)。
<ul><li>プレイステーション(必須):<code>scph5500.bin</code>(日本)/ <code>scph5501.bin</code>(北米)/ <code>scph5502.bin</code>(欧州)</li>
<li>PC エンジン CD-ROM²(CD のソフトのみ必須):<code>syscard3.pce</code></li>
<li>ディスクシステム(必須):<code>disksys.rom</code></li>
<li>ゲームボーイアドバンス(なくても可):<code>gba_bios.bin</code></li>
<li>ニンテンドーDS(なくても可):<code>bios7.bin</code>・<code>bios9.bin</code>・<code>firmware.bin</code></li></ul></li>
<li><b>遊ぶ</b>:USB のゲームパッドを挿し、「電源」を ON にします。TV に出た画面で機種を選び、ソフトを選んで「実行」します。</li>
<li><b>メニュー・セーブ</b>:遊んでいる途中で START と SELECT を同時に押すとメニューが開き、ステートセーブ・ロードや終了ができます。終わるときはメニューの「終了」か、カードの「電源」を OFF にします。</li></ol>`,

howto_tunnel:`<p>家の外から https で安全に使うための仕組みです。ルーターのポート開放はいりません。Cloudflare のアカウントと、Cloudflare に登録したドメインが必要です。</p>
<ol>
<li>Cloudflare の管理画面で「Zero Trust」を開き、「ネットワーク → トンネル」で新しいトンネルを作ります(種類は Cloudflared)。</li>
<li>「コネクタのインストール」の画面に出る長いコマンドをコピーし、このカードの「設定」の「トークン」に貼り付けて「保存」し、スイッチを ON にします(コマンドを丸ごと貼っても大丈夫です)。</li>
<li>Cloudflare のトンネルの画面で「公開ホスト名(Public Hostname)」を追加し、下の表のように、名前ごとに Pi の中のアドレスを指定します。</li></ol>
<p class="muted">NAS(OMV)を外に公開するのはおすすめしません。公開する場合は、Cloudflare Access でログインを必須にしてください。</p>`,

howto_ddns:`<p>家のインターネットのアドレス(グローバル IP)が変わっても、同じ名前でつながるようにする仕組みです。VPN を家の外から使うときなどに使います。</p>
<ol>
<li><b>MyDNS.JP に登録する</b>:<a href="https://www.mydns.jp/" target="_blank" rel="noopener">MyDNS.JP</a> を開き、右上の「JOIN US」から名前・住所・メールアドレスなどを入れて登録します。マスター ID とパスワードがメールで届きます。</li>
<li><b>名前を決める</b>:届いた ID とパスワードで MyDNS.JP にログインし、「DOMAIN INFO」で使う名前を登録します。例えば <code>myhome.mydns.jp</code> のように、MyDNS.JP の名前の下に自分の名前を付けたもの(空いていれば無料)か、自分で持っているドメインを入れ、「CHECK」→「OK」で登録します。</li>
<li><b>このカードに入れる</b>:「設定」に MyDNS のマスター ID とパスワードを入れて「保存」し、「今すぐ更新」で OK になるのを確かめてから、スイッチを ON にします。以後は決めた間隔で自動で通知します。</li>
<li>IPv6 でもつなぐ場合は「IPv6 も更新」を ON にします。</li></ol>
<p class="muted">MyDNS.JP は、1か月ほど通知が無いと登録を消します。Pi を長く止める場合は注意してください。<br>
家の外からつなぐには、このほかにルーターのポート開放(VPN なら VPN Frost Server の案内)が必要です。Web の画面を外から使うだけなら、Cloudflare Tunnel の方が安全です。</p>`,
});

Object.assign(I18N.en, {
howto:"📖 How to set up",
howto_vpn:`<p>VPN runs in the separate "VPN Frost Server" kit. This card only shows whether it is installed and links to its page.</p>`,
howto_adblock:`<ol><li>Give the Pi a fixed IP (Settings → Network) or reserve it in the router.</li>
<li>Set the Pi-hole password in Settings, save, and turn the card ON.</li>
<li>In your router, set the DHCP DNS server to the Pi's IP (or set DNS on each device).</li>
<li>Use "Pause 5 min" if a page breaks; allow sites under Domains in Pi-hole.</li></ol>
<p class="muted">Before turning this OFF, change the router's DNS back.</p>`,
howto_nas:`<p>Turning this ON installs openmediavault (10–20 min). Open it, log in as admin / openmediavault and change the password. Press ✓ on the yellow bar to apply changes.</p>
<ol><li>Storage → File Systems: create (erases) or mount the USB disk.</li>
<li>Storage → Shared Folders: add a folder (e.g. share) on that disk.</li>
<li>Users → Users: add a user; give it read/write in the folder's permissions.</li>
<li>Services → SMB/CIFS: enable, then add the shared folder under Shares.</li></ol>
<p>Open from Windows <code>\\\\PI-IP\\share</code>, Mac <code>smb://PI-IP/share</code>, iPhone Files → Connect to Server, Android an SMB file manager.</p>`,
howto_tv:`<ol><li>Plug in the PX-S1UD and the B-CAS card reader, connect the antenna.</li>
<li>Get the firmware (or upload isdbt_rio.inp) and check all items are OK.</li>
<li>Turn ON, then run Channel scan (about 10 min).</li>
<li>Open EPGStation to record from the guide or watch live (720p is smooth on Pi 5).</li></ol>`,
howto_media:`<ol><li>Turn ON, open Jellyfin and create the admin user.</li>
<li>Put media on a NAS shared folder (set the media location to the NAS disk, share its <code>media</code> folder by SMB, copy files from a PC).</li>
<li>Dashboard → Libraries → Add. Use the Pi path with <code>/data</code> in front, e.g. <code>/data/srv/multi-frost-server/media</code>, <code>/data/srv/multi-frost-server/tv</code>, <code>/data/srv/mfs-cloud/NAME</code>.</li>
<li>Watch in a browser, Jellyfin apps, or Kodi with "Jellyfin for Kodi".</li></ol>`,
howto_cloud:`<ol><li>Set the admin user and password, save, turn ON (first start takes minutes).</li>
<li>Open Nextcloud and log in.</li></ol>
<p><b>Phone photo backup</b></p>
<ol><li>Install the Nextcloud app and scan the Login QR from "Use with the mobile app".</li>
<li>iPhone: More → Settings → Auto upload ON; enable Background App Refresh; open the app now and then.</li>
<li>Android: menu → Auto upload, turn on the camera folder; exclude Nextcloud from battery optimization.</li>
<li>The destination folder is shown in the app's auto upload settings.</li></ol>`,
howto_radio:`<ol><li>Turn ON and open the Radio tab.</li><li>Choose where to play and press a station.</li>
<li>Reserve from the guide or by keywords.</li><li>Play or download recordings; connect Google Drive to save there.</li></ol>`,
howto_game:`<ol><li>Turning ON installs RetroArch and the available emulator cores automatically.</li>
<li>Use ROMs dumped from software you own; upload them under ROMs (zip is OK).</li>
<li>BIOS (dumped from your own console): PlayStation <code>scph5500/5501/5502.bin</code> (required), PC Engine CD <code>syscard3.pce</code>, Disk System <code>disksys.rom</code>, optional GBA <code>gba_bios.bin</code>, DS <code>bios7.bin</code> <code>bios9.bin</code> <code>firmware.bin</code>.</li>
<li>Plug in a USB gamepad and turn Power ON. START + SELECT opens the menu (save states, quit).</li></ol>`,
howto_tunnel:`<ol><li>In Cloudflare Zero Trust → Networks → Tunnels, create a Cloudflared tunnel.</li>
<li>Copy the install command (or token), paste it in Settings, save, turn ON.</li>
<li>Add Public Hostnames pointing to the services in the table below.</li></ol>
<p class="muted">Don't expose the NAS without Cloudflare Access.</p>`,
howto_ddns:`<ol><li>Register at <a href="https://www.mydns.jp/" target="_blank" rel="noopener">MyDNS.JP</a> (JOIN US). The master ID and password arrive by email.</li>
<li>Log in and register a name under DOMAIN INFO (e.g. myhome.mydns.jp).</li>
<li>Enter the ID and password here, save, test, then turn ON.</li></ol>
<p class="muted">MyDNS.JP deletes names without updates for about a month. Outside access also needs router port forwarding (or use Cloudflare Tunnel).</p>`,
});
