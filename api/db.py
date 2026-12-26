"""Problems, attempts, chats and submissions, plus the stats and random picker built on them. Which database they are in: api/stores.py."""

import json
import os
import random
import re
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from api import stores, users
from api.stores import GUEST_TTL, Error, IntegrityError  # for the callers
from resources.data import topic_groups, topic_lists

RANDOM = "random"
RANDOM_TYPES = ["coding", "lld", "system_design", "concepts", "sql"]  # resume needs a file, custom needs a topic
DIFFICULTIES = {"Easy": 0.2, "Medium": 0.5, "Hard": 0.3}
DIFFICULTY_WEIGHT = {"Easy": 0.8, "Medium": 1.0, "Hard": 1.2}
RECENCY_DECAY = 0.7
MIN_PROBLEMS = {"coding": 10}  # distinct graded problems before a group gets a grade
DEFAULT_MIN_PROBLEMS = 3

DATA = Path(os.getenv("DATA_DIR") or Path(__file__).resolve().parent.parent / "data")
FILES = stores.Files()


def db_path(shared: bool = False) -> str:
    """The shared database file (accounts, feed, learn pages), or the signed-in user's own. Tests point DB_PATH at one file."""
    if os.getenv("DB_PATH"):
        return os.environ["DB_PATH"]
    uid = None if shared else users.current.get()
    if uid and users.is_guest(uid):
        return str(DATA / "guests" / f"{uid[len(users.GUEST):]}.db")
    return str(DATA / "users" / f"{uid}.db") if uid else str(DATA / "interviews.db")


_first = threading.Lock()  # two threads must not each open a server of their own


@lru_cache(maxsize=None)
def _open(url: str) -> stores.Store:
    from api import servers  # its drivers are only needed with a server
    return servers.open_server(url)


def server() -> Optional[stores.Store]:
    """The database server in DATABASE_URL. None: the data is in SQLite files. Asked every time: .env is read after this module."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return None
    with _first:
        return _open(url)


def ready() -> Optional[stores.Store]:
    """When a program starts: the server, once it answers and has its tables. One that cannot be used ends the program here, instead of failing every request."""
    try:
        if remote := server():
            query("SELECT 1 FROM settings LIMIT 1", shared=True)
        return remote
    except Error as err:
        raise SystemExit(f"The database in DATABASE_URL cannot be used: {err}") from None


def _at(shared: bool = False):
    """The store to use, and the place in it. A visitor without an account keeps a file on any store: it only lives for a day."""
    uid = None if shared or os.getenv("DB_PATH") else users.current.get()
    remote = None if uid and users.is_guest(uid) else server()
    return (remote, uid or 0) if remote else (FILES, db_path(shared))


def place(shared: bool = False):
    """Whose data this is, as a key to remember something by."""
    return _at(shared)[1]


def home() -> str:
    """Which data the app runs on: a folder, or a database on a server."""
    remote = server()
    return remote.home if remote else str(DATA.resolve())


def transaction(shared: bool = False):
    """Everything inside, including other functions that read or write this database, happens together or not at all, and nobody writes in between.
    Never wait for a model, the network or a yield inside: other writers wait for this to end."""
    store, where = _at(shared)
    return store.transaction(where)


def connect(shared: bool = False):
    store, where = _at(shared)
    return store.connect(where)


def query(sql: str, *args, shared: bool = False) -> List[Dict[str, Any]]:
    with connect(shared) as con:
        return [dict(r) for r in con.execute(sql, args)]


def execute(sql: str, *args, shared: bool = False) -> int:
    with connect(shared) as con:
        return con.execute(sql, args).lastrowid


def upsert(table: str, key: str, /, shared: bool = False, **row) -> None:
    """Insert the row, or change the one that has the same key: the names of its columns, "a, b" when there are several."""
    keys = key.split(", ")
    execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))}) ON CONFLICT({key}) DO UPDATE SET {', '.join(f'{c} = excluded.{c}' for c in row if c not in keys)}",
            *row.values(), shared=shared)


def get_setting(key: str, default: str, shared: bool = False) -> str:
    rows = query("SELECT value FROM settings WHERE key = ?", key, shared=shared)
    return rows[0]["value"] if rows else default


def set_setting(key: str, value, shared: bool = False) -> None:
    upsert("settings", "key", key=key, value=str(value), shared=shared)


def title_of(statement: str) -> str:
    for line in statement.splitlines():
        line = line.strip().strip("#*_ ").strip()
        if line and line.rstrip(":").lower() not in ("problem", "problem statement", "description"):
            return line[:100]
    return "Untitled"


def add_problem(type_: str, topic: str, difficulty: str, statement: str, starter: str, model: str) -> int:
    return execute(
        "INSERT INTO problems (created_at, type, topic, difficulty, title, statement, starter_code, model) VALUES (?,?,?,?,?,?,?,?)",
        time.time(), type_, topic, difficulty, title_of(statement), statement, starter, model,
    )


def set_statement(problem_id: int, statement: str) -> None:
    execute("UPDATE problems SET statement = ?, title = ? WHERE id = ?", statement, title_of(statement), problem_id)


def sane_id(value) -> Optional[int]:
    """A row id from a URL or a form, or None when it is not one. Ids come from visitors, and SQLite cannot hold a number past 64 bits."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 0 < number < 2**63 else None


