"""Practice vs interview, closing stale interviews, resuming as practice, multi-problem interviews, and the History attempts list."""
from pathlib import Path

import time

import pytest

from api import db
from tests.test_interview_flow import FakeRouter
from ui import coding, history


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(coding.models, "assigned", lambda t: "ollama:x")
    monkeypatch.setattr(coding.models, "grader_for", lambda s: "openai:grader")


def problem(title="Two Sum"):
    return db.add_problem("coding", "Arrays", "Easy", f"## {title}\nbody", "public class Solution {}", "m")


def test_opening_a_stored_problem_is_practice_and_a_new_one_is_an_interview():
    r = FakeRouter()
    assert coding.prepare_interview("coding", "Easy", "Arrays", problem(), True, 30, r)["mode"] == "practice"
    ctx = coding.prepare_interview("coding", "Easy", ["Arrays"], None, False, 0, r)
    assert ctx["mode"] == "interview"
    ctx, *_ = coding.begin_attempt(ctx, "## New\nbody", r)
    assert db.get_attempt(ctx["attempt_id"])["mode"] == "interview"


def test_practice_is_timed_never_and_never_graded_or_expired():
    r = FakeRouter()
    ctx = coding.prepare_interview("coding", "Easy", "Arrays", problem(), True, 30, r)
    assert ctx["minutes"] == 0 and "interview_id" not in ctx
    ctx, *_ = coding.begin_attempt(ctx, "## Two Sum", r)
    db.expire_stale(time.time() + 10 ** 7)
    assert db.get_attempt(ctx["attempt_id"])["status"] == "active"


def test_idle_interview_closes_and_keeps_its_work():
    r = FakeRouter()
    ctx = coding.prepare_interview("coding", "Easy", ["Arrays"], None, False, 0, r)
    ctx, history_, code, previous = coding.begin_attempt(ctx, "## Two Sum\nbody", r)
    coding.autosave("my code", "", ctx)
    for history_, *_ in coding.send_and_record("my code", previous, history_, [["my idea", None]], ctx, router=r):
        pass
    assert db.expire_stale(time.time() + 60) == 0
    assert db.expire_stale(time.time() + 3 * 3600) == 1
    a = db.get_attempt(ctx["attempt_id"])
    assert a["status"] == "expired" and a["code"] == "my code"
    assert len(db.query("SELECT 1 FROM messages WHERE attempt_id = ?", a["id"])) == 2
    out = list(coding.send_and_record("x", "my code", history_, [["more", None]], ctx, router=r))
    assert out[-1][1][-1][1] == coding.CLOSED
    assert "closed" in list(coding.finish_interview("## P", "x", "x", history_, ctx, router=r))[0]


def test_resume_reopens_it_as_practice_with_chat_code_and_tests():
    r = FakeRouter()
    pid = problem()
    ctx = coding.prepare_interview("coding", "Easy", ["Arrays"], None, False, 0, r)
    ctx = {**ctx, "problem_id": pid}
    ctx, history_, code, previous = coding.begin_attempt(ctx, "## Two Sum\nbody", r)
    for history_, *_ in coding.send_and_record("typed", previous, history_, [["idea", None]], ctx, router=r):
        pass
    db.save_tests(pid, "twoSum(1) => 2")
    db.expire_stale(time.time() + 3 * 3600)

    back = coding.prepare_interview("coding", "Easy", "Arrays", pid, False, 0, r, resume_id=ctx["attempt_id"])
    back, history2, code2, _ = coding.begin_attempt(back, "## Two Sum\nbody", r)
    a = db.get_attempt(ctx["attempt_id"])
    assert back["attempt_id"] == ctx["attempt_id"] and a["mode"] == "practice" and a["status"] == "active"
    assert code2 == "typed" and [m["role"] for m in history2] == ["system", "user", "assistant"]
    assert db.get_problem(pid)["tests"] == "twoSum(1) => 2"
    assert coding.restore_chat(back)[0][1] == coding.fixed_messages["start_practice"]
    db.expire_stale(time.time() + 10 ** 7)
    assert db.get_attempt(ctx["attempt_id"])["status"] == "active"  # practice does not expire


