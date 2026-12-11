# 外部ソフトウェア

このキット(MIT、Copyright (c) compact)は、次のソフトウェアを**導入時に各配布元から取得**して使います。
キット自体には同梱していません(管理画面で使う次の2つだけは同梱しています:QR コード表示の qrcode-generator `hub/static/qrcode.js`(MIT、Copyright (c) 2009 Kazuhiko Arase)、ターミナル表示の xterm.js と addon-fit `hub/static/term/`(MIT、Copyright (c) The xterm.js authors ほか。`hub/static/term/LICENSE-xterm.txt`))。各ソフトウェアのライセンスはそれぞれの配布元に従います。

| 機能 | ソフトウェア | ライセンス | 取得元 |
|---|---|---|---|
| 地デジ | Mirakurun | Apache-2.0 | Docker Hub chinachu/mirakurun |
| 地デジ | EPGStation | MIT | Docker Hub l3tnun/epgstation |
| 地デジ | dvbconf-for-isdb | MIT | GitHub Chinachu/dvbconf-for-isdb |
| 地デジ | arib-b25-stream-test | Apache-2.0 | npm |
| 地デジ | FFmpeg / dvb-tools / pcsc-lite / pcsc-tools | LGPL/GPL ほか | Debian |
| 地デジ | PX-S1UD ファームウェア(isdbt_rio.inp) | 配布元の条件による | PLEX 社サイト(利用者が取得) |
| NAS | openmediavault 8 | GPL-3.0 | openmediavault / omv-extras |
| クラウド | Nextcloud / MariaDB / Redis | AGPL-3.0 / GPL-2.0 / BSD・RSAL ほか | Docker Hub 公式イメージ |
| メディア | Jellyfin | GPL-2.0 | Docker Hub jellyfin/jellyfin |
| メディア | Jellyfin MPV Shim / mpv | GPL-3.0 / GPL-2.0+ | PyPI / Debian(使うときだけ) |
| 音楽 | Music Assistant | Apache-2.0 | GHCR music-assistant/server |
| 音楽 | Squeezelite | GPL-3.0 | Debian |
| Pi の音声出力 | shairport-sync / bluez-alsa / bluez-tools | MIT / MIT / GPL-2.0 | Debian |
| 外部公開 | cloudflared | Apache-2.0 | Docker Hub cloudflare/cloudflared |
| 広告ブロック | Pi-hole | EUPL-1.2 | Docker Hub pihole/pihole |
| クラウドストレージ | rclone | MIT | GitHub rclone/rclone(版・チェックサム固定) |
| VPN | VPN Frost SE / SoftEther VPN / strongSwan | MIT / Apache-2.0 / GPL-2.0 | VPN Frost SE の導入スクリプト(使うときだけ) |
| レトロゲーム | RetroArch / libretro の各コア | GPL-3.0 ほか(コアごとに異なる) | Debian |
| レトロゲーム(追加のコア) | Mupen64Plus-Next・Beetle PCE FAST・PCSX ReARMed・FinalBurn Neo・MAME 2003-Plus | GPL-2.0 ほか。FinalBurn Neo と MAME 2003-Plus は非営利に限る独自ライセンス | 導入時に buildbot.libretro.com から取得(キットには含まない) |
| マイクラ | itzg/minecraft-server(Docker イメージ) | Apache-2.0 | Docker Hub |
| マイクラ | Paper | GPL-3.0 | PaperMC(イメージが起動時に取得) |
| マイクラ | Geyser / Floodgate | MIT | GeyserMC(起動時に取得) |
| マイクラ | ViaVersion / ViaBackwards | GPL-3.0 | Modrinth(起動時に取得、設定で外せる) |
| マイクラ | playit.gg エージェント | BSD-2-Clause | ghcr.io/playit-cloud/playit-agent |
| マイクラ | Minecraft サーバー本体 | Minecraft EULA(利用者が同意) | Mojang |
| AI アシスタント | openWakeWord(コードと Hey Jarvis などのモデル) | Apache-2.0(公開モデルは CC BY-NC-SA 4.0) | PyPI / GitHub dscripka/openWakeWord(導入時に取得) |
| AI アシスタント | ONNX Runtime / NumPy / SciPy / scikit-learn / tqdm / requests | MIT / BSD-3-Clause / Apache-2.0 | PyPI |
| AI アシスタント | edge-tts | LGPL-3.0 | PyPI |
| AI アシスタント | webrtcvad-wheels(WebRTC の音声判定) | MIT(WebRTC 部分は BSD-3-Clause) | PyPI |
| AI アシスタント | bluez-alsa(Bluetooth ヘッドセット) | MIT | Debian |
| AI アシスタント | Groq / Gemini / Microsoft Edge の読み上げ(外部サービス) | 各サービスの利用規約 | 利用者が API キーを取得 |
| 基盤 | Docker / Python / Raspberry Pi OS | 各ライセンス | Debian / Raspberry Pi |

管理画面の「設定 → ライセンス」と、家族向けのページの下の「ライセンス」にも、同じ一覧(`hub/static/licenses.json`)を出しています。

- radiko は株式会社radikoのサービスです。本キットは個人の私的な聴取・録音のために使ってください。
- B-CAS カードを使う地デジ視聴・録画は、私的利用の範囲で、利用者自身の責任で行ってください。
- Minecraft は Mojang / Microsoft の製品です。サーバーの利用には Minecraft の利用規約(EULA)への同意が必要です。playit.gg は外部の中継サービスで、その利用規約に従います。
- openWakeWord の公開モデル(Hey Jarvis など)と、聞き間違い対策の公開データは非商用ライセンスです。個人の私的な利用にとどめてください。Groq・Gemini・Edge の読み上げは各社のサービスで、その利用規約に従います。
- 本キットはサポートしません(自己責任でご利用ください)。
