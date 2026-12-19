import datetime as dt
import io
import json
import zipfile
from types import SimpleNamespace

import pytest
from openpyxl import Workbook, load_workbook

from api import db, learn, plan, sheet, sprints

MON = dt.date(2026, 12, 14)
DAYS = plan.WEEKDAYS[:6]
ITEMS = [{"kind": "read", "key": "dsa/sliding-window"}, {"kind": "practice", "type": "coding", "topic": "Sliding Window", "difficulty": "Easy", "count": 3},
         {"kind": "practice", "type": "lld", "topic": "Parking Lot", "difficulty": "Medium", "count": 1}, {"kind": "quiz", "category": "dsa", "count": 1}]


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("BANK_DB", str(tmp_path / "no-bank.db"))
    monkeypatch.setattr(learn, "title_of", lambda key: "A topic" if key.startswith("dsa/") else None)


def make():
    brief = {"name": "Road to SDE 2", "role": "SDE 2", "levels": dict.fromkeys(plan.AREAS, "some"), "days": 30, "minutes": 90, "weekdays": DAYS}
    reply = json.dumps({"summary": "ok", "phases": [{"title": "Foundations", "goal": "Basics", "items": ITEMS}]})
    plan.create(brief, SimpleNamespace(get_text=lambda messages, **kw: iter([reply])), MON)


def workbook(rows, info=(("Name", "Mine"), ("Minutes a day", 60), ("Study days", "Mon, Tue"))):
    book = Workbook()
    ws = book.active
    ws.title = "Plan"
    for r in info:
        ws.append(list(r))
    sh = book.create_sheet("Sprints")
    sh.append(sheet.HEAD)
    for r in rows:
        sh.append(r)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def row(**cols):
    return [cols.get(h.lower(), "") for h in sheet.HEAD]


def test_an_exported_plan_comes_back_as_the_same_tasks():
    make()
    before = [(t["kind"], t["title"], t["minutes"], t["data"].get("type"), t["data"].get("topic")) for t in plan.tasks()]
    data = sheet.build(plan.current(), plan.tasks())
    made = sheet.parse(data, MON)
    assert [(t["kind"], t["title"], t["minutes"], t["data"].get("type"), t["data"].get("topic")) for t in made["queue"]] == before
    assert made["brief"]["name"] == "Road to SDE 2" and made["brief"]["minutes"] == 90 and made["brief"]["weekdays"] == DAYS


def test_the_export_groups_tasks_by_sprint_and_marks_what_is_done():
    make()
    plan.finish(plan.tasks()[0]["id"], "done", MON)
    book = load_workbook(io.BytesIO(sheet.build(plan.current(), plan.tasks())))
    rows = list(book["Sprints"].iter_rows(values_only=True))
    assert rows[0] == tuple(sheet.HEAD)
    assert rows[1][0] == 1 and rows[1][5] == "Done" and rows[2][5] == "To do"
    assert len(rows) - 1 == len(plan.tasks()) and rows[-1][0] == len(sprints.build(plan.current(), plan.tasks()))


def test_importing_replaces_the_plan_and_starts_everything_to_do():
    make()
    plan.finish(plan.tasks()[0]["id"], "done", MON)
    made = sheet.parse(sheet.build(plan.current(), plan.tasks()), MON)
    plan.install(made["brief"], made["outline"], made["queue"], made["dates"], made["target"])
    assert all(t["status"] == "todo" for t in plan.tasks())
    assert plan.current()["target"] == max(t["day"] for t in plan.tasks())
    assert sprints.build(plan.current(), plan.tasks())  # the imported plan runs as sprints


def test_a_hand_written_sheet_becomes_a_plan_laid_out_from_today():
    data = workbook([row(kind="Read", lesson="dsa/two-pointers"), row(kind="practice", type="HLD", pattern="Rate limiter", difficulty="hard", minutes=75),
                     row(kind="Quiz", quiz="dsa")])
    made = sheet.parse(data, MON)
    assert [t["kind"] for t in made["queue"]] == ["read", "practice", "quiz"]
    assert made["queue"][1]["data"]["type"] == "system_design" and made["queue"][1]["minutes"] == 75
    assert made["brief"]["name"] == "Mine" and made["brief"]["minutes"] == 60 and made["brief"]["weekdays"] == ["Mon", "Tue"]
    assert all(d.weekday() in (0, 1) for d in made["dates"]) and made["dates"][0] == MON


