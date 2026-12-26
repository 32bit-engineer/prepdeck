"""The follow-up round: asked for before the interview, kept with it, given to the interviewer and to the grader."""
import pytest

from api import db, llm
from tests.test_interview_flow import FakeRouter
from ui import coding


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(coding.models, "assigned", lambda t: "ollama:x")
    monkeypatch.setattr(coding.models, "grader_for", lambda s: "openai:grader")


def start(grill, timed=False, count="1"):
    r = FakeRouter()
    ctx = coding.prepare_interview("coding", "Easy", ["Arrays"], None, timed, 40, r, count=count, grill=grill)
    ctx, history, code, _ = coding.begin_attempt(ctx, "## Two Sum\nbody", r)
    return r, ctx, history, code


def test_each_type_and_level_has_its_own_rules_and_the_rest_have_none():
    notes = {(t, n): llm.grill_note(t, n) for t in llm.GRILL_TYPES for _, n in coding.GRILL_LEVELS}
    assert len(set(notes.values())) == 12 and all(f"{n}%" in text for (_, n), text in notes.items())
    assert llm.grill_note("coding", 0) == llm.grill_note("resume", 50) == llm.grill_note("coding", 33) == ""
    assert "#NOTES#" not in "".join(notes.values())  # live voice drops the lines that have it


def test_the_interviewer_is_told_only_when_it_was_asked_for():
    for level, there in ((0, False), (75, True)):
        system = start(level)[2][0]["content"]
        assert (llm.GRILL_MARK in system) == there == (llm.GRILL_REMINDER in llm.reminder_for(system))


def test_it_is_still_there_after_a_reload_and_on_the_next_problem_but_not_in_practice():
    for timed, count in ((False, "1"), (True, "2")):
        r, ctx, history, code = start(100, timed, count)
        pid = ctx["problem_id"]
        back = coding.prepare_interview("coding", "Easy", "Arrays", pid, False, 0, r, resume_id=ctx["attempt_id"])
        back, again, *_ = coding.begin_attempt(back, "## Two Sum\nbody", r)
        assert back["mode"] == "interview" and "at 100% intensity" in again[0]["content"]
    after = coding.prepare_next(back, again, code, code, "", r)
    after, third, *_ = coding.begin_attempt(after, "## Add Two\nbody", r)
    assert "at 100% intensity" in third[0]["content"] and db.get_attempt(after["attempt_id"])["grill"] == 100
    assert coding.prepare_interview("coding", "Easy", "Arrays", pid, False, 0, r, grill=100)["grill"] == 0


def test_a_reload_keeps_what_was_picked_for_the_next_problem(monkeypatch):
    r = FakeRouter()
    ctx = coding.prepare_interview("coding", "Easy", ["Arrays", "Heap"], None, True, 45, r, count="2")
    ctx, *_ = coding.begin_attempt({**ctx, "stored": True}, "## Two Sum\nbody", r)
    back = lambda: coding.prepare_interview("coding", "Easy", "Arrays", ctx["problem_id"], False, 0, r, resume_id=ctx["attempt_id"])
    assert back()["stored"] is True and back()["choice"] == {"type": "coding", "difficulty": "Easy", "topic": ctx["choice"]["topic"]}
    assert sorted(ctx["choice"]["topic"]) == ["Arrays", "Heap"]  # in the order they take their turn
    coding.db.execute("UPDATE interviews SET choice = NULL")  # begun before the pick was stored
    assert back()["stored"] is True and back()["choice"]["topic"] == db.RANDOM


def test_the_grader_hears_about_it_but_not_for_the_limited_assistant():
    assert "75%" in coding.grill_grading({"type": "coding", "grill": 75})
    assert coding.grill_grading({"type": "coding", "grill": 0}) == ""
    assert coding.grill_grading({"type": "lld", "grill": 75, "minutes": 30}) == ""
