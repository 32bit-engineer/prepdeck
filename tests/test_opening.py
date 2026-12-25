"""How a problem opens: one event, and what a broken event tells the user."""
import asyncio
import json
import logging
import types

import gradio as gr
import pytest

from api import llm, db, users
from ui import account, coding, problems
from utils import errors


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(coding.models, "has_ai", lambda: True)
    router = types.SimpleNamespace(get=lambda spec: pytest.fail("a stored problem needs no model"), maybe=lambda spec: pytest.fail("a stored problem needs no model"))
    with gr.Blocks() as demo:
        coding.get_problem_solving_ui(demo, router).render()
    return demo


def handler(demo, name):
    return next(f for f in demo.fns.values() if f.name == name)


def test_a_stored_problem_opens_in_one_update(page):
    pid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\n\ntext", "class Solution {}", "m")
    event = handler(page, "open_stored")
    updates = list(event.fn(json.dumps({"problem": str(pid)}), "", ""))
    assert len(updates) == 1
    shown = {c.elem_id: v for c, v in updates[0].items() if getattr(c, "elem_id", None)}
    assert shown["session_state"] == "active" and shown["session_mode"] == "practice" and "Two Sum" in shown["problem_description"]
    assert set(updates[0]) <= set(event.outputs)
    assert account.guest_may(event.fn)  # a visitor may open problems, as before


def test_a_link_to_nothing_says_so(page):
    for message in ('{"problem": "999"}', '{"problem": ""}', "nonsense", '{"resume": "77"}'):
        with pytest.raises(gr.Error):
            list(handler(page, "open_stored").fn(message, "", ""))
    with pytest.raises(ValueError):
        problems.problem_id("999")


def test_a_broken_event_tells_nothing_about_the_inside(monkeypatch, caplog):
    monkeypatch.setattr(gr.Blocks, "call_function", gr.Blocks.call_function)
    errors.hook_failures()

    def broken():
        raise KeyError("secret_column")

    def refused():
        raise gr.Error("Pick a day.")

    with gr.Blocks() as demo:
        gr.Button().click(broken)
        gr.Button().click(refused)
    with caplog.at_level(logging.ERROR), pytest.raises(gr.Error) as said:
        asyncio.run(demo.call_function(0, []))
    assert said.value.message == errors.FAILED and "secret_column" in caplog.text
    with pytest.raises(gr.Error, match="Pick a day"):
        asyncio.run(demo.call_function(1, []))


@pytest.mark.parametrize("code, says", [(401, "refused the API key"), (404, "not allowed to use this model"), (429, "out of credit"), (500, "error \\(500\\)"), (None, "broke off")])
def test_a_refused_model_call_says_what_to_do_and_never_quotes_the_provider(monkeypatch, caplog, code, says):
    monkeypatch.setattr(gr.Blocks, "call_function", gr.Blocks.call_function)
    errors.hook_failures()

    class Refused(Exception):
        status_code = code

    def provider():
        raise Refused("Incorrect API key provided: sk-abcd1234")
        yield

    with gr.Blocks() as demo:
        gr.Button().click(lambda: list(llm.bounded(provider)))
    with caplog.at_level(logging.INFO), pytest.raises(gr.Error, match=says) as said:
        asyncio.run(demo.call_function(0, []))
    assert "sk-" not in said.value.message + caplog.text


def test_ending_an_interview_closes_it_once_and_then_grades(page, monkeypatch):
    pid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\n\ntext", "class Solution {}", "m")
    c = {"attempt_id": db.add_attempt(pid, "m"), "problem_id": pid, "type": "coding", "model": "m"}
    event = handler(page, "grade")

    def finish(*a, **k):
        yield "**Hire**"
        db.finish_attempt(c["attempt_id"], "x", 4)
    monkeypatch.setattr(coding, "finish_interview", finish)
    named = lambda out: {x.elem_id: v for x, v in out.items() if getattr(x, "elem_id", None)}
    first, *_, last = [named(o) for o in event.fn("d", "code", "", [], [], c, "")]
    assert first["session_state"] == "grading" and first["deadline"] == "" and first["send_btn"]["interactive"] is False and first["submit_btn"]["interactive"] is False
    assert last["session_state"] == "finished" and "#history/" in last["feedback_next"]

    def broken(*a, **k):
        raise KeyError("secret")
        yield
    monkeypatch.setattr(coding, "finish_interview", broken)
    outs = [named(o) for o in event.fn("d", "code", "", [], [], c, "")]
    assert outs[-1]["session_state"] == "finished" and "Grading failed" in outs[-1]["feedback"] and "secret" not in str(outs)


