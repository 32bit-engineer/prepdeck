"""What the interviewer remembers about one person: the mistakes their graded debriefs listed, kept with the topic they came from.
At the start of a later session on the same topic they are shown to the model as background, so it knows what to probe.
They are the candidate's own data: one account's file (or `space`), never shared, never shown to anyone else, off with a switch, and deleted from Reset.
They are only a pointer. They are not evidence about the session that is running, they never outrank CHECKED FACTS, and they do not move the grade."""
import re
import time
from typing import List

from api import db

MAX_PER_ATTEMPT, MAX_SHOWN, KEEP_DAYS, TEXT = 6, 5, 365, 220
HEADING = re.compile(r"every mistake", re.I)
# the debrief sections that follow the list of mistakes (resources/prompts.py), or any markdown heading: where the list ends
NEXT = re.compile(r"scope and complexity|what was solid|hints? needed|follow-ups they|fix before|^\s*#+\s", re.I)
ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+(.*\S)")


def enabled() -> bool:
    return db.get_setting("memory.on", "1") == "1"


def mistakes(feedback: str) -> List[str]:
    """The mistakes a debrief lists, one short line each: the numbered items under its "Every mistake" heading."""
    out, inside = [], False
    for line in (feedback or "").splitlines():
        if not inside:
            inside = bool(HEADING.search(line))
            continue
        if NEXT.search(line):
            break
        if m := ITEM.match(line):
            out.append(re.sub(r"[*_`#]+", "", m[1]).strip()[:TEXT])
    return out[:MAX_PER_ATTEMPT]


def remember(attempt_id: int) -> int:
    """Keep the mistakes of this graded attempt. Not in Build with AI (its mistakes are about a codebase, not a topic) and not when memory is off."""
    a = db.get_attempt(attempt_id)
    if not a or not a["feedback"] or not enabled():
        return 0
    p = db.get_problem(a["problem_id"])
    if p["type"] == "ade" or p["type"] == "custom":
        return 0
    found = mistakes(a["feedback"])
    for text in found:
        db.upsert("memories", "attempt_id, text", attempt_id=attempt_id, text=text, kind=p["type"], topic=db.group_of(p["type"], p["topic"]), created=time.time())
    return len(found)


def recall(kind: str, topic: str) -> List[str]:
    """What they got wrong before on this topic first, then on this kind of interview, newest session first and each debrief's own order (largest mistake first), with repeats left out."""
    if not enabled():
        return []
    since = time.time() - KEEP_DAYS * 86400
    rows = db.query("SELECT text, topic FROM memories WHERE kind = ? AND created > ? ORDER BY attempt_id DESC, id LIMIT 60", kind, since)
    rows.sort(key=lambda r: r["topic"] != db.group_of(kind, topic))  # stable: the topic's own come first, each group keeps that order
    seen, out = set(), []
    for r in rows:
        key = re.sub(r"\W+", " ", r["text"].lower()).strip()
        if key not in seen:
            seen.add(key)
            out.append(r["text"])
    return out[:MAX_SHOWN]


NOTE = "\n\n[WHAT THEY MISSED BEFORE: "
END = "[/MISSED]"


def note(kind: str, topic: str, practice: bool) -> str:
    """The block for the system prompt, or "" when there is nothing to say."""
    items = recall(kind, topic)
    if not items:
        return ""
    use = ("You may steer them gently toward these, and say so if one comes up again. " if practice else
           "Use it only to decide what to probe: it must not make you stricter or kinder, and you never say you remember or what you were told. ")
    return (NOTE + "from this person's earlier graded sessions, written by a grader, so it can be wrong. It is background, not evidence about this session: never state it as fact, and "
            "CHECKED FACTS and what they do now outrank it. " + use + "Earlier mistakes:\n" + "\n".join(f"- {t}" for t in items) + "\n" + END)
