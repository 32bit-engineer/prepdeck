"""Anything that came from outside (a feed, a model, a user's own text) and is drawn as HTML must come out escaped, and links must be http(s)."""

import re
from html.parser import HTMLParser

import pytest

from api import db, feed, lists, saved
from ui import dashboard, history, problems, saved as saved_ui

HOSTILE = ['<script>alert(1)</script>', '"><img src=x onerror=alert(1)>', "'><svg/onload=alert(1)>", "</details><script>alert(1)</script>"]


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.attrs = set(), []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.attrs += [a for a, _ in attrs]


def clean(page: str):
    """Parse what we drew: the hostile text may appear only as text, never as a tag or an event handler of its own."""
    parsed = Tags()
    parsed.feed(page)
    assert not parsed.tags & {"script", "svg", "img", "iframe", "object", "embed"}, parsed.tags
    assert not [a for a in parsed.attrs if a.startswith("on")], parsed.attrs


@pytest.mark.parametrize("evil", HOSTILE)
def test_problem_history_and_tags(evil):
    pid = db.add_problem("coding", evil, "Easy", f"## {evil}\nbody", "class Solution {}", evil)
    attempt = db.add_attempt(pid, evil, lang="java")
    db.add_submission(attempt, f"// {evil}\nclass A {{}}", evil)
    db.touch(attempt, f"// {evil}")
    p = db.get_problem(pid)
    clean(history.attempt_html(db.get_attempt(attempt), p, True))
    clean(history.attempts_view(pid)[0])
    clean(history.verdict_html(evil))


@pytest.mark.parametrize("evil", HOSTILE)
def test_lists_and_saved(evil):
    list_id = lists.create(evil[:40])
    clean(problems.lists_html(list_id))
    clean(problems.lists_html(0))
    pid = db.add_problem("coding", "Arrays", "Easy", f"## {evil}\nbody", "class Solution {}", "m")
    saved.add_problem(pid)
    clean(saved_ui.list_html("problem"))
    clean(lists.button_html("slug", evil))


@pytest.mark.parametrize("evil", HOSTILE)
def test_feed_items_from_other_sites(evil):
    feed.store("blogs", [{"url": "https://b.dev/1", "title": evil, "site": evil, "points": 1, "comments": 2, "discussion": "https://b.dev/c", "created": 1, "rank": 1}])
    clean(dashboard.feed_html("Engineering blogs"))


@pytest.mark.parametrize("url", ["javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,<script>alert(1)</script>", "vbscript:x", " javascript:alert(1)"])
def test_feed_links_are_only_web_links(url):
    feed.store("blogs", [{"url": url, "title": "t", "site": "s", "points": 1, "comments": 2, "discussion": url, "created": 1, "rank": 1}])
    html = dashboard.feed_html("Engineering blogs")
    assert not re.search(r'href="\s*(javascript|data|vbscript):', html, re.I), html
