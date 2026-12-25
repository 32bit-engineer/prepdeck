import datetime as dt
import json
import random
import time
from types import SimpleNamespace

import pytest

from api import db, learn, plan
from ui import coding, quiz
from utils.errors import APIError

MON = dt.date(2026, 12, 14)
DAYS = plan.WEEKDAYS[:6]


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))


def brief(**over):
    return {"name": "Road to SDE 2", "role": "SDE 2", "levels": dict.fromkeys(plan.AREAS, "some"), "days": 30, "minutes": 90, "weekdays": DAYS, **over}


def reply(items, summary="You'll get there."):
    return json.dumps({"summary": summary, "phases": [{"title": "Foundations", "goal": "Basics", "items": items}]})


DSA = [{"kind": "practice", "type": "coding", "topic": "Sliding Window", "difficulty": "Easy", "count": 6}, {"kind": "quiz", "category": "dsa", "count": 2}]


def model(*replies, seen=None):
    queue = list(replies)

    def get_text(messages, **kwargs):
        if seen is not None:
            seen.append(messages)
        yield queue.pop(0)

    return SimpleNamespace(get_text=get_text)


@pytest.fixture(autouse=True)
def no_bank(tmp_path, monkeypatch):
    monkeypatch.setenv("BANK_DB", str(tmp_path / "no-bank.db"))


def make(days=30, minutes=90, items=DSA):
    plan.create(brief(days=days, minutes=minutes), model(reply(items)), MON)
    return plan.tasks()


def test_plan_is_laid_out_on_study_days_only():
    tasks = make(items=[{**DSA[0], "count": 40}])
    dates = [dt.date.fromisoformat(t["day"]) for t in tasks]
    assert len(tasks) == 40 and dates == sorted(dates)
    assert dates[0] == MON and all(d.weekday() != 6 for d in dates)


@pytest.mark.parametrize("over", [{"name": " "}, {"role": ""}, {"levels": {}}, {"levels": dict.fromkeys(plan.AREAS, "skip")}, {"days": 0}, {"days": "soon"}, {"minutes": 5}, {"weekdays": []}, {"days": 1, "weekdays": ["Sun"]}])
def test_nothing_is_sent_to_the_model_until_the_input_is_sufficient(over):
    seen = []
    with pytest.raises(ValueError):
        plan.create(brief(**over), model(reply(DSA), seen=seen), MON)
    assert not seen and plan.current() is None


def test_what_the_user_says_reaches_the_model():
    seen = []
    plan.create(brief(notes="I freeze on graph questions", companies="Uber"), model(reply(DSA), seen=seen), MON)
    prompt = seen[0][1]["content"]
    assert "I freeze on graph questions" in prompt and "Uber" in prompt and "SDE 2" in prompt
    assert plan.current()["goal"] == "Road to SDE 2"


def test_only_things_the_app_can_track_survive():
    items = [*DSA, {"kind": "practice", "type": "coding", "topic": "Astrology", "difficulty": "Easy"}, {"kind": "read", "key": "../../etc/passwd"}, {"kind": "quiz", "category": "cooking"}, "junk"]
    out = plan.parse_outline("Here you go:\n```json\n" + reply(items) + "\n```")
    assert out["phases"][0]["items"] == DSA


def test_an_unusable_reply_is_retried_once_then_reported():
    plan.create(brief(), model("sorry, no", reply(DSA)), MON)
    assert plan.current()
    plan.delete(plan.current()["id"])
    with pytest.raises(ValueError, match="didn't return a plan"):
        plan.create(brief(), model("no", "still no"), MON)
    assert plan.current() is None


def test_a_delete_from_an_old_tab_leaves_the_plan_that_replaced_it():
    plan.create(brief(), model(reply(DSA)), MON)
    shown, old = plan.current()["id"], plan.tasks()[0]["id"]
    plan.create(brief(), model(reply(DSA)), MON)
    with pytest.raises(ValueError, match="another tab"):
        plan.delete(shown)
    for press in (lambda: plan.finish(old, "done", MON), lambda: plan.finish(old, "struggled", MON), lambda: plan.undo(old, MON), lambda: plan.task(old)):
        with pytest.raises(plan.Replaced):
            press()
    assert all(t["status"] == "todo" for t in plan.tasks())
    assert plan.current() and plan.tasks()


