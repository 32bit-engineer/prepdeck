import pytest

from api import llm, quota, users
from utils.errors import APIError


@pytest.fixture(autouse=True)
def shared_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "shared.db"))
    for name in ("DAILY_MODEL_CALLS_PER_USER", "DAILY_MODEL_CALLS_TOTAL"):
        monkeypatch.delenv(name, raising=False)


def as_user(uid):
    return users.current.set(uid)


def test_no_limits_by_default():
    for _ in range(50):
        quota.charge()


def test_one_user_is_stopped_at_their_daily_limit_and_others_are_not(monkeypatch):
    monkeypatch.setenv("DAILY_MODEL_CALLS_PER_USER", "3")
    t = as_user(1)
    for _ in range(3):
        quota.charge()
    with pytest.raises(APIError, match="3 model requests"):
        quota.charge()
    users.current.reset(t)
    t = as_user(2)
    quota.charge()  # someone else still has their own allowance
    users.current.reset(t)


def test_the_whole_site_has_a_limit_too(monkeypatch):
    monkeypatch.setenv("DAILY_MODEL_CALLS_TOTAL", "4")
    for uid in (1, 2, 3, 4):
        t = as_user(uid)
        quota.charge()
        users.current.reset(t)
    t = as_user(5)
    with pytest.raises(APIError, match="site has reached"):
        quota.charge()
    users.current.reset(t)


def test_a_refused_call_is_not_counted(monkeypatch):
    monkeypatch.setenv("DAILY_MODEL_CALLS_PER_USER", "1")
    t = as_user(1)
    quota.charge()
    for _ in range(3):
        with pytest.raises(APIError):
            quota.charge()
    users.current.reset(t)
    monkeypatch.setenv("DAILY_MODEL_CALLS_PER_USER", "2")
    t = as_user(1)
    quota.charge()  # only the one real call was counted, so one more fits under 2
    users.current.reset(t)


def test_old_days_are_cleaned_up(monkeypatch):
    from api import db

    monkeypatch.setenv("DAILY_MODEL_CALLS_TOTAL", "100")
    with db.connect(shared=True) as con:
        con.execute("INSERT INTO llm_usage VALUES ('2000-01-01', 1, 5)")
    quota.charge()
    with db.connect(shared=True) as con:
        assert con.execute("SELECT COUNT(*) FROM llm_usage WHERE day = '2000-01-01'").fetchone()[0] == 0


def test_a_model_call_over_the_limit_never_reaches_the_model(monkeypatch):
    monkeypatch.setenv("DAILY_MODEL_CALLS_PER_USER", "1")
    reached = []
    t = as_user(7)

    def make():
        reached.append(1)
        yield "hello"

    assert "".join(llm.bounded(make)) == "hello"
    with pytest.raises(APIError, match="model requests"):
        list(llm.bounded(make))
    users.current.reset(t)
    assert reached == [1]
