"""PostgreSQL (Supabase is one) and MySQL or MariaDB, for api/db.py: one database for everybody, where SQLite has a file per account.

Every table gets one more column, `space`: 0 is what SQLite keeps in data/interviews.db, N what it keeps in data/users/N.db. Nobody else in the app
knows about it. limit() puts it into every statement and refuses a statement it cannot be sure about, so no query reaches another account.

The tables are made on the first connection, from the definition in stores.py. What a newer version of the app adds to that is added here too."""

import queue
import re
import sqlite3
import ssl
import threading
import time
from contextlib import closing, contextmanager
from decimal import Decimal
from functools import lru_cache
from typing import Any, Dict, Iterable, Iterator, List, NamedTuple, Tuple
from urllib.parse import parse_qsl, unquote, urlsplit

from api import stores
from api.stores import Error, Store

SPACE = "\0"  # stands for the number of the space in a statement
MARK = "prepdeck_spaces"  # a table only this app makes: the others by our names are ours too
LOCK = 734105  # our locks, among those other programs may take in the same PostgreSQL database
POOL = 10  # connections at once. shortcut: hosted plans allow few, raise it when requests start to wait
WAIT = 10  # seconds to wait for a connection, or for whoever is writing: as long as SQLite waits
TRUST = 5  # seconds an unused connection is taken to be alive without asking

WORD = re.compile(r"(\s*)('(?:[^']|'')*'|:?[A-Za-z_]\w*|\d[\w.]*|\S)")
AFTER_TABLE = {"", "WHERE", "JOIN", "LEFT", "RIGHT", "INNER", "OUTER", "FULL", "CROSS", "NATURAL", "ON", "USING", "GROUP", "ORDER", "HAVING", "LIMIT",
               "OFFSET", "UNION", "EXCEPT", "INTERSECT", "WINDOW", "FOR", "SET", "RETURNING"}  # a word after a table that is not its alias


class _Words:
    """A statement cut into words, quoted text and signs."""

    def __init__(self, sql: str):
        found = WORD.findall(sql)
        self.gaps, self.text = [g for g, _ in found], [w for _, w in found]
        self.upper = [w.upper() for w in self.text] + [""] * 4  # so that looking ahead never runs off the end
        self.level, deep = [], 0  # how many parentheses each word is in; a pair is at the level outside it
        for w in self.text:
            deep -= w == ")"
            self.level.append(deep)
            deep += w == "("

    def close(self, i: int) -> int:
        return next(k for k in range(i + 1, len(self.text)) if self.text[k] == ")" and self.level[k] == self.level[i])

    def find(self, *words: str) -> int:
        """Where these words follow each other outside all parentheses, or -1."""
        return next((i for i in range(len(self.text)) if self.level[i] == 0 and tuple(self.upper[i:i + len(words)]) == words), -1)

    def join(self, words: List[str]) -> str:
        return "".join(g + w for g, w in zip(self.gaps, words))