def test_renaming_keeps_every_task_where_it_was():
    before = make()
    plan.update("Atlassian or bust", 90, DAYS, MON)
    assert plan.current()["goal"] == "Atlassian or bust" and plan.tasks() == before


def test_less_time_a_day_spreads_the_work_out():
    before = make(items=[{**DSA[0], "count": 30}])
    plan.update("x", 30, DAYS, MON)
    assert max(t["day"] for t in plan.tasks()) > max(t["day"] for t in before)


def test_ai_adjustment_replaces_only_what_is_left():
    first = make()[0]
    plan.finish(first["id"], "done", MON)
    seen = []
    plan.adjust("more system design", model(reply([{"kind": "practice", "type": "system_design", "topic": "URL Shortener", "difficulty": "Easy", "count": 2}]), seen=seen), MON)
    tasks = plan.tasks()
    assert [t["status"] for t in tasks] == ["done", "todo", "todo"] and tasks[0]["id"] == first["id"]
    assert {t["data"]["type"] for t in tasks[1:]} == {"system_design"}
    assert "more system design" in seen[0][1]["content"] and first["title"] in seen[0][1]["content"]


def test_a_failed_adjustment_leaves_the_plan_alone():
    before = make()
    with pytest.raises(ValueError):
        plan.adjust("shorter", model("nope", "nope"), MON)
    assert plan.tasks() == before


def test_solved_problems_come_back_for_revision_at_growing_gaps():
    a = db.add_attempt(db.add_problem("coding", "Sliding Window", "Easy", "## Max Average", "", "m"), "m")
    db.add_submission(a, "code", "Accepted 9/9")
    now = time.time()
    assert plan.due_for_revision(now + 2 * 86400) == []
    assert [x["title"] for x in plan.due_for_revision(now + 4 * 86400)] == ["Max Average"]
    db.execute("UPDATE submissions SET created_at = created_at - ?", 10 * 86400)
    db.add_submission(a, "code", "Accepted 9/9")
    assert plan.due_for_revision(now + 4 * 86400) == []
    assert plan.due_for_revision(now + 8 * 86400)


def test_missed_days_move_the_work_to_today():
    before = make()
    later = MON + dt.timedelta(9)
    assert plan.sync(later) > 0
    after = plan.tasks()
    assert [t["id"] for t in after] == [t["id"] for t in before]
    assert min(t["day"] for t in after) == later.isoformat()
    assert plan.sync(later) == 0
    assert plan.moved_today(later) > 0  # still shown after another page did the sync
    assert plan.moved_today(later + dt.timedelta(1)) == 0


def test_getting_stuck_adds_an_easier_problem_next_and_a_retry_later():
    first = make()[0]
    plan.finish(first["id"], "struggled", MON)
    revision = [t for t in plan.tasks() if t["title"].startswith("Revise")]
    assert [t["kind"] for t in revision] == ["quiz", "practice", "practice"]
    assert all(t["day"] > MON.isoformat() for t in revision)
    assert revision[0]["day"] == (MON + dt.timedelta(1)).isoformat()


def test_a_graded_interview_ticks_off_its_task_and_a_low_score_means_revision():
    first = make()[0]
    d = first["data"]
    pid = db.add_problem(d["type"], d["topic"], d["difficulty"], "## X", "", "m")
    db.finish_attempt(db.add_attempt(pid, "m"), "feedback", 2.0)
    plan.sync(MON)
    assert next(t for t in plan.tasks() if t["id"] == first["id"])["status"] == "struggled"
    count = len(plan.tasks())
    plan.sync(MON)
    assert len(plan.tasks()) == count  # the same attempt is never counted twice


