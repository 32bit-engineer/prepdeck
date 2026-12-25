"""Rapid writes, retries, reloads and second tabs: what is stored has to stay whole. Most of these failed before api/db.py had transaction()."""

import asyncio
import datetime as dt
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from api import auth, bank, db, design, lists, plan, saved, users
from tests.test_interview_flow import FakeRouter, fake_llm
from ui import coding, quiz, voice
from ui import history as history_page
from utils.errors import APIError

SYSTEM = {"role": "system", "content": "rules"}


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    db.query("SELECT 1")  # the tables, before threads meet the file


def together(fn, n=8):
    """n calls at the same moment -> their results, exceptions included."""
    gate = threading.Barrier(n)

    def one(i):
        gate.wait()
        try:
            return fn(i)
        except Exception as e:
            return e
    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(one, range(n)))


def interview(count="1", router=None):
    ctx = coding.prepare_interview("coding", "Easy", ["Arrays"], None, True, 40, router or FakeRouter(), count=count)
    return coding.begin_attempt(ctx, "## Two Sum\nbody", router or FakeRouter())


def reopened(ctx, mode="interview"):
    """The same attempt, loaded by another browser (or after a reload)."""
    return coding.begin_attempt({**ctx, "mode": mode, "resume": ctx["attempt_id"]}, "## Two Sum\nbody", FakeRouter())


def chat():
    return [m["content"] for m in db.query("SELECT content FROM messages ORDER BY id")]


class Slow(FakeRouter):
    """A grader that waits until it is told to go on."""

    def __init__(self, fail=False):
        super().__init__()
        self.go, self.calls, self.fail = threading.Event(), 0, fail

    def get(self, spec):
        llm = fake_llm()

        def end_interview(*a, **k):
            self.calls += 1
            yield "Reading..."
            assert self.go.wait(10)
            if self.fail:
                raise RuntimeError("the model broke")
            yield "Fine.\nOVERALL: 4/5"
        llm.end_interview = end_interview
        return llm


def until(true, seconds=5):
    end = time.time() + seconds
    while not true() and time.time() < end:
        time.sleep(0.01)
    assert true()


# ---- transactions ----

def test_a_transaction_is_all_or_nothing_across_functions():
    with pytest.raises(RuntimeError):
        with db.transaction():
            pid = db.add_problem("coding", "Arrays", "Easy", "t", "", "m")
            db.add_attempt(pid, "m")
            db.set_setting("x", "1")
            raise RuntimeError
    assert not db.query("SELECT 1 FROM problems") and not db.query("SELECT 1 FROM attempts") and db.get_setting("x", "") == ""
    db.set_setting("x", "2")  # and the database is not left locked
    assert db.get_setting("x", "") == "2"


def test_a_transaction_is_not_shared_with_another_thread():
    with db.transaction():
        db.set_setting("x", "1")
        with ThreadPoolExecutor(1) as pool:
            assert pool.submit(db.get_setting, "x", "none").result() == "none"


# ---- chat ----

def test_an_older_page_never_deletes_what_was_said_since():
    old, history, code, previous = interview()
    for h, *_ in coding.send_and_record("v1", previous, history, [["one", None]], old, router=FakeRouter()):
        pass
    new, history2, code2, previous2 = reopened(old)
    for h2, *_ in coding.send_and_record("v1", previous2, history2, [["two", None]], new, router=FakeRouter()):
        pass
    kept = chat()
    assert len(kept) == 4 and "two" in kept[2]

    router = FakeRouter()
    out = list(coding.send_and_record("v1", previous, h, [["from the old page", None]], old, router=router))
    assert "another browser" in out[-1][1][-1][1] and not chat_model_was_used(out)
    assert not coding.save_chat(old, [SYSTEM, {"role": "user", "content": "old"}])
    said = json.loads(voice.on_call(json.dumps({"id": "1", "op": "say", "turns": [{"role": "user", "text": "old"}]}), "v1", "v1", h, [], old, "", router=router)[0])
    assert "another browser" in said["error"]
    with pytest.raises(Exception, match="another browser"):
        coding.reset_chat(h, old)
    assert chat() == kept


def chat_model_was_used(out):
    return any("What is the complexity?" in (m or "") for _, display, _ in out for _, m in display)


def test_a_page_that_was_only_opened_does_not_stop_the_first_one():
    first, history, *_ = interview()
    reopened(first)
    assert coding.save_chat(first, history + [{"role": "user", "content": "still here"}]) and chat() == ["still here"]


