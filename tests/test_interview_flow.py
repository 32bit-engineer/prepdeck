"""The DB-recording wrappers around an interview, with a fake model."""

from types import SimpleNamespace as NS

from api import db
from api.llm import LLMManager, PromptManager
from resources.prompts import prompts
from ui import coding


def fake_llm():
    llm = LLMManager.__new__(LLMManager)
    llm.prompt_manager = PromptManager(prompts)
    llm.history_messages = 10
    llm.max_tokens_chat = llm.max_tokens_problem = llm.max_tokens_feedback = 100
    llm._save_session = lambda *a: None

    def get_text(messages, stream=None, max_tokens=None):
        system = messages[0]["content"]
        yield "Good try.\nOVERALL: 4/5" if "grading a mock interview" in system else "What is the complexity?"

    llm.get_text = get_text
    return llm


class FakeRouter:
    def __init__(self):
        self.asked = []

    def maybe(self, spec):
        return self.get(spec)

    def get(self, spec):
        self.asked.append(spec)
        return fake_llm()


def test_full_interview_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    db.set_setting("model.grading", "openai:grader")
    r = FakeRouter()
    ctx = {"type": "coding", "difficulty": "Easy", "topic": "Tries", "problem_id": None, "model": "ollama:x"}
    ctx, history, code, previous = coding.begin_attempt(ctx, "## Prefix search\nbody", r)

    for history, _, previous in coding.send_and_record("v1", previous, history, [["my idea", None]], ctx, router=r):
        pass
    assert set(r.asked) == {"ollama:x"}  # interviewing stays on the interview model
    out = list(coding.finish_interview("## Prefix search", "v2 never sent", previous, history, ctx, router=r))
    assert r.asked[-1] == "openai:grader"
    assert "Graded by" in out[-1]

    aid = ctx["attempt_id"]
    assert [s["code"] for s in db.query("SELECT code FROM submissions ORDER BY id")] == ["v1", "v2 never sent"]
    saved = db.query("SELECT role, content FROM messages WHERE attempt_id = ? ORDER BY id", aid)
    assert [m["role"] for m in saved] == ["user", "assistant", "user"]
    assert "v2 never sent" in saved[-1]["content"]
    assert db.query("SELECT score FROM attempts")[0]["score"] == 4