def test_timed_interview_that_ran_out_with_nobody_there_is_closed():
    r = FakeRouter()
    ctx = coding.prepare_interview("coding", "Easy", ["Arrays"], None, True, 30, r)
    ctx, *_ = coding.begin_attempt(ctx, "## Two Sum\nbody", r)
    assert db.query("SELECT deadline FROM interviews")[0]["deadline"] == ctx["deadline"] > 0
    db.expire_stale(ctx["deadline"] + 60)
    assert db.get_attempt(ctx["attempt_id"])["status"] == "active"
    db.expire_stale(ctx["deadline"] + db.GRACE + 1)
    assert db.get_attempt(ctx["attempt_id"])["status"] == "expired"
    assert db.query("SELECT status FROM interviews")[0]["status"] == "expired"


def test_multi_problem_interview_is_graded_as_one_with_every_problem_in_front_of_the_grader(monkeypatch):
    r = FakeRouter()
    seen = {}
    ctx = coding.prepare_interview("coding", "Easy", ["Arrays"], None, True, 40, r, count="2")
    assert ctx["planned"] == 2 and ctx["index"] == 1
    ctx, history_, code, previous = coding.begin_attempt(ctx, "## Two Sum\nbody", r)
    for history_, *_ in coding.send_and_record("v1", previous, history_, [["first idea", None]], ctx, router=r):
        pass
    db.add_submission(ctx["attempt_id"], "v1", "Accepted 5/5")

    nxt = coding.prepare_next(ctx, history_, "v1", "v1", "", r)
    assert nxt["index"] == 2 and nxt["deadline"] == ctx["deadline"] and nxt["interview_id"] == ctx["interview_id"]
    assert db.get_attempt(ctx["attempt_id"])["status"] == "active"  # still there to come back to, in case the next one cannot be written
    nxt, history2, code2, previous2 = coding.begin_attempt(nxt, "## Add Two\nbody", r)
    assert nxt["deadline"] == ctx["deadline"] and db.get_attempt(ctx["attempt_id"])["status"] == "finished"
    with pytest.raises(Exception):
        coding.prepare_next(nxt, history2, code2, previous2, "", r)  # that was the last one

    from api.llm import LLMManager

    def spy(self, sections, interview_type, count):
        seen["sections"], seen["type"] = sections, interview_type
        yield "Lean No Hire.\nPROBLEM 1: 4/5\nPROBLEM 2: 2/5\nOVERALL: 3/5"

    monkeypatch.setattr(LLMManager, "grade_interview", spy)
    out = list(coding.finish_interview("## Add Two", "v2", previous2, history2, nxt, router=r))
    sec = seen["sections"]
    assert "PROBLEM 1 of 2: Two Sum" in sec and "PROBLEM 2 of 2: Add Two" in sec
    assert "Accepted 5/5" in sec and "first idea" in sec and "v2" in sec and seen["type"] == "coding"
    assert "Graded by" in out[-1]
    scores = db.query("SELECT score FROM attempts ORDER BY id")
    assert [s["score"] for s in scores] == [4, 2]
    iv = db.query("SELECT status, score FROM interviews")[0]
    assert iv["status"] == "finished" and iv["score"] == 3


def test_several_problems_need_no_clock():
    r = FakeRouter()
    ctx = coding.prepare_interview("coding", "Easy", ["Arrays"], None, False, 45, r, count="2")
    ctx, history_, code, previous = coding.begin_attempt(ctx, "## Two Sum\nbody", r)
    assert (ctx["planned"], ctx["index"], ctx["minutes"], ctx["deadline"]) == (2, 1, 0, 0)
    assert coding.running_interview(ctx["attempt_id"])["planned"] == 2  # a reload keeps the place in line
    nxt, history2, *_ = coding.begin_attempt(coding.prepare_next(ctx, history_, "v1", "v1", "", r), "## Add Two\nbody", r)
    assert (nxt["index"], nxt["deadline"], nxt["interview_id"]) == (2, 0, ctx["interview_id"])
    sections = coding.interview_sections(nxt, "v2", history2)[0]
    assert "2 problems planned, 2 attempted, no time limit." in sections and "timed interview" not in sections
    assert "planned" not in coding.prepare_interview("coding", "Easy", ["Arrays"], None, False, 45, r, count="1")  # one without a clock is graded on its own


