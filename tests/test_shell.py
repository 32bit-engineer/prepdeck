from gradio import routes
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

import app
from ui import account
from ui.nav import nav_html
from utils.ui import empty


def test_the_first_html_already_has_the_loader_and_fits_phones(monkeypatch):
    monkeypatch.setattr(routes.templates.env, "loader", routes.templates.env.loader)
    app.first_frame()
    page = routes.templates.env.loader.get_source(routes.templates.env, "frontend/index.html")[0]
    assert "viewport-fit=cover" in page and page.index("@keyframes bars") < page.index("</head>") < page.index('class="load"') < page.index("<gradio-app")


def test_back_after_log_out_does_not_show_a_stored_page(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    site = Starlette(routes=[Route(p, lambda r: PlainTextResponse("x")) for p in ("/", "/problem/two-sum")], middleware=account.middleware)
    for path in ("/", "/problem/two-sum"):
        assert TestClient(site).get(path).headers["cache-control"] == "no-store", path


def test_log_out_and_the_theme_switch_are_in_the_sidebar_and_in_the_drawer():
    page = nav_html()
    for part in (page[page.index("<dialog"):], page[:page.index("<dialog")]):
        assert "acct-out" in part and "theme-toggle" in part


def test_an_empty_state_escapes_its_words():
    assert "<b>" not in empty("<b>", "<b>")