def get_problem(problem_id) -> Optional[Dict[str, Any]]:
    problem_id = sane_id(problem_id)
    rows = query("SELECT * FROM problems WHERE id = ?", problem_id) if problem_id else []
    return rows[0] if rows else None


def add_attempt(problem_id: int, model: str, mode: str = "interview", interview_id: Optional[int] = None, lang: str = "java", grill: int = 0) -> int:
    now = time.time()
    return execute("INSERT INTO attempts (problem_id, started_at, model, mode, status, last_active, interview_id, lang, grill) VALUES (?,?,?,?,'active',?,?,?,?)",
                   problem_id, now, model, mode, now, interview_id, lang, grill)


# An interview is closed for changes from the moment it is ended (ended_at), so what is stored is what is graded.
# Its chat and submissions stay open until the grade is there: the last words and verdicts may still be on their way.
OPEN = "NOT (mode = 'interview' AND ended_at IS NOT NULL)"
# An attempt can be open in two browsers. A page may save while it was the last to change the code, or the code is still what it opened with;
# otherwise somebody wrote newer code elsewhere. Without a page (:page is NULL) nothing is compared.
CURRENT = "(:page IS NULL OR saver = :page OR code = :base)"
# The same for the chat: each save replaces all of it, so an older page would delete what was said since.
CHAT_CURRENT = "(:page IS NULL OR chat_saver = :page OR chat_rev = :rev)"
UNGRADED = "NOT (mode = 'interview' AND feedback IS NOT NULL)"


def _change(sql: str, *args, **named) -> bool:
    """Change an attempt. False when the attempt was closed for this change (or is not there)."""
    with connect() as con:
        return con.execute(sql, named or args).rowcount > 0


def is_open(attempt_id, page: Optional[str] = None, base: str = "") -> bool:
    with connect() as con:
        return bool(con.execute(f"SELECT 1 FROM attempts WHERE id = :id AND {OPEN} AND {CURRENT}", {"id": attempt_id, "page": page, "base": base}).fetchone())


def set_lang(attempt_id, lang: str, code: Optional[str] = None, page: Optional[str] = None) -> bool:
    """The language in the editor, and the code it now shows."""
    return _change(f"UPDATE attempts SET lang = ?, code = COALESCE(?, code), saver = ? WHERE id = ? AND {OPEN}", lang, code, page, attempt_id)


def get_attempt(attempt_id) -> Optional[Dict[str, Any]]:
    attempt_id = sane_id(attempt_id)
    rows = query("SELECT * FROM attempts WHERE id = ?", attempt_id) if attempt_id else []
    return rows[0] if rows else None


