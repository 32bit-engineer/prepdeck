"""Voice calls: which services are used, whose key pays, what reaches the page, and how speech lands in the graded conversation."""
import json

import pytest

from api import db, keys, relay, users, voice
from api.llm import CODE_MARK, NOTES_MARK
from utils.errors import APIError


class Reply:
    def __init__(self, status=200, body=None, content=b"mp3", kind="audio/mpeg"):
        self.status_code, self._body, self.content, self.headers = status, body or {}, content, {"content-type": kind}

    def json(self):
        return self._body


@pytest.fixture
def net(monkeypatch):
    calls = []

    def post(url, headers=None, **kw):
        calls.append((url, headers, kw))
        return net.reply

    net.reply = Reply()
    chosen = {}
    monkeypatch.setattr(voice.requests, "post", post)
    monkeypatch.setattr(voice.requests, "get", lambda url, **kw: Reply(500))  # the provider does not say which models the key may use
    monkeypatch.setattr(db, "get_setting", lambda key, default, shared=False: chosen.get(key, default))
    monkeypatch.setattr(db, "set_setting", lambda key, value, shared=False: chosen.update({key: value}))
    voice._models.clear(), voice._refused.clear()
    for name in ("GEMINI_API_KEY", "XAI_API_KEY", "GROQ_API_KEY", "LIVE_URL", "STT_TYPE", "STT_URL", "STT_NAME", "STT_KEY", "TTS_TYPE", "TTS_URL", "TTS_NAME", "TTS_KEY", "VOICE_OPENAI_URL", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SELF_HOST", "true")
    monkeypatch.setattr(users, "is_guest", lambda: False)
    net.calls = calls
    return net


def by(half):
    return voice.pick(half)[0]


def test_without_a_key_only_the_browser_can_be_used(net):
    out = voice.options()
    assert (out["listen"]["provider"], out["speak"]["provider"]) == ("browser", "browser") and "API key" in out["live"]["no"]
    with pytest.raises(APIError, match="API key"):
        voice.live_session([{"role": "system", "content": "s"}], "", "interview", "v=0")


def test_a_local_speech_server_comes_before_the_key(net, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    for half in ("STT", "TTS"):
        monkeypatch.setenv(f"{half}_TYPE", "OPENAI_API"), monkeypatch.setenv(f"{half}_URL", "http://127.0.0.1:9/v1"), monkeypatch.setenv(f"{half}_NAME", "m"), monkeypatch.setenv(f"{half}_KEY", "local")
    assert (by("listen"), by("speak")) == ("server", "server")
    net.reply = Reply(body={"text": " hi "})
    assert voice.transcribe(b"x", "audio/webm") == "hi"
    url, headers, _ = net.calls[0]
    assert url.startswith("http://127.0.0.1:9/") and "sk-secret" not in str(headers)  # the key never goes to another server


def test_on_a_public_site_only_the_users_own_key_is_used(net, monkeypatch):
    monkeypatch.setenv("SELF_HOST", "false")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-owner")
    monkeypatch.setenv("STT_TYPE", "OPENAI_API"), monkeypatch.setenv("STT_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(voice.models, "assigned", lambda type_: "env:default")
    monkeypatch.setattr(keys, "get", lambda uid, provider: "sk-mine" if (uid, provider) == (7, "openai") else "")
    token = users.current.set(7)
    try:
        assert voice.key_for("openai") == "sk-mine" and by("listen") == "openai"
        users.current.set(8)
        assert voice.key_for("openai") == "" and by("listen") == "browser"
    finally:
        users.current.reset(token)


def test_a_guest_never_gets_a_key(net, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    monkeypatch.setattr(users, "is_guest", lambda: True)
    assert voice.key_for("openai") == "" and voice.options()["live"]["no"]


def test_a_key_that_may_not_use_speech_is_noticed_and_passed_over(net, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    monkeypatch.setattr(voice.requests, "get", lambda url, **kw: Reply(body={"data": [{"id": "gpt-6.1-terra"}]}))
    assert by("listen") == "browser" and "may not use" in voice.options()["live"]["no"]
    monkeypatch.setenv("GEMINI_API_KEY", "g")  # another provider that works is used instead
    assert (by("listen"), by("live")) == ("gemini", "gemini")


@pytest.mark.parametrize("provider,env,heard", [
    ("gemini", "GEMINI_API_KEY", {"steps": [{"type": "model_output", "content": [{"type": "text", "text": "hi"}]}]}), ("xai", "XAI_API_KEY", {"text": "hi"}), ("groq", "GROQ_API_KEY", {"text": "hi"})])
def test_each_provider_is_asked_its_own_way_with_its_own_key(net, monkeypatch, provider, env, heard):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-other"), monkeypatch.setenv(env, "the-key")
    voice.choose("listen", provider, ""), voice.choose("speak", provider, "")
    net.reply = Reply(body=heard)
    assert voice.transcribe(b"x", "audio/webm") == "hi"
    net.reply = Reply(body={"steps": [{"type": "model_output", "content": [{"type": "audio", "data": "bXAz"}]}]}, kind="audio/wav")
    assert voice.speak("hello") == (b"mp3", "audio/wav")
    assert all("the-key" in str(h) and "sk-other" not in str(h) for _, h, _ in net.calls)


@pytest.mark.parametrize("half,provider,model", [("live", "groq", ""), ("live", "browser", ""), ("listen", "nobody", ""), ("think", "openai", ""), ("speak", "openai", "a b\nc")])
def test_only_known_voices_can_be_chosen(net, half, provider, model):
    with pytest.raises(APIError):
        voice.choose(half, provider, model)


@pytest.mark.parametrize("provider,env", [("gemini", "GEMINI_API_KEY"), ("xai", "XAI_API_KEY")])
def test_a_relayed_call_gives_the_page_a_ticket_and_nothing_else(net, monkeypatch, provider, env):
    monkeypatch.setenv(env, "the-key")
    voice.choose("live", provider, "")
    out = voice.live_session([{"role": "system", "content": "PROBLEM: two sum"}, {"role": "user", "content": "a map"}], "class B {}", "interview", "")
    t = relay._tickets.pop(out["ticket"])
    assert list(out) == ["ticket"] and t["key"] == "the-key" and "Candidate: a map" in t["rules"]
    talk = (relay.Gemini if provider == "gemini" else relay.Realtime)(t)
    assert "PROBLEM: two sum" in json.dumps(talk.setup()) and talk.url.startswith("wss://")


def test_the_relay_turns_both_protocols_into_one():
    t = {"provider": "xai", "url": "https://x/v1", "key": "k", "model": "m", "rules": "", "greet": "hi"}
    x, g = relay.Realtime(t), relay.Gemini({**t, "provider": "gemini"})
    assert x.read({"type": "response.output_audio.delta", "delta": "bXAz"}) == g.read({"serverContent": {"modelTurn": {"parts": [{"inlineData": {"data": "bXAz"}}]}}}) == [b"mp3"]
    assert x.read({"type": "input_audio_buffer.speech_started"}) == g.read({"serverContent": {"interrupted": True}}) == [{"t": "stop"}]
    assert x.read({"type": "response.function_call_arguments.done", "call_id": "1"}) == g.read({"toolCall": {"functionCalls": [{"id": "1"}]}}) == [{"t": "review", "id": "1"}]
    assert x.read({"type": "anything new"}) == g.read({}) == []


def test_nobody_joins_the_relay_without_a_fresh_ticket():
    from starlette.applications import Starlette
    from starlette.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect
    relay._tickets["old"] = {"at": 0}
    page = TestClient(Starlette(routes=relay.routes))
    for bad in ("", "nope", "old"):
        with pytest.raises(WebSocketDisconnect), page.websocket_connect(f"/voice/live?ticket={bad}"):
            pass


def test_a_live_session_hides_the_key_and_the_private_notes_rule(net, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    net.reply = Reply(201, {"session": {"id": "1"}, "transport": {"sdp": "answer"}})
    voice.choose("live", "openai", "")
    history = [{"role": "system", "content": "You interview.\n- write private notes after '#NOTES#'\nPROBLEM: two sum"},
               {"role": "user", "content": "hash map" + CODE_MARK + "class A {}"}, {"role": "assistant", "content": f"Why?\n{NOTES_MARK} weak"}]
    out = voice.live_session(history, "class B {}", "interview", "offer")
    assert out == {"sdp": "answer"}  # nothing else goes to the page
    session = net.calls[0][2]["json"]["session"]
    assert "NOTES" not in session["instructions"] and "PROBLEM: two sum" in session["instructions"]
    said = json.dumps(session["input"])
    assert "weak" not in said and "class A" not in said and "class B {}" in said


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
def test_a_providers_error_is_told_without_its_text(net, monkeypatch, status):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    voice.choose("speak", "openai", "")
    net.reply = Reply(status, {"error": {"message": "Incorrect API key provided: sk-sec***ret"}})
    with pytest.raises(APIError) as e:
        voice.speak("hello")
    assert "sk-" not in str(e.value)


def test_what_is_said_becomes_one_message_per_speaker():
    h = [{"role": "system", "content": "s"}]
    voice.add_turn(h, "assistant", "Hello.")
    voice.add_turn(h, "user", "I would", "v1", True)
    voice.add_turn(h, "user", "use a map.", "v2", True)
    voice.add_turn(h, "assistant", "Why?")
    h[-1]["content"] += f"\n{NOTES_MARK}\nvague"
    voice.add_turn(h, "assistant", "Tell me more.")
    assert [m["role"] for m in h] == ["system", "user", "assistant", "user", "assistant"]  # never starts with the assistant
    assert h[3]["content"] == "I would use a map." + CODE_MARK + "v2"
    assert h[4]["content"] == f"Why? Tell me more.{NOTES_MARK}\nvague"


def test_the_spoken_reply_never_contains_the_notes_and_ends_once():
    from ui.voice import spoken
    display = [[None, "Welcome"], ["my idea", None]]
    out = [json.loads(s[-1]) for s in spoken([([], display + [[None, "Good."]], ""), ([], display + [[None, "Good."], [None, "Why?"]], "")])]
    assert [o["done"] for o in out] == [False, False, True] and out[-1]["text"] == "Good.\n\nWhy?" and len({o["id"] for o in out}) == 1


def test_a_call_needs_an_open_session_that_is_not_over(monkeypatch):
    import time
    from ui.voice import on_call
    ask = json.dumps({"id": "a", "op": "look"})
    assert "Open a problem" in json.loads(on_call(ask, "", "", [], [], {}, "", router=None)[0])["error"]
    late = {"attempt_id": 1, "mode": "interview", "deadline": time.time() - 5, "minutes": 5}
    monkeypatch.setattr("ui.coding.is_closed", lambda ctx: False)
    assert "over" in json.loads(on_call(ask, "", "", [{"role": "system", "content": "s"}], [], late, "", router=None)[0])["error"]
    assert on_call("nonsense", "", "p", [], [], {}, "", router=None) == ("", [], [], "p")
