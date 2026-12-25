"""Study plans. A model drafts the outline (phases, topics, how much of each) from what the user tells us about themselves.

Everything after that is plain code: the outline is validated against what the app can actually track, turned into tasks,
laid out over the user's study days, ticked off from their activity and re-laid when they miss a day or get stuck."""

import datetime as dt
import json
import time
import re
from typing import Any, Dict, List, Optional

from api import bank, db, learn
from resources.data import topic_lists

DURATIONS = {"1 week": 7, "2 weeks": 14, "1 month": 30, "3 months": 91, "6 months": 182, "1 year": 365}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MAX_DAYS = 3 * 365
MINUTES = {"coding": {"Easy": 30, "Medium": 45, "Hard": 60}, "lld": {"Easy": 45, "Medium": 60, "Hard": 75}, "system_design": {"Easy": 45, "Medium": 60, "Hard": 75}}
VERBS = {"coding": "Solve", "lld": "LLD", "system_design": "HLD"}
QUIZZES = {"dsa": "DSA", "lld": "Low-level design", "hld": "System design", "patterns": "Design patterns", "googliness": "Googleyness and behavioral"}
EASIER = {"Hard": "Medium", "Medium": "Easy", "Easy": "Easy"}


def _task(kind: str, title: str, minutes: int, **data) -> Dict[str, Any]:
    return {"kind": kind, "title": title, "minutes": minutes, "data": data}


def read(key: str) -> Dict[str, Any]:
    return _task("read", f"Read: {learn.title_of(key)}", 20, key=key)


def practice(type_: str, topic: str, difficulty: str) -> Dict[str, Any]:
    return _task("practice", f"{VERBS[type_]}: {topic} ({difficulty})", MINUTES[type_][difficulty], type=type_, topic=topic, difficulty=difficulty)


def quiz(category: str) -> Dict[str, Any]:
    return _task("quiz", f"Quick quiz: {QUIZZES[category]}", 10, category=category)


def layout(minutes: List[int], start: dt.date, weekdays: List[int], per_day: int, used: int = 0) -> List[dt.date]:
    """A date for each task, in order. A task longer than a whole day's time still gets a day to itself."""
    day, out = start, []
    while day.weekday() not in weekdays:
        day, used = day + dt.timedelta(1), 0
    for m in minutes:
        if used and used + m > per_day:
            day, used = day + dt.timedelta(1), 0
            while day.weekday() not in weekdays:
                day += dt.timedelta(1)
        out.append(day)
        used += m
    return out


def current() -> Optional[Dict[str, Any]]:
    rows = db.query("SELECT * FROM plans ORDER BY id DESC LIMIT 1")
    return {**rows[0], "weekdays": json.loads(rows[0]["weekdays"])} if rows else None


def tasks() -> List[Dict[str, Any]]:
    return [{**r, "data": json.loads(r["data"])} for r in db.query("SELECT * FROM plan_tasks ORDER BY pos, id")]


