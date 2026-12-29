// 各カードの「使い方」(かんたんな設定方法)。HTML で書く。
Object.assign(I18N.ja, {
howto:"📖 使い方",

goal_table:`<table class="nettable goaltable"><tr><th>家の外からやりたいこと</th><th>使う機能</th><th>必要な準備</th></tr><tr class="ntband"><th colspan="3">外出先から:画面を開く・送る</th></tr><tr><td>管理画面を開いて、設定を変えたい</td><td><span class="chip warn">VPN</span><br><small>(VPN を使わないときは Cloudflare Tunnel)</small></td><td>VPN と同じ(Cloudflare Tunnel なら Cloudflare のアカウントと自分のドメイン)</td></tr><tr><td>スマホの写真を Nextcloud にバックアップしたい</td><td><span class="chip warn">VPN</span><br><small>(VPN を使わないときは Cloudflare Tunnel)</small></td><td>同上。<b>Cloudflare Tunnel で動画をたくさん送るのは避け、家の Wi-Fi か VPN で</b></td></tr><tr class="ntband"><th colspan="3">外出先から:家にあるものを見る・聴く・使う</th></tr><tr><td>家の地デジを見たい・録画した番組を見たい・録画予約をしたい</td><td><span class="chip warn">VPN</span></td><td>ルーターで UDP 500・4500 を開放(家の名前を知らせるダイナミック DNS は VPN Frost SE が受け持ちます)</td></tr><tr><td>家にある動画(メディアサーバー)を見たい</td><td><span class="chip warn">VPN</span></td><td>同上</td></tr><tr><td>家にある音楽(Music Assistant)を聴きたい</td><td><span class="chip warn">VPN</span></td><td>同上</td></tr><tr><td>家の NAS のファイルを使いたい</td><td><span class="chip warn">VPN</span></td><td>同上</td></tr><tr><td>家族の端末で、家の中と同じように全部使いたい</td><td><span class="chip warn">VPN</span></td><td>同上(家族向けのページは家の中と VPN からだけ開けます)</td></tr><tr class="ntband"><th colspan="3">ほかの人に遊んでもらう</th></tr><tr><td>友だちや配信の視聴者と、マイクラで遊びたい</td><td><span class="chip ok">playit.gg</span></td><td>playit.gg の無料アカウント</td></tr></table><ul class="muted goalnotes"><li>家の中(同じ Wi-Fi・LAN)では、どれも要りません。</li><li><b>グローバル IP アドレスが付かない回線</b>(IPv4 を共有する方式の光回線・マンションの共用回線など)では VPN が使えないため、Cloudflare Tunnel と playit.gg だけになります。</li><li>地デジ(EPGStation)とメディアサーバーは、録画予約や一覧の画面と、動画を見る画面が分けられないため、Cloudflare Tunnel では公開せず VPN で使ってください。</li><li>マイクラは「ポート開放」でも公開できます(そのときだけ、マイクラの設定でダイナミック DNS を使います。VPN Frost SE を入れているときは VPN Frost SE の名前で入れます)が、参加する人に自宅の IP アドレスが分かってしまうので、配信の視聴者など知らない人と遊ぶときは playit.gg を使ってください。</li><li>VPN でつないでいる間は、家の広告ブロック(Pi-hole)も効きます。</li><li>ラジオをその場で聴くだけなら、公式の radiko アプリで十分です(録音した番組は、録音の保存先をクラウドストレージにすると外でも聴けます)。</li><li>Nextcloud の共有リンクで動画を人に見せるのは、Cloudflare の規約で制限されているのでおすすめしません。</li></ul>`,

net_table:`<h4 class="goalh">しくみのちがい</h4><table class="nettable"><tr><th>外から使えるもの</th><th>自宅の IP</th><th>ルーターのポート開放</th></tr><tr class="ntband"><th colspan="3">Cloudflare Tunnel</th></tr><tr><td>Web の画面だけ(管理画面・Nextcloud)。https・自分のドメイン。<b>地デジ・メディアサーバーは VPN で</b>(録画予約や一覧の画面と、動画を見る画面が分けられないため)(Cloudflare の規約で動画の配信は制限されています)</td><td><span class="chip ok">隠れる</span></td><td><span class="chip ok">いらない</span></td></tr><tr class="ntband"><th colspan="3">playit.gg 中継</th></tr><tr><td>マイクラ(Java 版・統合版)だけ</td><td><span class="chip ok">隠れる</span></td><td><span class="chip ok">いらない</span></td></tr><tr class="ntband"><th colspan="3">VPN <small>VPN Frost SE</small></th></tr><tr><td>自分や家族の端末から、家の中と同じようにすべての機能(VPN Frost SE がダイナミック DNS で家の名前を保つ。MyDNS.jp がおすすめ)</td><td><span class="chip warn">見える</span></td><td><span class="chip warn">必要</span></td></tr></table>
<p class="muted">迷ったら:Web の画面を外から見る → Cloudflare Tunnel/外で動画を見る → VPN/マイクラを視聴者と遊ぶ → playit.gg/家族が家の機能を全部使う → VPN(VPN を使わない人だけ、Web の画面に Cloudflare Tunnel)。</p>`,

howto_minecraft:`<p><b>はじめに(playit.gg を使う場合)</b>:自宅の IP アドレスを出さずに公開できます。ルーターの設定はいりません。</p>
<ol>
<li><b>playit.gg のアカウントを作る</b>:<a href="https://playit.gg/" target="_blank" rel="noopener">playit.gg</a> を開き、無料のアカウントを作ってログインします。</li>
<li><b>中継プログラム(エージェント)の鍵をもらう</b>:playit.gg の設定の案内(セットアップウィザード)で、種類に <b>Docker</b> を選び、名前(例: multi-frost)を付けます。表示される <code>SECRET_KEY=</code> の後ろの長い文字列をコピーします。</li>
<li><b>このカードに入れる</b>:「設定」で利用規約(EULA)に同意し、「公開のしかた」を playit.gg にして、SECRET_KEY を貼り付け、「保存」してからスイッチを ON にします(初回は数分かかります)。playit.gg の画面で、エージェントが接続済み(Online)になるのを確かめます。</li>
<li><b>Java 版のトンネルを作る</b>:playit.gg の画面で「Tunnels」→「Create Tunnel(トンネルを作る)」を押し、種類に <b>Minecraft Java</b>、エージェントに 2 で作ったものを選び、つなぎ先(ローカル)を <code>127.0.0.1</code> の <code>25565</code> 番にして作ります。表示されたアドレス(例: <code>○○.joinmc.link</code>)を、カードの「参加アドレス(Java 版)」に貼って保存します。</li>
<li><b>統合版のトンネルを作る</b>:同じように種類を <b>Minecraft Bedrock</b> にし、「How do you run your server?」では <b>With Geyser</b> を選びます(統合版は 2026年10月の更新から NetherNet という新しい方式でつなぐため。下の RakNet は古い方式で、今の統合版では入れません)。つなぎ先を <code>127.0.0.1</code> の <code>19132</code> 番にして作ります。作ったトンネルの画面で「<b>Configuration help</b>」→「<b>Geyser</b>」タブ→「Copy」を押し、カードの「統合版用:playit.gg の Geyser 設定」に貼って保存します(これが無いと外から統合版で入れません)。トンネルのアドレスを「参加アドレス(統合版)」に貼ります。統合版の人は、そのアドレスとポート <code>19132</code> で入ります。</li>
<li><b>視聴者に伝える</b>:カードの参加アドレスを伝えます。Java 版は「マルチプレイ → サーバーを追加」にアドレスを、統合版は「サーバー → サーバーを追加」にアドレスとポートを分けて入れます。</li></ol>
<p class="muted">無料の中継は、経路が遠回りになって遅く感じることがあります(有料版は地域を選べます)。一部のプロバイダーから playit.gg のアドレスにつながらないことがあります。playit.gg の画面の名前や配置は変わることがあります。</p>
<p><b>参加する人を決める</b></p>
<ol>
<li>ふだんは<b>ホワイトリスト</b>に入っている人だけが入れます。「ホワイトリスト」で名前を追加します(統合版の人は「統合版」を選び、Xbox のゲーマータグを入れます)。</li>
<li>新規接続者を受け付けるときは<b>「参加者受付」</b>で時間を選んで「受付を始める」を押します。時間が過ぎるか「受付を終了する」で元に戻ります。「入った人をホワイトリストに自動で追加」にしておくと、次回からもその人は入れます。</li>
<li>困った人は、参加中の一覧から「キック」「BAN」できます。荒らされた建物は、おすすめプラグインの CoreProtect で巻き戻せます(コンソールで <code>co inspect</code>、<code>co rollback u:名前 t:1h</code> など)。</li>
<li>自分を管理者にするには、コンソールで <code>op 自分の名前</code> を実行します。</li></ol>
<p><b>プラグインを入れる</b>:「プラグイン」で、おすすめの追加ボタン、Modrinth の検索、または .jar の追加ができます(サーバーの版に合うものだけ入ります)。追加・削除の後は「再起動」を押します。統合版用の Geyser と Floodgate は自動で入り、起動のたびに最新になります。</p>
<p><b>バックアップ</b>:毎朝 5 時に自動で取ります(設定で変えられます)。保存先は「保存先」で選んだ場所の <code>minecraft-backups</code> です。ワールドは SD カードより USB の SSD に置くと軽く動きます。</p><p><b>固まるとき</b>:描画距離 6・処理距離 4 がおすすめです(初期値)。さらに「ワールドを前もって作っておく(事前生成)」が ON なら、人がいないあいだにワールドを作っておきます(カードに進み具合。初回は数時間)。作り終わるまでは、遠くへ行くと重くなりやすいです。メモリを増やしすぎると、Pi のほかの機能のメモリが足りなくなって、かえって止まることがあります。</p>`,

howto_vpn:`<p class="affects"><b>影響するもの</b>:自分や家族の端末から、家の中にいるのと同じように、すべての機能を使えるようにします(ルーターのポート開放が必要です。家の名前を知らせるダイナミック DNS は VPN Frost SE が受け持ちます)。</p>
<p>VPN は、別のキット「VPN Frost SE」(SoftEther VPN + IKEv2)で動かします。ここからは、入れる・止める・取り外すと、状態の表示ができます。ユーザーの追加や証明書などの VPN の設定は、VPN Frost SE の管理画面で行います。</p>
<ol>
<li>スイッチを ON にすると、VPN Frost SE を入れます(Pi 5 で 10 分前後)。</li>
<li>入ると、このカードに<b>開くアドレス</b>と<b>設定コード</b>(黄色の枠)が出ます。家の中のパソコンかスマホでアドレスを開き、設定コードを入れて、初期設定を続けます。</li>
<li>初期設定で決めるもの:管理パスワード、サーバーのアドレスとダイナミック DNS のサービス(<b>MyDNS.jp がおすすめ</b>。DuckDNS・No-IP・Dynu・更新用の URL も選べます)、証明書の方式。<b>Let's Encrypt を使うときは、MyDNS.jp か DuckDNS を選んでください</b>(ほかのサービスでは 80 番での認証になり、この管理画面とぶつかります)。</li>
<li>ルーターで、<b>UDP 500 と 4500</b> を Pi に転送します(IKEv2)。MS-SSTP や OpenVPN も使うなら TCP 443・UDP 1194 も。</li>
<li>VPN のユーザーを作り、端末に設定を入れます(VPN Frost SE の画面で、端末ごとの設定ファイルを作れます)。</li></ol>
<p class="muted">スイッチを OFF にすると VPN を止めます(設定・証明書・ユーザーは残ります)。取り外すときは、カードのいちばん下の「🗑 アンインストール」から。VPN Frost SE の管理画面は、家の中と VPN の中からだけ開けます(外には公開しません)。<br>
ダイナミック DNS は VPN Frost SE が受け持ちます。VPN Frost SE を入れているあいだは、マイクラの「ポート開放」用のダイナミック DNS は使わず、マイクラの参加者も VPN Frost SE の名前で入ります(同じ名前を 2 か所から知らせないように)。<br>
Docker は中継の通信を止める設定にするので、VPN の端末の通信を通す許可を自動で入れています(VPN Frost SE の画面で範囲を変えても、5 分以内に合わせます)。</p>`,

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
<li>「ファームウェア」の「自動で取得」を押します。まず OS のパッケージ(<code>firmware-siano</code>)から入れ、だめならメーカー(PLEX)の配布から取り出します。どちらも取れないときは、PLEX の<a href="https://www.plex-net.co.jp/download/olddriver.html" target="_blank" rel="noopener">旧ドライバのページ</a>から「PX-S1UD Windows7/Vista/XP 32bit/64bit ドライバ」の zip を落とし、「ファイルを選んで取り込む」で zip のまま(または中の <code>isdbt_rio.inp</code> を)送ります。チューナー・ファームウェア・カードリーダーが OK になるのを確認します。</li>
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
<li>クラウドストレージは <code>/data/srv/mfs-cloud/&lt;名前&gt;</code>(おすすめしません。下の注意を参照)</li></ul></li>
<li>見るときは、ブラウザのほか、Jellyfin アプリ(iPhone / Android / テレビ)や、Kodi の「Jellyfin for Kodi」アドオンが使えます。</li></ol>
<p class="muted"><b>クラウドストレージのフォルダーをライブラリにすると</b>、Jellyfin がファイルを 1 つずつ読んで調べるため、読み込みが詰まって Pi 全体が重くなり、ネットワークまで止まることがあります。動画は NAS のディスクに置くのがおすすめです。使うときは、そのライブラリの設定で「リアルタイム監視」を OFF にし、「ダッシュボード → スケジュールされたタスク」の「メディアライブラリのスキャン」の間隔を長くして、ファイルを足したときだけ手動でスキャンします。</p>`,

howto_cloud:`<ol>
<li>「設定」で管理者のユーザー名とパスワードを決めて「保存」し、スイッチを ON にします。初回は起動に数分かかります。</li>
<li>「開く」で Nextcloud を開き、そのユーザー名とパスワードでログインします。家族の分は、右上のアイコン →「アカウント」で追加します。</li></ol>
<p class="muted">「保存先 → クラウドストレージ」でつないだ Google ドライブや WebDAV などは、Nextcloud にも同じ名前のフォルダで自動で表示されます(管理者のユーザー)。</p>
<p><b>スマホの写真・動画のバックアップ(半自動)</b></p>
<ol>
<li>スマホに「Nextcloud」アプリを入れます(App Store / Google Play)。</li>
<li>このカードの「スマホアプリで使う → ログイン用 QR」で QR を作り、アプリのログイン画面の QR 読み取りで読みます。<br>
家の外でも送りたい場合は、アドレスに Cloudflare Tunnel の https のアドレスを選びます(家の中だけなら Pi の IP アドレスで十分です)。</li>
<li><b>iPhone</b>:アプリの「その他 → 設定 → 自動アップロード」で写真・動画を ON にします。iPhone の「設定 → 一般 → App のバックグラウンド更新」で Nextcloud を ON にします。<br>
iPhone はアプリを長く閉じていると送るのが止まるので、ときどき Nextcloud アプリを開いてください(開くと続きから送ります)。</li>
<li><b>Android</b>:アプリのメニュー →「自動アップロード」で、カメラのフォルダー(DCIM/Camera など)を ON にします。Android の設定で、Nextcloud を「電池の最適化」の対象から外すと、閉じていても送り続けます。<br>
「Wi-Fi のときだけ」「充電中だけ」も選べます。</li>
<li>送り先のフォルダーは、アプリの自動アップロードの設定で確認・変更できます。</li></ol>
<p><b>家の中だけで送る(外に出さない)場合</b></p>
<ol>
<li>ログイン用 QR のアドレスを、Pi の IP アドレス(<code>http://192.168.…</code>)にして読み取ります。Cloudflare Tunnel は使いません。</li>
<li>家の Wi-Fi につながっているあいだだけ送られます。外にいるあいだに撮った分は、家に帰って Wi-Fi につながったときにまとめて送られます(VPN でつないでいるあいだも送れます)。</li>
<li><b>iPhone</b> は、裏で送る時間を iPhone が決めるため、家に帰っても送られないことがあります。<b>家に帰ったら Nextcloud アプリを開く</b>のが確実です(開いているあいだに送ります)。</li>
<li><b>Android</b> は、自動アップロードの設定で「Wi-Fi のときだけ」を ON にしておくと、家の外ではモバイル通信を使わずに待ちます。</li></ol>`,

howto_radio:`<ol>
<li>スイッチを ON にし、カードの「開く」を押します(スマホなら、開いた画面をホーム画面に追加しておくと便利です)。</li>
<li><b>聴く</b>:「再生先」で「このブラウザ」か「Pi 本体」(HDMI の TV や USB スピーカー)を選び、局を押します。</li>
<li><b>予約する</b>:「番組表」で局と日付を選び、番組の「予約」を押します。「キーワード自動予約」に出演者名などを1行ずつ書くと、見つかった番組を自動で予約します。</li>
<li><b>録音を聴く</b>:「録音済み」から、ブラウザで再生・ダウンロード、または Pi 本体で再生できます。</li>
<li><b>録音をクラウドや NAS に保存</b>:先に「保存先 → クラウドストレージ」で Google ドライブや家の NAS をつなぎ、ラジオ画面の「録音の保存先」でそれを選びます。録音が終わるたびに、そこのフォルダへ移します。</li></ol>
<p class="muted">レトロゲームの電源が ON の間は、Pi 本体では再生できません(ブラウザで再生します)。</p>`,

howto_assistant:`<ol>
<li><b>つなぐ</b>:USB マイク(またはマイクとスピーカーが一体の USB スピーカーフォン)を Pi に挿します。音はテレビ(HDMI)・USB スピーカー・3.5mm(Pi 4)から出せます。Bluetooth のヘッドセットも使えます。</li>
<li><b>キーを作る</b>:「設定」の手順で、無料の <b>Groq の API キー</b>を作って貼り、「確認」→「保存」します(Gemini は使いたい人だけ)。</li>
<li><b>ON にする</b>:スイッチを ON にします(数分〜10 分)。「マイク・スピーカー」で使う機器を選び、テストします。</li>
<li><b>話しかける</b>:最初は英語の呼びかけ言葉「<b>Hey Jarvis</b>」がすぐ使えます。呼んで「ピッ」と鳴ったら質問します。答えは 3〜4 文の声で返ります。「画面に出して」と言うと、このカードに文字で詳しく出します。</li>
<li><b>日本語の呼びかけ言葉</b>:「呼びかけ言葉」で「フロスト」などを選び、自分の声を何回か録ってから「学習する」を押します(Pi 5 で 30〜60 分ほど。夜 1 時からにもできます)。終わったら、その言葉を選びます。</li></ol>
<p><b>できること</b>:調べもの(検索つきの AI が最新の情報を調べます)、英語の練習(英語で話しかけると英語で答えます。「〜は英語で何て言う?」「この発音で合ってる?」など)、雑談。</p>
<p class="muted">会話は Pi のメモリーの中だけで、声は残しません。無料枠を使うので、1 日に使える回数には上限があります。聞き取り・答え・読み上げには、Groq・Google・Microsoft(Edge の読み上げ)のサービスを使うため、話した内容はそれらに送られます。呼びかけ言葉の聞き取りは Pi の中だけで行います。</p>`,

howto_audio:`<ol>
<li><b>スピーカーをつなぐ</b>:USB スピーカー・3.5mm(Pi 4)・HDMI のテレビのどれかにつなぎます。</li>
<li><b>ON にする</b>:スイッチを ON にすると、AirPlay と Bluetooth の受け手を入れます(数分)。</li>
<li><b>標準の音声出力先を選ぶ</b>:「スピーカー」で出し先と Pi の名前(例:リビング)を決めて「テスト」→「保存」します。</li>
<li><b>スマホから鳴らす</b>:iPhone は AirPlay のマークから Pi の名前を選びます。Android・PC は「ペアリングを受け付ける」を押してから、Bluetooth の設定で Pi の名前を選びます。</li></ol>
<p class="muted">家族は「家族向けのページ」の「家のスピーカーで鳴らす」から、同じ手順を見られます。</p>`,

howto_music:`<ol>
<li><b>先に「Pi の音声出力」を ON</b>にして、標準の音声出力先を選んでおきます(Pi のスピーカーで鳴らすため)。</li>
<li><b>ON にする</b>:Music Assistant と、Pi のスピーカー(Squeezelite)を入れます(数分)。</li>
<li><b>音楽フォルダーを選ぶ</b>:「音楽フォルダー」で NAS の音楽のフォルダーを追加して保存します。</li>
<li><b>Music Assistant の最初の設定</b>(初回だけ。「開く」から):
  <ol><li>管理者のアカウントを作ります。<b>Music Assistant が起動してから 15 分以内</b>に作らないと「Access Denied(Setup was not completed within 15 minutes…)」と出て作れなくなります。そのときは、このカードのスイッチを OFF → ON にして(Music Assistant の再起動)、すぐに「開く」から作ってください。アカウントを作ったあとは時間の制限はありません。</li>
  <li><b>Settings</b> → <b>Music sources</b> → <b>+ Add a music source</b> →「<b>Filesystem (local disk)</b>」を選び、「<b>Path</b>」に、カードでコピーしたパスを入れて保存します。フォルダーが何か所かあるときは、この操作をフォルダーの数だけくり返します。</li>
  <li><b>Settings</b> → <b>Player providers</b> → <b>+ Add a player provider</b> →「<b>Squeezelite</b>」を選んで、そのまま保存します。少しすると、Pi の名前のプレーヤーが出ます。</li></ol></li>
<li><b>聴く</b>:曲を選び、画面の下のプレーヤーで「Pi の名前」(Pi のスピーカー)か「この端末」を選びます。</li></ol>
<p><b>YouTube Music を使う</b>(<b>Premium のアカウントだけ</b>。無料のアカウントは Music Assistant が対応していません):</p>
<ol><li>Google が YouTube Music の OAuth(Google でログインして許可する方式)をやめたため、ブラウザの <b>Cookie</b> を貼る方式です。パソコンの Chrome の<b>シークレット ウィンドウ</b>で <code>music.youtube.com</code> にログインし、F12 で開発者ツールを開いて「<b>Network</b>」タブへ。左上の検索欄に <code>/browse</code> と入れてから、「ライブラリ」のプレイリストなどを開きます。出てきた行を選び、「<b>Request Headers</b>」の「<b>cookie</b>」の値を丸ごとコピーします(前後に空白を入れない。<code>__Secure-3PAPISID</code> が入っていることを確かめる)。コピーしたら、シークレット ウィンドウはそのまま閉じます(開いたままだと Cookie が入れ替わります)。</li>
<li>Music Assistant の <b>Settings</b> → <b>Music sources</b> → <b>+ Add a music source</b> →「<b>YouTube Music</b>」。「<b>Username</b>」に Gmail のアドレス(ブランド アカウントならその ID)、「<b>Login Cookie</b>」にコピーした値を入れます。「<b>PO Token Server URL</b>」は <code>http://127.0.0.1:4416</code> のまま(キットが Pi の中で PO Token サーバーを動かしています)。保存します。</li>
<li>Cookie には期限があります。再生できなくなったり、ログに「401: Unauthorized」と出たら、1 の手順で Cookie を取り直して貼り替えます。</li></ol>
<p class="muted">PO Token サーバーは、Google が求める「本物の端末からの通信」の証明を作るものです。Music Assistant が YouTube Music を足すときに入れる部品と版が合っている必要があるため、キットが 30 分ごとに確かめて自動で合わせます。足した直後に再生できないときは、数十分おいてから試してください。</p>
<p class="muted">Music Assistant の画面は日本語に対応していないため、英語などで表示されます(言語の一覧に日本語はありません)。画面の名前は、版によって少し違うことがあります。家族は「家族向けのページ」の「音楽」から開きます。</p>
<p class="muted"><b>クラウドストレージ(<code>/srv/mfs-cloud/…</code>)のフォルダーは、音楽フォルダーにしないでください。</b>Music Assistant は曲を 1 曲ずつ読んで調べるため、クラウドだと読み込みが詰まって Pi 全体が重くなり、ネットワークまで止まることがあります。曲は NAS のディスクに置いてください。どうしても使うときは、Music Assistant の Music sources でそのフォルダーの提供元を開き、自動で読み直す間隔(Sync interval など)を長くするか止めて、曲を足したときだけメニューの「Sync now」で読み直します。</p>`,

howto_irl:`<p>スマホ(外出先のモバイル回線)から送った映像を Pi が受け取り、家のパソコンの OBS へ渡します。OBS で字幕(Cast Frost Web など)や効果を重ねて配信します。電波が切れたときは、キットが OBS のシーンを自動で切り替えます(NOALBS と同じ働き)。</p>
<p><b>流れ</b>:スマホ → Pi(この機能)→ 家の OBS(字幕・効果を重ねる)→ Twitch などの配信サイト。<b>スマホのアプリは配信サイトではなく Pi へ送り、配信は家の OBS から始めます</b>。そのため OBS 側の準備(下の 4〜6)が要ります。</p>
<p><b>SRTLA が要るのはどんなとき?</b> SRTLA は、<b>回線を何本か束ねて 1 本の配信として送る</b>方式です。次の 2 つがそろうときだけ使います。それ以外は SRT(または RTMP)で十分なので、OFF のままでかまいません(UDP 5000 も開けなくてよい)。</p>
<table class="nettable"><tr><th>組み合わせ</th><th>SRTLA</th><th>送り方</th></tr>
<tr><td>PRISM Live(どの回線でも)</td><td>要らない(使えない)</td><td>RTMP</td></tr>
<tr><td>Larix Broadcaster(どの回線でも)</td><td>要らない(使えない)</td><td>SRT</td></tr>
<tr><td>Moblin・IRL Pro・IRLEX で、回線は 1 本(スマホのモバイル回線だけ)</td><td>要らない</td><td>SRT</td></tr>
<tr><td>Moblin・IRL Pro・IRLEX で、回線が 2 本以上(モバイル回線+ポケット Wi-Fi・2 枚目の SIM・テザリングしたもう 1 台・USB の LTE ドングルなど)</td><td><b>要る</b></td><td>SRTLA</td></tr></table>
<p class="muted">束ねると、1 本が途切れても残りの回線で送り続けられるため、移動しながらの配信や混んだ場所(イベント会場など)で切れにくくなります。束ねる回線は、別の会社(キャリア)のものにすると効果が大きいです。</p>
<ol>
<li><b>ON にする</b>:MediaMTX(中継サーバー)を入れます(数分)。SRTLA を使うときは「SRTLA を使う」を ON にして保存すると、受け口を Pi の上で組み立てます(初回は 10 分ほど)。</li>
<li><b>ルーターでポートを転送する</b>(外から送るため。<b>これを忘れると外からつながりません</b>):転送先は Pi のアドレス。
  <ul><li><b>PRISM Live など RTMP だけ</b>なら <b>TCP 1935 だけ</b>でかまいません。</li>
  <li>SRT を使うなら <b>UDP 8890</b>、SRTLA を使うなら <b>UDP 5000</b> も。</li>
  <li>家の OBS が Pi から受ける分は家の中だけなので、開けなくてかまいません。</li>
  <li>ヤマハのルーター(RTX など)の例:<code>nat descriptor masquerade static 1000 21 &lt;Pi のアドレス&gt; tcp 1935</code>(1000 は NAT の番号、21 は空いている番号。IP フィルターで絞っているなら、外からの TCP 1935 を通す行も)。</li>
  <li>VPN でつないで送るなら転送は要りません(ただし VPN は回線の切り替えに弱いので、外では直接送るのがおすすめ)。</li></ul></li>
<li><b>スマホのアプリに入れる</b>:カードの「スマホから送る」をコピーして入れます。
  <ul><li><b>PRISM Live</b>(RTMP だけ):「カスタム RTMP」に<b>サーバー URL</b>と<b>ストリームキー</b>を分けて入れます。</li>
  <li><b>Moblin</b>(iPhone)・<b>IRL Pro</b>・<b>IRLEX</b>(Android):SRT か SRTLA のアドレスを丸ごと入れます。</li>
  <li><b>Larix Broadcaster</b>:SRT のアドレスを入れます(SRTLA は使えません)。</li>
  <li>映像の形式は H.264 を前提にしています。アプリの設定が HEVC(H.265)になっている場合は、H.264 に変えてください。</li>
  <li>映像の速さ(ビットレート)は <b>2,500〜4,000 kbps</b> くらいに。低すぎる(とくに動きの少ない画面)と、つながっていても「LOW」になり続けます(下の Q&A)。</li></ul>
  パスワードはアドレスに入っています。漏れたら「パスワードを作り直す」で変え、アプリにも入れ直します。外向きのアドレスで試すときは、<b>スマホの Wi-Fi を切ってモバイル回線で</b>(家の Wi-Fi からだと、ルーターが折り返さずにつながらないことがあります)。家の中で試すだけなら「家の中・VPN から」のアドレスを使えば、ポートの転送なしで届きます。</li>
<li><b>OBS の WebSocket を有効にする</b>:OBS の「ツール → WebSocket サーバー設定」で「WebSocket サーバーを有効にする」に ✓。「接続情報を表示」でパスワードを控えます。</li>
<li><b>OBS にシーンを 3 つ作る</b>:OBS の左下の「シーン」の枠の「+」を押し、名前を <b>IRL LIVE</b>・<b>IRL LOW</b>・<b>IRL BRB</b> にして作ります(名前はカードの設定と同じに。変えたいときは設定で変えられます)。
  <ul><li>「<b>IRL LIVE</b>」:「ソース」の枠の「+」→「<b>メディアソース</b>」を足し、「ローカルファイル」の ✓ を外して、「入力」にカードの「OBS で受ける」のアドレス(SRT がおすすめ)を貼ります。「再接続の遅延」は 1〜2 秒、「ソースがアクティブになったときに再生を再開する」に ✓。この上に Cast Frost Web などのブラウザソースを重ねます。</li>
  <li>「<b>IRL LOW</b>」:IRL LIVE のメディアソースを右クリック →「コピー」、IRL LOW の「ソース」の枠で右クリック →「<b>貼り付け(参照)</b>」。その上に「テキスト」などで「電波が弱いです」と重ねます。</li>
  <li>「<b>IRL BRB</b>」:待ち画面(「画像」や、ローカルファイルの「メディアソース」で動画・BGM)。</li></ul></li>
<li><b>キットと OBS をつなぐ</b>:カードの設定の「OBS のパソコン」に OBS のパソコンのアドレス、ポート(既定 4455)、4 で控えたパスワードを入れて保存し、「OBS につないで確かめる」が ✅ になれば準備完了。シーンとメディアソースの名前も選べるようになります。</li>
<li><b>配信する</b>:OBS で「IRL LIVE」を表示して<b>OBS の「配信開始」</b>を押し、スマホのアプリで送り始めます。映像が弱くなると「IRL LOW」、途切れると「IRL BRB」へ、戻れば「IRL LIVE」へ自動で切り替わります(既定:800 kbps 未満が 3 秒で LOW、途切れが 3 秒で BRB、戻って 5 秒で LIVE)。</li></ol>
<p><b>よくある質問</b></p>
<ul>
<li><b>Q. 外のスマホからつながらない</b> → ルーターのポートの転送(2)を確かめてください。家の Wi-Fi のまま外向きのアドレスに送っていないかも確かめます。それでもだめなら、送った直後に Pi で <code>sudo docker logs --tail 30 mfs-irl-mediamtx</code> を見ると、Pi まで届いているか・パスワードで断られたかが分かります。</li>
<li><b>Q. 電波を切ってもシーンが切り替わらない</b> → 自動で切り替えるのは、①「OBS につないで確かめる」が ✅、②<b>OBS が配信中か録画中</b>、③OBS で IRL の 3 つのシーンのどれかを表示中、の 3 つがそろったときだけです(普段の配信の邪魔をしないため)。カードに「配信していないので切り替えない」と出ていたら ② です。</li>
<li><b>Q. 配信しないで切り替えを試したい</b> → OBS で「<b>録画開始</b>」を押せば、配信中と同じに切り替わります(終わったら録画を止めてファイルを消せば OK)。または設定の「OBS が配信(または録画)しているときだけ切り替える」を OFF に(試したら ON に戻すのがおすすめ)。</li>
<li><b>Q. 電波を切ると、メディアソースが黒い画面(音なし)になる</b> → 正常です。Pi はスマホが止まっても OBS への出口を閉じず、黒い画面と無音を流し続けます(そのため、スマホが戻れば自動で映像も戻ります)。視聴者に黒い画面を見せないために、BRB のシーンへ自動で切り替えます。</li>
<li><b>Q. つながっているのに「LOW」のまま</b> → スマホのアプリのビットレートが低い(または動きの少ない画面でデータが少ない)ためです。アプリの映像の速さを 2,500〜4,000 kbps くらいに上げるか、設定の「LOW にするビットレート」(既定 800)を下げてください。カードに今の受信の速さが出ます。</li>
<li><b>Q. Cast Frost Web が反応しない</b> → Cast Frost Web は、キットが OBS に流す知らせ(カスタム イベント)を受けて効果を出します。OBS の WebSocket につながっていて、その知らせに対応した版であることが必要です。また、上の「シーンが切り替わらない」と同じ条件(OBS が配信中か録画中)のときだけ知らせを出します。</li>
<li><b>Q. OBS だけ(Cast Frost Web なし)だと?</b> → シーンの自動切り替えは動きます。画面に出るのは、それぞれのシーンに置いたもの(待ち画面の画像・動画・BGM・文字)だけで、状態に合わせて変わる演出は出ません。BRB 中も字幕やコメントを出したいときは、そのブラウザソースを「IRL BRB」にも入れておきます。</li></ul>
<p class="muted">切り替えのたび(と 10 秒ごと)に、OBS の WebSocket へ「カスタム イベント」(<code>source: "multi-frost-server", type: "irl"</code>、状態と速さ)を流します。</p>
<p class="muted">Pi の中では、受けた映像を作り直さず(再エンコードしない)そのまま渡すので、Pi の負担は小さいです。スマホ側の設定は 1080p・30fps・2,500〜6,000kbps くらいが目安です。HLS は 8887 番(8888 番は EPGStation が使っています)。</p>`,
howto_patrol:`<p>家族それぞれのメールボックスを Pi が数分おきに監視して、迷惑メールを片付けます。メールソフトやスマホの設定は変えずに使えます(Pi が横からメールボックスを見ます)。中身は別に公開している「Patrol Frost Server」で、判定には rspamd(点数・ブラックリスト・なりすまし確認・利用者ごとの学習)を使います。</p>
<ol>
<li><b>ON にする</b>:Pi の上でコンテナを組み立てて起動します(はじめては 10 分ほど)。</li>
<li><b>管理パスワードを決める</b>:カードの「管理者画面」を開き、管理パスワードを決めます。<b>最初に開いた人が決められる</b>ので、ON にしたらすぐに行ってください。</li>
<li><b>家族が登録する</b>:「個人用画面」(<code>http://&lt;Pi&gt;:8585/</code>)を家族に伝えます。家族向けのページにも「迷惑メール監視」のボタンが出ます。各自が自分のメールアドレスとパスワードで入り、IMAP か POP を選んで、迷惑メールの扱い(フラグ・件名に [spam]・迷惑メールフォルダ・ゴミ箱・削除など)とルールを決めます。使い方は画面に出ます。</li></ol>
<ul>
<li><b>Gmail</b> はアプリパスワードで入ります(作り方は個人用画面に出ます)。<b>Microsoft のアカウント(Outlook.com など)には対応していません</b>。</li>
<li>管理者からも、利用者のメールの中身・履歴・ルール・パスワードは見えません。</li>
<li>家の外から使うなら VPN で。インターネットに出すときは、Cloudflare Tunnel の公開ホスト名で「迷惑メール監視(個人用画面)」を選びます(メールのパスワードを受け取る画面なので、必ず https で)。</li>
<li>メモリは標準で、監視 256MB・判定 640MB までに抑えています。メモリが 1.5GB 未満の Pi では自動で節約の設定になります。</li></ul>
<p class="muted">使うポートは 8585 番だけです(判定エンジンは Docker の中だけで動き、Pi-hole の 53 番ともぶつかりません)。データ(アカウント・暗号化の鍵・学習データ)は <code>/var/lib/multi-frost-server/patrol/data</code> にあります。アンインストールすると消えます。</p>`,
howto_immich:`<p>スマホの写真・動画を自動でこのサーバーにバックアップし、Google フォトのように見る・探すための機能です(Immich)。書類などのファイルの同期・共有は「オンラインストレージ(Nextcloud)」が向いています。写真は Immich、書類は Nextcloud、と分けて使うのがおすすめです。</p>
<ol>
<li><b>ON にする</b>:Immich を入れて起動します(はじめはイメージの取得に数分〜十数分)。写真・動画は「保存先」の <code>immich</code> フォルダ(NAS の HDD などに変えられます)、データベースは Pi の中に置きます。</li>
<li><b>管理者のアカウントを作る</b>:カードの「開く」(<code>http://&lt;Pi&gt;:2283/</code>)をブラウザで開き、はじめに出る画面で管理者のメールアドレス・パスワードを決めます。</li>
<li><b>家族のアカウントを作る</b>:Immich の「管理 → ユーザー」で、家族それぞれのアカウントを作ります(写真は人ごとに分かれます。パートナー共有やアルバムの共有もできます)。</li>
<li><b>スマホにアプリを入れる</b>:App Store / Google Play の「Immich」。サーバーのアドレスにカードのアドレスを入れてログインし、「バックアップ」で写真を選ぶフォルダ(カメラなど)を選ぶと、自動でバックアップします。スマホのアプリは最新版にしてください(サーバーは v4 なので、古い v2 のアプリはつながりません)。</li></ol>
<p><b>AI(顔の見分け・言葉での検索・似た写真)</b>:メモリ 4GB 以上の Pi では初期値で使います。4GB 未満の Pi では、ほかの機能が動かなくならないよう初期値で使いません(設定で変えられます)。はじめにたくさん取り込むと、AI の処理に数時間〜数日かかり、そのあいだ Pi が重くなります。</p>
<p><b>NAS にすでにある写真</b>:設定の「外部ライブラリ」にフォルダを入れると、コピーせずに Immich に見せられます(読むだけ)。入れたあと、Immich の「管理 → 外部ライブラリ」で <code>/external</code> を足します。</p>
<p><b>家の外から</b>:VPN でつなぐのがおすすめです(外でもそのままバックアップできます)。Cloudflare Tunnel でも見られますが、無料の範囲では 1 回に送れる大きさが 100MB までなので、長い動画のバックアップは失敗します。</p>
<p class="muted">ポートは 2283。家族向けのページにも「写真のバックアップ」のボタンが出ます。アンインストールで消すのは Immich の設定とデータベースで、写真・動画のファイルは選んだときだけ消します。</p>`,
howto_game:`<ol>
<li><b>入れる</b>:スイッチを ON にすると、RetroArch と、この OS で使える各機種のエミュレーター(コア)を自動で入れます。NINTENDO64・PCエンジン・プレイステーション・NEOGEO・MAME(アーケード)のコアは、OS に無いので libretro の配布元から自動で取ってきます。コアは自分で追加する必要はありません。「ROM」の機種一覧で「エミュレーターなし」と出る機種は、「ROM」の「追加のコアを取得・更新」を押すと使えるようになることがあります。</li>
<li><b>ROM を用意する</b>:ご自身が持っているソフトから、吸い出し機器(カートリッジ用の吸い出し器など)やパソコンのドライブで吸い出したファイルを使います。ディスクのソフトは <code>.cue</code> と <code>.bin</code>、または <code>.chd</code> にします。</li>
<li><b>ROM を入れる</b>:「ROM」で機種を選び、「ファイルを追加」で送ります(<code>.zip</code> のままでも使えます)。NAS の共有フォルダーから入れたい場合は、「保存先」でゲームの保存先を NAS のディスクにし、その中の <code>game/roms/&lt;機種&gt;</code> へコピーします。</li>
<li><b>BIOS を入れる</b>:必要な機種だけです。「ROM」の機種で「BIOS」を選び、次の名前のまま送ります(ご自身の本体から吸い出したもの)。
<ul><li>プレイステーション(必須):<code>scph5500.bin</code>(日本)/ <code>scph5501.bin</code>(北米)/ <code>scph5502.bin</code>(欧州)</li>
<li>PC エンジン CD-ROM²(CD のソフトのみ必須):<code>syscard3.pce</code></li>
<li>ディスクシステム(必須):<code>disksys.rom</code></li>
<li>NEOGEO(必須):<code>neogeo.zip</code>(BIOS ではなく、「ROM」の <b>NEOGEO</b> にゲームと一緒に入れます)</li>
<li>アーケード(MAME):ゲームごとの <code>.zip</code> を名前を変えずに入れます。MAME 2003-Plus に合う版(0.78 相当の ROM セット)が必要です。基板の BIOS が要るゲーム(例: <code>neogeo.zip</code>)は、同じフォルダに入れます。</li>
<li>NINTENDO64:BIOS はいりません(<code>.z64</code> / <code>.n64</code> / <code>.v64</code>)。Pi 4 では重いソフトがあります。</li>
<li>ゲームボーイアドバンス(なくても可):<code>gba_bios.bin</code></li>
<li>ニンテンドーDS(なくても可):<code>bios7.bin</code>・<code>bios9.bin</code>・<code>firmware.bin</code></li></ul></li>
<li><b>Bluetooth のコントローラー</b>:「Bluetooth コントローラー」を開き、コントローラーをペアリングの状態にして「コントローラーを探す」→「ペアリング」を押します。次からは電源を入れるだけでつながります。</li>
<li><b>遊ぶ</b>:USB のゲームパッドを挿すか Bluetooth のコントローラーの電源を入れ、「電源」を ON にします。TV に出た画面で機種を選び、ソフトを選んで「実行」します。</li>
<li><b>メニュー・セーブ</b>:遊んでいる途中で START と SELECT を同時に押すとメニューが開き、ステートセーブ・ロードや終了ができます。終わるときはメニューの「終了」か、カードの「電源」を OFF にします。</li></ol>`,

howto_tunnel:`<p class="affects"><b>VPN を使わない人向け</b>です(VPN を使っていれば、管理画面も Nextcloud も VPN で開けるので要りません)。<br><b>影響するもの</b>:管理画面と Nextcloud を、家の外から https で開けるようになります。地デジ(EPGStation)とメディアサーバーは、録画予約や一覧の画面と動画を見る画面が分けられないため、ここでは公開せず VPN を使ってください(Cloudflare の規約で、動画の配信は制限されています)。<br><b>影響しないもの</b>:VPN・マイクラ(マイクラは playit.gg を使います)。自宅の IP アドレスは隠れたままです。</p>
<p>ルーターのポート開放はいりません。Cloudflare のアカウントと、Cloudflare に登録したドメインが必要です。</p>
<ol>
<li>Cloudflare の管理画面で「Zero Trust」を開き、「ネットワーク → トンネル」で新しいトンネルを作ります(種類は Cloudflared)。</li>
<li>「コネクタのインストール」の画面に出る長いコマンドをコピーし、このカードの「設定」の「トークン」に貼り付けて「保存」し、スイッチを ON にします(コマンドを丸ごと貼っても大丈夫です)。</li>
<li>Cloudflare のトンネルの画面で「公開ホスト名(Public Hostname)」を追加し、下の表のように、名前ごとに Pi の中のアドレスを指定します。</li></ol>
<p class="muted">NAS(OMV)を外に公開するのはおすすめしません。公開する場合は、Cloudflare Access でログインを必須にしてください。</p>`,

});

Object.assign(I18N.en, {
howto:"📖 How to set up",

goal_table:`<table class="nettable goaltable"><tr><th>What you want to do from outside home</th><th>Use</th><th>What you need</th></tr><tr class="ntband"><th colspan="3">From outside: open pages, send files</th></tr><tr><td>Open the dashboard to change settings</td><td><span class="chip warn">VPN</span><br><small>(Cloudflare Tunnel if you do not use VPN)</small></td><td>Same as VPN (Cloudflare Tunnel: a Cloudflare account and your own domain)</td></tr><tr><td>Back up phone photos to Nextcloud</td><td><span class="chip warn">VPN</span><br><small>(Cloudflare Tunnel if you do not use VPN)</small></td><td>Same. <b>Avoid sending many videos through Cloudflare Tunnel; use home Wi-Fi or VPN</b></td></tr><tr class="ntband"><th colspan="3">From outside: watch, listen to and use what is at home</th></tr><tr><td>Watch live TV or recordings, or schedule recordings</td><td><span class="chip warn">VPN</span></td><td>Forward UDP 500 and 4500 on the router</td></tr><tr><td>Watch videos stored at home (media server)</td><td><span class="chip warn">VPN</span></td><td>Same</td></tr><tr><td>Listen to music stored at home (Music Assistant)</td><td><span class="chip warn">VPN</span></td><td>Same</td></tr><tr><td>Use files on the home NAS</td><td><span class="chip warn">VPN</span></td><td>Same</td></tr><tr><td>Let family devices use everything as at home</td><td><span class="chip warn">VPN</span></td><td>Same (the family page opens only at home or over VPN)</td></tr><tr class="ntband"><th colspan="3">Let others play</th></tr><tr><td>Play Minecraft with friends or stream viewers</td><td><span class="chip ok">playit.gg</span></td><td>A free playit.gg account</td></tr></table><ul class="muted goalnotes"><li>At home (same Wi-Fi/LAN) you need none of these.</li><li><b>Without a global IP address</b> (shared-IPv4 fiber, apartment networks) VPN cannot be used, so only Cloudflare Tunnel and playit.gg remain.</li><li>TV (EPGStation) and the media server mix schedule/list pages with video playback, so do not publish them through Cloudflare Tunnel; use the VPN.</li><li>Minecraft can also be published with port forwarding (only then dynamic DNS is set in the Minecraft settings; with VPN Frost SE installed, players use its name), but players then learn your home IP address, so use playit.gg when playing with stream viewers or strangers.</li><li>While connected over VPN, home ad blocking (Pi-hole) also works.</li><li>To just listen to the radio, the official radiko app is enough (recorded programs can be heard away from home if saved to cloud storage).</li><li>Sharing videos with others through Nextcloud links is restricted by Cloudflare's terms and not recommended.</li></ul>`,

net_table:`<h4 class="goalh">How they differ</h4><table class="nettable"><tr><th>What becomes reachable</th><th>Home IP</th><th>Port forwarding</th></tr><tr class="ntband"><th colspan="3">Cloudflare Tunnel</th></tr><tr><td>Web pages only (admin, Nextcloud), https on your domain. <b>Use TV and the media server over VPN</b> (their pages cannot be separated from video playback) (Cloudflare's terms restrict video delivery)</td><td><span class="chip ok">hidden</span></td><td><span class="chip ok">not needed</span></td></tr><tr class="ntband"><th colspan="3">playit.gg</th></tr><tr><td>Minecraft (Java &amp; Bedrock) only</td><td><span class="chip ok">hidden</span></td><td><span class="chip ok">not needed</span></td></tr><tr class="ntband"><th colspan="3">VPN</th></tr><tr><td>Everything, for your own devices (VPN Frost SE keeps the home name with dynamic DNS; MyDNS.jp recommended)</td><td><span class="chip warn">visible</span></td><td><span class="chip warn">needed</span></td></tr></table>`,
howto_minecraft:`<ol><li>Create a free account at <a href="https://playit.gg/" target="_blank" rel="noopener">playit.gg</a>.</li>
<li>In the setup wizard choose Docker, name the agent, and copy the SECRET_KEY value.</li>
<li>In Settings accept the EULA, choose playit.gg, paste the key, save and turn ON.</li>
<li>In playit.gg create a "Minecraft Java" tunnel to 127.0.0.1:25565 and a "Minecraft Bedrock" tunnel (choose "With Geyser", the NetherNet option; RakNet no longer works with current Bedrock) to 127.0.0.1:19132. On that tunnel open Configuration help → Geyser → Copy and paste it into "Bedrock: playit.gg Geyser settings". Bedrock players join with the tunnel address and port 19132.</li>
<li>Add players to the whitelist, or use Recruit during a stream. Run <code>op YOURNAME</code> in the console to become admin.</li>
<li>Add plugins from Recommended, Modrinth search or a .jar, then Restart.</li></ol><p><b>If it freezes</b>: view 6 / simulation 4 are recommended (default). With pre-generation ON, the world is built ahead while nobody is online (progress on the card; the first run takes hours).</p>`,
howto_vpn:`<p>VPN runs in the separate "VPN Frost SE" kit (SoftEther VPN + IKEv2). From here you can install, stop and remove it and see its status; users and certificates are managed in VPN Frost SE's admin page.</p>
<ol><li>Turn the switch ON to install (about 10 minutes on a Pi 5).</li>
<li>The card then shows the address to open and a setup code (yellow box). Open it on a device at home and enter the code.</li>
<li>For Let's Encrypt, choose MyDNS DNS validation (the other method needs port 80, used by this admin page).</li>
<li>Forward UDP 500 and 4500 to the Pi (IKEv2); also TCP 443 / UDP 1194 for MS-SSTP / OpenVPN.</li></ol>
<p class="muted">Switch OFF stops the VPN (settings stay). VPN Frost SE handles dynamic DNS; while it is installed, the Minecraft port-forwarding dynamic DNS is disabled and players use the VPN Frost SE name. Docker forwarding rules for VPN clients are added automatically.</p>`,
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
<li>Press "Get automatically" for the firmware (it tries the OS package <code>firmware-siano</code>, then PLEX's download). If both fail, download the PX-S1UD Windows driver zip from PLEX's <a href="https://www.plex-net.co.jp/download/olddriver.html" target="_blank" rel="noopener">old driver page</a> and import the zip (or the isdbt_rio.inp inside). Check all items are OK.</li>
<li>Turn ON, then run Channel scan (about 10 min).</li>
<li>Open EPGStation to record from the guide or watch live (720p is smooth on Pi 5).</li></ol>`,
howto_media:`<ol><li>Turn ON, open Jellyfin and create the admin user.</li>
<li>Put media on a NAS shared folder (set the media location to the NAS disk, share its <code>media</code> folder by SMB, copy files from a PC).</li>
<li>Dashboard → Libraries → Add. Use the Pi path with <code>/data</code> in front, e.g. <code>/data/srv/multi-frost-server/media</code>, <code>/data/srv/multi-frost-server/tv</code>, <code>/data/srv/mfs-cloud/NAME</code> (not recommended, see below).</li>
<li>Watch in a browser, Jellyfin apps, or Kodi with "Jellyfin for Kodi".</li></ol>
<p class="muted">A cloud storage library makes Jellyfin read every file, which can stall the mount and slow down the whole Pi. Prefer NAS disks; if you use cloud folders, turn off real-time monitoring for that library and lengthen the library scan task interval.</p>`,
howto_cloud:`<ol><li>Set the admin user and password, save, turn ON (first start takes minutes).</li>
<li>Open Nextcloud and log in.</li></ol>
<p><b>Phone photo backup</b></p>
<ol><li>Install the Nextcloud app and scan the Login QR from "Use with the mobile app".</li>
<li>iPhone: More → Settings → Auto upload ON; enable Background App Refresh; open the app now and then.</li>
<li>Android: menu → Auto upload, turn on the camera folder; exclude Nextcloud from battery optimization.</li>
<li>The destination folder is shown in the app's auto upload settings.</li></ol>
<p><b>LAN only (nothing exposed outside)</b></p>
<ol><li>Use the Pi's IP address (<code>http://192.168.…</code>) in the login QR; no Cloudflare Tunnel.</li>
<li>Uploads happen only on the home Wi-Fi (or over VPN); photos taken outside are sent when you get home.</li>
<li>iPhone decides when background uploads run, so open the Nextcloud app after getting home to be sure.</li>
<li>Android: turn on "Wi-Fi only" in auto upload.</li></ol>`,
howto_radio:`<ol><li>Turn ON and press Open on the card.</li><li>Choose where to play and press a station.</li>
<li>Reserve from the guide or by keywords.</li><li>Play or download recordings. To keep them in the cloud or on a NAS, connect it under Storage → Cloud storage and choose it as the recording destination.</li></ol>`,
howto_assistant:`<ol><li>Plug a USB microphone (or a USB speakerphone) into the Pi. Sound can go to the TV (HDMI), a USB speaker or 3.5 mm (Pi 4). Bluetooth headsets also work.</li>
<li>Create a free <b>Groq API key</b> following the steps in Settings, paste it, press Check and Save (Gemini is optional).</li>
<li>Turn ON (a few to 10 minutes). Choose and test the devices under Microphone & speaker.</li>
<li>Say "<b>Hey Jarvis</b>" (works right away), wait for the beep and ask. Answers are 3–4 spoken sentences; say "show it on the screen" for details on this card.</li>
<li>For a Japanese wake word, pick one under Wake words, record your voice a few times and press Train (30–60 min on a Pi 5, or start at 1:00 AM). Then select it.</li></ol>
<p class="muted">Conversations stay only in memory; voice is never kept. Speech recognition, answers and speech use Groq, Google and Microsoft (Edge speech), so what you say is sent to them. Wake word detection runs only on the Pi.</p>`,
howto_audio:`<ol><li>Connect a USB speaker, 3.5 mm (Pi 4) or the HDMI TV.</li>
<li>Turn ON (installs the AirPlay and Bluetooth receivers).</li>
<li>Under Speaker, choose the default speaker and the Pi name, Test and Save.</li>
<li>iPhone: pick the Pi from the AirPlay icon. Android/PC: press Accept pairing, then pick the Pi in Bluetooth settings.</li></ol>`,
howto_music:`<ol><li>Turn ON Pi audio output first and choose the default speaker.</li>
<li>Turn ON (installs Music Assistant and the Pi speaker player).</li>
<li>Add your NAS music folders under Music folders and save.</li>
<li>First time in Music Assistant (Open): create the admin account within 15 minutes of Music Assistant starting (otherwise it shows "Access Denied"; turn this card OFF → ON and try again right away); Settings → Music sources → + Add a music source → "Filesystem (local disk)", put the copied path in "Path" (repeat for each folder); Settings → Player providers → + Add a player provider → "Squeezelite". A player with the Pi's name appears.</li>
<li>Pick music and choose the Pi or "This device" as the player.</li></ol>
<p><b>YouTube Music</b> (<b>Premium accounts only</b>): Google removed OAuth for YouTube Music, so paste a browser <b>Cookie</b>. In a Chrome incognito window sign in to <code>music.youtube.com</code>, open DevTools (F12) → <b>Network</b>, filter <code>/browse</code>, open a library playlist, select the request and copy the whole <b>cookie</b> value from <b>Request Headers</b> (no extra spaces; it must contain <code>__Secure-3PAPISID</code>), then close the incognito window. In Music Assistant: Settings → Music sources → + Add a music source → "YouTube Music"; fill in <b>Username</b> (Gmail or brand account ID) and <b>Login Cookie</b>, leave <b>PO Token Server URL</b> as <code>http://127.0.0.1:4416</code> (the kit runs the PO Token server on the Pi), and save. Cookies expire; if playback fails or the log shows "401: Unauthorized", copy a new cookie.</p>
<p class="muted">The PO Token server must match the component Music Assistant installs when adding YouTube Music; the kit checks every 30 minutes and matches it automatically. If playback fails right after adding, try again after a while.</p>
<p class="muted"><b>Do not use cloud storage folders (<code>/srv/mfs-cloud/…</code>) as music folders.</b> Music Assistant reads every file, which can stall the cloud mount and slow down the whole Pi, even the network. If you must, lengthen or turn off the provider's automatic sync interval and use "Sync now" after adding music.</p>`,
howto_irl:`<p>The Pi receives video sent from a phone (mobile data, away from home) and passes it to OBS on your home PC, where you add captions (Cast Frost Web etc.) and stream. When the signal drops, the kit switches OBS scenes automatically (like NOALBS).</p>
<p><b>Flow</b>: phone → Pi (this feature) → OBS at home (captions, effects) → Twitch etc. <b>The phone app sends to the Pi, not to the streaming site; you start the stream from OBS</b>, so OBS needs setting up (steps 4–6).</p>
<p><b>When do you need SRTLA?</b> Only with Moblin, IRL Pro or IRLEX <b>and</b> two or more bonded connections (mobile data + pocket Wi-Fi, a second SIM, etc.). PRISM Live (RTMP), Larix (SRT) and single-connection setups do not need it; leave it OFF and do not open UDP 5000.</p>
<ol>
<li><b>Turn ON</b>: installs MediaMTX (a few minutes). For SRTLA, turn on "Use SRTLA" and save (built on the Pi, about 10 minutes the first time).</li>
<li><b>Forward router ports</b> to the Pi (<b>without this, phones outside cannot connect</b>): RTMP only (PRISM Live): <b>TCP 1935 only</b>. Add <b>UDP 8890</b> for SRT and <b>UDP 5000</b> for SRTLA. OBS at home needs no forwarding. Not needed if you send over VPN.</li>
<li><b>Set up the phone app</b> with the addresses on the card: <b>PRISM Live</b> takes <b>server URL</b> and <b>stream key</b> separately under custom RTMP; <b>Moblin</b>, <b>IRL Pro</b>, <b>IRLEX</b> take the whole SRT/SRTLA address; <b>Larix</b> takes SRT. The video format is assumed to be H.264; if the app is set to HEVC (H.265), change it to H.264. Use about <b>2,500–4,000 kbps</b>. Test the outside address on <b>mobile data</b>, not home Wi-Fi (routers often do not loop back); at home, use the "home/VPN" address.</li>
<li><b>Enable OBS WebSocket</b>: Tools → WebSocket Server Settings → enable, and note the password ("Show Connect Info").</li>
<li><b>Create three scenes in OBS</b> with "+" in the Scenes panel: <b>IRL LIVE</b>, <b>IRL LOW</b>, <b>IRL BRB</b>. IRL LIVE: add a <b>Media Source</b>, untick "Local File", paste the card's OBS address (SRT recommended), reconnect delay 1–2 s, tick "Restart playback when source becomes active", and put Cast Frost Web on top. IRL LOW: right-click the media source → Copy, then in IRL LOW right-click → <b>Paste (Reference)</b> and add a "weak signal" text. IRL BRB: a waiting screen.</li>
<li><b>Connect the kit to OBS</b>: enter the PC address, port (4455) and password in the card settings, save, and press "Test OBS connection" (✅).</li>
<li><b>Stream</b>: show "IRL LIVE", press <b>Start Streaming in OBS</b>, then start sending from the phone. Scenes switch to LOW/BRB and back automatically.</li></ol>
<p><b>FAQ</b></p>
<ul>
<li><b>Cannot connect from outside</b> → check port forwarding and that the phone is on mobile data. Then check <code>sudo docker logs --tail 30 mfs-irl-mediamtx</code> on the Pi right after trying.</li>
<li><b>Scenes do not switch</b> → switching needs: OBS test ✅, <b>OBS streaming or recording</b>, and one of the three IRL scenes on screen. "not streaming, so not switching" on the card means the second.</li>
<li><b>Test without streaming</b> → press <b>Start Recording</b> in OBS, or turn off "Only while OBS is streaming (or recording)" (turn it back on afterwards).</li>
<li><b>Media source goes black when the signal drops</b> → normal; the Pi keeps the output open with black video and silence so it recovers by itself. The BRB scene hides it from viewers.</li>
<li><b>Stays "LOW" while connected</b> → the app bitrate is too low (or the picture barely moves). Raise it to 2,500–4,000 kbps or lower the "LOW below" setting (default 800).</li>
<li><b>Cast Frost Web does not react</b> → it must be connected to OBS WebSocket and support the kit's custom event; events are only sent while OBS is streaming or recording.</li>
<li><b>OBS only (no Cast Frost Web)</b> → scene switching works; viewers see what you placed in each scene, without state-driven effects.</li></ul>
<p class="muted">HLS uses port 8887 (8888 is EPGStation). The Pi does not re-encode, so the load is small.</p>`,
howto_patrol:`<p>The Pi checks each family member's mailbox every few minutes and cleans up spam, without changing mail apps. It runs the separately published Patrol Frost Server, using rspamd for filtering.</p>
<ol><li><b>Turn ON</b>: containers are built on the Pi (about 10 minutes the first time).</li>
<li><b>Set the admin password</b> on the card's "Admin page" right away (<b>whoever opens it first sets it</b>).</li>
<li><b>Family members sign up</b> on the "Personal page" (<code>http://&lt;Pi&gt;:8585/</code>, also on the family page) with their own mail address and password, choose IMAP or POP, and set how spam is handled and their rules. Instructions are on screen.</li></ol>
<ul><li><b>Gmail</b> uses an app password. <b>Microsoft accounts (Outlook.com etc.) are not supported</b>.</li>
<li>Even the admin cannot see users' mail, history, rules or passwords.</li>
<li>From outside, use the VPN. To publish it, choose "Spam monitor (personal page)" for a Cloudflare Tunnel host name (always https, since it receives mail passwords).</li></ul>
<p class="muted">Only port 8585 is used. Data lives in <code>/var/lib/multi-frost-server/patrol/data</code> and is removed on uninstall.</p>`,
howto_immich:`<p>Back up phone photos and videos to this server automatically and browse or search them like Google Photos (Immich). For documents, Cloud storage (Nextcloud) fits better: photos in Immich, documents in Nextcloud.</p>
<ol><li><b>Turn ON</b>: Immich is installed (a few minutes for the first download). Photos go to the <code>immich</code> folder in the storage location; the database stays on the Pi.</li>
<li><b>Create the admin account</b> by opening <code>http://&lt;Pi&gt;:2283/</code>.</li>
<li><b>Create family accounts</b> under Administration → Users.</li>
<li><b>Install the Immich app</b>, enter the address on the card as the server, log in, and choose albums to back up. Keep the app up to date (the server is v4; old v2 apps cannot connect).</li></ol>
<p><b>AI</b> (faces, search by words, similar photos) is on by default with 4 GB of memory or more, off below that. A big first import keeps it busy for hours or days.</p>
<p><b>Existing photos on the NAS</b>: set "External library" and add <code>/external</code> under Administration → External Libraries (read-only, no copying).</p>
<p><b>From outside</b>: VPN is recommended. Cloudflare Tunnel works for viewing, but uploads over 100 MB (long videos) fail on the free plan.</p>`,
howto_game:`<ol><li>Turning ON installs RetroArch and the available emulator cores automatically. N64, PC Engine, PlayStation, NEOGEO and MAME (arcade) cores are downloaded from libretro (button "Get / update extra cores" under ROMs). NEOGEO needs <code>neogeo.zip</code> in the NEOGEO ROM folder; MAME uses MAME 2003-Plus (0.78) ROM sets.</li>
<li>Use ROMs dumped from software you own; upload them under ROMs (zip is OK).</li>
<li>BIOS (dumped from your own console): PlayStation <code>scph5500/5501/5502.bin</code> (required), PC Engine CD <code>syscard3.pce</code>, Disk System <code>disksys.rom</code>, optional GBA <code>gba_bios.bin</code>, DS <code>bios7.bin</code> <code>bios9.bin</code> <code>firmware.bin</code>.</li>
<li>Pair Bluetooth controllers under "Bluetooth controllers", or plug in a USB gamepad, then turn Power ON. START + SELECT opens the menu (save states, quit).</li></ol>`,
howto_tunnel:`<p class="affects">Affects: the dashboard and Nextcloud from outside over https. Use the VPN for TV and the media server (their pages include video playback, which Cloudflare restricts). Not VPN or Minecraft (use playit.gg).</p><ol><li>In Cloudflare Zero Trust → Networks → Tunnels, create a Cloudflared tunnel.</li>
<li>Copy the install command (or token), paste it in Settings, save, turn ON.</li>
<li>Add Public Hostnames pointing to the services in the table below.</li></ol>
<p class="muted">Don't expose the NAS without Cloudflare Access.</p>`,
});
