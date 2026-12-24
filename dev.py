"""Hot reload: run app.py and restart it when source files or .env change."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parent


def snapshot():
    files = [root / "app.py", root / ".env"]
    for d in ("api", "ui", "utils", "resources"):
        files += [f for f in (root / d).rglob("*") if f.suffix in {".py", ".css", ".js", ".html"}]
    return {f: f.stat().st_mtime for f in files if f.exists()}


def start():
    return subprocess.Popen([sys.executable, str(root / "app.py")], cwd=root, env={**os.environ, "DEV": "1"})


signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # so stop.sh reaches the finally below
seen, app = snapshot(), start()
try:
    while True:
        time.sleep(1)
        now = snapshot()
        if now != seen:
            seen = now
            print("change detected, restarting", flush=True)
            app.terminate()
            app.wait()
            app = start()
finally:
    app.terminate()
    app.wait()