def test_an_empty_test_case_is_named():
    assert coding.unfinished_case("f(1) => 2\n => ") .startswith("Test case 2 is empty")
    assert coding.unfinished_case("f(1) =>").startswith("Test case 1 is empty")


def test_statements_from_the_bank_are_repaired():
    assert coding.bank.tidy("- `x`\nFollow-up: less than O(n2)?") == "- `x`\n\n**Follow-up:** less than O(n^2)?"


def shown(updates):
    return {c.elem_id: v for u in updates for c, v in u.items() if getattr(c, "elem_id", None)}


def value(update):
    return update["value"] if isinstance(update, dict) else update


def test_a_saved_attempt_goes_on_with_its_own_work(page):
    """Save and exit, then open the problem again: same attempt, code, language and test cases. "Again" starts afresh."""
    pid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\n\ntext", "class Solution {}", "m")
    aid = db.add_attempt(pid, "m", "practice", lang="python")
    ctx = {"attempt_id": aid, "problem_id": pid, "lang": "python"}
    coding.remember_tests("two_sum([1], 1) => [0]\n => ", ctx)
    assert db.get_attempt(aid)["tests"] == "two_sum([1], 1) => [0]"  # the empty case is not kept
    coding.exit_practice("mine = 1", "", [], ctx)
    opened = handler(page, "open_stored").fn
    for message in ({"problem": str(pid)}, {"resume": str(aid)}):
        got = shown(opened(json.dumps(message), "", ""))
        assert (value(got["attempt_ref"]), value(got["code"]), value(got["code_lang"]), value(got["tests_box"])) == (str(aid), "mine = 1", "python", "two_sum([1], 1) => [0]")
        coding.exit_practice("mine = 1", "", [], ctx)
    assert value(shown(opened(json.dumps({"problem": str(pid), "fresh": True}), "", ""))["attempt_ref"]) != str(aid)


def test_an_interview_that_has_ended_stays_ended(page):
    pid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\n\ntext", "class Solution {}", "m")
    aid = db.add_attempt(pid, "m", "interview")
    db.finish_attempt(aid, "fine", 4)
    with pytest.raises(gr.Error, match="ended"):
        list(handler(page, "open_stored").fn(json.dumps({"resume": str(aid)}), "", ""))
    with pytest.raises(ValueError):
        db.resume_attempt(aid)
    got = shown(handler(page, "open_stored").fn(json.dumps({"problem": str(pid)}), "", ""))  # practice of the same problem is a new attempt
    assert value(got["attempt_ref"]) != str(aid)
    a = db.get_attempt(aid)
    assert (a["mode"], a["status"], a["score"]) == ("interview", "finished", 4)


def test_every_language_of_an_attempt_keeps_its_code(page):
    pid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\n\ntext", "class Solution {}", "m")
    db.execute("UPDATE problems SET bank_slug = 'two-sum' WHERE id = ?", pid)
    ctx, bot, java, _ = coding.begin_attempt({"type": "coding", "problem_id": pid, "mode": "practice", "model": "m", "lang": "java"}, "text", None)
    router = type("NoModel", (), {"maybe": lambda *_: None})()
    switch = lambda ctx, code, lang: coding.switch_language(lang, code, "", ctx, bot, "text", router)
    drafts = lambda: db.drafts_of(db.get_attempt(ctx["attempt_id"]))
    coding.autosave(java, "", ctx)
    assert drafts() == {}  # the starter alone is not kept
    before = ctx
    ctx, starter, *_ = switch(ctx, "class Mine {}", "python")
    a = db.get_attempt(ctx["attempt_id"])
    assert (a["lang"], a["code"]) == ("python", starter)
    coding.autosave("mine = 1", "", ctx)
    coding.autosave("class Mine2 {}", "", before)  # a save from before the switch arrives late
    a = db.get_attempt(ctx["attempt_id"])
    assert (a["lang"], a["code"], drafts()) == ("python", "mine = 1", {"java": "class Mine2 {}", "python": "mine = 1"})
    coding.exit_practice("mine = 1", "", [], ctx)
    ctx, _, code, _ = coding.begin_attempt({"type": "coding", "problem_id": pid, "mode": "practice", "model": "m", "resume": ctx["attempt_id"]}, "text", None)
    assert code == "mine = 1"
    ctx, code, *_ = switch(ctx, code, "java")
    assert code == "class Mine2 {}"
    ctx, code, *_ = switch(ctx, java, "python")  # Reset code, then away: only the starter is left of the Java one
    assert code == "mine = 1" and drafts() == {"python": "mine = 1"}


