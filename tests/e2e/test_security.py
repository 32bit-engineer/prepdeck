"""Attacks against a running server: forged and expired tokens, routes without a sign-in, files that must never be served,
bad input, guessing passwords, and the headers every response should carry."""

import base64
import hashlib
import hmac
import json
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import pytest

from tests.e2e.harness import PAGE, REPO, browser, sign_in

SECRET = "e2e-shared-secret"


def b64(raw) -> str:
    raw = raw if isinstance(raw, bytes) else json.dumps(raw, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def forge(server, secret=SECRET, alg="HS256", **claims) -> str:
    now = int(time.time())
    from api import servers  # only for the instance id, which depends on where the server's data is
    home = servers.open_server(server.database).home if server.database else str(server.data.resolve())
    body = {"sub": "1", "email": "a@example.test", "iat": now, "exp": now + 600, "iss": hashlib.sha256(home.encode()).hexdigest()[:10], **claims}
    head = b64({"alg": alg, "typ": "JWT"})
    payload = b64(body)
    sig = hmac.new(secret.encode(), f"{head}.{payload}".encode(), hashlib.sha256).digest() if alg == "HS256" else b""
    return f"{head}.{payload}.{b64(sig)}"


def status(server, token, path="/auth/me"):
    return httpx.get(server.url + path, headers={"authorization": "Bearer " + token}, timeout=10).status_code


def test_the_forging_helper_makes_tokens_the_server_accepts(servers):
    assert status(servers["a"], forge(servers["a"])) == 200  # so the refusals below mean something


@pytest.mark.parametrize("name, build", [
    ("alg none", lambda s: forge(s, alg="none")),
    ("signed with another secret", lambda s: forge(s, secret="guessed")),
    ("expired", lambda s: forge(s, exp=int(time.time()) - 5)),
    ("another installation's id", lambda s: forge(s, iss="0123456789")),
    ("no installation id", lambda s: forge(s, iss=None)),
    ("changed claims, old signature", lambda s: ".".join([forge(s).split(".")[0], b64({"sub": "2", "exp": 9999999999, "iss": "x"}), forge(s).split(".")[2]])),
    ("garbage", lambda s: "not.a.jwt"),
    ("two parts", lambda s: "abc.def"),
    ("huge", lambda s: "a" * 100000),
])
def test_forged_and_broken_tokens_are_refused(servers, name, build):
    a = servers["a"]
    token = build(a)
    if name == "huge":  # the HTTP server refuses a header this size itself (an error answer, or the connection closed): either is fine, and it stays up
        try:
            assert httpx.get(a.url + "/auth/me", headers={"authorization": "Bearer " + token}, timeout=10).status_code in (400, 401, 431)
        except httpx.TransportError:
            pass
        assert status(a, forge(a)) == 200
        return
    assert status(a, token) == 401, name
    assert status(a, token, "/config") == 401, name
    assert httpx.get(a.url + "/", headers={"authorization": "Bearer " + token, **PAGE}, timeout=10).status_code == 307, name


ROUTES = ["/config", "/gradio_api/info", "/gradio_api/queue/data?session_hash=x", "/game/state", "/problem/two-sum", "/theme.css", "/gradio_api/file=/etc/hosts", "/gradio_api/file=.env", "/gradio_api/file=data/interviews.db",
          "/static/img/logo.svg", "/assets/index.js", "/gradio_api/config", "/gradio_api/run/predict", "/gradio_api/upload", "/voice/options", "/voice/speak", "/voice/transcribe"]


@pytest.mark.parametrize("path", ROUTES)
def test_nothing_is_served_to_a_stranger_who_has_not_opened_a_page(servers, path):
    r = httpx.request("POST" if path in ("/gradio_api/run/predict", "/gradio_api/upload", "/voice/speak", "/voice/transcribe") else "GET", servers["a"].url + path, headers=PAGE if path == "/" else {}, timeout=10)
    assert r.status_code in (307, 401) or (path == "/gradio_api/config" and r.status_code == 404), (path, r.status_code)  # 404: closed to everyone


def test_a_visitor_sees_the_app_but_no_files_and_no_account(servers):
    a = servers["a"]
    with httpx.Client(base_url=a.url, timeout=20) as c:
        assert c.get("/", headers=PAGE).status_code == 200 and c.get("/config").status_code == 200
        assert c.get("/auth/me").status_code == 401
        for path in ("/gradio_api/file=/etc/hosts", "/gradio_api/file=.env", "/gradio_api/file=data/interviews.db", "/plan/export.xlsx", "/voice/options"):
            assert c.get(path).status_code == 401, path
        assert c.get("/gradio_api/proxy=http://127.0.0.1/").status_code == 404  # closed to everyone
        assert c.post("/voice/speak", json={"text": "hi"}).status_code == 401
        assert c.post("/gradio_api/upload", files={"files": ("a.txt", b"x")}).status_code == 401
        fns = c.get("/config").json()
        go = next(i for i, b in enumerate(fns["dependencies"]) if any(c_["id"] == t[0] and c_["props"].get("value") == "Restore examples" for t in b["targets"] for c_ in fns["components"]))
        joined = c.post("/gradio_api/queue/join", json={"fn_index": go, "data": [None] * len(fns["dependencies"][go]["inputs"]), "session_hash": "x", "event_data": None, "trigger_id": None})
        assert joined.status_code == 200
        with c.stream("GET", "/gradio_api/queue/data?session_hash=x") as events:
            done = next(json.loads(line[5:]) for line in events.iter_lines() if "process_completed" in line)
        assert done["success"] is False and "Sign in" in done["output"]["error"]  # an event not on the list never runs


@pytest.mark.parametrize("path", ["/gradio_api/file=/etc/hosts", "/gradio_api/file=/etc/passwd", "/gradio_api/file=.env", "/gradio_api/file=../.env", "/gradio_api/file=data/interviews.db", "/gradio_api/file=%2e%2e/%2e%2e/etc/passwd",
                                  "/gradio_api/file=/private/etc/hosts", "/gradio_api/file=api/auth.py", "/gradio_api/file=app.py", "/gradio_api/file=/proc/self/environ", "/gradio_api/file=tests/e2e/harness.py"])
def test_a_signed_in_user_cannot_read_files_off_the_machine(servers, path):
    a = servers["a"]
    with browser() as c:
        sign_in(c, a, "a@example.test")
        r = c.get(a.url + path)
        body = r.text[:4000]
        assert r.status_code in (403, 404, 307, 400), (path, r.status_code, body[:200])
        assert "JWT_SECRET" not in body and "root:" not in body and "SQLite format" not in body and "localhost" not in body[:200].lower() or r.status_code != 200


def test_sensitive_files_are_not_under_a_served_folder(servers):
    a = servers["a"]
    with browser() as c:
        sign_in(c, a, "a@example.test")
        for path in ("/gradio_api/file=" + str(REPO / ".env"), "/gradio_api/file=" + str(a.data / "interviews.db"), "/gradio_api/file=" + str(a.data / "users" / "1.db"), "/gradio_api/file=" + str(REPO / "data" / "interviews.db")):
            assert c.get(a.url + path).status_code != 200, path


@pytest.mark.parametrize("body", [
    {"email": "x' OR '1'='1", "password": "whatever-long"},
    {"email": "a@example.test'; DROP TABLE users;--", "password": "whatever-long"},
    {"email": ["a@example.test"], "password": "x"},
    {"email": None, "password": None},
    {"email": "a@example.test", "password": "p" * 5000},
    {"email": "a" * 400 + "@example.test", "password": "whatever-long"},
    {},
    [],
    "text",
])
def test_odd_sign_in_input_is_answered_with_a_client_error_never_a_crash(servers, body):
    a = servers["a"]
    r = httpx.post(a.url + "/auth/login", json=body, timeout=15)
    assert 400 <= r.status_code < 500, (body, r.status_code, r.text[:200])
    assert "Traceback" not in r.text and "sqlite" not in r.text.lower()


def test_the_auth_api_only_takes_json(servers):
    a = servers["a"]
    for path in ("login", "register", "forgot", "reset", "verify", "resend"):
        assert httpx.post(a.url + f"/auth/{path}", data={"email": "a@example.test", "password": "Correct-horse-9"}, timeout=10).status_code == 415  # a cross-site HTML form cannot send JSON
    assert httpx.get(a.url + "/auth/login").status_code == 405


def test_an_unknown_account_and_a_wrong_password_look_the_same(servers):
    a = servers["a"]
    known = httpx.post(a.url + "/auth/login", json={"email": "a@example.test", "password": "wrong-password-1"})
    unknown = httpx.post(a.url + "/auth/login", json={"email": "nobody@example.test", "password": "wrong-password-1"})
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())