LEVELS = {"new": "new to it", "some": "has practiced some", "comfortable": "comfortable", "skip": "does not want this area in the plan"}
AREAS = {"dsa": "DSA", "lld": "Low-level design", "hld": "System design", "behavioral": "Behavioral"}
MAX_TASKS = 2500


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def check_brief(raw: Dict[str, Any], today: dt.date) -> Dict[str, Any]:
    """What we need to know before asking a model for a plan. Raises ValueError with a message for the user."""
    if not isinstance(raw, dict):
        raise ValueError("Fill in the plan details and try again.")
    brief = {
        "name": _text(raw.get("name"), 80), "role": _text(raw.get("role"), 120), "companies": _text(raw.get("companies"), 200),
        "experience": _text(raw.get("experience"), 40), "notes": str(raw.get("notes") or "").strip()[:1500],
    }
    if not brief["name"]:
        raise ValueError("Give your plan a name.")
    if not brief["role"]:
        raise ValueError("Tell us the role you are preparing for.")
    given = raw.get("levels") if isinstance(raw.get("levels"), dict) else {}
    brief["levels"] = {k: given.get(k) for k in AREAS}
    missing = [AREAS[k] for k, v in brief["levels"].items() if v not in LEVELS]
    if missing:
        raise ValueError("Tell us where you are with: " + ", ".join(missing))
    if all(v == "skip" for v in brief["levels"].values()):
        raise ValueError("Keep at least one area in the plan.")
    try:
        brief["days"], brief["minutes"] = int(raw.get("days") or 0), int(raw.get("minutes") or 0)
    except (TypeError, ValueError):
        raise ValueError("Choose how long you have and how much time a day.")
    if not 1 <= brief["days"] <= MAX_DAYS:
        raise ValueError(f"Choose a length between 1 and {MAX_DAYS} days.")
    if not 15 <= brief["minutes"] <= 720:
        raise ValueError("Choose between 15 minutes and 12 hours a day.")
    days = raw.get("weekdays") if isinstance(raw.get("weekdays"), list) else []
    brief["weekdays"] = [d for d in WEEKDAYS if d in days]
    if not brief["weekdays"]:
        raise ValueError("Pick at least one day of the week to study on.")
    if not _study_days(today, brief["days"], brief["weekdays"]):
        raise ValueError("None of the days you picked falls inside this plan. Add more days.")
    return brief


def _study_days(today: dt.date, days: int, weekdays: List[str]) -> List[dt.date]:
    return [d for d in (today + dt.timedelta(n) for n in range(days)) if WEEKDAYS[d.weekday()] in weekdays]


def messages_for(brief: Dict[str, Any], minutes_available: int, change: str = "", finished: str = "") -> List[Dict[str, str]]:
    articles = "; ".join(f"{cat}/{slug}" for cat, _, _, topics in learn.CATALOG for slug, _ in topics)
    system = f"""You are an experienced interview coach who writes personal study plans for software engineers.
Reply with ONE JSON object and nothing else, in this shape:
{{"summary": "2-3 sentences to the candidate on how this plan gets them there",
 "phases": [{{"title": "short name", "goal": "one sentence: what they can do at the end of it",
   "items": [
     {{"kind": "practice", "type": "coding", "topic": "Sliding Window", "difficulty": "Easy", "count": 3}},
     {{"kind": "read", "key": "solid/open-closed"}},
     {{"kind": "quiz", "category": "dsa", "count": 2}}]}}]}}

Rules:
- 2 to 6 phases, in the order to study them. Items within a phase are in study order.
- practice.type is coding, lld or system_design. practice.topic must be copied exactly from the list for that type. difficulty is Easy, Medium or Hard.
- coding topics: {json.dumps(topic_lists["coding"])}
- lld topics: {json.dumps(topic_lists["lld"])}
- system_design topics: {json.dumps(topic_lists["system_design"])}
- read.key must be one of: {articles}
- quiz.category is one of: {", ".join(QUIZZES)}
- A problem takes about: coding 30/45/60 minutes for Easy/Medium/Hard, lld 45/60/75, system_design 45/60/75. An article takes 20, a quiz 10.
- Choose counts so the whole plan adds up to roughly {minutes_available} minutes.
- Start from the candidate's level: basics first where they are new, skip basics where they are comfortable, leave out areas they don't want. Give their weak spots extra time. Read before practising something new. Put quizzes after the material they test. End with harder, mixed practice."""
    lines = [f"Role: {brief['role']}", f"Target companies: {brief['companies'] or 'not specified'}", f"Experience: {brief['experience'] or 'not specified'}"]
    lines += [f"{AREAS[k]}: {LEVELS[v]}" for k, v in brief["levels"].items()]
    lines += [f"Time: {brief['days']} days, {brief['minutes']} minutes on each of {', '.join(brief['weekdays'])}. About {minutes_available} minutes in total.",
              f"In their words: {brief['notes'] or 'nothing more'}"]
    if change:
        lines += [f"They already have a plan and have finished: {finished or 'nothing yet'}.", f"Write the plan for the REMAINING time only, with this change they asked for: {change}"]
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(lines)}]


