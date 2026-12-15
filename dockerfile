FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
      nodejs npm ca-certificates git \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir -U yt-dlp

# El generador de tokens
RUN git clone --depth 1 --branch 2.0.2 \
      https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil

# El plugin, copiado a la carpeta que yt-dlp lee siempre
RUN mkdir -p /etc/yt-dlp/plugins \
 && cp -r /opt/bgutil/plugin/yt_dlp_plugins /etc/yt-dlp/plugins/ \
 && test -f /etc/yt-dlp/plugins/yt_dlp_plugins/extractor/getpot_bgutil_http.py

WORKDIR /opt/bgutil/server
RUN npm ci && npx tsc

WORKDIR /app
COPY package.json ./
RUN npm install --omit=dev
COPY . .

EXPOSE 10000
CMD ["sh", "start.sh"]
