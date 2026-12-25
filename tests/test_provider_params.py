"""Request-building tests per provider. Clients are mocked: no network, no keys.
Run:  .venv/bin/python -m pytest -q tests/test_provider_params.py
"""
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api import llm as L  # noqa: E402

ENV_KEYS = ["LLM_PROVIDER", "LLM_REASONING_EFFORT", "ANTHROPIC_EFFORT", "ANTHROPIC_THINKING", "LLM_SEND_TEMPERATURE",
            "REASONING_TOKEN_BUDGET", "LLM_SEND_REASONING_EFFORT", "LLM_TEMPERATURE", "SKIP_LLM_TEST"]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SKIP_LLM_TEST", "1")


class Rec:
    def __init__(self, result):
        self.calls, self.result = [], result

    def create(self, **kw):
        self.calls.append(kw)
        return self.result

    def stream(self, **kw):
        self.calls.append(kw)
        return self.result


def make(monkeypatch, llm_type, url, model):
    cfg = SimpleNamespace(llm=SimpleNamespace(type=llm_type, url=url, name=model, key="dummy"))
    m = L.LLMManager(cfg, {})
    return m


def openai_result(text="ok"):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text, reasoning=None), finish_reason="stop")])


def openai_stream(parts):
    return [SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=p), finish_reason=end)]) for p, end in [*((p, None) for p in parts), (None, "stop")]]


class FakeStreamCtx:
    def __init__(self, parts):
        self.text_stream = iter(parts)

    def get_final_message(self):
        return SimpleNamespace(stop_reason="end_turn")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


MSGS = [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}]


def run_openai(m, stream=False, result=None, max_tokens=400):
    rec = Rec(result if result is not None else (openai_stream(["ok"]) if stream else openai_result()))
    m.client = SimpleNamespace(chat=SimpleNamespace(completions=rec))
    out = "".join(m._get_text_openai(MSGS, stream, max_tokens))
    return rec.calls[0], out


# ---------------------------------------------------------------- Ollama
def test_ollama_qwen25_sends_reasoning_none_and_max_tokens(monkeypatch):
    m = make(monkeypatch, "OPENAI_API", "http://localhost:11434/v1", "qwen2.5:7b-instruct")
    kw, _ = run_openai(m)
    assert m.provider == "ollama"
    assert kw["extra_body"] == {"reasoning_effort": "none"}
    assert kw["max_tokens"] == 400 and "max_completion_tokens" not in kw
    assert kw["temperature"] == 0.5


def test_ollama_docker_host_detected(monkeypatch):
    m = make(monkeypatch, "OPENAI_API", "http://host.docker.internal:11434/v1", "qwen3.5:9b")
    assert m.provider == "ollama" and m.reasoning_budget() == 0


def test_ollama_reasoning_effort_override_adds_budget(monkeypatch):
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    m = make(monkeypatch, "OPENAI_API", "http://127.0.0.1:11434/v1", "qwen3.5:9b")
    kw, _ = run_openai(m)
    assert kw["extra_body"] == {"reasoning_effort": "low"} and kw["max_tokens"] == 400 + 1024


def test_ollama_default_means_do_not_send(monkeypatch):
    monkeypatch.setenv("LLM_REASONING_EFFORT", "default")
    m = make(monkeypatch, "OPENAI_API", "http://localhost:11434/v1", "qwen2.5:7b-instruct")
    kw, _ = run_openai(m)
    assert "extra_body" not in kw


def test_think_tags_stripped_stream_and_nonstream(monkeypatch):
    m = make(monkeypatch, "OPENAI_API", "http://localhost:11434/v1", "qwen3.5:9b")
    _, out = run_openai(m, result=openai_result("<think>\nhmm\n</think>\n\nWhy a hash map?"))
    assert out == "Why a hash map?"
    _, out = run_openai(m, stream=True, result=openai_stream(["<th", "ink>hmm</thi", "nk>\n\nWhy ", "a hash map?"]))
    assert out == "Why a hash map?"


# ---------------------------------------------------------------- OpenAI
@pytest.mark.parametrize("model,effort", [("gpt-6.1-terra", "none"), ("gpt-6-luna", "none"), ("gpt-6.2-sol", "low")])
def test_openai_gpt6(monkeypatch, model, effort):
    m = make(monkeypatch, "OPENAI_API", "https://api.openai.com/v1", model)
    kw, _ = run_openai(m)
    assert m.provider == "openai"
    assert "max_tokens" not in kw and kw["max_completion_tokens"] == 400 + (0 if effort == "none" else 1024)
    assert kw["reasoning_effort"] == effort
    assert ("temperature" in kw) == (effort == "none")


