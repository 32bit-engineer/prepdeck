"""Real servers for the end-to-end tests: the app started as a subprocess on its own port, with its own data folder and a settings file
that is not the developer's .env, so nothing here can read or touch real data."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[2]
PASSWORD = "Correct-horse-9"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, tmp: Path, name: str, access: int = 600, refresh: int = 86400, secret: str = "e2e-shared-secret"):
        self.name, self.access, self.refresh, self.secret = name, access, refresh, secret
        self.data = tmp / name
        self.data.mkdir(parents=True, exist_ok=True)
        (tmp / "empty.env").write_text("")
        self.env_file = tmp / "empty.env"
        self.log = self.data / "server.log"
        self.port, self.proc = free_port(), None
        self.database = os.getenv("TEST_DATABASE_URL", "").replace("{worker}", name)  # as in tests/conftest.py, but one for each server: prepdeck_a, _b, _c, _d

    @property
    def url(self) -> str:
        return f"http://localhost:{self.port}"  # "localhost" on purpose: every server shares one cookie host, as in a browser

    def env(self) -> dict:
        env = {"PATH": os.environ["PATH"], "HOME": str(self.data), "ENV_FILE": str(self.env_file), "DATA_DIR": str(self.data), "PORT": str(self.port),
               "ACCESS_TTL_SECONDS": str(self.access), "REFRESH_TTL_SECONDS": str(self.refresh), "SKIP_LLM_TEST": "1", "BANK_AUTO_DOWNLOAD": "0",
               "GRADIO_ANALYTICS_ENABLED": "False", "BANK_DB": str(self.data / "bank.db"), "PYTHONDONTWRITEBYTECODE": "1", "DATABASE_URL": self.database,
               "MPLCONFIGDIR": os.path.expanduser("~/.matplotlib")}  # Gradio loads matplotlib at the first event, which searches a Mac's fonts for 17 s when their list is not there
        if self.secret:
            env["JWT_SECRET"] = self.secret
        return env

    def add_user(self, email: str) -> None:
        code = ("import time\nfrom api import db, auth\n"
                f"db.execute('INSERT INTO users (email, pw_hash, verified, created) VALUES (?,?,1,?) ON CONFLICT DO NOTHING', {email!r}, auth.hash_password({PASSWORD!r}), time.time(), shared=True)\n"
                "auth.start_space(db.query('SELECT id FROM users WHERE email = ?', " + repr(email) + ", shared=True)[0]['id'], inherit=False)")
        subprocess.run([sys.executable, "-c", code], cwd=REPO, env=self.env(), check=True, capture_output=True)

    def start(self) -> "Server":
        self.proc = subprocess.Popen([sys.executable, "app.py"], cwd=REPO, env=self.env(), stdout=open(self.log, "ab"), stderr=subprocess.STDOUT)
        return self

    def wait(self, timeout: float = 90) -> "Server":
        end = time.time() + timeout
        while time.time() < end:
            if self.proc.poll() is not None:
                raise RuntimeError(f"{self.name} exited:\n{self.log.read_text()[-2000:]}")
            try:
                if httpx.get(self.url + "/login", timeout=1).status_code == 200:
                    return self
            except httpx.HTTPError:
                time.sleep(0.3)
        raise RuntimeError(f"{self.name} did not start:\n{self.log.read_text()[-2000:]}")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def restart(self, **changes) -> "Server":
        self.stop()
        for key, value in changes.items():
            setattr(self, key, value)
        return self.start().wait()


def browser(cookies=None) -> httpx.Client:
    """A client that behaves like a browser tab: one cookie jar, no automatic redirects."""
    return httpx.Client(cookies=cookies if cookies is not None else httpx.Cookies(), follow_redirects=False, timeout=15)


def sign_in(client: httpx.Client, server: Server, email: str) -> dict:
    r = client.post(server.url + "/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


PAGE = {"accept": "text/html"}
