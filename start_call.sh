#!/bin/bash
# Starts the secure link and the call app together, and keeps the Mac awake. Control+C stops everything.
cd "$(dirname "$0")" || exit 1
cloudflared tunnel --url http://127.0.0.1:5002 > tunnel.log 2>&1 &
TUNNEL=$!
trap 'kill $TUNNEL 2>/dev/null' EXIT
echo "Creating your link..."
for i in $(seq 60); do
  URL=$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' tunnel.log | grep -v '//api\.' | head -1)
  [ -n "$URL" ] && break
  sleep 1
done
if [ -z "$URL" ]; then echo "No link. Last lines of tunnel.log:"; tail -5 tunnel.log; exit 1; fi
echo "Wait about 15 seconds before opening the links below."
caffeinate -i -w $$ &
.venv/bin/python -u call.py "$URL" "${1:-Aishani}" "${2:-Grandma}"
