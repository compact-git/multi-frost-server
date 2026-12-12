Multi Frost Server 取扱説明書サイト {VER}
==========================================

■ 中身(zip は入れ子なし。展開すると index.html が直下)
  index.html    ホーム(できること・必要なもの・導入の流れ・ダウンロード)
  setup.html    導入する(Imager → 準備ツール → 初回起動 → 管理画面・IP の固定・更新)
  features.html 機能の説明
  outside.html  家の外から使う(グローバル IP・ポート開放・DDNS・VPN・Cloudflare Tunnel・playit.gg)
  family.html   家族で使う(家族向けのページ)
  trouble.html  困ったとき
  licenses.html ライセンスの一覧(上の帯には出さず、各ページの足もとからリンク)
  style.css / site.js / icon.svg

■ Cloudflare Pages への公開
  1. Cloudflare の「Workers & Pages」→「作成」→「Pages」→「アセットをアップロード」
  2. この zip をそのままアップロード(ビルドの設定は不要)
  3. 「カスタムドメイン」で multi.rider.tokyo(案)などを追加
  (画面の名前は、Cloudflare の画面の版によって少し違うことがあります)
  サイトの中のリンクはすべて相対なので、ドメイン名は自由に決めてかまいません。

■ ダウンロードのボタン(更新を自動で反映)
  - ボタンを開いたブラウザが最新のリリースを問い合わせ、準備ツールの zip の直リンクに差し替えて、
    「最新版 v<版>」と表示します(30 分ためる)。問い合わせに失敗したときは、最新のリリースのページが開きます。
  - キットの版が上がっても、このサイトを上げ直す必要はありません。
    説明の内容が変わったときだけ、作り直して上げ直します。

■ 外部への読み込み
  ダウンロードのボタン用の問い合わせ(api.github.com)1 回だけ。アクセス解析・フォーム・外部のフォントはありません。

■ 作り直し
  リポジトリの site/ にあります(src/ を編集して python3 site/build.py)。
  ライセンスの一覧は、管理画面と同じ hub/static/licenses.json から作ります。

© compact
