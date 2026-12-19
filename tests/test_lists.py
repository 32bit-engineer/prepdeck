import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from api import bank, db, lists
from ui import problems


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(bank, "get", lambda slug: {"title": "Two Sum", "difficulty": "Easy"} if slug == "two-sum" else None)
    monkeypatch.setattr(bank, "info", lambda slugs: {x: {"slug": x, "num": 1, "title": "Two Sum", "difficulty": "Easy", "ntests": 3} for x in slugs if x == "two-sum"})  # what lists.items reads
    monkeypatch.setattr(bank, "solved", lambda: {})


def generated(title="Parking lot"):
    return db.add_problem("lld", "Parking Lot", "Medium", f"## {title}", "", "m")


def test_a_list_holds_bank_and_generated_problems():
    l = lists.create("Friday")
    lists.put(l, "bank:two-sum", True)
    lists.put(l, f"problem:{generated()}", True)
    assert {p["title"] for p in lists.items(l)} == {"Two Sum", "Parking lot"}


def test_an_opened_bank_problem_is_the_same_entry_as_the_bank_problem():
    pid = generated("Two Sum")
    db.execute("UPDATE problems SET bank_slug = 'two-sum' WHERE id = ?", pid)
    l = lists.create("Friday")
    lists.put(l, "bank:two-sum", True)
    lists.put(l, f"problem:{pid}", True)
    assert [p["ref"] for p in lists.items(l)] == ["bank:two-sum"]


def test_solved_state_comes_from_accepted_submissions():
    pid = generated()
    l = lists.create("Friday")
    lists.put(l, f"problem:{pid}", True)
    assert not lists.items(l)[0]["solved"]
    db.add_submission(db.add_attempt(pid, "m"), "code", "Accepted 3/3")
    assert lists.items(l)[0]["solved"]


@pytest.mark.parametrize("name", ["", "   ", "friday"])
def test_blank_and_duplicate_names_are_refused(name):
    lists.create("Friday")
    with pytest.raises(ValueError):
        lists.create(name)


@pytest.mark.parametrize("ref", ["bank:nope", "problem:999", "problem:abc", "junk"])
def test_a_problem_that_does_not_exist_cannot_be_listed(ref):
    with pytest.raises(ValueError):
        lists.put(lists.create("Friday"), ref, True)


def test_removing_and_deleting():
    l = lists.create("Friday")
    lists.put(l, "bank:two-sum", True)
    lists.put(l, "bank:two-sum", False)
    assert lists.items(l) == []
    lists.put(l, "bank:two-sum", True)
    lists.delete(l)
    assert lists.overview() == [] and db.query("SELECT * FROM list_items") == []


def test_endpoints_create_toggle_and_report():
    client = TestClient(Starlette(routes=lists.routes))
    made = client.post("/lists", json={"ref": "bank:two-sum", "name": "Friday"})
    assert made.json() == [{"id": 1, "name": "Friday", "count": 1, "has": True}]
    off = client.post("/lists", json={"ref": "bank:two-sum", "list_id": 1, "on": False})
    assert off.json() == [{"id": 1, "name": "Friday", "count": 0, "has": False}]
    assert client.get("/lists", params={"ref": "bank:two-sum"}).json() == off.json()


def test_endpoint_refuses_form_posts_and_incomplete_requests():
    client = TestClient(Starlette(routes=lists.routes))
    assert client.post("/lists", data={"ref": "bank:two-sum", "name": "x"}).status_code == 415
    assert client.post("/lists", json={"ref": "bank:two-sum"}).status_code == 400
    assert lists.overview() == []


def test_list_names_are_escaped():
    lists.create("<img src=x onerror=alert(1)>")
    assert "<img" not in problems.lists_html()