def parse_outline(reply: str) -> Dict[str, Any]:
    """The model's reply, keeping only what the app knows how to schedule and track. Raises ValueError if nothing is left."""
    start, end = reply.find("{"), reply.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON in the reply")
    raw = json.loads(reply[start:end + 1])
    if not isinstance(raw, dict) or not isinstance(raw.get("phases"), list):
        raise ValueError("no phases in the reply")
    phases = []
    for p in raw["phases"][:8]:
        if not isinstance(p, dict) or not isinstance(p.get("items"), list):
            continue
        items = []
        for it in p["items"][:80]:
            if not isinstance(it, dict):
                continue
            count = it.get("count", 1)
            count = max(1, min(int(count), 300)) if isinstance(count, (int, float)) else 1
            kind = it.get("kind")
            if kind == "practice":
                t, topic, d = it.get("type"), it.get("topic"), it.get("difficulty")
                if t in MINUTES and topic in topic_lists[t] and d in MINUTES[t]:
                    items.append({"kind": kind, "type": t, "topic": topic, "difficulty": d, "count": count})
            elif kind == "read" and isinstance(it.get("key"), str) and learn.title_of(it["key"]):
                items.append({"kind": kind, "key": it["key"]})
            elif kind == "quiz" and it.get("category") in QUIZZES:
                items.append({"kind": kind, "category": it["category"], "count": min(count, 60)})
        if items:
            phases.append({"title": _text(p.get("title"), 80) or f"Phase {len(phases) + 1}", "goal": _text(p.get("goal"), 300), "items": items})
    if not phases:
        raise ValueError("no usable tasks in the reply")
    return {"summary": _text(raw.get("summary"), 700), "phases": phases}


def draft(llm, messages: List[Dict[str, str]]) -> Dict[str, Any]:
    """Ask the model for an outline, with one retry if the reply can't be used. APIError passes through."""
    problem = None
    for _ in range(2):
        reply = "".join(llm.get_text(messages, stream=False, max_tokens=4000))
        try:
            return parse_outline(reply)
        except (ValueError, TypeError) as err:
            problem = err
    raise ValueError(f"The model didn't return a plan this app can use ({problem}). Try again, or pick a stronger grading model on the Models page.")


def bank_task(p: Dict[str, Any], topic: str) -> Dict[str, Any]:
    d = p["difficulty"]
    return _task("practice", f"Solve: {p['title']}", MINUTES["coding"].get(d, 45), type="coding", topic=topic, difficulty=d, slug=p["slug"])