def loop(kind, difficulty, topics, count, chance="0"):
    """The problems of one interview from start to end, as rows, with the topic each was drawn for."""
    r = FakeRouter()
    db.set_setting("revision_chance", chance)
    ctx, out = coding.prepare_interview(kind, difficulty, topics, None, False, 0, r, count=str(count), stored=True), []
    for i in range(count):
        ctx, history_, code, previous = coding.begin_attempt(ctx, "## A\nb", r)
        out.append(db.get_problem(ctx["problem_id"]))
        if i + 1 < count:
            back = coding.running_interview(ctx["attempt_id"])  # what a reload knows: it goes on in the same order
            assert back["choice"]["topic"] == ctx["choice"]["topic"]
            ctx = coding.prepare_next(ctx, history_, code, previous, "", r)
    return out


@pytest.fixture
def told(monkeypatch):
    monkeypatch.setattr(coding.models, "has_ai", lambda: True)
    said = []
    monkeypatch.setattr(coding.gr, "Info", lambda text, **_: said.append(text))
    return said


@pytest.mark.parametrize("chance", ["0", "100"])  # 100: every problem is a revision when one is left
def test_every_chosen_topic_has_its_turn_and_no_design_comes_twice(told, chance):
    chosen = ["Parking Lot", "Cab Booking", "Vending Machine"]
    for _ in range(4):
        assert {p["topic"] for p in loop("lld", "Easy", chosen, 3, chance)} == set(chosen)
    assert not told


def test_more_problems_than_topics_are_filled_from_other_topics_and_said_so(told):
    got = [p["topic"] for p in loop("system_design", "Easy", ["News Feed"], 4)]
    assert got[0] == "News Feed" and len(set(got)) == 4 and set(got) <= set(coding.topic_lists["system_design"])
    assert len(told) == 3 and "from another topic" in told[0]


def test_random_topics_do_not_repeat_a_design_and_nothing_is_said(told, monkeypatch):
    monkeypatch.setitem(db.topic_lists, "lld", db.topic_lists["lld"][:5])
    assert len({p["id"] for p in loop("lld", "Easy", [db.RANDOM], 5, "50")}) == 5 and not told


def test_a_coding_problem_never_comes_twice_in_one_interview(told, monkeypatch):
    """A topic with two problems, both seen before: they come again, then one from elsewhere."""
    rows = {s: db.add_problem("coding", "Tries", "Hard", f"## {s}\nb", "", "m") for s in ("a", "b", "c")}
    for slug, pid in rows.items():
        db.execute("UPDATE problems SET bank_slug = ? WHERE id = ?", slug, pid)
    monkeypatch.setattr(coding.bank, "for_pattern", lambda topic, difficulty, skip, limit: [{"slug": s} for s in ("a", "b") if s not in skip])
    monkeypatch.setattr(coding.bank, "any_slug", lambda difficulty, skip=(): next(s for s in rows if s not in skip))
    monkeypatch.setattr(coding.bank, "open_problem", lambda slug, topic="": rows[slug])
    monkeypatch.setattr(coding.bank, "with_examples", lambda slug, tests: tests)
    got = [p["bank_slug"] for p in loop("coding", "Hard", ["Tries"], 3)]
    assert sorted(got[:2]) == ["a", "b"] and got[2] == "c" and len(told) == 1


def test_unstarted_problems_are_reported_to_the_grader():
    r = FakeRouter()
    ctx = coding.prepare_interview("coding", "Easy", ["Arrays"], None, True, 40, r, count="3")
    ctx, history_, code, previous = coding.begin_attempt(ctx, "## Two Sum\nbody", r)
    sec, attempted, *_ = coding.interview_sections(ctx, "v1", history_)
    assert attempted == 1 and "PROBLEM 2 of 3: never started" in sec and "PROBLEM 3 of 3: never started" in sec


