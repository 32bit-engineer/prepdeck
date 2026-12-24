"""Interview experiences (LeetCode Discuss) and engineering blog posts (Hacker News), filtered for quality and archived in the app database (title, link and a short excerpt, never the full post).

Only public read endpoints are called, and nothing about the user or their practice is sent."""

import json
import math
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, List, Optional

from api import db

LEETCODE = "https://leetcode.com/graphql/"
HN = "https://hn.algolia.com/api/v1/search_by_date"
MAX_AGE_DAYS = 400
KEEP = 100  # most new items taken from one fetch
MAX_STORED = 2000  # per kind, a couple of MB at most; the oldest posts are dropped beyond this
MAX_SEEN = 20000
MAX_URL = 700  # characters: links are looked up by, and an index only takes so much
PAGE_SIZE = 24  # full rows in a grid of 2, 3 or 4
BEST = "Best first"
SORTS = {"Newest first": "created DESC", "Oldest first": "created",
         BEST: "rank DESC, created DESC"}  # rank: the points of a blog post, how much an interview experience has to say

LIST_QUERY = """query($orderBy: ArticleOrderByEnum, $keywords: [String]!, $tagSlugs: [String!], $skip: Int, $first: Int) {
  ugcArticleDiscussionArticles(orderBy: $orderBy, keywords: $keywords, tagSlugs: $tagSlugs, skip: $skip, first: $first) {
    edges { node { topicId title slug createdAt tags { slug } reactions { count reactionType } } } } }"""
BODY_QUERY = """query($topicId: ID) { ugcArticleDiscussionArticle(topicId: $topicId) { content } }"""

AREAS = {
    "DSA": r"\b(dsa|leetcode|array|string|tree|graph|dynamic programming|binary search|linked list|heap|sliding window|time complexity|coding round)\b",
    "LLD": r"\b(lld|low[- ]level design|machine coding|object[- ]oriented|ood|class diagram|design patterns?)\b",
    "HLD": r"\b(hld|high[- ]level design|system design|scalab\w+|sharding|microservices?|distributed)\b",
}
JUNK_TITLE = re.compile(r"\b(referral|refer me|buddy|partner|resume review|roast|compensation|salary|offer comparison|which offer|should i|blind 75|cheat ?sheet|list of|questions? list|compiled|premium|discount|giveaway|help me|advice)\b", re.I)
SELLING = re.compile(r"(t\.me/|telegram|whatsapp|topmate|my course|enroll|dm me|use code)", re.I)
ROUNDS = re.compile(r"\b(round\s*\d|\d(st|nd|rd|th)\s+round|(first|second|third|final)\s+round|phone screen|onsite|on-site|bar raiser|hiring manager)\b", re.I)
EMOJI = re.compile("[⌀-⏿☀-➿⬀-⯿️‍\U0001f000-\U0001faff]")


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", EMOJI.sub("", text or "")).strip()


def _json(url: str, payload: Optional[dict] = None) -> Any:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"User-Agent": "Mozilla/5.0 (compatible; feed-reader)", "Content-Type": "application/json", "Referer": "https://leetcode.com/discuss/"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def judge_experience(title: str, body: str, votes: int, tags: List[str]) -> Optional[Dict[str, Any]]:
    """None if the post isn't worth reading, otherwise its areas, a quality score and an excerpt."""
    text = clean(re.sub(r"```.*?```|!\[.*?\]\(.*?\)|https?://\S+|[#*_>`|]", " ", body.replace("\\n", "\n"), flags=re.S))
    if JUNK_TITLE.search(title) or len(text) < 700 or len(SELLING.findall(body)) > 1:
        return None
    rounds = len(set(m.group(0).lower() for m in ROUNDS.finditer(text)))
    areas = [name for name, pattern in AREAS.items() if re.search(pattern, text + " " + " ".join(tags), re.I)]
    if not rounds or not areas:
        return None
    score = min(len(text), 5000) / 500 + 2 * min(rounds, 5) + 2 * len(areas) + 3 * math.log2(1 + max(votes, 0))
    return {"areas": areas, "quality": round(score, 1), "excerpt": text[:280]}


def known(kind: str) -> set:
    """Links already archived, plus posts already judged and turned down: neither is fetched again."""
    stored = db.query("SELECT url FROM feed_items WHERE kind = ?", kind, shared=True)
    seen = db.query("SELECT url FROM feed_seen", shared=True) if kind == "experiences" else []
    return {r["url"] for r in stored} | {r["url"] for r in seen}


def mark_seen(urls: List[str]) -> None:
    with db.connect(shared=True) as conn:
        conn.executemany("INSERT INTO feed_seen (url, seen) VALUES (?, ?) ON CONFLICT DO NOTHING", [(u, time.time()) for u in urls if web_url(u)])
        conn.execute("DELETE FROM feed_seen WHERE url NOT IN (SELECT url FROM (SELECT url FROM feed_seen ORDER BY seen DESC LIMIT ?) latest)", (MAX_SEEN,))


