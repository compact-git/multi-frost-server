#!/bin/sh
# Multi Frost Server — SD カード(SSD)準備ツール(Mac / Linux)
# 使い方: sh mfs-sd-setup.sh <bootfs のフォルダ> [--wifi-fix]
#   --wifi-fix … Wi-Fi 部品の認証タイムアウト対策を入れる(通常は不要。入れずにつながらない場合だけ)
#   Mac の例:   sh mfs-sd-setup.sh /Volumes/bootfs
#   Linux の例: sh mfs-sd-setup.sh /media/$USER/bootfs
set -e
TAG=v0.9.26
HERE=$(cd "$(dirname "$0")" && pwd)
BOOT="$1"; FIX=0
[ "$2" = "--wifi-fix" ] && FIX=1
UD="$BOOT/user-data"
[ -f "$BOOT/cmdline.txt" ] || { echo "bootfs が見つかりません: $BOOT"; exit 1; }
[ -f "$UD" ] || { echo "user-data がありません。Imager で「OS のカスタマイズ」を設定して書き込み直してください"; exit 1; }
grep -q 'mfs-install\.sh' "$UD" && { echo "設定済みです"; exit 0; }

snip() { sed "s/__TAG__/$TAG/g" "$HERE/$1"; }
# add_items <key> <items-file>  … 既存の key: の直後に、既存の字下げに合わせて差し込む(無ければ末尾に追加)
add_items() {
  awk -v key="$1" -v items="$2" '
    BEGIN { while ((getline l < items) > 0) it[++n] = l }
    { line[++m] = $0 }
    END {
      idx = 0
      for (i = 1; i <= m; i++) if (line[i] ~ "^" key "[ \t]*:[ \t]*$") { idx = i; break }
      ind = "  "
      if (idx) {
        for (j = idx + 1; j <= m; j++) {
          if (line[j] ~ /^[ \t]*$/) continue
          if (match(line[j], /^[ \t]*-/)) ind = substr(line[j], 1, RLENGTH - 1)
          break
        }
        for (i = 1; i <= m; i++) { print line[i]; if (i == idx) for (k = 1; k <= n; k++) print ind it[k] }
      } else {
        for (i = 1; i <= m; i++) print line[i]
        print key ":"
        for (k = 1; k <= n; k++) print "  " it[k]
      }
    }' "$UD" | tr -d '\r' > "$UD.mfs.tmp"
  cat "$UD.mfs.tmp" > "$UD"; rm -f "$UD.mfs.tmp"
}
T=$(mktemp)
snip snippet-bootcmd-powersave.txt > "$T"
add_items bootcmd "$T"
# Wi-Fi 部品の対策は cmdline.txt に書く(最初の起動からドライバがこの設定で読み込まれる)
if [ "$FIX" = 1 ] && ! grep -q 'brcmfmac\.feature_disable=' "$BOOT/cmdline.txt"; then
  c=$(tr -d '\r\n' < "$BOOT/cmdline.txt")
  printf '%s brcmfmac.feature_disable=0x82000\n' "$c" > "$BOOT/cmdline.txt"
fi
snip snippet-runcmd.txt > "$T"
add_items runcmd "$T"
rm -f "$T"
sync
echo "書き込みました。取り外して Pi に挿し、電源を入れてください。"
