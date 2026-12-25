"""The agentic interviewer: tool loop on both provider styles, notes, fallbacks, and how the interview wires it in."""

import json
from types import SimpleNamespace as NS

import pytest
from openai.types.chat import ChatCompletionMessageToolCall

from api import agent, db
from api.llm import LLMManager, PromptManager
from resources.prompts import prompts
from tests.test_interview_flow import fake_llm
from ui import coding

TOOLS = {"get_submissions": ("verdicts", {}, lambda: "1. Accepted (71/71)")}
HISTORY = [{"role": "system", "content": "You are an interviewer.\n\nPROBLEM:\nTwo Sum"}, {"role": "user", "content": "I'd use a hash map"}]


def llm_for(provider, client):
    llm = LLMManager.__new__(LLMManager)
    llm.prompt_manager = PromptManager(prompts)
    llm.history_messages, llm.max_tokens_chat = 10, 100
    llm.provider, llm.model, llm.effort, llm.send_temperature, llm.temperature = provider, "m", "low", False, 0.5
    llm.client = client
    llm.chat = lambda history, code=None: iter(["plain chat"])
    return llm


class Stream:
    def __init__(self, text, blocks, stop):
        self.text_stream, self.final = iter(text), NS(content=blocks, stop_reason=stop)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.final


def anthropic_client(rounds):
    sent = []

    def stream(**kw):
        sent.append(kw)
        return Stream(*rounds[len(sent) - 1])

    return NS(messages=NS(stream=stream)), sent


def use(id_, name, **args):
    return NS(type="tool_use", id=id_, name=name, input=args)


def test_anthropic_loop_runs_tools_feeds_results_back_and_appends_notes():
    client, sent = anthropic_client([
        (["Let me check."], [use("a", "take_note", text="Stated a hash map"), use("b", "get_submissions")], "tool_use"),
        (["What is the complexity?"], [NS(type="text")], "end_turn"),
    ])
    out = "".join(agent.chat(llm_for("anthropic", client), HISTORY, TOOLS))
    assert out == "Let me check.\n\nWhat is the complexity?\n#NOTES# Stated a hash map"
    assert {t["name"] for t in sent[0]["tools"]} == {"get_submissions", "take_note"}
    assert "Never reveal" in sent[0]["system"][0]["text"]
    results = sent[1]["messages"][-1]["content"]
    assert [(r["tool_use_id"], r["content"]) for r in results] == [("a", "Noted."), ("b", "1. Accepted (71/71)")]
    assert sent[1]["messages"][-2]["role"] == "assistant"


def test_the_last_round_cannot_call_tools_so_a_reply_always_comes_out():
    client, sent = anthropic_client([([], [use("x", "get_submissions")], "tool_use")] * agent.MAX_ROUNDS)
    out = "".join(agent.chat(llm_for("anthropic", client), HISTORY, TOOLS))
    assert len(sent) == agent.MAX_ROUNDS and sent[-1]["tool_choice"] == {"type": "none"} and "tool_choice" not in sent[0]
    assert out == "Go on, I'm listening."


def test_a_failing_tool_is_reported_to_the_model_not_raised():
    tools = {"get_submissions": ("v", {}, lambda: 1 / 0)}
    assert "The tool failed" in agent.call(tools, "get_submissions", {})
    assert agent.call(tools, "nope", {}).startswith("Unknown tool")
    assert len(agent.call({"t": ("d", {}, lambda: "x" * 5000)}, "t", {})) < 1600


def completion(content="", calls=()):
    msg = NS(content=content, tool_calls=[ChatCompletionMessageToolCall.model_validate(
        {"id": i, "type": "function", "function": {"name": n, "arguments": json.dumps(a)}, "extra_content": {"google": {"thought_signature": "s-" + i}}}) for i, n, a in calls] or None)
    return NS(choices=[NS(message=msg, finish_reason="tool_calls" if calls else "stop")])


