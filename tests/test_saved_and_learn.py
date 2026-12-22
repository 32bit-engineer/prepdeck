import pytest

from api import archive, db, feed, learn, saved


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))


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
    assert "full text" in saved.add_post("https://b.dev/1")
    row = saved.get(saved.listing("post")[0]["id"])
    assert archive.unpack(row["page"]) == "<p>the whole article</p>"
    assert saved.add_post("https://b.dev/1") == "Already saved."
    saved.remove(row["id"])
    assert saved.listing("post") == []


def test_a_post_is_downloaded_once_for_everyone_who_saves_it(monkeypatch):
    feed.store("blogs", [{"url": "https://b.dev/1", "title": "One", "created": 1}])
    fetched = []
    monkeypatch.setattr(archive, "capture", lambda url: fetched.append(url) or "<p>the whole article</p>")
    saved.add_post("https://b.dev/1")
    saved.remove(saved.listing("post")[0]["id"])  # stands in for a second user: their own list is empty
    assert "full text" in saved.add_post("https://b.dev/1")
    assert len(fetched) == 1 and archive.unpack(saved.get(saved.listing("post")[0]["id"])["page"]) == "<p>the whole article</p>"
    feed.store("blogs", [{"url": f"https://b.dev/n{i}", "title": "N", "created": 9 + i} for i in range(feed.MAX_STORED)])  # pushes the first post out of the archive
    assert db.query("SELECT 1 FROM feed_pages WHERE url = ?", "https://b.dev/1", shared=True) == []


def test_unreadable_post_is_kept_as_a_link(monkeypatch):
    feed.store("blogs", [{"url": "https://b.dev/1", "title": "One", "created": 1}])

    def fail(url):
        raise archive.ArchiveError("No text.")

    monkeypatch.setattr(archive, "capture", fail)
    assert "link only" in saved.add_post("https://b.dev/1")
    assert saved.listing("post")[0]["size"] is None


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
