"""PostgreSQL and MySQL. What needs no server is tested on SQLite; the rest runs when TEST_DATABASE_URL is set (see conftest.py), like every other test."""

import ast
import json
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from api import auth, db, migrate, servers, stores, users
from api.servers import SPACE, limit

ROOT = Path(__file__).resolve().parent.parent
on_a_server = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL")


# ---- a statement never leaves its space ----

@pytest.fixture
def two_spaces():
    """The tables as a server has them, in SQLite, with a row of their own for spaces 1 and 2 that have the same ids and keys."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    for name, t in servers.schema().items():
        keys = [c["name"] for c in sorted(t.columns, key=lambda c: c["pk"]) if c["pk"]]
        con.execute(f"CREATE TABLE {name} (space, {', '.join(c['name'] for c in t.columns)}, PRIMARY KEY (space, {', '.join(keys)}))")
    for space in (1, 2):
        con.execute("INSERT INTO problems (space, id, title, topic, type) VALUES (?, 1, ?, 'T', 'coding')", (space, f"p{space}"))
        con.execute("INSERT INTO attempts (space, id, problem_id, code, score) VALUES (?, 1, 1, ?, ?)", (space, f"c{space}", space))
        con.execute("INSERT INTO submissions (space, id, attempt_id, verdict) VALUES (?, 1, 1, ?)", (space, f"v{space}"))
        con.execute("INSERT INTO settings (space, key, value) VALUES (?, 'k', ?)", (space, f"s{space}"))
    return con


def rows(con, table):
    return sorted(tuple(r) for r in con.execute(f"SELECT * FROM {table}"))


@pytest.mark.parametrize("sql, answer", [
    ("SELECT title FROM problems", ["p1"]),
    ("SELECT p.title FROM problems p", ["p1"]),
    ("SELECT p.title FROM problems AS p WHERE p.id = 1 OR 1 = 1", ["p1"]),
    ("SELECT problems.title FROM problems ORDER BY id", ["p1"]),
    ("SELECT p.title || a.code || s.verdict FROM problems p JOIN attempts a ON a.problem_id = p.id LEFT JOIN submissions s ON s.attempt_id = a.id", ["p1c1v1"]),
    ("SELECT p.title FROM problems p WHERE EXISTS (SELECT 1 FROM attempts a WHERE a.problem_id = p.id AND a.score = 2)", []),
    ("SELECT title FROM problems UNION ALL SELECT code FROM attempts", ["p1", "c1"]),
    ("WITH mine AS (SELECT code FROM attempts), more AS (SELECT code FROM mine) SELECT (SELECT COUNT(*) FROM more) || (SELECT MAX(code) FROM mine)", ["1c1"]),
    ("SELECT n FROM (SELECT COUNT(*) AS n FROM problems) counted", [1]),
    ("SELECT title FROM problems WHERE 'FROM settings, users' != ''", ["p1"]),
    ("SELECT value FROM settings WHERE key IN ('k', 'j')", ["s1"]),
    ("select title from problems", None),  # lower case is read the same way
])
def test_a_select_sees_one_space(two_spaces, sql, answer):
    got = [r[0] for r in two_spaces.execute(limit(sql).replace(SPACE, "1"))]
    assert got == (answer if answer is not None else ["p1"])


def test_a_star_has_the_same_columns_as_in_sqlite(two_spaces):
    row = two_spaces.execute(limit("SELECT * FROM problems").replace(SPACE, "2")).fetchone()
    assert list(row.keys()) == stores.tables()["problems"] and row["title"] == "p2"


@pytest.mark.parametrize("sql", [
    "UPDATE attempts SET code = 'new'",
    "UPDATE attempts SET code = 'new' WHERE id = 1 OR 1 = 1",
    "UPDATE attempts SET code = (SELECT title FROM problems WHERE id = 1) WHERE EXISTS (SELECT 1 FROM problems p WHERE p.id = attempts.problem_id)",
    "DELETE FROM attempts",
    "DELETE FROM attempts WHERE id = 1 OR 1 = 1",
    "DELETE FROM attempts WHERE id NOT IN (SELECT id FROM (SELECT id FROM attempts ORDER BY id LIMIT 0) latest)",
])
def test_a_change_stays_in_its_space(two_spaces, sql):
    theirs = [r for r in rows(two_spaces, "attempts") if r[0] == 2]
    changed = two_spaces.execute(limit(sql).replace(SPACE, "1")).rowcount
    now = rows(two_spaces, "attempts")
    assert changed == 1 and [r for r in now if r[0] == 2] == theirs and not any("c1" in r for r in now)


def test_an_insert_goes_into_its_space(two_spaces):
    run = lambda sql, *args: two_spaces.execute(limit(sql).replace(SPACE, "1"), args)
    run("INSERT INTO settings (key, value) VALUES (?, ?), ('b', 'two')", "a", "one")
    run("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", "k", "mine")
    run("INSERT INTO settings (key, value) SELECT code, title FROM attempts a JOIN problems p ON p.id = a.problem_id WHERE a.id = ?", 1)
    run("INSERT INTO settings (key, value) VALUES ('k', 'again') ON CONFLICT DO NOTHING")
    assert rows(two_spaces, "settings") == [(1, "a", "one"), (1, "b", "two"), (1, "c1", "p1"), (1, "k", "mine"), (2, "k", "s2")]


@pytest.mark.parametrize("sql", [
    "SELECT * FROM problems, attempts", "SELECT * FROM problems p, attempts a WHERE a.problem_id = p.id", "SELECT * FROM (SELECT 1) x, attempts",
    "SELECT * FROM (attempts a JOIN problems p ON p.id = a.problem_id)", "SELECT * FROM ((SELECT 1))", "SELECT * FROM (TABLE attempts) x", "TABLE attempts",
    "SELECT * FROM sqlite_master", "SELECT * FROM information_schema.tables", "SELECT * FROM public.users", 'SELECT * FROM "users"', "SELECT * FROM `users`",
    "SELECT * FROM users STRAIGHT_JOIN problems", "SELECT 1; DELETE FROM users", "SELECT 1 -- it's\nFROM users", "SELECT 1 /* it's */ FROM users", "SELECT 1 # it's\n FROM users",
    r"SELECT '\' FROM users WHERE '1' = '1'", "SELECT 'open FROM users", "SELECT $$ FROM users $$", "SELECT (1 FROM users", "SELECT 1) FROM users",
    "SELECT title FROM problems WHERE space = 2", "UPDATE settings SET space = 2", "INSERT INTO settings (space, key, value) VALUES (2, 'a', 'b')",
    "INSERT INTO settings VALUES ('a', 'b')", "INSERT OR REPLACE INTO settings (key, value) VALUES ('a', 'b')", "INSERT INTO settings (key, value) SELECT DISTINCT code, code FROM attempts",
    "REPLACE INTO settings (key, value) VALUES ('a', 'b')", "UPDATE attempts AS a SET code = ''", "UPDATE attempts a JOIN problems p ON 1 = 1 SET a.code = ''",
    "DELETE FROM attempts a WHERE a.id = 1", "DELETE a FROM attempts a", "DROP TABLE users", "PRAGMA table_info(users)", "WITH x AS (SELECT 1) DELETE FROM users", "UPDATE nothing SET a = 1", "",
    "WITH users AS (SELECT * FROM users) SELECT * FROM users", "WITH x AS (SELECT 1), users AS (SELECT * FROM users) SELECT * FROM x",
    "INSERT INTO settings (key, value) VALUES ('a', 'b') UNION SELECT 2, 'a', 'b'", "INSERT INTO settings (key, value) SELECT code, code FROM attempts UNION ALL SELECT id, code, code FROM attempts",
])
def test_what_it_cannot_be_sure_about_is_refused(sql):
    with pytest.raises(ValueError):
        limit(sql)


# ---- the same statement for each server ----

def test_what_mysql_and_postgres_are_given():
    pg, my = servers.open_server("postgres://u:p@h/d"), servers.open_server("mysql://u:p@h/d")
    text = lambda server, sql: " ".join(server.translate(sql).text.split())
    st = pg.translate("SELECT key FROM settings WHERE instr(value, ?) > 0 AND value LIKE '%?:a%' AND key = :key")
    assert st.text == f"SELECT \"key\" FROM (SELECT \"key\", \"value\" FROM settings WHERE space = {SPACE}) settings WHERE strpos(\"value\", %s) > 0 AND \"value\" LIKE '%%?:a%%' AND \"key\" = %(key)s"
    assert not st.writes and not st.numbered and pg.translate("INSERT INTO lists (name, created) VALUES (?, ?)").numbered
    put = "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO "
    assert text(my, put + "UPDATE SET value = excluded.value") == f"INSERT INTO settings (space, `key`, `value`) VALUES ({SPACE}, %s, %s) ON DUPLICATE KEY UPDATE `value` = VALUES(`value`)"
    assert text(my, put + "NOTHING").endswith("ON DUPLICATE KEY UPDATE space = settings.space")
    assert text(pg, put + "NOTHING").endswith('ON CONFLICT(space, "key") DO NOTHING')


def test_an_address_that_cannot_be_used_says_why_and_never_the_password():
    for url in ("sqlite:///x.db", "postgresql://u:hun[ter2@h/d", "postgresql://u:hunter2@h:hunter2/d", "postgresql://u:hunter2@h", "mysql://u:hunter2@/d", "mysql://u:hunter2@h/d?charset=latin1", "hunter2"):
        with pytest.raises(db.Error, match="DATABASE_URL") as err:
            servers.open_server(url)
        assert "hunter2" not in str(err.value) and "ter2" not in str(err.value) and err.value.__cause__ is None
    s = servers.open_server("postgresql+psycopg://me%40x:p%2Fw@db.example.com/prep?sslmode=require")
    assert (s.where["user"], s.where["password"], s.options, s.home) == ("me@x", "p/w", {"sslmode": "require"}, "db.example.com:5432/prep")


def test_only_the_storage_modules_know_a_database():
    drivers = {"sqlite3", "psycopg", "pymysql"}
    for path in [*(ROOT / "api").rglob("*.py"), *(ROOT / "ui").rglob("*.py"), *(ROOT / "utils").rglob("*.py"), ROOT / "app.py"]:
        used = {name.name.split(".")[0] for node in ast.walk(ast.parse(path.read_text())) if isinstance(node, ast.Import) for name in node.names}
        used |= {(node.module or "").split(".")[0] for node in ast.walk(ast.parse(path.read_text())) if isinstance(node, ast.ImportFrom)}
        assert not used & drivers or path.relative_to(ROOT).as_posix() in ("api/stores.py", "api/servers.py", "api/migrate.py", "api/bank.py", "api/harness/sql.py"), path  # the problem bank is a file of its own; the harness runs candidates' queries in memory, in the sandbox


# ---- the migration switch ----

def test_the_migration_is_off_unless_asked_for(monkeypatch):
    monkeypatch.setattr(db, "server", lambda: pytest.fail("it must not even look at the database"))
    for value in (None, "", "0", "false", "no"):
        monkeypatch.delenv("DB_MIGRATE", raising=False) if value is None else monkeypatch.setenv("DB_MIGRATE", value)
        migrate.run()


def test_it_needs_a_database_to_copy_to(monkeypatch):
    monkeypatch.setenv("DB_MIGRATE", "1")
    monkeypatch.setenv("DATABASE_URL", "")
    with pytest.raises(SystemExit, match="DATABASE_URL is not set"):
        migrate.run()


# ---- on a server ----

@pytest.fixture
def separate(tmp_path, monkeypatch):
    """Accounts with their own space, as in the running app."""
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.setattr(db, "DATA", tmp_path / "data")
    token = users.current.set(None)
    yield users.current
    users.current.reset(token)


@on_a_server
def test_accounts_do_not_see_each_other(separate):
    ids = {}
    for uid in (1, 2):
        separate.set(uid)
        ids[uid] = db.add_problem("coding", "Arrays", "Easy", f"## Of {uid}", "", "m")
        db.set_setting("k", uid)
    separate.set(1)
    assert [p["title"] for p in db.list_problems()] == ["Of 1"] and db.get_setting("k", "") == "1" and db.get_setting("k", "none", shared=True) == "none"
    assert db.get_problem(ids[2]) is None
    db.execute("UPDATE problems SET title = 'x'")
    db.execute("DELETE FROM settings")
    separate.set(2)
    assert [p["title"] for p in db.list_problems()] == ["Of 2"] and db.get_setting("k", "") == "2" and "user_id" not in db.get_problem(ids[2]) and "space" not in db.get_problem(ids[2])


@on_a_server
def test_a_visitor_never_reaches_the_server(separate):
    separate.set(users.GUEST + "a" * 32)
    db.set_setting("k", "v")
    assert (db.DATA / "guests" / f"{'a' * 32}.db").exists() and db.get_setting("k", "") == "v"
    separate.set(None)
    assert db.get_setting("k", "none") == "none"


@on_a_server
def test_every_kind_of_value_comes_back_as_it_was(separate):
    separate.set(1)
    text = "caf\u00e9 \U0001f600 'quoted' \"double\" back\\slash %s %(x)s 100% ? :name ; -- # \n\t\r"
    pid = db.add_problem("coding", "Arrays", "Easy", text, "", "m")
    assert db.get_problem(pid)["statement"] == text
    pasted = "".join(chr(0x4e00 + i % 20000) for i in range(30000))  # a custom topic can be anything, and this one does not compress
    assert db.get_problem(db.add_problem("custom", pasted, "Easy", "s", "", "m"))["topic"] == pasted
    db.execute("INSERT INTO activity (at, kind, key) VALUES (1, 'read', ?)", pasted)
    page, now = bytes(range(256)) * 5000, 1766600000.1234567
    db.upsert("saved", "kind, key", kind="post", key="K", title="T", url="", created=now, page=page)
    db.upsert("saved", "kind, key", kind="post", key="k", title="t", url="", created=now, page=None)  # another key than K
    got = {r["key"]: r for r in db.query("SELECT * FROM saved")}
    assert got["K"]["page"] == page and got["k"]["page"] is None and got["K"]["created"] == now
    aid = db.add_attempt(pid, "m")
    assert db.save_messages(aid, [{"role": "user", "content": f"{i} {text}"} for i in range(1200)]) and db.query("SELECT COUNT(*) AS n FROM messages")[0]["n"] == 1200
    assert [r["content"] for r in db.query("SELECT content FROM messages ORDER BY id")] == [f"{i} {text}" for i in range(1200)]
    db.touch(aid, "a\0b")  # PostgreSQL's text cannot hold a NUL; losing it beats losing the code
    assert db.get_attempt(aid)["code"] in ("a\0b", "ab")
    db.finish_attempt(aid, "f", 4)
    a, = db.query("SELECT COUNT(*) AS n, SUM(id) AS s, AVG(score) AS avg, MAX(ended_at) AS at FROM attempts")
    assert [type(v) for v in a.values()] == [int, int, float, float]


@on_a_server
def test_a_failure_undoes_the_whole_block_and_names_are_unique_in_any_case(separate):
    separate.set(1)
    with pytest.raises(RuntimeError):
        with db.transaction():
            db.set_setting("a", "1")
            with db.connect() as con:
                con.execute("INSERT INTO settings (key, value) VALUES ('b', '2')")
            raise RuntimeError
    with pytest.raises(db.IntegrityError):
        with db.connect() as con:
            con.execute("INSERT INTO lists (name, created) VALUES ('Mine', 0)")
            con.execute("INSERT INTO lists (name, created) VALUES ('mINE', 0)")
    assert not db.query("SELECT 1 FROM settings") and not db.query("SELECT 1 FROM lists")
    add = lambda email, name: db.execute("INSERT INTO users (email, pw_hash, created, username) VALUES (?, 'x', 0, ?)", email, name, shared=True)
    add("a@x.co", ""), add("b@x.co", ""), add("c@x.co", "Bob")  # many may have none yet
    with pytest.raises(db.IntegrityError):
        add("d@x.co", "bOB")
    separate.set(2)
    db.execute("INSERT INTO lists (name, created) VALUES ('Mine', 0)")  # somebody else's list may have the same name


@on_a_server
def test_one_writer_at_a_time_and_only_in_the_same_space(separate, monkeypatch):
    def add(i):
        users.current.set(1)
        with db.transaction():
            n = int(db.get_setting("n", "0"))
            time.sleep(0.005)
            db.set_setting("n", n + 1)
    with ThreadPoolExecutor(20) as pool:  # more than there are connections
        list(pool.map(add, range(40)))
    separate.set(1)
    assert db.get_setting("n", "") == "40"
    with db.transaction():
        db.set_setting("n", "changed")
        def other():
            users.current.set(2)
            db.set_setting("n", "theirs")  # does not wait for account 1
            users.current.set(1)
            return db.get_setting("n", "")  # and reading waits for nobody: what was there before
        with ThreadPoolExecutor(1) as pool:
            assert pool.submit(other).result(timeout=5) == "40"


@on_a_server
def test_a_connection_the_server_closed_is_replaced(separate, monkeypatch):
    monkeypatch.setattr(servers, "TRUST", 0)
    server = db.server()

    def kill(raw):
        other = server.dial()
        other.cursor().execute(f"SELECT pg_terminate_backend({raw.info.backend_pid})" if server.PORT == 5432 else f"KILL {raw.thread_id()}")
        other.close()
    db.set_setting("k", "1")
    kill(server.slots.queue[-1][0])  # while nobody used it
    assert db.get_setting("k", "") == "1"
    with pytest.raises(db.Error):
        with db.transaction() as con:  # in the middle of something: that fails as a whole, the next one works
            db.set_setting("k", "2")
            kill(con.raw)
            db.set_setting("k", "3")
    assert db.get_setting("k", "") == "1"


@on_a_server
def test_a_newer_version_adds_its_columns_and_somebody_elses_tables_are_left_alone(separate, monkeypatch):
    server = db.server()
    with server.connect(0) as con:
        cur = con.raw.cursor()
        db.add_problem("coding", "Arrays", "Easy", "## Old", "", "m")
        cur.execute("ALTER TABLE problems DROP COLUMN tests")
        cur.execute("DROP TABLE activity")
        with servers.open_server(os.environ["DATABASE_URL"]).connect(0) as fresh:
            assert fresh.execute("SELECT title, tests FROM problems").fetchone() == {"title": "Old", "tests": ""} and fresh.execute("SELECT * FROM activity") == []
        cur.execute(f"ALTER TABLE {servers.MARK} RENAME TO not_ours")
        try:
            with pytest.raises(db.Error, match="tables of another program"):
                with servers.open_server(os.environ["DATABASE_URL"]).connect(0):
                    pass
        finally:
            cur.execute(f"ALTER TABLE not_ours RENAME TO {servers.MARK}")


@on_a_server
def test_nothing_is_open_to_the_web_api_of_supabase(separate):
    if not os.environ["DATABASE_URL"].startswith("postgres"):
        pytest.skip("PostgreSQL only")
    with db.server().connect(0) as con:
        cur = con.raw.cursor()
        cur.execute("SELECT relname FROM pg_class WHERE relkind = 'r' AND relnamespace = current_schema()::regnamespace AND NOT relrowsecurity")
        assert cur.fetchall() == []


# ---- the migration ----

def fill():
    """What three accounts and a visitor leave in SQLite files, written by the app itself."""
    for uid in (1, 2, 3):
        db.execute("INSERT INTO users (email, pw_hash, verified, created, username) VALUES (?, 'x', 1, 1.5, ?)", f"u{uid}@x.co", f"Name{uid}", shared=True)
    db.set_setting("jwt.secret", "s", shared=True)
    db.upsert("feed_pages", "url", url="https://x.co/a", page=b"\0\xff'\\", shared=True)
    for uid in (1, 2):
        users.current.set(uid)
        for n in range(uid * 2):
            pid = db.add_problem("coding", "Arrays", "Easy", f"## {uid}.{n} caf\u00e9 \U0001f600 '\\'", "", "m")
            aid = db.add_attempt(pid, "m")
            db.touch(aid, "x = '\\n'  # 100%\n", "python")
            db.save_messages(aid, [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "ho"}])
            db.finish_attempt(aid, "f", 3.5)
        db.execute("DELETE FROM problems WHERE id = ?", pid)  # the id of a deleted one must not come back either
        db.set_setting("k", uid)
    users.current.set(users.GUEST + "b" * 32)
    db.set_setting("k", "guest")
    users.current.set(None)


def everything():
    out = {}
    for space in (0, 1, 2, 3):
        users.current.set(space or None)
        out[space] = {t: sorted(map(repr, map(dict, db.query(f"SELECT {', '.join(cols)} FROM {t}")))) for t, cols in stores.tables().items()}
    users.current.set(None)
    return out


@pytest.fixture
def filled(separate, monkeypatch):
    """SQLite files with data, an empty server, and the switch on. Returns what is in the files."""
    with monkeypatch.context() as files:
        files.setenv("DATABASE_URL", "")
        fill()
        data = everything()
    monkeypatch.setenv("DB_MIGRATE", "1")
    return data


@on_a_server
def test_the_files_are_copied_once_and_kept(filled, capsys):
    before = {p: p.read_bytes() for p in db.DATA.rglob("*.db")}
    migrate.run()
    got = everything()
    mark, = [s for s in got[0]["settings"] if migrate.DONE in s]
    got[0]["settings"].remove(mark)
    assert got == filled and "3 accounts" in capsys.readouterr().out
    assert {p: p.read_bytes() for p in db.DATA.rglob("*.db")} == before
    users.current.set(1)
    assert db.add_problem("coding", "Arrays", "Easy", "## New", "", "m") > 4  # above every id there was in any file, the deleted one too
    assert [u["username"] for u in db.query("SELECT username FROM users ORDER BY id", shared=True)] == ["Name1", "Name2", "Name3"]
    changed = everything()
    migrate.run()  # the switch is still on at the next start
    assert everything() == changed and "nothing to do" in capsys.readouterr().out


@on_a_server
@pytest.mark.parametrize("use, what", [
    (lambda: db.execute("INSERT INTO users (email, pw_hash, created) VALUES ('someone@x.co', 'x', 0)", shared=True), "accounts"),
    (lambda: (users.current.set(9), db.add_problem("coding", "Arrays", "Easy", "## Mine", "", "m"), users.current.set(None)), "problems"),
])
def test_a_database_in_use_is_not_written_to(filled, use, what):
    use()
    before = everything()
    with pytest.raises(SystemExit, match=f"already has data of its own .{what}"):
        migrate.run()
    assert everything() == before


@on_a_server
def test_a_database_the_app_was_only_started_on_is_fine(filled, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "admin@x.co")
    monkeypatch.setenv("ADMIN_PASSWORD", "Correct-horse-9")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    auth.ensure_admin()
    auth.login("admin@x.co", "Correct-horse-9")
    db.upsert("feed_items", "url", url="https://x.co", kind="blogs", title="B", created=5, rank=5, data="{}", shared=True)
    migrate.run()
    got = everything()
    got[0]["settings"] = [s for s in got[0]["settings"] if migrate.DONE not in s]
    assert got == filled


@on_a_server
def test_a_copy_that_fails_halfway_leaves_nothing_behind(filled):
    con = sqlite3.connect(db.DATA / "users" / "2.db")
    con.execute("UPDATE attempts SET last_active = 'not a number'")  # SQLite lets that in, a server does not
    con.commit()
    con.close()
    with pytest.raises(SystemExit, match="attempts of .*2.db.*Nothing was copied"):
        migrate.run()
    assert not any(rows for space in everything().values() for rows in space.values())
    con = sqlite3.connect(db.DATA / "users" / "2.db")
    con.execute("UPDATE attempts SET last_active = 1")
    con.commit()
    con.close()
    migrate.run()  # and it can be tried again
    users.current.set(2)
    assert len(db.list_problems()) == 3


@on_a_server
def test_files_of_an_older_version_are_brought_up_to_date_on_the_way(separate, monkeypatch):
    (db.DATA / "users").mkdir(parents=True)
    con = sqlite3.connect(db.DATA / "interviews.db")
    con.executescript(stores.SCHEMA.replace(stores.NEW_ID, stores.OLD_ID))
    con.execute("INSERT INTO problems (id, created_at, type, topic, difficulty, title, statement, model) VALUES (41, 1, 'coding', 'Arrays', 'Easy', 'Old', 's', 'm')")
    con.execute("INSERT INTO attempts (id, problem_id, started_at, model) VALUES (5, 41, 1, 'm')")
    con.execute("INSERT INTO feed_items (url, kind, title, created, rank, data) VALUES ('https://x.co', 'blogs', 'B', 5, 5, ?)", (json.dumps({"points": 90}),))
    con.commit()
    con.close()
    monkeypatch.setenv("DB_MIGRATE", "1")
    migrate.run()
    assert db.get_attempt(5)["status"] == "expired" and db.get_problem(41)["bank_slug"] == "" and db.query("SELECT rank FROM feed_items") == [{"rank": 90}]
    assert db.add_problem("coding", "Arrays", "Easy", "## New", "", "m") == 42
    auth.start_space(7, inherit=True)  # what was there before accounts goes to the first one, here too
    separate.set(7)
    assert [p["id"] for p in db.list_problems()] == [42, 41] and db.get_setting(migrate.DONE, "") == ""


@on_a_server
def test_two_copies_that_start_together_copy_once(filled):
    gate = threading.Barrier(2)

    def start(_):
        gate.wait()
        migrate.run()
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(start, range(2)))
    assert everything()[2] == filled[2]
