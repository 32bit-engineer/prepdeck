"""Where the data is kept: SQLite files (the default), or a PostgreSQL or MySQL server (api/servers.py) when DATABASE_URL is set.

api/db.py picks the store. Nothing else in the app knows which one it is, and all of them promise the same:
- A place holds one account's data, or what everybody shares. A statement never reaches another place.
- connect() commits when the block ends and rolls back when it fails. One writer at a time per place, the next one waits.
- An id is never given out twice.

The SQL everywhere else has to mean the same to each of them: name the columns of an INSERT, ON CONFLICT instead of INSERT OR ..., lower(a) = lower(b)
instead of COLLATE NOCASE, instr(a, b) > 0, every selected column in the GROUP BY, and dates and JSON handled in Python.
TEST_DATABASE_URL runs the tests on a server (tests/conftest.py)."""

import re
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

# AUTOINCREMENT: an id is never given out twice, so a button in an old tab cannot reach what took the place of the thing it was for.
SCHEMA = """
CREATE TABLE IF NOT EXISTS problems (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL NOT NULL, type TEXT NOT NULL, topic TEXT NOT NULL,
    difficulty TEXT NOT NULL, title TEXT NOT NULL, statement TEXT NOT NULL,
    starter_code TEXT NOT NULL DEFAULT '', model TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, problem_id INTEGER NOT NULL REFERENCES problems(id),
    started_at REAL NOT NULL, ended_at REAL, model TEXT NOT NULL, feedback TEXT, score REAL);
CREATE TABLE IF NOT EXISTS interviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT, started_at REAL NOT NULL, ended_at REAL, minutes INTEGER NOT NULL, planned INTEGER NOT NULL,
    deadline REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active', feedback TEXT, score REAL);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, attempt_id INTEGER NOT NULL REFERENCES attempts(id),
    role TEXT NOT NULL, content TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, attempt_id INTEGER NOT NULL REFERENCES attempts(id),
    created_at REAL NOT NULL, code TEXT NOT NULL);
-- what happened in a Build with AI interview, line by line and never changed: messages is written anew with every save, so nothing can point at a row of it
CREATE TABLE IF NOT EXISTS attempt_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, attempt_id INTEGER NOT NULL REFERENCES attempts(id),
    at REAL NOT NULL, actor TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL);
-- grades that are still to be written, of everybody (api/jobs.py)
CREATE TABLE IF NOT EXISTS grading_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, attempt_id INTEGER NOT NULL, tries INTEGER NOT NULL, due REAL NOT NULL,
    failed INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL, UNIQUE (owner, attempt_id));
CREATE TABLE IF NOT EXISTS solutions (problem_id INTEGER NOT NULL, lang TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY (problem_id, lang));
-- tested solutions of problem-bank questions, kept in the shared database so they are written once for everyone
CREATE TABLE IF NOT EXISTS bank_solutions (slug TEXT NOT NULL, lang TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY (slug, lang));
-- solutions users chose to publish for a problem-bank question; shared database, one per user, problem and language
CREATE TABLE IF NOT EXISTS community_solutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL, lang TEXT NOT NULL, user_id INTEGER NOT NULL, created REAL NOT NULL,
    title TEXT NOT NULL, notes TEXT NOT NULL, code TEXT NOT NULL, UNIQUE (slug, lang, user_id));
-- pictures uploaded for those posts
CREATE TABLE IF NOT EXISTS community_images (id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created REAL NOT NULL, mime TEXT NOT NULL, data BLOB NOT NULL);
-- usernames people gave up: held for them, so nobody else can pass as them
CREATE TABLE IF NOT EXISTS old_usernames (name TEXT PRIMARY KEY COLLATE NOCASE, user_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS follows (follower INTEGER NOT NULL, followed INTEGER NOT NULL, PRIMARY KEY (follower, followed));
-- one row per visitor and day, so reloading a page does not count twice
CREATE TABLE IF NOT EXISTS profile_views (user_id INTEGER NOT NULL, viewer_id INTEGER NOT NULL, day TEXT NOT NULL, PRIMARY KEY (user_id, viewer_id, day));
CREATE TABLE IF NOT EXISTS feed_items (
    url TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, created REAL NOT NULL, rank REAL NOT NULL, data TEXT NOT NULL);
-- posts already judged and turned down, so the next refresh does not fetch and judge them again
CREATE TABLE IF NOT EXISTS feed_seen (url TEXT PRIMARY KEY, seen REAL NOT NULL);
-- the full text of a post, fetched once when the first user saves it; everyone after copies it from here
CREATE TABLE IF NOT EXISTS feed_pages (url TEXT PRIMARY KEY, page BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS saved (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, key TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL, page BLOB, UNIQUE(kind, key));
CREATE TABLE IF NOT EXISTS learn_pages (key TEXT PRIMARY KEY, page BLOB NOT NULL);
-- api/vectors.py: what a piece of text means to one embedding model. hash: of the text, so a changed text is embedded again
-- api/memory.py: what a graded debrief said they got wrong, in the account's own file. Never shared
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL NOT NULL, kind TEXT NOT NULL, topic TEXT NOT NULL, attempt_id INTEGER NOT NULL, text TEXT NOT NULL,
    UNIQUE (attempt_id, text));
CREATE TABLE IF NOT EXISTS vectors (kind TEXT NOT NULL, ref TEXT NOT NULL, model TEXT NOT NULL, hash TEXT NOT NULL, vec BLOB NOT NULL, PRIMARY KEY (kind, ref, model));
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- accounts: only the shared database (data/interviews.db) uses these three
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE, pw_hash TEXT NOT NULL, verified INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS refresh_tokens (hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL, used REAL);
CREATE TABLE IF NOT EXISTS otps (email TEXT NOT NULL, purpose TEXT NOT NULL, hash TEXT NOT NULL, expires REAL NOT NULL, tries INTEGER NOT NULL DEFAULT 0, sent REAL NOT NULL, PRIMARY KEY (email, purpose));
CREATE TABLE IF NOT EXISTS llm_usage (day TEXT NOT NULL, user_id INTEGER NOT NULL, calls INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, user_id));
CREATE TABLE IF NOT EXISTS llm_keys (user_id INTEGER NOT NULL, provider TEXT NOT NULL, sealed TEXT NOT NULL, tail TEXT NOT NULL, added REAL NOT NULL, PRIMARY KEY (user_id, provider));
CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, score REAL);
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT, goal TEXT NOT NULL, target TEXT NOT NULL, minutes INTEGER NOT NULL, weekdays TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plan_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, pos REAL NOT NULL, day TEXT NOT NULL, created REAL NOT NULL, kind TEXT NOT NULL,
    title TEXT NOT NULL, minutes INTEGER NOT NULL, data TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'todo', done_day TEXT NOT NULL DEFAULT '', ref TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS sprint_reviews (n INTEGER PRIMARY KEY, created REAL NOT NULL, finished INTEGER NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS list_items (
    list_id INTEGER NOT NULL REFERENCES lists(id), ref TEXT NOT NULL, added REAL NOT NULL, PRIMARY KEY (list_id, ref));
CREATE INDEX IF NOT EXISTS idx_attempts_problem ON attempts(problem_id);
CREATE INDEX IF NOT EXISTS idx_messages_attempt ON messages(attempt_id);
CREATE INDEX IF NOT EXISTS idx_submissions_attempt ON submissions(attempt_id);
CREATE INDEX IF NOT EXISTS idx_events_attempt ON attempt_events(attempt_id);
"""

