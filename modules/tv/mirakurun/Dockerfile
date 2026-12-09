ARG BASE_IMAGE=chinachu/mirakurun:latest
FROM ${BASE_IMAGE}
ARG DVBCONF_REPO=https://github.com/Chinachu/dvbconf-for-isdb.git
ARG DVBCONF_REF=master
# dvbv5-zap(DVB チューナー操作)、pcscd(カードリーダー)、pcsc-tools(読み取りテスト)、B25 デコーダー
RUN apt-get update \
 && apt-get install -y --no-install-recommends dvb-tools pcscd libpcsclite1 libccid pcsc-tools git ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && git clone --depth 1 -b "${DVBCONF_REF}" "${DVBCONF_REPO}" /opt/dvbconf \
 && (command -v arib-b25-stream-test || npm install -g arib-b25-stream-test)
COPY startup /opt/bin/startup
RUN chmod +x /opt/bin/startup