def test_retry_reuses_the_stored_problem(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    pid = db.add_problem("coding", "Tries", "Hard", "## Old one", "class Solution {}", "ollama:x")
    r = FakeRouter()
    ctx = coding.prepare_interview("random", "random", "random", pid, False, 0, r)
    assert (ctx["type"], ctx["difficulty"], ctx["topic"]) == ("coding", "Hard", "Tries")
    assert [text for text, _ in coding.generate_problem(ctx, "", None, r)][-1] == "## Old one"
    ctx, _, code, _ = coding.begin_attempt(ctx, "## Old one", r)
    assert code == "class Solution {}" and len(db.list_problems()) == 1


def test_same_means_the_interview_model(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    db.set_setting("model.grading", "same")
    assert coding.models.grader_for("ollama:x") == "ollama:x"


def test_grading_failure_leaves_attempt_unscored(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    db.set_setting("model.grading", "openai:grader")

    class Down:
        def maybe(self, spec):
            return self.get(spec)

        def get(self, spec):
            raise coding.APIError("offline")

    pid = db.add_problem("coding", "Tries", "Easy", "## P", "", "ollama:x")
    ctx = {"type": "coding", "model": "ollama:x", "attempt_id": db.add_attempt(pid, "ollama:x")}
    history = [{"role": "user", "content": "my answer"}]
    out = list(coding.finish_interview("## P", "", "", history, ctx, router=Down()))
    assert "Grading failed" in out[-1]
    assert db.query("SELECT score FROM attempts")[0]["score"] is None
    assert db.query("SELECT content FROM messages")[0]["content"] == "my answer"


def test_a_debrief_that_stops_halfway_is_not_a_grade(tmp_path, monkeypatch):
    """The scores table comes early, so half a debrief can be read as a whole one."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    half = "1. Verdict: Hire\n2. Scores\n| Skill | Score |\n| --- | --- |\n| Problem solving | 4 |\n\n3. Every mis"
    ends, asked = [None, None, None, None, "stop"], []  # three tries for the first press of End, two for the second
    chunk = lambda text, reason: NS(choices=[NS(delta=NS(content=text), finish_reason=reason)])

    class Router(FakeRouter):
        def get(self, spec):
            llm = fake_llm()
            del llm.get_text  # the real one, on a provider whose streams end the way `ends` says
            llm.llm_type, llm.provider, llm.model, llm.effort, llm.send_temperature, llm.streaming = "OPENAI_API", "gemini", "m", "", False, True
            llm.client = NS(chat=NS(completions=NS(create=lambda **kw: asked.append(1) or [chunk(half, None), chunk(None, ends[len(asked) - 1])])))
            return llm

    pid = db.add_problem("coding", "Tries", "Easy", "## P", "", "ollama:x")
    ctx = {"type": "coding", "model": "ollama:x", "problem_id": pid, "attempt_id": db.add_attempt(pid, "ollama:x")}
    history = [{"role": "user", "content": "my answer"}]
    out = list(coding.finish_interview("## P", "", "", history, ctx, router=Router()))
    assert "Grading failed" in out[-1] and "broke off" in out[-1] and len(asked) == 3
    row = db.query("SELECT score, status, feedback FROM attempts")[0]
    assert (row["score"], row["status"], row["feedback"] or "") == (None, "active", "")
    out = list(coding.finish_interview("## P", "", "", history, ctx, router=Router()))
    assert len(asked) == 5 and out[-1].count("1. Verdict") == 1  # the piece of the broken try is gone
    assert db.query("SELECT score, status FROM attempts")[0] == {"score": 4.0, "status": "finished"}


def test_dropdown_labels_resolve_to_model_ids(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    m = coding.models
    for spec in ["ollama:qwen2.5:7b-instruct", "ollama:gpt-oss:120b-cloud", "lmstudio:some-model", "openai:gpt-6.1-terra",
                 "anthropic:claude-sonnet-5-5", "openrouter:deepseek/deepseek-v4.1-flash", m.ENV_DEFAULT, m.SAME]:
        assert m.to_spec(m.label(spec)) == spec
        assert m.to_spec(spec) == spec
    db.set_setting("model.coding", m.label("ollama:qwen2.5:7b-instruct"))  # as saved by the buggy version
    assert m.assigned("coding") == "ollama:qwen2.5:7b-instruct"
    db.set_setting("model.grading", m.label(m.SAME))
    assert m.grader_for("ollama:x") == "ollama:x"


def test_submit_records_a_verdict(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    pid = db.add_problem("coding", "Tries", "Easy", "## P", "", "m")
    ctx = {"problem_id": pid, "attempt_id": db.add_attempt(pid, "m")}
    monkeypatch.setattr(coding.runner, "run_tests", lambda code, tests: "...\n\n4/8 tests passed")
    assert "Wrong answer 4/8" in coding.submit_solution("code", "tests", ctx)
    monkeypatch.setattr(coding.runner, "run_tests", lambda code, tests: "No test cases.")
    coding.submit_solution("code", "", ctx)  # nothing ran, so nothing is recorded
    assert [s["verdict"] for s in db.query("SELECT verdict FROM submissions")] == ["Wrong answer 4/8"]


def test_reset_chat_forgets_the_conversation_but_not_the_code(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    for mode in ("interview", "practice"):
        r = FakeRouter()
        ctx = {"type": "coding", "difficulty": "Easy", "topic": "Tries", "problem_id": None, "model": "ollama:x", "mode": mode}
        ctx, history, code, previous = coding.begin_attempt(ctx, "## Prefix search\nbody", r)
        for history, _, previous in coding.send_and_record("v1", previous, history, [["my idea", None]], ctx, router=r):
            pass
        saved = lambda: db.query("SELECT content FROM messages WHERE attempt_id = ?", ctx["attempt_id"])
        assert len(saved()) == 2

        rules = history[0]
        history, shown, previous, _ = coding.reset_chat(history, ctx)
        assert history == [rules] and saved() == []
        assert shown == [[None, coding.greeting(ctx)]]
        assert previous == code  # "v1" is unsent again
        for history, _, previous in coding.send_and_record("v1", previous, history, [["again", None]], ctx, router=r):
            pass
        assert "my idea" not in str(history) and "v1" in history[1]["content"]


def test_code_is_still_graded_after_a_reset(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    r = FakeRouter()
    ctx, history, _, previous = coding.begin_attempt({"type": "coding", "difficulty": "Easy", "topic": "Tries", "problem_id": None, "model": "ollama:x"}, "## P", r)
    for history, _, previous in coding.send_and_record("v1", previous, history, [["my idea", None]], ctx, router=r):
        pass
    history, _, previous, _ = coding.reset_chat(history, ctx)
    list(coding.finish_interview("## P", "v1", previous, history, ctx, router=r))
    assert db.get_attempt(ctx["attempt_id"])["score"] == 4
    assert coding.reset_chat(history, ctx)[3] == str(ctx["attempt_id"])  # over: nothing is deleted any more
    assert db.query("SELECT 1 FROM messages WHERE attempt_id = ?", ctx["attempt_id"])