def test_a_reload_while_the_reply_is_written_leaves_the_new_page_usable():
    ctx, history, code, previous = interview()
    reply = coding.send_and_record("v1", previous, history, [["one", None]], ctx, router=FakeRouter())
    next(reply)
    new, history2, _, previous2 = reopened(ctx)
    assert "one" in history2[-1]["content"]  # the question is there already
    reply.close()  # and only now does the old page's reply come to its end
    assert len(chat()) == 2
    out = list(coding.send_and_record("v1", previous2, history2, [["two", None]], new, router=FakeRouter()))
    assert chat_model_was_used(out) and "two" in chat()[-2]
    assert not coding.save_chat(ctx, history, reply=True)  # a reply later still does not undo that


def test_a_reload_while_the_model_is_being_reached_leaves_the_new_page_usable():
    ctx, history, code, previous = interview()
    opened = []

    class Reloaded(FakeRouter):
        def get(self, spec):
            opened.append(reopened(ctx))
            return super().get(spec)
    list(coding.send_and_record("v1", previous, history, [["one", None]], ctx, router=Reloaded()))
    new, history2, _, previous2 = opened[0]
    assert chat_model_was_used(list(coding.send_and_record("v1", previous2, history2, [["two", None]], new, router=FakeRouter())))


def test_a_reload_during_a_voice_review_leaves_the_new_page_usable():
    ctx, history, *_ = interview()
    opened = []

    class Reloaded(FakeRouter):
        def get(self, spec):
            opened.append(reopened(ctx))
            return super().get(spec)
    ask = json.dumps({"id": "1", "op": "review", "turns": [{"role": "user", "text": "is this right?"}]})
    assert "error" not in json.loads(voice.on_call(ask, "v1", "v1", history, [], ctx, "", router=Reloaded())[0])
    assert coding.save_chat(opened[0][0], opened[0][1]) and "is this right?" in opened[0][1][-1]["content"]


def test_a_reply_that_never_came_leaves_no_empty_message():
    ctx, history, code, previous = interview()

    class Broken(FakeRouter):
        def get(self, spec):
            llm = fake_llm()

            def get_text(*a, **k):
                raise APIError("no answer")
                yield
            llm.get_text = get_text
            return llm
    try:
        list(coding.send_and_record("v1", previous, history, [["one", None]], ctx, router=Broken()))
    except APIError:
        pass
    assert len(chat()) == 1 and all(m["content"] for m in history)


def test_rapid_saves_of_one_page_leave_one_whole_chat():
    ctx, history, *_ = interview()
    turns = [{"role": "user", "content": str(i)} for i in range(20)]
    assert all(r is True for r in together(lambda i: coding.save_chat(ctx, [SYSTEM, *turns])))
    assert chat() == [t["content"] for t in turns]


def test_the_same_code_sent_with_every_message_is_one_snapshot():
    aid = interview()[0]["attempt_id"]
    for code in ("a", "a", "b", "b", "a"):
        db.add_submission(aid, code)
    db.add_submission(aid, "a", "Accepted 1/1")
    db.add_submission(aid, "a", "Accepted 1/1")  # judged twice is two submissions
    assert [s["code"] + s["verdict"][:1] for s in db.query("SELECT code, verdict FROM submissions ORDER BY id")] == ["a", "b", "a", "aA", "aA"]


# ---- interviews ----

def test_a_reload_during_grading_neither_loses_nor_repeats_the_grade():
    router = Slow()
    ctx, history, code, previous = interview(router=router)
    page = coding.finish_interview("t", "mine", previous, history, ctx, router=router)
    assert next(page) == "Reading..."
    page.close()  # what Gradio does when the page goes away
    assert "being graded" in coding.unfinished_html() and "Continue" not in coding.unfinished_html()
    assert "Being graded" in history_page.load_table(0, "Last attempted", "All", "All", "")[0]
    with pytest.raises(Exception, match="being graded"):
        reopened(ctx)
    assert "being graded" in list(coding.finish_interview("t", "mine", previous, history, ctx, router=router))[-1]
    db.expire_stale(now=time.time() + 41 * 60 + db.GRACE)  # its clock runs out while the grader is still writing
    assert db.get_attempt(ctx["attempt_id"])["status"] == "active"
    router.go.set()
    until(lambda: not coding.being_graded(ctx["attempt_id"]))
    a = db.get_attempt(ctx["attempt_id"])
    assert (a["status"], a["score"], router.calls) == ("finished", 4, 1)
    assert db.query("SELECT status, score FROM interviews")[0] == {"status": "finished", "score": 4}
    assert coding.unfinished_html() == ""


