import threading
import time

import pytest

from api import archive, db, feed, learn, saved
from ui import saved as page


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


def test_reader_is_sandboxed_without_scripts():
    frame = archive.reader('<p onclick="x()">"quoted"</p>')
    assert "allow-scripts" not in frame and "allow-same-origin" not in frame and "&quot;quoted&quot;" in frame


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
    assert row["page"] is None and "still being fetched" in page.detail_html(row) and "fetching the text" in page.list_html("post")
    go.set()
    end = time.time() + 5
    while saved.fetching("https://b.dev/1") and time.time() < end:
        time.sleep(0.01)
    assert archive.unpack(saved.get(row["id"])["page"]) == "<p>late</p>"


def test_a_damaged_copy_says_so():
    assert "cannot be opened" in page.detail_html({"id": 1, "kind": "post", "key": "k", "url": "https://b.dev/1", "page": b"not gzip"})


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
    r = client.get(f"/saved/{good}?theme=light")
    assert r.status_code == 200 and '<html data-theme="light">' in r.text and "<h1>Hi</h1>" in r.text and "#1d1f1a" in r.text  # the app's colors, on a page saved with the old ones
    policy = r.headers["content-security-policy"]
    assert policy.startswith("sandbox ") and "allow-scripts" not in policy and "allow-same-origin" not in policy
    assert client.get(f"/saved/{good}?theme=light", headers={"If-None-Match": r.headers["etag"]}).status_code == 304
    assert client.get(f"/saved/{bad}").status_code == 404 and client.get("/saved/999").status_code == 404
    assert f'data-src="/saved/{good}"' in page.detail_html(saved.get(good)) and "data-doc" not in page.detail_html(saved.get(good))


def test_a_page_with_its_own_look_keeps_it():
    assert archive.restyle("<html><body><p>x</p></body></html>") == "<html><body><p>x</p></body></html>"


def test_the_article_route_gives_only_your_own_text_without_scripts():
    from starlette.applications import Starlette
    from starlette.testclient import TestClient
    client = TestClient(Starlette(routes=page.routes))
    saved._add("post", "k", "T", "https://b.dev/1", archive.pack(archive.markdown_page("# Hi", "https://b.dev/")))
    saved._add("post", "bad", "T", "https://b.dev/2", b"not gzip")
    good, bad = (r["id"] for r in reversed(saved.listing("post")))
    r = client.get(f"/saved/{good}?theme=light")
    assert r.status_code == 200 and '<html data-theme="light">' in r.text and "<h1>Hi</h1>" in r.text and "#1d1f1a" in r.text  # the app's colors, on a page saved with the old ones
    policy = r.headers["content-security-policy"]
    assert policy.startswith("sandbox ") and "allow-scripts" not in policy and "allow-same-origin" not in policy
    assert client.get(f"/saved/{good}?theme=light", headers={"If-None-Match": r.headers["etag"]}).status_code == 304
    assert client.get(f"/saved/{bad}").status_code == 404 and client.get("/saved/999").status_code == 404
    assert f'data-src="/saved/{good}"' in page.detail_html(saved.get(good)) and "data-doc" not in page.detail_html(saved.get(good))


def test_a_page_with_its_own_look_keeps_it():
    assert archive.restyle("<html><body><p>x</p></body></html>") == "<html><body><p>x</p></body></html>"


def test_reader_completes_addresses_and_names_the_topic(monkeypatch):
    from api import archive, learn
    url = "https://raw.example.org/repo/master/bridge/README.md"
    shown = archive.restyle(archive.markdown_page("![x](./etc/a.png) [b](../c?d=1&e=2) [t](#top) [w](https://w.example/)", url))
    assert 'src="https://raw.example.org/repo/master/bridge/etc/a.png"' in shown and 'href="https://raw.example.org/repo/master/c?d=1&amp;e=2"' in shown
    assert 'href="#top"' in shown and 'href="https://w.example/"' in shown
    monkeypatch.setattr(learn, "_page", lambda key: archive.markdown_page("## Also known as\n\n# Later"))
    assert "<article><h1>Microservices API gateway</h1>" in learn.page("architecture/microservices-api-gateway")
    monkeypatch.setattr(learn, "_page", lambda key: archive.markdown_page("# Own title"))
    assert learn.page("structural/bridge").count("<h1>") == 1
    assert f'f.setAttribute("sandbox", "{archive.SANDBOX}")' in (learn.LOCAL.parent.parent / "ui/assets/theme.js").read_text()