# columns added after the first release; existing databases get them on first connect
ADDED_COLUMNS = [("problems", "tests", "TEXT NOT NULL DEFAULT ''"), ("submissions", "verdict", "TEXT NOT NULL DEFAULT ''"), ("submissions", "lang", "TEXT NOT NULL DEFAULT ''"), ("users", "username", "TEXT NOT NULL DEFAULT ''"), ("users", "username_changed", "REAL NOT NULL DEFAULT 0"), ("users", "about", "TEXT NOT NULL DEFAULT ''"), ("users", "profile", "TEXT NOT NULL DEFAULT ''"), ("users", "avatar", "TEXT NOT NULL DEFAULT ''"), ("problems", "bank_slug", "TEXT NOT NULL DEFAULT ''"), ("plans", "brief", "TEXT NOT NULL DEFAULT ''"), ("plans", "outline", "TEXT NOT NULL DEFAULT ''"),
    # mode: interview (graded) or practice. status: active, finished or expired (closed for being idle or out of time)
    ("attempts", "mode", "TEXT NOT NULL DEFAULT 'interview'"), ("attempts", "status", "TEXT NOT NULL DEFAULT 'finished'"),
    ("attempts", "last_active", "REAL"), ("attempts", "code", "TEXT NOT NULL DEFAULT ''"), ("attempts", "interview_id", "INTEGER"), ("attempts", "lang", "TEXT NOT NULL DEFAULT 'java'"),
    ("attempts", "tests", "TEXT"),  # NULL: an attempt from before this column, its cases are the problem's
    ("attempts", "drafts", "TEXT"),  # JSON {language: code} for every language written in; code and lang stay the one used last
    ("attempts", "grill", "INTEGER NOT NULL DEFAULT 0"),  # how hard the follow-up round is, in percent; 0: none
    ("attempts", "saver", "TEXT"),  # the opened page that changed the code last
    ("saved", "words", "INTEGER"), ("saved", "excerpt", "TEXT"),  # of a post's text; NULL: not looked at yet
    ("attempts", "chat_saver", "TEXT"), ("attempts", "chat_rev", "INTEGER NOT NULL DEFAULT 0"),  # the same for the chat, and how often it was saved
    ("attempts", "brief", "TEXT"),  # JSON, api/ade.py: what the candidate of a Build with AI interview said about themselves
    ("interviews", "choice", "TEXT"),  # JSON {type, difficulty, topic, stored}: what was picked on the form, for the next problems
    ("attempts", "signals", "TEXT"),  # JSON counts, api/integrity.py; NULL: the candidate did not agree to it, so nothing is kept
    ("attempts", "intro", "TEXT"), ("attempts", "intro_open", "INTEGER NOT NULL DEFAULT 0"),  # JSON [{role, content}], api/intro.py; NULL: it had none
    ("attempts", "persona", "TEXT NOT NULL DEFAULT ''"), ("attempts", "introduced", "INTEGER NOT NULL DEFAULT 0")]  # api/persona.py: the name of its interviewer or teacher, and whether they have said it

