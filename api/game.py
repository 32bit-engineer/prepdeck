"""Gamification: rank, daily quests and badges, all derived from what the user has already done."""

import datetime as dt
from typing import Any, Dict

from api import bank, db, plan

# (name, how to earn it, what is counted, how many, icon)
BADGES = [
    ("First solve", "Get your first solution accepted", "solved", 1, "code"),
    ("Warming up", "Solve 10 problems", "solved", 10, "code"),
    ("Problem crusher", "Solve 50 problems", "solved", 50, "code"),
    ("Centurion", "Solve 100 problems", "solved", 100, "code"),
    ("No fear", "Solve a Hard problem", "hard", 1, "bolt"),
    ("Pattern hunter", "Solve problems from 5 different topics", "topics", 5, "target"),
    ("Top of the ladder", "Finish every step of a pattern ladder", "ladders", 1, "trophy"),
    ("Three in a row", "Practice 3 days in a row", "streak", 3, "flame"),
    ("Full week", "Practice 7 days in a row", "streak", 7, "flame"),
    ("Unbreakable", "Practice 30 days in a row", "streak", 30, "flame"),
    ("Perfect day", "Complete all three daily quests in one day", "perfect", 1, "star"),
    ("Curious", "Read 5 topics in Learn", "articles", 5, "book"),
    ("Bookworm", "Read 25 topics in Learn", "articles", 25, "book"),
    ("Quick thinker", "Get 50 quiz answers right", "answers", 50, "bolt"),
    ("Encyclopedia", "Get 300 quiz answers right", "answers", 300, "star"),
    ("In the room", "Finish a graded interview", "interviews", 1, "target"),
    ("Architect", "Finish 5 graded design interviews", "design", 5, "trophy"),
    ("Strong hire", "Score 4 or more in a graded interview", "hires", 1, "trophy"),
]


def longest_streak(days) -> int:
    best = run = 0
    prev = None
    for day in sorted(dt.date.fromisoformat(d) for d in days):
        run = run + 1 if prev and (day - prev).days == 1 else 1
        best, prev = max(best, run), day
    return best


def counts(days, quest_days) -> Dict[str, int]:
    r = db.query(
        f"""WITH ok AS (SELECT DISTINCT p.id, p.type, p.topic, p.difficulty FROM problems p JOIN attempts a ON a.problem_id = p.id
                       JOIN submissions s ON s.attempt_id = a.id WHERE s.verdict LIKE '%Accepted%'),
                graded AS (SELECT a.score, p.type FROM attempts a JOIN problems p ON p.id = a.problem_id WHERE a.score IS NOT NULL AND {db.ONCE})
           SELECT (SELECT COUNT(*) FROM ok) AS solved,
                  (SELECT COUNT(*) FROM ok WHERE difficulty = 'Hard') AS hard,
                  (SELECT COUNT(DISTINCT topic) FROM ok WHERE type = 'coding') AS topics,
                  (SELECT COUNT(DISTINCT key) FROM activity WHERE kind = 'read') AS articles,
                  (SELECT COUNT(*) FROM activity WHERE kind = 'answer' AND score = 1) AS answers,
                  (SELECT COUNT(*) FROM graded) AS interviews,
                  (SELECT COUNT(*) FROM graded WHERE type IN ('lld', 'system_design')) AS design,
                  (SELECT COUNT(*) FROM graded WHERE score >= 4) AS hires"""
    )[0]
    ladders = sum(bool(l["steps"]) and all(s["solved"] for s in l["steps"]) for l in bank.all_ladders()) if bank.count() else 0
    return {**r, "ladders": ladders, "streak": longest_streak(days), "perfect": plan.perfect_days(quest_days)}


def state(today: dt.date = None) -> Dict[str, Any]:
    today = today or dt.date.today()
    days, quest_days = plan.daily(), plan.quest_days()
    have = counts(days, quest_days)
    mine = quest_days.get(today.isoformat(), {})
    return {
        **plan.rank(plan.xp()),
        "streak": plan.streak(days, today),
        "bonus": plan.QUEST_BONUS,
        "quests": [{"name": name, "have": min(mine.get(k, 0), need), "need": need, "go": go} for k, name, need, go in plan.QUESTS],
        "badges": [{"name": n, "how": how, "have": min(have[k], need), "need": need, "icon": icon} for n, how, k, need, icon in BADGES],
    }
