"""Feed quality filters, and guards for two product rules: no emojis in the app, and no solutions from the interviewer or grader."""

import re
from pathlib import Path

import pytest

from api import feed, models
from resources.prompts import prompts
from ui import history

GOOD = "I interviewed for SDE 2. Round 1 was a DSA round on graphs and dynamic programming. Round 2 was system design and sharding. " * 8


def test_keeps_a_detailed_experience():
    verdict = feed.judge_experience("Amazon SDE2 Interview Experience", GOOD, 40, ["amazon"])
    assert verdict and {"DSA", "HLD"} <= set(verdict["areas"])


@pytest.mark.parametrize("title, body", [
    ("Amazon SDE2 Interview Experience", "Round 1 was DSA. It went fine."),
    ("Need referral for Amazon", GOOD),
    ("Blind 75 questions", GOOD),
    ("My experience", "I really like working on graphs and trees and arrays every day. " * 30),
    ("Amazon interview", GOOD + " join t.me/x and enroll in my course"),
])
def test_drops_junk_experiences(title, body):
    assert feed.judge_experience(title, body, 40, []) is None


def hit(**kw):
    return {"url": "https://example.dev/post", "title": "How we cut Postgres latency", "points": 200, "num_comments": 60, "objectID": "1", "created_at_i": 0, **kw}


def test_keeps_a_popular_engineering_post():
    assert feed.judge_blog(hit())["site"] == "example.dev"


@pytest.mark.parametrize("change", [
    {"points": 10}, {"num_comments": 2}, {"url": "javascript:alert(1)"}, {"url": None},
    {"url": "https://status.example.com/x"}, {"title": "Show HN: my Postgres GUI"}, {"title": "A diet study"},
])
def test_drops_weak_blog_posts(change):
    assert feed.judge_blog(hit(**change)) is None


def post(n, **kw):
    return {"url": f"https://x.dev/{n}", "title": f"Post {n}", "created": n, "quality": 1, **kw}


@pytest.fixture
def archive(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "x.db"))


def test_posts_survive_later_refreshes_without_duplicates(archive, monkeypatch):
    monkeypatch.setattr(feed, "fetch_blogs", lambda: [post(1), post(2)])
    monkeypatch.setattr(feed, "fetch_experiences", lambda: [post(9)])
    assert feed.refresh() == []
    monkeypatch.setattr(feed, "fetch_blogs", lambda: [post(2, title="Post 2 updated"), post(3)])
    feed.refresh()
    assert [b["title"] for b in feed.load()["blogs"]] == ["Post 3", "Post 2 updated", "Post 1"]


def test_archive_is_capped_to_the_newest(archive, monkeypatch):
    monkeypatch.setattr(feed, "MAX_STORED", 3)
    feed.store("blogs", [post(n) for n in range(10)])
    feed.store("experiences", [post(100)])
    assert [b["created"] for b in feed.load()["blogs"]] == [9, 8, 7]
    assert len(feed.load()["experiences"]) == 1


def test_search(archive):
    feed.store("experiences", [post(1, title="Amazon SDE2"), post(2, title="Flipkart SDE2")])
    assert [x["title"] for x in feed.load("flipkart")["experiences"]] == ["Flipkart SDE2"]


def test_both_feeds_sort_by_date_and_by_best(archive):
    feed.store("experiences", [post(1, quality=5), post(2, quality=9), post(3, quality=1)])
    feed.store("blogs", [post(11, points=90), post(12, points=500), post(13, points=80)])
    order = lambda kind, sort, **more: [x["created"] for x in feed.page(kind, sort=sort, **more)[0]]
    assert order("experiences", "Newest first") == [3, 2, 1] and order("blogs", "Newest first") == [13, 12, 11]
    assert order("experiences", "Oldest first") == [1, 2, 3] and order("blogs", "Oldest first") == [11, 12, 13]
    assert order("experiences", "Best first") == [2, 1, 3] and order("blogs", "Best first") == [12, 11, 13]
    assert order("blogs", "Oldest first", number=1, size=2) == [13]  # the order holds across pages
    assert order("blogs", "url; DROP TABLE feed_items") == [12, 11, 13]  # an unknown sort is never put into the query


