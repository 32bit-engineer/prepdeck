import datetime as dt
import json
import re
from pathlib import Path

import pytest

from api import bank, db, plan, reset, sprints
from tests.test_plan import MON, brief, model, reply
from ui import plan as plan_ui

ROOT = Path(__file__).resolve().parent.parent
GOOD = {k: {"score": 4, "summary": "Fine.", "went_well": ["a"], "went_wrong": ["b"], "improve": ["c"]} for k in sprints.REVIEWERS}


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))


def made(n=20, **over):
    items = [{"kind": "practice", "type": "coding", "topic": "Sliding Window", "difficulty": "Easy", "count": n}]
    plan.create(brief(**{"minutes": 60, **over}), model(reply(items)), MON)
    return sprints.build(plan.current(), plan.tasks())


def finish(task, status="done"):
    plan.finish(task["id"], status, MON)


def test_a_sprint_is_one_week_of_study_time():
    s = made()
    capacity = 6 * 60  # six study days of an hour
    assert len(s) > 1 and all(x["minutes"] <= capacity for x in s)
    assert [x["n"] for x in s] == list(range(1, len(s) + 1))
    assert sum(len(x["tasks"]) for x in s) == len(plan.tasks()) and all(x["start"] <= x["end"] for x in s)


def test_a_task_longer_than_a_week_still_gets_its_own_sprint():
    s = made(n=4, weekdays=plan.WEEKDAYS[:1], minutes=30)  # a week is 30 minutes, a task is 30 or 45
    assert len(s) == 4 and all(len(x["tasks"]) == 1 for x in s)


def test_performance_counts_what_happened():
    s = made()[0]
    for i, t in enumerate(s["tasks"][:3]):
        finish(t, "struggled" if i == 2 else "done")
    p = sprints.performance(sprints.build(plan.current(), plan.tasks())[0])
    assert (p["solved"], p["struggled"]) == (2, 1) and p["finished"] >= 3
    assert 0 < p["score"] < 100


def test_nothing_done_is_zero_and_everything_clean_is_a_hundred():
    s = made()[0]
    assert sprints.performance(s)["score"] == 0
    for t in s["tasks"]:
        finish(t)
    assert sprints.performance(sprints.build(plan.current(), plan.tasks())[0])["score"] == 100
    assert sprints.state(sprints.build(plan.current(), plan.tasks())[0], MON) == "done"


def test_rating_blends_performance_and_the_two_reviewers():
    perf = {"score": 100}
    assert sprints.rating(perf, None) == {"stars": 5.0, "reviewed": False, "label": "Outstanding"}
    both = {"product_owner": {"score": 1}, "engineering_lead": {"score": 1}}
    r = sprints.rating(perf, both)  # 0.5 * 5 + 0.25 + 0.25
    assert r["reviewed"] and r["stars"] == 3.0 and r["label"] == "Solid"
    assert sprints.rating({"score": 0}, {"product_owner": {"score": 5}, "engineering_lead": {"score": 5}})["stars"] == 2.5


def test_parse_keeps_only_what_can_be_shown_and_needs_both_reviewers():
    raw = {"product_owner": {"score": 9, "summary": "x" * 999, "went_well": ["a"] * 9, "went_wrong": "nope", "improve": []}, "engineering_lead": {"score": 2.5}}
    out = sprints.parse("Here you go: " + json.dumps(raw))
    assert out["product_owner"]["score"] == 5 and len(out["product_owner"]["summary"]) == 300 and len(out["product_owner"]["went_well"]) == 4
    assert out["product_owner"]["went_wrong"] == [] and out["engineering_lead"]["score"] == 2.5
    for bad in ("no json", json.dumps({"product_owner": GOOD["product_owner"]}), json.dumps({**GOOD, "engineering_lead": {"score": True}})):
        with pytest.raises(ValueError):
            sprints.parse(bad)


def test_a_review_is_kept_and_reads_the_real_tasks():
    s = made()[0]
    finish(s["tasks"][0])
    seen = []
    sprints.review(model(json.dumps(GOOD), seen=seen), 1, MON)
    text = seen[0][1]["content"] + seen[0][0]["content"]
    assert s["tasks"][0]["title"] in text and "[done]" in text and "Product Owner" in text and "Engineering Lead" in text
    saved = sprints.reviews()[1]
    assert saved["reviews"]["product_owner"]["score"] == 4 and saved["rating"]["reviewed"] and saved["finished"] == 1


