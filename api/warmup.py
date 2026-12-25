"""The plan of a warmup: the few skills it is to look at, for this role, level and background, and which of them the answers have shown.
One short model call writes it in the background, while the candidate answers the opening question, so nobody waits for it. Without it (a model that is slow,
down or not good with tools) the interviewer chooses the subjects alone, as its prompt says. The plan is kept with the warmup (attempts.brief) and never changes;
what the answers showed are lines of attempt_events, like everything else a grade rests on."""

import contextvars
import json
import logging
import threading
import time
from typing import Any, Callable, Dict, List, Tuple

from api import ade, agent, db
from api.llm import PLAN_MARK, unforge
from resources.prompts import prompts
from utils.errors import APIError

LEAST, MOST = 3, 6  # skills in a plan
SIZES = {"skill": 60, "look_for": 240, "ask": 300}
RESULTS = {"shown": "Shown", "partly": "Partly shown", "missing": "Not shown"}


def begin(ctx, router) -> None:
    """Have the plan of this warmup written, by the interviewer's model."""
    if ade.round_of(ctx) == "warmup" and db.get_setting("agent.enabled", "1") == "1":
        threading.Thread(target=contextvars.copy_context().run, args=(_begin, ctx, router), daemon=True, name="warmup-plan").start()


def _begin(ctx, router) -> None:
    try:
        llm = router.get(ctx["model"])
        if getattr(llm, "provider", "") not in agent.PROVIDERS:  # only these can keep track of it, and on a small computer it would hold up the first answer
            return
        messages = [{"role": "system", "content": prompts["ade_plan_prompt"]}, {"role": "user", "content": f"Plan the warmup for this candidate.{ade._about(ctx['ade'])}"}]
        plan = read("".join(llm.get_text(messages, max_tokens=1000)))
        with db.transaction():
            if plan and db.is_open(ctx["attempt_id"]):
                ade.keep(ctx["attempt_id"], {**ade.kept(ctx["attempt_id"]), "plan": plan})
    except APIError as err:
        logging.info(f"no plan for this warmup: {err}")
    except Exception:  # the interview goes on without it
        logging.exception("the plan of a warmup failed")


def read(text: str) -> List[Dict[str, str]]:
    """The skills in the model's answer, checked and cut to size. [] when it is not a plan."""
    try:
        rows = json.loads(text[text.index("["):text.rindex("]") + 1])
    except ValueError:
        return []
    plan: Dict[str, Dict[str, str]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        one = {k: " ".join(unforge(str(row.get(k) or "")).split())[:size] for k, size in SIZES.items()}
        if all(one.values()):
            plan.setdefault(one["skill"].lower(), one)
    return list(plan.values())[:MOST] if len(plan) >= LEAST else []


def plan_of(attempt_id) -> List[Dict[str, str]]:
    return ade.kept(attempt_id).get("plan") or []


def marks(attempt_id) -> Dict[str, Dict[str, Any]]:
    """{skill: {id, result, why}}: the last mark of each skill, and the line it is on."""
    rows = [(e["id"], json.loads(e["data"])) for e in db.query("SELECT id, data FROM attempt_events WHERE attempt_id = ? AND kind = 'skill' ORDER BY id", attempt_id)]
    return {d["skill"]: {"id": i, **d} for i, d in rows}


# ---- for the interviewer

def note(ctx) -> str:
    """The plan and how far it has come, for the interviewer's next words. Nobody else gets it, and it is not stored with the chat."""
    plan = plan_of(ctx["attempt_id"]) if ade.round_of(ctx) == "warmup" else []
    if not plan:
        return ""
    done, left = marks(ctx["attempt_id"]), max(0, round((ctx["deadline"] - time.time()) / 60))
    lines = [f"- {s['skill']}: {RESULTS[done[s['skill']]['result']].lower()}, settled" if s["skill"] in done else f"- {s['skill']}: OPEN. A strong answer touches: {s['look_for']} To begin with, for example: {s['ask']}" for s in plan]
    end = ("All of them are settled: thank them and tell them to press \"Go to the build round\"." if len(done) == len(plan)
           else "Take the first open one that follows from what they just said, and put the question in words that fit it. Do not ask about a settled one again.")
    return (f"{PLAN_MARK} only you can see this. Never mention it, and never say what a strong answer touches. {left} of {ctx['minutes']} minutes are left.\n" + "\n".join(lines)
            + f"\nWhen an answer has settled a skill, or two follow-ups brought nothing new, call mark_skill for it in this turn, if you have that tool. {end}]")


def tools(ctx) -> Dict[str, Tuple[str, Dict[str, str], Callable[..., str]]]:
    plan = plan_of(ctx["attempt_id"]) if ade.round_of(ctx) == "warmup" else []

    def mark_skill(skill: str, result: str, why: str) -> str:
        result = result.strip(" .").lower()
        found = next((s["skill"] for s in plan if s["skill"].lower() == skill.strip().lower()), None)
        if not found or result not in RESULTS:
            return "Not recorded. skill has to be " + " or ".join(s["skill"] for s in plan) + ", and result shown, partly or missing."
        db.add_event(ctx["attempt_id"], "interviewer", "skill", skill=found, result=result, why=" ".join(why.split())[:300])
        still = [s["skill"] for s in plan if s["skill"] not in marks(ctx["attempt_id"])]
        return "Recorded. Still open: " + (", ".join(still) or "none, so wrap up") + "."

    return {"mark_skill": ("Record what the candidate's answers showed about one skill of the INTERVIEW PLAN, once it is settled. They never see that you do.",
                           {"skill": "The skill, as it is written in the plan.", "result": "shown, partly or missing.", "why": "One sentence with a short quote from their answer."}, mark_skill)} if plan else {}
