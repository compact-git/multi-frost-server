#!/bin/sh
# Multi Frost Server(と単独キット)— SD カード(SSD)準備ツール(Mac / Linux)
# 使い方: sh mfs-sd-setup.sh <bootfs のフォルダ> [--wifi-fix]
#   --wifi-fix … Wi-Fi 部品の認証タイムアウト対策を入れる(通常は不要。入れずにつながらない場合だけ)
#   Mac の例:   sh mfs-sd-setup.sh /Volumes/bootfs
#   Linux の例: sh mfs-sd-setup.sh /media/$USER/bootfs
set -e
TAG=v0.9.102
# キットの種類(リリースのときに、キットごとの zip で書き換える)
ED=multi
KNAME="Multi Frost Server"
HERE=$(cd "$(dirname "$0")" && pwd)
BOOT="$1"; FIX=0
[ "$2" = "--wifi-fix" ] && FIX=1
UD="$BOOT/user-data"
[ -f "$BOOT/cmdline.txt" ] || { echo "bootfs が見つかりません: $BOOT"; exit 1; }
[ -f "$UD" ] || { echo "user-data がありません。Imager で「OS のカスタマイズ」を設定して書き込み直してください"; exit 1; }
grep -q 'mfs-install\.sh' "$UD" && { echo "設定済みです"; exit 0; }

snip() { sed "s/__TAG__/$TAG/g; s/__ED__/$ED/g" "$HERE/$1"; }

# ---- ホスト名の長さの確認
# 15 文字を超えると、NAS(openmediavault)で Windows のファイル共有(SMB/CIFS)を有効にできない
HMAX=15
suggest_name() {
  s=$(printf '%s' "$1" | tr 'A-Z' 'a-z')
  while [ ${#s} -gt $HMAX ] && [ "${s%-*}" != "$s" ]; do s=${s%-*}; done
  s=$(printf '%s' "$s" | cut -c1-$HMAX | sed 's/^-*//; s/-*$//')
  [ -n "$s" ] || s=multi-frost
  printf '%s' "$s"
}
valid_name() {
  [ ${#1} -le $HMAX ] && printf '%s' "$1" | grep -Eq '^[a-z0-9]([a-z0-9-]*[a-z0-9])?$' && ! printf '%s' "$1" | grep -Eq '^[0-9]+$'
}
# user-data の hostname: と fqdn: の行で、値が旧名のものだけ書き換える
rename_in_ud() {
  awk -v old="$1" -v new="$2" '
    {
      cr = ""; line = $0
      if (sub(/\r$/, "", line)) cr = "\r"
      if (match(line, /^(hostname|fqdn)[ \t]*:[ \t]*/)) {
        head = substr(line, 1, RLENGTH); rest = substr(line, RLENGTH + 1)
        q = ""; if (rest ~ /^["\047]/) { q = substr(rest, 1, 1); rest = substr(rest, 2) }
        val = rest; tail = ""
        if (match(val, /["\047 \t#]/)) { tail = substr(val, RSTART); val = substr(val, 1, RSTART - 1) }
        if (q != "" && substr(tail, 1, 1) == q) tail = substr(tail, 2)
        if (val == old) val = new
        else if (head ~ /^fqdn/ && index(val, old ".") == 1) val = new substr(val, length(old) + 1)
        line = head q val q tail
      }
      print line cr
    }' "$UD" > "$UD.mfs.tmp"
  cat "$UD.mfs.tmp" > "$UD"; rm -f "$UD.mfs.tmp"
}
HN=$(sed -n 's/^hostname:[[:space:]]*["'"'"']\{0,1\}\([^"'"'"'[:space:]#]*\).*/\1/p' "$UD" | head -n 1 | tr -d '\r')
# (ホスト名の長さは NAS のためなので、Multi のときだけ確かめる)
if [ "$ED" = multi ] && [ -n "$HN" ] && [ ${#HN} -gt $HMAX ]; then
  SUG=$(suggest_name "$HN")
  echo "【注意】ホスト名「$HN」は ${#HN} 文字です。"
  echo "  ${HMAX} 文字を超えると、NAS(openmediavault)で Windows のファイル共有(SMB/CIFS)を有効にできません。"
  echo "  管理画面のアドレス(http://ホスト名.local/)も、この名前になります。"
  if [ -r /dev/tty ]; then
    while :; do
      printf '短い名前を入力してください [Enter で %s / そのまま使うなら - ]: ' "$SUG"
      read -r ans < /dev/tty || ans=-
      [ -n "$ans" ] || ans=$SUG
      [ "$ans" = "-" ] && { echo "「$HN」のまま続けます"; break; }
      ans=$(printf '%s' "$ans" | tr 'A-Z' 'a-z')
      if valid_name "$ans"; then
        rename_in_ud "$HN" "$ans"
        echo "ホスト名を「$ans」に変えました"
        break
      fi
      echo "使えるのは ${HMAX} 文字以内の半角の英小文字・数字・ハイフン(先頭と末尾以外)です"
    done
  else
    echo "  (入力できないため、このまま続けます。あとで管理画面の NAS のカードからも変えられます)"
  fi
fi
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
echo "書き込みました。取り外して Pi に挿し、電源を入れてください($KNAME が自動で導入されます)。"
