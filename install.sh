#!/bin/bash
# Multi Frost Server インストーラ
#  - Raspberry Pi OS Lite 64bit(Debian 13 trixie)を想定。Pi 5 推奨、Pi 4 対応。
#  - 通常は cloud-init(初回起動時)から自動で実行される。利用者がターミナルを開く必要はない。
#  - 使い方: bash install.sh            … このファイルと同じ場所にあるキットを導入
#            bash install.sh --tag v0.9.63 … GitHub からキットを取得して導入
set -euo pipefail

REPO="compact-git/multi-frost-server"
TAG=""
STATE=/var/lib/multi-frost-server
# 記録は /var/lib に置く(openmediavault の WriteCache で /var/log がメモリ上になると、再起動で消えるため)
LOG=$STATE/logs/install.log
KIT=/opt/multi-frost-server

while [ $# -gt 0 ]; do
  case "$1" in
    --tag) TAG="$2"; shift 2 ;;
    --repo) REPO="$2"; shift 2 ;;
    *) shift ;;
  esac
done

mkdir -p "$STATE/logs"
exec > >(tee -a "$LOG") 2>&1
echo "=== Multi Frost Server install $(date) ==="

[ "$(id -u)" -eq 0 ] || { echo "root で実行してください"; exit 1; }
[ "$(uname -m)" = "aarch64" ] || { echo "64bit 版の Raspberry Pi OS が必要です"; exit 1; }
. /etc/os-release
if [ "${VERSION_CODENAME:-}" != "trixie" ]; then
  echo "注意: Debian 13 (trixie) 以外です (${VERSION_CODENAME:-?})。openmediavault 8 は trixie 専用です。"
fi

# ---- キット本体の取得
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -n "$TAG" ] || [ ! -f "$SRC/hub/app.py" ]; then
  TAG="${TAG:-main}"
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
  python3 ffmpeg curl wget git unzip usbutils lsof gnupg \
  avahi-daemon ca-certificates ntfs-3g exfatprogs rsync alsa-utils fuse3 python3-argon2

# ---- Docker(arm64 は Docker 公式リポジトリの版を使う。取得できなければ Debian 版)
install_docker() {
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    echo "Docker は導入済みです"; return 0
  fi
  install -m 0755 -d /etc/apt/keyrings
  if curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc; then
    chmod a+r /etc/apt/keyrings/docker.asc
    cat > /etc/apt/sources.list.d/docker.sources <<DOCKER
Types: deb
URIs: https://download.docker.com/linux/debian
Suites: ${VERSION_CODENAME}
Components: stable
Signed-By: /etc/apt/keyrings/docker.asc
DOCKER
    if apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin docker-buildx-plugin; then
      return 0
    fi
    echo "Docker 公式版を入れられなかったため、Debian 版を使います"
    rm -f /etc/apt/sources.list.d/docker.sources
    apt-get update
  fi
  # Debian 版: docker コマンドは docker-cli に分かれている
  apt-get install -y docker.io docker-cli docker-compose docker-buildx
}
install_docker
systemctl enable --now docker
docker --version
docker compose version || docker-compose version

# カードリーダーは Mirakurun コンテナ内の pcscd が使うため、ホスト側の pcscd は止める
systemctl disable --now pcscd.socket pcscd.service 2>/dev/null || true

# ---- Wi-Fi の切断対策
#  省電力を切る(Pi の Wi-Fi は省電力中に応答しなくなることがある)
mkdir -p /etc/NetworkManager/conf.d /etc/multi-frost-server
printf '[connection]\nwifi.powersave = 2\n' > /etc/NetworkManager/conf.d/mfs-wifi-powersave.conf
[ -f /etc/multi-frost-server/wifi-guard.conf ] || printf 'ENABLED=1\nINTERVAL=30\nAUTO_CHIP=1\n' > /etc/multi-frost-server/wifi-guard.conf
apt-get install -y --no-install-recommends iw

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
install_rclone
grep -q '^user_allow_other' /etc/fuse.conf 2>/dev/null || echo user_allow_other >> /etc/fuse.conf

# ---- 配置
mkdir -p "$KIT" "$STATE" /srv/multi-frost-server
if [ "$(readlink -f "$SRC")" != "$(readlink -f "$KIT")" ]; then
  rsync -a --delete --exclude .git "$SRC"/ "$KIT"/
fi
chmod 700 "$STATE"
install -m 644 "$KIT/systemd/multi-frost-server-hub.service" /etc/systemd/system/multi-frost-server-hub.service
systemctl daemon-reload
install -m 644 "$KIT/systemd/mfs-wifi-guard.service" /etc/systemd/system/mfs-wifi-guard.service
systemctl daemon-reload
install -m 644 "$KIT/systemd/mfs-health.service" /etc/systemd/system/mfs-health.service
systemctl daemon-reload
systemctl enable multi-frost-server-hub.service mfs-wifi-guard.service mfs-health.service
systemctl restart multi-frost-server-hub.service mfs-wifi-guard.service mfs-health.service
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

# VPN(VPN Frost SE)と同居するとき:Docker が FORWARD を DROP にしても、VPN の端末の通信を通す
mkdir -p /etc/systemd/system/docker.service.d
cat > /etc/systemd/system/docker.service.d/mfs-vpn.conf <<'DROPIN'
[Service]
ExecStartPost=-/usr/bin/python3 /opt/multi-frost-server/tools/mfs-docker-vpn
DROPIN
systemctl daemon-reload
python3 /opt/multi-frost-server/tools/mfs-docker-vpn || true

HN=$(hostname)
echo "=== 完了 ==="
echo "ブラウザで http://${HN}.local/ または http://$(hostname -I | awk '{print $1}')/ を開いてください"
