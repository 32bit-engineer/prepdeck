import pytest

from api import auth, db, memory, reset, users
from ui.coding import session_rules

DEBRIEF = """1. Verdict: Lean No Hire, the invariant was never stated.
2. Scores (1-5)
| Skill | Score |
| --- | --- |
| Problem solving | 2 |

3. Every mistake:
1. Moved the left pointer past the right one when the window was empty. It breaks on `[]`.
2. Said the cost was O(n) but the inner loop makes it O(n^2).
- Did not ask what happens with duplicates.

4. Scope and complexity: nothing extra.
5. What was solid: the first loop.
6. Hints needed: one.
OVERALL: 2/5"""


def graded(type_="coding", topic="Sliding Window", feedback=DEBRIEF):
    pid = db.add_problem(type_, topic, "Medium", "## P\nbody", "", "m")
    aid = db.add_attempt(pid, "m")
    db.finish_attempt(aid, feedback, 2.0)
    return aid


def test_the_mistakes_are_read_from_the_debrief_and_no_further():
    found = memory.mistakes(DEBRIEF)
    assert len(found) == 3 and found[0].startswith("Moved the left pointer") and "Scope" not in " ".join(found) and "invariant" not in " ".join(found)
    assert memory.mistakes("no list here") == [] and memory.mistakes("") == []


def test_remember_then_recall_the_same_topic_first():
    memory.remember(graded(topic="Sliding Window"))
    memory.remember(graded(topic="Arrays", feedback="3. Every mistake:\n1. Forgot to sort first.\n4. Scope: none"))
    mine = memory.recall("coding", "Sliding Window")
    assert mine[0].startswith("Moved the left pointer") and "Forgot to sort first." in mine
    assert memory.recall("lld", "Parking") == []  # another kind of interview


def test_the_same_debrief_is_not_kept_twice():
    a = graded()
    memory.remember(a)
    memory.remember(a)
    assert db.query("SELECT COUNT(*) AS n FROM memories")[0]["n"] == 3


def test_off_means_nothing_is_kept_and_nothing_is_told(monkeypatch):
    memory.remember(graded())
    db.set_setting("memory.on", "0")
    assert memory.recall("coding", "Sliding Window") == [] and memory.note("coding", "Sliding Window", False) == ""
    assert memory.remember(graded()) == 0


def test_build_with_ai_and_custom_interviews_are_not_remembered():
    assert memory.remember(graded(type_="ade")) == 0 and memory.remember(graded(type_="custom")) == 0


def test_reset_deletes_it():
    memory.remember(graded())
    assert reset.counts()["memory"] == 3
    reset.reset(["memory"])
    assert memory.recall("coding", "Sliding Window") == [] and reset.counts()["memory"] == 0
    assert db.query("SELECT COUNT(*) AS n FROM attempts")[0]["n"] == 1  # History and scores stay


def test_the_note_is_background_for_an_interview_and_gentle_steering_in_practice():
    memory.remember(graded())
    talk, practice = memory.note("coding", "Sliding Window", False), memory.note("coding", "Sliding Window", True)
    assert "not evidence" in talk and "never say you remember" in talk and "Moved the left pointer" in talk
    assert "steer them gently" in practice


def test_one_person_never_hears_anothers_mistakes(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.setattr(db, "DATA", tmp_path)
    db.execute("INSERT INTO users (email, pw_hash, verified, created) VALUES ('a@b.co', 'x', 1, 0)", shared=True)
    auth.start_space(1)
    auth.start_space(2)
    for uid, expected in ((1, 3), (2, 0)):
        token = users.current.set(uid)
        try:
            if uid == 1:
                memory.remember(graded())
            assert len(memory.recall("coding", "Sliding Window")) == min(expected, memory.MAX_SHOWN)
        finally:
            users.current.reset(token)


class FakeLLM:
    def init_bot(self, description, kind):
        return [{"role": "system", "content": f"You are the {kind} interviewer.\n\nPROBLEM:\n{description}"}]


def test_the_session_prompt_carries_the_memory_but_the_limited_assistant_never_does():
    memory.remember(graded())
    ctx = {"type": "coding", "topic": "Sliding Window", "mode": "interview"}
    assert "Moved the left pointer" in session_rules(ctx, "p", FakeLLM(), "java", False)[0]["content"]
    assert "Moved the left pointer" not in session_rules(ctx, "p", FakeLLM(), "java", True)[0]["content"]