def test_openai_style_loop():
    sent, replies = [], [completion("", [("c1", "take_note", {"text": "No complexity yet"}), ("c2", "get_submissions", {})]), completion("Now the complexity?")]

    def create(**kw):
        sent.append(json.loads(json.dumps(kw)))
        return replies[len(sent) - 1]

    client = NS(chat=NS(completions=NS(create=create)))
    out = "".join(agent.chat(llm_for("openai", client), HISTORY, TOOLS))
    assert out == "Now the complexity?\n#NOTES# No complexity yet"
    assert sent[0]["tools"][0]["function"]["name"] == "get_submissions"
    tool_msgs = [m for m in sent[1]["messages"] if m["role"] == "tool"]
    back = next(m for m in sent[1]["messages"] if m.get("tool_calls"))["tool_calls"]
    assert [c["extra_content"]["google"]["thought_signature"] for c in back] == ["s-c1", "s-c2"]  # Gemini refuses the call without it
    assert back[1]["function"] == {"name": "get_submissions", "arguments": "{}"} and back[1]["type"] == "function"
    assert [(m["tool_call_id"], m["content"]) for m in tool_msgs] == [("c1", "Noted."), ("c2", "1. Accepted (71/71)")]


def test_a_broken_agent_call_falls_back_to_the_plain_chat_if_nothing_was_said():
    def boom(**kw):
        raise RuntimeError("tools rejected")

    llm = llm_for("openai", NS(chat=NS(completions=NS(create=boom))))
    assert "".join(agent.chat(llm, HISTORY, TOOLS)) == "plain chat"


def test_usable_only_for_tool_capable_providers_and_never_for_the_limited_lld_assistant():
    assert agent.usable(llm_for("anthropic", None), HISTORY)
    assert not agent.usable(llm_for("ollama", None), HISTORY)
    sim = [{"role": "system", "content": "You are a deliberately limited assistant."}]
    assert not agent.usable(llm_for("anthropic", None), sim)


# ---- how the interview uses it

@pytest.fixture
def interview(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    pid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\nbody", "class Solution {}", "m")
    db.save_tests(pid, "twoSum(new int[]{3,3}, 6) => new int[]{0,1}")
    aid = db.add_attempt(pid, "anthropic:claude-sonnet-5-5")
    ctx = {"type": "coding", "problem_id": pid, "attempt_id": aid, "model": "anthropic:claude-sonnet-5-5", "minutes": 0, "mode": "practice"}
    return ctx


def test_tools_show_this_candidates_tests_verdicts_and_clock(interview, monkeypatch):
    ctx = interview
    seen = []
    monkeypatch.setattr(coding, "run_solution", lambda code, tests, c, lang="java": seen.append((code, tests)) or "1/1 tests passed")
    tools = coding.interviewer_tools("my code", ctx)
    assert set(tools) == {"get_submissions", "time_left", "run_tests"}
    assert tools["run_tests"][2]() == "1/1 tests passed" and seen == [("my code", "twoSum(new int[]{3,3}, 6) => new int[]{0,1}")]
    assert tools["get_submissions"][2]() == "Nothing has been submitted yet."
    db.add_submission(ctx["attempt_id"], "my code", "Accepted (71/71)")
    assert "Accepted (71/71)" in tools["get_submissions"][2]()
    assert tools["time_left"][2]() == "This interview is not timed."
    assert "run_tests" not in coding.interviewer_tools("x", {**ctx, "type": "lld"})


class Router:
    def __init__(self, provider):
        self.llm = fake_llm()
        self.llm.provider = provider

    def get(self, spec):
        return self.llm


def run_turn(ctx, provider, monkeypatch):
    calls = []
    monkeypatch.setattr(coding.agent, "chat", lambda llm, history, tools, code=None: calls.append(set(tools)) or iter(["Fine. Complexity?"]))
    history = [{"role": "system", "content": "You are an interviewer."}]
    for history, display, _ in coding.send_and_record("code", "", history, [["my idea", None]], ctx, router=Router(provider)):
        pass
    return calls, history


def test_a_capable_model_gets_the_tools(interview, monkeypatch):
    calls, history = run_turn(interview, "anthropic", monkeypatch)
    assert calls == [{"get_submissions", "time_left", "run_tests"}] and history[-1]["content"] == "Fine. Complexity?"


def test_a_local_model_or_the_off_switch_keeps_the_plain_chat(interview, monkeypatch):
    assert run_turn(interview, "ollama", monkeypatch)[0] == []
    db.set_setting("agent.enabled", "0")
    assert run_turn(interview, "anthropic", monkeypatch)[0] == []
