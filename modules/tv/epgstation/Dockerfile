ARG BASE_IMAGE=l3tnun/epgstation:latest
FROM ${BASE_IMAGE}
# ffmpeg(Debian 版は libx264 と h264_v4l2m2m を含む)
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/* \
 && cd /app/config \
 && for f in *LogConfig.sample.yml; do [ -e "$f" ] && cp -n "$f" "${f%.sample.yml}.yml"; done; true
