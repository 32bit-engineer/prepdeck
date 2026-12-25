"""Grades that outlive the page, the process and a model that is busy (api/jobs.py), and what is written down of a Build with AI interview (attempt_events)."""

import json
import threading
import time

import pytest

from api import ade, db, jobs, reset, users
from tests.test_ade import TABLE, Model, build, finish, say, warmup
from tests.test_consistency import interview
from tests.test_interview_flow import FakeRouter
from ui import coding, history
from utils.errors import APIError


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(coding.models, "has_ai", lambda: True)
    db.query("SELECT 1 FROM settings")
    yield
    until(lambda: not jobs._mine and not jobs._late)


def until(true, seconds=10):
    end = time.time() + seconds
    while not true():
        assert time.time() < end, "it did not happen"
        time.sleep(0.01)


def row():
    return db.query("SELECT * FROM grading_jobs", shared=True)[0]


def due_now():
    db.execute("UPDATE grading_jobs SET due = 0", shared=True)


def round_(router, monkeypatch):
    """One look of the thread that watches the jobs, and whatever it started."""
    monkeypatch.setattr(jobs, "_grade", lambda i: coding.grade_stored(i, router))
    left = jobs._round()
    until(lambda: not jobs._late)
    return left


def cut_off(router, ctx, chat, code, previous):
    """End is pressed and the app goes away before the grade is there."""
    assert coding.save_code(ctx, code, end=True)
    coding.hand_in(code, previous, chat, ctx)
    jobs.begin(ctx["attempt_id"])
    jobs._mine.clear()


def test_a_grade_cut_off_by_a_restart_is_written_from_what_is_stored(monkeypatch):
    r = Model()
    _, (ctx, chat, code, previous) = build(r)
    say("what is a KeyError?", ctx, chat, code, previous, r)
    code += "\n// changed at the very end"
    cut_off(r, ctx, chat, code, previous)
    db.set_deadline(ctx["interview_id"], time.time() - 5000)  # it is long over when the app is back
    assert coding.being_graded(ctx["attempt_id"]) and "being graded" in coding.unfinished_html()
    assert round_(r, monkeypatch) and db.get_attempt(ctx["attempt_id"])["score"] is None  # whoever began it may still be writing
    due_now()
    round_(r, monkeypatch)
    rows = db.query("SELECT score, status FROM attempts ORDER BY id")
    assert [a["score"] for a in rows] == [rows[1]["score"]] * 2 and rows[1]["score"] and {a["status"] for a in rows} == {"finished"}
    asked = r.sent[-1][-1]["content"]
    assert "what is a KeyError?" in asked and "I built a billing service." in asked and "changed at the very end" in asked
    assert not db.query("SELECT 1 FROM grading_jobs", shared=True) and not jobs._round()


@pytest.mark.parametrize("count", ["1", "2"])
def test_a_stored_interview_gives_the_grader_what_the_page_would_have(count, monkeypatch):
    seen = []

    class Reads(FakeRouter):
        def get(self, spec):
            llm = super().get(spec)
            for name in ("end_interview", "grade_interview"):
                def write(*a, _name=name, **k):
                    seen.append((_name, a, k))
                    yield "Fine.\nPROBLEM 1: 3/5\nOVERALL: 4/5"
                setattr(llm, name, write)
            return llm

    r = Reads()
    ctx, chat, code, previous = interview(count, r)
    for chat, _, previous in coding.send_and_record("v1", previous, chat, [["my idea", None]], ctx, router=r):
        pass
    db.set_deadline(ctx["interview_id"], ctx["deadline"])
    statement = db.get_problem(ctx["problem_id"])["statement"]
    list(coding.finish_interview(statement, "v2", previous, [*chat], ctx, router=r))
    db.execute("UPDATE attempts SET feedback = NULL, score = NULL, status = 'active'")
    db.execute("UPDATE interviews SET feedback = NULL, status = 'active'")
    coding.grade_stored(ctx["attempt_id"], r)
    page, stored = seen
    if count == "1":  # its second argument is the chat: the session rules at its start are never given to the grader
        page, stored = [(n, (a[0], a[1][1:], *a[2:]), k) for n, a, k in seen]
    assert page == stored and db.get_attempt(ctx["attempt_id"])["score"] == (4 if count == "1" else 3)