def expand(outline: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Outline -> ordered tasks. DSA practice becomes specific problems from the bank when there are any."""
    used = set(bank.solved())
    out: List[Dict[str, Any]] = []
    for n, phase in enumerate(outline["phases"]):
        for it in phase["items"]:
            if it["kind"] == "read":
                made = [read(it["key"])]
            elif it["kind"] == "quiz":
                made = [quiz(it["category"]) for _ in range(it["count"])]
            else:
                picks = bank.for_pattern(it["topic"], it["difficulty"], used, it["count"]) if it["type"] == "coding" else []
                used.update(p["slug"] for p in picks)
                made = [bank_task(p, it["topic"]) for p in picks]
                made += [practice(it["type"], it["topic"], it["difficulty"]) for _ in range(it["count"] - len(picks))]
            for t in made:
                t["data"]["phase"] = n
            out += made
    return out[:MAX_TASKS]


def _insert(con, rows: List[Dict[str, Any]], dates: List[dt.date], first_pos: float) -> None:
    now = time.time()
    con.executemany(
        "INSERT INTO plan_tasks (pos, day, created, kind, title, minutes, data) VALUES (?,?,?,?,?,?,?)",
        [(first_pos + i, d.isoformat(), now, t["kind"], t["title"], t["minutes"], json.dumps(t["data"])) for i, (t, d) in enumerate(zip(rows, dates))],
    )


def save(brief: Dict[str, Any], outline: Dict[str, Any], today: dt.date) -> None:
    queue = expand(outline)
    week = [WEEKDAYS.index(d) for d in brief["weekdays"]]
    dates = layout([t["minutes"] for t in queue], today, week, brief["minutes"])
    install(brief, outline, queue, dates, _study_days(today, brief["days"], brief["weekdays"])[-1])


def install(brief: Dict[str, Any], outline: Dict[str, Any], queue: List[Dict[str, Any]], dates: List[dt.date], target: dt.date) -> None:
    """Make this the plan, replacing the one there is (and its sprint reviews)."""
    week = [WEEKDAYS.index(d) for d in brief["weekdays"]]
    with db.connect() as con:
        con.execute("DELETE FROM settings WHERE key = 'plan.moved'")
        con.execute("DELETE FROM plan_tasks")
        con.execute("DELETE FROM sprint_reviews")
        con.execute("DELETE FROM plans")
        con.execute("INSERT INTO plans (goal, target, minutes, weekdays, brief, outline) VALUES (?,?,?,?,?,?)",
                    (brief["name"], target.isoformat(), brief["minutes"], json.dumps(week), json.dumps(brief), json.dumps(outline)))
        _insert(con, queue, dates, 0)


def create(raw: Dict[str, Any], llm, today: dt.date) -> None:
    brief = check_brief(raw, today)
    available = len(_study_days(today, brief["days"], brief["weekdays"])) * brief["minutes"]
    save(brief, draft(llm, messages_for(brief, available)), today)


def _brief_of(p: Dict[str, Any]) -> Dict[str, Any]:
    """Plans made before plans were drafted by a model have no brief."""
    if p.get("brief"):
        return json.loads(p["brief"])
    return {"name": p["goal"], "role": p["goal"], "companies": "", "experience": "", "notes": "", "levels": dict.fromkeys(AREAS, "some"),
            "days": 90, "minutes": p["minutes"], "weekdays": [WEEKDAYS[i] for i in p["weekdays"]]}


def adjust(change: str, llm, today: dt.date) -> None:
    """Re-draft what is left of the plan with the user's change. Finished tasks stay as they are."""
    p = current()
    change = str(change or "").strip()[:1500]
    if not p:
        raise ValueError("There is no plan to adjust.")
    if not change:
        raise ValueError("Say what you would like changed.")
    brief = _brief_of(p)
    left = max(7, (dt.date.fromisoformat(p["target"]) - today).days + 1)
    brief = {**brief, "days": left, "minutes": p["minutes"], "weekdays": [WEEKDAYS[i] for i in p["weekdays"]]}
    done = [t for t in tasks() if t["status"] != "todo"]
    available = len(_study_days(today, left, brief["weekdays"])) * p["minutes"]
    outline = draft(llm, messages_for(brief, available, change, "; ".join(t["title"] for t in done[-40:])))
    queue = expand(outline)
    used = sum(t["minutes"] for t in done if t["done_day"] == today.isoformat())
    dates = layout([t["minutes"] for t in queue], today, p["weekdays"], p["minutes"], used)
    with db.transaction() as con:
        if (current() or {}).get("id") != p["id"]:  # the model took its time, and the plan was replaced meanwhile
            raise Replaced("Your plan was replaced or deleted in another tab, so it was not adjusted.")
        con.execute("DELETE FROM plan_tasks WHERE status = 'todo'")
        con.executemany("UPDATE plan_tasks SET data = ? WHERE id = ?", [(json.dumps({k: v for k, v in t["data"].items() if k != "phase"}), t["id"]) for t in tasks() if "phase" in t["data"]])
        con.execute("UPDATE plans SET outline = ? WHERE id = ?", (json.dumps(outline), p["id"]))
        _insert(con, queue, dates, max([t["pos"] for t in done], default=-1) + 1)


def update(name: str, minutes, weekdays: List[str], today: dt.date) -> None:
    """Rename the plan or change the time available. No model involved: the remaining tasks are laid out again."""
    p = current()
    if not p:
        raise ValueError("There is no plan to change.")
    name = _text(name, 80)
    if not name:
        raise ValueError("Give your plan a name.")
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        raise ValueError("Choose how much time a day.")
    if not 15 <= minutes <= 720:
        raise ValueError("Choose between 15 minutes and 12 hours a day.")
    week = [i for i, d in enumerate(WEEKDAYS) if isinstance(weekdays, list) and d in weekdays]
    if not week:
        raise ValueError("Pick at least one day of the week to study on.")
    with db.transaction() as con:
        if not con.execute("UPDATE plans SET goal = ?, minutes = ?, weekdays = ? WHERE id = ?", (name, minutes, json.dumps(week), p["id"])).rowcount:
            raise Replaced("Your plan was replaced or deleted in another tab, so nothing was changed.")
        if (minutes, week) != (p["minutes"], p["weekdays"]):
            every = tasks()
            _relay(current(), today, [t for t in every if t["status"] == "todo"], used=sum(t["minutes"] for t in every if t["done_day"] == today.isoformat()))


def _day(at: float) -> str:
    """The local day of a moment. Worked out here: a database server has a time zone of its own."""
    return dt.date.fromtimestamp(at).isoformat()


def _per_day(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    """{local day: {kind: how many}} for rows of at, kind and what. The same `what` counts once a day, and one that is '' every time."""
    out: Dict[str, Dict[str, int]] = {}
    seen = set()
    for r in rows:
        day = _day(r["at"])
        if r["what"] and (day, r["kind"], r["what"]) in seen:
            continue
        seen.add((day, r["kind"], r["what"]))
        kinds = out.setdefault(day, {})
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    return out


REVISE_AFTER = [3, 7, 21, 60]


def due_for_revision(now: Optional[float] = None, limit: int = 5) -> List[Dict[str, Any]]:
    """Solved problems that are due another go. The gap grows each time they are solved again on a later day."""
    now = now if now is not None else time.time()
    rows = db.query(
        """SELECT p.id, p.title, p.difficulty, p.topic, s.created_at AS at
           FROM submissions s JOIN attempts a ON a.id = s.attempt_id JOIN problems p ON p.id = a.problem_id
           WHERE s.verdict LIKE 'Accepted%'""")
    seen: Dict[int, Dict[str, Any]] = {}
    for r in rows:
        x = seen.setdefault(r["id"], {**r, "solved_on": set()})
        x["solved_on"].add(_day(r["at"]))
        x["at"] = max(x["at"], r["at"])
    out = []
    for x in seen.values():
        days = int((now - x["at"]) // 86400)
        gap = REVISE_AFTER[min(len(x["solved_on"]) - 1, len(REVISE_AFTER) - 1)]
        if days >= gap:
            out.append({"id": x["id"], "title": x["title"], "difficulty": x["difficulty"], "topic": x["topic"], "days": days, "overdue": days - gap})
    return sorted(out, key=lambda x: -x["overdue"])[:limit]


class Replaced(ValueError):
    """The page that asked shows a plan that is not there any more."""


def delete(plan_id) -> None:
    """Delete this plan, and no other: the page that asks may be older than the plan there is now."""
    with db.connect() as con:
        if not con.execute("DELETE FROM plans WHERE id = ?", (plan_id,)).rowcount:
            raise Replaced("This plan was replaced or deleted in another tab, so nothing was deleted.")
        con.execute("DELETE FROM settings WHERE key = 'plan.moved'")
        con.execute("DELETE FROM plan_tasks")
        con.execute("DELETE FROM sprint_reviews")


def _relay(plan, start: dt.date, rows: List[Dict[str, Any]], used: int = 0) -> None:
    dates = layout([t["minutes"] for t in rows], start, plan["weekdays"], plan["minutes"], used)
    with db.connect() as con:
        con.executemany("UPDATE plan_tasks SET day = ? WHERE id = ?", [(d.isoformat(), t["id"]) for t, d in zip(rows, dates)])


def _revision_for(t: Dict[str, Any]):
    """(tasks to do next, tasks to come back to later) after struggling with t."""
    d = t["data"]
    if t["kind"] == "practice" and d.get("slug"):
        easier = bank.for_pattern(d["topic"], EASIER[d["difficulty"]], {d["slug"], *bank.solved()}, 1)
        again = _task("practice", t["title"].replace("Revise - ", ""), t["minutes"], **{k: v for k, v in d.items() if k != "phase"})
        return [quiz("dsa"), *[bank_task(p, d["topic"]) for p in easier]], [again]
    if t["kind"] == "practice":
        category = {"coding": "dsa", "lld": "lld", "system_design": "hld"}[d["type"]]
        return [quiz(category), practice(d["type"], d["topic"], EASIER[d["difficulty"]])], [practice(d["type"], d["topic"], d["difficulty"])]
    if t["kind"] == "read":
        cat = d["key"].split("/")[0]
        category = {"solid": "lld", "playbook": "googliness", "system-design": "hld", "architecture": "hld"}.get(cat, "patterns")
        return [read(d["key"])], [quiz(category)]
    return [], [quiz(d["category"])]


def _add_revision(plan, t: Dict[str, Any], today: dt.date) -> None:
    soon, later = _revision_for(t)
    future = [x for x in tasks() if x["status"] == "todo" and x["day"] > today.isoformat()]
    first = future[0]["pos"] if future else t["pos"] + 1
    after = future[min(5, len(future) - 1)]["pos"] if future else first
    placed = [(first - 1 + (i + 1) / 10, x) for i, x in enumerate(soon)] + [(after + 0.5, x) for x in later]
    with db.connect() as con:
        con.executemany(
            "INSERT INTO plan_tasks (pos, day, created, kind, title, minutes, data) VALUES (?,?,?,?,?,?,?)",
            [(pos, "9999-12-31", time.time(), x["kind"], "Revise - " + x["title"], x["minutes"], json.dumps({**x["data"], "for": t["id"]})) for pos, x in placed],
        )
    _relay(plan, today + dt.timedelta(1), [x for x in tasks() if x["status"] == "todo" and x["day"] > today.isoformat()])


def task(task_id: int) -> Dict[str, Any]:
    """The task a button is for."""
    t = next((x for x in tasks() if x["id"] == task_id), None)
    if not t:
        raise Replaced("Your plan was changed in another tab and this task is no longer in it, so nothing was changed.")
    return t


def finish(task_id: int, status: str, today: dt.date, ref: str = "manual") -> None:
    with db.transaction():  # two pages can tick the same task at once; only one of them may add its revision
        plan = current()
        t = task(task_id)
        if not plan or t["status"] != "todo" or status not in ("done", "struggled"):
            return
        db.execute("UPDATE plan_tasks SET status = ?, done_day = ?, ref = ? WHERE id = ?", status, today.isoformat(), ref, task_id)
        if status == "struggled":
            _add_revision(plan, t, today)


def undo(task_id: int, today: dt.date) -> bool:
    """Take back a tick given by hand, and the revision that "I'm stuck" added for it. One the app gave for work it saw stays: the next sync would only tick it again."""
    with db.transaction():
        t = task(task_id)
        if t["status"] == "todo" or t["ref"] != "manual":
            return False
        db.execute("UPDATE plan_tasks SET status = 'todo', done_day = '', ref = '' WHERE id = ?", task_id)
        if t["status"] == "struggled":
            for x in tasks():
                if x["data"].get("for") == task_id and x["status"] == "todo":
                    db.execute("DELETE FROM plan_tasks WHERE id = ?", x["id"])
            _relay(current(), today + dt.timedelta(1), [x for x in tasks() if x["status"] == "todo" and x["day"] > today.isoformat()])
    return True


def _done_since(at: float) -> tuple:
    """(problems worked on, things read and quizzes taken) after this moment, oldest first. Read once for the whole plan: it can have hundreds of tasks."""
    return db.query(
        """SELECT a.id, a.score, a.started_at, p.type, p.topic, p.difficulty, p.bank_slug,
                  MAX(CASE WHEN s.verdict LIKE 'Accepted%' THEN s.created_at END) AS solved
           FROM attempts a JOIN problems p ON p.id = a.problem_id LEFT JOIN submissions s ON s.attempt_id = a.id AND s.verdict LIKE '%Accepted%'
           WHERE a.started_at > ? OR s.created_at > ?
           GROUP BY a.id, a.score, a.started_at, p.type, p.topic, p.difficulty, p.bank_slug
           HAVING a.score IS NOT NULL OR COUNT(s.id) > 0 ORDER BY a.id""", at, at,
    ), db.query("SELECT id, at, kind, key, score FROM activity WHERE at > ? AND kind IN ('read', 'quiz') ORDER BY id", at)


def _evidence(t: Dict[str, Any], taken: set, worked: List[Dict[str, Any]], studied: List[Dict[str, Any]]):
    """(ref, status) for the first unclaimed thing the user did that completes this task, else None."""
    d, since = t["data"], t["created"]
    if t["kind"] == "practice" and d.get("slug"):
        found = [(f"attempt:{r['id']}", "done") for r in worked if r["bank_slug"] == d["slug"] and (r["solved"] or 0) > since]
    elif t["kind"] == "practice":
        found = [(f"attempt:{r['id']}", "struggled" if r["score"] is not None and r["score"] < 3 else "done") for r in worked
                 if r["started_at"] > since and (r["type"], r["topic"], r["difficulty"]) == (d["type"], d["topic"], d["difficulty"])]
    else:
        what = ("read", d["key"]) if t["kind"] == "read" else ("quiz", d["category"])
        found = [(f"activity:{r['id']}", "struggled" if r["score"] is not None and r["score"] < 0.6 else "done") for r in studied
                 if r["at"] > since and (r["kind"], r["key"]) == what]
    return next((f for f in found if f[0] not in taken), None)


def next_problem(task_id: int) -> Optional[str]:
    """For a coding task that names a pattern and not a problem: the slug of the first problem on it that you haven't solved,
    at the task's difficulty, else the nearest other one. None when the task isn't like that or the bank has nothing left."""
    t = next((x for x in tasks() if x["id"] == task_id), None)
    d = t["data"] if t else {}
    if not t or t["kind"] != "practice" or d.get("type") != "coding":
        return None
    if d.get("slug"):
        return d["slug"]
    skip = set(bank.solved())
    for level in dict.fromkeys([d["difficulty"], "Easy", "Medium", "Hard"]):
        found = bank.for_pattern(d["topic"], level, skip, 1)
        if found:
            return found[0]["slug"]
    return None


def moved_today(today: dt.date) -> int:
    day, _, n = db.get_setting("plan.moved", "").partition("|")
    return int(n) if day == today.isoformat() else 0


def sync(today: dt.date) -> int:
    """Tick off what the user has done, then move anything left from earlier days. Returns how many tasks were moved.

    The number is also remembered for the day: whichever page syncs first, the Plan page still says what happened."""
    if not current():  # most page loads: nothing to lock for
        return 0
    with db.transaction():
        return _sync(today)


def _sync(today: dt.date) -> int:
    plan = current()
    if not plan:
        return 0
    every = tasks()
    taken, still = {t["ref"] for t in every if t["ref"]}, [t for t in every if t["status"] == "todo"]
    done = _done_since(min(t["created"] for t in still)) if still else ()
    for t in still:
        hit = _evidence(t, taken, *done)
        if hit:
            taken.add(hit[0])
            finish(t["id"], hit[1], today, hit[0])
    every = tasks()
    todo = [t for t in every if t["status"] == "todo"]
    late = sum(t["day"] < today.isoformat() for t in todo)
    if late:
        _relay(plan, today, todo, used=sum(t["minutes"] for t in every if t["done_day"] == today.isoformat()))
        db.set_setting("plan.moved", f"{today.isoformat()}|{late}")
    return late


def log(kind: str, key: str, score: Optional[float] = None) -> None:
    db.execute("INSERT INTO activity (at, kind, key, score) VALUES (?,?,?,?)", time.time(), kind, key, score)


def daily() -> Dict[str, Dict[str, int]]:
    """{'2026-12-17': {'submissions': 3, 'interviews': 1, 'read': 2, 'quiz': 1}} in local time."""
    return _per_day(db.query(
        """SELECT created_at AS at, 'submissions' AS kind, '' AS what FROM submissions
           UNION ALL SELECT ended_at, 'interviews', '' FROM attempts WHERE ended_at IS NOT NULL
           UNION ALL SELECT at, kind, CASE kind WHEN 'read' THEN key ELSE '' END FROM activity WHERE kind IN ('read', 'quiz')"""))


def streak(days: Dict[str, Any], today: dt.date) -> int:
    """Consecutive days with any activity. Today not having started yet doesn't break it."""
    day = today if today.isoformat() in days else today - dt.timedelta(1)
    n = 0
    while day.isoformat() in days:
        n, day = n + 1, day - dt.timedelta(1)
    return n


RANKS = [(0, "Intern"), (300, "SDE 1"), (900, "SDE 2"), (2000, "SDE 3"), (4000, "Staff Engineer"), (7500, "Principal Engineer")]


QUESTS = [  # (id, what to do, how many, where to do it)
    ("solve", "Solve a problem", 1, "#problems"),
    ("read", "Read a topic", 1, "#learn"),
    ("quiz", "Get 10 quiz answers right", 10, "#quiz"),
]
QUEST_BONUS = 100


def quest_days() -> Dict[str, Dict[str, int]]:
    """{day: {'solve': n, 'read': n, 'quiz': n}} in local time."""
    return _per_day(db.query(
        """SELECT s.created_at AS at, 'solve' AS kind, '' || a.problem_id AS what
             FROM submissions s JOIN attempts a ON a.id = s.attempt_id WHERE s.verdict LIKE '%Accepted%'
           UNION ALL SELECT at, 'read', key FROM activity WHERE kind = 'read'
           UNION ALL SELECT at, 'quiz', '' FROM activity WHERE kind = 'answer' AND score = 1"""))


def perfect_days(days: Dict[str, Dict[str, int]]) -> int:
    return sum(all(d.get(k, 0) >= need for k, _, need, _ in QUESTS) for d in days.values())


def xp() -> int:
    """Everything done on the platform earns XP. Derived from what is already stored, so it can't drift.

    A problem pays once per day it is solved, so revising it later earns again but resubmitting does not."""
    days = quest_days()
    r = db.query(
        f"""SELECT (SELECT COUNT(DISTINCT key) FROM activity WHERE kind = 'read') * 25
                + (SELECT COUNT(*) FROM attempts a JOIN problems p ON p.id = a.problem_id WHERE a.score IS NOT NULL AND {db.ONCE}) * 100 AS xp"""
    )
    earned = sum(d.get("solve", 0) * 40 + d.get("quiz", 0) * 10 for d in days.values())
    return r[0]["xp"] + earned + perfect_days(days) * QUEST_BONUS


def rank(points: int) -> Dict[str, Any]:
    i = max(n for n, (need, _) in enumerate(RANKS) if points >= need)
    floor, name = RANKS[i]
    if i + 1 == len(RANKS):
        return {"xp": points, "level": i + 1, "name": name, "next": "", "to_go": 0, "percent": 100}
    ceiling, nxt = RANKS[i + 1]
    return {"xp": points, "level": i + 1, "name": name, "next": nxt, "to_go": ceiling - points, "percent": 100 * (points - floor) // (ceiling - floor)}