def touch(attempt_id, code: str, lang: Optional[str] = None, starter: str = "", end: bool = False, page: Optional[str] = None, base: str = "") -> bool:
    """Record activity on an attempt, and the latest contents of the editor, so a closed session loses nothing.
    With a language, the code is also kept as that language's draft, unless it is only the starter; a save that arrives after
    a switch to another language changes nothing but the draft. `end` closes the interview for changes with this last save.
    `page` and `base` (the code it opened with) say who saves: see CURRENT."""
    now = time.time()
    with transaction() as con:
        row = con.execute(f"SELECT code, lang, drafts, saver, ended_at FROM attempts WHERE id = :id AND {OPEN} AND {CURRENT}", {"id": attempt_id, "page": page, "base": base}).fetchone()
        if not row:
            return False
        shown, drafts = lang is None or lang == row["lang"], drafts_of(row)
        if lang:
            drafts.pop(lang, None)
            if code.strip() != starter.strip():
                drafts[lang] = code
        con.execute("UPDATE attempts SET last_active = ?, code = ?, drafts = ?, saver = ?, ended_at = ? WHERE id = ?",
                    (now, code if shown else row["code"], json.dumps(drafts) if drafts else None, page if shown and code != row["code"] else row["saver"], now if end else row["ended_at"], attempt_id))
    return True


def drafts_of(attempt) -> Dict[str, str]:
    return json.loads(attempt["drafts"] or "{}")


def reopen(attempt_id) -> None:
    """Go on with an interview that is still running, also when ending it did not get as far as a grade."""
    execute("UPDATE attempts SET ended_at = NULL, last_active = ? WHERE id = ? AND status != 'finished'", time.time(), attempt_id)


def time_up(attempt_id) -> bool:
    """End an interview whose clock ran out with nobody there to do it. False: it is still going on, or has ended already."""
    now = time.time()
    return _change("""UPDATE attempts SET ended_at = ? WHERE id = ? AND ended_at IS NULL AND feedback IS NULL
                      AND EXISTS (SELECT 1 FROM interviews i WHERE i.id = attempts.interview_id AND i.deadline > 0 AND i.deadline < ?)""", now, attempt_id, now)


def close_attempt(attempt_id) -> None:
    """End an attempt without a grade (practice, or an earlier problem of a multi-problem interview)."""
    execute("UPDATE attempts SET status = 'finished', ended_at = COALESCE(ended_at, ?) WHERE id = ? AND status != 'expired'", time.time(), attempt_id)


def resume_attempt(attempt_id) -> Optional[Dict[str, Any]]:
    """Reopen an attempt as practice: an interview that was closed is not graded late, and one that has ended stays as it was graded."""
    if not _change("""UPDATE attempts SET mode = 'practice', status = 'active', ended_at = NULL, interview_id = NULL, last_active = ?
                      WHERE id = ? AND NOT (mode = 'interview' AND status = 'finished')""", time.time(), attempt_id):
        raise ValueError("This interview has ended, so it cannot be continued.")
    return get_attempt(attempt_id)


def next_attempt(previous: int, *args) -> Optional[int]:
    """Leave one problem of an interview and begin the next (see add_attempt) in one step, so there is always a problem to come back to.
    None when the previous one was already left: a second press, or another tab."""
    with transaction():
        if not _change("UPDATE attempts SET status = 'finished', ended_at = ? WHERE id = ? AND status = 'active' AND ended_at IS NULL", time.time(), previous):
            return None
        return add_attempt(*args)


def ended_interview(attempt) -> bool:
    return attempt["mode"] == "interview" and attempt["status"] == "finished"


def last_practice(problem_id) -> Optional[Dict[str, Any]]:
    """The practice attempt used last on this problem, open or saved: what opening the problem goes on with."""
    rows = query("SELECT * FROM attempts WHERE problem_id = ? AND mode = 'practice' ORDER BY COALESCE(last_active, started_at) DESC, id DESC LIMIT 1", problem_id)
    return rows[0] if rows else None


def add_interview(minutes: int, planned: int, choice: Optional[dict] = None) -> int:
    return execute("INSERT INTO interviews (started_at, minutes, planned, choice) VALUES (?,?,?,?)", time.time(), minutes, planned, json.dumps(choice) if choice else None)


def set_deadline(interview_id: int, deadline: float) -> None:
    execute("UPDATE interviews SET deadline = ? WHERE id = ?", deadline, interview_id)


GRACE = 120  # seconds after a timed interview's clock hits zero: the browser normally finishes it within one