def test_openai_sol_none_is_bumped_to_low(monkeypatch):
    monkeypatch.setenv("LLM_REASONING_EFFORT", "none")
    m = make(monkeypatch, "OPENAI_API", "https://api.openai.com/v1", "gpt-6.2-sol")
    kw, _ = run_openai(m)
    assert kw["reasoning_effort"] == "low" and "temperature" not in kw


def test_openai_terra_medium_effort_no_temperature_with_budget(monkeypatch):
    monkeypatch.setenv("LLM_REASONING_EFFORT", "medium")
    m = make(monkeypatch, "OPENAI_API", "https://api.openai.com/v1", "gpt-6.1-terra")
    kw, _ = run_openai(m, max_tokens=2000)
    assert kw["reasoning_effort"] == "medium" and "temperature" not in kw
    assert kw["max_completion_tokens"] == 2000 + 2048


def test_openai_custom_budget(monkeypatch):
    monkeypatch.setenv("LLM_REASONING_EFFORT", "high")
    monkeypatch.setenv("REASONING_TOKEN_BUDGET", "3000")
    m = make(monkeypatch, "OPENAI_API", "https://api.openai.com/v1", "gpt-6.1-terra")
    kw, _ = run_openai(m)
    assert kw["max_completion_tokens"] == 3400


# ------------------------------------------------- other OpenAI-compatible
@pytest.mark.parametrize("url,model", [
    ("http://localhost:1234/v1", "local-model"),
    ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
])
def test_generic_compat_keeps_max_tokens(monkeypatch, url, model):
    m = make(monkeypatch, "OPENAI_API", url, model)
    kw, _ = run_openai(m)
    assert kw["max_tokens"] == 400 and "max_completion_tokens" not in kw
    assert kw["temperature"] == 0.5 and "reasoning_effort" not in kw and "extra_body" not in kw


def test_openrouter_default_untouched(monkeypatch):
    m = make(monkeypatch, "OPENAI_API", "https://openrouter.ai/api/v1", "deepseek/deepseek-v4")
    kw, _ = run_openai(m)
    assert m.provider == "openrouter" and "reasoning_effort" not in kw and kw["max_tokens"] == 400


def test_deepseek_thinking_disabled(monkeypatch):
    m = make(monkeypatch, "OPENAI_API", "https://api.deepseek.com", "deepseek-flash")
    kw, _ = run_openai(m)
    assert m.provider == "deepseek"
    assert kw["extra_body"] == {"thinking": {"type": "disabled"}}
    assert kw["max_tokens"] == 400 and kw["temperature"] == 0.5


def test_deepseek_thinking_high(monkeypatch):
    monkeypatch.setenv("LLM_REASONING_EFFORT", "high")
    m = make(monkeypatch, "OPENAI_API", "https://api.deepseek.com", "deepseek-flash")
    kw, _ = run_openai(m)
    assert kw["reasoning_effort"] == "high" and "temperature" not in kw and kw["max_tokens"] == 400 + 4096


def test_gemini_gets_room_to_think_and_none_maps_to_minimal(monkeypatch):
    m = make(monkeypatch, "OPENAI_API", "https://generativelanguage.googleapis.com/v1beta/openai/", "gemini-3.5-flash-lite")
    kw, _ = run_openai(m)
    assert "reasoning_effort" not in kw and kw["max_tokens"] == 400 + 2048  # its thinking counts against the cap: with 400 a chat reply was cut
    monkeypatch.setenv("LLM_REASONING_EFFORT", "none")
    m = make(monkeypatch, "OPENAI_API", "https://generativelanguage.googleapis.com/v1beta/openai/", "gemini-3.5-flash-lite")
    kw, _ = run_openai(m)
    assert kw["reasoning_effort"] == "minimal"


# ---------------------------------------------------------------- Anthropic
def run_anthropic(m, stream=False, result=None, max_tokens=400):
    if result is None:
        result = FakeStreamCtx(["Hel", "lo"]) if stream else SimpleNamespace(
            content=[SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text="Hello")])
    rec = Rec(result)
    m.client = SimpleNamespace(messages=rec)
    out = "".join(m._get_text_anthropic(MSGS, stream, max_tokens))
    return rec.calls[0], out


