#!/usr/bin/env bash
# Start Prepdeck (native). Usage: ./start.sh [--dev]   (--dev = hot reload)
set -e
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env
mkdir -p logs sessions resume
PORT=$(grep -E '^PORT=' .env | cut -d= -f2 | awk '{print $1}'); PORT=${PORT:-7860}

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
  MODEL=$(grep -E '^LLM_NAME=' .env | cut -d= -f2 | awk '{print $1}')
  if ! ollama list | awk '{print $1}' | grep -qx "$MODEL"; then echo "Pulling $MODEL ..."; ollama pull "$MODEL"; fi
fi

ENTRY=app.py; [ "$1" = "--dev" ] && ENTRY=dev.py
nohup .venv/bin/python "$ENTRY" > logs/app.log 2>&1 &
echo $! > .pid
for i in $(seq 1 60); do
  if curl -s -o /dev/null -m 1 "http://127.0.0.1:$PORT/"; then echo "Prepdeck running -> http://localhost:$PORT  (logs: logs/app.log)"; exit 0; fi
  sleep 1
done
echo "Did not come up in 60s, see logs/app.log"; tail -20 logs/app.log; exit 1