def test_an_older_page_never_saves_over_newer_code(page):
    pid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\n\ntext", "class Solution {}", "m")
    db.execute("UPDATE problems SET bank_slug = 'two-sum' WHERE id = ?", pid)
    ask = {"type": "coding", "problem_id": pid, "mode": "practice", "model": "m", "lang": "java"}
    router = type("NoModel", (), {"maybe": lambda *_: None})()
    a, bot, *_ = coding.begin_attempt(ask, "text", None)
    aid = a["attempt_id"]
    stored = lambda: (lambda r: (r["lang"], r["code"], r["tests"]))(db.get_attempt(aid))
    again = lambda: coding.begin_attempt({**ask, "resume": aid}, "text", None)
    saved = lambda ctx, code: coding.autosave(code, "", ctx) != f"{aid} newer"
    assert saved(a, "A1")
    b, _, shown, _ = again()
    assert shown == "A1" and saved(b, "A1") and saved(a, "A2")  # B only looked: A goes on
    assert not saved(b, "B1") and stored()[1] == "A2"  # now B is the older one
    b, *_ = again()
    assert saved(b, "B2") and saved(b, "B3")
    assert not saved(a, "A3") and not saved(a, "")
    assert coding.remember_tests("f(1) => 1", a) == f"{aid} newer"
    assert coding.switch_language("python", "A3", "", a, bot, "text", router)[0] == coding.gr.skip()
    assert coding.exit_practice("A3", "", [], a)[1] == f"{aid} newer"
    out = list(coding.send_and_record("A3", "", [], [["hello?", None]], a, router=None))
    assert "another browser" in out[-1][1][-1][1]
    assert stored() == ("java", "B3", None) and db.get_attempt(aid)["status"] == "active"
    c, *_ = again()
    c, starter, *_ = coding.switch_language("python", "B3", "", c, bot, "text", router)  # only switched, typed nothing
    assert not saved(b, "B4") and saved(c, "mine = 1") and stored()[:2] == ("python", "mine = 1")
    d, *_ = again()  # a reload
    assert saved(d, "mine = 2") and coding.exit_practice("mine = 2", "", [], d) == ("", "")


def test_an_older_page_cannot_change_leave_or_end_an_interview(page):
    pid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\n\ntext", "class Solution {}", "m")
    db.execute("UPDATE problems SET bank_slug = 'two-sum' WHERE id = ?", pid)
    iid = db.add_interview(45, 2)
    aid = db.add_attempt(pid, "m", interview_id=iid)
    group = {"type": "coding", "problem_id": pid, "mode": "interview", "model": "m", "interview_id": iid, "planned": 2, "index": 1}
    opened = lambda: {**group, "attempt_id": aid, "lang": "java", "page": coding.uuid.uuid4().hex, "base": db.get_attempt(aid)["code"], "chat_rev": db.get_attempt(aid)["chat_rev"]}
    router = types.SimpleNamespace(get=lambda *_: pytest.fail("nothing is graded"), maybe=lambda *_: None)
    a = opened()
    assert coding.autosave("A1", "", a) == gr.skip()
    b = opened()
    assert coding.autosave("B1", "", b) == gr.skip() and coding.autosave("A2", "", a) == f"{aid} newer"
    assert list(coding.finish_interview("text", "A2", "", [], a, router=router)) == [coding.OLD_CODE]
    with pytest.raises(gr.Error, match="another browser"):
        coding.prepare_next(a, [], "A2", "", "", router)
    assert "another browser" in list(coding.send_and_record("A2", "", [], [["hello?", None]], a, router=None))[-1][1][-1][1]
    row = db.get_attempt(aid)
    assert (row["code"], row["status"], row["ended_at"]) == ("B1", "active", None) and not db.query("SELECT 1 FROM submissions")
    assert coding.save_code(b, "B2", end=True) and db.get_attempt(aid)["code"] == "B2"  # the newer page ends it
    assert coding.autosave("A3", "", a) == str(aid)  # ended, not "newer"


