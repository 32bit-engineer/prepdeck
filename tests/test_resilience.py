"""A slow or stuck model must fail fast with a clear message, and never hold a worker thread or block other requests."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

import api.llm as L
from utils.errors import APIError


class Slow(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length", 0)))
        if self.path.endswith("/silent/chat/completions"):  # accepts the request and never answers
            time.sleep(8)
            return
        self.send_response(200)  # answers, but a word at a time for ever
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        try:
            for i in range(200):
                chunk = {"choices": [{"index": 0, "delta": {"content": f"w{i} "}}]}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                self.wfile.flush()
                time.sleep(0.2)
        except OSError:
            pass


@pytest.fixture
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def manager(url, monkeypatch, **limits):
    monkeypatch.setenv("SKIP_LLM_TEST", "1")
    for k, v in limits.items():
        monkeypatch.setattr(L, k, v)
    cfg = SimpleNamespace(llm=SimpleNamespace(type="OPENAI_API", url=url, key="x", name="m"))
    return L.LLMManager(cfg, {})


def test_a_model_that_never_answers_times_out(server, monkeypatch):
    m = manager(server + "/silent", monkeypatch, LLM_READ_TIMEOUT=0.5, LLM_WHOLE_REPLY_TIMEOUT=0.5, LLM_RETRIES=0)
    started = time.monotonic()
    with pytest.raises(APIError, match="did not answer in time"):
        list(m.get_text([{"role": "user", "content": "hi"}], stream=False))
    assert time.monotonic() - started < 4


def test_a_model_that_trickles_forever_is_cut_off(server, monkeypatch):
    m = manager(server, monkeypatch, LLM_MAX_SECONDS=1.0)
    started, got = time.monotonic(), []
    with pytest.raises(APIError, match="did not answer in time"):
        for piece in m.get_text([{"role": "user", "content": "hi"}], stream=True):
            got.append(piece)
    assert got and time.monotonic() - started < 5


def test_when_every_slot_is_taken_a_request_waits_a_moment_then_says_so(server, monkeypatch):
    slots = threading.BoundedSemaphore(1)
    m = manager(server, monkeypatch, LLM_SLOTS=slots, LLM_QUEUE_WAIT=0.3)
    slots.acquire()
    started = time.monotonic()
    with pytest.raises(APIError, match="busy"):
        list(m.get_text([{"role": "user", "content": "hi"}], stream=False))
    assert time.monotonic() - started < 2
    slots.release()


def test_an_abandoned_stream_gives_its_slot_back(server, monkeypatch):
    slots = threading.BoundedSemaphore(1)
    m = manager(server, monkeypatch, LLM_SLOTS=slots, LLM_QUEUE_WAIT=0.3)
    gen = m.get_text([{"role": "user", "content": "hi"}], stream=True)
    next(gen)
    gen.close()  # what happens when the browser goes away mid-answer
    assert slots.acquire(blocking=False)
    slots.release()


def test_the_tool_using_interviewer_obeys_the_same_limits(server, monkeypatch):
    from api import agent

    slots = threading.BoundedSemaphore(1)
    m = manager(server, monkeypatch, LLM_SLOTS=slots, LLM_QUEUE_WAIT=0.3)
    slots.acquire()  # every slot is taken
    with pytest.raises(APIError, match="busy"):
        list(agent.chat(m, [{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}], {"ping": ("d", {}, lambda: "pong")}))
    slots.release()


# ---- request size ----------------------------------------------------------

def sized_app():
    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    from ui.account import BodyLimit

    async def echo(request):
        return JSONResponse({"bytes": len(await request.body())})

    return Starlette(routes=[Route("/echo", echo, methods=["POST"]), Route("/upload", echo, methods=["POST"])], middleware=[Middleware(BodyLimit)])


def test_a_huge_body_is_refused_before_it_is_read(monkeypatch):
    from starlette.testclient import TestClient

    from ui.account import BodyLimit

    monkeypatch.setattr(BodyLimit, "SMALL", 1000)
    monkeypatch.setattr(BodyLimit, "UPLOAD", 5000)
    c = TestClient(sized_app())
    assert c.post("/echo", content=b"x" * 900).json() == {"bytes": 900}
    assert c.post("/echo", content=b"x" * 1500).status_code == 413
    assert c.post("/upload", content=b"x" * 4000).status_code == 200  # uploads get more room
    assert c.post("/upload", content=b"x" * 6000).status_code == 413


def test_a_body_that_does_not_declare_its_size_is_counted_as_it_arrives(monkeypatch):
    from starlette.testclient import TestClient

    from ui.account import BodyLimit

    monkeypatch.setattr(BodyLimit, "SMALL", 1000)
    c = TestClient(sized_app())
    assert c.post("/echo", content=(b"x" * 400 for _ in range(10))).status_code == 413  # chunked: no Content-Length to check up front
    assert c.post("/echo", headers={"content-length": "abc"}, content=b"x").status_code == 413  # a lying header is not trusted either


def test_ids_from_a_url_never_crash_the_database_layer():
    from api import db

    for junk in ("99999999999999999999", "-1", "0", "1e3", "", None, "../etc", "1 OR 1=1", 2**70):
        assert db.get_problem(junk) is None
        assert db.get_attempt(junk) is None


def test_failed_login_tracking_cannot_grow_without_limit(monkeypatch):
    from api import auth

    monkeypatch.setattr(auth, "MAX_TRACKED", 50)
    auth._fails.clear()
    for i in range(500):
        auth.failed(f"bot{i}@example.test")
    assert len(auth._fails) <= 50
    auth.failed("real@example.test")
    for _ in range(8):
        auth.failed("victim@example.test")
    with pytest.raises(auth.AuthError):  # tracking still locks the account that is really under attack
        auth.throttle("victim@example.test")
    auth._fails.clear()
