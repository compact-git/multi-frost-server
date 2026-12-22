#!/bin/bash
# Multi Frost Server / IRL Frost Server / MC Frost Server / Patrol Frost Server インストーラ
#  - Pi 版:Raspberry Pi OS Lite 64bit(Debian 13 trixie)。Pi 5 推奨、Pi 4 対応。ふつうは SD 準備ツール
#    (cloud-init の初回起動)から自動で実行される。利用者がターミナルを開く必要はない。
#  - Linux 版(単独キットだけ):Ubuntu 22.04 以降・Debian 12 以降の x86_64 / arm64。一行のコマンドで入れる。
#      curl -fsSL https://raw.githubusercontent.com/compact-git/multi-frost-server/main/install.sh | sudo bash -s -- --edition irl
#    (版を決めて入れるときは --tag vX.Y.Z。付けなければ、このファイルの DEFAULT_TAG の版)
#  - 使い方: bash install.sh [--tag vX.Y.Z] [--edition multi|irl|mc|patrol] [--port 80]
#      --edition は最初の 1 回だけ。2 回目以降(管理画面からの更新を含む)は、入れたときの種類を保つ。
#      Pi の単独キットの上で --edition multi を付けると、設定とデータを残したまま Multi Frost Server になる。
set -euo pipefail

REPO="compact-git/multi-frost-server"
# 一行のコマンド(curl … | sudo bash)で入れたときに取る版(版上げのときに書き換える)
DEFAULT_TAG=v0.9.101
TAG=""
EDITION=""
PORT=""
STATE=/var/lib/multi-frost-server
# 記録は /var/lib に置く(openmediavault の WriteCache で /var/log がメモリ上になると、再起動で消えるため)
LOG=$STATE/logs/install.log
KIT=/opt/multi-frost-server

while [ $# -gt 0 ]; do
  case "$1" in
    --tag) TAG="$2"; shift 2 ;;
    --repo) REPO="$2"; shift 2 ;;
    --edition) EDITION="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    *) shift ;;
  esac
done

[ "$(id -u)" -eq 0 ] || { echo "root で実行してください(sudo bash ...)"; exit 1; }
mkdir -p "$STATE/logs"
exec > >(tee -a "$LOG") 2>&1

# ---- キットの種類(edition)と置き場所(platform)
# 種類は状態フォルダに保存し、2 回目以降(管理画面からの更新)は保存した種類を使う
name_of() { case "$1" in irl) echo "IRL Frost Server" ;; mc) echo "MC Frost Server" ;; patrol) echo "Patrol Frost Server" ;; *) echo "Multi Frost Server" ;; esac; }
SAVED_ED=$(cat "$STATE/edition" 2>/dev/null || true)
if grep -qi 'raspberry pi' /proc/device-tree/model 2>/dev/null; then PLATFORM=pi; else PLATFORM=linux; fi
if [ -z "$EDITION" ]; then
  EDITION=${SAVED_ED:-}
  # 種類の記録がなく、すでにキットが入っている(この仕組みより前の Multi)なら multi
  if [ -z "$EDITION" ]; then
    if [ "$PLATFORM" = linux ] && [ ! -f "$STATE/config.json" ]; then
      echo "Linux では、入れるキットを --edition irl / mc / patrol で指定してください"; exit 1
    fi
    EDITION=multi
  fi
fi
case "$EDITION" in multi|irl|mc|patrol) ;; *) echo "--edition は multi / irl / mc / patrol のどれかです: $EDITION"; exit 1 ;; esac
if [ -n "$SAVED_ED" ] && [ "$SAVED_ED" != "$EDITION" ]; then
  # 乗り換えは「Pi の単独キット → Multi」だけ(Multi から単独キットへは戻さない。Linux 版は Multi にしない)
  if [ "$EDITION" != multi ] || [ "$PLATFORM" != pi ]; then
    echo "$(name_of "$SAVED_ED") から $(name_of "$EDITION") へは切り替えられません"
    echo "(切り替えられるのは、Raspberry Pi の単独キット → Multi Frost Server だけです)"; exit 1
  fi
  echo "$(name_of "$SAVED_ED") を Multi Frost Server に切り替えます(設定とデータはそのまま残します)"
