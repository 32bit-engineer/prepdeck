import random

import pytest

from api import db, stores


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))


def attempt(topic="Tries", score=None, type_="coding", difficulty="Medium"):
    pid = db.add_problem(type_, topic, difficulty, f"## {topic} problem\nbody", "", "m")
    aid = db.add_attempt(pid, "m")
    db.finish_attempt(aid, "fb", score)
    return pid, aid


def test_parse_score():
    assert db.parse_score("blah\nOVERALL: 3/5") == 3
    assert db.parse_score("**OVERALL:** 4.5 / 5") == 4.5
    assert db.parse_score("| Dim | Score |\n|---|---|\n| A | 2 |\n| B | 4/5 |") == 3
    assert db.parse_score("no score here") is None


def test_history_roundtrip():
    aid = db.add_attempt(db.add_problem("coding", "Tries", "Medium", "## Tries problem\nbody", "", "m"), "m")
    history = [{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}]
    db.save_messages(aid, history)
    db.save_messages(aid, history)  # idempotent
    db.add_submission(aid, "class Solution {}")
    assert db.query("SELECT role, content FROM messages") == [{"role": "user", "content": "hi"}]
    assert db.list_problems()[0]["title"] == "Tries problem"


def group(name):
    return next(s for s in db.topic_stats() if s["group"] == name)


def test_dsa_pattern_is_not_graded_before_10_problems():
    for _ in range(9):
        attempt(score=5)
    assert group("Tries")["mastery"] is None and group("Tries")["level"] == "Collecting"
    attempt(score=5)
    assert group("Tries")["mastery"] == 100 and group("Tries")["level"] == "Strong"


def test_retrying_one_problem_does_not_unlock_a_grade():
    pid, _ = attempt(score=5)
    for _ in range(15):
        db.finish_attempt(db.add_attempt(pid, "m"), "fb", 5)
    assert group("Tries")["solved"] == 1 and group("Tries")["mastery"] is None


def test_similar_lld_problems_are_graded_together():
    for topic in ["Parking Lot", "Cab Booking"]:
        attempt(topic, 3, "lld")
    assert group("Booking & inventory")["mastery"] is None
    attempt("Library Management", 3, "lld")
    assert group("Booking & inventory")["mastery"] == 50


def test_ungraded_attempts_do_not_count():
    attempt(score=None)
    assert group("Tries")["solved"] == 0


def test_every_pattern_is_listed_before_you_start():
    names = {s["group"] for s in db.topic_stats() if s["type"] == "coding"}
    assert names == set(db.topic_lists["coding"])


def test_every_lld_and_hld_topic_has_a_group():
    for t in ("lld", "system_design"):
        assert {x for g in db.topic_groups[t].values() for x in g} == set(db.topic_lists[t])


def test_skill_breakdown():
    pid = db.add_problem("coding", "Tries", "Easy", "## P", "", "m")
    db.finish_attempt(db.add_attempt(pid, "m"), "| Area | Score |\n|---|---:|\n| Optimality | 4 |\n| Edge cases | 2/5 |", 3)
    assert group("Tries")["skills"] == {"Optimality": 4, "Edge cases": 2}


@pytest.mark.sqlite
def test_old_database_gets_new_columns(tmp_path, monkeypatch):
    import sqlite3
    path = str(tmp_path / "old.db")
    con = sqlite3.connect(path)
    con.executescript(stores.SCHEMA.replace(stores.NEW_ID, stores.OLD_ID))
    con.execute("INSERT INTO saved (id, kind, key, title, created, page) VALUES (7, 'post', 'k', 'T', 1.5, x'00ff')")
    con.commit()
    con.close()
    monkeypatch.setenv("DB_PATH", path)
    assert "verdict" in [r["name"] for r in db.query("PRAGMA table_info(submissions)")]
    assert db.query("SELECT id, title, created, page FROM saved") == [{"id": 7, "title": "T", "created": 1.5, "page": b"\x00\xff"}]
    assert db.query("SELECT name FROM sqlite_master WHERE name = 'idx_messages_attempt'")
    db.execute("DELETE FROM saved")
    assert db.execute("INSERT INTO saved (kind, key, title, created) VALUES ('post', 'k2', 'U', 2)") == 8  # 7 is never given out again


@pytest.mark.sqlite
def test_no_table_gives_a_deleted_rows_number_to_the_next_one():
    for r in db.query("SELECT name, sql FROM sqlite_master WHERE type = 'table'"):
        assert "id INTEGER PRIMARY KEY" not in r["sql"].replace(stores.NEW_ID, ""), r["name"]


def test_resolve_fixed_picks_untouched():
    assert db.resolve("lld", "Hard", "Parking Lot", 1.0) == ("lld", "Hard", "Parking Lot", None)


def test_resolve_random_is_concrete():
    for seed in range(50):
        t, d, topic, pid = db.resolve("random", "random", "random", 0, random.Random(seed))
        assert t in db.RANDOM_TYPES and d in db.DIFFICULTIES and topic in db.topic_lists[t] and pid is None