def fetch_experiences() -> List[Dict[str, Any]]:
    def page(args):
        order, skip = args
        data = _json(LEETCODE, {"query": LIST_QUERY, "variables": {"orderBy": order, "keywords": ["interview experience"], "tagSlugs": ["interview"], "skip": skip, "first": 50}})
        return [e["node"] for e in data["data"]["ugcArticleDiscussionArticles"]["edges"]]

    with ThreadPoolExecutor(4) as pool:
        pages = pool.map(page, [("MOST_VOTES", s) for s in (0, 50, 100, 150)] + [("MOST_RECENT", s) for s in (0, 50, 100)])
        nodes = {n["topicId"]: n for p in pages for n in p}
    now = time.time()
    have = known("experiences")
    fresh = []
    for n in nodes.values():
        created = datetime.fromisoformat(n["createdAt"]).timestamp()
        n["url"] = f"https://leetcode.com/discuss/post/{n['topicId']}/{urllib.parse.quote(n['slug'])}/"
        if now - created < MAX_AGE_DAYS * 86400 and not JUNK_TITLE.search(n["title"]) and n["url"] not in have:
            n["created"] = created
            n["votes"] = sum(r["count"] for r in n["reactions"] if r["reactionType"] == "UPVOTE") - sum(r["count"] for r in n["reactions"] if r["reactionType"] == "THUMBS_DOWN")
            fresh.append(n)

    def judge(n):
        """(post, verdict). A post whose body could not be fetched is neither kept nor turned down: it is tried again next time."""
        try:
            body = _json(LEETCODE, {"query": BODY_QUERY, "variables": {"topicId": n["topicId"]}})["data"]["ugcArticleDiscussionArticle"]["content"]
        except (OSError, ValueError, KeyError, TypeError):
            return n, "retry"
        verdict = judge_experience(n["title"], body or "", n["votes"], [t["slug"] for t in n["tags"]])
        return n, verdict and {**verdict, "title": clean(n["title"]), "votes": n["votes"], "created": n["created"], "url": n["url"]}

    with ThreadPoolExecutor(6) as pool:
        judged = list(pool.map(judge, fresh[:250]))
    mark_seen([n["url"] for n, v in judged if v is None])
    kept = [v for _, v in judged if v and v != "retry"]
    return sorted(kept, key=lambda x: x["quality"], reverse=True)[:KEEP]


BLOG_TOPICS = re.compile(r"\b(postgres\w*|mysql|sqlite|databases?|redis|kafka|kubernetes|distributed|consensus|raft|latency|cach(e|ing)|sharding|replication|microservices?|system design|load balanc\w+|postmortem|concurrency|garbage collect\w+|jvm|java|b-?trees?|indexing|queues?|rate limit\w*|observability|api design)\b", re.I)
OFF_TOPIC = re.compile(r"\b(show hn|ask hn|launch hn|llms?|gpt|claude|gemini|open-weight|breach|exposed|leaked|acquires?|raises|funding|layoffs?|outage)\b", re.I)
# well known engineering blogs: a popular post from these counts even if the title has none of the topic words
ENG_BLOGS = {"netflixtechblog.com", "engineering.fb.com", "blog.cloudflare.com", "github.blog", "slack.engineering", "dropbox.tech", "uber.com", "stripe.com", "shopify.engineering", "eng.lyft.com",
             "figma.com", "discord.com", "jepsen.io", "brooker.co.za", "martin.kleppmann.com", "martinfowler.com", "planetscale.com", "clickhouse.com", "cockroachlabs.com", "tigerbeetle.com", "fly.io", "tailscale.com", "aws.amazon.com", "allthingsdistributed.com"}
NOT_BLOGS = {"github.com", "twitter.com", "x.com", "youtube.com", "reddit.com", "news.ycombinator.com", "nytimes.com", "bloomberg.com", "reuters.com", "wsj.com", "theverge.com", "techcrunch.com", "arstechnica.com", "bbc.com", "cnbc.com", "arxiv.org"}


