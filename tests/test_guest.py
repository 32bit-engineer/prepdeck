"""Browsing without signing in: an explicit list of what a visitor may do, their own database, and never a model."""

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from api import db, models, users
from ui import account, coding, community, models as models_ui, problem_tabs, profile
from utils.errors import APIError


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.setattr(db, "DATA", tmp_path)
    who = lambda request: JSONResponse({"user": getattr(request.state, "user", None), "db": db.db_path()})
    routes = [Route(path, who, methods=["GET", "POST"]) for path in ("/", "/upload", "/queue/join", "/file={p:path}", "/lists")]
    return TestClient(Starlette(routes=routes, middleware=account.middleware), follow_redirects=False)


def test_a_visitor_gets_a_page_and_their_own_database(client):
    first = client.get("/", headers={"accept": "text/html"}).json()
    assert users.is_guest(first["user"]) and "guests" in first["db"]
    assert client.get("/").json()["user"] == first["user"]
    assert client.post("/queue/join", json={}).status_code == 200


def test_nothing_else_is_open_to_a_visitor(client):
    assert client.post("/queue/join", json={}).status_code == 401  # no page load, no visitor
    client.get("/")
    for method, path in (("post", "/upload"), ("get", "/file=/etc/hosts"), ("post", "/lists")):
        assert getattr(client, method)(path).status_code == 401, path


def test_what_a_visitor_may_run():
    assert account.guest_may(coding.generate_problem) and account.guest_may(problem_tabs.submissions_html)
    for refused in (coding.run_solution, coding.submit_solution, coding.generate_tests, coding.finish_interview, coding.practice_feedback,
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
    monkeypatch.setattr(db, "GUEST_DBS", 3)
    for i in range(6):
        token = users.current.set(f"{users.GUEST}{i:032x}")
        db.set_setting("a", "1")
        users.current.reset(token)
    assert len(list((tmp_path / "guests").glob("*.db"))) == 3
