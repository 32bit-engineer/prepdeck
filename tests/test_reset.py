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


def test_reset_interviews_empties_history_and_what_points_to_it(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    seed()
    pid = db.query("SELECT id FROM problems")[0]["id"]
    db.execute("INSERT INTO lists (name, created) VALUES ('mine', 0)")
    db.execute("INSERT INTO list_items (list_id, ref, added) VALUES (1, ?, 0)", f"problem:{pid}")
    db.execute("INSERT INTO list_items (list_id, ref, added) VALUES (1, 'bank:two-sum', 0)")
    db.execute("INSERT INTO saved (kind, key, title, created) VALUES ('problem', ?, 'T', 0)", str(pid))
    db.execute("INSERT INTO saved (kind, key, title, created) VALUES ('topic', 'solid/x', 'X', 0)")
    for kind, status, title in (("practice", "done", "Solve"), ("practice", "todo", "Revise - Solve"), ("read", "done", "Read")):
        db.execute("INSERT INTO plan_tasks (pos, day, created, kind, title, minutes, data, status, done_day, ref) VALUES (1, '2026-01-01', 0, ?, ?, 10, '{}', ?, '2026-01-02', 'attempt:1')", kind, title, status)
    db.execute("INSERT INTO sprint_reviews (n, created, finished, data) VALUES (1, 0, 1, '{}')")

    reset.reset(["interviews", "quiz", "nonsense"])

    n = lambda sql: db.query(sql)[0]["n"]
    assert n("SELECT COUNT(*) AS n FROM submissions") == n("SELECT COUNT(*) AS n FROM messages") == 0
    assert n("SELECT COUNT(*) AS n FROM problems") == 0 and db.list_problems() == []
    assert [r["ref"] for r in db.query("SELECT ref FROM list_items")] == ["bank:two-sum"]
    assert [r["kind"] for r in db.query("SELECT kind FROM saved")] == ["topic"]
    tasks = {t["title"]: t for t in plan.tasks()}
    assert tasks["Solve"]["status"] == "todo" and tasks["Solve"]["ref"] == "" and "Revise - Solve" not in tasks
    assert tasks["Read"]["status"] == "done"  # learn was not picked
    assert n("SELECT COUNT(*) AS n FROM sprint_reviews") == 0
    assert reset.counts()["quiz"] == 0