def test_a_grader_that_breaks_leaves_the_interview_open():
    router = Slow(fail=True)
    router.go.set()
    ctx, history, code, previous = interview(router=router)
    with pytest.raises(RuntimeError, match="broke"):
        list(coding.finish_interview("t", "mine", previous, history, ctx, router=router))
    assert db.is_open(ctx["attempt_id"]) and not coding.being_graded(ctx["attempt_id"])


def test_a_database_that_fails_after_grading_does_not_leave_it_being_graded(monkeypatch):
    router = Slow(fail=True)
    router.go.set()
    ctx, history, code, previous = interview(router=router)

    def locked(*a):
        raise OSError("disk full")
    monkeypatch.setattr(db, "reopen", locked)
    monkeypatch.setattr(threading, "excepthook", lambda *a: None)
    with pytest.raises(RuntimeError, match="broke"):
        list(coding.finish_interview("t", "mine", previous, history, ctx, router=router))
    assert not coding.being_graded(ctx["attempt_id"])


def test_an_older_page_cannot_end_or_leave_the_problem_without_what_was_said_since():
    old, history, code, previous = interview("2")
    new, history2, code2, previous2 = reopened(old)
    list(coding.send_and_record("newer code", previous2, history2, [["newer", None]], new, router=FakeRouter()))
    router = Slow()
    assert list(coding.finish_interview("t", "old code", previous, history, old, router=router)) == [coding.OLD_CHAT]
    with pytest.raises(Exception, match="another browser"):
        coding.prepare_next(old, history, "old code", previous, "", FakeRouter())
    a = db.get_attempt(old["attempt_id"])
    assert a["code"] == "newer code" and db.is_open(a["id"]) and router.calls == 0


