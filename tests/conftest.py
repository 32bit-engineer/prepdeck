import os
from contextlib import contextmanager

import pytest

os.environ.setdefault("ALLOW_CODE_RUN", "1")  # Linux without the sandbox service (CI): the tests run their own code

os.environ.setdefault("SELF_HOST", "true")  # tests use .env-style keys; test_keys.py turns it off

# The tests use SQLite files. TEST_DATABASE_URL runs them on a server instead, on an empty database that they may wipe; {worker} in it is the name of
# the pytest-xdist worker (gw0, gw1, ...): TEST_DATABASE_URL='postgresql://app:app@localhost/prepdeck_{worker}' python -m pytest tests -n 6 ...
SERVER = os.getenv("TEST_DATABASE_URL", "").replace("{worker}", os.getenv("PYTEST_XDIST_WORKER", "main"))
os.environ["DATABASE_URL"] = SERVER


def pytest_collection_modifyitems(items):
    for item in items if SERVER else []:
        if item.get_closest_marker("sqlite"):
            item.add_marker(pytest.mark.skip(reason="about the SQLite files"))


class Portable:
    """A SQLite connection that refuses what a server would: SQL that only works in SQLite must not get past the tests."""

    def __init__(self, con):
        self.con = con

    def __getattr__(self, name):
        return getattr(self.con, name)

    def execute(self, sql, *args):
        from api import servers
        if sql != "BEGIN IMMEDIATE":
            servers.limit(sql)
        return self.con.execute(sql, *args)

    def executemany(self, sql, *args):
        from api import servers
        servers.limit(sql)
        return self.con.executemany(sql, *args)


@pytest.fixture(autouse=True)
def no_plan(monkeypatch):
    """No warmup asks a model for its plan in the background: a test would see one call more or less by chance. test_warmup.py does it itself."""
    from api import warmup
    monkeypatch.setattr(warmup, "begin", lambda ctx, router: None)


@pytest.fixture(autouse=True)
def mail_at_once(monkeypatch):
    """Emails are sent after the answer (mailer.later): a test reads them right after it."""
    from api import mailer
    monkeypatch.setattr(mailer, "later", lambda fn, *args: fn(*args))


@pytest.fixture(autouse=True)
def database(request, monkeypatch, tmp_path):
    from api import db, servers, stores
    monkeypatch.setattr(db, "DATA", tmp_path / "data")  # never the real files
    monkeypatch.setenv("DATABASE_URL", SERVER)  # before every test: one that loads .env must not lead the next ones to the real database
    monkeypatch.delenv("DB_MIGRATE", raising=False)
    if SERVER:
        with db.server().connect(0) as con:
            cur = con.raw.cursor()
            for table in stores.tables():
                cur.execute(f"DELETE FROM {table}")
                if servers.schema()[table].numbered:
                    db.server().count_from(cur, table, 1)
    elif not request.node.get_closest_marker("sqlite"):
        opened = stores.Files.session

        @contextmanager
        def session(self, path):
            with opened(self, path) as con:
                yield Portable(con)
        monkeypatch.setattr(stores.Files, "session", session)
