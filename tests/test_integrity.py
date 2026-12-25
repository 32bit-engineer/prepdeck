"""Signals in a graded interview: consent, bounds, whose attempt it is, and neutral words."""

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from api import db, integrity, users
from tests.test_interview_flow import FakeRouter
from ui import coding


@pytest.fixture(autouse=True)
def own_db(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.setattr(db, "DATA", tmp_path)


def attempt(mode="interview", on=True):
    aid = db.add_attempt(db.add_problem("coding", "x", "Easy", "## P", "", "m"), "m", mode)
    if on:
        integrity.start(aid, True)
    return aid


def test_events_are_counted_and_bounded():
    aid = attempt()
    for kind, amount in (("away", 12), ("away", 1e8), ("paste", 900), ("fullscreen", 1)):
        assert integrity.record(aid, kind, amount)
    assert db.get_attempt(aid)["signals"] == '{"away": [2, 3612], "paste": [1, 900], "fullscreen": [1, 1]}'
    db.execute("UPDATE attempts SET signals = ? WHERE id = ?", '{"away": [500, 5]}', aid)
    assert integrity.record(aid, "away", 5) and db.get_attempt(aid)["signals"] == '{"away": [500, 5]}'


def test_only_a_running_graded_interview_with_consent():
    done = attempt()
    db.finish_attempt(done, "x", 3)
    for aid in (attempt("practice"), attempt(on=False), done, 999, "1 OR 1=1", None):
        assert integrity.record(aid, "away", 5) is False


@pytest.mark.parametrize("kind, amount", [("keys", 1), ("away", -1), ("away", True), ("away", "9"), ("away", float("nan")), ("away", 1e30), ("paste", 10), (["away"], 1)])
def test_nonsense_is_refused(kind, amount):
    with pytest.raises((ValueError, TypeError)):
        integrity.record(attempt(), kind, amount)


def test_the_endpoint_and_its_owner():
    site = TestClient(Starlette(routes=integrity.routes))
    aid = attempt()
    event = {"attempt": aid, "kind": "away", "amount": 5}
    assert site.post("/integrity", json=event).json() == {"on": True}
    assert site.get("/integrity", params={"attempt": aid}).json() == {"on": True}
    assert site.post("/integrity", content=b"{}", headers={"content-type": "text/plain"}).status_code == 415
    for bad in ([], {}, {**event, "kind": "x"}, {**event, "kind": {}}, "x"):
        assert site.post("/integrity", json=bad).status_code == 400
    token = users.current.set(77)  # somebody else, who has no such attempt
    try:
        assert not integrity.record(aid, "away", 5)
        assert site.get("/integrity", params={"attempt": aid}).json() == {"on": False}
    finally:
        users.current.reset(token)
    assert db.get_attempt(aid)["signals"] == '{"away": [1, 5]}'


def test_the_summary_is_neutral():
    quiet, busy = attempt(), attempt()
    integrity.record(busy, "away", 40)
    integrity.record(busy, "paste", 900)
    assert integrity.summary([attempt(on=False)]) == "" and "the whole time" in integrity.summary([quiet])
    text = integrity.summary([quiet, busy])
    assert "once, for 40 seconds" in text and "did not change your score" in text
    assert not any(word in text.lower() for word in ("cheat", "suspicious", "violation", "dishonest"))


def test_every_graded_interview_with_consent_gets_the_notes_and_practice_never_does():
    def run(mode, watch):
        ctx = {**coding.prepare_interview("coding", "Easy", ["Arrays"], None, mode == "interview", 40, FakeRouter(), count="2" if mode == "interview" else "1"), "mode": mode, "watch": watch}
        ctx, history, code, previous = coding.begin_attempt(ctx, "## A", FakeRouter())
        return ctx, history, code, previous

    first, history, code, previous = run("interview", True)
    assert integrity.record(first["attempt_id"], "away", 40)
    second, history, code, previous = coding.begin_attempt(coding.prepare_next(first, history, code, previous, "", FakeRouter()), "## B", FakeRouter())
    assert integrity.record(second["attempt_id"], "paste", 900) and not integrity.record(first["attempt_id"], "away", 40)  # the next problem goes on; the closed one does not
    out = list(coding.finish_interview("t", "mine", previous, history, second, router=FakeRouter()))[-1]
    assert "once, for 40 seconds" in out and "Session notes" in out
    for mode, watch in (("interview", False), ("practice", True)):
        assert not integrity.record(run(mode, watch)[0]["attempt_id"], "away", 40)
