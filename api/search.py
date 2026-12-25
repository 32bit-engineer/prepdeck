"""Find problems by what they are about, not only by what their title says.
Two rankers, blended: BM25 on the words (title, tags and the start of the statement) and closeness in meaning (api/vectors.py).
Words alone cannot be trusted: "hello world" scores as well as a real question, so the words only count once meaning says the question is about problems.
With no embedding model, or one that is slow or down, find() gives nothing and the search box keeps its plain title match; it is never held up or made noisier."""
import json
import logging
import math
import re
import threading
from collections import Counter
from typing import Dict, List, Optional

from api import bank, vectors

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
        rows = bank._query("SELECT slug, title, tags, statement FROM bank")
        docs = {}
        for r in rows:
            tags = " ".join(json.loads(r["tags"] or "[]"))
            docs[r["slug"]] = Counter(words(f"{r['title']} {r['title']} {r['title']} {tags} {tags} {(r['statement'] or '')[:500]}"))
        length = {s: sum(c.values()) for s, c in docs.items()}
        df = Counter(w for c in docs.values() for w in c)
        _index.update(stamp=stamp, titles={r["slug"]: tuple(words(r["title"])) for r in rows}, docs=docs, length=length, avg=(sum(length.values()) / len(length)) if length else 1, df=df, blurbs={r["slug"]: _blurb(r) for r in rows})
    return _index


def bm25(query: str, k: int = TOP) -> List[str]:
    ix = _built()
    if not ix or not ix["docs"]:
        return []
    n, scores = len(ix["docs"]), Counter()
    for w in set(words(query)):
        df = ix["df"].get(w, 0)
        if not df:
            continue
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        for slug, c in ix["docs"].items():
            if w in c:
                scores[slug] += idf * c[w] * (K1 + 1) / (c[w] + K1 * (1 - B + B * ix["length"][slug] / ix["avg"]))
    return [s for s, _ in scores.most_common(k)]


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
    [] when meaning cannot say the question is about problems (no model, a slow one, or nonsense)."""
    by_meaning = meaning(query)
    if not by_meaning:
        return []
    by_words = bm25(query)
    ix = _built()
    exact = [s for s, t in (ix["titles"].items() if ix else []) if t and t == tuple(words(query))]  # the title itself comes first, whatever the rankers say
    blend: Counter = Counter({s: 1.0 for s in exact})
    for ranking in (by_words, by_meaning or []):
        for i, slug in enumerate(ranking):
            blend[slug] += 1 / (60 + i)
    return [s for s, _ in blend.most_common(k)]


def similar(slug: str, k: int = 6) -> List[str]:
    """Problems like this one: nearest in meaning if there is a model, else the ones whose words overlap most."""
    near = vectors.like("problem", slug, k)
    if near:
        return [ref for ref, _ in near]
    ix = _built()
    return [s for s in bm25(ix["blurbs"][slug] if ix and slug in ix["blurbs"] else "", k + 1) if s != slug][:k]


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
