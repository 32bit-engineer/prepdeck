"""Runs code written by strangers for the app, and nothing else.

It is meant to be the only program in a locked-down container (see docker-compose.yml): no network, no secrets, no databases, a read-only
filesystem, and limits on memory, processes and CPU. This file adds what a container cannot: each run gets its own folder and its own
user id, so one run cannot read another's files while both are alive, and a run cannot touch this server. The app sends the command and
the folder's files, and gets back the output and whatever files the command created or changed (the compiler's output, for the next step).

Standard library only, so the container needs nothing beyond the app's own image."""

import base64
import hashlib
import hmac
import itertools
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = os.environ.get("SANDBOX_TOKEN", "")
WORK = os.environ.get("SANDBOX_WORK", "/work")
UID_BASE = int(os.environ.get("SANDBOX_UID_BASE", "0"))  # first user id for runs; 0 = stay the current user (tests, local use)
UID_SPAN = 5000
MAX_BODY = 8_000_000
MAX_FILES = 300
MAX_BACK = 8_000_000  # bytes of files returned per run
MAX_SECONDS = 60
MAX_OUTPUT = 40_000
TMP = os.environ.get("SANDBOX_TMP", "/tmp")  # shared by every run, so what a run leaves in it is removed afterwards
LIMITS = "ulimit -c 0; ulimit -f 100000; ulimit -n 1024"  # no core files, no file over ~50 MB, bounded open files
KILL_FIRST = "{ echo 1000 > /proc/self/oom_score_adj; } 2>/dev/null"  # out of memory: the kernel ends the run, not this server or a run beside it
PROCESS_LIMIT = "ulimit -u 128"  # per user id, so one run's fork bomb cannot use up the container's process table; each run has its own id

slots = threading.BoundedSemaphore(max(1, int(os.environ.get("SANDBOX_MAX_PARALLEL", "2"))))
queue_wait = float(os.environ.get("SANDBOX_QUEUE_WAIT", "20"))
uids = itertools.count()


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def safe(base: Path, rel: str) -> Path:
    """A path under base for a name the app sent, or Refused: no absolute names, no .., nothing empty."""
    parts = Path(rel).parts
    if not rel or Path(rel).is_absolute() or ".." in parts or "\x00" in rel:
        raise Refused(400, f"bad file name: {rel[:80]!r}")
    return base.joinpath(*parts)


def drain(pipe, kept: bytearray) -> None:
    """Keep the first MAX_OUTPUT bytes a run prints and throw the rest away, so endless output fills neither the disk nor the memory."""
    with pipe:
        while data := pipe.read1(65536):
            kept += data[:MAX_OUTPUT - len(kept)]


def kill_user(uid: int) -> None:
    """Everything still running as this run's user, however it escaped the process group (setsid, a double fork). A fork bomb keeps
    making new ones while this scans, so it goes round again until a scan finds nothing."""
    for _ in range(100):
        found = False
        for entry in os.listdir("/proc"):
            if entry.isdigit():
                try:
                    if os.stat(f"/proc/{entry}").st_uid == uid:
                        os.kill(int(entry), signal.SIGKILL)
                        found = True
                except OSError:
                    pass
        if not found:
            return
        time.sleep(0.02)
    print(f"user {uid} still has processes after 100 rounds of kills", file=sys.stderr, flush=True)


def clean_tmp(uid: int) -> None:
    """The temp directory is shared by every run: remove what this run's user left in it, or one run could fill it for all the others."""
    for name in os.listdir(TMP):
        path = os.path.join(TMP, name)
        try:
            if os.lstat(path).st_uid == uid:
                shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.unlink(path)
        except OSError:
            pass


def collect(base: Path, sent: dict) -> dict:
    """Regular files that are new or changed since the app sent them. Links and other special files are skipped: this server can read what the code cannot."""
    out, total = {}, 0
    for root, dirs, names in os.walk(base, followlinks=False):
        for name in names:
            path = Path(root, name)
            st = path.lstat()
            rel = str(path.relative_to(base))
            if not (os.path.isfile(path) and not path.is_symlink()) or st.st_size > MAX_BACK:
                continue
            data = path.read_bytes()
            if sent.get(rel) == hashlib.sha256(data).hexdigest():
                continue
            total += len(data)
            if total > MAX_BACK or len(out) >= MAX_FILES:
                return out
            out[rel] = {"data": base64.b64encode(data).decode(), "exec": bool(st.st_mode & 0o100)}
    return out


