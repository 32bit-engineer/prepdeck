"""Reset progress. Rank, XP, streaks, quests and badges are all derived from this data, so clearing it resets them too."""

from typing import Dict, List, Tuple

from api import db, jobs

def _undo_tasks(kind: str) -> List[str]:
    """The plan ticks off tasks from what you did. When that work is erased the ticks, the revision tasks it spawned and the sprint reviews of it go too."""
    return [
        f"DELETE FROM plan_tasks WHERE kind = '{kind}' AND status = 'todo' AND title LIKE 'Revise - %'",
        f"UPDATE plan_tasks SET status = 'todo', done_day = '', ref = '' WHERE kind = '{kind}' AND status != 'todo'",
        "DELETE FROM sprint_reviews",
    ]


# key -> (label, what it removes, SQL that counts it, SQL statements that delete it)
GROUPS: Dict[str, Tuple[str, str, str, List[str]]] = {
    "interviews": (
        "Interviews, practice and History",
        "every problem in History with its attempts, chats, submitted code and scores, and the plan ticks, list entries and saved problems that point to them",
        "SELECT COUNT(*) FROM problems",
        ["DELETE FROM messages", "DELETE FROM submissions", "DELETE FROM attempt_events", "DELETE FROM attempts", "DELETE FROM interviews", "DELETE FROM problems",
         "DELETE FROM list_items WHERE ref LIKE 'problem:%'", "DELETE FROM saved WHERE kind = 'problem'"] + _undo_tasks("practice"),
    ),
    "memory": (
        "What the interviewer remembers",
        "the mistakes taken from your graded interviews that the interviewer is told about next time. Your History and scores stay",
        "SELECT COUNT(*) FROM memories",
        ["DELETE FROM memories"],
    ),
    "learn": (
        "Learn: topics read",
        "your read marks, and the plan ticks for them",
        "SELECT COUNT(DISTINCT key) FROM activity WHERE kind = 'read'",
        ["DELETE FROM activity WHERE kind = 'read'"] + _undo_tasks("read"),
    ),
    "quiz": (
        "Quiz: answers and scores",
        "answers, daily quiz and survival records, and the plan ticks for them",
        "SELECT COUNT(*) FROM activity WHERE kind IN ('answer', 'quiz', 'survival')",
        ["DELETE FROM activity WHERE kind IN ('answer', 'quiz', 'survival')", "DELETE FROM settings WHERE key = 'quiz_round'"] + _undo_tasks("quiz"),
    ),
    "plan": ("Study plan", "your plan, its tasks and sprint reviews", "SELECT COUNT(*) FROM plan_tasks", ["DELETE FROM plan_tasks", "DELETE FROM sprint_reviews", "DELETE FROM plans", "DELETE FROM settings WHERE key = 'plan.moved'"]),
}


def counts() -> Dict[str, int]:
    return {k: next(iter(db.query(sql)[0].values())) for k, (_, _, sql, _) in GROUPS.items()}


def reset(keys) -> List[str]:
    """Delete the chosen groups in one transaction. Returns the labels that were cleared."""
    chosen = [k for k in keys if k in GROUPS]
    with db.connect() as con:
        for k in chosen:
            for sql in GROUPS[k][3]:
                con.execute(sql)
    if "interviews" in chosen:
        jobs.forget()
    return [GROUPS[k][0] for k in chosen]
