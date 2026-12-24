"""Things the user bookmarked: posts (with their full text), problems and Learn topics."""

import contextvars
import logging
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Set, Tuple

from api import archive, db, learn, reading, users

log = logging.getLogger(__name__)
_downloads = ThreadPoolExecutor(4, thread_name_prefix="save-post")  # a page with its pictures can take half a minute
_fetching: Set[tuple] = set()  # (user, url) while the text is on its way
_tried: Set[tuple] = set()  # asked for since the app started


def keys(kind: str) -> Set[str]:
    return {r["key"] for r in db.query("SELECT key FROM saved WHERE kind = ?", kind)}


def listing(kind: str) -> List[Dict[str, Any]]:
    """What is saved, newest first. words and excerpt are of a post's text."""
    rows = db.query("SELECT id, key, title, url, created, length(page) AS size, words, excerpt FROM saved WHERE kind = ? ORDER BY id DESC", kind)
    for r in [r for r in rows if r["size"] and r["words"] is None][:20]:  # kept before these were noted: a few on every visit, until all are
        r["words"], r["excerpt"] = _measure(get(r["id"])["page"], r["title"])
        db.execute("UPDATE saved SET words = ?, excerpt = ? WHERE id = ?", r["words"], r["excerpt"], r["id"])
    return rows


def _measure(page: bytes, title: str) -> Tuple[int, str]:
    """How many words a kept page has, and the first of them."""
    try:
        text = archive.unpack(page)
    except (OSError, EOFError, ValueError, zlib.error):  # a damaged copy
        return 0, ""
    found = reading.article(text, title, whole=archive.READER_CSS in text)
    return found["words"], found["excerpt"]


def get(saved_id) -> Optional[Dict[str, Any]]:
    rows = db.query("SELECT * FROM saved WHERE id = ?", saved_id)
    return rows[0] if rows else None


def remove(saved_id) -> None:
    db.execute("DELETE FROM saved WHERE id = ?", saved_id)


def fetching(url: str) -> bool:
    return (users.current.get(), url) in _fetching


def _add(kind: str, key: str, title: str, url: str = "", page: Optional[bytes] = None) -> None:
    db.execute("INSERT INTO saved (kind, key, title, url, created, page) VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING", kind, key, title, url, time.time(), page)


def add_post(url: str) -> str:
    """Save a post from the feed. Its full text follows in the background. Returns what to tell the user."""
    rows = db.query("SELECT title FROM feed_items WHERE url = ?", url, shared=True)
    if not rows:
        return "That post is no longer in your feed."
    if url in keys("post"):
        return "Already saved."
    cached = db.query("SELECT page FROM feed_pages WHERE url = ?", url, shared=True)
    _add("post", url, rows[0]["title"], url, cached[0]["page"] if cached else None)
    if not cached:
        _fetch(url)
    return "Saved."


def _fetch(url: str) -> None:
    _tried.add((users.current.get(), url))
    _fetching.add((users.current.get(), url))
    _downloads.submit(contextvars.copy_context().run, _fetch_text, url)  # the context carries whose database this is


def fetch_again(url: str) -> bool:
    """For a post without text: get it now, unless that failed since the app started. A restart cuts off what was on its way."""
    if (users.current.get(), url) not in _tried:
        _fetch(url)
    return fetching(url)


def _fetch_text(url: str) -> None:
    try:
        page = archive.pack(archive.capture(url))
        db.upsert("feed_pages", "url", url=url, page=page, shared=True)  # the next person to save it skips the download
        db.execute("UPDATE saved SET page = ? WHERE kind = 'post' AND key = ?", page, url)
    except archive.ArchiveError:
        pass  # the link stays, and the page says so
    except Exception:
        log.exception("could not keep the text of a saved post")
    finally:
        _fetching.discard((users.current.get(), url))


def add_problem(problem_id) -> str:
    p = db.get_problem(problem_id) if problem_id else None
    if not p:
        return "Open a problem first."
    _add("problem", str(p["id"]), p["title"])
    return f"Saved: {p['title']}"


def add_topic(key: str) -> str:
    title = learn.title_of(key)
    if not title:
        return "That topic does not exist."
    _add("topic", key, title)
    return f"Saved: {title}"
