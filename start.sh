#!/bin/sh
if [ -n "$COOKIES" ]; then printf '%s' "$COOKIES" > /tmp/cookies.txt; fi
cd /opt/bgutil/server
node build/main.js --host 127.0.0.1 --port 4416 &
cd /app
sleep 6
exec python3 server.py
