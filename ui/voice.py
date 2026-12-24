"""The voice side of the interview workspace. ui/assets/voice.js runs the call in the browser and talks to Python through one hidden pair of
boxes, one request at a time, so the session (who you are, which problem, the conversation) always comes from the server and never from the page."""

import json
import logging
import time

from api import agent, db, voice
from api.diagram import with_diagram
from api.llm import NOTES_MARK, with_teaching
from ui import coding
from utils.errors import APIError

ASK_REVIEW = ("(Voice call: the interviewer asked you to check before answering. Look at the current code or design and at what was just said, use your tools if they help, "
              "and reply with what the interviewer should say next: at most three short spoken sentences, no code, no markdown. The rules about what may be revealed still hold.)")


def spoken(events):
    """send_and_record, plus the reply so far as {id, text, done} for voice.js to read aloud while it is still being written."""
    id_, first, last = str(time.time_ns()), None, None
    for history, display, code in events:
        if first is None:
            first = max((i for i, (user, _) in enumerate(display) if user is not None), default=-1) + 1
        last = history, display, code
        yield *last, json.dumps({"id": id_, "text": "\n\n".join(m for _, m in display[first:] if m), "done": False})
    if last:
        yield *last, json.dumps({"id": id_, "text": "\n\n".join(m for _, m in last[1][first:] if m), "done": True})


def on_call(message, code, previous_code, history, display, ctx, diagram, *, router):
    """One request of a running voice call -> (reply for voice.js, chat history, chat display, previous code)."""
    try:
        ask = json.loads(message)
        id_, op = str(ask["id"]), ask["op"]
    except (ValueError, KeyError, TypeError):
        return "", history, display, previous_code
    reply = {}
    try:
        if not ctx.get("attempt_id") or not history:
            raise APIError("Open a problem first.")
        if coding.is_closed(ctx) or (ctx.get("deadline") and time.time() > ctx["deadline"]):
            raise APIError("This interview is over.")
        if not coding.chat_current(ctx):
            raise APIError(coding.OLD_CHAT)
        practice = ctx.get("mode") == "practice"
        if practice and not coding.teaching_on():
            raise APIError(coding.TEACH_OFF)
        work = with_diagram(code, diagram)
        for turn in ask.get("turns") or []:  # what was said since the last request
            role, text = turn.get("role"), str(turn.get("text") or "").strip()[:8000]
            if role not in ("user", "assistant") or not text:
                continue
            changed = work != previous_code
            voice.add_turn(history, role, text, work, changed)
            if role == "user" and changed and work.strip():
                db.add_submission(ctx["attempt_id"], work)
                previous_code = work
            side = 0 if role == "user" else 1
            text = coding.fence_code(text) if role == "user" else text
            if display and display[-1][side] and display[-1][1] != coding.greeting(ctx):
                display[-1][side] += " " + text
            else:
                display.append([text, None] if role == "user" else [None, text])
        if len(history) > 1 and not coding.save_chat(ctx, history):  # before any model is asked, as in send_and_record
            raise APIError(coding.OLD_CHAT)
        if op == "live":
            history[:] = with_teaching(history, practice)
            reply = voice.live_session(history, work + coding.checked(history, code, ctx), "practice" if practice else "interview", str(ask["sdp"])[:20000], str(ask.get("state") or ""))
        elif op == "look":  # what is on their screen, for the live model's background context
            reply = {"work": work[:12000] + (coding.checked(history, code, ctx) if work.strip() else "")}
        elif op == "review":  # the live model wants something checked: the chat model does it, with the same tools as in a typed interview
            llm = router.get(ctx.get("chat_model") or ctx["model"])
            asked = [*history, {"role": "user", "content": ASK_REVIEW + coding.checked(history, code, ctx)}]
            tools = coding.interviewer_tools(code, ctx) if db.get_setting("agent.enabled", "1") == "1" and agent.usable(llm, asked) else None
            said, _, notes = "".join(agent.chat(llm, asked, tools, work) if tools else llm.chat(asked, work)).partition(NOTES_MARK)
            if notes.strip() and history[-1]["role"] == "assistant":
                history[-1]["content"] += f"\n{NOTES_MARK}\n{notes.strip()}"
            reply = {"text": said.strip()[:1500]}
        if len(history) > 1:
            coding.save_chat(ctx, history, reply=True)
    except (APIError, KeyError) as e:
        reply = {"error": str(e) if isinstance(e, APIError) else "The voice call sent something unexpected."}
    except Exception:
        logging.exception("voice call")
        reply = {"error": "Something went wrong in the voice call. You can type instead."}
    return json.dumps({**reply, "id": id_}), history, display, previous_code

