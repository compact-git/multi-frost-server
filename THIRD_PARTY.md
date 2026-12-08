# 外部ソフトウェア

このキット(MIT、Copyright (c) compact)は、次のソフトウェアを**導入時に各配布元から取得**して使います。
キット自体には同梱していません(管理画面で使う次の2つだけは同梱しています:QR コード表示の qrcode-generator `hub/static/qrcode.js`(MIT、Copyright (c) 2009 Kazuhiko Arase)、ターミナル表示の xterm.js と addon-fit `hub/static/term/`(MIT、Copyright (c) The xterm.js authors ほか。`hub/static/term/LICENSE-xterm.txt`))。各ソフトウェアのライセンスはそれぞれの配布元に従います。

| 機能 | ソフトウェア | ライセンス | 取得元 |
|---|---|---|---|
| 地デジ | Mirakurun | Apache-2.0 | Docker Hub chinachu/mirakurun |
| 地デジ | EPGStation | MIT | Docker Hub l3tnun/epgstation |
| 地デジ | dvbconf-for-isdb | MIT | GitHub Chinachu/dvbconf-for-isdb |
| 地デジ | arib-b25-stream-test | Apache-2.0 | npm |
| 地デジ | FFmpeg / dvb-tools / pcsc-lite | LGPL/GPL ほか | Debian |
| 地デジ | PX-S1UD ファームウェア(isdbt_rio.inp) | 配布元の条件による | PLEX 社サイト(利用者が取得) |
| NAS | openmediavault 8 | GPL-3.0 | openmediavault / omv-extras |
| クラウド | Nextcloud / MariaDB / Redis | AGPL-3.0 / GPL-2.0 / BSD・RSAL ほか | Docker Hub 公式イメージ |
| メディア | Jellyfin | GPL-2.0 | Docker Hub jellyfin/jellyfin |
| 外部公開 | cloudflared | Apache-2.0 | Docker Hub cloudflare/cloudflared |
| レトロゲーム | RetroArch / libretro の各コア | GPL-3.0 ほか(コアごとに異なる) | Debian |
| 基盤 | Docker / Python / Raspberry Pi OS | 各ライセンス | Debian / Raspberry Pi |

- radiko は株式会社radikoのサービスです。本キットは個人の私的な聴取・録音のために使ってください。
- B-CAS カードを使う地デジ視聴・録画は、私的利用の範囲で、利用者自身の責任で行ってください。
- 本キットはサポートしません(自己責任でご利用ください)。