@pytest.mark.parametrize("rows,message", [
    ([row(kind="Dance")], "row 2: Kind must be"),
    ([row(kind="Read", lesson="nope/nothing")], "no Learn topic"),
    ([row(kind="Quiz", quiz="astrology")], "Quiz must be one of"),
    ([row(kind="Practice", type="coding", pattern="Stack")], "Practice needs"),
    ([row(kind="Practice", type="lld", pattern="Parking", difficulty="Easy", problem="two-sum")], "only for coding"),
    ([row(kind="Practice", type="coding", pattern="Stack", difficulty="Easy", problem="no-such-problem")], "no problem"),
    ([row(kind="Quiz", quiz="dsa", minutes=9999)], "Minutes must be"),
    ([], "no tasks"),
])
def test_rows_that_cannot_be_used_are_named(rows, message):
    with pytest.raises(ValueError, match=message):
        sheet.parse(workbook(rows), MON)


def test_every_bad_row_is_reported_with_its_number():
    with pytest.raises(ValueError) as err:
        sheet.parse(workbook([row(kind="Quiz", quiz="dsa"), row(kind="x"), row(kind="y")]), MON)
    assert "row 3" in str(err.value) and "row 4" in str(err.value)


def test_files_that_are_not_a_plan_are_refused_with_a_reason():
    for data, message in [(b"hello", "not an Excel"), (b"", "not an Excel"), (b"x" * (sheet.MAX_BYTES + 1), "too large")]:
        with pytest.raises(ValueError, match=message):
            sheet.parse(data, MON)
    book = Workbook()
    book.active.title = "Other"
    out = io.BytesIO()
    book.save(out)
    with pytest.raises(ValueError, match="no Sprints sheet"):
        sheet.parse(out.getvalue(), MON)


def test_a_small_file_that_unpacks_to_something_huge_is_refused():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/big.xml", b"0" * (sheet.MAX_UNPACKED + 1))
    assert len(out.getvalue()) < sheet.MAX_BYTES
    with pytest.raises(ValueError, match="too large"):
        sheet.parse(out.getvalue(), MON)


def test_a_title_that_looks_like_a_formula_stays_text():
    make()
    db.execute("UPDATE plan_tasks SET title = '=1+1' WHERE id = (SELECT MIN(id) FROM plan_tasks)")
    cell = load_workbook(io.BytesIO(sheet.build(plan.current(), plan.tasks())))["Sprints"]["D2"]
    assert cell.data_type == "s" and cell.value == "=1+1"


def test_more_tasks_than_a_plan_may_have_are_refused(monkeypatch):
    monkeypatch.setattr(plan, "MAX_TASKS", 2)
    with pytest.raises(ValueError, match="at most 2"):
        sheet.parse(workbook([row(kind="Quiz", quiz="dsa")] * 3), MON)


@pytest.fixture
def client(tmp_path):
    from starlette.applications import Starlette
    from starlette.testclient import TestClient
    return TestClient(Starlette(routes=sheet.routes))


def test_the_routes_export_and_import(client):
    assert client.get("/plan/export.xlsx").status_code == 404  # no plan yet
    make()
    r = client.get("/plan/export.xlsx")
    assert r.status_code == 200 and r.headers["content-type"] == sheet.XLSX and "attachment" in r.headers["content-disposition"]
    assert client.post("/plan/import", content=r.content, headers={"content-type": sheet.XLSX}).json() == {"tasks": len(plan.tasks())}
    assert client.post("/plan/import", content=r.content, headers={"content-type": "application/json"}).status_code == 415
    assert client.post("/plan/import", content=b"junk", headers={"content-type": sheet.XLSX}).status_code == 400
    assert len(plan.tasks()) == 6  # a refused sheet leaves the plan alone