def limit(sql: str) -> str:
    """The statement for one space only, with SPACE where its number goes. ValueError for anything this cannot be sure about."""
    def no(why: str):
        raise ValueError(f"{why}: {' '.join(sql.split())[:300]}")

    s = _Words(sql)
    t, up, out = s.text, s.upper, list(s.text)
    verb = up[0]
    if verb not in ("SELECT", "WITH", "INSERT", "UPDATE", "DELETE") or verb == "WITH" and {"INSERT", "UPDATE", "DELETE"} & set(up):
        no("Only SELECT, INSERT, UPDATE and DELETE work here")
    if "\\" in sql or set("'\"`;#$") & set(t) or any(a + b in ("--", "/*") and not gap for a, b, gap in zip(t, t[1:], s.gaps[1:])):
        no("No comments, quoted names, backslashes or second statement")  # each database reads these in its own way
    if {"SPACE", "TABLE", "STRAIGHT_JOIN"} & set(up):  # the first is not for the callers to choose, the others name tables in a way that is not looked at below
        no("SPACE, TABLE and STRAIGHT_JOIN cannot be used")
    if s.level and (min(s.level) < 0 or t.count("(") != t.count(")")):
        no("The parentheses do not match")

    def table(i: int) -> str:
        name = t[i].lower() if i < len(t) else ""
        return name if name in stores.tables() else no(f"No such table: {name}")

    named = {t[i].lower() for i in range(len(t)) if up[i + 1] == "AS" and up[i + 2] == "("} if verb == "WITH" else set()
    if named & stores.tables().keys():
        no("A WITH cannot have the name of a table")  # inside it, that name still means the table of everybody
    lists = set()  # the levels at which tables are being listed
    for i, w in enumerate(t):
        if up[i] in ("FROM", "JOIN"):
            lists.add(s.level[i])
            if up[i + 1] == "(" and up[i + 2] != "SELECT":
                no("Only a SELECT can be in parentheses here")
            if up[i + 1] == "(" or up[i + 1].lower() in named or verb == "DELETE" and i == 1:
                continue
            name = table(i + 1)
            alias = up[i + 2] not in AFTER_TABLE and re.fullmatch(r"[A-Z_]\w*", up[i + 2])
            out[i + 1] = f"(SELECT {', '.join(stores.tables()[name])} FROM {name} WHERE space = {SPACE})" + ("" if alias else f" {name}")
        elif up[i] in ("WHERE", "GROUP", "ORDER", "HAVING", "LIMIT", "UNION", "EXCEPT", "INTERSECT", "SELECT"):
            lists.discard(s.level[i])
        elif w == ")":
            lists.discard(s.level[i] + 1)
        elif w == "," and s.level[i] in lists:
            no("Write JOIN instead of a comma between tables")

    if verb == "INSERT":
        if up[1] != "INTO":
            no("INSERT OR ... is SQLite only, use ON CONFLICT")
        table(2)
        if up[3] != "(":
            no("Name the columns of an INSERT")
        out[3] = "(space, "
        i = s.close(3) + 1
        if up[i] == "VALUES" and up[i + 1] == "(":
            while up[i + 1] == "(":
                out[i + 1] = f"({SPACE}, "
                i = s.close(i + 1) + 1
        elif up[i] == "SELECT" and up[i + 1] != "DISTINCT":
            out[i] = f"SELECT {SPACE},"
        else:
            no("An INSERT takes VALUES (...) or a SELECT")
        if any(s.find(w) > 0 for w in ("UNION", "EXCEPT", "INTERSECT")):  # only the first part got the space
            no("An INSERT takes one SELECT")
        conflict = s.find("ON", "CONFLICT", "(")
        if conflict > 0:
            out[conflict + 2] = "(space, "
    elif verb in ("UPDATE", "DELETE"):
        i = 1 if verb == "UPDATE" else 2
        if verb == "DELETE" and up[1] != "FROM" or up[i + 1] not in (("SET",) if verb == "UPDATE" else ("WHERE", "")):
            no("UPDATE table SET ... and DELETE FROM table WHERE ..., without an alias")
        table(i)
        where = s.find("WHERE")
        if where > 0:
            out[where] = f"WHERE space = {SPACE} AND ("
            out[-1] += ")"
        else:
            out[-1] += f" WHERE space = {SPACE}"
    return s.join(out)


class Index(NamedTuple):
    name: str
    unique: bool
    columns: List[Tuple[str, bool]]  # and whether upper and lower case are the same to it
    where: str


class Table(NamedTuple):
    columns: List[Dict[str, Any]]  # as PRAGMA table_info gives them: name, type, notnull, dflt_value, pk
    numbered: bool  # its id is given out by the database
    indexes: List[Index]


@lru_cache(maxsize=None)
def schema() -> Dict[str, Table]:
    """Read from the tables SQLite makes of the definition in stores.py, so there is only one."""
    with closing(sqlite3.connect(":memory:")) as con:
        con.row_factory = sqlite3.Row
        stores.create_tables(con)
        made = {r["name"]: r["sql"] or "" for r in con.execute("SELECT name, sql FROM sqlite_master")}
        out = {}
        for table in stores.tables():
            indexes = []
            for ix in con.execute(f"PRAGMA index_list({table})").fetchall():
                columns = [(c["name"], c["coll"] == "NOCASE") for c in con.execute(f"PRAGMA index_xinfo({ix['name']})") if c["key"]]
                if ix["origin"] != "pk":
                    name = ix["name"] if ix["origin"] == "c" else f"{table}_{'_'.join(c for c, _ in columns)}_key"
                    indexes.append(Index(name, bool(ix["unique"]), columns, made.get(ix["name"], "").partition(" WHERE ")[2]))
            out[table] = Table([dict(c) for c in con.execute(f"PRAGMA table_info({table})")], "AUTOINCREMENT" in made[table], indexes)
        return out