fi
if [ "$EDITION" = multi ] && [ "$PLATFORM" != pi ]; then
  echo "Multi Frost Server は Raspberry Pi 専用です。Linux には --edition irl / mc / patrol を指定してください"; exit 1
fi
KNAME=$(name_of "$EDITION")
echo "=== $KNAME install ($EDITION / $PLATFORM) $(date) ==="

ARCH=$(uname -m)
. /etc/os-release
if [ "$PLATFORM" = pi ]; then
  [ "$ARCH" = "aarch64" ] || { echo "64bit 版の Raspberry Pi OS が必要です"; exit 1; }
  if [ "${VERSION_CODENAME:-}" != "trixie" ]; then
    echo "注意: Debian 13 (trixie) 以外です (${VERSION_CODENAME:-?})。openmediavault 8 は trixie 専用です。"
  fi
else
  case "$ARCH" in x86_64|aarch64) ;; *) echo "Linux 版は x86_64 か arm64(aarch64)だけに対応しています: $ARCH"; exit 1 ;; esac
  OSV=${VERSION_ID%%.*}; OSV=${OSV:-0}
  case "${ID:-}" in
    ubuntu) [ "$OSV" -ge 22 ] || { echo "Ubuntu 22.04 以降が必要です(${PRETTY_NAME:-?})"; exit 1; } ;;
    debian) [ "$OSV" -ge 12 ] || { echo "Debian 12 以降が必要です(${PRETTY_NAME:-?})"; exit 1; } ;;
    *) case " ${ID_LIKE:-} " in
         *" ubuntu "*|*" debian "*) echo "注意: ${PRETTY_NAME:-$ID} は動作確認していません(Ubuntu / Debian 系として進めます)" ;;
         *) echo "Linux 版は Ubuntu / Debian 系だけに対応しています(${PRETTY_NAME:-?})"; exit 1 ;;
       esac ;;
  esac
fi

# ---- キット本体の取得
SRC="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
if [ -n "$TAG" ] || [ ! -f "$SRC/hub/app.py" ]; then
  TAG="${TAG:-$DEFAULT_TAG}"
  TMP=$(mktemp -d)
  URL="https://github.com/${REPO}/archive/refs/tags/${TAG}.tar.gz"
  [ "$TAG" = "main" ] && URL="https://github.com/${REPO}/archive/refs/heads/main.tar.gz"
  echo "キットを取得: $URL"
  curl -fsSL "$URL" -o "$TMP/kit.tgz"
  tar -xzf "$TMP/kit.tgz" -C "$TMP"
  SRC="$(find "$TMP" -maxdepth 2 -name install.sh -printf '%h\n' | head -n1)"
fi

# ---- パッケージ
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  python3 curl wget git unzip lsof gnupg ca-certificates rsync
if [ "$EDITION" = multi ]; then
  apt-get install -y --no-install-recommends \
    ffmpeg usbutils avahi-daemon ntfs-3g exfatprogs alsa-utils fuse3 python3-argon2
elif [ "$PLATFORM" = pi ]; then
  apt-get install -y --no-install-recommends usbutils avahi-daemon
fi

# ---- Docker(Docker 公式リポジトリの版を使う。取得できなければ OS の版)
install_docker() {
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    echo "Docker は導入済みです"; return 0
  fi
  local dist=debian
  [ "${ID:-}" = ubuntu ] && dist=ubuntu
  case " ${ID_LIKE:-} " in *" ubuntu "*) [ "${ID:-}" != debian ] && dist=ubuntu ;; esac
  local codename=${VERSION_CODENAME:-}
  [ "$dist" = ubuntu ] && codename=${UBUNTU_CODENAME:-$codename}
  install -m 0755 -d /etc/apt/keyrings
  if curl -fsSL "https://download.docker.com/linux/$dist/gpg" -o /etc/apt/keyrings/docker.asc; then
    chmod a+r /etc/apt/keyrings/docker.asc
    cat > /etc/apt/sources.list.d/docker.sources <<DOCKER