def test_an_unfinished_interview_does_not_count():
    d = make()[0]["data"]
    db.add_attempt(db.add_problem(d["type"], d["topic"], d["difficulty"], "## X", "", "m"), "m")
    plan.sync(MON)
    assert all(t["status"] == "todo" for t in plan.tasks())


def test_reading_an_article_ticks_off_one_task():
    make(items=[{"kind": "read", "key": "solid/open-closed"}, *DSA])
    t = next(t for t in plan.tasks() if t["kind"] == "read")
    plan.log("read", t["data"]["key"])
    plan.sync(MON)
    assert [x["id"] for x in plan.tasks() if x["status"] == "done"] == [t["id"]]


def test_activity_and_streak():
    now = time.time()
    plan.log("read", "solid/open-closed")
    plan.log("read", "solid/open-closed")
    plan.log("quiz", "dsa", 0.7)
    days = plan.daily()
    today = dt.date.fromtimestamp(now)
    assert days[today.isoformat()] == {"read": 1, "quiz": 1}
    assert plan.streak(days, today) == 1
    assert plan.streak(days, today + dt.timedelta(1)) == 1
    assert plan.streak(days, today + dt.timedelta(2)) == 0


def test_question_bank_is_well_formed():
    assert set(quiz.BANK) == set(plan.QUIZZES)
    for rows in quiz.BANK.values():
        assert len(rows) >= quiz.ROUND
        for text, right, wrong, why in rows:
            assert text and why and len({right, *wrong}) == 4


def test_a_full_quiz_round_is_scored_and_recorded_once():
    msg = lambda act, key="": json.dumps({"act": act, "key": key})
    state = quiz.step(None, msg("start", "hld"), random.Random(1))
    for _ in range(quiz.ROUND):
        state = quiz.step(state, msg("answer", state["questions"][state["i"]]["answer"]))
        state = quiz.step(state, msg("answer", 0))  # a second click on the same question changes nothing
        state = quiz.step(state, msg("next"))
    state = quiz.step(state, msg("next"))
    assert state["correct"] == quiz.ROUND
    assert state["done"]
    assert db.query("SELECT key, score FROM activity WHERE kind = 'quiz'") == [{"key": "hld", "score": 1.0}]
    assert plan.xp() == 10 * quiz.ROUND
    assert plan.daily()[dt.date.today().isoformat()] == {"quiz": 1}  # single answers stay out of the year of activity


def test_playbook_articles_exist():
    for slug, _ in learn.CATALOG[0][3]:
        assert len(learn.page(f"playbook/{slug}")) > 500


def _router(chunks, calls):
    def get_problem(*args):
        calls.append(1)
        yield from chunks
    return SimpleNamespace(get=lambda spec: SimpleNamespace(get_problem=get_problem))


def test_retry_uses_the_stored_statement_without_calling_the_model():
    pid = db.add_problem("lld", "Parking Lot", "Easy", "## Parking lot", "", "m")
    calls = []
    out = list(coding.problem_text({"problem_id": pid}, "", None, _router(["no"], calls)))
    assert out == ["## Parking lot"] and not calls


@pytest.mark.parametrize("stored", ["", "Writing your problem..."])
def test_retry_regenerates_once_if_the_statement_was_never_saved(stored):
    pid = db.add_problem("lld", "Parking Lot", "Easy", stored, "", "m")
    ctx = {"problem_id": pid, "type": "lld", "topic": "Parking Lot", "difficulty": "Easy", "model": "m"}
    calls = []
    list(coding.problem_text(ctx, "", None, _router(["## Fresh statement"], calls)))
    assert db.get_problem(pid)["statement"] == "## Fresh statement"
    list(coding.problem_text(ctx, "", None, _router(["no"], calls)))
    assert len(calls) == 1


def test_an_empty_reply_is_an_error_instead_of_a_saved_problem():
    ctx = {"problem_id": None, "type": "lld", "topic": "Parking Lot", "difficulty": "Easy", "model": "m"}
    with pytest.raises(APIError):
        list(coding.problem_text(ctx, "", None, _router([], [])))


