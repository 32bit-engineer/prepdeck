import datetime as dt
import time

import pytest

from api import db, game, plan


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("BANK_DB", str(tmp_path / "no-bank.db"))


def solve(difficulty="Easy", verdict="Accepted 9/9"):
    a = db.add_attempt(db.add_problem("coding", "Arrays", difficulty, "## P", "", "m"), "m")
    db.add_submission(a, "code", verdict)
    return a


def unlocked():
    return {b["name"] for b in game.state()["badges"] if b["have"] >= b["need"]}


def test_a_new_user_starts_at_zero():
    s = game.state()
    assert (s["xp"], s["level"], s["streak"]) == (0, 1, 0) and not unlocked()


def test_resubmitting_the_same_problem_earns_nothing_more():
    a = solve()
    assert plan.xp() == 40
    db.add_submission(a, "code", "Accepted 9/9")
    assert plan.xp() == 40


def test_solving_it_again_on_another_day_earns_again():
    a = solve()
    db.execute("UPDATE submissions SET created_at = created_at - ?", 3 * 86400)
    db.add_submission(a, "code", "Accepted 9/9")
    assert plan.xp() == 80


def test_a_failed_submission_earns_nothing():
    solve(verdict="Wrong answer 3/9")
    assert plan.xp() == 0


def test_all_three_quests_in_a_day_pay_the_bonus():
    solve()
    plan.log("read", "solid/open-closed")
    for _ in range(9):
        plan.log("answer", "q", 1)
    before = plan.xp()
    assert [q["have"] for q in game.state()["quests"]] == [1, 1, 9]
    plan.log("answer", "q", 1)
    assert plan.xp() == before + 10 + plan.QUEST_BONUS
    assert "Perfect day" in unlocked()


def test_quests_reset_the_next_day():
    solve()
    assert [q["have"] for q in game.state(dt.date.today() + dt.timedelta(1))["quests"]] == [0, 0, 0]


def test_badges_unlock_from_what_was_done():
    solve("Hard")
    assert unlocked() == {"First solve", "No fear"}


def test_longest_streak_survives_a_later_gap():
    assert game.longest_streak(["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-10"]) == 3
