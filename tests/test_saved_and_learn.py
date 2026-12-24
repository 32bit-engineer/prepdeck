import base64
import json
import threading
import time

import pytest

from api import archive, db, feed, learn, saved
from ui import learn as learn_page, saved as page


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))


def save_and_wait(url):
    message = saved.add_post(url)
    end = time.time() + 5
    while saved.fetching(url) and time.time() < end:  # the text comes in the background
        time.sleep(0.01)
    return message


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://127.0.0.1:7860/", "http://localhost/", "http://192.168.1.1/", "http://169.254.169.254/"])
def test_refuses_to_fetch_private_addresses(url):
    with pytest.raises(archive.ArchiveError):
        archive.fetch(url, 1000)


def test_copy_has_styles_and_images_inline_and_no_scripts(monkeypatch):
    files = {"https://b.dev/s.css": (b"p{color:red;background:url(bg.png)}", "text/css"), "https://b.dev/pic.png": (b"PNG", "image/png")}
    monkeypatch.setattr(archive, "fetch", lambda url, limit: (*files[url], url))
    out = archive.self_contained('<html><head><link rel="stylesheet" href="/s.css"><script>evil()</script></head><body><p>Hi</p><img src="pic.png"></body></html>', "https://b.dev/post")
    assert "color:red" in out and 'url("https://b.dev/bg.png")' in out
    assert "data:image/png;base64," in out and "evil" not in out and "Content-Security-Policy" in out


def test_save_post_with_text_then_remove(monkeypatch):
    feed.store("blogs", [{"url": "https://b.dev/1", "title": "One", "created": 1}])
    monkeypatch.setattr(archive, "capture", lambda url: "<p>the whole article</p>")
    assert save_and_wait("https://b.dev/1") == "Saved."
    row = saved.get(saved.listing("post")[0]["id"])
    assert archive.unpack(row["page"]) == "<p>the whole article</p>"
    assert saved.add_post("https://b.dev/1") == "Already saved."
    saved.remove(row["id"])
    assert saved.listing("post") == []


def test_a_post_is_downloaded_once_for_everyone_who_saves_it(monkeypatch):
    feed.store("blogs", [{"url": "https://b.dev/1", "title": "One", "created": 1}])
    fetched = []
    monkeypatch.setattr(archive, "capture", lambda url: fetched.append(url) or "<p>the whole article</p>")
    save_and_wait("https://b.dev/1")
    saved.remove(saved.listing("post")[0]["id"])  # stands in for a second user: their own list is empty
    assert save_and_wait("https://b.dev/1") == "Saved."
    assert len(fetched) == 1 and archive.unpack(saved.get(saved.listing("post")[0]["id"])["page"]) == "<p>the whole article</p>"
    feed.store("blogs", [{"url": f"https://b.dev/n{i}", "title": "N", "created": 9 + i} for i in range(feed.MAX_STORED)])  # pushes the first post out of the archive
    assert db.query("SELECT 1 FROM feed_pages WHERE url = ?", "https://b.dev/1", shared=True) == []


def test_unreadable_post_is_kept_as_a_link(monkeypatch):
    feed.store("blogs", [{"url": "https://b.dev/1", "title": "One", "created": 1}])

    def fail(url):
        raise archive.ArchiveError("No text.")

    monkeypatch.setattr(archive, "capture", fail)
    assert save_and_wait("https://b.dev/1") == "Saved."
    row = saved.get(saved.listing("post")[0]["id"])
    assert row["page"] is None and "Only the link" in page.detail_html(row)


def test_a_slow_post_is_saved_at_once(monkeypatch):
    feed.store("blogs", [{"url": "https://b.dev/1", "title": "One", "created": 1}])
    go = threading.Event()
    monkeypatch.setattr(archive, "capture", lambda url: go.wait(5) and "<p>late</p>")
    assert saved.add_post("https://b.dev/1") == "Saved."
    row = saved.get(saved.listing("post")[0]["id"])
    shown = page.detail_html(row)
    assert row["page"] is None and "Getting the text" in shown and "data-again" in shown and "Its text is on the way" in page.list_html("post")  # reader.js asks again by itself
    go.set()
    end = time.time() + 5
    while saved.fetching("https://b.dev/1") and time.time() < end:
        time.sleep(0.01)
    assert archive.unpack(saved.get(row["id"])["page"]) == "<p>late</p>" and "data-again" not in page.detail_html(saved.get(row["id"]))


def test_a_damaged_copy_says_so():
    saved._add("post", "k", "T", "https://b.dev/1", b"not gzip")
    row = saved.get(saved.listing("post")[0]["id"])
    assert "cannot be opened" in page.detail_html(row) and "min read" not in page.list_html("post")


def test_only_posts_from_the_feed_can_be_fetched(monkeypatch):
    monkeypatch.setattr(archive, "capture", lambda url: pytest.fail("fetched an arbitrary url"))
    assert "no longer" in saved.add_post("https://not-in-feed.dev/")


def test_save_problem_and_topic_once():
    pid = db.add_problem("coding", "Tries", "Hard", "## Word search", "", "m")
    saved.add_problem(pid); saved.add_problem(pid)
    saved.add_topic("solid/open-closed")
    assert [r["title"] for r in saved.listing("problem")] == ["Word search"]
    assert [r["title"] for r in saved.listing("topic")] == ["Open/closed"]
    assert "does not exist" in saved.add_topic("solid/nope")


def test_solid_lessons_exist_offline():
    for slug, _ in next(t for c, _, _, t in learn.CATALOG if c == "solid"):
        assert "Where you see it in industry" in learn.page(f"solid/{slug}")