Types: deb
URIs: https://download.docker.com/linux/$dist
Suites: ${codename}
Components: stable
Signed-By: /etc/apt/keyrings/docker.asc
DOCKER
    if apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin docker-buildx-plugin; then
      return 0
    fi
    echo "Docker 公式版を入れられなかったため、OS の版を使います"
    rm -f /etc/apt/sources.list.d/docker.sources
    apt-get update
  fi
  # Debian 版: docker コマンドは docker-cli に分かれている(Ubuntu は docker.io に入っている)
  apt-get install -y docker.io docker-cli docker-compose docker-buildx 2>/dev/null \
    || apt-get install -y docker.io docker-compose-v2 docker-buildx \
    || apt-get install -y docker.io docker-compose
}
install_docker
systemctl enable --now docker
docker --version
docker compose version || docker-compose version

# カードリーダーは Mirakurun コンテナ内の pcscd が使うため、ホスト側の pcscd は止める
[ "$EDITION" = multi ] && { systemctl disable --now pcscd.socket pcscd.service 2>/dev/null || true; }

mkdir -p /etc/multi-frost-server
# ---- Wi-Fi の切断対策(Pi 版だけ。Linux 版のネットワークは OS に任せる)
#  省電力を切る(Pi の Wi-Fi は省電力中に応答しなくなることがある)
if [ "$PLATFORM" = pi ]; then
  mkdir -p /etc/NetworkManager/conf.d
  printf '[connection]\nwifi.powersave = 2\n' > /etc/NetworkManager/conf.d/mfs-wifi-powersave.conf
  [ -f /etc/multi-frost-server/wifi-guard.conf ] || printf 'ENABLED=1\nINTERVAL=30\nAUTO_CHIP=1\n' > /etc/multi-frost-server/wifi-guard.conf
  apt-get install -y --no-install-recommends iw
fi

# ---- rclone(公式版を版・チェックサム固定で入れる。取れなければミラー)
install_rclone() {
  local ver sha url tmp
  ver=$(grep -E '^RCLONE_VERSION=' "$SRC/versions.lock" | cut -d= -f2)
  sha=$(grep -E '^RCLONE_SHA256_ARM64=' "$SRC/versions.lock" | cut -d= -f2)
  if /usr/local/bin/rclone version 2>/dev/null | grep -q "v$ver\b"; then echo "rclone v$ver は導入済みです"; return 0; fi
  tmp=$(mktemp -d)
  for url in "https://github.com/rclone/rclone/releases/download/v$ver/rclone-v$ver-linux-arm64.zip" \
             "https://downloads.rclone.org/v$ver/rclone-v$ver-linux-arm64.zip" \
             "https://github.com/${REPO}/releases/download/mirror-latest/rclone-v$ver-linux-arm64.zip"; do
    if curl -fsSL "$url" -o "$tmp/r.zip" && echo "$sha  $tmp/r.zip" | sha256sum -c - >/dev/null 2>&1; then
      unzip -oq "$tmp/r.zip" -d "$tmp" && install -m 755 "$tmp/rclone-v$ver-linux-arm64/rclone" /usr/local/bin/rclone
      rm -rf "$tmp"; echo "rclone v$ver を入れました"; return 0
    fi
  done
  rm -rf "$tmp"; echo "注意: rclone を取得できませんでした(クラウドストレージは使えません)"
}
if [ "$EDITION" = multi ]; then   # クラウドストレージは Multi だけ
  install_rclone
  grep -q '^user_allow_other' /etc/fuse.conf 2>/dev/null || echo user_allow_other >> /etc/fuse.conf
fi

