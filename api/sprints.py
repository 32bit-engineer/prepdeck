"""Sprints: the study plan cut into week-sized runs of problems, each rated and reviewed.

A sprint is not stored: it is the plan's tasks, in order, filled up to one week of study time (study days x minutes a day).
What is stored is the review, so it doesn't change when the plan is later re-laid.

The rating has three parts: how you did on the problems (counted from what you actually did, in code), and a score from each
of two AI reviewers, a Product Owner (did you deliver what the sprint promised, how to plan the next one) and an Engineering Lead
(how you solved the problems, and what to practise). The reviewers' words are only ever shown as theirs."""

import datetime as dt
import json
import time
from typing import Any, Dict, List, Optional

from api import db, plan

TASK_SCORE = {"done": 1.0, "struggled": 0.4, "todo": 0.0}  # a problem you needed revision for still counts for something
WEIGHTS = (0.5, 0.25, 0.25)  # performance, product owner, engineering lead
LABELS = [(4.5, "Outstanding"), (3.5, "Strong"), (2.5, "Solid"), (1.5, "Needs work"), (0, "Rough sprint")]
REVIEWERS = {
    "product_owner": ("Product Owner", "You own the sprint's goal. Judge delivery: how much of what the sprint committed to was finished, whether the pace and the order of work were sensible, what was dropped or put off, and how the next sprint should be planned."),
    "engineering_lead": ("Engineering Lead", "You review how the candidate solves problems. Judge the quality of the work: correctness, how many tries it took, whether they got stuck on one pattern, the habits that show in their attempts, and what to practise next."),
}


