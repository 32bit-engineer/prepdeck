#!/usr/bin/env bash
# Start Probeora.   ./start.sh [--dev | --docker]
#   (no flag)  run with Python on this machine
#   --dev      the same, restarting when the code changes
#   --docker   run in Docker: the app, plus a sandbox that runs the code you write in the editor
set -e
cd "$(dirname "$0")"
umask 077  # what is created here (keys, accounts, interviews) is for this user only
[ -f .env ] || cp .env.example .env
mkdir -p data sessions resume logs
chmod 600 .env; chmod 700 data sessions resume logs
setting() { grep -E "^$1=" .env | tail -1 | cut -d= -f2 | awk '{print $1}'; }

if [ "$1" = "--docker" ]; then
  command -v docker >/dev/null || { echo "Docker is not installed: https://docs.docker.com/get-docker/"; exit 1; }
  docker compose version >/dev/null 2>&1 || { echo "Docker Compose is missing: https://docs.docker.com/compose/install/"; exit 1; }
  mkdir -p data sessions resume
  # a secret shared by the app and its code sandbox, made once
  if [ -z "$(setting SANDBOX_TOKEN)" ]; then
    echo "SANDBOX_TOKEN=$(openssl rand -hex 24 2>/dev/null || python3 -c 'import secrets; print(secrets.token_hex(24))')" >> .env
  fi
  # the app must run as the user that owns ./data (Docker Desktop on a Mac maps every file to root)
  if [ -z "$(setting APP_USER)" ]; then
    if [ "$(uname)" = Darwin ]; then echo "APP_USER=0" >> .env; else echo "APP_USER=$(id -u):$(id -g)" >> .env; fi
  fi
  docker compose up -d --build
  echo "Waiting for the app to be healthy (the first build takes a few minutes)..."
  for i in $(seq 1 90); do
    if [ "$(docker inspect -f '{{.State.Health.Status}}' prepdeck 2>/dev/null)" = healthy ] && [ "$(docker inspect -f '{{.State.Health.Status}}' prepdeck-sandbox 2>/dev/null)" = healthy ]; then
      HOST_PORT=$(setting HOST_PORT)
      echo "Probeora running -> http://localhost:${HOST_PORT:-7860}"
      echo "Logs: docker compose logs -f     Stop: ./stop.sh"
      exit 0
    fi
    sleep 2
  done
  echo "Did not become healthy in 3 minutes:"; docker compose ps; docker compose logs --tail 30; exit 1
fi

mkdir -p logs sessions resume
PORT=$(setting PORT); PORT=${PORT:-7860}

if [ -f .pid ] && kill -0 "$(cat .pid)" 2>/dev/null; then
  echo "Already running (pid $(cat .pid)) -> http://localhost:$PORT"; exit 0
fi

if [ ! -x .venv/bin/python ]; then
  echo "Creating Python env..."
  if command -v uv >/dev/null; then uv venv -q -p 3.11 .venv && uv pip install -q -p .venv/bin/python -r requirements.txt
  else python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; fi
fi

# If the active backend is local Ollama, make sure it is up and the model is pulled
if grep -qE '^LLM_URL=http://(localhost|127.0.0.1):11434' .env; then
  if ! curl -s -m 2 localhost:11434/api/tags >/dev/null; then
    echo "Starting Ollama..."; (open -a Ollama 2>/dev/null || nohup ollama serve > logs/ollama.log 2>&1 &); sleep 4
  fi
  MODEL=$(setting LLM_NAME)
  if ! ollama list | awk '{print $1}' | grep -qx "$MODEL"; then echo "Pulling $MODEL ..."; ollama pull "$MODEL"; fi
fi

ENTRY=app.py; [ "$1" = "--dev" ] && ENTRY=dev.py
nohup .venv/bin/python "$ENTRY" > logs/app.log 2>&1 &
echo $! > .pid
for i in $(seq 1 60); do
  if curl -s -o /dev/null -m 1 "http://127.0.0.1:$PORT/"; then echo "Probeora running -> http://localhost:$PORT  (logs: logs/app.log)"; exit 0; fi
  sleep 1
done
echo "Did not come up in 60s, see logs/app.log"; tail -20 logs/app.log; exit 1