def test_a_page_is_read_and_filtered_in_the_database(archive):
    feed.store("experiences", [post(n, areas=["DSA"] if n % 2 else ["HLD"], quality=n) for n in range(45)])
    items, total = feed.page("experiences", number=1, size=20)
    assert total == 45 and [x["quality"] for x in items] == list(range(24, 4, -1))  # best first, second page
    assert feed.page("experiences", area="DSA")[1] == 22
    assert feed.page("experiences", area="HLD", search="post 4")[1] == 4  # the even ones: 4, 40, 42, 44
    assert feed.page("experiences", number=9)[0] == []


def test_refresh_does_not_fetch_a_post_it_already_has(archive, monkeypatch):
    nodes = [{"topicId": str(i), "title": t, "slug": f"s{i}", "createdAt": "2099-01-01T00:00:00+00:00", "tags": [{"slug": "amazon"}],
              "reactions": [{"count": 40, "reactionType": "UPVOTE"}]} for i, t in ((1, "Amazon SDE2 Interview Experience"), (2, "Short one"))]
    bodies = []

    def fake(url, payload=None):
        if payload["query"] == feed.LIST_QUERY:
            return {"data": {"ugcArticleDiscussionArticles": {"edges": [{"node": n} for n in nodes]}}}
        bodies.append(payload["variables"]["topicId"])
        return {"data": {"ugcArticleDiscussionArticle": {"content": GOOD if payload["variables"]["topicId"] == "1" else "too short"}}}

    monkeypatch.setattr(feed, "_json", fake)
    monkeypatch.setattr(feed, "fetch_blogs", lambda: [])
    feed.refresh()
    assert sorted(bodies) == ["1", "2"] and feed.page("experiences")[1] == 1  # one kept, one turned down
    bodies.clear()
    feed.refresh()
    assert bodies == [] and feed.page("experiences")[1] == 1  # neither is fetched or judged again


def test_nothing_new_is_not_an_error_once_there_is_an_archive(archive, monkeypatch):
    feed.store("blogs", [post(1)])
    feed.store("experiences", [post(2)])
    monkeypatch.setattr(feed, "fetch_blogs", lambda: [])
    monkeypatch.setattr(feed, "fetch_experiences", lambda: [])
    assert feed.refresh() == []


def test_failed_refresh_keeps_the_archive(archive, monkeypatch):
    feed.store("blogs", [post(1)])

    def offline():
        raise OSError("offline")

    monkeypatch.setattr(feed, "fetch_experiences", offline)
    monkeypatch.setattr(feed, "fetch_blogs", offline)
    assert len(feed.refresh()) == 2
    assert len(feed.load()["blogs"]) == 1 and feed.load()["updated"] == 0


def test_no_emojis_in_the_app():
    root = Path(__file__).resolve().parent.parent
    emoji = re.compile("[\u2300-\u23ff\u2600-\u27bf\u2b50\U0001f000-\U0001faff]")
    found = []
    for folder in ("api", "ui", "resources", "utils"):
        for path in (root / folder).rglob("*"):
            if path.suffix in {".py", ".js", ".css"} and path.name != "feed.py":
                found += [f"{path.name}: {m.group(0)}" for m in emoji.finditer(path.read_text())]
    assert not found


def test_old_emoji_labels_and_verdicts_still_read():
    assert models.to_spec("\U0001f4bb Local \u00b7 qwen2.5:7b-instruct (Ollama)") == "ollama:qwen2.5:7b-instruct"
    assert models.to_spec("Local \u00b7 qwen2.5:7b-instruct (Ollama)") == "ollama:qwen2.5:7b-instruct"
    assert history.verdict_label("\u2705 Accepted 8/8") == "Accepted 8/8"
    assert history.verdict_label("") == "Code snapshot"


@pytest.mark.parametrize("key", [k for k in prompts if k.endswith("_grading_feedback_prompt")])
def test_grader_never_asks_for_a_solution(key):
    text = prompts[key].lower()
    assert "never provide the solution" in text and "model answer:" not in text and "java code" not in text


def test_refresh_async_returns_at_once_and_only_one_runs(archive, monkeypatch):
    import threading
    gate = threading.Event()
    monkeypatch.setattr(feed, "refresh", lambda: (gate.wait(5), [])[1])
    assert feed.refresh_async() is True
    assert feed.refreshing() and feed.refresh_async() is False
    gate.set()
    for t in threading.enumerate():
        if t.name == "feed-refresh":
            t.join(5)
    assert not feed.refreshing()
