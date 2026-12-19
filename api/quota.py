"""Daily limits on model calls, so a public site cannot be used to run up the bill of the model key it is configured with.

DAILY_MODEL_CALLS_PER_USER caps one account, DAILY_MODEL_CALLS_TOTAL caps the whole site; 0 (the default) turns that limit off, which is
right on your own machine. A call is one request to the model (a chat message, a generated problem, a grading). Days are UTC.
shortcut: counts calls, not tokens (MAX_TOKENS_* already bounds one call), and the check and the increment are separate statements, so a burst
of simultaneous calls can overshoot a limit by a few."""

import os
import time

from api import db, users
from utils.errors import APIError


def _limit(name: str) -> int:
    try:
        return max(0, int(os.getenv(name, "0") or 0))
    except ValueError:
        return 0


def charge() -> None:
    """Count one model call for the signed-in user, or raise an APIError saying which limit is used up."""
    per_user, total = _limit("DAILY_MODEL_CALLS_PER_USER"), _limit("DAILY_MODEL_CALLS_TOTAL")
    if not per_user and not total:
        return
    uid = users.current.get() or 0  # work outside a signed-in request counts against the site only
    day = time.strftime("%Y-%m-%d", time.gmtime())
    with db.connect(shared=True) as con:
        used_all = con.execute("SELECT COALESCE(SUM(calls), 0) FROM llm_usage WHERE day = ?", (day,)).fetchone()[0]
        used_me = con.execute("SELECT COALESCE(calls, 0) FROM llm_usage WHERE day = ? AND user_id = ?", (day, uid)).fetchone()
        used_me = used_me[0] if used_me else 0
        if total and used_all >= total:
            raise APIError("The site has reached its limit of model requests for today. Try again tomorrow (the day changes at midnight UTC).")
        if per_user and uid and used_me >= per_user:
            raise APIError(f"You have used your {per_user} model requests for today. They renew at midnight UTC.")
        con.execute(
            "INSERT INTO llm_usage (day, user_id, calls) VALUES (?, ?, 1) ON CONFLICT (day, user_id) DO UPDATE SET calls = calls + 1", (day, uid)
        )
        con.execute("DELETE FROM llm_usage WHERE day < date(?, '-7 day')", (day,))