def test_guessing_passwords_is_stopped(servers):
    b = servers["b"]  # an account of its own, so the lock-out does not reach the tests that sign in as b@
    codes = [httpx.post(b.url + "/auth/login", json={"email": "victim@example.test", "password": f"wrong-password-{i}"}, timeout=15).status_code for i in range(11)]
    assert codes[:8] == [401] * 8 and 429 in codes[8:]
    assert httpx.post(b.url + "/auth/login", json={"email": "victim@example.test", "password": "Correct-horse-9"}, timeout=15).status_code == 429  # even the right one waits
    assert httpx.post(b.url + "/auth/login", json={"email": "b@example.test", "password": "Correct-horse-9"}, timeout=15).status_code == 200  # other accounts are not affected


def test_security_headers_are_on_every_kind_of_response(servers):
    a = servers["a"]
    with browser() as c:
        responses = [c.get(a.url + "/login"), c.get(a.url + "/", headers=PAGE), c.get(a.url + "/nope"), c.post(a.url + "/auth/login", json={})]
        sign_in(c, a, "a@example.test")
        responses += [c.get(a.url + "/", headers=PAGE), c.get(a.url + "/auth/me"), c.get(a.url + "/config")]
        for r in responses:
            assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "SAMEORIGIN", r.url
            assert r.headers["referrer-policy"] == "same-origin" and "camera=()" in r.headers["permissions-policy"], r.url
            csp = r.headers["content-security-policy"]
            assert "object-src 'none'" in csp and "frame-ancestors 'self'" in csp and "base-uri 'self'" in csp, r.url
            assert "img-src 'self' data: blob: https://raw" in csp, r.url  # a picture in a text a model wrote cannot call home
        for r in (responses[0], responses[3], responses[5]):
            assert "no-store" in r.headers["cache-control"], r.url  # the sign-in page and auth answers are never cached