def test_grading_goes_to_the_database_of_whoever_ended_the_interview(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH")
    monkeypatch.setattr(db, "DATA", tmp_path / "data")
    token = users.current.set(7)
    try:
        router = Slow()
        router.go.set()
        ctx, history, code, previous = interview(router=router)
        assert str(tmp_path) in str(db.db_path())
        list(coding.finish_interview("t", "mine", previous, history, ctx, router=router))
        assert db.get_attempt(ctx["attempt_id"])["score"] == 4
        users.current.set(8)
        assert not db.query("SELECT 1 FROM attempts")
    finally:
        users.current.reset(token)


def test_an_interview_whose_grading_a_restart_cut_off_can_still_be_graded():
    ctx, history, code, previous = interview()
    list(coding.send_and_record("v1", previous, history, [["one", None]], ctx, router=FakeRouter()))
    assert coding.save_code(ctx, "mine", end=True)  # and here the app went away
    db.set_deadline(ctx["interview_id"], time.time() - 60 * 60)
    assert "Continue the interview" in coding.unfinished_html()
    running = coding.running_interview(ctx["attempt_id"])
    assert running["deadline"] > time.time()
    again, history, code, previous = reopened({**ctx, **running})
    list(coding.finish_interview("t", code, previous, history, again, router=FakeRouter()))
    assert db.get_attempt(ctx["attempt_id"])["score"] == 4


def test_ending_twice_at_once_grades_once():
    router = Slow()
    router.go.set()
    ctx, history, code, previous = interview(router=router)
    together(lambda i: list(coding.finish_interview("t", "mine", previous, list(history), ctx, router=router)), 4)
    assert router.calls == 1 and db.get_attempt(ctx["attempt_id"])["score"] == 4


def test_the_first_grade_stays():
    aid = interview()[0]["attempt_id"]
    assert db.finish_attempt(aid, "first", 4) and not db.finish_attempt(aid, "second", 1)
    assert db.get_attempt(aid)["score"] == 4


def test_a_grade_for_several_problems_is_stored_whole_or_not_at_all(monkeypatch):
    ctx, history, code, previous = interview("2")
    nxt, history, code, previous = coding.begin_attempt(coding.prepare_next(ctx, history, code, previous, "", FakeRouter()), "## B", FakeRouter())
    from api.llm import LLMManager
    monkeypatch.setattr(LLMManager, "grade_interview", lambda *a: iter(["PROBLEM 1: 4/5\nPROBLEM 2: 2/5\nOVERALL: 3/5"]))

    def crash(*a):
        raise RuntimeError("power cut")
    with monkeypatch.context() as m:
        m.setattr(db, "finish_interview_row", crash)
        with pytest.raises(RuntimeError):
            list(coding.finish_interview("t", "v", previous, list(history), nxt, router=FakeRouter()))
    assert [a["score"] for a in db.query("SELECT score FROM attempts")] == [None, None]
    list(coding.finish_interview("t", "v", previous, list(history), nxt, router=FakeRouter()))
    assert [a["score"] for a in db.query("SELECT score FROM attempts ORDER BY id")] == [4, 2]


def test_a_next_problem_that_cannot_be_written_leaves_the_one_before_it():
    ctx, history, code, previous = interview("2")
    coding.prepare_next(ctx, history, "mine", previous, "", FakeRouter())  # and then the model fails, or the page is reloaded
    assert "Continue the interview" in coding.unfinished_html()
    again, _, code, _ = reopened(ctx)
    assert code == "mine" and db.is_open(again["attempt_id"])


def test_next_problem_pressed_twice_begins_one():
    ctx, history, code, previous = interview("3")
    nxt = [coding.prepare_next(ctx, history, code, previous, "", FakeRouter()) for _ in range(4)]
    got = together(lambda i: coding.begin_attempt(nxt[i], "## B", FakeRouter()), 4)
    assert sum(not isinstance(g, Exception) for g in got) == 1
    assert [a["status"] for a in db.query("SELECT status FROM attempts ORDER BY id")] == ["finished", "active"]


def test_an_interview_that_never_got_a_problem_is_not_stored():
    coding.prepare_interview("coding", "Easy", ["Arrays"], None, True, 40, FakeRouter(), count="2")
    assert not db.query("SELECT 1 FROM interviews")


def test_leaving_a_practice_is_saved_whole_or_not_at_all(monkeypatch):
    ctx, history, code, previous = coding.begin_attempt({"type": "coding", "difficulty": "Easy", "topic": "Tries", "problem_id": None, "model": "m", "mode": "practice"}, "## P", FakeRouter())

    def crash(*a):
        raise RuntimeError
    monkeypatch.setattr(db, "close_attempt", crash)
    with pytest.raises(RuntimeError):
        coding.exit_practice("half", "", [*history, {"role": "user", "content": "hi"}], ctx)
    assert db.get_attempt(ctx["attempt_id"])["code"] == code and chat() == []


# ---- opening a problem for the first time ----

def test_opening_a_problem_twice_at_once_makes_one(monkeypatch):
    row = {"slug": "x", "tags": '["Arrays"]', "difficulty": "Easy", "title": "X", "statement": "s", "starter": "c"}
    monkeypatch.setattr(bank, "get", lambda slug: row)
    monkeypatch.setattr(bank, "visible_tests", lambda p: "")
    assert len(set(together(lambda i: bank.open_problem("x", "Arrays")))) == 1
    assert len(set(together(lambda i: design.open_problem("lld", "Parking Lot")))) == 1
    assert db.query("SELECT COUNT(*) AS n FROM problems")[0]["n"] == 2


# ---- progress ----

TODAY = dt.date(2026, 12, 24)


def a_plan(goal="Plan"):
    task = plan.quiz("dsa")
    task["data"]["phase"] = 0
    plan.install({"name": goal, "minutes": 60, "weekdays": list(plan.WEEKDAYS), "days": 14}, {"phases": []}, [task, plan.quiz("lld")], [TODAY, TODAY], TODAY + dt.timedelta(14))
    return plan.tasks()[0]["id"]


def test_two_pages_ticking_a_task_add_its_revision_once():
    task = a_plan()
    together(lambda i: plan.finish(task, "struggled", TODAY))
    assert len(plan.tasks()) == 3
    together(lambda i: plan.undo(task, TODAY))
    assert len(plan.tasks()) == 2


def test_two_pages_syncing_at_once_agree():
    a_plan()
    db.execute("UPDATE plan_tasks SET created = 0")
    plan.log("quiz", "dsa", 0.1)  # went badly: ticks the task as struggled, which adds one revision
    got = together(lambda i: plan.sync(TODAY))
    assert not [g for g in got if isinstance(g, Exception)] and len(plan.tasks()) == 3


def test_a_plan_replaced_while_the_model_was_thinking_is_left_alone(monkeypatch):
    a_plan("Old")
    monkeypatch.setattr(plan, "_brief_of", lambda p: {"name": "Old", "days": 14})
    monkeypatch.setattr(plan, "messages_for", lambda *a: [])
    monkeypatch.setattr(plan, "expand", lambda outline: [plan.quiz("hld")])

    def slow(llm, messages):
        a_plan("New")
        return {"phases": []}
    monkeypatch.setattr(plan, "draft", slow)
    with pytest.raises(plan.Replaced):
        plan.adjust("more design", None, TODAY)
    assert plan.current()["goal"] == "New" and len(plan.tasks()) == 2


def click(act, key=""):
    return json.dumps({"act": act, "key": str(key)})


def test_a_quiz_answer_counts_once_from_two_tabs_or_a_retry():
    tab = quiz.play(None, click("start", "daily"))
    right = tab["questions"][0]["answer"]
    got = together(lambda i: quiz.play(tab, click("answer", right)))
    assert all(g["chosen"] == right and g["correct"] == 1 for g in got)
    assert db.query("SELECT COUNT(*) AS n FROM activity WHERE kind = 'answer'")[0]["n"] == 1
    assert quiz.play(tab, click("answer", (right + 1) % 4))["chosen"] == right  # and it cannot be changed from an old page


def test_a_quiz_round_is_finished_once_and_an_old_round_not_at_all():
    state = quiz.play(None, click("start", "daily"))
    while not state["done"]:
        before = state = quiz.play(state, click("answer", 0))
        state = quiz.play(state, click("next"))
    quiz.play(before, click("next"))
    assert db.query("SELECT COUNT(*) AS n FROM activity WHERE kind = 'quiz'")[0]["n"] == 1
    old = quiz.play(None, click("start", "daily"))
    new = quiz.play(None, click("start", "daily"))
    assert quiz.play(old, click("answer", 0))["id"] == new["id"] == quiz.kept()["id"] and quiz.kept()["chosen"] is None


# ---- accounts ----

def test_wrong_codes_sent_at_once_are_all_counted(monkeypatch):
    monkeypatch.setattr(auth.mailer, "send", lambda *a, **k: None)
    auth.send_otp("a@example.test", "verify", "verify")
    got = together(lambda i: auth.check_otp("a@example.test", "verify", "x"), 12)
    assert sum("not right" in str(g) for g in got) == auth.OTP_TRIES


def test_a_code_works_once(monkeypatch):
    sent = {}
    monkeypatch.setattr(auth.mailer, "send", lambda *a, **k: sent.update(k))
    auth.send_otp("a@example.test", "verify", "verify")
    got = together(lambda i: auth.check_otp("a@example.test", "verify", sent["code"]))
    assert got.count(None) == 1


def test_signing_up_twice_at_once_makes_one_account(monkeypatch):
    monkeypatch.setattr(auth.mailer, "send", lambda *a, **k: None)
    got = together(lambda i: auth.register("a@example.test", "Correct-horse-9", "someone")(), 4)
    assert not [g for g in got if g is not None and not isinstance(g, auth.AuthError)]
    assert [u["username"] for u in db.query("SELECT username FROM users")] == ["someone"]


# ---- small ones ----

def test_a_new_list_without_its_problem_is_not_left_behind(monkeypatch):
    class Request:
        headers = {"content-type": "application/json"}

        async def json(self):
            return {"name": "New", "ref": f"problem:{pid}"}

    def crash(*a):
        raise ValueError("full")
    pid = db.add_problem("coding", "Arrays", "Easy", "t", "", "m")
    with monkeypatch.context() as m:
        m.setattr(lists, "put", crash)
        assert asyncio.run(lists.write(Request())).status_code == 400
    assert not db.query("SELECT 1 FROM lists WHERE name = 'New'")
    pid = db.add_problem("coding", "Arrays", "Easy", "t", "", "m")
    made = lists.create("Mine")
    together(lambda i: lists.put(made, f"problem:{pid}", True))
    assert len(lists.items(made)) == 1


def test_a_post_whose_text_was_cut_off_by_a_restart_is_fetched_when_opened(monkeypatch):
    asked = []
    monkeypatch.setattr(saved, "_tried", set())
    monkeypatch.setattr(saved, "_fetching", set())
    monkeypatch.setattr(saved._downloads, "submit", lambda *a: asked.append(a[-1]))
    assert saved.fetch_again("https://x.test/a") and saved.fetch_again("https://x.test/a") and asked == ["https://x.test/a"]
    saved._fetching.clear()  # it came back without text
    assert not saved.fetch_again("https://x.test/a") and len(asked) == 1
