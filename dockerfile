FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
      nodejs npm ca-certificates git \
 && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    pip install --no-cache-dir -U yt-dlp; \
    if ! pip install --no-cache-dir -U bgutil-ytdlp-pot-provider; then echo "PYPI FALLO, uso el repo"; fi; \
    if ! python3 -c "import yt_dlp_plugins.extractor.getpot_bgutil_http"; then \
      git clone --depth 1 --branch 2.0.2 \
        https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil; \
      pip install --no-cache-dir /opt/bgutil/plugin; \
      python3 -c "import yt_dlp_plugins.extractor.getpot_bgutil_http"; \
    fi

RUN set -eux; \
    test -d /opt/bgutil || git clone --depth 1 --branch 2.0.2 \
      https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil; \
    cd /opt/bgutil/server; \
    npm ci; \
    npx tsc

WORKDIR /app
COPY package.json ./
RUN npm install --omit=dev
COPY . .

EXPOSE 10000
CMD ["sh", "start.sh"]
