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


# ---- replies that stop early ------------------------------------------------

class Ends(BaseHTTPRequestHandler):
    """Streams "This is an" and then ends the way the path says: /cut just stops, any other name is sent as the finish reason."""

    def log_message(self, *a):
        pass

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["content-length"])))
        how = self.path.split("/")[1]
        reason = None if how == "cut" else how
        self.send_response(200)
        self.send_header("content-type", "text/event-stream" if asked.get("stream") else "application/json")
        self.end_headers()
        if not asked.get("stream"):
            self.wfile.write(json.dumps({"choices": [{"index": 0, "message": {"role": "assistant", "content": "This is an"}, "finish_reason": reason}]}).encode())
            return
        for choice in [{"delta": {"content": "This is an"}, "finish_reason": None}, *([{"delta": {}, "finish_reason": reason}] if reason else [])]:
            self.wfile.write(f"data: {json.dumps({'choices': [{'index': 0, **choice}]})}\n\n".encode())


@pytest.fixture
def ends():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Ends)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def ask(m, stream=True):
    """(the text that came, the error or "")"""
    got = []
    try:
        for piece in m.get_text([{"role": "user", "content": "hi"}], stream=stream):
            got.append(piece)
    except APIError as e:
        return "".join(got), str(e)
    return "".join(got), ""


@pytest.mark.parametrize("how, stream", [("cut", True), ("content_filter", True), ("content_filter", False), ("error", True), ("insufficient_system_resource", True)])
def test_a_reply_that_stops_early_is_an_error_and_not_a_short_answer(ends, monkeypatch, how, stream):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    text, error = ask(manager(f"{ends}/{how}", monkeypatch), stream)
    assert "broke off" in error and text == ("This is an" if stream else "")


@pytest.mark.parametrize("how", ["stop", "length", "tool_calls", "eos"])
def test_a_reply_that_ends_by_itself_or_at_its_limit_is_kept(ends, monkeypatch, caplog, how):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    m = manager(f"{ends}/{how}", monkeypatch)
    assert ask(m) == ask(m, stream=False) == ("This is an", "")
    assert ("length limit" in caplog.text) == (how == "length")  # not an error: a retry would run into the same limit


def test_a_server_that_never_says_how_a_reply_ended_still_works(ends, monkeypatch):
    m = manager(f"{ends}/cut", monkeypatch)
    assert m.provider == "openai_compat" and ask(m) == ask(m) == ("This is an", "")
    m.client = manager(f"{ends}/stop", monkeypatch).client
    assert ask(m) == ("This is an", "")
    m.client = manager(f"{ends}/cut", monkeypatch).client  # it did say so once, so now its silence means something
    assert "broke off" in ask(m)[1]


def test_a_claude_reply_without_a_stop_reason_is_an_error_too(monkeypatch):
    from tests.test_agent import HISTORY, TOOLS, Stream, anthropic_client, llm_for
    from api import agent

    m = llm_for("anthropic", SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: Stream(["This is an"], [], None))))
    m.llm_type = "ANTHROPIC_API"
    assert ask(m)[0] == "This is an" and "broke off" in ask(m)[1]
    with pytest.raises(APIError, match="broke off"):
        list(agent.chat(llm_for("anthropic", anthropic_client([(["This is an"], [], None)])[0]), HISTORY, TOOLS))


def test_what_was_shown_of_a_broken_reply_is_marked_as_unfinished():
    from ui import coding

    def talk(*pieces):
        def chat(history, code=None):
            yield from pieces
            raise APIError("The model's answer broke off. Try again.")
        llm = SimpleNamespace(update_chat_history=lambda code, previous, h, display: [*h, {"role": "user", "content": "q"}], chat=chat)
        seen, history, display = [], [{"role": "system", "content": "s"}], [["q", None]]
        try:
            for history, display, _ in coding.send_request("", "", history, display, llm):
                seen.append(display[-1][1])
        except APIError as e:
            return history[-1]["content"], display[-1][1], str(e)
        return history[-1]["content"], display[-1][1], ""

    stored, shown, error = talk("This is ", "an")
    assert stored == "This is an" + coding.BROKEN and shown == coding.BROKEN.strip() and "broke off" in error  # stored too: a reload must not make it look whole
    stored, shown, error = talk("What is the complexity?\n#NOTES# No app")
    assert shown.strip() == "What is the complexity?" and error == "" and coding.BROKEN not in stored  # only the hidden notes were cut
    stored, shown, _ = talk("Look at this:\n```java\nint a =")
    assert stored.endswith("int a =\n```" + coding.BROKEN) and shown == coding.BROKEN.strip()  # not inside the code
    assert "broke off" in talk()[2]  # nothing was said: the caller drops the empty answer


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