# Indexes on columns that were added after the first release (so they cannot sit in SCHEMA) and on the ones every page filters by.
INDEXES = """
-- '' is an account that has not chosen one yet
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username COLLATE NOCASE) WHERE username != '';
CREATE INDEX IF NOT EXISTS idx_attempts_interview ON attempts(interview_id);
CREATE INDEX IF NOT EXISTS idx_attempts_started ON attempts(started_at);
CREATE INDEX IF NOT EXISTS idx_problems_slug ON problems(bank_slug);
CREATE INDEX IF NOT EXISTS idx_problems_type_topic ON problems(type, topic);
CREATE INDEX IF NOT EXISTS idx_activity_at ON activity(at);
CREATE INDEX IF NOT EXISTS idx_activity_kind_key ON activity(kind, key);
CREATE INDEX IF NOT EXISTS idx_tasks_day ON plan_tasks(day, status);
CREATE INDEX IF NOT EXISTS idx_feed_kind_rank ON feed_items(kind, rank);
"""

# What everybody uses together, only ever in the shared place. Any other table is an account's own.
SHARED_TABLES = ("users", "refresh_tokens", "otps", "old_usernames", "follows", "profile_views", "community_solutions", "community_images",
                 "bank_solutions", "feed_items", "feed_seen", "feed_pages", "learn_pages", "vectors", "llm_usage", "llm_keys", "grading_jobs")

OLD_ID, NEW_ID = "id INTEGER PRIMARY KEY,", "id INTEGER PRIMARY KEY AUTOINCREMENT,"


def _never_reuse_ids(con: sqlite3.Connection) -> None:
    """Rebuild the tables of a database from before AUTOINCREMENT, all or none. Their indexes go with them: SCHEMA and INDEXES make them again."""
    old = lambda: con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' AND instr(sql, ?)", (OLD_ID,)).fetchall()
    if not old():
        return
    with con:
        con.execute("BEGIN IMMEDIATE")
        for name, sql in old():
            con.execute(re.sub(r'(?i)^CREATE TABLE\s+"?\w+"?', f"CREATE TABLE {name}_new", sql).replace(OLD_ID, NEW_ID))
            con.execute(f"INSERT INTO {name}_new SELECT * FROM {name}")
            con.execute(f"DROP TABLE {name}")
            con.execute(f"ALTER TABLE {name}_new RENAME TO {name}")