def _msg(act, key=""):
    return json.dumps({"act": act, "key": key})


def test_survival_ends_after_three_wrong_answers():
    state = quiz.step(None, _msg("start", "survival"), random.Random(2))
    for _ in range(quiz.LIVES):
        q = state["questions"][state["i"]]
        state = quiz.step(state, _msg("answer", (q["answer"] + 1) % 4))
        state = quiz.step(state, _msg("next"))
    assert state["done"] and state["answered"] == quiz.LIVES


def test_rematch_holds_exactly_the_questions_last_answered_wrong():
    assert quiz.step(None, _msg("start", "rematch")) is None
    state = quiz.step(None, _msg("start", "dsa"), random.Random(3))
    q = state["questions"][0]
    quiz.step(state, _msg("answer", (q["answer"] + 1) % 4))
    assert quiz.missed() == [q["id"]]
    again = quiz.step(None, _msg("start", "rematch"))
    quiz.step(again, _msg("answer", again["questions"][0]["answer"]))
    assert quiz.missed() == []


def test_daily_challenge_is_the_same_set_all_day():
    first, second = quiz.start("daily", random.Random(1)), quiz.start("daily", random.Random(9))
    assert [q["id"] for q in first["questions"]] == [q["id"] for q in second["questions"]]


@pytest.mark.parametrize("points,name,to_go", [(0, "Intern", 300), (299, "Intern", 1), (300, "SDE 1", 600), (7500, "Principal Engineer", 0), (99999, "Principal Engineer", 0)])
def test_career_ladder(points, name, to_go):
    r = plan.rank(points)
    assert (r["name"], r["to_go"]) == (name, to_go)


def test_a_tick_given_by_hand_can_be_taken_back():
    plan.create(brief(), model(reply(DSA)), MON)
    before = [(t["id"], t["status"]) for t in plan.tasks()]
    first = plan.tasks()[0]["id"]
    for how in ("done", "struggled"):  # the second also adds revision tasks, which go again
        plan.finish(first, how, MON)
        assert plan.undo(first, MON)
        assert sorted((t["id"], t["status"]) for t in plan.tasks()) == sorted(before)
    plan.finish(first, "done", MON, ref="attempt:1")  # the app saw the work: the next sync would only tick it again
    assert not plan.undo(first, MON)


def test_a_running_quiz_survives_a_reload_and_ends_with_the_round():
    state = quiz.step(None, _msg("start", "dsa"), random.Random(3))
    state = quiz.step(state, _msg("answer", state["questions"][0]["answer"]))
    state = quiz.step(state, _msg("next"))
    quiz.keep(state)
    assert "Question 2 of 10, 1 right so far" in quiz.home_html()  # what a fresh page shows
    assert quiz.step(None, _msg("resume")) == state
    quiz.keep({**state, "done": True})
    assert quiz.kept() is None and "Continue" not in quiz.home_html()


def test_a_pattern_quiz_open_in_two_tabs_goes_on_and_promises_no_rematch():
    start = json.dumps({"act": "start", "key": "pq:" + next(iter(quiz.PATTERNS))})
    old = quiz.play(None, start)
    new = quiz.play(old, start)  # another tab starts it again
    assert old["id"] != new["id"] and quiz.play(old, json.dumps({"act": "answer", "key": "0"})) == new
    lost = {**new, "done": True, "answered": 5, "correct": 0}
    assert "Rematch" not in quiz.quiz_html(lost) and "Rematch" in quiz.quiz_html({**lost, "mode": "daily"})


def test_bringing_a_long_plan_up_to_date_takes_a_few_queries(monkeypatch):
    make(items=[{**DSA[0], "count": 60}, *DSA[1:]])
    asked, query = [], db.query
    monkeypatch.setattr(db, "query", lambda *a, **k: asked.append(a) or query(*a, **k))
    plan.sync(MON)
    assert len(asked) < 12