def run(job: dict) -> dict:
    cmd, timeout, files = job.get("cmd"), job.get("timeout"), job.get("files", {})
    if not (isinstance(cmd, list) and cmd and all(isinstance(c, str) for c in cmd)) or not isinstance(files, dict) or len(files) > MAX_FILES:
        raise Refused(400, "bad request")
    timeout = max(1, min(float(timeout or 10), MAX_SECONDS))
    switch = UID_BASE > 0
    uid = UID_BASE + next(uids) % UID_SPAN if switch else None
    base = Path(tempfile.mkdtemp(prefix="run-", dir=WORK))
    sent = {}
    try:
        os.chmod(base, 0o700)
        for rel, f in files.items():
            if not isinstance(f, dict):
                raise Refused(400, "bad file")
            data = base64.b64decode(f.get("data", ""), validate=True)
            path = safe(base, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(0o755 if f.get("exec") else 0o644)
            sent[str(path.relative_to(base))] = hashlib.sha256(data).hexdigest()
        if switch:
            for root, dirs, names in os.walk(base):
                for n in [root, *(os.path.join(root, x) for x in dirs + names)]:
                    os.chown(n, uid, uid)
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(base), "TMPDIR": str(base), "LANG": "C.UTF-8"}  # nothing from the caller or from this server's own environment
        kwargs = {"user": uid, "group": uid, "extra_groups": []} if switch else {}
        proc = subprocess.Popen(
            ["/bin/bash", "-c", f'{LIMITS}; {KILL_FIRST}{"; " + PROCESS_LIMIT if switch else ""}; exec "$@"', "bash", *cmd],  # bash: the image's sh (dash) has no ulimit -u
            cwd=base, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True, **kwargs,
        )
        kept = bytearray()
        reader = threading.Thread(target=drain, args=(proc.stdout, kept), daemon=True)
        reader.start()
        note = ""
        try:
            status = proc.wait(timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            status, note = -1, f"\nStopped after {int(timeout)}s. Infinite loop?"
        if switch:
            kill_user(uid)
        reader.join(2)  # the pipe closes with the last process of the run; without its own user id, a detached one can hold it open
        text = bytes(kept).decode(errors="replace")
        return {"status": status, "output": text + note, "files": collect(base, sent)}
    finally:
        if switch:
            kill_user(uid)  # also when the run failed half way, or the request was refused after the code started
            clean_tmp(uid)
        shutil.rmtree(base, ignore_errors=True)


class Handler(BaseHTTPRequestHandler):
    timeout = 30  # a client that stops sending must not hold a thread
    server_version = "sandbox"

    def log_message(self, *args):
        pass

    def reply(self, status: int, body: dict):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def authorised(self) -> bool:
        return bool(TOKEN) and hmac.compare_digest(self.headers.get("X-Sandbox-Token", ""), TOKEN)

    def do_GET(self):
        self.reply(200, {"ok": True}) if self.path == "/health" else self.reply(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/run":
            return self.reply(404, {"error": "not found"})
        if not self.authorised():
            return self.reply(401, {"error": "unauthorised"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                raise Refused(413, "request too large")
            job = json.loads(self.rfile.read(length))
            if not isinstance(job, dict):
                raise Refused(400, "bad request")
            if not slots.acquire(timeout=queue_wait):
                raise Refused(503, "The code runner is busy. Try again in a moment.")
            try:
                result = run(job)
            finally:
                slots.release()
            self.reply(200, result)
        except Refused as e:
            self.reply(e.status, {"error": e.message})
        except (ValueError, TypeError, KeyError):  # bad JSON or base64
            self.reply(400, {"error": "bad request"})
        except OSError as e:
            print(f"run failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)  # for the container log; the caller only learns that it failed
            self.reply(500, {"error": f"could not run: {type(e).__name__}"})


class UnixServer(ThreadingHTTPServer):
    """Listens on a socket file instead of a port, so the container can have no network. Any user may connect; the token decides."""
    address_family = socket.AF_UNIX

    def server_bind(self):
        Path(self.server_address).unlink(missing_ok=True)  # left by the previous start
        self.socket.bind(self.server_address)
        os.chmod(self.server_address, 0o666)
        self.server_name, self.server_port = "sandbox", 0


def serve(port: int = 9000) -> None:
    if not TOKEN:
        raise SystemExit("SANDBOX_TOKEN is not set: refusing to run code for anyone who asks.")
    path = os.environ.get("SANDBOX_SOCKET")
    (UnixServer(path, Handler) if path else ThreadingHTTPServer(("0.0.0.0", port), Handler)).serve_forever()


if __name__ == "__main__":
    serve(int(os.environ.get("SANDBOX_PORT", "9000")))