class Statement(NamedTuple):
    text: str
    writes: bool
    numbered: bool  # an INSERT that gets an id


class Rows(list):
    """The rows of a statement as dicts, with what else sqlite3's cursor knows."""
    rowcount, lastrowid = 0, None

    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return self


def _plain(value):
    """What SQLite would have answered."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, Decimal):  # sums and averages
        return float(value) if value.as_tuple().exponent < 0 else int(value)
    return value


def _bundled(statements: Iterable[str]) -> Iterator[str]:
    """Up to 500 of them in one message, or about 1 MB: a MySQL server takes no more than 16 in some versions."""
    ready, size = [], 0
    for text in statements:
        ready.append(text)
        size += len(text)
        if len(ready) == 500 or size > 1_000_000:
            yield "; ".join(ready)
            ready, size = [], 0
    if ready:
        yield "; ".join(ready)


class Connection:
    """One space of a server, to be used like a sqlite3 connection."""

    def __init__(self, server: "Server", raw, space: int):
        self.server, self.raw, self.space, self.writing = server, raw, int(space), False

    def begin(self) -> None:
        if not self.writing:
            self.writing = True
            self.server.lock(self.raw, self.space)

    def _statement(self, sql: str) -> Statement:
        st = self.server.translate(sql)
        if st.writes:
            self.begin()
        return st._replace(text=st.text.replace(SPACE, str(self.space)))

    def _values(self, args):
        clean = self.server.clean
        return {k: clean(v) for k, v in args.items()} if isinstance(args, dict) else tuple(clean(v) for v in args)

    def execute(self, sql: str, args=()) -> Rows:
        st, cur = self._statement(sql), self.raw.cursor()
        cur.execute(st.text + (self.server.RETURNING if st.numbered else ""), self._values(args))
        rows = Rows()
        if cur.description:
            names = [d[0] for d in cur.description]
            rows.extend({n: _plain(v) for n, v in zip(names, row)} for row in cur.fetchall())
        rows.rowcount = cur.rowcount
        if st.numbered:
            rows.lastrowid = rows[0]["id"] if rows else getattr(cur, "lastrowid", None)
        return rows

    def executemany(self, sql: str, many) -> None:
        """All of them, many to a message: one at a time, each would wait for the network."""
        st, cur = self._statement(sql), self.raw.cursor()
        for message in _bundled(cur.mogrify(st.text, self._values(args)) for args in many):
            cur.execute(message)
            while cur.nextset():
                pass


class Server(Store):
    QUOTE = '"'
    RETURNING = ""
    TYPES: Dict[str, str] = {}
    ID = TABLE_END = HERE = INDEXES = SETUP = ""
    COUNTED: List[str] = []  # what else a table needs whose id is given out by the database

    def __init__(self, url: str):
        super().__init__()
        try:
            at = urlsplit(url)
            port = at.port
        except ValueError:  # its message can hold a piece of the password
            raise Error("DATABASE_URL cannot be read. Write special characters in the password as %XX.") from None
        self.options = dict(parse_qsl(at.query))
        host, name = self.options.pop("host", at.hostname), unquote(at.path.strip("/"))
        if not host or not name:
            raise Error("DATABASE_URL needs a host and the name of a database: postgresql://user:password@host:5432/name")
        self.where = {"host": host, "port": port or self.PORT, "user": unquote(at.username or ""), "password": unquote(at.password or "")}
        self.name, self.home = name, f"{host}:{port or self.PORT}/{name}"
        self.names = {c for columns in stores.tables().values() for c in columns}
        self.translate = lru_cache(maxsize=4096)(self._translate)
        self.ready, self.setup = False, threading.Lock()
        self.slots: queue.LifoQueue = queue.LifoQueue()  # (connection, when it came back), or None for one that is not open yet
        for _ in range(POOL):
            self.slots.put(None)

    # ---- connections ----
    def dial(self):
        raise NotImplementedError

    def lock(self, raw, space: int) -> None:
        """Begin a transaction, and wait until nobody else writes in this space. shortcut: also for statements that would not get in each other's way,
        as in SQLite; when many people write at once, leave single statements out."""
        raise NotImplementedError

    def begin(self, con: Connection) -> None:
        con.begin()

    def _alive(self, slot):
        """The connection in this slot, or a new one when it was closed at the other end."""
        if slot:
            raw, since = slot
            if time.monotonic() - since < TRUST:
                return raw
            try:
                raw.cursor().execute("SELECT 1")
                return raw
            except self.failures:
                self._hang_up(raw)
        return self.dial()

    def _hang_up(self, raw) -> None:
        try:
            raw.close()
        except self.failures:  # PyMySQL minds when it is closed already
            pass

    @contextmanager
    def session(self, space: int):
        if not self.ready:
            with self.setup:
                if not self.ready:
                    self.make_tables()
                    self.ready = True
        try:
            slot = self.slots.get(timeout=WAIT)
        except queue.Empty:
            raise Error("The database is busy: every connection is in use.") from None
        raw = None
        try:
            raw = self._alive(slot)
            con = Connection(self, raw, space)
            yield con
            if con.writing:
                raw.commit()
        except BaseException:
            if raw:
                try:
                    raw.rollback()
                except self.failures:  # the connection itself is gone
                    self._hang_up(raw)
                    raw = None
            raise
        finally:
            self.slots.put((raw, time.monotonic()) if raw else None)

    # ---- statements ----
    def clean(self, value):
        return int(value) if isinstance(value, bool) else value

    def _translate(self, sql: str) -> Statement:
        s = _Words(limit(sql))
        words = self.dialect(s)
        for i, w in enumerate(words):
            if w == "?":
                words[i] = "%s"
            elif w.startswith(":") and len(w) > 1:
                words[i] = f"%({w[1:]})s"
            elif w in self.names and s.upper[i + 1] != "(":  # `key` and `rank` mean something else to MySQL
                words[i] = f"{self.QUOTE}{w}{self.QUOTE}"
            else:
                words[i] = w.replace("%", "%%")
        insert = s.upper[0] == "INSERT"
        return Statement(s.join(words), insert or s.upper[0] in ("UPDATE", "DELETE"), insert and schema()[s.text[2].lower()].numbered)

    def dialect(self, s: _Words) -> List[str]:
        return list(s.text)

    # ---- tables ----
    def kind(self, table: str, column: Dict[str, Any]) -> str:
        return self.TYPES[column["type"]]

    def column(self, table: str, c: Dict[str, Any]) -> str:
        if c["name"] == "id" and schema()[table].numbered:
            return f"id {self.ID}"
        default = "" if c["dflt_value"] is None else f" DEFAULT ({c['dflt_value']})"
        return f"{self.QUOTE}{c['name']}{self.QUOTE} {self.kind(table, c)}{' NOT NULL' if c['notnull'] or c['pk'] else ''}{default}"

    def index(self, table: str, ix: Index) -> str:
        raise NotImplementedError

    def count_from(self, cur, table: str, n: int) -> None:
        """The next id this table gives out."""
        raise NotImplementedError

    def make_tables(self) -> None:
        """Whatever is missing. A database where somebody else has tables by our names is left alone."""
        raw = self.dial()
        try:
            cur = raw.cursor()
            cur.execute(self.SETUP)  # two copies of the app that start together take turns: this lasts until the connection closes
            cur.execute(f"SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = {self.HERE}")
            have: Dict[str, set] = {}
            for table, column in cur.fetchall():
                have.setdefault(table, set()).add(column)
            foreign = sorted(set(have) & set(schema())) if MARK not in have else []
            if foreign:
                raise Error(f"The database {self.home} has tables of another program by names this app uses ({', '.join(foreign[:5])}). Give this app a database of its own.")
            cur.execute(self.INDEXES)
            indexed = {r[0] for r in cur.fetchall()}
            if MARK not in have:
                self.create(cur, MARK, ["space BIGINT NOT NULL PRIMARY KEY"])
            for name, table in schema().items():
                if name not in have:
                    keys = ", ".join(f"{self.QUOTE}{c['name']}{self.QUOTE}" for c in sorted(table.columns, key=lambda c: c["pk"]) if c["pk"])
                    self.create(cur, name, ["space BIGINT NOT NULL", *(self.column(name, c) for c in table.columns), f"PRIMARY KEY (space, {keys})", *(self.COUNTED if table.numbered else [])])
                for c in table.columns if name in have else []:
                    if c["name"] not in have[name]:
                        cur.execute(f"ALTER TABLE {name} ADD COLUMN {self.column(name, c)}")
                for ix in table.indexes:
                    if ix.name not in indexed:
                        cur.execute(self.index(name, ix))
            raw.commit()
        finally:
            raw.close()

    def create(self, cur, name: str, lines: List[str]) -> None:
        cur.execute(f"CREATE TABLE {name} ({', '.join(lines)}){self.TABLE_END}")


class Postgres(Server):
    PORT = 5432
    RETURNING = " RETURNING id"
    TYPES = {"INTEGER": "BIGINT", "REAL": "DOUBLE PRECISION", "TEXT": 'TEXT COLLATE "C"', "BLOB": "BYTEA"}  # "C" sorts like SQLite
    ID = "BIGINT GENERATED BY DEFAULT AS IDENTITY"
    HERE = "current_schema()"
    INDEXES = "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()"
    SETUP = f"BEGIN; SELECT pg_advisory_xact_lock({LOCK}, -1)"
    LONG = {"topic", "key"}  # somebody may paste a page there, and an index entry takes 2704 bytes: it gets the start of it

    def __init__(self, url: str):
        import psycopg
        super().__init__(url)
        self.driver, self.failures, self.duplicates = psycopg, psycopg.Error, psycopg.IntegrityError

    def dial(self):
        # nothing stays behind on a connection, no prepared statement and no setting: poolers such as Supabase's hand it to somebody else
        return self.driver.connect(**{"connect_timeout": 10, "tcp_user_timeout": 20_000, "application_name": "prepdeck", **self.options}, **{k: v for k, v in self.where.items() if v}, dbname=self.name,
                                   autocommit=True, prepare_threshold=None, cursor_factory=self.driver.ClientCursor)

    def lock(self, raw, space: int) -> None:
        raw.cursor().execute(f"BEGIN ISOLATION LEVEL READ COMMITTED; SET LOCAL lock_timeout = '{WAIT}s'; SELECT pg_advisory_xact_lock({LOCK}, {space})")

    def clean(self, value):
        return value.replace("\0", "") if isinstance(value, str) else super().clean(value)  # its text cannot hold a NUL

    def dialect(self, s: _Words) -> List[str]:
        return ["strpos" if w == "instr" else w for w in s.text]

    def create(self, cur, name: str, lines: List[str]) -> None:
        super().create(cur, name, lines)
        cur.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")  # Supabase serves every table to the web unless this is on. Our own user made the table and is let through

    def count_from(self, cur, table: str, n: int) -> None:
        cur.execute(f"ALTER TABLE {table} ALTER COLUMN id RESTART WITH {n}")

    def index(self, table: str, ix: Index) -> str:
        columns = ", ".join(f'lower("{c}")' if nocase else f'left("{c}", 255)' if c in self.LONG and not ix.unique else f'"{c}"' for c, nocase in ix.columns)
        return f"CREATE {'UNIQUE ' if ix.unique else ''}INDEX {ix.name} ON {table} (space, {columns}){f' WHERE {ix.where}' if ix.where else ''}"


class MySQL(Server):
    PORT = 3306
    QUOTE = "`"
    TYPES = {"INTEGER": "BIGINT", "REAL": "DOUBLE", "TEXT": "LONGTEXT", "BLOB": "LONGBLOB"}
    LENGTH = {"url": 700, "key": 700, "kind": 64}  # characters of a text that is looked up by, others 255: an index takes 3072 bytes
    ID, COUNTED = "BIGINT NOT NULL AUTO_INCREMENT", ["KEY (id)"]  # it counts up only a column that leads an index
    TABLE_END = " ENGINE=InnoDB"
    HERE = "DATABASE()"
    INDEXES = "SELECT DISTINCT index_name FROM information_schema.statistics WHERE table_schema = DATABASE()"
    SETUP = "SELECT GET_LOCK(LEFT(CONCAT('prepdeck ', DATABASE()), 64), 86400)"

    def __init__(self, url: str):
        import pymysql
        super().__init__(url)
        self.driver, self.failures, self.duplicates = pymysql, pymysql.MySQLError, pymysql.IntegrityError
        mode, ca = self.options.pop("ssl-mode", "").upper(), self.options.pop("ssl-ca", None)
        if self.options or mode not in ("", "REQUIRED", "VERIFY_CA", "VERIFY_IDENTITY"):
            raise Error("DATABASE_URL: a MySQL address takes ssl-mode (REQUIRED, VERIFY_CA or VERIFY_IDENTITY) and ssl-ca, nothing else.")
        self.tls = ssl.create_default_context(cafile=ca) if mode or ca else None  # without either: encrypted when the server offers it
        if self.tls and mode != "VERIFY_IDENTITY":
            self.tls.check_hostname = False
            if mode == "REQUIRED" and not ca:
                self.tls.verify_mode = ssl.CERT_NONE

    def dial(self):
        flags = self.driver.constants.CLIENT
        raw = self.driver.connect(**self.where, database=self.name, charset="utf8mb4", autocommit=True, connect_timeout=10, read_timeout=60, write_timeout=60, ssl=self.tls,
                                  client_flag=flags.FOUND_ROWS | flags.MULTI_STATEMENTS)  # an UPDATE that changes nothing still found its row; executemany
        exact = "utf8mb4_nopad_bin" if "MariaDB" in raw.get_server_info() else "utf8mb4_0900_bin"  # 'a', 'A' and 'a ' are three texts
        cur = raw.cursor()
        cur.execute(f"SET NAMES utf8mb4 COLLATE {exact}; SET SESSION sql_mode = 'STRICT_TRANS_TABLES,PIPES_AS_CONCAT,NO_ENGINE_SUBSTITUTION', innodb_lock_wait_timeout = {WAIT}; "
                    "SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
        while cur.nextset():
            pass
        self.TABLE_END = f"{type(self).TABLE_END} DEFAULT CHARSET=utf8mb4 COLLATE={exact}"
        return raw

    def lock(self, raw, space: int) -> None:
        raw.begin()
        raw.cursor().execute(f"INSERT INTO {MARK} (space) VALUES ({space}) ON DUPLICATE KEY UPDATE space = VALUES(space)")  # holds the row until the end

    def dialect(self, s: _Words) -> List[str]:
        words, on = list(s.text), s.find("ON", "CONFLICT")
        if on < 0:
            return words
        end = s.find("SET") if s.find("DO", "UPDATE", "SET") > 0 else len(words)
        words[on:end + 1] = [f"ON DUPLICATE KEY UPDATE{'' if end < len(words) else f' space = {words[2]}.space'}"] + [""] * (min(end, len(words) - 1) - on)
        for i in range(end + 1, len(words)):
            if s.upper[i] == "EXCLUDED":
                words[i:i + 3] = ["VALUES(", "", f"`{words[i + 2]}`)"]
        return words

    def kind(self, table: str, column: Dict[str, Any]) -> str:
        unique = {c for ix in schema()[table].indexes if ix.unique for c, nocase in ix.columns if not nocase}
        if column["type"] == "TEXT" and (column["pk"] or column["name"] in unique):
            return f"VARCHAR({self.LENGTH.get(column['name'], 255)})"
        return super().kind(table, column)

    def count_from(self, cur, table: str, n: int) -> None:
        cur.execute(f"ALTER TABLE {table} AUTO_INCREMENT = {n}")

    def index(self, table: str, ix: Index) -> str:
        """It has no index on lower(name) or on some of the rows: a column worked out from the name does both, as many NULLs are allowed."""
        kinds = {c["name"]: self.kind(table, c) for c in schema()[table].columns}
        extra = "".join(f"ADD COLUMN {c}_key VARCHAR(255) AS (NULLIF(LOWER(`{c}`), '')), " for c, nocase in ix.columns if nocase)
        columns = ", ".join(f"{c}_key" if nocase else f"`{c}`(191)" if kinds[c] == "LONGTEXT" else f"`{c}`" for c, nocase in ix.columns)
        return f"ALTER TABLE {table} {extra}ADD {'UNIQUE ' if ix.unique else ''}INDEX {ix.name} (space, {columns})"


KINDS = {"postgres": Postgres, "postgresql": Postgres, "mysql": MySQL, "mariadb": MySQL}


def open_server(url: str) -> Server:
    kind = KINDS.get(url.partition("://")[0].partition("+")[0].lower())
    if not kind:
        raise Error("DATABASE_URL has to start with postgresql:// or mysql://")
    try:
        return kind(url)
    except ImportError as err:
        raise Error(f"DATABASE_URL needs a package that is not installed ({err}). Run: pip install -r requirements.txt") from err