def judge_blog(hit: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    url, title = hit.get("url") or "", hit.get("title") or ""
    host = (urllib.parse.urlparse(url).hostname or "").removeprefix("www.")
    if not url.startswith("https://") or not host or host in NOT_BLOGS or host.startswith("status.") or ".status." in host or OFF_TOPIC.search(title):
        return None
    if not (host in ENG_BLOGS or BLOG_TOPICS.search(title)):
        return None
    if (hit.get("points") or 0) < 80 or (hit.get("num_comments") or 0) < 15:
        return None
    return {"title": clean(title), "url": url, "site": host, "points": hit["points"], "comments": hit["num_comments"],
            "created": hit["created_at_i"], "discussion": f"https://news.ycombinator.com/item?id={int(hit['objectID'])}"}


def fetch_blogs() -> List[Dict[str, Any]]:
    window = int(time.time()) - 120 * 86400
    latest = db.query("SELECT MAX(created) AS m FROM feed_items WHERE kind = 'blogs'", shared=True)[0]["m"]
    since = max(window, int(latest) - 7 * 86400) if latest else window  # a week of overlap, so points and comments of recent posts catch up

    def page(n):
        query = urllib.parse.urlencode({"tags": "story", "numericFilters": f"points>80,created_at_i>{since}", "hitsPerPage": 1000, "page": n})
        return _json(f"{HN}?{query}")

    first = page(0)
    hits = first["hits"] + [h for n in range(1, min(first.get("nbPages", 1), 6)) for h in page(n)["hits"]]
    kept = {b["url"]: b for b in map(judge_blog, hits) if b}
    return sorted(kept.values(), key=lambda b: b["created"], reverse=True)[:KEEP]


def web_url(url: Any) -> str:
    """The address if it is an http(s) link of a sane length, otherwise "". A link from another site must never be javascript:, data: and the like."""
    url = str(url or "").strip()
    return url if url.lower().startswith(("http://", "https://")) and len(url) <= MAX_URL else ""


def store(kind: str, items: List[Dict[str, Any]]) -> None:
    items = [x for x in items if web_url(x.get("url"))]  # an item with no web link is dropped
    rank = "quality" if kind == "experiences" else "points"
    with db.connect(shared=True) as conn:
        conn.executemany(
            """INSERT INTO feed_items (url, kind, title, created, rank, data) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(url) DO UPDATE SET
               kind = excluded.kind, title = excluded.title, created = excluded.created, rank = excluded.rank, data = excluded.data""",
            [(x["url"], kind, x["title"], x["created"], x.get(rank, 0), json.dumps(x)) for x in items],
        )
        conn.execute(
            "DELETE FROM feed_items WHERE kind = ? AND url NOT IN (SELECT url FROM (SELECT url FROM feed_items WHERE kind = ? ORDER BY created DESC LIMIT ?) latest)",
            (kind, kind, MAX_STORED),
        )
        conn.execute("DELETE FROM feed_pages WHERE url NOT IN (SELECT url FROM feed_items)")  # a post that left the archive takes its cached text with it


def load(search: str = "") -> Dict[str, Any]:
    out: Dict[str, Any] = {"updated": float(db.get_setting("feed.updated", "0", shared=True))}
    for kind in ("experiences", "blogs"):
        rows = db.query(
            "SELECT data FROM feed_items WHERE kind = ? AND (? = '' OR instr(lower(data), lower(?)) > 0) ORDER BY " + ("rank" if kind == "experiences" else "created") + " DESC",
            kind, search.strip(), search.strip(), shared=True,
        )
        out[kind] = [json.loads(r["data"]) for r in rows]
    return out


def page(kind: str, area: str = "", search: str = "", number: int = 0, size: int = PAGE_SIZE, sort: str = BEST):
    """(items, total): one page of the archive, in one of the SORTS. Only the page asked for is read and decoded."""
    where, args = "kind = ?", [kind]
    if search.strip():
        where += " AND instr(lower(data), lower(?)) > 0"
        args.append(search.strip())
    if area:
        where += " AND instr(data, ?) > 0"  # the list of areas in the JSON: a quoted word inside a text has its quotes escaped there
        args.append(json.dumps(area))
    total = db.query(f"SELECT COUNT(*) AS n FROM feed_items WHERE {where}", *args, shared=True)[0]["n"]
    rows = db.query(f"SELECT data FROM feed_items WHERE {where} ORDER BY {SORTS.get(sort, SORTS[BEST])}, url LIMIT ? OFFSET ?", *args, size, max(number, 0) * size, shared=True)
    return [json.loads(r["data"]) for r in rows], total


def refresh() -> List[str]:
    """Fetch both feeds and add what is new to the archive. Returns the error messages."""
    errors = []
    for kind, name, fetch in (("experiences", "LeetCode", fetch_experiences), ("blogs", "Hacker News", fetch_blogs)):
        try:
            items = fetch()
            if items:
                store(kind, items)
            elif not db.query("SELECT 1 FROM feed_items WHERE kind = ? LIMIT 1", kind, shared=True):  # nothing new is fine once there is an archive
                errors.append(f"{name} returned nothing that passed the filter.")
        except (OSError, ValueError, KeyError, TypeError) as e:
            errors.append(f"Could not reach {name}: {e}")
    if len(errors) < 2:
        db.set_setting("feed.updated", time.time(), shared=True)
    return errors


_lock = threading.Lock()
last_errors: List[str] = []


def refreshing() -> bool:
    return _lock.locked()


def refresh_async() -> bool:
    """Refresh in a background thread so nobody waits on the network. False if one is already running."""
    if not _lock.acquire(blocking=False):
        return False

    def work():
        try:
            last_errors[:] = refresh()
        finally:
            _lock.release()

    threading.Thread(target=work, daemon=True, name="feed-refresh").start()
    return True
