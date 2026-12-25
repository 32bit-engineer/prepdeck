"""Copies the SQLite files in data/ to the database in DATABASE_URL, once. Off unless DB_MIGRATE=1 is set.

    python -m api.migrate        # stop the app first: what it writes to the files after the copy stays behind

With the switch on the app also does this by itself when it starts, before anything else uses the database. It is all or nothing, every table is
counted afterwards, and the files are only read: without DATABASE_URL the app is back on them."""

import json
import os
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path
from typing import Dict

from api import auth, db, stores

DONE = "db.migrated"  # the setting that says so, in the new database
# What the app leaves in an empty database when it is only started: its secret, the admin of .env and the news. That is no reason to stop, the copy replaces it.
FROM_A_START = ("settings", "users", "refresh_tokens", "feed_items", "feed_seen", "feed_pages")


def wanted() -> bool:
    return os.getenv("DB_MIGRATE", "").strip().lower() in ("1", "true", "yes", "on")


def files() -> Dict[int, Path]:
    """{space: its file}, 0 for the shared one. Not the files of visitors without an account: those live for a day and stay where they are."""
    own = {int(p.stem): p for p in (db.DATA / "users").glob("*.db") if p.stem.isdigit()}
    return {space: p for space, p in {0: db.DATA / "interviews.db", **dict(sorted(own.items()))}.items() if p.exists()}


def _say(message: str) -> None:
    print(f"[migration] {message}", flush=True)


def _copy_of(path: Path, folder: str) -> Path:
    """The file as it is now, with the tables of this version of the app: it may come from an older one."""
    copy = Path(folder) / path.name
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as old, closing(sqlite3.connect(copy)) as new:
        old.backup(new)
        stores.create_tables(new)
        new.commit()
    return copy


def _untouched(con) -> bool:
    """False when this was done before. Stops when somebody has used the database already."""
    if done := con.execute("SELECT value FROM settings WHERE key = ?", (DONE,)).fetchone():
        _say(f"{db.home()} already has the data of {json.loads(done['value'])['from']}, nothing to do. You can switch DB_MIGRATE off.")
        return False
    cur, used = con.raw.cursor(), []
    for table in stores.tables().keys() - set(FROM_A_START):
        cur.execute(f"SELECT 1 FROM {table} LIMIT 1")  # in any space
        used += [table] if cur.fetchone() else []
    if used or con.execute("SELECT 1 FROM users WHERE email != ? LIMIT 1", (auth.admin_email(),)).fetchone():
        raise SystemExit(f"DB_MIGRATE is on, but {db.home()} already has data of its own ({', '.join(sorted(used)[:5]) or 'accounts'}). Nothing was copied. "
                         "Point DATABASE_URL at an empty database, or switch DB_MIGRATE off to use this one as it is.")
    return True


def run() -> None:
    if not wanted():
        return
    server = db.ready()
    if not server:
        raise SystemExit("DB_MIGRATE is on, but DATABASE_URL is not set: there is no database to copy to.")
    from api.servers import Connection

    sources, sent, at = files(), {}, ""
    if not sources:
        return _say(f"No SQLite data in {db.DATA}, nothing to copy.")
    try:
        with tempfile.TemporaryDirectory() as folder, closing(server.dial()) as turn, server.connect(0) as con:  # the turn ends after con has committed
            turn.cursor().execute(server.SETUP)  # held until the end: another copy of the app that starts now waits, and then finds the work done
            if not _untouched(con):
                return
            copies, last, cur = {}, {}, con.raw.cursor()
            for space, path in sources.items():
                at = str(path)
                copies[space] = _copy_of(path, folder)
                with closing(sqlite3.connect(copies[space])) as old:
                    for table, n in old.execute("SELECT name, seq FROM sqlite_sequence"):
                        last[table] = max(n, last.get(table, 0))
            for table in last.keys() & stores.tables().keys():  # an id is never given out twice, also not one whose row is gone. Before the copy, as MySQL commits here
                server.count_from(cur, table, last[table] + 1)
            con.begin()
            for table in FROM_A_START:
                cur.execute(f"DELETE FROM {table}")
            for space, copy in copies.items():
                to = Connection(server, con.raw, space)
                to.writing = True  # it is part of the transaction begun above
                with closing(sqlite3.connect(copy)) as old:
                    for table, columns in stores.tables().items():
                        if space and table in stores.SHARED_TABLES:  # never used there
                            continue
                        at, names = f"{table} of {sources[space]}", ", ".join(columns)
                        to.executemany(f"INSERT INTO {table} ({names}) VALUES ({', '.join('?' * len(columns))})", old.execute(f"SELECT {names} FROM {table}"))
                        if n := old.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]:
                            sent[table, space] = n
            arrived = {}
            for table in stores.tables():
                cur.execute(f"SELECT space, COUNT(*) FROM {table} GROUP BY space")
                arrived.update({(table, space): n for space, n in cur.fetchall()})
            at = ""
            if arrived != sent:
                raise db.Error(f"not every row arrived ({', '.join(sorted({t for (t, _), _ in arrived.items() ^ sent.items()}))})")
            con.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (DONE, json.dumps({"from": str(db.DATA), "at": time.time(), "rows": sum(sent.values())})))
    except (db.Error, sqlite3.Error) as err:
        raise SystemExit(f"DB_MIGRATE: the copy to {db.home()} failed{f' at {at}' if at else ''}: {err}. Nothing was copied, and the SQLite files are as they were.") from err
    accounts = len(sources) - (0 in sources)
    _say(f"Copied {sum(sent.values()):,} rows, the shared data and {accounts} account{'' if accounts == 1 else 's'}, from {db.DATA} to {db.home()}. The SQLite files are as they were.")


if __name__ == "__main__":
    from utils.config import Config

    Config()  # loads .env
    if wanted():
        run()
    else:
        print("The migration is switched off. Set DATABASE_URL and DB_MIGRATE=1, in .env or in front of this command, to copy the SQLite files to that database.")
