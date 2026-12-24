import time
from types import SimpleNamespace

import gradio as gr
import pytest

from api import db
from ui import coding
from utils.errors import APIError


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(coding.models, "assigned", lambda t: "sim" if t == "lld_sim" else "main")
    monkeypatch.setattr(coding.models, "grader_for", lambda s: "grader")


def test_no_model_is_contacted_before_the_page_opens():
    router = SimpleNamespace(get=lambda spec: pytest.fail(f"contacted {spec}"))
    coding.prepare_interview("lld", "Easy", "x", None, True, 30, router)


def test_a_stored_practice_problem_opens_without_asking_a_model_and_an_interview_asks_them_all_first():
    seen = []
    pid = db.add_problem("lld", "x", "Easy", "## Parking lot", "", "main")
    practice = coding.prepare_interview("lld", "Easy", "x", pid, False, 0, None)
    list(coding.generate_problem({**practice, "chat_model": "sim"}, "", None, SimpleNamespace(get=seen.append)))
    assert seen == []  # nothing has to be written, so nothing is waited for
    ctx = {**practice, "mode": "interview", "chat_model": "sim"}  # a timed LLD interview uses the simulator model and the grader
    out = list(coding.generate_problem(ctx, "", None, SimpleNamespace(get=seen.append)))
    assert sorted(seen) == ["grader", "main", "sim"]
    assert all(text == "## Parking lot" for text, _ in out)  # a stored problem keeps its real text on screen: no placeholder flashes first


def test_unreachable_model_explains_itself_and_frees_the_session():
    def get(spec):
        if spec == "grader":
            raise APIError("Can't reach the grader.")

    ctx = coding.prepare_interview("lld", "Easy", "x", None, False, 0, None)
    events = coding.generate_problem(ctx, "", None, SimpleNamespace(get=get))
    next(events)
    text, state = next(events)
    assert "could not start" in text and "Can't reach the grader." in text and state == ""
    with pytest.raises(gr.Error):
        next(events)


def test_unfinished_case_is_reported_instead_of_skipped():
    assert coding.unfinished_case("add(1, 2) => 3\nadd(2, 2) =>") == "Test case 2 is empty. Fill in its expected value, or delete it with the x."
    assert coding.unfinished_case("add(1, 2) => 3") == "" and coding.unfinished_case("") == ""
    assert coding.run_solution("class Solution {}", "add(1, 2) =>", {}).startswith("Test case 1 is empty")


def test_problem_extras_show_tags_and_earlier_solves():
    pid = db.add_problem("coding", "Arrays", "Easy", "Sum", "## Sum", "class Solution {}")
    first = db.add_attempt(pid, "m")
    ctx = {"attempt_id": first, "problem_id": pid}
    out = coding.problem_extras(ctx)
    assert "Already solved" not in out and "<summary>Tags</summary>" in out and "Arrays" in out
    db.add_submission(first, "code", "Accepted 5/5")
    second = db.add_attempt(pid, "m")
    out = coding.problem_extras({"attempt_id": second, "problem_id": pid})
    assert "Already solved" in out and "Previous attempts" not in out  # they live under the Submissions tab
    assert coding.problem_extras({}) == ""


def test_a_problem_still_to_be_written_first_clears_the_last_one():  # the page loader covers it until the text arrives
    ctx = coding.prepare_interview("lld", "Easy", "x", None, False, 0, None)
    first = next(coding.generate_problem(ctx, "", None, SimpleNamespace(get=lambda spec: None)))
    assert first[0] == ""


def test_a_reloaded_interview_goes_on_with_its_own_clock_and_a_closed_one_becomes_practice():
    ctx = coding.prepare_interview("coding", "Easy", "x", None, True, 30, None)
    iid = db.add_interview(30, 2)
    db.set_deadline(iid, time.time() + 600)
    pid = db.add_problem("coding", "x", "Easy", "## A", "", "main")
    db.close_attempt(db.add_attempt(pid, "main", interview_id=iid))
    second = db.add_attempt(pid, "main", interview_id=iid)
    now = coding.running_interview(second)
    assert (now["minutes"], now["planned"], now["index"]) == (30, 2, 2) and 590 < now["deadline"] - time.time() <= 600
    assert f"resume={second}" in coding.unfinished_html() and "minutes left" in coding.unfinished_html()
    assert coding.running_interview(db.add_attempt(pid, "main")) == {"minutes": 0, "grill": 0}  # an interview without a clock
    assert coding.running_interview(db.add_attempt(pid, "main", mode="practice")) is None and coding.running_interview(None) is None and ctx
    db.set_deadline(iid, time.time() - 3600)
    assert coding.running_interview(second) is None  # time ran out while the page was closed