def expire_stale(now: Optional[float] = None) -> int:
    """Close interviews that were left open: idle for too long, or a timed one whose clock ran out with nobody there to
    finish it. Chat, code and test cases are already saved; they stay in History and can be resumed as practice."""
    now = now or time.time()
    idle = float(get_setting("interview_idle_minutes", "120")) * 60
    with connect() as con:
        n = con.execute(
            """UPDATE attempts SET status = 'expired' WHERE status = 'active' AND mode = 'interview' AND (
                 COALESCE(last_active, started_at) < ?
                 OR ended_at IS NULL AND EXISTS (SELECT 1 FROM interviews i WHERE i.id = attempts.interview_id AND i.deadline > 0 AND i.deadline + ? < ?))""",
            (now - idle, GRACE, now),
        ).rowcount
        con.execute(
            """UPDATE interviews SET status = 'expired', ended_at = ? WHERE status = 'active'
               AND ((deadline > 0 AND deadline + ? < ?) OR started_at < ?)
               AND NOT EXISTS (SELECT 1 FROM attempts a WHERE a.interview_id = interviews.id AND a.status = 'active')""",
            (now, GRACE, now, now - idle),
        )
    return n


def finish_interview_row(interview_id: int, feedback: str, score: Optional[float]) -> None:
    execute("UPDATE interviews SET status = 'finished', ended_at = ?, feedback = ?, score = ? WHERE id = ? AND feedback IS NULL", time.time(), feedback, score, interview_id)


def chat_is_current(attempt_id: int, page: Optional[str], rev: int) -> bool:
    with connect() as con:
        return bool(con.execute(f"SELECT 1 FROM attempts WHERE id = :id AND {CHAT_CURRENT}", {"id": attempt_id, "page": page, "rev": rev}).fetchone())


def save_messages(attempt_id: int, chat_history: List[Dict[str, str]], page: Optional[str] = None, rev: int = 0, reply: bool = False) -> bool:
    """Replace the stored chat. `page` and `rev` (chat_rev when it opened) say who saves: False when another page has gone on with this chat, or it is graded.
    `reply`: only the answer to what is already stored. It can come after its page was reloaded, so it does not make the page opened since out of date."""
    with transaction() as con:
        if not _change(f"UPDATE attempts SET chat_saver = :page, chat_rev = chat_rev + :more WHERE id = :id AND {UNGRADED} AND {CHAT_CURRENT}", id=attempt_id, page=page, rev=rev, more=int(not reply)):
            return False
        con.execute("DELETE FROM messages WHERE attempt_id = ?", (attempt_id,))
        con.executemany(
            "INSERT INTO messages (attempt_id, role, content) VALUES (?,?,?)",
            [(attempt_id, m["role"], m["content"]) for m in chat_history if m["role"] != "system"],
        )
    return True


def add_submission(attempt_id: int, code: str, verdict: str = "", lang: str = "") -> bool:
    """Keep submitted code. A snapshot nobody judged is kept once, however often the same code goes out with a message."""
    if not verdict and query("SELECT 1 FROM (SELECT code, verdict FROM submissions WHERE attempt_id = ? ORDER BY id DESC LIMIT 1) latest WHERE code = ? AND verdict = ''", attempt_id, code):
        return True
    return _change(f"INSERT INTO submissions (attempt_id, created_at, code, verdict, lang) SELECT id, ?, ?, ?, ? FROM attempts WHERE id = ? AND {UNGRADED}",
                   time.time(), code, verdict, lang, attempt_id)


MOST_EVENTS = 2000  # of one attempt: far more than an hour of work leaves, and an end to what a script could write


def add_event(attempt_id: int, actor: str, kind: str, **data) -> bool:
    """Add a line to what happened in this attempt. Lines are never changed. Nothing is added once it is graded."""
    return _change(f"""INSERT INTO attempt_events (attempt_id, at, actor, kind, data) SELECT id, ?, ?, ?, ? FROM attempts WHERE id = ? AND {UNGRADED}
                       AND (SELECT COUNT(*) FROM attempt_events e WHERE e.attempt_id = ?) < ?""", time.time(), actor, kind, json.dumps(data), attempt_id, attempt_id, MOST_EVENTS)


