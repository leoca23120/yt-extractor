FROM node:22-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 python3-pip ca-certificates git \
 && rm -rf /var/lib/apt/lists/*

RUN pip3 install --no-cache-dir --break-system-packages -U yt-dlp

# Generador de tokens
RUN git clone --depth 1 --branch 2.0.2 \
      https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil

# Plugin en la carpeta que yt-dlp lee siempre
RUN mkdir -p /etc/yt-dlp/plugins \
 && cp -r /opt/bgutil/plugin/yt_dlp_plugins /etc/yt-dlp/plugins/ \
 && test -f /etc/yt-dlp/plugins/yt_dlp_plugins/extractor/getpot_bgutil_http.py

WORKDIR /opt/bgutil/server
RUN npm ci && npx tsc

WORKDIR /app
COPY server.py start.sh ./

EXPOSE 10000
CMD ["sh", "start.sh"]

RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 python3-pip ca-certificates git ffmpeg \
 && rm -rf /var/lib/apt/lists/*