def test_remote_topic_is_downloaded_once(monkeypatch):
    calls = []
    monkeypatch.setattr(archive, "fetch", lambda url, limit: calls.append(url) or (b"---\ntitle: x\n---\n## Intent\nSwap algorithms.", "text/plain", url))
    first = learn.page("behavioral/strategy")
    assert learn.page("behavioral/strategy") == first and len(calls) == 1
    assert "Swap algorithms" in first and "MIT" in first and "title: x" not in first


def test_the_article_route_gives_only_your_own_text_without_scripts():
    from starlette.applications import Starlette
    from starlette.testclient import TestClient
    client = TestClient(Starlette(routes=page.routes))
    saved._add("post", "k", "T", "https://b.dev/1", archive.pack(archive.markdown_page("# Hi", "https://b.dev/")))
    saved._add("post", "bad", "T", "https://b.dev/2", b"not gzip")
    good, bad = (r["id"] for r in reversed(saved.listing("post")))
    r = client.get(f"/saved/{good}")
    assert r.status_code == 200 and "<h1>Hi</h1>" in r.text
    policy = r.headers["content-security-policy"]
    assert policy.startswith("sandbox ") and "allow-scripts" not in policy and "allow-same-origin" not in policy and "script-src 'none'" in policy
    assert client.get(f"/saved/{good}", headers={"If-None-Match": r.headers["etag"]}).status_code == 304
    assert client.get(f"/saved/{bad}").status_code == 404 and client.get("/saved/999").status_code == 404


def test_a_saved_page_is_read_in_the_app_with_its_pictures():
    from starlette.applications import Starlette
    from starlette.testclient import TestClient
    client, drawing = TestClient(Starlette(routes=page.routes)), b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    words = "Words of an article that somebody wrote, long enough to be one of its real paragraphs and not a menu. " * 5
    saved._add("post", "k", "A post", "https://b.dev/1", archive.pack(f'<article><h2>Part</h2><p>{words}</p><script>alert(1)</script><img src="data:image/svg+xml;base64,{base64.b64encode(drawing).decode()}"><p>{words}</p></article>'))
    saved._add("post", "thin", "Hardly a page", "https://b.dev/2", archive.pack("<p>Loading...</p>"))
    row, thin = (saved.get(r["id"]) for r in reversed(saved.listing("post")))
    shown, cards = page.detail_html(row), page.list_html("post")
    assert words.strip() in shown and "<script" not in shown and 'data-to="s-1"' not in shown  # one heading needs no outline
    assert "1 min read, saved today" in cards and "Words of an article" in cards and f'href="#saved/{row["id"]}"' in cards
    at = shown.split('<img src="')[1].split('"')[0]
    picture = client.get(at)
    assert picture.content == drawing and picture.headers["content-security-policy"].startswith("sandbox; default-src 'none'")  # opened by itself, its script does not run
    assert client.get(f"/saved/{row['id']}/img/nope").status_code == 404 and client.get("/saved/999/img/" + at.split("/")[-1]).status_code == 404
    assert "could not be turned into an article" in page.detail_html(thin) and f'href="/saved/{thin["id"]}"' in page.detail_html(thin)


def test_a_post_saved_before_its_words_were_counted_gets_them_on_the_next_visit():
    saved._add("post", "k", "T", "https://b.dev/1", archive.pack("<p>" + "word " * 500 + "</p>"))
    assert saved.listing("post")[0]["words"] == 500
    assert db.query("SELECT words, excerpt FROM saved")[0]["words"] == 500


def test_a_topic_opens_counts_as_read_and_can_be_saved_and_taken_out():
    ask = lambda key: json.dumps({"key": key})
    key, home, view, mark = learn_page.show(ask("solid/open-closed"))
    assert key == "solid/open-closed" and mark == "" and '<h1 tabindex="-1">Open/closed</h1>' in view and "SOLID principles, 2 of 5" in view
    assert "1 of 45 read" in home and "Continue" in home
    assert 'href="#learn/solid/single-responsibility" class="before"' in view and 'href="#learn/solid/liskov-substitution" class="after"' in view
    assert "data-saved" in learn_page.save(ask(key)) and saved.keys("topic") == {key} and "data-saved" in learn_page.refresh(key)[1]
    assert learn_page.save(ask(key)) == "" and saved.keys("topic") == set()
    for wrong in ("solid/nope", "", "<script>"):
        assert "data-gone" in learn_page.show(ask(wrong))[2]
    assert "data-gone" in learn_page.show("not json")[2]


def test_a_topic_that_does_not_load_says_so_and_does_not_count_as_read(monkeypatch):
    def fail(key):
        raise archive.ArchiveError("No answer from the site.")

    monkeypatch.setattr(learn, "page", fail)
    view = learn_page.show(json.dumps({"key": "behavioral/strategy"}))[2]
    assert "No answer from the site." in view and "data-ask-again" in view and learn_page.read_keys() == set()


def test_a_topic_is_named_once(monkeypatch):
    monkeypatch.setattr(learn, "_page", lambda key: archive.markdown_page("## Also known as\n\n# Later"))
    assert "<article><h1>Microservices API gateway</h1>" in learn.page("architecture/microservices-api-gateway")
    monkeypatch.setattr(learn, "_page", lambda key: archive.markdown_page("# Own title"))
    assert learn.page("structural/bridge").count("<h1>") == 1
    assert learn_page.topic_html("structural/bridge").count("<h1") == 1