def test_history_says_which_problems_were_done_together():
    iid, pids = db.add_interview(0, 3), [problem("One"), problem("<b>Two</b>")]
    for pid in pids:
        db.finish_attempt(db.add_attempt(pid, "m", interview_id=iid), "Good.", 4)
    db.finish_interview_row(iid, "Good.", 3.5)
    page = history.attempts_view(pids[0])[0]
    assert "Problem 1 of 3 in one interview, 3.5/5 overall. The feedback is about the whole interview." in page
    assert f'<a href="#history/{pids[1]}">' in page and "<b>Two" not in page and f"#history/{pids[0]}" not in page
    db.close_attempt(db.add_attempt(pids[1], "m", "practice"))  # practised since: still known in the list
    table = history.load_table(0, "Newest first", "All", "All", "")[0]
    assert "problem 1 of 3 in an interview" in table and "problem 2 of 3 in an interview" in table

    alone = problem("Alone")
    db.finish_attempt(db.add_attempt(alone, "m", interview_id=db.add_interview(30, 1)), "Good.", 4)
    assert "in one interview" not in history.attempts_view(alone)[0]


def test_history_lists_attempts_in_pages_and_hides_empty_ones():
    pid = problem()
    for i in range(7):
        a = db.add_attempt(pid, "m")
        db.add_submission(a, f"code {i}", "Accepted 1/1")
    db.add_attempt(pid, "m")  # opened and left alone
    html1, info1, page, prev1, next1 = history.attempts_view(pid, 0)
    assert "Page 1 of 2" in info1 and "7 attempts" in info1 and html1.count('<details class="attempt"') == 5
    assert next1["interactive"] and not prev1["interactive"]
    html2, info2, page2, *_ = history.attempts_view(pid, 5)
    assert page2 == 1 and html2.count('<details class="attempt"') == 2


def test_history_attempt_shows_feedback_chat_and_code():
    pid = problem()
    a = db.add_attempt(pid, "m")
    db.save_messages(a, [{"role": "system", "content": "s"}, {"role": "user", "content": "hi\n\nMY NOTES AND CODE:\nint x;"}, {"role": "assistant", "content": "Why?#NOTES#secret"}])
    db.finish_attempt(a, "**No Hire**\n\n| A | 1 |\n|---|---|\n| B | 2 |\n\nOVERALL: 1/5", 1.0)
    html_, *_ = history.attempts_view(pid, 0)
    assert "No Hire" in html_ and "<table>" in html_ and "Why?" in html_ and "secret" not in html_ and ">int</span>" in html_ and "Graded 1/5" in html_


def test_bank_accepts_java_style_values_in_added_cases():
    from api import bank

    assert bank._value("new int[]{3,3}") == [3, 3]
    assert bank._value("[new int[]{3,3}, 6]") == [[3, 3], 6]
    assert bank._value("new int[][]{{1,2},{3}}") == [[1, 2], [3]]
    assert bank._value("[\"a {b}\", 'c', 5L]") == ["a {b}", "c", 5]
    assert bank._value("[1,2]") == [1, 2]


def test_parse_tests_keeps_a_case_whose_expected_value_is_still_empty():
    from api import runner

    assert runner.parse_tests("a(1) => 2\nb(2) =>\n// c(3) => 4") == [("a(1)", "2"), ("b(2)", "")]
    assert runner.parse_tests("a(1) => 2\n => 3\n=> 4\nb(2) => 5") == [("a(1)", "2"), ("", "3"), ("", "4"), ("b(2)", "5")]


def test_an_accepted_answer_stays_on_screen():
    """The page used to leave 1.8 s after Accepted, before the result could be read (PRA-003)."""
    assert not hasattr(coding, "leave_if_solved")
    assert "setTimeout(() => window.goBack()" not in Path(coding.__file__).read_text()