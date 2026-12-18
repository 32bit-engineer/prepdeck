"""Reset progress. Rank, XP, streaks, quests and badges are all derived from this data, so clearing it resets them too."""

from typing import Dict, List, Tuple

from api import db

# key -> (label, what it removes, SQL that counts it, SQL statements that delete it)
GROUPS: Dict[str, Tuple[str, str, str, List[str]]] = {
    "interviews": (
        "Interviews and solved problems",
        "attempts, chats, submitted code, scores and interview sessions (problems themselves stay)",
        "SELECT COUNT(*) FROM attempts",
        ["DELETE FROM messages", "DELETE FROM submissions", "DELETE FROM attempts", "DELETE FROM interviews"],
    ),
    "learn": ("Learn: topics read", "your read marks", "SELECT COUNT(DISTINCT key) FROM activity WHERE kind = 'read'", ["DELETE FROM activity WHERE kind = 'read'"]),
    "quiz": (
        "Quiz: answers and scores",
        "answers, daily quiz and survival records",
        "SELECT COUNT(*) FROM activity WHERE kind IN ('answer', 'quiz', 'survival')",
        ["DELETE FROM activity WHERE kind IN ('answer', 'quiz', 'survival')"],
    ),
    "plan": ("Study plan", "your plan and its tasks", "SELECT COUNT(*) FROM plan_tasks", ["DELETE FROM plan_tasks", "DELETE FROM sprint_reviews", "DELETE FROM plans", "DELETE FROM settings WHERE key = 'plan.moved'"]),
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
    return [GROUPS[k][0] for k in chosen]