def judge_note(attempt_id: int, final_code: str = "") -> str:
    """What the platform's own judge said about this attempt, for the grader: the grader only sees text, it can't compile."""
    rows = query("SELECT code, verdict FROM submissions WHERE attempt_id = ? AND verdict != '' ORDER BY id", attempt_id)
    if not rows:
        return ""
    lines = [f"{i}. {r['verdict']}" for i, r in enumerate(rows, 1)]
    last = rows[-1]
    if final_code.strip() == last["code"].strip():
        final = "The final code is the same as the last judged submission."
        accepted = "If the latest verdict is Accepted, the code compiles and is correct on every test: do not say otherwise."
    else:
        final = "The final code was edited after the last judged submission."
        accepted = "These verdicts are about the earlier code, so an Accepted here does not show that the final code is correct."
    return ("\n\nJUDGE RESULTS (the platform compiled and ran the candidate's code against the test cases; these are facts, not opinions):\n"
            + "\n".join(lines) + f"\n{final}\n"
            "The platform adds `import java.util.*;` automatically, like LeetCode, so a missing java.util import is NOT a compile error. "
            + accepted)


def save_tests(problem_id: int, tests: str) -> None:
    execute("UPDATE problems SET tests = ? WHERE id = ?", tests, problem_id)


def save_attempt_tests(attempt_id: int, tests: str, page: Optional[str] = None, base: str = "") -> bool:
    return _change(f"UPDATE attempts SET tests = :tests WHERE id = :id AND {OPEN} AND {CURRENT}", tests=tests, id=attempt_id, page=page, base=base)


def finish_attempt(attempt_id: int, feedback: str, score: Optional[float]) -> bool:
    """Store the grade. The first one stays: False when there already is one."""
    return _change("UPDATE attempts SET ended_at = COALESCE(ended_at, ?), feedback = ?, score = ?, status = 'finished' WHERE id = ? AND feedback IS NULL", time.time(), feedback, score, attempt_id)


def unfence(text: str) -> str:
    """Some local models wrap their whole answer in ```markdown, which renders as raw text."""
    m = re.match(r"\s*```(?:markdown|md)[ \t]*\n", text)
    return re.sub(r"\n```\s*$", "", text[m.end():]) if m else text


def parse_score(feedback: str) -> Optional[float]:
    """1-5 score from the debrief: the OVERALL line, else the mean of the scores table."""
    m = re.findall(r"OVERALL\W*([1-5](?:\.\d+)?)\s*/\s*5", feedback, re.I)
    if m:
        return min(float(m[-1]), 5.0)
    cells = [int(x) for x in re.findall(r"^\s*\|[^|\n]+\|\s*\**([1-5])\**\s*(?:/\s*5)?\s*\|", feedback, re.M)]
    return round(sum(cells) / len(cells), 1) if cells else None


def list_problems() -> List[Dict[str, Any]]:
    return query(
        """SELECT p.*, COALESCE(a.n, 0) AS attempts, a.best
           FROM problems p LEFT JOIN (SELECT problem_id, COUNT(*) AS n, MAX(score) AS best FROM attempts GROUP BY problem_id) a ON a.problem_id = p.id
           ORDER BY p.id DESC"""
    )


PROBLEM_SORTS = {
    "Newest first": "p.id DESC",
    "Oldest first": "p.id ASC",
    "Last attempted": "COALESCE(last, p.created_at) DESC, p.id DESC",
    "Most attempts": "attempts DESC, p.id DESC",
    "Fewest attempts": "attempts ASC, p.id DESC",
    "Highest score": "best IS NULL, best DESC, p.id DESC",
    "Lowest score": "best IS NULL, best ASC, p.id DESC",
}
PROBLEM_STATUSES = {"All": "1 = 1", "Graded": "best IS NOT NULL", "Ungraded": "best IS NULL"}