def test_a_busy_model_at_the_end_of_the_clock_costs_no_grade(monkeypatch):
    r = Model(grade=APIError("The model is busy."))
    _, (ctx, chat, code, previous) = build(r)
    ctx["deadline"] = time.time() - 1
    db.set_deadline(ctx["interview_id"], ctx["deadline"])
    out, rows = finish(ctx, chat, code, previous, r)
    assert "tried again by itself" in out and "The model is busy." in out and rows[1]["score"] is None
    assert not db.is_open(ctx["attempt_id"]) and coding.being_graded(ctx["attempt_id"])  # what was handed in stays as it is
    assert 50 < row()["due"] - time.time() < 61
    with pytest.raises(Exception, match="being graded"):
        coding.begin_attempt({**ctx, "resume": ctx["attempt_id"]}, "x", r)
    for wait in (300, None):
        due_now()
        round_(r, monkeypatch)
        assert bool(row()["failed"]) == (wait is None) and (wait is None or wait - 10 < row()["due"] - time.time() < wait + 1)
    assert not round_(r, monkeypatch), "it goes on asking a model that does not answer"
    problem = ctx["problem_id"]
    page = history.attempts_view(problem)[0]
    assert "Grading failed" in page and "The model is busy." in page and history.given_up(problem) == [ctx["attempt_id"]]
    assert "could not be graded" in coding.unfinished_html()
    r.grade = TABLE
    assert jobs.again(ctx["attempt_id"]) and history.given_up(problem) == [] and "Being graded" in history.attempts_view(problem)[0]
    assert "?resume=" not in history.attempts_view(problem)[0] + history.problem_head(db.get_problem(problem))  # it would be refused
    db.expire_stale(time.time() + 9999 * 60)  # days later
    round_(r, monkeypatch)
    assert db.get_attempt(ctx["attempt_id"])["score"] and db.get_attempt(ctx["attempt_id"])["status"] == "finished"


def test_a_crash_in_every_try_ends(monkeypatch):
    r = Model()
    _, session = build(r)
    cut_off(r, *session)
    calls = []
    monkeypatch.setattr(jobs, "_take_over", lambda key: (calls.append(key), jobs._mine.discard(key), jobs._late.discard(key)))
    for _ in range(5):
        due_now()
        round_(r, monkeypatch)
    assert len(calls) == 2 and row()["failed"] and "stopped" in row()["error"]


def test_a_running_grade_is_not_taken_over_and_two_apps_do_not_take_the_same(monkeypatch):
    r = Model()
    _, session = build(r)
    ctx = session[0]
    cut_off(r, *session)
    jobs._mine.add(jobs._key(ctx["attempt_id"]))
    due_now()
    round_(r, monkeypatch)
    assert row()["due"] > time.time() + 30 and not r.sent[-1][0]["content"].startswith("You are a senior engineer grading")
    jobs._mine.clear()
    due_now()
    seen, real = db.query("SELECT * FROM grading_jobs", shared=True), db.query
    round_(r, monkeypatch)  # the other app was faster
    calls = len(r.sent)
    monkeypatch.setattr(db, "query", lambda sql, *a, **k: seen if "FROM grading_jobs WHERE failed" in sql else real(sql, *a, **k))
    db.execute("INSERT INTO grading_jobs (id, owner, attempt_id, tries, due, error) VALUES (?, '', ?, 2, 0, '')", seen[0]["id"], ctx["attempt_id"], shared=True)
    round_(r, monkeypatch)
    assert len(r.sent) == calls
    monkeypatch.undo()
    db.execute("DELETE FROM grading_jobs", shared=True)


def test_nothing_is_graded_that_was_deleted_taken_up_again_or_has_its_grade(monkeypatch):
    r = Model()
    _, (ctx, chat, code, previous) = build(r)
    calls = len(r.sent)
    coding.grade_stored(ctx["attempt_id"], r)  # still running
    coding.grade_stored(10**6, r)
    assert len(r.sent) == calls
    finish(ctx, chat, code, previous, r)
    calls = len(r.sent)
    coding.grade_stored(ctx["attempt_id"], r)
    assert len(r.sent) == calls
    _, session = build(r)
    cut_off(r, *session)
    reset.reset(["interviews"])
    assert not db.query("SELECT 1 FROM grading_jobs", shared=True) and not db.query("SELECT 1 FROM attempt_events")
    history.load_table(0, "Last attempted", "All", "All", "")


