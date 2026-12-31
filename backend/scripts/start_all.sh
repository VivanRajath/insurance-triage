#!/bin/bash
# Runs the backend and the website side by side. If either one stops, the container stops, and the host restarts it.
python -m scripts.serve &
backend=$!
# The website opens only when the backend answers, so nobody meets a sign-in page that cannot sign them in.
until (exec 3<>/dev/tcp/127.0.0.1/8000) 2>/dev/null; do
  kill -0 $backend 2>/dev/null || exit 1
  sleep 0.5
done
HOSTNAME=0.0.0.0 PORT="${PORT:-10000}" NODE_ENV=production NODE_OPTIONS=--max-old-space-size=128 node /srv/web/server.js &
wait -n
exit 1
