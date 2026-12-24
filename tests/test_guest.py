"""Browsing without signing in: an explicit list of what a visitor may do, their own database, and never a model."""

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from api import db, models, stores, users
from ui import account, coding, community, models as models_ui, problem_tabs, profile
from utils.errors import APIError


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.setattr(db, "DATA", tmp_path)
    who = lambda request: JSONResponse({"user": getattr(request.state, "user", None), "db": db.db_path()})
    routes = [Route(path, who, methods=["GET", "POST"]) for path in ("/", "/gradio_api/upload", "/gradio_api/queue/join", "/gradio_api/file={p:path}", "/lists")]
    return TestClient(Starlette(routes=routes, middleware=account.middleware), follow_redirects=False)


def test_a_visitor_gets_a_page_and_their_own_database(client):
    first = client.get("/", headers={"accept": "text/html"}).json()
    assert users.is_guest(first["user"]) and "guests" in first["db"]
    assert client.get("/").json()["user"] == first["user"]
    assert client.post("/gradio_api/queue/join", json={}).status_code == 200


def test_nothing_else_is_open_to_a_visitor(client):
    assert client.post("/gradio_api/queue/join", json={}).status_code == 401  # no page load, no visitor
    client.get("/")
    for method, path in (("post", "/gradio_api/upload"), ("get", "/gradio_api/file=/etc/hosts"), ("post", "/lists")):
        assert getattr(client, method)(path).status_code == 401, path


def test_what_a_visitor_may_run():
    assert account.guest_may(coding.unfinished_html) and account.guest_may(problem_tabs.submissions_html)
    for refused in (coding.generate_problem, coding.run_solution, coding.submit_solution, coding.generate_tests, coding.finish_interview, coding.practice_feedback,
                    community.publish, community.delete, profile.show, profile.save, models_ui.save_key):
        assert not account.guest_may(refused), refused.__name__


def test_no_model_for_a_visitor_even_when_self_hosted(monkeypatch):
    token = users.current.set(users.GUEST + "a" * 32)
    try:
        assert not models.has_ai()
        with pytest.raises(APIError, match="Sign in"):
            models.Router(None).get("env:default")
    finally:
        users.current.reset(token)


def test_visitor_databases_are_limited(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(stores, "GUEST_DBS", 3)
    for i in range(6):
        token = users.current.set(f"{users.GUEST}{i:032x}")
        db.set_setting("a", "1")
        users.current.reset(token)
    assert len(list((tmp_path / "guests").glob("*.db"))) == 3


def test_code_written_as_a_visitor_comes_along_to_the_account(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.setattr(db, "DATA", tmp_path)
    visitor = "b" * 32
    starter = "class Solution { int f(int a) { } }"

    def open_problem(slug, topic=""):
        rows = db.query("SELECT id FROM problems WHERE bank_slug = ?", slug)
        if rows:
            return rows[0]["id"]
        pid = db.add_problem("coding", topic or "Arrays", "Easy", f"## {slug}", starter, "problem-bank")
        db.execute("UPDATE problems SET bank_slug = ? WHERE id = ?", slug, pid)
        return pid

    monkeypatch.setattr(account.bank, "open_problem", open_problem)
    token = users.current.set(users.GUEST + visitor)
    try:
        for slug, code in (("two-sum", "my own code"), ("untouched", starter)):
            db.touch(db.add_attempt(open_problem(slug), "m", "practice", lang="java"), code)
        assert account.bring_work(visitor, 7) == "/problem/untouched"  # the one open last, nothing written yet
        assert users.current.get() == users.GUEST + visitor
        db.touch(1, "my own code, longer")
        db.touch(1, "mine = 1", "python")  # the language they left
        address = account.bring_work(visitor, 8)
        users.current.set(8)
        row, = db.query("SELECT a.id, a.code, a.mode, a.status, p.bank_slug FROM attempts a JOIN problems p ON p.id = a.problem_id")
        assert (row["code"], row["mode"], row["status"], row["bank_slug"]) == ("my own code, longer", "practice", "active", "two-sum")
        assert address == f"/?resume={row['id']}#interview"
        assert db.drafts_of(db.get_attempt(row["id"])) == {"python": "mine = 1"}
        assert account.bring_work("../../users/1", 8) == "" and account.bring_work("c" * 32, 8) == ""
    finally:
        users.current.reset(token)


def test_a_refusal_names_what_was_locked():
    assert account.locked(coding.submit_solution) == "submit your code" and account.locked(profile.show) == "use this"


def test_reconnecting_and_going_back(client):
    client.get("/")
    assert account.GUEST_GET.fullmatch("/gradio_api/app_id") and account.GRADIO_API.fullmatch("/gradio_api/app_id")
    assert not account.GRADIO_API.fullmatch("/gradio_api/runs")
    assert client.get("/").headers["cache-control"] == "no-store"  # Back after signing out asks the server again
