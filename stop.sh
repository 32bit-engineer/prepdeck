#!/usr/bin/env bash
# Stop Prepdeck, whether it was started with ./start.sh or ./start.sh --docker.
cd "$(dirname "$0")"
if [ -f .pid ] && kill -0 "$(cat .pid)" 2>/dev/null; then
  kill "$(cat .pid)" && echo "Stopped (pid $(cat .pid))"
elif command -v docker >/dev/null && docker compose ps -q 2>/dev/null | grep -q .; then
  docker compose down && echo "Stopped (Docker). Your data in ./data is kept."
else
  echo "Not running"
fi
rm -f .pid