def create_tables(con: sqlite3.Connection) -> None:
    """The tables and indexes that are not there yet. The servers' tables are made from the same definition."""
    _never_reuse_ids(con)
    con.executescript(SCHEMA)
    for table, column, spec in ADDED_COLUMNS:
        if column not in [r[1] for r in con.execute(f"PRAGMA table_info({table})")]:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {spec}")
            if column == "status":  # attempts that were never finished before this existed
                con.execute("UPDATE attempts SET status = 'expired' WHERE ended_at IS NULL")
    if con.execute("SELECT 1 FROM feed_items WHERE kind = 'blogs' AND rank = created LIMIT 1").fetchone():  # the rank of a blog post used to be its date
        con.execute("UPDATE feed_items SET rank = COALESCE(json_extract(data, '$.points'), 0) WHERE kind = 'blogs'")
    con.executescript(INDEXES)


@lru_cache(maxsize=None)
def tables() -> Dict[str, List[str]]:
    """Every table and its columns, as the definition above makes them."""
    with closing(sqlite3.connect(":memory:")) as con:
        create_tables(con)
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid")]
        return {n: [r[1] for r in con.execute(f"PRAGMA table_info({n})")] for n in names}


class Error(Exception):
    """The database could not do it: busy, out of reach, or against one of its rules."""


class IntegrityError(Error):
    """Something that must be unique is there already."""


class Store:
    failures, duplicates = (), ()  # the driver's own errors: all of them, and those for something that is there already

    def __init__(self):
        self.open = threading.local()  # .cons: place -> the connection of the transaction this thread is in

    @contextmanager
    def connect(self, place):
        try:
            if con := self.open.__dict__.get("cons", {}).get(place):
                yield con
            else:
                with self.session(place) as con:
                    yield con
        except self.failures as err:
            text = (str(err).splitlines() or [type(err).__name__])[0]
            raise (IntegrityError if isinstance(err, self.duplicates) else Error)(text) from err

    @contextmanager
    def transaction(self, place):
        mine = self.open.__dict__.setdefault("cons", {})
        with self.connect(place) as con:
            if place in mine:  # already in one: that one decides
                yield con
                return
            self.begin(con)
            mine[place] = con
            try:
                yield con
            finally:
                del mine[place]


GUEST_DBS = 300  # visitors who are not signed in, at once
GUEST_TTL = 86400  # seconds a visitor's database is kept after its last write
GUEST_PAGES = 2048  # 8 MB each: browsing needs far less, and nobody gets to fill the disk


class Files(Store):
    """SQLite. A place is the path of a file."""
    failures, duplicates = sqlite3.Error, sqlite3.IntegrityError

    def __init__(self):
        super().__init__()
        self.ready = set()
        self.setup = threading.Lock()  # two requests meeting a new database file must not both alter it

    def make_room(self, folder: Path) -> None:
        """Before a new visitor's database: drop the stale ones, and the oldest when there are still too many."""
        files = sorted(folder.glob("*.db"), key=lambda p: p.stat().st_mtime)
        old = [p for p in files if time.time() - p.stat().st_mtime > GUEST_TTL]
        for p in old + files[len(old):max(len(old), len(files) - GUEST_DBS + 1)]:
            for name in (p, Path(f"{p}-wal"), Path(f"{p}-shm")):
                name.unlink(missing_ok=True)
            self.ready.discard(str(p))

    def begin(self, con) -> None:
        con.execute("BEGIN IMMEDIATE")

    @contextmanager
    def session(self, path: str):
        guest = Path(path).parent.name == "guests"
        if guest and not Path(path).exists():
            self.ready.discard(path)
            if Path(path).parent.exists():
                self.make_room(Path(path).parent)
        if path not in self.ready:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(path, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            if path not in self.ready:
                with self.setup:
                    if path not in self.ready:
                        con.execute("PRAGMA journal_mode=WAL")  # readers no longer wait for a writer, and the other way round
                        create_tables(con)
                        self.ready.add(path)
            if guest:
                con.execute(f"PRAGMA max_page_count={GUEST_PAGES}")
            con.execute("PRAGMA synchronous=NORMAL")  # safe with WAL, and much cheaper per commit
            with con:  # commits, or rolls back on error
                yield con
        finally:
            con.close()
