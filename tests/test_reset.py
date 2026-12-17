import time

from api import db, plan, reset


def seed():
    pid = db.execute("INSERT INTO problems (created_at, type, topic, difficulty, title, statement, model) VALUES (?,?,?,?,?,?,?)", time.time(), "coding", "Arrays", "Easy", "T", "S", "m")
    aid = db.execute("INSERT INTO attempts (problem_id, started_at, model, score) VALUES (?,?,?,?)", pid, time.time(), "m", 4)
    db.execute("INSERT INTO submissions (attempt_id, created_at, code, verdict) VALUES (?,?,?,?)", aid, time.time(), "c", "Accepted")
    db.execute("INSERT INTO messages (attempt_id, role, content) VALUES (?,?,?)", aid, "user", "hi")
    plan.log("read", "topic-a")
    plan.log("answer", "q1", 1)


def test_reset_only_clears_what_was_picked(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    seed()
    before = reset.counts()
    assert before["interviews"] == 1 and before["learn"] == 1 and before["quiz"] == 1

    assert reset.reset(["learn"]) == ["Learn: topics read"]
    after = reset.counts()
    assert after["learn"] == 0 and after["quiz"] == 1 and after["interviews"] == 1


def test_reset_interviews_removes_children_and_keeps_problems(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    seed()
    reset.reset(["interviews", "quiz", "nonsense"])
    assert db.query("SELECT COUNT(*) AS n FROM submissions")[0]["n"] == 0
    assert db.query("SELECT COUNT(*) AS n FROM messages")[0]["n"] == 0
    assert db.query("SELECT COUNT(*) AS n FROM problems")[0]["n"] == 1
    assert reset.counts()["quiz"] == 0