def test_revision_probability():
    pid, _ = attempt(score=2)
    rng = random.Random(1)
    hits = sum(db.resolve("coding", "random", "random", 0.2, rng)[3] == pid for _ in range(2000))
    assert 300 < hits < 500
    assert db.resolve("coding", "Hard", "random", 1.0, rng)[3] is None  # no past Hard problem


def test_suggestions_count_down_then_name_the_weak_group():
    attempt("Parking Lot", 1, "lld")
    assert "2 more graded problems" in db.suggestions(db.topic_stats())[0]
    attempt("Cab Booking", 1, "lld")
    attempt("Library Management", 1, "lld")
    assert "Fix Booking & inventory" in db.suggestions(db.topic_stats())[0]


def test_title_skips_generic_heading():
    assert db.title_of("**Problem Statement:**\n\nCourse order for a DAG") == "Course order for a DAG"


def test_unfence():
    assert db.unfence("```markdown\n# Verdict\n```java\nx\n```\nOVERALL: 2/5\n```") == "# Verdict\n```java\nx\n```\nOVERALL: 2/5"
    assert db.unfence("# plain") == "# plain"


def test_history_pagination_sort_and_filters():
    for i in range(23):
        db.add_problem("coding", "Tries", "Easy", f"## Problem {i}", "", "m")
    graded, _ = attempt("Parking Lot", 4, "lld")
    rows, total, page = db.problems_page(0, "Newest first", "All")
    assert (len(rows), total, page) == (10, 24, 0) and rows[0]["id"] == graded
    rows, _, page = db.problems_page(99, "Newest first", "All")
    assert (len(rows), page) == (4, 2)  # out-of-range page is clamped to the last one
    assert [r["id"] for r in db.problems_page(0, "Newest first", "Graded")[0]] == [graded]
    assert db.problems_page(0, "Newest first", "Ungraded")[1] == 23
    assert db.problems_page(0, "Most attempts", "All")[0][0]["id"] == graded
    assert db.problems_page(0, "Oldest first", "All")[0][0]["title"] == "Problem 0"
    assert db.problems_page(0, "Newest first", "All", "lld")[1] == 1
    assert db.problems_page(0, "Newest first", "All", "All", "parking")[1] == 1


def test_resolve_draws_only_from_the_chosen_topics():
    import random
    rng = random.Random(1)
    picked = {db.resolve("coding", "Easy", ["Two Pointers", "Sliding Window"], 0, rng)[2] for _ in range(60)}
    assert picked == {"Two Pointers", "Sliding Window"}
    assert db.resolve("coding", "Easy", ["Sliding Window"], 1.0, rng)[2] == "Sliding Window"  # one named topic: always fresh
    assert db.resolve("coding", "Easy", ["random", "Sliding Window"], 0, rng)[2] == "Sliding Window"
    assert db.resolve("coding", "Easy", [], 0, rng)[2] in db.topic_lists["coding"]


def test_judge_note_reports_the_platform_verdicts(tmp_path, monkeypatch):
    pid = db.add_problem("coding", "Arrays", "Easy", "# Two Sum\nx", "", "m")
    aid = db.add_attempt(pid, "m")
    assert db.judge_note(aid, "code") == ""
    db.add_submission(aid, "A", "Wrong answer 3/5")
    db.add_submission(aid, "B", "Accepted 5/5")
    note = db.judge_note(aid, "B")
    assert "1. Wrong answer 3/5" in note and "2. Accepted 5/5" in note and "same as the last judged" in note and "NOT a compile error" in note
    assert "do not say otherwise" in note
    stale = db.judge_note(aid, "C")  # Accepted was for B: it must not vouch for what was typed since
    assert "edited after" in stale and "do not say otherwise" not in stale and "about the earlier code" in stale


def test_a_build_with_ai_interview_counts_as_one_grade():
    """Its rounds all carry the grade of the whole interview."""
    from api import game, plan
    from ui import dashboard, profile
    before = plan.xp()
    for n, rounds in enumerate((("Warmup", "Refund part of an order", "Review"), ("Warmup",)), 1):  # the second one ended in the warmup
        for topic in rounds:
            aid = db.add_attempt(db.add_problem("ade", topic, "Medium", f"## {topic}", "", "m"), "m")
            db.execute("UPDATE attempts SET interview_id = ? WHERE id = ?", n, aid)
            db.finish_attempt(aid, "fb", 5 - n)
    mine = [s for s in db.topic_stats() if s["type"] == "ade"]
    assert [(s["group"], s["solved"], sorted(p["topic"] for p in s["problems"])) for s in mine] == [("Build with AI", 2, ["Refund part of an order", "Warmup"])]
    assert plan.xp() == before + 200 and dashboard.grades()["ade"] == (3.5, 2) and game.counts([], {})["interviews"] == 2
    assert "2 graded" in profile._rounds() and "2 graded" in dashboard.ready_html()


def test_history_counts_the_attempts_it_shows():
    from ui import history
    pid, _ = attempt(score=3)
    db.add_attempt(pid, "m")  # opened and left alone
    left = db.add_problem("coding", "Heaps", "Easy", "## Only opened", "", "m")
    db.add_attempt(left, "m", "practice")
    page = history.load_table(0, "Newest first", "All", "All", "")[0]
    assert "1 attempt<" in page and "2 attempts" not in page and "opened, nothing done yet" in page
