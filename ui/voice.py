"""The voice side of the interview workspace. ui/assets/voice.js runs the call in the browser and talks to Python through one hidden pair of
boxes, one request at a time, so the session (who you are, which problem, the conversation) always comes from the server and never from the page."""

import json
import logging
import time

from api import ade, agent, db, intro, persona, voice
from api.diagram import with_diagram
from api.llm import NOTES_MARK, SIM_MARK, unforge, unforged, with_teaching, with_voice
from ui import coding
from utils.errors import APIError
from utils.maths import readable

ASK_REVIEW = ("(Voice call: the interviewer asked you to check before answering. Look at the current code or design and at what was just said, use your tools if they help, "
              "and reply with what the interviewer should say next: at most three short spoken sentences, no code, no markdown. The rules about what may be revealed still hold.)")


def spoken(events):
    """send_and_record, plus the reply so far as {id, text, done} for voice.js to read aloud while it is still being written.
    The page draws the whole conversation again each time, so in a long one a step for every token holds up the voice: ten a second, and none for the private notes."""
    id_, first, last, sent, at, broke = str(time.time_ns()), None, None, None, 0.0, None
    try:
        for history, display, code in events:
            if first is None:
                first = max((i for i, (user, _) in enumerate(display) if user is not None), default=-1) + 1
            last = history, display, code
            text, now = readable("\n\n".join(m for _, m in display[first:] if m)), time.monotonic()
            if sent is None or text != sent and now - at >= 0.1:
                sent, at = text, now
                yield *last, json.dumps({"id": id_, "text": text, "done": False})
    except Exception as e:  # the last words, and the mark that they broke off, may not be on the page yet; and the voice waits for "done"
        broke = e
    if last:
        yield *last, json.dumps({"id": id_, "text": readable("\n\n".join(m for _, m in last[1][first:] if m)), "done": True})
    if broke:
        raise broke


def hello(ctx, history, name: str, new: bool) -> str:
    """What step-by-step voice says first. new: nobody has introduced themselves in this session, so it is done now."""
    talk = intro.spoken(history)
    if ctx.get("intro"):  # the question they are at
        said = [t for m in talk if m["role"] == "assistant" and (t := voice.visible(m["content"]))]
        return said[-1] if said else intro.first(name) if new else "I'm back. Before we start, tell me a little about yourself."
    if any(m["role"] == "user" for m in talk):
        return "I'm back. Let's pick up where we stopped."
    if ctx.get("mode") == "practice":
        return (f"Hi, I'm {name}. I'll help you work through this problem." if new else "I'm back.") + " Tell me what you've understood so far, or what you'd like to try first."
    if ade.round_of(ctx):  # its greeting is on screen already
        return f"Hi, I'm {name}. " + coding.greeting(ctx).removeprefix("Hi, and thanks for coming. ") if new and name else coding.greeting(ctx)
    ask = " Take a moment to read it, then tell me in your own words what it asks for."
    if not new:
        return "The problem is on your screen now." + ask
    return (f"Hi, I'm {name}, and I'll be your interviewer today." if name else "Hello, and welcome.") + " The problem is on your screen." + ask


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
        meeting = bool(ctx.get("intro"))
        work = "" if meeting else with_diagram(code, diagram)  # nothing on the hidden workspace belongs in the introduction
        for turn in ask.get("turns") or []:  # what was said since the last request
            role, text = turn.get("role"), str(turn.get("text") or "").strip()[:8000]
            if role not in ("user", "assistant") or not text:
                continue
            changed = work != previous_code
            more = history[-1]["role"] == role  # add_turn joins them then, and so does the chat; a greeting the app wrote is in no history
            voice.add_turn(history, role, text, work, changed)
            if role == "user" and changed and work.strip():
                db.add_submission(ctx["attempt_id"], work)
                previous_code = work
            side = 0 if role == "user" else 1
            text = coding.fence_code(text) if role == "user" else text
            if display and display[-1][side] and more:
                display[-1][side] += " " + text
            else:
                display.append([text, None] if role == "user" else [None, text])
            if role == "assistant":  # heard by now, name and all
                persona.introduced(ctx["attempt_id"])
        if len(history) > 1 and not coding.save_chat(ctx, history):  # before any model is asked, as in send_and_record
            raise APIError(coding.OLD_CHAT)
        if op in ("hello", "live"):
            known, limited = intro.known(ctx["attempt_id"]), SIM_MARK in history[0]["content"] or ade.building(ctx)  # an assistant is no interviewer, and has no name
            name = "" if limited else persona.choose(ctx["attempt_id"], ask.get("look"), "orb" if practice else "dots")
            new = persona.is_new(ctx["attempt_id"]) and (meeting or not known) and not any(m["role"] == "user" for m in intro.spoken(history)) and ade.round_of(ctx) != "review"
        if op == "hello":
            reply = {"text": hello(ctx, history, name, new)}
            if new:
                persona.introduced(ctx["attempt_id"])
        elif op == "live":
            history[:] = persona.told(history, name)
            history[:] = with_voice(with_teaching(history, practice), False)  # live speech has rules of its own (voice.MANNERS)
            mode = "practice" if practice else "intro" if meeting else "review" if ade.round_of(ctx) == "review" else "ade" if ctx.get("type") == "ade" else "interview"
            if mode in ("ade", "interview") and known:
                mode += "_known"
            elif not new and mode != "review":
                mode += "_known" if mode == "interview" else "_met"
            reply = voice.live_session(history, work, mode, str(ask["sdp"])[:20000], str(ask.get("state") or ""), intro.plan(history) if meeting else coding.private(history, code, ctx), name if new else "")
        elif op == "look":  # what is on their screen, for the live model's background context
            reply = {"work": unforge(work[:12000]) + (coding.checked(history, code, ctx) if work.strip() else "")}
        elif op == "review" and meeting:
            reply = {"text": "There is nothing to check yet. Carry on with the introduction."}
        elif op == "review":  # the live model wants something checked: the chat model does it, with the same tools as in a typed interview
            llm = router.get(ctx.get("chat_model") or ctx["model"])
            asked = [*unforged(history), {"role": "user", "content": ASK_REVIEW + coding.private(history, code, ctx)}]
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