# ---- 配置
mkdir -p "$KIT" "$STATE" /srv/multi-frost-server
if [ "$(readlink -f "$SRC")" != "$(readlink -f "$KIT")" ]; then
  rsync -a --delete --exclude .git "$SRC"/ "$KIT"/
fi
chmod 700 "$STATE"
echo "$EDITION" > "$STATE/edition"
echo "$PLATFORM" > "$STATE/platform"

# ---- 管理画面のポート(Linux 版で 80 番がほかのソフトに使われていたら 8088 番に)
DROP=/etc/systemd/system/multi-frost-server-hub.service.d
if [ -z "$PORT" ] && [ -f "$DROP/mfs-port.conf" ]; then
  PORT=$(sed -n 's/^Environment=MFS_PORT=//p' "$DROP/mfs-port.conf" | head -n1)
fi
if [ -z "$PORT" ] && [ "$PLATFORM" = linux ]; then
  PORT=80
  if ! systemctl is-active -q multi-frost-server-hub.service 2>/dev/null && (exec 3<>/dev/tcp/127.0.0.1/80) 2>/dev/null; then
    PORT=8088
    echo "80 番はほかのソフトが使っているため、管理画面は ${PORT} 番にします(--port で変えられます)"
  fi
fi
if [ -n "$PORT" ] && [ "$PORT" != 80 ]; then
  mkdir -p "$DROP"
  printf '[Service]\nEnvironment=MFS_PORT=%s\n' "$PORT" > "$DROP/mfs-port.conf"
else
  rm -f "$DROP/mfs-port.conf"
fi

install -m 644 "$KIT/systemd/multi-frost-server-hub.service" /etc/systemd/system/multi-frost-server-hub.service
install -m 644 "$KIT/systemd/mfs-health.service" /etc/systemd/system/mfs-health.service
UNITS="multi-frost-server-hub.service mfs-health.service"
if [ "$PLATFORM" = pi ]; then
  install -m 644 "$KIT/systemd/mfs-wifi-guard.service" /etc/systemd/system/mfs-wifi-guard.service
  UNITS="$UNITS mfs-wifi-guard.service"
fi
systemctl daemon-reload
systemctl enable $UNITS
systemctl restart $UNITS
# フリーズの見張り:完全に固まったときは Pi の部品の watchdog で再起動、カーネルの異常は 10 秒後に再起動
# (管理画面の「設定 → フリーズの見張り」で OFF にしたときは、watchdog は入れない)
python3 "$KIT/hub/health.py" apply || true
# キットの中のプログラムを使う常駐(動いているものだけ)を、新しい版で動かし直す
systemctl try-restart mfs-assistant.service 2>/dev/null || true

# Docker のログ肥大を防ぐ
if [ ! -f /etc/docker/daemon.json ]; then
  echo '{"log-driver":"json-file","log-opts":{"max-size":"1m","max-file":"3"}}' > /etc/docker/daemon.json
  systemctl restart docker
fi

# VPN(VPN Frost SE)と同居するとき:Docker が FORWARD を DROP にしても、VPN の端末の通信を通す(Pi 版だけ)
if [ "$PLATFORM" = pi ]; then
  mkdir -p /etc/systemd/system/docker.service.d
  cat > /etc/systemd/system/docker.service.d/mfs-vpn.conf <<'DROPIN'
[Service]
ExecStartPost=-/usr/bin/python3 /opt/multi-frost-server/tools/mfs-docker-vpn
DROPIN
  systemctl daemon-reload
  python3 /opt/multi-frost-server/tools/mfs-docker-vpn || true
fi

HN=$(hostname)
P=""; [ -n "$PORT" ] && [ "$PORT" != 80 ] && P=":$PORT"
echo "=== 完了($KNAME) ==="
if [ "$PLATFORM" = pi ]; then
  echo "ブラウザで http://${HN}.local${P}/ または http://$(hostname -I | awk '{print $1}')${P}/ を開いてください"
else
  echo "ブラウザで http://$(hostname -I | awk '{print $1}')${P}/ を開いてください(はじめに管理パスワードを決めます)"
fi