def test_when_time_is_up_two_out_of_date_pages_do_not_keep_an_interview_from_its_grade(page, monkeypatch):
    """One browser has the newer chat, the other the newer code: neither may end it, so what is stored is graded."""
    pid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\n\ntext", "class Solution {}", "m")
    iid, past = db.add_interview(45, 1), coding.time.time() - 1
    db.set_deadline(iid, past)
    aid = db.add_attempt(pid, "m", interview_id=iid)
    base = {"type": "coding", "problem_id": pid, "attempt_id": aid, "mode": "interview", "model": "m", "lang": "java", "interview_id": iid, "planned": 1, "minutes": 45, "deadline": past, "chat_rev": 0, "base": db.get_attempt(aid)["code"]}
    a, b, seen, booked = {**base, "page": "a"}, {**base, "page": "b"}, {}, []

    class Grader:
        def end_interview(self, description, history, *_, code, **__):
            seen.update(code=code, said=[m["content"] for m in history if m["role"] == "user"])
            yield "OVERALL: 4/5"
    router = types.SimpleNamespace(get=lambda *_: Grader(), maybe=lambda *_: None)
    monkeypatch.setattr(coding.jobs, "book", lambda i, when: booked.append(i))
    assert coding.save_chat(a, [{"role": "user", "content": "from A"}]) and coding.save_code(b, "code of B")
    for ctx in (a, b):
        assert "Time is up" in list(coding.finish_interview("text", "older", "", [], ctx, router=router))[-1]
    assert booked == [aid, aid] and db.is_open(aid)
    coding.grade_stored(aid, router)
    assert seen["code"] == "code of B" and seen["said"][0] == "from A" and "code of B" in seen["said"][1] and db.get_attempt(aid)["score"] == 4
    for code, score in (("typed, never sent", 4), ("", None)):  # only code, and nothing at all
        aid2 = db.add_attempt(pid, "m", interview_id=iid)
        db.touch(aid2, code, "java", "")
        coding.grade_stored(aid2, router)
        assert db.get_attempt(aid2)["score"] == score and db.get_attempt(aid2)["feedback"]
    a["deadline"] = coding.time.time() + 600
    assert coding.out_of_date(a, coding.OLD_CHAT) == coding.OLD_CHAT and len(booked) == 2


def test_an_older_page_goes_to_the_next_round_only_when_the_other_does_not(page, monkeypatch):
    pid = db.add_problem("ade", "Orders", "Medium", "text", "", "m")
    monkeypatch.setattr(coding.ade, "round_of", lambda ctx: "warmup")
    monkeypatch.setattr(coding, "prepare_build", lambda ctx: "build")
    for other_goes_on in (False, True):
        iid = db.add_interview(45, 3)
        aid = db.add_attempt(pid, "m", interview_id=iid)
        old = {"type": "ade", "problem_id": pid, "attempt_id": aid, "mode": "interview", "model": "m", "interview_id": iid, "index": 1, "planned": 3, "deadline": coding.time.time() - 1, "chat_rev": 0, "base": "", "page": "old"}
        assert db.save_messages(aid, [{"role": "user", "content": "newer"}], "new")
        monkeypatch.setattr(coding.time, "sleep", lambda s: db.close_attempt(aid) if other_goes_on else None)
        if other_goes_on:
            with pytest.raises(gr.Error, match="another browser"):
                coding.prepare_next(old, [], "", "", "", None)
        else:
            assert coding.prepare_next(old, [], "", "", "", None) == "build"
        assert [m["content"] for m in db.query("SELECT content FROM messages WHERE attempt_id = ?", aid)] == ["newer"]


