"""Find problems by what they are about, not only by what their title says.
Two rankers, blended: BM25 on the words (title, tags and the start of the statement) and closeness in meaning (api/vectors.py).
With no embedding model, one that is slow or down, or nothing close in meaning, the words decide alone. Then a problem has to hold at least half of what
was asked for, or every question would find something. The name of a topic always finds the problems of that topic."""
import json
import logging
import math
import re
import threading
from collections import Counter
from typing import Dict, List, Optional

from api import bank, vectors

RANK = ("Easy", "Medium", "Hard")
K1, B, TOP = 1.4, 0.75, 60  # BM25 settings; how many of each ranker go into the blend
STOP = set("a an and are as at be by for from given in is it its of on or return that the their then there this to up with you your can each if not no all any".split())
WAIT = 1.5  # seconds a search may wait for the embedding model
_index: Dict[str, object] = {}
_embedding = threading.Lock()


def words(text: str) -> List[str]:
    """Lower-case words without the little ones, plural endings cut ("islands" is "island")."""
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]


def _blurb(row) -> str:
    """What stands for a problem: its title, tags and the first part of the statement."""
    tags = ", ".join(json.loads(row["tags"] or "[]"))
    return f"{row['title']}. {tags}. {(row['statement'] or '')[:500]}"


def _built():
    """The word index, rebuilt only when the bank file changes."""
    try:
        stamp = bank.path().stat().st_mtime_ns
    except OSError:
        return None
    if _index.get("stamp") != stamp:
        rows = bank._query("SELECT slug, title, tags, statement, difficulty FROM bank ORDER BY num")
        docs, tagged = {}, {r["slug"]: json.loads(r["tags"] or "[]") for r in rows}
        for r in rows:
            tags = " ".join(tagged[r["slug"]])
            docs[r["slug"]] = Counter(words(f"{r['title']} {r['title']} {r['title']} {tags} {tags} {(r['statement'] or '')[:500]}"))
        length = {s: sum(c.values()) for s, c in docs.items()}
        df = Counter(w for c in docs.values() for w in c)
        topics: Dict[tuple, List[str]] = {}  # the words of a topic's name -> its problems, easiest first
        for r in sorted(rows, key=lambda r: RANK.index(r["difficulty"])):
            for t in tagged[r["slug"]]:
                topics.setdefault(tuple(words(t)), []).append(r["slug"])
        _index.update(stamp=stamp, tags={s: set(t) for s, t in tagged.items()}, topics=topics, title_df=Counter(w for r in rows for w in set(words(r["title"]))), titles={r["slug"]: tuple(words(r["title"])) for r in rows}, docs=docs, length=length, avg=(sum(length.values()) / len(length)) if length else 1, df=df, blurbs={r["slug"]: _blurb(r) for r in rows})
    return _index


def _weight(n: int, df: int) -> float:
    """How much a word says: the fewer problems have it, the more."""
    return math.log(1 + (n - df + 0.5) / (df + 0.5))


def bm25(query: str, k: int = TOP, least: float = 0) -> List[str]:
    """least: the part of the question, from 0 to 1 by weight, that a problem must hold. A word no problem has counts as asked for and missing."""
    ix = _built()
    if not ix or not ix["docs"]:
        return []
    n, scores, held, asked = len(ix["docs"]), Counter(), Counter(), 0.0
    for w in set(words(query)):
        idf = _weight(n, ix["df"][w])
        asked += idf
        for slug, c in ix["docs"].items():
            if w in c:
                held[slug] += idf
                scores[slug] += idf * c[w] * (K1 + 1) / (c[w] + K1 * (1 - B + B * ix["length"][slug] / ix["avg"]))
    return [s for s, _ in scores.most_common() if held[s] >= least * asked][:k]


PROBES = ["zzzzqq", "asdf kjhg", "lorem ipsum dolor", "banana smoothie recipe", "what is the weather today", "hello"]
_floor: Dict[str, float] = {}


def floor() -> float:
    """How close the nearest problem gets to words that mean nothing here, for the current model. Meaning search always has a nearest problem, even for
    "zzzzqq", so only what beats this is believed. Measured once per model, so it needs no setting per model. 0 when it cannot be measured."""
    model = vectors.setup()[2]
    if model not in _floor:
        tops = [vectors.search("problem", p, 1, wait=WAIT) for p in PROBES]
        _floor[model] = max(t[0][1] for t in tops) if all(tops) else 0.0
    return _floor[model]


def meaning(query: str, k: int = TOP) -> Optional[List[str]]:
    found = vectors.search("problem", query, k, wait=WAIT)
    return [ref for ref, score in found if score > floor()] if found else None


def find(query: str, k: int = 7) -> List[str]:
    """Slugs best first: the two rankers blended by rank (reciprocal rank fusion), so neither one's scale has to match the other's.
    [] for signs without a letter or digit, and for words that are not about problems."""
    ix = _built()
    if not ix or not re.search(r"[^\W_]", query):
        return []
    asked = tuple(words(query))
    exact = [s for s, t in ix["titles"].items() if t and t == asked]  # the title itself comes first, whatever the rankers say
    if asked in ix["topics"]:
        return list(dict.fromkeys(exact + ix["topics"][asked]))[:k]
    by_meaning = meaning(query)
    blend: Counter = Counter({s: 1.0 for s in exact})
    for ranking in ((bm25(query), by_meaning) if by_meaning else (bm25(query, least=0.5),)):
        for i, slug in enumerate(ranking):
            blend[slug] += 1 / (60 + i)
    return [s for s, _ in blend.most_common(k)]


def _shared(a: set, b: set, df: Counter, n: int) -> float:
    """How much two sets of words have in common, 0 to 1. Rare ones count more."""
    size = lambda s: sum(_weight(n, df[w]) ** 2 for w in s)
    return size(a & b) / math.sqrt(size(a) * size(b)) if a & b else 0.0


def similar(slug: str, k: int = 6) -> List[str]:
    """Problems like this one: nearest in meaning if there is a model. Else they share a topic with it, and the closest in topics, title and text come first."""
    near = vectors.like("problem", slug, k)
    if near:
        return [ref for ref, _ in near]
    ix = _built()
    if not ix or slug not in ix["docs"]:
        return []
    n, tags, title, text = len(ix["docs"]), ix["tags"][slug], ix["titles"][slug], set(ix["docs"][slug])
    tag_df = Counter(t for of in ix["tags"].values() for t in of)
    inside = lambda a, b: len(a) > 1 and f" {' '.join(a)} " in f" {' '.join(b)} "  # Two Sum in Two Sum II
    scores = {s: _shared(tags, ix["tags"][s], tag_df, n) + _shared(set(title), set(t), ix["title_df"], n) + _shared(text, set(ix["docs"][s]), ix["df"], n) + (inside(title, t) or inside(t, title))
              for s, t in ix["titles"].items() if s != slug and tags & ix["tags"][s]}
    return sorted(scores, key=scores.get, reverse=True)[:k]


def index_in_background() -> None:
    """Embed every problem that has no vector yet for the current model. Runs once, off the request, and does nothing when there is no model or the bank is not there."""
    if not vectors.setup() or not bank.count() or not _embedding.acquire(blocking=False):
        return

    def work():
        try:
            ix = _built()
            if ix:
                done = vectors.store("problem", ix["blurbs"])
                floor()  # measured now, so the first search does not pay for it
                logging.info("embedded %d problems for search", done)
        except Exception:
            logging.exception("embedding the problems failed")
        finally:
            _embedding.release()

    threading.Thread(target=work, daemon=True, name="embed-problems").start()
