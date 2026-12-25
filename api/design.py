"""LLD and HLD practice: the written questions as problems in the learner's history, and which ones they have completed."""

import re
import time

from api import db, langs, models, plan
from resources import questions

KINDS = {"lld": "Low-level design", "system_design": "High-level design"}
BAR = 4  # a review score out of 5 that counts a design as done
SCORE = re.compile(r"\n*\s*SCORE:\s*([1-5])\s*/\s*5\s*$", re.I)


def open_problem(kind: str, topic: str, difficulty: str = "") -> int:
    """The id of this design question in the user's own history, created on first use. It takes the difficulty that was asked for last."""
    text = questions.statement(kind, topic)
    if not text:
        raise ValueError("That design question does not exist.")
    starter = langs.fallback_starter("java", "lld") if kind == "lld" else ""
    with db.transaction():
        old = db.query("SELECT id, difficulty FROM problems WHERE type = ? AND statement = ?", kind, text)
        if old and difficulty and difficulty != old[0]["difficulty"]:
            db.execute("UPDATE problems SET difficulty = ? WHERE id = ?", difficulty, old[0]["id"])
        return old[0]["id"] if old else db.add_problem(kind, topic, difficulty or "Medium", text, starter, models.ENV_DEFAULT)


def done() -> set:
    """'lld:Parking Lot' for every design the learner got a passing review on."""
    return {r["key"] for r in db.query("SELECT DISTINCT key FROM activity WHERE kind = 'design' AND score >= ?", BAR)}


def split_score(review: str):
    """(the review without its score line, the score or None)."""
    m = SCORE.search(review)
    return (review[: m.start()].rstrip(), int(m.group(1))) if m else (review, None)


def record(kind: str, topic: str, score: int) -> bool:
    """Log a review. True when this one counts the design as done for the first time."""
    key = f"{kind}:{topic}"
    with db.transaction():
        first = score >= BAR and key not in done()
        plan.log("design", key, score)
    return first