def problems_page(page: int, sort: str, status: str, type_: str = "All", search: str = "", size: int = 10):
    """One page of the history table. Returns (rows, total matching, page actually shown)."""
    inner = """SELECT p.id, p.title, p.type, p.topic, p.difficulty, p.created_at, p.starter_code,
                      COUNT(a.id) AS attempts, MAX(a.score) AS best, MAX(CASE WHEN a.last_active > a.started_at THEN a.last_active ELSE a.started_at END) AS last
               FROM problems p LEFT JOIN attempts a ON a.problem_id = p.id
               WHERE (? = 'All' OR p.type = ?) AND (? = '' OR instr(lower(p.title || ' ' || p.topic), lower(?)) > 0)
               GROUP BY p.id, p.title, p.type, p.topic, p.difficulty, p.created_at, p.starter_code"""
    args = (type_, type_, search or "", search or "")
    where = PROBLEM_STATUSES[status]
    total = query(f"SELECT COUNT(*) AS n FROM ({inner}) p WHERE {where}", *args)[0]["n"]
    page = max(0, min(page, (total - 1) // size))
    rows = query(f"SELECT * FROM ({inner}) p WHERE {where} ORDER BY {PROBLEM_SORTS[sort]} LIMIT ? OFFSET ?", *args, size, page * size)
    return rows, total, page


# Every round of a Build with AI interview is stored with the interview's one grade. It counts once: on the build, or on the warmup when it
# ended there. For queries on attempts a and problems p.
ONCE = """(p.type <> 'ade' OR a.interview_id IS NULL OR a.id = (SELECT MAX(x.id) FROM attempts x JOIN problems y ON y.id = x.problem_id
           WHERE x.interview_id = a.interview_id AND y.topic <> 'Review'))"""


def group_of(type_: str, topic: str) -> str:
    if type_ == "ade":
        return "Build with AI"  # every codebase is a topic of its own, and none is met often enough to be graded
    for group, topics in topic_groups.get(type_, {}).items():
        if topic in topics:
            return group
    return topic


def parse_dimensions(feedback: str) -> Dict[str, int]:
    """Per-skill scores from the debrief's table, e.g. {'Optimality': 4}."""
    rows = re.findall(r"^\s*\|([^|\n]+)\|\s*\**([1-5])\**\s*(?:/\s*5)?\s*\|", feedback or "", re.M)
    return {name.strip(" *"): int(score) for name, score in rows}


def topic_stats() -> List[Dict[str, Any]]:
    """One entry per (type, group): each DSA pattern, each family of similar LLD/HLD problems.

    A group is graded once it has MIN_PROBLEMS distinct graded problems. Each problem counts once, with its latest
    graded score; mastery (0-100) weights recently practiced and harder problems more."""
    rows = query(
        f"""SELECT p.id, p.type, p.topic, p.difficulty, p.title, a.score, a.feedback, a.started_at
           FROM attempts a JOIN problems p ON p.id = a.problem_id WHERE {ONCE}
           ORDER BY a.started_at DESC, a.id DESC"""
    )
    groups: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault((r["type"], group_of(r["type"], r["topic"])), []).append(r)
    every = {(t, group_of(t, topic)) for t in ("coding", "lld", "system_design") for topic in topic_lists[t]}
    out = []
    for type_, group in every | set(groups):
        attempts = groups.get((type_, group), [])
        latest: Dict[int, Dict[str, Any]] = {}
        for a in attempts:
            if a["score"] is not None:
                latest.setdefault(a["id"], a)
        graded = list(latest.values())
        need = MIN_PROBLEMS.get(type_, DEFAULT_MIN_PROBLEMS)
        mastery = None
        if len(graded) >= need:
            weights = [DIFFICULTY_WEIGHT.get(a["difficulty"], 1.0) * RECENCY_DECAY ** (i / need * 3) for i, a in enumerate(graded)]
            mastery = round(sum(w * (a["score"] - 1) * 25 for w, a in zip(weights, graded)) / sum(weights))
        if not attempts:
            level = "Not started"
        elif mastery is None:
            level = "Collecting"
        elif mastery < 50:
            level = "Weak"
        elif mastery < 75:
            level = "Okay"
        else:
            level = "Strong"
        dims: Dict[str, List[int]] = {}
        for a in graded:
            for name, score in parse_dimensions(a["feedback"]).items():
                dims.setdefault(name, []).append(score)
        out.append({
            "type": type_, "group": group, "solved": len(graded), "need": need, "attempts": len(attempts),
            "mastery": mastery, "level": level,
            "days_since": int((time.time() - attempts[0]["started_at"]) // 86400) if attempts else None,
            "skills": {k: round(sum(v) / len(v), 1) for k, v in dims.items()},
            "problems": [{"title": a["title"], "topic": a["topic"], "difficulty": a["difficulty"], "score": a["score"]} for a in graded],
        })
    return sorted(out, key=lambda s: (not s["attempts"], s["mastery"] is None, s["mastery"] or 0, -s["solved"], s["type"], s["group"]))


def suggestions(stats: List[Dict[str, Any]]) -> List[str]:
    started = [s for s in stats if s["attempts"]]
    if not started:
        return ["No attempts yet. Finish one interview and your progress will show up here."]
    out = []
    graded = [s for s in started if s["mastery"] is not None]
    for s in [s for s in graded if s["mastery"] < 50][:3]:
        weakest = min(s["skills"], key=s["skills"].get) if s["skills"] else None
        out.append(f"**Fix {s['group']}** (mastery {s['mastery']}%)." + (f" Your weakest skill here is {weakest} ({s['skills'][weakest]}/5)." if weakest else ""))
    for s in [s for s in graded if 50 <= s["mastery"] < 75][:2]:
        out.append(f"**Consolidate {s['group']}** (mastery {s['mastery']}%). Retry your lowest-scored problem without hints.")
    for s in [s for s in graded if s["mastery"] >= 75][-2:]:
        out.append(f"**Level up {s['group']}** (mastery {s['mastery']}%). Try it on Hard, with a time limit.")
    collecting = sorted((s for s in started if s["mastery"] is None), key=lambda s: s["need"] - s["solved"])
    for s in collecting[:3]:
        left = s["need"] - s["solved"]
        out.append(f"**{s['group']}**: {left} more graded problem{'s' if left != 1 else ''} to unlock your grade.")
    for s in sorted((s for s in started if s["days_since"] >= 14), key=lambda s: -s["days_since"])[:3]:
        out.append(f"**Revise {s['group']}**: not practiced for {s['days_since']} days.")
    return out


def topic_order(type_: str, topics: list, rng=random) -> list:
    """These topics in a random order, those practised least more likely to come first."""
    counts = {r["topic"]: r["n"] for r in query("SELECT topic, COUNT(*) AS n FROM problems WHERE type = ? GROUP BY topic", type_)}
    left, out = list(dict.fromkeys(topics)), []
    while left:
        out.append(rng.choices(left, [1 / (1 + counts.get(t, 0)) for t in left])[0])
        left.remove(out[-1])
    return out


def resolve(type_: str, difficulty: str, topic, revision_chance: float, rng=random, turn: str = "", skip=()):
    """Turn any 'random' picks into concrete ones.

    topic is one topic or a list of them; 'random' or an empty list means any. With several, the draw is random among them.
    Returns (type, difficulty, topic, problem_id). problem_id is set when an old problem was drawn for revision:
    that happens with probability revision_chance, favouring problems scored low and not seen for a while.
    A single topic picked by name always gets a fresh problem; two or more can draw a revision from among themselves.
    turn: the one of the chosen topics this problem is for. skip: ids of problems that may not be drawn."""
    chosen = [t for t in ([topic] if isinstance(topic, str) else topic or []) if t and t != RANDOM]
    if type_ == RANDOM:
        type_, chosen = rng.choice(RANDOM_TYPES), []
    fresh = len(chosen) == 1
    if turn:
        chosen = [turn]
    if not fresh and rng.random() < revision_chance:
        past = query(
            """SELECT p.id, p.type, p.topic, p.difficulty, MAX(a.started_at) AS last, AVG(a.score) AS avg
               FROM problems p JOIN attempts a ON a.problem_id = p.id
               WHERE p.type = ? AND (? = 'random' OR p.difficulty = ?) GROUP BY p.id, p.type, p.topic, p.difficulty""",
            type_, difficulty, difficulty,
        )
        past = [p for p in past if p["id"] not in skip and (not chosen or p["topic"] in chosen)]
        if past:
            weights = [(6 - (p["avg"] or 2.5)) ** 2 * (1 + (time.time() - p["last"]) / 86400) for p in past]
            p = rng.choices(past, weights)[0]
            return p["type"], p["difficulty"], p["topic"], p["id"]
    if difficulty == RANDOM:
        difficulty = rng.choices(list(DIFFICULTIES), list(DIFFICULTIES.values()))[0]
    if len(chosen) == 1:
        return type_, difficulty, chosen[0], None
    return type_, difficulty, topic_order(type_, chosen or topic_lists[type_], rng)[0], None


def recent_titles(type_: str, topic: str, limit: int = 15) -> List[str]:
    return [r["title"] for r in query("SELECT title FROM problems WHERE type = ? AND topic = ? ORDER BY id DESC LIMIT ?", type_, topic, limit)]