def test_a_sprint_with_nothing_done_is_not_reviewed():
    made()
    with pytest.raises(ValueError, match="Finish at least one"):
        sprints.review(model("{}"), 1, MON)
    with pytest.raises(ValueError, match="no longer exists"):
        sprints.review(model("{}"), 99, MON)


def test_an_unusable_reply_is_tried_twice_then_reported():
    finish(made()[0]["tasks"][0])
    with pytest.raises(ValueError, match="couldn't be used"):
        sprints.review(model("nonsense", "still nonsense"), 1, MON)
    assert sprints.reviews() == {}
    sprints.review(model("nonsense", json.dumps(GOOD)), 1, MON)
    assert 1 in sprints.reviews()


def test_a_new_or_deleted_plan_and_a_reset_clear_the_reviews():
    finish(made()[0]["tasks"][0])
    sprints.review(model(json.dumps(GOOD)), 1, MON)
    plan.delete(plan.current()["id"])
    assert sprints.reviews() == {}
    finish(made()[0]["tasks"][0])
    sprints.review(model(json.dumps(GOOD)), 1, MON)
    reset.reset(["plan"])
    assert sprints.reviews() == {}


def test_the_plan_page_shows_sprints_with_problem_names_that_open_the_canvas(monkeypatch):
    if not bank.count():
        pytest.skip("no problem bank here")  # the task names link to bank problems
    s = made()[0]
    finish(s["tasks"][0])
    page = plan_ui.plan_html(MON)
    assert "Sprint 1" in page and "Current sprint" in page and "Review my progress so far" in page
    assert re.search(r'<a class="task-link"[^>]*href="/problem/[^"]+"', page)  # the name itself is a link into the coding canvas
    sprints_ = sprints.build(plan.current(), plan.tasks())
    db.execute("INSERT INTO sprint_reviews (n, created, finished, data) VALUES (1, 0, 1, ?)", json.dumps({"reviews": GOOD, "performance": sprints.performance(sprints_[0]), "rating": {}}))
    page = plan_ui.plan_html(MON)
    assert "Product Owner" in page and "Engineering Lead" in page and "What went wrong" in page and "How to improve" in page


def test_practice_is_never_guarded_but_a_running_interview_is():
    bridge, routing = (ROOT / "ui/assets/bridge.js").read_text(), (ROOT / "ui/assets/routing.js").read_text()
    assert bridge.count('#session_mode textarea') == 1 and routing.count('#session_mode textarea') >= 1  # both guards ask which mode is open
    assert (bridge + routing).count('"practice"') >= 2
    assert 'elem_id="session_mode"' in (ROOT / "ui/coding.py").read_text()


def test_a_task_that_names_a_pattern_opens_the_next_unsolved_problem(monkeypatch):
    from api import bank
    from resources.data import topic_lists
    plan.create(brief(), model(reply([{"kind": "practice", "type": "coding", "topic": "Sliding Window", "difficulty": "Medium", "count": 1}, {"kind": "practice", "type": "lld", "topic": topic_lists["lld"][0], "difficulty": "Easy", "count": 1}])), MON)
    coding, lld = plan.tasks()[0], plan.tasks()[1]
    calls = []
    monkeypatch.setattr(bank, "solved", lambda: {"done-one": [1]})
    monkeypatch.setattr(bank, "for_pattern", lambda name, level, skip, limit: calls.append((name, level, skip)) or ([{"slug": "next-one"}] if level == "Easy" else []))
    plan.db.execute("UPDATE plan_tasks SET data = ? WHERE id = ?", json.dumps({"type": "coding", "topic": "Sliding Window", "difficulty": "Medium"}), coding["id"])
    assert plan.next_problem(coding["id"]) == "next-one"
    assert [c[1] for c in calls] == ["Medium", "Easy"] and calls[0][2] == {"done-one"}  # its own difficulty first, then the nearest
    assert plan.next_problem(lld["id"]) is None and plan.next_problem(9999) is None  # no bank problem for design tasks
    monkeypatch.setattr(bank, "for_pattern", lambda *a: [])
    assert plan.next_problem(coding["id"]) is None


def test_a_sprint_that_has_not_started_gets_no_rating():
    later = {**made()[0], "start": "2999-01-01", "end": "2999-01-07"}
    later["tasks"] = [{**t, "status": "struggled" if n == 0 else "todo"} for n, t in enumerate(later["tasks"])]
    assert "min planned" in plan_ui.sprint_html(later, None, MON) and "Rough sprint" not in plan_ui.sprint_html(later, None, MON)
    assert "Rough sprint" in plan_ui.sprint_html({**later, "start": MON.isoformat()}, None, MON)