def build(p: Dict[str, Any], every: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The sprints of the plan: [{n, tasks, start, end, minutes}], each filled up to a week of study time."""
    capacity = max(1, len(p["weekdays"])) * p["minutes"]
    out: List[Dict[str, Any]] = []
    for t in every:
        if not out or (out[-1]["minutes"] and out[-1]["minutes"] + t["minutes"] > capacity):
            out.append({"n": len(out) + 1, "tasks": [], "minutes": 0})
        out[-1]["tasks"].append(t)
        out[-1]["minutes"] += t["minutes"]
    for s in out:
        s["start"], s["end"] = min(t["day"] for t in s["tasks"]), max(t["day"] for t in s["tasks"])
    return out


def state(s: Dict[str, Any], today: dt.date) -> str:
    """done: every task is finished. past: its last planned day has gone by with work left. open: still running or not started."""
    if all(t["status"] != "todo" for t in s["tasks"]):
        return "done"
    return "past" if s["end"] < today.isoformat() else "open"


def performance(s: Dict[str, Any]) -> Dict[str, Any]:
    """Counted from what happened. Problems carry 70%, reading and quizzes 30%."""
    problems = [t for t in s["tasks"] if t["kind"] == "practice"]
    other = [t for t in s["tasks"] if t["kind"] != "practice"]
    share = lambda ts: sum(TASK_SCORE[t["status"]] for t in ts) / len(ts) if ts else None
    a, b = share(problems), share(other)
    if a is None and b is None:
        score = 0.0
    elif a is None:
        score = b
    elif b is None:
        score = a
    else:
        score = 0.7 * a + 0.3 * b
    return {
        "score": round(100 * score), "tasks": len(s["tasks"]), "finished": sum(t["status"] != "todo" for t in s["tasks"]),
        "problems": len(problems), "solved": sum(t["status"] == "done" for t in problems),
        "struggled": sum(t["status"] == "struggled" for t in problems), "left": sum(t["status"] == "todo" for t in problems),
    }


def label(stars: float) -> str:
    return next(name for floor, name in LABELS if stars >= floor)


def rating(perf: Dict[str, Any], reviews: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Stars out of 5 (to the half). Without a review it is the performance alone, and says so."""
    own = 5 * perf["score"] / 100
    if not reviews:
        return {"stars": round(own * 2) / 2, "reviewed": False, "label": label(own)}
    stars = WEIGHTS[0] * own + WEIGHTS[1] * reviews["product_owner"]["score"] + WEIGHTS[2] * reviews["engineering_lead"]["score"]
    return {"stars": round(stars * 2) / 2, "reviewed": True, "label": label(stars)}


def _attempts(t: Dict[str, Any]) -> List[Dict[str, Any]]:
    """What the user did on one problem task: the attempts, tries, verdicts and time."""
    ref = t["ref"]
    if ref.startswith("attempt:"):
        ids = [int(ref.split(":")[1])]
    elif t["data"].get("slug"):
        ids = [r["id"] for r in db.query("SELECT a.id FROM attempts a JOIN problems p ON p.id = a.problem_id WHERE p.bank_slug = ? AND a.started_at > ?", t["data"]["slug"], t["created"])]
    else:
        return []
    out = []
    for i in ids[:3]:
        a = db.query("SELECT started_at, ended_at, score, feedback FROM attempts WHERE id = ?", i)
        if not a:
            continue
        subs = db.query("SELECT verdict FROM submissions WHERE attempt_id = ? ORDER BY id", i)
        minutes = round((a[0]["ended_at"] - a[0]["started_at"]) / 60) if a[0]["ended_at"] else None
        out.append({"tries": len(subs), "verdicts": [v["verdict"][:40] for v in subs[-3:] if v["verdict"]], "minutes": minutes,
                    "score": a[0]["score"], "feedback": " ".join(str(a[0]["feedback"] or "").split())[:300]})
    return out


def evidence(s: Dict[str, Any]) -> str:
    """The sprint, one line per task, for the reviewers."""
    lines = []
    for t in s["tasks"]:
        line = f'- [{t["status"]}] {t["title"]} ({t["kind"]}, planned {t["day"]}, {t["minutes"]} min)'
        if t["done_day"]:
            line += f', finished {t["done_day"]}'
        for a in _attempts(t) if t["kind"] == "practice" else []:
            line += f'\n    attempt: {a["tries"]} submission(s)' + (f', last verdicts {a["verdicts"]}' if a["verdicts"] else "") + (f', {a["minutes"]} min' if a["minutes"] else "") + (f', graded {a["score"]}/5' if a["score"] is not None else "") + (f', feedback: {a["feedback"]}' if a["feedback"] else "")
        lines.append(line)
    return "\n".join(lines)


def messages_for(p: Dict[str, Any], s: Dict[str, Any], perf: Dict[str, Any]) -> List[Dict[str, str]]:
    roles = "\n".join(f'- "{k}": {name}. {about}' for k, (name, about) in REVIEWERS.items())
    system = (
        "You write the review of one sprint of a candidate's interview-preparation plan, as two reviewers:\n" + roles + "\n\n"
        "Use ONLY the facts you are given. Do not invent problems, attempts or results. Be specific and honest, not flattering: name the tasks and "
        "patterns you mean. Each reviewer gives a score from 1 to 5 (5 = excellent), a one-sentence summary, and short lists of what went well, what went wrong, "
        "and how to improve (at most 4 items each, one sentence each). If little was attempted, say so and score low.\n"
        'Reply with JSON only: {"product_owner": {"score": 1-5, "summary": "", "went_well": [], "went_wrong": [], "improve": []}, "engineering_lead": {same keys}}'
    )
    user = (f'Goal of the plan: {p["goal"]}\nSprint {s["n"]}, {s["start"]} to {s["end"]}, one week of study time ({p["minutes"]} min a day).\n'
            f'Counted: {perf["finished"]} of {perf["tasks"]} tasks finished; of {perf["problems"]} problems, {perf["solved"]} solved cleanly, '
            f'{perf["struggled"]} marked as needing revision, {perf["left"]} not done.\n\nTasks:\n{evidence(s)}')
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _list(value: Any) -> List[str]:
    return [" ".join(str(x).split())[:240] for x in value[:4] if str(x).strip()] if isinstance(value, list) else []


def parse(reply: str) -> Dict[str, Any]:
    """Keep only what the page can show. Raises ValueError if a reviewer is missing or has no usable score."""
    start, end = reply.find("{"), reply.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON in the reply")
    raw = json.loads(reply[start:end + 1])
    out = {}
    for key in REVIEWERS:
        r = raw.get(key) if isinstance(raw, dict) else None
        if not isinstance(r, dict) or not isinstance(r.get("score"), (int, float)) or isinstance(r.get("score"), bool):
            raise ValueError(f"no score from the {REVIEWERS[key][0]}")
        out[key] = {"score": max(1.0, min(5.0, float(r["score"]))), "summary": " ".join(str(r.get("summary") or "").split())[:300],
                    "went_well": _list(r.get("went_well")), "went_wrong": _list(r.get("went_wrong")), "improve": _list(r.get("improve"))}
    return out


def review(llm, n: int, today: dt.date) -> None:
    """Ask the model to review sprint n and keep the answer. APIError passes through."""
    p = plan.current()
    sprint = next((s for s in build(p, plan.tasks()) if s["n"] == n), None) if p else None
    if not sprint:
        raise ValueError("That sprint no longer exists.")
    perf = performance(sprint)
    if not perf["finished"]:
        raise ValueError("Finish at least one task in this sprint before asking for a review.")
    messages, problem, got = messages_for(p, sprint, perf), None, None
    for _ in range(2):
        try:
            got = parse("".join(llm.get_text(messages, stream=False, max_tokens=1500)))
            break
        except (ValueError, TypeError, KeyError) as err:
            problem = err
    if not got:
        raise ValueError(f"The model's review couldn't be used ({problem}). Try again, or pick a stronger grading model on the Models page.")
    if (plan.current() or {}).get("id") != p["id"]:
        raise plan.Replaced("Your plan was replaced or deleted in another tab, so this review was not kept.")
    db.execute("INSERT OR REPLACE INTO sprint_reviews (n, created, finished, data) VALUES (?,?,?,?)", n, time.time(), perf["finished"], json.dumps({"reviews": got, "performance": perf, "rating": rating(perf, got), "today": today.isoformat()}))


def reviews() -> Dict[int, Dict[str, Any]]:
    return {r["n"]: {**json.loads(r["data"]), "finished": r["finished"]} for r in db.query("SELECT n, finished, data FROM sprint_reviews")}
