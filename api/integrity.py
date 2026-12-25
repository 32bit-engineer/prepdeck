"""Signals of a graded interview: how often its window was left, big pastes, leaving full screen. Only with the candidate's consent, never in practice.
Nothing but counts is kept: no text, no addresses, no pictures, no sound. They are shown to the candidate and are not given to the grader."""

import json
from typing import Any, Dict, List

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import Route

from api import db

KINDS = {"away": 3600, "paste": 100_000, "fullscreen": 1}  # what is counted, and the most one event can add: seconds, characters
PASTE = 200  # characters: a shorter paste is not worth a word
MOST = 500  # events of a kind in one attempt; more change nothing
CHOICES = [("Note when I lose focus", "on"), ("Note nothing", "off")]


def start(attempt_id: int, on: bool) -> None:
    db.execute("UPDATE attempts SET signals = ? WHERE id = ?", json.dumps({}) if on else None, attempt_id)


def _running(attempt) -> bool:
    return bool(attempt) and attempt["mode"] == "interview" and attempt["status"] == "active" and attempt["ended_at"] is None and attempt["signals"] is not None and not attempt["intro_open"]


def record(attempt_id, kind: str, amount) -> bool:
    """Count one event. False when this attempt is not a running, graded interview of this user with their consent."""
    if kind not in KINDS or isinstance(amount, bool) or not isinstance(amount, (int, float)) or not 0 <= amount < 1e9:
        raise ValueError("Unknown signal.")
    if kind == "paste" and amount < PASTE:
        raise ValueError("That paste is too small to count.")
    with db.transaction():
        attempt = db.get_attempt(attempt_id)
        if not _running(attempt):
            return False
        signals = json.loads(attempt["signals"])
        n, total = signals.get(kind, (0, 0))
        if n < MOST:
            signals[kind] = (n + 1, total + min(int(amount), KINDS[kind]))
            db.execute("UPDATE attempts SET signals = ? WHERE id = ?", json.dumps(signals), attempt["id"])
    return True


def _span(seconds: int) -> str:
    return f"{seconds} second{'' if seconds == 1 else 's'}" if seconds < 90 else f"about {round(seconds / 60)} minutes"


def summary(attempt_ids: List[int]) -> str:
    """For under the debrief: plain facts and what to do with them."""
    kept = [json.loads(a["signals"]) for a in map(db.get_attempt, attempt_ids) if a and a["signals"] is not None]
    if not kept:
        return ""
    both: Dict[str, Any] = {k: [sum(s.get(k, (0, 0))[i] for s in kept) for i in (0, 1)] for k in KINDS}
    times = lambda n: "once" if n == 1 else f"{n} times"
    lines = []
    if both["away"][0]:
        lines.append(f"- You left the interview window {times(both['away'][0])}, for {_span(both['away'][1])} in all. In a live interview, say why before you look something up.")
    if both["paste"][0]:
        lines.append(f"- You pasted a larger piece of text {times(both['paste'][0])}. That is fine when you can explain every line: say where it is from and what you checked.")
    if both["fullscreen"][0]:
        lines.append(f"- You left full screen {times(both['fullscreen'][0])}.")
    return "\n\n---\n**Session notes**\n\n" + ("\n".join(lines) or "- You stayed in the interview window the whole time.") + "\n\nThese are counts, not a judgement. They did not change your score, and they can have harmless reasons."


async def write(request) -> JSONResponse:
    # JSON only: another website can't send this content type here without a preflight
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        return JSONResponse({"error": "Expected JSON."}, 415)
    try:
        body = await request.json()
        on = await run_in_threadpool(record, body["attempt"], body["kind"], body.get("amount", 0))
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
        return JSONResponse({"error": "That request was not understood."}, 400)
    return JSONResponse({"on": on}, 200 if on else 409)


def read(request) -> JSONResponse:
    return JSONResponse({"on": _running(db.get_attempt(request.query_params.get("attempt")))})


routes = [Route("/integrity", read, methods=["GET"]), Route("/integrity", write, methods=["POST"])]