def test_tokens_are_not_readable_by_page_scripts_or_sent_across_sites(servers):
    a = servers["a"]
    r = httpx.post(a.url + "/auth/login", json={"email": "a@example.test", "password": "Correct-horse-9"})
    for header in (h for h in r.headers.get_list("set-cookie") if h.startswith(("li_access_", "li_refresh_"))):
        assert "HttpOnly" in header and "SameSite=lax" in header


def test_the_login_page_only_redirects_to_this_site():
    html = (REPO / "ui/assets/login.html").read_text()
    snippet = re.search(r"const next = \(\(\) => \{.*?\n  \}\)\(\);", html, re.S).group(0)
    script = ("const location = {origin: 'http://localhost:7860', search: '', hash: ''}; const sessionStorage = {getItem: () => ''};\n" + snippet +
              "\nconsole.log(next);")
    cases = {"/": "/", "/?resume=5#interview": "/?resume=5#interview", "/\\evil.example": "/", "//evil.example": "/", "https://evil.example/x": "/", "http://localhost:7860.evil.example/": "/",
             "javascript:alert(1)": "/", "/%5Cevil.example": "/%5Cevil.example", "\\\\evil.example": "/", "/\t/evil.example": "/", " //evil.example": "/", "data:text/html,x": "/",
             "/.//evil.example": "/", "http://localhost:7860//evil.example": "/", "/?profile=a#profile": "/?profile=a#profile"}
    for given, want in cases.items():
        out = subprocess.run(["node", "-e", script.replace("search: ''", f"search: {json.dumps('?next=' + __import__('urllib.parse').parse.quote(given, safe=''))}")], capture_output=True, text=True, timeout=20)
        assert out.stdout.strip() == want, (given, out.stdout, out.stderr)


def test_oversized_and_malformed_requests_are_refused_without_a_crash(servers):
    a = servers["a"]
    with browser() as c:
        assert c.post(a.url + "/auth/login", content=b"x" * (3 * 1024 * 1024), headers={"content-type": "application/json"}).status_code == 413  # before anyone has signed in
        sign_in(c, a, "a@example.test")
        assert c.post(a.url + "/lists", json={"ref": "bank:two-sum", "name": "x" * (3 * 1024 * 1024)}).status_code == 413
        assert c.post(a.url + "/lists", json={"ref": "bank:two-sum", "list_id": 10**30, "on": True}).status_code == 400
        assert c.get(a.url + "/lists", params={"ref": "problem:99999999999999999999"}).status_code == 400
        assert c.get(a.url + "/problem/99999999999999999999", headers=PAGE).status_code < 500
        assert c.get(a.url + "/roadmap/sim/sliding-window", params={"s": "a" * 20000, "k": "3"}).status_code in (200, 400)
        assert c.get(a.url + "/auth/me").status_code == 200  # still up and still signed in


def test_a_link_in_a_file_field_is_never_fetched_by_the_server(servers):
    """Gradio 4 downloads a URL found in a file field before any check of ours: a visitor could reach internal addresses through it."""
    hits = []

    class Internal(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Internal)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with httpx.Client(base_url=servers["d"].url, timeout=20) as c:
            c.get("/", headers=PAGE)
            config = c.get("/config").json()
            chat = next(x["id"] for x in config["components"] if x["type"] == "chatbot")
            tried = 0
            for i, event in enumerate(config["dependencies"]):
                if chat in event["inputs"]:
                    link = {"path": f"http://127.0.0.1:{httpd.server_port}/{i}", "meta": {"_type": "gradio.FileData"}}
                    data = [[[{"file": link, "alt_text": None}, None]] if x == chat else None for x in event["inputs"]]
                    session = f"link{i}"
                    joined = c.post("/gradio_api/queue/join", json={"fn_index": event.get("id", i), "data": data, "session_hash": session, "event_data": None, "trigger_id": None})
                    if joined.status_code == 200:
                        tried += 1
                        with c.stream("GET", "/gradio_api/queue/data", params={"session_hash": session}) as stream:
                            next((line for line in stream.iter_lines() if "process_completed" in line), None)
            assert tried and not hits
    finally:
        httpd.shutdown()
