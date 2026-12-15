FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      nodejs npm ca-certificates git \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir -U yt-dlp bgutil-ytdlp-pot-provider \
 && git clone --depth 1 --branch 2.0.2 \
      https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil

WORKDIR /opt/bgutil/server
RUN npm ci && npx tsc

WORKDIR /app
COPY package.json ./
RUN npm install --omit=dev
COPY . .

EXPOSE 10000
CMD ["sh", "start.sh"]