def test_a_job_works_with_the_data_and_the_key_of_its_owner(monkeypatch, tmp_path):
    monkeypatch.delenv("DB_PATH")
    monkeypatch.setattr(db, "DATA", tmp_path / "data")
    seen, r = [], Model()
    ids = {}
    for uid in (7, 8):
        token = users.current.set(uid)
        try:
            _, session = build(r, said=f"I am user {uid}")
            cut_off(r, *session)
            ids[uid] = session[0]["attempt_id"]
            assert set(jobs.mine()) == {ids[uid]}  # and not the other's
        finally:
            users.current.reset(token)
    due_now()
    real = r.get
    monkeypatch.setattr(r, "get", lambda spec: seen.append(users.current.get()) or real(spec))
    round_(r, monkeypatch)
    assert sorted(seen) == [7, 8] and users.current.get() is None
    for uid in (7, 8):
        token = users.current.set(uid)
        try:
            assert db.get_attempt(ids[uid])["score"] and not jobs.mine()
        finally:
            users.current.reset(token)
    assert {m[-1]["content"].count("I am user 7") + 2 * m[-1]["content"].count("I am user 8") for m in r.sent[-2:]} == {1, 2}


def test_the_thread_watches_only_while_there_is_something(monkeypatch):
    r = Model()
    _, session = build(r)
    cut_off(r, *session)
    monkeypatch.setattr(jobs, "BEAT", 0.02)
    due_now()
    try:
        jobs.start(lambda i: coding.grade_stored(i, r))
        until(lambda: db.get_attempt(session[0]["attempt_id"])["score"])
        until(lambda: jobs._keeper is None)
        assert not [t for t in threading.enumerate() if t.name == "grading-jobs"]
        _, (ctx, chat, code, previous) = build(r)
        finish(ctx, chat, code, previous, r)  # and starts again by itself
        until(lambda: jobs._keeper is None)
    finally:
        jobs._grade = None


# ---- what happened

def events(attempt_id):
    return [(e["actor"], e["kind"], json.loads(e["data"])) for e in db.query("SELECT * FROM attempt_events WHERE attempt_id = ? ORDER BY id", attempt_id)]


def test_what_was_said_and_run_is_written_down_once_and_for_all():
    r = Model("Which part was hardest?")
    before, (ctx, chat, code, previous) = build(r, said="I built a billing service.")
    warm = events(before["attempt_id"])
    assert [(a, d["text"]) for a, _, d in warm] == [("candidate", "I built a billing service."), ("interviewer", "Which part was hardest?")]
    r.reply = "It means the key is missing."
    say("what does KeyError mean?", ctx, chat, code, previous, r)
    ids = [e["id"] for e in db.query("SELECT id FROM attempt_events ORDER BY id")]
    coding.run_project(code, "python", ctx)
    coding.run_project("// File: main.py\nthis is not python", "python", ctx)
    say("and ValueError?", ctx, chat, code, code, r)
    got = events(ctx["attempt_id"])
    assert [(a, k) for a, k, _ in got] == [("candidate", "said"), ("assistant", "said"), ("candidate", "ran"), ("candidate", "ran"), ("candidate", "said"), ("assistant", "said")]
    assert got[0][2]["text"] == "what does KeyError mean?" and got[2][2]["of"] and got[3][2] == {"passed": None, "of": None}  # without the code that goes with a message
    assert [e["id"] for e in db.query("SELECT id FROM attempt_events ORDER BY id")][:len(ids)] == ids
    finish(ctx, chat, code, previous, r)
    n = len(events(ctx["attempt_id"]))
    assert not db.add_event(ctx["attempt_id"], "candidate", "ran") and len(events(ctx["attempt_id"])) == n


def test_speech_that_goes_on_adds_only_the_rest():
    ctx, chat, *_ = warmup(Model())
    for text in ("I work", "I work on payments", "I work on payments", "Something else"):
        coding.save_chat(ctx, [*chat, {"role": "user", "content": text}])
    assert [(d["more"], d["text"]) for *_, d in events(ctx["attempt_id"])] == [(False, "I work"), (True, " on payments"), (False, "Something else")]


def test_only_these_interviews_are_written_down_and_not_for_ever(monkeypatch):
    ctx, chat, code, previous = interview()
    list(coding.send_and_record("v1", previous, chat, [["hi", None]], ctx, router=FakeRouter()))
    assert events(ctx["attempt_id"]) == []
    monkeypatch.setattr(db, "MOST_EVENTS", 3)
    assert [db.add_event(ctx["attempt_id"], "candidate", "ran", n=i) for i in range(5)] == [True] * 3 + [False] * 2
