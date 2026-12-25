import time
from types import SimpleNamespace

import pytest

from api import db, llm as L
from ui import coding, history


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))


router = SimpleNamespace(get=lambda spec: _llm)
router.maybe = router.get
_llm = (SimpleNamespace(init_bot=lambda d, t: [{"role": "system", "content": t + (" deliberately limited assistant" if t == "lld_sim" else "")}], get_starter_code=lambda d, t: ("", "")))


@pytest.mark.parametrize("type_,timed,limited", [("lld", True, True), ("lld", False, False), ("coding", True, False)])
def test_only_a_timed_lld_interview_gets_the_limited_assistant(type_, timed, limited, monkeypatch):
    monkeypatch.setattr(coding.models, "assigned", lambda t: "sim" if t == "lld_sim" else "main")
    monkeypatch.setattr(coding.models, "grader_for", lambda s: s)
    ctx = coding.prepare_interview(type_, "Easy", "x", None, timed, 30, router)
    assert ctx["chat_model"] == ("sim" if limited else "main")
    ctx, history_, _, _ = coding.begin_attempt(ctx, "Problem", router)
    assert history_[0]["content"].startswith("lld_sim" if limited else type_)
    assert (coding.MODE_MARK in history_[0]["content"]) != limited  # the timed assistant keeps its own rules; every other session is told its mode
    assert bool(ctx["deadline"]) == timed


def test_no_messages_after_the_deadline():
    display = [["still there?", None]]
    out = list(coding.send_and_record("", "", [], display, {"deadline": time.time() - 1}, router=None))
    assert "Time is up" in out[-1][1][-1][1]


def test_grader_is_told_about_the_clock():
    assert coding.timing_note({}) == ""
    assert "ran out" in coding.timing_note({"deadline": time.time() - 1, "minutes": 30})
    assert "finished in 10" in coding.timing_note({"deadline": time.time() + 20 * 60, "minutes": 30})


def test_long_code_from_the_limited_assistant_is_removed():
    short = "Like this:\n```java\nenum Fruit { APPLE, PEAR }\n```"
    assert L.hide_long_code(short) == short
    long_ = "Here:\n```java\n" + "int x = 1;\n" * 40 + "```\ndone"
    assert "int x" not in L.hide_long_code(long_)
    assert "int x" not in L.hide_long_code(long_.split("```\ndone")[0])  # unclosed fence


def test_result_colours():
    out = coding.result_html("PASS  Test 1  a\nFAIL  Test 2  b\nTIMEOUT  Test 3  <c>\n1/3 tests passed")
    assert '<span class="ok">PASS' in out and '<span class="bad">FAIL' in out and '<span class="warn">TIMEOUT' in out
    assert "&lt;c&gt;" in out and '<span class="bad">1/3' in out


def test_history_badges_escape_and_colour():
    assert "green" in history.score_badge(4.5) and "red" in history.score_badge(1) and "amber" in history.score_badge(3)
    assert "<script>" not in history.verdict_html("<script>") 
    assert 'class="ok"' in history.verdict_html("Accepted 3/3")


def test_the_grader_knows_what_the_limited_assistant_is_for():
    ctx = {"deadline": time.time() + 60, "minutes": 30}
    assert "costs nothing" in coding.timing_note({**ctx, "type": "lld"}) and "costs nothing" not in coding.timing_note({**ctx, "type": "coding"})


@pytest.mark.parametrize("index, last", [(1, False), (2, True)])
def test_only_the_last_problem_ends_the_interview(index, last):
    ctx = {"type": "coding", "mode": "interview", "planned": 2, "index": index, "grill": 50}
    rules = coding.session_rules(ctx, "Problem", _llm, "java", False)[0]["content"]
    assert (L.LAST in rules) == last and ("This is problem 1 of 2" in rules) != last


def test_an_interview_is_taken_up_again_while_the_model_is_down(monkeypatch):
    monkeypatch.setattr(coding.models, "has_ai", lambda: True)
    def down(*a):
        raise coding.APIError("The model does not answer.")
    monkeypatch.setattr(coding, "connect", down)
    ctx = {"type": "coding", "topic": "x", "difficulty": "Easy", "mode": "interview", "model": "m", "chat_model": "m", "problem_id": db.add_problem("coding", "x", "Easy", "## P", "", "m")}
    assert list(coding.generate_problem({**ctx, "resume": 1}, "", None, router))[-1][0] == "## P"
    with pytest.raises(coding.gr.Error):
        list(coding.generate_problem(ctx, "", None, router))
