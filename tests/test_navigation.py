"""Getting around: the search in the top bar, the sidebar, what a visitor's pages may ask for, and the small parts every page uses."""

import re

import gradio as gr
import pytest
from gradio import routes as gradio_routes
from starlette.applications import Starlette
from starlette.testclient import TestClient

import app
from api import bank, db, learn, search, users
from tests.test_bank import filled  # noqa: F401  (a fixture)
from ui import account, dashboard, nav, problems
from utils.ui import five

PAGES = [page for _, pages in nav.GROUPS for page in pages]
LOCKED = {"Profile", "Admin"}  # routing.js asks a visitor to sign in there


@pytest.fixture
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    with pytest.MonkeyPatch.context() as m:
        m.setenv("DB_PATH", str(tmp_path_factory.mktemp("nav") / "t.db"))
        m.setattr(bank, "ensure_async", lambda: "ready")  # no download in the background, which later tests would run into
        yield app.create_interface(None)


# ---- the search

def test_search_finds_a_problem_by_title_and_by_number(filled):  # noqa: F811
    site = TestClient(Starlette(routes=problems.routes))
    found = lambda q: site.get("/search", params={"q": q}).json()
    assert [p["slug"] for p in found("  REVERSE   linked ")["problems"]] == ["reverse-linked-list"]
    assert "two-sum" in [p["slug"] for p in found("1")["problems"]]
    assert set(found("two sum")["problems"][0]) == {"slug", "num", "title", "difficulty"}
    assert found("") == found("   ") == found("no such thing") == {"problems": [], "topics": []}


def test_search_finds_learn_topics_that_exist(fresh_db, monkeypatch):
    monkeypatch.setattr(bank, "search", lambda *a: ([], 0, 0))
    topics = TestClient(Starlette(routes=problems.routes)).get("/search?q=solid").json()["topics"]
    assert len(topics) == 5 and all(learn.title_of(t["key"]) == t["title"] for t in topics)


def test_search_cuts_a_long_text(monkeypatch):
    asked = []
    monkeypatch.setattr(bank, "search", lambda text, *a: (asked.append(text) or [], 0, 0))
    assert TestClient(Starlette(routes=problems.routes)).get("/search?q=" + "a" * 5000).status_code == 200
    assert asked == ["a" * 80]


def test_a_visitor_may_search(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(bank, "search", lambda *a: ([], 0, 0))
    site = TestClient(Starlette(routes=problems.routes, middleware=account.middleware), follow_redirects=False)
    assert site.get("/search?q=saga").status_code == 401  # no page load, no visitor
    site.get("/", headers={"accept": "text/html"})
    assert site.get("/search?q=saga").json()["topics"][0]["key"] == "architecture/saga"


def test_a_visitor_never_starts_the_paid_search(monkeypatch):
    asked = []
    monkeypatch.setattr(bank, "search", lambda *a: ([], 0, 0))
    monkeypatch.setattr(search, "find", lambda text, n: asked.append(text) or [])
    site = TestClient(Starlette(routes=problems.routes))
    for uid, expected in ((users.GUEST + "1", []), (7, ["least recently used"])):
        token = users.current.set(uid)
        try:
            assert site.get("/search", params={"q": "least recently used"}).status_code == 200
        finally:
            users.current.reset(token)
        assert asked == expected


# ---- the pages

def test_every_page_has_a_link_a_tab_and_an_icon(demo):
    main = next(b for b in demo.blocks.values() if getattr(b, "elem_id", None) == "main_tabs")
    tabs = {t.label for t in main.children if isinstance(t, gr.Tab)}
    assert tabs == {*PAGES, nav.ADMIN}
    css = (account.ASSETS / "style.css").read_text()
    page = nav.nav_html()
    for part in (page[:page.index("<dialog")], page[page.index("<dialog"):]):  # the sidebar, and the drawer
        for name in tabs:
            assert f'href="#{name.lower()}"' in part and f"[data-page={name.lower()}] > i" in css, name
    assert {name for name, _ in nav.TABBAR} <= tabs


def test_admin_stays_hidden_until_the_server_says_so():
    links = re.findall(r'<a [^>]*data-page="admin"[^>]*>', nav.nav_html())
    assert len(links) == 2 and all(" hidden" in a for a in links)


def test_opening_a_page_asks_for_nothing_a_visitor_may_not_have(demo):
    for fn in demo.fns.values():
        for block, event in fn.targets:
            tab = demo.blocks.get(block)
            if event == "select" and isinstance(tab, gr.Tab) and tab.label in set(PAGES) - LOCKED and fn.fn:
                assert account.guest_may(fn.fn), f"{tab.label}: {fn.fn}"


# ---- small parts

@pytest.mark.parametrize("score, fills", [(0, [0] * 5), (3.5, [100, 100, 100, 50, 0]), (5, [100] * 5), (-2, [0] * 5), (9, [100] * 5)])
def test_the_grade_meter(score, fills):
    assert [int(f) for f in re.findall(r"--f:(\d+)%", five(score))] == fills


def grade(kind, score):
    db.execute("UPDATE attempts SET score = ? WHERE id = ?", score, db.add_attempt(db.add_problem(kind, "x", "Easy", "## P", "", "m"), "m", "interview"))


def test_the_line_under_dashboard(fresh_db):
    assert dashboard.finding().startswith("Nothing is graded yet.")
    grade("coding", 4)
    assert dashboard.finding() == "Coding is your strongest round, at 4.0 out of 5. Low-level design, System design, SQL, Concepts, Resume and Build with AI are still untested."
    for i, (kind, _) in enumerate(dashboard.ROUNDS[1:]):
        grade(kind, 3.5 - i / 2)
    assert dashboard.finding() == "Coding is your strongest round, at 4.0 out of 5. Build with AI needs the most work, at 1.0."


def test_pages_outside_the_app_have_the_tokens_and_not_their_marker(monkeypatch):
    monkeypatch.setattr(gradio_routes.templates.env, "loader", gradio_routes.templates.env.loader)
    app.first_frame()
    env = gradio_routes.templates.env
    pages = {
        "first page": env.loader.get_source(env, "frontend/index.html")[0],
        "sign-in": TestClient(Starlette(routes=account.routes)).get("/login").text,
        "not found": TestClient(Starlette(exception_handlers={404: account.not_found})).get("/nope", headers={"accept": "text/html"}).text,
    }
    for name, page in pages.items():
        assert "--frame: #0b0c0d" in page and "html[data-theme=light]" in page and "/*tokens*/" not in page, name