@pytest.mark.parametrize("model", ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"])
def test_claude_no_temperature_effort_low_budget(monkeypatch, model):
    m = make(monkeypatch, "ANTHROPIC_API", "https://api.anthropic.com", model)
    kw, out = run_anthropic(m)
    assert m.provider == "anthropic"
    assert "temperature" not in kw and "extra_body" not in kw
    assert kw["output_config"] == {"effort": "low"}
    assert kw["max_tokens"] == 400 + 1024  # thinking counts toward max_tokens
    assert out == "Hello"  # thinking block skipped


def test_claude_streaming_text_only(monkeypatch):
    m = make(monkeypatch, "ANTHROPIC_API", "https://api.anthropic.com", "claude-sonnet-5-5")
    _, out = run_anthropic(m, stream=True)
    assert out == "Hello"


def test_claude_startup_check_non_streaming_with_thinking_first(monkeypatch):
    seen = {}

    def fake_create(self, **kw):
        seen.update(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking="x"), SimpleNamespace(type="text", text="ok")])

    monkeypatch.setattr(L.LLMManager, "_get_text_anthropic", L.LLMManager._get_text_anthropic)
    import anthropic
    monkeypatch.setattr(anthropic.resources.messages.Messages, "create", fake_create)
    monkeypatch.delenv("SKIP_LLM_TEST")  # exercise the real startup check, served by the fake above
    m = make(monkeypatch, "ANTHROPIC_API", "https://api.anthropic.com", "claude-sonnet-5-5")
    m.client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: fake_create(None, **kw)))
    m.streaming = False
    assert m.test_llm() is True
    assert "temperature" not in seen and seen["max_tokens"] >= 32


def test_claude_send_temperature_opt_in_for_old_models(monkeypatch):
    monkeypatch.setenv("LLM_SEND_TEMPERATURE", "1")
    m = make(monkeypatch, "ANTHROPIC_API", "https://api.anthropic.com", "claude-3-5-haiku-latest")
    kw, _ = run_anthropic(m)
    assert kw["extra_body"] == {"temperature": 0.5}


def test_claude_thinking_disabled_no_budget(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_THINKING", "disabled")
    m = make(monkeypatch, "ANTHROPIC_API", "https://api.anthropic.com", "claude-haiku-5-5")
    kw, _ = run_anthropic(m)
    assert kw["thinking"] == {"type": "disabled"} and kw["max_tokens"] == 400


def test_claude_effort_default_not_sent(monkeypatch):
    monkeypatch.setenv("LLM_REASONING_EFFORT", "default")
    m = make(monkeypatch, "ANTHROPIC_API", "https://api.anthropic.com", "claude-sonnet-5-5")
    kw, _ = run_anthropic(m)
    assert "output_config" not in kw and kw["max_tokens"] == 400 + 2048


def test_anthropic_sdk_accepts_built_kwargs(monkeypatch):
    """Make sure every kwarg we build exists in the installed anthropic SDK signature."""
    import inspect, anthropic
    sig = inspect.signature(anthropic.Anthropic(api_key="dummy").messages.create).parameters
    m = make(monkeypatch, "ANTHROPIC_API", "https://api.anthropic.com", "claude-sonnet-5-5")
    monkeypatch.setenv("ANTHROPIC_THINKING", "adaptive")
    kw, _ = run_anthropic(m)
    assert set(kw) <= set(sig), set(kw) - set(sig)


def test_openai_sdk_accepts_built_kwargs(monkeypatch):
    import inspect
    from openai import OpenAI
    sig = set(inspect.signature(OpenAI(api_key="dummy").chat.completions.create).parameters)
    for url, model in [("https://api.openai.com/v1", "gpt-6.1-terra"), ("http://localhost:11434/v1", "qwen2.5:7b-instruct"),
                       ("https://api.deepseek.com", "deepseek-flash")]:
        m = make(monkeypatch, "OPENAI_API", url, model)
        kw, _ = run_openai(m)
        assert set(kw) <= sig, set(kw) - sig


# ---- a model server on the same machine, reached from inside a container ----

@pytest.mark.parametrize("url,expected", [
    ("http://localhost:11434/v1", "http://host.docker.internal:11434/v1"),
    ("http://127.0.0.1:1234/v1", "http://host.docker.internal:1234/v1"),
    ("http://localhost/v1", "http://host.docker.internal/v1"),
    ("postgresql://me:p%40ss@localhost:5432/prep?sslmode=require", "postgresql://me:p%40ss@host.docker.internal:5432/prep?sslmode=require"),
    ("https://api.openai.com/v1", "https://api.openai.com/v1"),
    ("http://ollama:11434/v1", "http://ollama:11434/v1"),  # another container or machine is left alone
    ("", ""),
])
def test_in_a_container_localhost_means_the_host(monkeypatch, url, expected):
    from utils.config import reach_host
    monkeypatch.setattr("utils.config.os.path.exists", lambda p: p == "/.dockerenv")
    assert reach_host(url) == expected


def test_outside_a_container_urls_are_untouched(monkeypatch):
    from utils.config import reach_host
    monkeypatch.setattr("utils.config.os.path.exists", lambda p: False)
    assert reach_host("http://localhost:11434/v1") == "http://localhost:11434/v1"