def test_nothing_changes_an_interview_after_it_was_ended(page):
    pid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\n\ntext", "class Solution {}", "m")
    ctx = {"type": "coding", "problem_id": pid, "attempt_id": db.add_attempt(pid, "m"), "model": "m", "lang": "java", "mode": "interview"}
    said, seen = [{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}], {}

    class Grader:
        def end_interview(self, *a, code):
            coding.autosave("typed while it is graded", "", ctx)
            seen["code"] = code
            yield "OVERALL: 4/5"
    router = type("Router", (), {"get": lambda *_: Grader(), "maybe": lambda *_: None})()
    end = lambda: list(coding.finish_interview("text", "the last save", "", said, ctx, router=router))
    stored = lambda: (db.get_attempt(ctx["attempt_id"]), db.query("SELECT role, content FROM messages"), db.query("SELECT code, verdict FROM submissions"))
    coding.remember_tests("f(1) => 1", ctx)
    end()
    before = stored()
    assert before[0]["code"] == seen["code"] == "the last save" and before[0]["score"] == 4
    assert coding.autosave("later", "", ctx) == str(ctx["attempt_id"])  # the page of another browser is told that nothing is saved any more
    assert coding.autosave("", "", ctx) == str(ctx["attempt_id"])
    out = list(coding.send_and_record("later", "", said, [["hello?", None]], ctx, router=router))
    assert "has ended" in out[-1][1][-1][1] and out[-1][0] == said
    coding.switch_language("python", "later", "", ctx, said, "text", router)
    coding.remember_tests("f(2) => 2", ctx)
    db.save_messages(ctx["attempt_id"], [{"role": "user", "content": "later"}])
    assert not db.add_submission(ctx["attempt_id"], "later", "Accepted 1/1", "java")
    assert not db.set_lang(ctx["attempt_id"], "cpp")
    assert "already ended" in end()[0]
    assert stored() == before and db.get_problem(pid)["tests"] == "f(1) => 1"


def test_an_interview_that_could_not_be_graded_goes_on():
    pid = db.add_problem("coding", "Arrays", "Easy", "text", "class Solution {}", "m")
    ctx = {"type": "coding", "problem_id": pid, "attempt_id": db.add_attempt(pid, "m"), "model": "m", "lang": "java", "mode": "interview"}

    def get(*_):
        raise coding.APIError("no answer")
    list(coding.finish_interview("text", "mine", "", [], ctx, router=type("Router", (), {"get": get})()))
    assert coding.autosave("mine, longer", "", ctx) != str(ctx["attempt_id"])
    assert db.get_attempt(ctx["attempt_id"])["code"] == "mine, longer"


def test_the_score_at_the_top_is_the_whole_interviews(page, monkeypatch):
    pid, iid = db.add_problem("coding", "Arrays", "Easy", "## Two Sum\n\ntext", "class Solution {}", "m"), db.add_interview(45, 2)
    c = {"attempt_id": db.add_attempt(pid, "m", interview_id=iid), "problem_id": pid, "interview_id": iid, "planned": 2, "index": 2, "type": "coding", "model": "m"}

    def finish(*a, **k):
        yield "**No Hire**"
        db.finish_attempt(c["attempt_id"], "x", 1)
        db.finish_interview_row(iid, "x", 2.5)
    monkeypatch.setattr(coding, "finish_interview", finish)
    *_, last = handler(page, "grade").fn("d", "code", "", [], [], c, "")
    assert any("2.5 out of 5" in str(v) for v in last.values())


def test_after_a_review_the_codebase_is_what_can_be_practised(page, monkeypatch):
    build, review = (db.add_problem("ade", t, "Easy", f"## {t}", "", "m") for t in ("Build", "Review"))
    c = {"attempt_id": db.add_attempt(review, "m"), "problem_id": review, "interview_id": 1, "planned": 3, "index": 3, "type": "ade", "model": "m"}
    monkeypatch.setattr(coding.debrief, "rounds", lambda iid: {"build": {"problem_id": build}})
    monkeypatch.setattr(coding.ade, "round_of", lambda ctx: "review")

    def finish(*a, **k):
        yield "x"
        db.finish_attempt(c["attempt_id"], "x", 3)
    monkeypatch.setattr(coding, "finish_interview", finish)
    *_, last = handler(page, "grade").fn("d", "code", "", [], [], c, "")
    after = next(v for k, v in last.items() if k.elem_id == "feedback_next")
    assert f'href="/problem/{build}">Practice' in after and f"#history/{review}" in after
