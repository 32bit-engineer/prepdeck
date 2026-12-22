"""Things the user bookmarked: posts (with their full text), problems and Learn topics."""

import time
from typing import Any, Dict, List, Optional, Set

from api import archive, db, learn


def keys(kind: str) -> Set[str]:
    return {r["key"] for r in db.query("SELECT key FROM saved WHERE kind = ?", kind)}


def listing(kind: str) -> List[Dict[str, Any]]:
    return db.query("SELECT id, key, title, url, created, length(page) AS size FROM saved WHERE kind = ? ORDER BY id DESC", kind)


def get(saved_id) -> Optional[Dict[str, Any]]:
    rows = db.query("SELECT * FROM saved WHERE id = ?", saved_id)
    return rows[0] if rows else None


def remove(saved_id) -> None:
    db.execute("DELETE FROM saved WHERE id = ?", saved_id)


def _add(kind: str, key: str, title: str, url: str = "", page: Optional[bytes] = None) -> None:
    db.execute("INSERT OR IGNORE INTO saved (kind, key, title, url, created, page) VALUES (?,?,?,?,?,?)", kind, key, title, url, time.time(), page)


def add_post(url: str) -> str:
    """Save a post from the feed with its full text. Returns what to tell the user."""
    rows = db.query("SELECT title FROM feed_items WHERE url = ?", url, shared=True)
    if not rows:
        return "That post is no longer in your feed."
    if url in keys("post"):
        return "Already saved."
    cached = db.query("SELECT page FROM feed_pages WHERE url = ?", url, shared=True)
    if cached:
        page = cached[0]["page"]
    else:
        try:
            page = archive.pack(archive.capture(url))
        except archive.ArchiveError as e:
            _add("post", url, rows[0]["title"], url)
            return f"Saved the link only. {e}"
        db.execute("INSERT OR REPLACE INTO feed_pages (url, page) VALUES (?, ?)", url, page, shared=True)  # the next person to save it skips the download
    _add("post", url, rows[0]["title"], url, page)
    return f"Saved with full text ({max(1, len(page) // 1024)} KB)."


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
