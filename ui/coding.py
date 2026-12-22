import json
import gradio as gr
import html
import numpy as np
import os
import random
import re
import time
import contextvars
from concurrent.futures import ThreadPoolExecutor
from itertools import chain
from typing import List, Dict, Generator, Optional, Tuple, Any
from functools import partial

from resources.data import fixed_messages, topic_lists, interview_types
from utils.ui import add_candidate_message, add_interviewer_message, fence_code
from api import bank, design, langs, runlang, db, lists, models, runner, saved, workspace
from api.diagram import with_diagram
from api import agent
from api.llm import CODE_MARK, INTERVIEW_NOTE, MODE_MARK, NOTES_MARK, PRACTICE_NOTE, SIM_MARK, with_teaching
from api.models import Router
from utils.errors import APIError
from api.llm import LLMManager
from ui import community, history, problem_tabs
from api.audio import TTSManager, STTManager

DEMO_MESSAGE: str = """<span style="color: red;"> 
This service is running in demo mode with limited performance (e.g. slow voice recognition). For a better experience, run the service locally, see the README for details.
</span>"""


def split_paragraphs(text: str) -> List[str]:
    """Split on blank lines, except inside ``` fences (closed or still streaming)."""
    parts = [""]
    for i, piece in enumerate(re.split(r"(^[ \t]*```.*?(?:^[ \t]*```|\Z))", text, flags=re.S | re.M)):
        if i % 2:
            parts[-1] += piece
        else:
            first, *rest = piece.split("\n\n")
            parts[-1] += first
            parts += rest
    return parts


def send_request(
    code: str,
    previous_code: str,
    chat_history: List[Dict[str, str]],
    chat_display: List[List[Optional[str]]],
    llm: LLMManager,
    tts: Optional[TTSManager],
    silent: Optional[bool] = False,
    tools: Optional[agent.Tools] = None,
) -> Generator[Tuple[List[Dict[str, str]], List[List[Optional[str]]], str, bytes], None, None]:
    """
    Send a request to the LLM and process the response.

    Args:
        code (str): Current code.
        previous_code (str): Previous code.
        chat_history (List[Dict[str, str]]): Current chat history.
        chat_display (List[List[Optional[str]]]): Current chat display.
        llm (LLMManager): LLM manager instance.
        tts (Optional[TTSManager]): TTS manager instance.
        silent (Optional[bool]): Whether to silence audio output. Defaults to False.
        tools (Optional[agent.Tools]): Tools for the agentic interviewer; None keeps the plain chat.

    Yields:
        Tuple[List[Dict[str, str]], List[List[Optional[str]]], str, bytes]: Updated chat history, chat display, code, and audio chunk.
    """

    # TODO: Find the way to simplify it and remove duplication in logic

    if silent is None:
        silent = os.getenv("SILENT", False)

    if chat_display[-1][0] is None and code == previous_code:
        yield chat_history, chat_display, code, b""
        return

    chat_history = llm.update_chat_history(code, previous_code, chat_history, chat_display)
    original_len = len(chat_display)
    chat_display.append([None, ""])

    text_chunks = []
    reply = agent.chat(llm, chat_history, tools, code) if tools else llm.chat(chat_history, code)

    chat_history.append({"role": "assistant", "content": ""})

    audio_generator = iter(())
    has_text_item = True
    has_audio_item = not silent
    audio_created = 0
    is_notes = False

    while has_text_item or has_audio_item:
        try:
            text_chunk = next(reply)
            text_chunks.append(text_chunk)
            has_text_item = True
        except StopIteration:
            has_text_item = False
            chat_history[-1]["content"] = "".join(text_chunks)

        if silent:
            audio_chunk = b""
        else:
            try:
                audio_chunk = next(audio_generator)
                has_audio_item = True
            except StopIteration:
                audio_chunk = b""
                has_audio_item = False

        if has_text_item and not is_notes:
            last_message = chat_display[-1][1]
            last_message += text_chunk

            split_notes = last_message.split("#NOTES#")
            if len(split_notes) > 1:
                is_notes = True
            last_message = split_notes[0]
            split_messages = split_paragraphs(last_message)
            chat_display[-1][1] = split_messages[0]
            for m in split_messages[1:]:
                chat_display.append([None, m])

        if not silent:
            if len(chat_display) - original_len > audio_created + has_text_item:
                audio_generator = chain(audio_generator, tts.read_text(chat_display[original_len + audio_created][1]))
                audio_created += 1
                has_audio_item = True

        yield chat_history, chat_display, code, audio_chunk

    if chat_display and len(chat_display) > 1 and chat_display[-1][1] == "" and chat_display[-2][1]:
        chat_display.pop()
        yield chat_history, chat_display, code, b""


RANDOM_CHOICE = ("Random", db.RANDOM)
HOME_HEADING = "## New interview\nPick a type, difficulty and topic, or leave them on Random."


def step_head(n: int, title: str) -> None:
    gr.HTML(f'<div class="step-head"><em>{n}</em>{title}</div>')


def meta_html(kind: str, difficulty: str, model: str, *tags: str) -> str:
    e = html.escape
    return (f'<div class="meta-chips"><span class="kind">{e(kind)}</span><span class="diff {e(difficulty.lower())}">{e(difficulty)}</span><span>{e(model)}</span>'
            + "".join(f"<span>{e(t)}</span>" for t in tags) + "</div>")


def list_button(c) -> str:
    p = db.get_problem(c["problem_id"]) if c.get("attempt_id") else None
    return lists.button_html(f"problem:{p['id']}", p["title"]) if p else ""


def problem_extras(c) -> str:
    """Under the statement: a note if this problem was solved before, and a collapsed list of its tags."""
    p = db.get_problem(c["problem_id"]) if c.get("attempt_id") else None
    if not p:
        return ""
    out = ""
    if db.query("SELECT 1 FROM submissions s JOIN attempts a ON a.id = s.attempt_id WHERE a.problem_id = ? AND s.verdict LIKE '%Accepted%' LIMIT 1", p["id"]):
        out += '<p class="solved-note"><b>Already solved.</b> You have had this problem Accepted before.</p>'
    tags = [p["topic"]] if p["topic"] and not p["bank_slug"] else []
    if p["bank_slug"]:
        row = bank.get(p["bank_slug"]) or {}
        tags = row.get("tags") or []
        tags = json.loads(tags) if isinstance(tags, str) else tags
        tags += [f"{l['name']} pattern" for l in bank.LADDERS if p["bank_slug"] in l["warmup"] + l["build"] + l["disguised"]]
    if tags:
        out += f'<details class="extra"><summary>Tags</summary><p class="tags">{"".join(f"<span>{html.escape(t)}</span>" for t in tags)}</p></details>'
    return out


def topic_choices(interview_type: str) -> list:
    return [RANDOM_CHOICE] + topic_lists.get(interview_type, [])


def prepare_interview(interview_type: str, difficulty: str, topic, replay_id, timed: bool, minutes, router: Router,
                      resume_id=None, count="1", group: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Settle what this session is: random picks, a revision or retry of a stored problem, and the model to use.

    Anything that opens a stored problem (Retry, Solve, Resume) is practice. Only a problem drawn here, new or as a
    revision, is an interview. A timed interview can have several problems; group carries one already running."""
    choice = {"type": interview_type, "difficulty": difficulty, "topic": topic}
    practice = replay_id is not None
    problem_id = replay_id
    if problem_id is None:
        if interview_type == db.RANDOM and not models.has_ai():
            # the types with written questions; coding only once the problem bank is there
            interview_type = random.choice(("coding", "lld", "system_design") if bank.count() else ("lld", "system_design"))
        chance = float(db.get_setting("revision_chance", "20")) / 100
        interview_type, difficulty, topic, problem_id = db.resolve(interview_type, difficulty, topic, chance)
    if not models.has_ai():  # no key: nothing can grade, so it is practice, on a written question
        practice = True
        if problem_id is None:
            problem_id = written_problem(interview_type, difficulty, topic)
    if problem_id is not None:
        p = db.get_problem(problem_id)
        if not p:
            raise gr.Error(f"Problem #{problem_id} is not in your history.")
        interview_type, difficulty, topic = p["type"], p["difficulty"], p["topic"]
    spec = models.assigned(interview_type)
    minutes = int(minutes) if timed and not practice else 0
    chat_spec = models.assigned("lld_sim") if minutes and interview_type == "lld" else spec
    ctx = {"type": interview_type, "difficulty": difficulty, "topic": topic, "problem_id": problem_id, "model": spec, "chat_model": chat_spec,
           "minutes": minutes, "mode": "practice" if practice else "interview", "resume": resume_id if practice else None}
    if group:
        ctx.update(group)
    elif minutes:
        try:
            planned = random.choice((1, 2, 3)) if count == "random" else max(1, min(5, int(count)))
        except (TypeError, ValueError):
            planned = 1
        ctx.update(interview_id=db.add_interview(minutes, planned), planned=planned, index=1, choice=choice)
    return ctx


def written_problem(interview_type: str, difficulty: str, topic: str) -> int:
    """A problem that needs no model to write it: from the problem bank for coding, from resources/questions.py for design."""
    if interview_type == "coding" and (slug := bank.any_slug(difficulty)):
        return bank.open_problem(slug)
    try:
        return design.open_problem(interview_type, topic, difficulty)
    except ValueError:
        raise gr.Error(f"An AI-written question needs your own key. {models.NEED_KEY} Without one you can solve coding, LLD and HLD problems from the listed topics.", duration=15)


def prepare_next(ctx, chat_history, code, previous_code, diagram, router: Router) -> Dict[str, Any]:
    """Leave the current problem of a multi-problem interview (everything on it is saved) and settle the next one."""
    if not ctx.get("interview_id") or ctx.get("index", 1) >= ctx.get("planned", 1):
        raise gr.Error("This was the last problem. Use End the interview to get your verdict.")
    aid = ctx["attempt_id"]
    code = with_diagram(code, diagram)
    if code != previous_code and code.strip():
        db.add_submission(aid, code)
    db.save_messages(aid, chat_history)
    db.touch(aid, code)
    db.close_attempt(aid)
    group = {k: ctx[k] for k in ("interview_id", "planned", "deadline", "choice")} | {"index": ctx["index"] + 1}
    c = ctx["choice"]
    return prepare_interview(c["type"], c["difficulty"], c["topic"], None, True, ctx["minutes"], router, group=group)


def connect(ctx, router: Router) -> None:
    """Check every model this interview needs, grader included: better to fail now than after 40 minutes. Raises APIError."""
    specs = {ctx["model"], ctx["chat_model"]}
    if ctx.get("mode") != "practice":  # practice is never graded, so it doesn't need the grader to be reachable
        specs.add(models.grader_for(ctx["model"]))
    with ThreadPoolExecutor(len(specs)) as pool:  # a model's first use sends it a test request, so don't queue them up
        # each thread gets the request's context: it says whose key and settings to use
        list(pool.map(lambda job: job[0].run(router.get, job[1]), [(contextvars.copy_context(), s) for s in specs]))


def generate_problem(ctx, requirements, resume_file, router: Router):
    """Yields (description, session state)."""
    known = stored_statement(ctx)
    yield known or "Connecting to the model...", gr.update()  # a stored problem keeps its real text on screen the whole time
    try:
        if models.has_ai() or not known:  # a written question can be solved without any model
            connect(ctx, router)
        for text in problem_text(ctx, requirements, resume_file, router):
            yield text, gr.update()
    except APIError as e:
        yield f"**This interview could not start.**\n\n{e}\n\nGo back to Interview to try again, or pick another model on the Models page.", ""
        raise gr.Error(str(e), duration=15)


PLACEHOLDERS = ("", "Connecting to the model...", "Writing your problem...")


def stored_statement(ctx) -> str:
    """The saved text of the problem this session opens, or "" when it still has to be written."""
    pid = (ctx or {}).get("problem_id")
    text = (db.get_problem(pid) or {}).get("statement", "") if pid is not None else ""
    return "" if text.strip() in PLACEHOLDERS else text


def problem_text(ctx, requirements, resume_file, router: Router):
    """The stored statement when there is one: the model is only asked to write a problem that doesn't exist yet."""
    pid = ctx["problem_id"]
    stored = db.get_problem(pid)["statement"] if pid is not None else ""
    if stored.strip() not in PLACEHOLDERS:
        yield stored
        return
    yield "Writing your problem..."
    seen = db.recent_titles(ctx["type"], ctx["topic"])
    if seen:
        requirements = (requirements or "") + " Make it different from these already practised problems (new problem or a clearly new variation): " + "; ".join(seen)
    text = ""
    for text in router.get(ctx["model"]).get_problem(requirements, ctx["difficulty"], ctx["topic"], ctx["type"], resume_file):
        yield text
    if text.strip() in PLACEHOLDERS:
        raise APIError("The model returned an empty problem, so nothing was saved. Try again.")
    if pid is not None:  # an earlier save had no statement: repair it, so this is paid for once
        db.set_statement(pid, text)


def starter_for(problem_id) -> str:
    return runner.compilable_starter(db.get_problem(problem_id)["starter_code"].strip())


def code_langs(interview_type: str) -> bool:
    """Only the code interviews can be solved in more than one language."""
    return interview_type in ("coding", "lld")


def starter_text(ctx, lang: str, description: str = "", llm=None) -> str:
    """The editor's starting text for this problem in this language. Java is what the problem is stored with; the others are derived."""
    lang = langs.norm(lang)
    if kept := (ctx.get("starters") or {}).get(lang):
        return kept
    java = db.get_problem(ctx["problem_id"])["starter_code"].strip()
    if lang == "java":
        return runner.compilable_starter(java)
    if bank.slug_of(ctx):
        return langs.starter_from_bank(lang, java).strip()
    if llm is not None:
        return llm.get_starter_code(description, ctx["type"], lang)[0].strip()
    return langs.fallback_starter(lang, ctx["type"]).strip()


LANG_NOTE = "\n\n[LANGUAGE]"


def with_language(history: list, lang: str) -> list:
    """Tell the interviewer which language the candidate is writing, so their code is read and judged as that language."""
    if not history:
        return history
    first = {**history[0], "content": history[0]["content"].split(LANG_NOTE)[0]}
    if lang != "java":
        first["content"] += f"{LANG_NOTE} The candidate is writing their solution in {langs.label(lang)}, not Java. Read and judge their code as {langs.label(lang)}; ignore any Java mentioned above."
    return [first, *history[1:]]


def with_mode(history: list, mode: str) -> list:
    """Tell the model what kind of session this is: a strict interview that is graded, or practice with a coach. Put on before with_language."""
    if not history or SIM_MARK in history[0]["content"]:  # the timed LLD assistant has its own, narrower rules
        return history
    first = {**history[0], "content": history[0]["content"].split(MODE_MARK)[0] + (PRACTICE_NOTE if mode == "practice" else INTERVIEW_NOTE)}
    return [first, *history[1:]]


def begin_attempt(ctx, description, router: Router):
    llm = router.maybe(ctx["model"])
    lang = langs.norm(ctx.get("lang")) if code_langs(ctx["type"]) else "java"  # the language picked in the editor, set by start_attempt
    if ctx.get("resume"):  # pick up an unfinished attempt where it stopped: same chat, same code, same test cases
        a = db.resume_attempt(ctx["resume"])
        lang = langs.norm(a["lang"]) if code_langs(ctx["type"]) else "java"
        last = db.query("SELECT code FROM submissions WHERE attempt_id = ? ORDER BY id DESC LIMIT 1", a["id"])
        code = a["code"] or (last[0]["code"] if last else starter_for(a["problem_id"]))
        saved_chat = db.query("SELECT role, content FROM messages WHERE attempt_id = ? ORDER BY id", a["id"])
        bot = with_language(with_mode(llm.init_bot(description, ctx["type"]), ctx.get("mode", "practice")), lang) + saved_chat
        return {**ctx, "problem_id": a["problem_id"], "attempt_id": a["id"], "deadline": 0, "lang": lang}, bot, code, code
    if ctx["problem_id"] is None:
        # the problem is stored with a Java starter (what Java, the history and Reset code use); another language gets its own, made once
        java = runner.compilable_starter(llm.get_starter_code(description, ctx["type"])[0].strip()) if lang == "java" else langs.fallback_starter("java", ctx["type"]).strip()
        problem_id = db.add_problem(ctx["type"], ctx["topic"], ctx["difficulty"], description, java, ctx["model"])
        ctx = {**ctx, "problem_id": problem_id}
        code = java if lang == "java" else llm.get_starter_code(description, ctx["type"], lang)[0].strip()  # gr.Code strips it; must compare equal
    else:
        problem_id = ctx["problem_id"]
        code = starter_text(ctx, lang, description, llm)
    ctx = {**ctx, "starters": {lang: code}}
    deadline = ctx.get("deadline") or (time.time() + 60 * ctx["minutes"] if ctx.get("minutes") else 0)  # one clock for the whole interview
    if deadline and ctx.get("interview_id") and not ctx.get("deadline"):
        db.set_deadline(ctx["interview_id"], deadline)
    ctx = {**ctx, "problem_id": problem_id, "deadline": deadline,
           "lang": lang, "attempt_id": db.add_attempt(problem_id, ctx["model"], ctx.get("mode", "interview"), ctx.get("interview_id"), lang)}
    db.touch(ctx["attempt_id"], code)
    if code_langs(ctx["type"]):
        db.set_setting("code.lang", lang)
    limited = ctx.get("minutes") and ctx["type"] == "lld"
    return ctx, with_language(with_mode(llm.init_bot(description, "lld_sim" if limited else ctx["type"]), ctx.get("mode", "interview")), lang), code, code


CLOSED = ("This interview was closed because it sat idle or its time ran out. Your chat, code and test cases are saved. "
          "Open History, pick the problem and choose Resume as practice to carry on.")


def is_closed(ctx) -> bool:
    """True when the interview behind this session was closed by the server (idle, or out of time with nobody there)."""
    if ctx.get("mode") == "practice" or not ctx.get("attempt_id"):
        return False
    db.expire_stale()
    return db.get_attempt(ctx["attempt_id"])["status"] == "expired"


def greeting(ctx) -> str:
    return fixed_messages["start_practice" if (ctx or {}).get("mode") == "practice" else "start"]


def restore_chat(ctx):
    """On resume: the conversation so far, as it was."""
    if not ctx.get("resume"):
        return gr.update()
    from ui.history import chat_of
    return [[None, greeting(ctx)]] + chat_of(ctx["attempt_id"])


def autosave(code, diagram, ctx):
    """Keep the editor's contents on the server as you type, so a closed or crashed session loses nothing."""
    if ctx and ctx.get("attempt_id") and code and code.strip():
        db.touch(ctx["attempt_id"], with_diagram(code, diagram))


def leave_if_solved(output, code, diagram, chat_history, ctx):
    """A practice problem that gets Accepted is done: save it and let the page take you back where you came from."""
    if ctx.get("mode") != "practice" or not (output or "").startswith("Accepted"):
        return gr.update()
    exit_practice(code, diagram, chat_history, ctx)
    gr.Info("Accepted. Saved, taking you back.")
    return ""


def exit_practice(code, diagram, chat_history, ctx):
    if ctx.get("attempt_id"):
        db.save_messages(ctx["attempt_id"], chat_history)
        db.touch(ctx["attempt_id"], with_diagram(code, diagram))
        db.close_attempt(ctx["attempt_id"])
        gr.Info("Saved. You can pick this problem up again from History.")
    return ""


TEACH_OFF = "AI teaching is off. Switch it on at the top of this panel to ask how to solve this problem."
ASK = "Explain your approach or ask a clarifying question. Enter to send, 'hint' if stuck."
ASK_PRACTICE = "Ask how to solve it, why a choice works, or what goes wrong otherwise. Enter to send."
ASK_OFF = "AI teaching is off. Switch it on above to ask questions."


def teaching_on() -> bool:
    return db.get_setting("teaching", "1") == "1"


def chat_inputs(ctx):
    """(send button, message box): a practice chat is closed while AI teaching is switched off, so nothing can be typed or sent."""
    practice = (ctx or {}).get("mode") == "practice"
    off = practice and models.has_ai() and not teaching_on()
    return gr.update(interactive=not off), gr.update(interactive=not off, placeholder=ASK_OFF if off else ASK_PRACTICE if practice else ASK)


def chat_panel(ctx):
    """Practice has an AI teacher (with a switch), an interview has the interviewer: this panel is one or the other."""
    practice = (ctx or {}).get("mode") == "practice"
    return gr.update(value=head_html("AI teaching" if practice else "Interviewer")), gr.update(visible=practice and bool((ctx or {}).get("attempt_id")) and models.has_ai(), value=teaching_on())


def set_teaching(on, ctx):
    db.set_setting("teaching", "1" if on else "0")
    return chat_inputs(ctx)


def practice_feedback(description, code, diagram, chat_history, ctx, router: Router):
    """A review at the end of a practice session, in the Feedback panel. It is not a grade, and nothing is marked finished."""
    code = with_diagram(code, diagram)
    starter = (ctx.get("starters") or {}).get(ctx.get("lang", "java"), "")
    if not any(m["role"] == "user" for m in chat_history) and (not code.strip() or code.strip() == starter.strip()):
        yield "There is nothing to review yet. Write some code, or ask the coach something, then ask for feedback."
        return
    db.touch(ctx["attempt_id"], code)
    rated = ctx.get("type") in design.KINDS  # a design has no tests, so a good enough review is what counts it as done
    try:
        review = ""
        for review in router.get(models.grader_for(ctx["model"])).practice_review(description + db.judge_note(ctx["attempt_id"], code), chat_history, code, rated=rated):
            yield db.unfence(design.split_score(review)[0] if rated else review)
        score = design.split_score(review)[1] if rated else None
        if score:
            first = design.record(ctx["type"], ctx["topic"], score)
            yield db.unfence(design.split_score(review)[0]) + f"\n\n**Score: {score} of 5.**" + (" This design now counts as done." if first else "" if score >= design.BAR else f" A {design.BAR} counts it as done.")
    except APIError as e:
        yield f"**The review could not be written.** Your work is saved.\n\n{e}"


def interviewer_tools(code: str, ctx) -> agent.Tools:
    """What the agentic interviewer can look at: this candidate's code, tests and verdicts, and the clock."""
    problem = db.get_problem(ctx["problem_id"]) if ctx.get("problem_id") else None

    def submissions() -> str:
        return db.judge_note(ctx["attempt_id"], code).strip() or "Nothing has been submitted yet."

    def time_left() -> str:
        if not ctx.get("deadline"):
            return "This interview is not timed."
        return f"{max(0, round((ctx['deadline'] - time.time()) / 60))} of {ctx['minutes']} minutes left."

    tools: agent.Tools = {
        "get_submissions": ("The platform's verdicts on the candidate's submissions so far (Accepted, Wrong Answer, Compile error ...).", {}, submissions),
        "time_left": ("Minutes left in this timed interview.", {}, time_left),
    }
    lang = ctx.get("lang", "java")
    if ctx["type"] == "coding" and problem and (lang == "java" or bank.slug_of(ctx)):  # the stored test cases are Java, except a bank problem's, which are plain values
        tools["run_tests"] = ("Run the candidate's current code on the test cases they can see. Returns the pass/fail output.", {}, lambda: run_solution(code, problem["tests"] or "", ctx, lang))
    return tools


def send_and_record(code, previous_code, chat_history, chat_display, ctx, diagram="", *, router: Router, tts, silent):
    if ctx.get("deadline") and time.time() > ctx["deadline"]:
        chat_display.append([None, "Time is up. The interview ends now and is graded."])
        yield chat_history, chat_display, previous_code, b""
        return
    if is_closed(ctx):
        chat_display.append([None, CLOSED])
        yield chat_history, chat_display, previous_code, b""
        return
    raw_code, code = code, with_diagram(code, diagram)
    before = len(chat_history)
    if code != previous_code and code.strip():
        db.add_submission(ctx["attempt_id"], code)
    db.touch(ctx["attempt_id"], code)
    try:
        llm = router.get(ctx.get("chat_model") or ctx["model"])
    except APIError as e:
        db.save_messages(ctx["attempt_id"], chat_history)
        chat_display.append([None, str(e)])
        yield chat_history, chat_display, previous_code, b""
        return
    if ctx.get("mode") == "practice":  # a lesson only in practice, never in a graded interview; read each turn, so the switch works mid-conversation
        if not teaching_on() and models.has_ai():  # the teacher is switched off: no model call, just say so
            chat_display.append([None, TEACH_OFF])
            yield chat_history, chat_display, previous_code, b""
            return
        chat_history[:] = with_teaching(chat_history, True)
    tools = interviewer_tools(raw_code, ctx) if db.get_setting("agent.enabled", "1") == "1" and agent.usable(llm, chat_history) else None
    try:
        yield from send_request(code, previous_code, chat_history, chat_display, llm, tts, silent, tools)
    finally:
        if len(chat_history) != before:
            db.save_messages(ctx["attempt_id"], chat_history)


def timing_note(ctx) -> str:
    if not ctx.get("deadline"):
        return ""
    used = (time.time() - ctx["deadline"]) / 60 + ctx["minutes"]
    if used >= ctx["minutes"]:
        return f"\n\nThis was a timed interview of {ctx['minutes']} minutes and the candidate ran out of time. Grade what was finished; unfinished work is a failure."
    return f"\n\nThis was a timed interview of {ctx['minutes']} minutes. The candidate finished in {max(1, round(used))} minutes."


def clip(text: str, size: int = 6000) -> str:
    return text if len(text) <= size else text[: size // 3] + "\n[...]\n" + text[-size * 2 // 3:]


def transcript_of(history) -> str:
    lines = []
    for m in history:
        if m["role"] == "system":
            continue
        who, text = ("Interviewer", m["content"]) if m["role"] == "assistant" else ("Candidate", m["content"].split(CODE_MARK)[0])
        lines.append(f"{who}: {text.strip()}")
    return clip("\n".join(lines)) or "(no messages)"


def interview_sections(ctx, code, chat_history) -> Tuple[str, int, set]:
    """Everything the grader needs about every problem of a multi-problem interview: what was asked, how the candidate
    worked with the interviewer, what the judge said about each submission, and the code they ended with."""
    rows = db.query("SELECT * FROM attempts WHERE interview_id = ? ORDER BY id", ctx["interview_id"])
    now, parts, types = time.time(), [], set()
    for i, a in enumerate(rows, 1):
        p = db.get_problem(a["problem_id"])
        live = a["id"] == ctx["attempt_id"]
        history = chat_history if live else [{"role": m["role"], "content": m["content"]} for m in db.query("SELECT role, content FROM messages WHERE attempt_id = ? ORDER BY id", a["id"])]
        last = db.query("SELECT code FROM submissions WHERE attempt_id = ? ORDER BY id DESC LIMIT 1", a["id"])
        final = code if live else (a["code"] or (last[0]["code"] if last else ""))
        spent = round(((rows[i]["started_at"] if i < len(rows) else now) - a["started_at"]) / 60)
        types.add(p["type"])
        parts.append(f"=== PROBLEM {i} of {ctx['planned']}: {p['title']} ({TYPE_NAMES.get(p['type'], p['type'])}, {p['difficulty']}), about {max(1, spent)} min on it ===\n"
                     f"{clip(p['statement'], 1500)}{db.judge_note(a['id'], final)}\n\nTRANSCRIPT:\n{transcript_of(history)}\n\nFINAL CODE/NOTES:\n{clip(final) or '(nothing written)'}")
    for i in range(len(rows) + 1, ctx["planned"] + 1):
        parts.append(f"=== PROBLEM {i} of {ctx['planned']}: never started ===")
    head = f"INTERVIEW: {ctx['planned']} problems planned, {len(rows)} attempted, {ctx['minutes']} minutes allowed."
    return head + timing_note(ctx) + "\n\n" + "\n\n".join(parts), len(rows), types


TYPE_NAMES = {v: k for k, v in interview_types}


def finish_interview(description, code, previous_code, chat_history, ctx, diagram="", *, router: Router):
    if is_closed(ctx):
        yield f"**This interview was closed**, so it was not graded.\n\n{CLOSED}"
        return
    code = with_diagram(code, diagram)
    if code != previous_code and code.strip():  # written but never sent: still a submission, and still graded
        db.add_submission(ctx["attempt_id"], code)
        chat_history.append({"role": "user", "content": "(final code, submitted on finish)" + CODE_MARK + code})
    db.save_messages(ctx["attempt_id"], chat_history)
    db.touch(ctx["attempt_id"], code)
    graded = any(m["role"] == "user" for m in chat_history)
    grader = models.grader_for(ctx["model"])
    group = ctx.get("planned", 1) > 1
    if group:
        sections, attempted, types = interview_sections(ctx, code, chat_history)
        graded = True
    feedback = ""
    try:
        if group:
            stream = router.get(grader).grade_interview(sections, types.pop() if len(types) == 1 else "custom", ctx["planned"])
        else:
            stream = router.get(grader).end_interview(description + timing_note(ctx) + db.judge_note(ctx["attempt_id"], code), chat_history, ctx["type"], code=code)
        for feedback in stream:
            feedback = db.unfence(feedback)
            yield feedback
    except APIError as e:
        yield f"**Grading failed**, so this attempt has no score. Your chat and code are saved in History.\n\n{e}"
        return
    if graded:
        feedback += f"\n\n---\nGraded by {models.label(grader)}"
        yield feedback
    overall = db.parse_score(feedback) if graded else None
    if group:
        per = {int(n): float(v) for n, v in re.findall(r"^\W*PROBLEM\s+(\d+)\W+([1-5](?:\.\d+)?)\s*/\s*5", feedback, re.M | re.I)}
        for i, a in enumerate(db.query("SELECT id FROM attempts WHERE interview_id = ? ORDER BY id", ctx["interview_id"]), 1):
            db.finish_attempt(a["id"], feedback, per.get(i, overall))
    else:
        db.finish_attempt(ctx["attempt_id"], feedback, overall)
    if ctx.get("interview_id"):
        db.finish_interview_row(ctx["interview_id"], feedback, overall)


def verdict_of(output: str) -> str:
    """What Submit records. Empty when nothing was judged (no runner, no tests), so that is not kept as a result."""
    m = re.search(r"^(\d+)/(\d+) tests passed", output, re.M)
    score = f" {m[1]}/{m[2]}" if m else ""
    if m and m[1] == m[2]:
        return "Accepted" + score
    if "Compilation failed" in output or "Your code compiles, but" in output:
        return "Compile error"
    if re.search(r"OutOfMemoryError|\bMemoryError\b|std::bad_alloc|heap out of memory", output):
        return "Memory limit exceeded" + score
    if re.search(r"^TIMEOUT\b|took longer than|Infinite loop", output, re.M):
        return "Time limit exceeded"
    if re.search(r"^ERROR  Test|Exception in thread|StackOverflowError|segmentation fault|Traceback \(most recent", output, re.M):
        return "Runtime error" + score
    return "Wrong answer" + score if m else ""


def unfinished_case(tests: str) -> str:
    """A message if a test case has no input or no expected value, so Run tests says why instead of skipping it."""
    for n, (call, expected) in enumerate(runner.parse_tests(tests), 1):
        if not call or not expected:
            return f"Test case {n} is empty. Fill in its {'input' if not call else 'expected value'}, or delete it with the x."
    return ""


def run_solution(code, tests, ctx, lang="java"):
    if message := unfinished_case(tests):
        return message
    slug = bank.slug_of(ctx)
    return bank.run(code, tests, slug, lang) if slug else runlang.run_tests(code, tests, lang)


def submit_solution(code, tests, ctx, lang="java"):
    slug = bank.slug_of(ctx)  # a problem from the bank is judged on all its tests, not just the ones in the box
    output = bank.submit(code, slug, lang) if slug else runlang.run_tests(code, tests, lang)
    verdict = verdict_of(output)
    if not verdict:
        return output
    db.add_submission(ctx["attempt_id"], code, verdict, lang)
    return f"{verdict}   (saved to History)\n\n{output}"


def solution_judge(ctx, lang):
    """How to test a written solution for this problem: code -> (verdict, output). None when there is nothing that can run it."""
    if not (ctx or {}).get("problem_id"):
        return None
    slug = bank.slug_of(ctx)
    tests = db.get_problem(ctx["problem_id"])["tests"] or ""
    if not slug and not (lang == "java" and runner.parse_tests(tests)):  # stored tests of other problems are written in Java
        return None

    def judge(code):
        output = bank.submit(code, slug, lang) if slug else runlang.run_tests(code, tests, lang)
        return verdict_of(output), output

    return judge


def remember_tests(tests, ctx):
    # a bank problem's cases are plain values that fit every language; the others are written in one, and are stored for Java only
    if ctx.get("attempt_id") and (bank.slug_of(ctx) or ctx.get("lang", "java") == "java"):
        db.save_tests(ctx["problem_id"], tests)


def starter_of(ctx, router: Router):
    lang = ctx.get("lang", "java")
    return starter_text(ctx, lang, db.get_problem(ctx["problem_id"])["statement"], router.maybe(ctx["model"]) if lang != "java" else None)


def generate_tests(description, code, existing, ctx, lang, router: Router):
    """Append AI-written test cases to the ones already in the box. Uses the grading model: small models get expected values wrong."""
    slug = bank.slug_of(ctx)
    if slug:
        return existing, f"This problem comes with {bank.get(slug)['ntests']} test cases, so none need generating. Run tests uses the ones shown here (you can add your own), and Submit runs all of them."
    try:
        reply = "".join(router.get(models.grader_for(ctx["model"])).get_text(runner.test_prompt(description, code, lang), stream=False, max_tokens=900))
    except APIError as e:
        return existing, f"Could not generate test cases: {e}"
    tests = runner.parse_tests(existing)
    new = [t for t in runner.parse_tests(reply) if t not in tests]
    if not new:
        return existing, "The model didn't return any new test cases. Try again, or write one yourself."
    text = "\n".join(f"{call}{runner.SEP}{expected}" for call, expected in tests + new)
    return text, f"Added {len(new)} test cases. They are AI-written, so if one looks wrong, check its expected value (you can edit it)."


def result_html(output: str) -> str:
    """Test and compiler output, with success in green, failure in red and warnings in amber."""
    if not output:
        return '<p class="cases-empty">Run or submit your code to see the result here.</p>'
    tones = (
        ("ok", r"(PASS\b|Accepted|Compiled successfully|Added \d+ test)"),
        ("bad", r"(FAIL\b|ERROR\b|Runtime error|Wrong answer|Compile error|Compilation failed|Your code compiles, but|Could not|.*Exception\b|.*error:)"),
        ("warn", r"(TIMEOUT\b|Time limit exceeded|Memory limit exceeded|Stopped after|\s*took longer|No test cases|No JDK|The model didn't|.*warning:)"),
    )
    lines = []
    for line in output.split("\n"):
        tone = next((t for t, p in tones if re.match(p, line)), "")
        m = re.match(r"(\d+)/(\d+) tests passed", line)
        if m:
            tone = "ok" if m[1] == m[2] else "bad"
        lines.append(f'<span class="{tone}">{html.escape(line)}</span>' if tone else html.escape(line))
    return '<pre class="run">' + "\n".join(lines) + "</pre>"


def _light(kind: str, label: str, glyph: str) -> str:
    svg = f'<svg viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><path d="{glyph}"/></svg>'
    return f'<button type="button" class="light {kind}" aria-label="{label}" title="{label}">{svg}</button>'


def head_html(title: str) -> str:
    lights = "".join((_light("close", f"Close {title}", "M2.5 2.5l5 5M7.5 2.5l-5 5"), _light("min", f"Minimize {title}", "M2 5h6"), _light("full", f"Full screen {title}", "M3 7l4-4M3.5 3H7v3.5")))
    return f'<div class="panel-head" title="Drag to move this panel"><span class="lights">{lights}</span><span class="panel-title">{title}</span><i aria-hidden="true"></i></div>'


def panel_head(title: str):
    """Title bar with Mac-style close, minimize and full-screen buttons (layout.js handles the clicks)."""
    return gr.HTML(head_html(title))


IDE_SHELL = """<div id="ide_shell">
  <aside id="ide_files" aria-label="Files"><div class="ide-files-head"><span>Files</span><button type="button" id="ide_new" title="New file" aria-label="New file">+</button></div><ul id="ide_filelist"></ul></aside>
  <div id="ide_main"><div id="ide_tabs" role="tablist"></div><div id="monaco"></div>
    <div id="ide_status"><span id="ide_pos">Ln 1, Col 1</span><span id="ide_info"></span></div></div></div>"""


def change_code_area(interview_type: str, lang: str = "java") -> Tuple[str, str]:
    """Editor caption and Monaco language for the interview type (and, for the code interviews, the chosen language)."""
    if code_langs(interview_type) and lang != "java":
        what = "Your solution" if interview_type == "coding" else "Classes / interfaces / code"
        return f"{what} ({langs.label(lang)}). It is sent with your next chat message.", langs.monaco(lang)
    return {
        "coding": ("Your solution (Java). It is sent with your next chat message.", "java"),
        "lld": ("Classes / interfaces / code (Java). It is sent with your next chat message.", "java"),
        "sql": ("Your query. It is sent with your next chat message.", "sql"),
        "system_design": ("Notes: requirements, estimates, APIs. Sent with your next message, together with your diagram.", "markdown"),
    }.get(interview_type, ("Your notes. They are sent with your next chat message.", "markdown"))


def start_attempt(ctx, description, lang, router: Router):
    """begin_attempt, in the language chosen in the editor; also hands back the language, which a resumed attempt may have changed."""
    *result, = begin_attempt({**ctx, "lang": lang}, description, router)
    return (*result, result[0]["lang"])


def lang_parts(lang: str, interview_type: str):
    """What changes with the language: editor caption, Monaco language, whether the multi-file IDE view applies (LLD, in any language), and the hints."""
    lang = langs.norm(lang) if code_langs(interview_type) else "java"
    label, monaco = change_code_area(interview_type, lang)
    info, hint = langs.DEBUG_HINT[lang]
    return label, monaco, "ide" if interview_type == "lld" else "", gr.update(info=info, placeholder=hint), langs.EXAMPLES[lang]


def language_ui(lang, ctx):
    label, monaco, mode, debug_hint, example = lang_parts(lang, ctx["type"])
    return label, monaco, mode, debug_hint, gr.update(placeholder=example)


def switch_language(lang, code, tests, ctx, history, description, router: Router):
    """The language dropdown. Each language keeps its own draft, so switching back and forth loses nothing."""
    lang, old = langs.norm(lang), ctx.get("lang", "java")
    if lang == old or not ctx.get("attempt_id"):
        return [gr.update()] * 10
    drafts = {**ctx.get("drafts", {}), old: {"code": code, "tests": tests}}
    starters = dict(ctx.get("starters", {}))
    if lang not in starters:
        starters[lang] = starter_text({**ctx, "starters": starters}, lang, description, router.maybe(ctx["model"]))
    draft = drafts.get(lang)
    java_tests = db.get_problem(ctx["problem_id"])["tests"]
    new_tests = tests if bank.slug_of(ctx) else draft["tests"] if draft else java_tests if lang == "java" else ""
    ctx = {**ctx, "lang": lang, "drafts": drafts, "starters": starters}
    db.set_lang(ctx["attempt_id"], lang)
    db.set_setting("code.lang", lang)
    label, monaco, mode, debug_hint, example = lang_parts(lang, ctx["type"])
    return (ctx, draft["code"] if draft else starters[lang], starters[lang], gr.update(value=new_tests, placeholder=example),
            label, monaco, mode, debug_hint, with_language(history, lang), gr.update())


def _icon(paths: str) -> str:
    return f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{paths}</svg>'


MD_TOOLS = (  # (what mdbar.js does, its name, its drawing); None is a divider
    ("heading", "Heading", '<path d="M6 5v14M18 5v14M6 12h12"/>'),
    ("bold", "Bold (Ctrl+B)", '<path d="M7 5h6a3.5 3.5 0 0 1 0 7H7zM7 12h7a3.5 3.5 0 0 1 0 7H7z" stroke-width="2.6"/>'),
    ("italic", "Italic (Ctrl+I)", '<path d="M19 5h-9M14 19H5M15 5L9 19"/>'),
    ("inline", "Inline code", '<path d="M8 7l-5 5 5 5M16 7l5 5-5 5M14 5l-4 14"/>'),
    ("link", "Link (Ctrl+K)", '<path d="M10 14a4 4 0 0 0 6 .5l3-3a4 4 0 0 0-5.7-5.7l-1.5 1.5M14 10a4 4 0 0 0-6-.5l-3 3a4 4 0 0 0 5.700 5.700l1.5-1.5"/>'),
    None,
    ("list", "Bulleted list", '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>'),
    ("numbers", "Numbered list", '<path d="M10 6h10M10 12h10M10 18h10M4 4h1v4M4 8h2M4 14h2l-2 4h2"/>'),
    ("tasks", "Checklist", '<path d="M11 6h9M11 12h9M11 18h9M3 6l1.5 1.5L7 5M3 12l1.5 1.5L7 11M3 18l1.5 1.5L7 17"/>'),
    ("quote", "Quote", '<path d="M4 5v14M9 8h11M9 12h11M9 16h7"/>'),
    None,
    ("image", "Picture", '<path d="M20 11.500l-8 8a5 5 0 0 1-7-7l8.500-8.500a3.300 3.300 0 0 1 4.700 4.700l-8.500 8.500a1.700 1.700 0 0 1-2.400-2.400l7.700-7.700"/>'),
    ("table", "Table", '<path d="M4 4h16v16H4zM4 10h16M4 15h16M10 4v16"/>'),
    ("code", "Code block", '<path d="M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM10 9l-3 3 3 3M14 9l3 3-3 3"/>'),
    ("mycode", "Insert the code from my editor", '<path d="M12 3v11M8 10l4 4 4-4M4 17v3h16v-3"/>'),
    None,
    ("preview", "Preview", '<path d="M2 12s3.500-6 10-6 10 6 10 6-3.500 6-10 6-10-6-10-6z"/><circle cx="12" cy="12" r="2.500"/>'),
)
MD_BAR = ('<div id="md_bar" role="toolbar" aria-label="Formatting">' + "".join(
    f'<button type="button" data-md="{tool[0]}" title="{tool[1]}" aria-label="{tool[1]}">{_icon(tool[2])}</button>' if tool else '<i></i>'
    for tool in MD_TOOLS) + '<span class="md-msg" role="status"></span></div>')


def get_problem_solving_ui(
    demo: gr.Blocks, router: Router, tts: TTSManager, stt: STTManager, default_audio_params: Dict[str, Any], audio_output: gr.Audio
) -> gr.Tab:
    """
    Create the problem-solving UI for the interview application.

    Args:
        router (Router): Picks the LLM for each interview type.
        tts (TTSManager): TTS manager instance.
        stt (STTManager): STT manager instance.
        default_audio_params (Dict[str, Any]): Default audio parameters.
        audio_output (gr.Audio): Gradio audio output component.

    Returns:
        gr.Tab: Gradio tab containing the problem-solving UI.
    """
    send_request_partial = partial(send_and_record, router=router, tts=tts, silent=bool(os.getenv("SILENT")) or not tts.status)

    with gr.Tab("Interview", render=False, elem_id=f"tab") as problem_tab:
        if os.getenv("IS_DEMO"):
            gr.Markdown(DEMO_MESSAGE)
        chat_history = gr.State([])
        previous_code = gr.State("")
        start_time = gr.State(None)
        ctx = gr.State({})
        replay_id = gr.State(None)
        resume_id = gr.State(None)
        with gr.Column(elem_id="interview_home"):
            gr.HTML('<div id="resume_card" hidden><div><span></span><a class="cta" href="#session"></a></div><p role="status"></p></div>')
            hi_markdown = gr.Markdown(
                HOME_HEADING, elem_id="interview_head"
            )

            # UI components for interview settings
            with gr.Row(elem_id="iv_cols"):
                with gr.Column(scale=3, min_width=420, elem_id="iv_main"):
                    with gr.Column(elem_classes=["iv-card"]):
                        step_head(1, "What kind of interview?")
                        interview_type_select = gr.Radio(
                            show_label=False, container=False, choices=[RANDOM_CHOICE] + interview_types, value=db.RANDOM, elem_id="interview_type_select",
                        )
                    with gr.Column(elem_classes=["iv-card"]):
                        step_head(2, "How hard?")
                        difficulty_select = gr.Radio(
                            show_label=False, container=False, choices=[RANDOM_CHOICE, "Easy", "Medium", "Hard"], value=db.RANDOM, elem_id="difficulty_select",
                        )
                    with gr.Column(elem_classes=["iv-card"]):
                        step_head(3, "Which topics? Pick one or several, or type your own")
                        topic_select = gr.Dropdown(
                            show_label=False, container=False, choices=topic_choices(db.RANDOM), value=[db.RANDOM], multiselect=True, allow_custom_value=True, elem_id="topic_select",
                        )
                with gr.Column(scale=2, min_width=300, elem_classes=["iv-card"], elem_id="iv_side"):
                    step_head(4, "Anything specific? (optional)")
                    requirements = gr.Textbox(
                        label="Requirements",
                        show_label=False,
                        placeholder="Extra requirements, a target company, or paste a job description.",
                        container=False,
                        lines=5,
                        elem_id=f"requirements",
                    )
                    with gr.Row(equal_height=True, elem_id="timer_row"):
                        timed = gr.Checkbox(label="Timed simulation", value=False, elem_id="timed", scale=1)
                        minutes = gr.Slider(5, 180, value=45, step=5, label="Minutes", visible=False, elem_id="minutes", scale=2)
                    count_select = gr.Dropdown(
                        label="Problems in this interview", choices=[("Random (1 to 3)", "random"), ("1", "1"), ("2", "2"), ("3", "3"), ("4", "4"), ("5", "5")],
                        value="1", visible=False, elem_id="count_select",
                    )
                    timed_note = gr.Markdown(
                        "One clock covers every problem. The interview ends and is graded as a whole when the clock hits zero, or when you finish it yourself. In an LLD simulation the interviewer is replaced by a limited assistant: it explains the problem and shows small language examples, nothing more.",
                        visible=False, elem_id="timed_note",
                    )
                    with gr.Accordion("Attach a resume (for Resume grill)", open=False, elem_id="iv_resume"):
                        resume_file = gr.File(
                            label="PDF, MD or TXT. You can also drop it in the resume/ folder.",
                            file_types=[".pdf", ".md", ".txt"],
                            type="filepath",
                            height=110,
                        )
                    start_btn = gr.Button("Generate a problem", variant="primary", elem_id=f"start_btn")

        with gr.Column(elem_id="interview_session"):
            gr.HTML('<div id="preparing" role="status"><i class="spin" aria-hidden="true"></i><b>Preparing your problem</b><span>Writing it and setting up your workspace.</span></div>')
            # Workspace: four panels in a grid. ui/assets/layout.js makes them resizable and movable.
            with gr.Column(visible=False) as feedback_acc:
                with gr.Accordion("Feedback", open=True):
                    interview_time = gr.Markdown()
                    feedback = gr.Markdown(elem_id=f"feedback", line_breaks=True)

            with gr.Row(elem_id="session_bar"):
                next_btn = gr.Button("Next problem", size="sm", interactive=False, visible=False, elem_id="next_btn", min_width=80, scale=0)
                review_btn = gr.Button("Get feedback", size="sm", visible=False, elem_id="review_btn", min_width=80, scale=0)
                exit_btn = gr.Button("Save and exit", size="sm", visible=False, elem_id="exit_btn", min_width=80, scale=0)
                end_btn = gr.Button("End the interview", size="sm", interactive=False, variant="stop", elem_id="end_btn", min_width=80, scale=0)

            with gr.Column(visible=False, elem_id="post_editor") as post_editor:
                share_title = gr.Textbox(placeholder="Title of your solution", show_label=False, container=False, max_lines=1,
                                         max_length=community.MAX_TITLE, elem_id="post_title")
                gr.HTML(MD_BAR)
                share_body = gr.Textbox(show_label=False, container=False, lines=18, max_lines=18, max_length=community.MAX_BODY, elem_id="share_notes",
                                        placeholder="Explain your approach, with the solution in a code block")
                gr.HTML('<div id="post_monaco"></div>', elem_id="post_monaco_host")
                share_preview = gr.HTML(elem_id="share_preview")
                preview_go = gr.Button(elem_id="preview_go", elem_classes=["offscreen"])
                with gr.Row(elem_id="post_foot"):
                    editor_status = gr.Markdown("Everyone using this app can see what you share. One code block must pass all tests.", elem_id="post_note")
                    close_btn = gr.Button("Close", size="sm", scale=0, min_width=90, elem_id="post_close")
                    share_btn = gr.Button("Share", size="sm", variant="primary", scale=0, min_width=130)

            with gr.Column(visible=False, elem_id="ide") as solution_acc:
                with gr.Column(elem_id="panel_problem", min_width=0):
                    panel_head("Problem")
                    with gr.Tabs(elem_id="problem_tabs") as problem_tabset:
                        with gr.Tab("Description", id="description"):
                            problem_meta = gr.HTML(elem_id="problem_meta")
                            description = gr.Markdown(elem_id=f"problem_description", line_breaks=True)
                            problem_extra = gr.HTML(elem_id="problem_extra")
                            with gr.Row(elem_id="problem_actions") as problem_actions:
                                save_problem_btn = gr.Button("Save problem", size="sm", elem_id="save_problem_btn", scale=0, min_width=130)
                                list_btn = gr.HTML(elem_id="problem_list_btn")
                        with gr.Tab("Solutions", id="solutions") as solutions_tab:
                            solutions_view = gr.HTML(elem_id="solutions_view")
                            solutions_btn = gr.Button("Show solutions", size="sm", visible=False, scale=0, min_width=150)
                        with gr.Tab("Community", id="community") as community_tab:
                            community_none = gr.Markdown("Community solutions are shared on problem-bank problems in practice mode.")
                            with gr.Column(visible=False) as community_acc:
                                community_view = gr.HTML(elem_id="community_view")
                                community_btn = gr.Button("Show community solutions", size="sm", scale=0, min_width=220)
                                with gr.Row():
                                    write_btn = gr.Button("Write a solution", size="sm", variant="primary", scale=0, min_width=150)
                                    edit_btn = gr.Button("Edit my post", size="sm", visible=False, scale=0, min_width=130)
                                    delete_btn = gr.Button("Delete my post", size="sm", visible=False, scale=0, min_width=130, elem_id="delete_post")
                                share_status = gr.Markdown()
                                post_key = gr.State("")
                        with gr.Tab("Submissions", id="submissions"):
                            submissions_view = gr.HTML(elem_id="submissions_view")

                with gr.Column(elem_id="panel_code", min_width=0):
                    panel_head("Code")
                    with gr.Column(visible=False) as canvas_acc:
                        gr.HTML('<div id="drawio"></div>')
                    diagram_xml = gr.Textbox(show_label=False, container=False, elem_id="diagram_xml", elem_classes=["offscreen"])
                    with gr.Row(elem_id="code_bar"):
                        code_label = gr.Markdown(change_code_area("coding")[0], elem_id="code_label")
                        lang_select = gr.Dropdown(langs.CHOICES, value="java", show_label=False, container=False, interactive=False, visible=False,
                                                  elem_id="lang_select", scale=0, min_width=130, filterable=False)
                        format_btn = gr.Button("Format code", size="sm", elem_id="format_btn", scale=0, min_width=0)
                        reset_btn = gr.Button("Reset code", size="sm", elem_id="reset_btn", scale=0, min_width=0)
                    gr.HTML(IDE_SHELL, elem_id="monaco_host")
                    code = gr.Textbox(show_label=False, container=False, lines=25, max_lines=25, elem_id="code")
                    deadline = gr.Textbox("", show_label=False, container=False, elem_id="deadline", elem_classes=["offscreen"])
                    session_state = gr.Textbox("", show_label=False, container=False, elem_id="session_state", elem_classes=["offscreen"])
                    session_mode = gr.Textbox("", show_label=False, container=False, elem_id="session_mode", elem_classes=["offscreen"])  # "practice" or "interview": only an interview needs protecting
                    attempt_ref = gr.Textbox("", show_label=False, container=False, elem_id="attempt_ref", elem_classes=["offscreen"])  # the open attempt, so a reload can reopen it
                    code_lang = gr.Textbox("java", show_label=False, container=False, elem_id="code_lang", elem_classes=["offscreen"])
                    code_mode = gr.Textbox("", show_label=False, container=False, elem_id="code_mode", elem_classes=["offscreen"])

                with gr.Column(visible=False, elem_id="panel_console", min_width=0) as run_acc:
                    panel_head("Tests")
                    with gr.Row(elem_id="run_bar"):
                        play_btn = gr.Button("Run", size="sm", variant="primary", min_width=80, elem_id="play_btn")
                        run_btn = gr.Button("Run tests", size="sm", min_width=80, elem_id="run_tests_btn")
                        submit_btn = gr.Button("Submit", size="sm", variant="primary", min_width=80, elem_id="submit_btn")
                        compile_btn = gr.Button("Compile", size="sm", min_width=80)
                        tests_btn = gr.Button("Generate test cases", size="sm", min_width=80, elem_id="gen_tests_btn")
                    with gr.Tabs(elem_id="console_tabs") as console_tabs:
                        with gr.Tab("Testcase", id="cases"):
                            gr.HTML('<div id="cases_root" class="cases"></div>')  # drawn by cases.js from the box below
                            with gr.Accordion("Edit as text", open=False):
                                tests_box = gr.Textbox(
                                    show_label=False,
                                    info="One per line:  call => expected",
                                    placeholder="twoSum(new int[]{2,7,11,15}, 9) => new int[]{0,1}",
                                    lines=5,
                                    max_lines=15,
                                    elem_id="tests_box",
                                )
                        with gr.Tab("Result", id="result"):
                            run_output = gr.Textbox(show_label=False, placeholder="Run or submit your code to see the result here.", interactive=False, elem_id="run_output", elem_classes=["offscreen"])
                            run_view = gr.HTML(result_html(""), elem_id="run_view")
                        with gr.Tab("Debug", id="debug"):
                            debug_box = gr.Textbox(
                                show_label=False,
                                info="Java statements to run against your code. Print whatever you want to inspect.",
                                placeholder='var s = new Solution();\nSystem.out.println(s.yourMethod(...));',
                                lines=4,
                                max_lines=15,
                                elem_id="debug_box",
                            )
                            debug_btn = gr.Button("Run", size="sm")
                        with gr.Tab("IDE", id="ide_tab", visible=False):  # hidden for now: opening an IDE needs a better way than the Mac-only buttons / the zip round trip
                            template = gr.Radio(workspace.TEMPLATES, value="Java", show_label=False)
                            with gr.Row():
                                if workspace.local():  # the app is on this Mac: it opens the IDE here
                                    vscode_btn = gr.Button("Open in VS Code", size="sm", min_width=80)
                                    idea_btn = gr.Button("Open in IntelliJ", size="sm", min_width=80)
                                    pull_btn = gr.Button("Pull code back", size="sm", min_width=80)
                                    ide_buttons = [vscode_btn, idea_btn, pull_btn]
                                else:  # the app is on a server: the project goes to the browser as a zip, and comes back as one
                                    download_btn = gr.Button("Download project", size="sm", min_width=80)
                                    upload_btn = gr.UploadButton("Upload it back", file_types=[".zip"], size="sm", min_width=80)
                                    download_url = gr.Textbox(visible=False)
                                    ide_buttons = [download_btn, upload_btn]
                            if not workspace.local():
                                gr.HTML('<p class="ide-note">Download the project, open the folder in VS Code or IntelliJ on your computer, then zip the folder and upload it back to bring your code into the editor.</p>')

                with gr.Column(elem_id="panel_chat", min_width=0):
                    chat_head = panel_head("Interviewer")
                    teach = gr.Checkbox(label="AI teaching", value=True, visible=False, elem_id="teach_toggle", container=False,
                                        info="Explains how to solve it, why, and what goes wrong otherwise.")
                    chat = gr.Chatbot(label="Chat", show_label=False, show_share_button=False, elem_id=f"chat")
                    msg = gr.Textbox(
                        show_label=False,
                        placeholder=ASK,
                        lines=3,
                        max_lines=3,  # equal to lines: turns off gradio autosize so the drag handle sticks
                        elem_id="msg",
                    )
                    with gr.Row(elem_id="chat_bar"):
                        send_btn = gr.Button("Send", size="sm", elem_id="send_btn", min_width=80)
                    audio_input = gr.Audio(interactive=False, **default_audio_params, elem_id=f"audio_input", visible=stt.status)
                    audio_buffer = gr.State(np.array([], dtype=np.int16))
                    audio_to_transcribe = gr.State(np.array([], dtype=np.int16))

        # Event handlers
        def start_timer():
            return time.time()

        def get_duration_string(start_time):
            if start_time is None:
                duration_str = ""
            else:
                duration = int(time.time() - start_time)
                minutes, seconds = divmod(duration, 60)
                duration_str = f"Interview duration: {minutes} minutes, {seconds} seconds"
            return duration_str

        needs_attempt = [send_btn, msg, reset_btn, format_btn, play_btn, run_btn, submit_btn, compile_btn, tests_btn, debug_btn, *ide_buttons]

        def open_workspace(c):
            """Show the workspace before the model starts writing, so the question streams into it."""
            kind = dict((v, k) for k, v in interview_types)[c["type"]]
            chosen = langs.norm(db.get_setting("code.lang", "java")) if code_langs(c["type"]) else "java"
            label, lang = change_code_area(c["type"], chosen)
            known = stored_statement(c)
            wait = "Loading your code..." if known else "Your starter code will appear here as soon as the question is ready."
            placeholder = f"{langs.LANGS[chosen]['comment']} {wait}" if code_langs(c["type"]) else ""
            saved_chat = [[None, greeting(c)]]
            if c.get("resume"):  # an unfinished attempt reopens with its conversation, not the greeting that is swapped out a moment later
                from ui.history import chat_of
                saved_chat += chat_of(c["resume"])
            info, hint = langs.DEBUG_HINT[chosen]
            practice = c.get("mode") == "practice"
            more = c.get("planned", 1) > c.get("index", 1)
            tags = ["Practice"] if practice else [f"Problem {c['index']} of {c['planned']}"] if c.get("planned", 1) > 1 else []
            return (
                gr.update(value="Generate a problem"),
                None,
                gr.update(value=db.RANDOM, interactive=True),
                gr.update(value=db.RANDOM, interactive=True),
                gr.update(choices=topic_choices(db.RANDOM), value=[db.RANDOM], interactive=True),
                HOME_HEADING,
                saved_chat,
                gr.update(visible=False),
                "", "", "", "", "", "", str(c.get("deadline") or ""),  # the clock of a multi-problem interview keeps running
                gr.update(interactive=False, visible=not practice),
                "starting",
                gr.update(visible=True),
                meta_html(kind, c["difficulty"], models.label(c["model"]), *tags),
                known or "Connecting to the model...",
                label,
                lang,
                "ide" if c["type"] == "lld" and chosen == "java" else "",
                placeholder,
                gr.update(visible=c["type"] in ("coding", "lld")),
                gr.update(visible=c["type"] == "system_design"),
                gr.Tabs(selected="result" if c["type"] == "lld" else "cases"),
                gr.update(visible=practice),
                gr.update(visible=more and not practice, interactive=False),
                gr.update(value=chosen, visible=code_langs(c["type"]), interactive=False),
                gr.update(info=info, placeholder=hint),
                gr.update(placeholder=langs.EXAMPLES[chosen]),
                *[gr.update(interactive=False) for _ in needs_attempt],
            )

        def start_context(type_, difficulty, topic, replay, is_timed, mins, resume, count):
            return prepare_interview(type_, difficulty, topic, replay, is_timed, mins, router, resume_id=resume, count=count)

        def launch(event):
            """Open the workspace for the problem in ctx, write the problem, and begin the attempt."""
            opened = event.success(
                fn=open_workspace,
                inputs=[ctx],
                outputs=[start_btn, replay_id, interview_type_select, difficulty_select, topic_select, hi_markdown,
                         chat, feedback_acc, feedback, interview_time, tests_box, run_output, debug_box, diagram_xml, deadline, end_btn, session_state,
                         solution_acc, problem_meta, description, code_label, code_lang, code_mode, code, run_acc, canvas_acc, console_tabs,
                         exit_btn, next_btn, lang_select, debug_box, tests_box] + needs_attempt,
                queue=False,
            )
            # a side branch: gradio 4.44 does not run anything chained after a js-only step
            opened.success(fn=None, js="() => { location.hash = '#session'; }")
            generating = opened.success(
                fn=partial(generate_problem, router=router),
                inputs=[ctx, requirements, resume_file],
                outputs=[description, session_state],
                show_progress="hidden",
            )
            beginning = generating.success(
                fn=partial(start_attempt, router=router), inputs=[ctx, description, lang_select], outputs=[ctx, chat_history, code, previous_code, lang_select]
            )
            beginning.then(
                fn=lambda c, state: "" if state == "starting" and not c.get("attempt_id") else gr.update(),
                inputs=[ctx, session_state], outputs=[session_state],
            )
            beginning.success(
                fn=lambda c: (db.get_problem(c["problem_id"])["tests"] if bank.slug_of(c) or c.get("lang", "java") == "java" else "",
                              gr.update(interactive=True), gr.update(interactive=True), gr.update(interactive=True), gr.update(interactive=code_langs(c["type"])),
                              *chat_inputs(c), *[gr.update(interactive=True) for _ in needs_attempt[2:]]),
                inputs=[ctx],
                outputs=[tests_box, end_btn, audio_input, next_btn, lang_select] + needs_attempt,
            ).success(
                fn=language_ui, inputs=[lang_select, ctx], outputs=[code_label, code_lang, code_mode, debug_box, tests_box],
            ).success(
                fn=lambda c: (str(c["deadline"] or ""), "active", str(c["attempt_id"])), inputs=[ctx], outputs=[deadline, session_state, attempt_ref]
            ).success(fn=restore_chat, inputs=[ctx], outputs=[chat]).success(fn=tts.read_last_message, inputs=[chat], outputs=[audio_output])

        launch(start_btn.click(
            fn=start_context,
            inputs=[interview_type_select, difficulty_select, topic_select, replay_id, timed, minutes, resume_id, count_select],
            outputs=[ctx],
            queue=False,
        ).success(fn=start_timer, outputs=[start_time], queue=False))
        launch(next_btn.click(
            fn=partial(prepare_next, router=router),
            inputs=[ctx, chat_history, code, previous_code, diagram_xml],
            outputs=[ctx],
            queue=False,
        ))
        code.change(fn=autosave, inputs=[code, diagram_xml, ctx], queue=False, show_progress="hidden", trigger_mode="always_last")
        diagram_xml.change(fn=autosave, inputs=[code, diagram_xml, ctx], queue=False, show_progress="hidden", trigger_mode="always_last")
        exit_btn.click(fn=exit_practice, inputs=[code, diagram_xml, chat_history, ctx], outputs=[session_state], queue=False).then(
            fn=None, js="() => window.goBack()"
        )

        ctx.change(fn=lambda c: gr.update(visible=(c or {}).get("mode") == "practice" and bool((c or {}).get("attempt_id"))), inputs=[ctx], outputs=[review_btn], show_progress="hidden", queue=False)
        ctx.change(fn=chat_panel, inputs=[ctx], outputs=[chat_head, teach], show_progress="hidden", queue=False)
        # Solutions, Community and saving a problem are for studying: an interview does not show them
        ctx.change(fn=lambda c: (gr.update(visible=(c or {}).get("mode") == "practice"),) * 3 + (gr.Tabs(selected="description") if (c or {}).get("mode") != "practice" else gr.update(),),
                   inputs=[ctx], outputs=[solutions_tab, community_tab, problem_actions, problem_tabset], show_progress="hidden", queue=False)
        teach.input(fn=set_teaching, inputs=[teach, ctx], outputs=[send_btn, msg], show_progress="hidden", queue=False)
        review_btn.click(fn=lambda: gr.update(visible=True), outputs=[feedback_acc], queue=False).then(
            fn=partial(practice_feedback, router=router), inputs=[description, code, diagram_xml, chat_history, ctx], outputs=[feedback]
        ).then(fn=None, js="() => document.getElementById('feedback')?.scrollIntoView({ behavior: 'smooth', block: 'start' })")
        ctx.change(fn=lambda c: (c or {}).get("mode", ""), inputs=[ctx], outputs=[session_mode], show_progress="hidden", queue=False)
        ctx.change(fn=list_button, inputs=[ctx], outputs=[list_btn], show_progress="hidden", queue=False)
        ctx.change(fn=problem_extras, inputs=[ctx], outputs=[problem_extra], show_progress="hidden", queue=False)
        def show_solutions(c, lang):
            yield from problem_tabs.solutions(c, lang, router, starter_text(c, lang) if c.get("problem_id") else "", solution_judge(c, lang))

        def reset_solutions(c):
            panel, can_ask = problem_tabs.solutions_reset(c)
            return panel, gr.update(visible=can_ask)

        note = "Everyone using this app can see what you share. One code block must pass all tests."

        def own_post(c, lang):
            """(write button, edit button, delete button, share button) for whether you already have a post here."""
            has = bool(community.mine(c, lang))
            return gr.update(visible=not has), gr.update(visible=has), gr.update(visible=has), gr.update(value="Save changes" if has else "Share")

        def reset_post(c, lang, key):
            """Clear the community part, only when the question or language changed: a half-written post survives everything else."""
            slug = community.shared_slug(c)
            new = f"{slug}|{lang}" if slug else ""
            if new == key:
                return [gr.update()] * 13
            return [new, gr.update(visible=bool(slug)), "", "", gr.update(visible=False), "", "", note, *own_post(c, lang), gr.update(visible=not slug)]

        def write_post(c, lang, title, body, editor_code):
            if not community.shared_slug(c):
                return [gr.update()] * 3
            fresh = not (title or "").strip() and not (body or "").strip()  # otherwise carry on with the draft
            return gr.update(visible=True), community.template(lang, editor_code) if fresh else gr.update(), note

        def edit_post(c, lang):
            post = community.mine(c, lang)
            if not post:
                return [gr.update()] * 4
            return gr.update(visible=True), post["title"], post["body"], note

        def share(c, lang, title, body):
            status = community.publish(c, lang, title, body, solution_judge(c, lang))
            done = status.startswith(("Shared", "Saved"))  # a refusal keeps the editor open, with the reason beside the button
            return [gr.update(visible=not done), note if done else status, status if done else "", community.listing(c, lang), *own_post(c, lang)]

        def delete_post(c, lang):
            status = community.delete(c, lang)
            return [status, community.listing(c, lang), "", "", *own_post(c, lang)]

        post_outputs = [post_key, community_acc, community_view, share_status, post_editor, share_title, share_body, editor_status, write_btn, edit_btn, delete_btn, share_btn, community_none]
        for event in (ctx.change, lang_select.input):
            event(fn=reset_solutions, inputs=[ctx], outputs=[solutions_view, solutions_btn], show_progress="hidden", queue=False)
            event(fn=reset_post, inputs=[ctx, lang_select, post_key], outputs=post_outputs, show_progress="hidden", queue=False)
        ctx.change(fn=problem_tabs.submissions_html, inputs=[ctx], outputs=[submissions_view], show_progress="hidden", queue=False)
        solutions_btn.click(fn=show_solutions, inputs=[ctx, lang_select], outputs=[solutions_view], show_progress="minimal")
        community_btn.click(fn=community.listing, inputs=[ctx, lang_select], outputs=[community_view])
        preview_go.click(fn=community.render, inputs=[share_body], outputs=[share_preview], show_progress="hidden", queue=False)
        write_btn.click(fn=write_post, inputs=[ctx, lang_select, share_title, share_body, code], outputs=[post_editor, share_body, editor_status])
        edit_btn.click(fn=edit_post, inputs=[ctx, lang_select], outputs=[post_editor, share_title, share_body, editor_status])
        close_btn.click(fn=lambda: gr.update(visible=False), outputs=[post_editor], queue=False)
        share_btn.click(fn=share, inputs=[ctx, lang_select, share_title, share_body],
                        outputs=[post_editor, editor_status, share_status, community_view, write_btn, edit_btn, delete_btn, share_btn])
        delete_btn.click(fn=delete_post, inputs=[ctx, lang_select],
                         outputs=[share_status, community_view, share_title, share_body, write_btn, edit_btn, delete_btn, share_btn])
        save_problem_btn.click(fn=lambda c: gr.Info(saved.add_problem(c.get("problem_id"))), inputs=[ctx])
        reset_btn.click(fn=partial(starter_of, router=router), inputs=[ctx], outputs=[code])
        lang_select.input(
            fn=partial(switch_language, router=router),
            inputs=[lang_select, code, tests_box, ctx, chat_history, description],
            outputs=[ctx, code, previous_code, tests_box, code_label, code_lang, code_mode, debug_box, chat_history, lang_select],
        )
        format_btn.click(fn=None, js="() => window.formatCode && window.formatCode()")
        def show_result():
            return gr.Tabs(selected="result")

        submit_btn.click(fn=show_result, outputs=[console_tabs]).then(fn=submit_solution, inputs=[code, tests_box, ctx, lang_select], outputs=[run_output]).then(
            fn=problem_tabs.submissions_html, inputs=[ctx], outputs=[submissions_view], show_progress="hidden").then(
            fn=leave_if_solved, inputs=[run_output, code, diagram_xml, chat_history, ctx], outputs=[session_state]
        ).then(fn=None, inputs=[session_state], js="(s) => { if (s === '') setTimeout(() => window.goBack(), 1800); }")
        tests_box.change(fn=remember_tests, inputs=[tests_box, ctx])
        run_output.change(fn=result_html, inputs=[run_output], outputs=[run_view])
        if workspace.local():
            for button, app_name in ((vscode_btn, "VS Code"), (idea_btn, "IntelliJ")):
                button.click(fn=show_result, outputs=[console_tabs]).then(fn=partial(workspace.open_in, app_name), inputs=[template, description, code, ctx], outputs=[run_output])
            pull_btn.click(fn=show_result, outputs=[console_tabs]).then(fn=workspace.pull, inputs=[template, code, ctx], outputs=[code, run_output])
        else:
            download_btn.click(fn=show_result, outputs=[console_tabs]).then(fn=workspace.download, inputs=[template, description, code, ctx], outputs=[run_output, download_url]).then(
                fn=None, inputs=[download_url], js="(u) => { if (u) { const a = document.createElement('a'); a.href = u; a.download = ''; document.body.appendChild(a); a.click(); a.remove(); } }")
            upload_btn.upload(fn=show_result, outputs=[console_tabs]).then(fn=workspace.pull_zip, inputs=[upload_btn, template, code, ctx], outputs=[code, run_output])

        compile_btn.click(fn=show_result, outputs=[console_tabs]).then(fn=runlang.compile_code, inputs=[code, lang_select], outputs=[run_output])
        play_btn.click(fn=show_result, outputs=[console_tabs]).then(fn=runlang.run_project, inputs=[code, lang_select], outputs=[run_output])
        run_btn.click(fn=show_result, outputs=[console_tabs]).then(fn=run_solution, inputs=[code, tests_box, ctx, lang_select], outputs=[run_output])
        debug_btn.click(fn=show_result, outputs=[console_tabs]).then(fn=runlang.debug, inputs=[code, debug_box, lang_select], outputs=[run_output])
        writing_tests = tests_btn.click(fn=partial(generate_tests, router=router), inputs=[description, code, tests_box, ctx, lang_select], outputs=[tests_box, run_output])

        graded = end_btn.click(fn=lambda: "grading", outputs=[session_state], queue=False).then(
            fn=lambda x: add_candidate_message("Let's stop here.", x), inputs=[chat], outputs=[chat]
        ).success(
            fn=add_interviewer_message(fixed_messages["end"]),
            inputs=[chat],
            outputs=[chat],
        ).success(fn=tts.read_last_message, inputs=[chat], outputs=[audio_output]).success(
            fn=lambda: (gr.update(interactive=False), gr.update(interactive=False), ""),
            outputs=[end_btn, audio_input, deadline],
        ).success(
            fn=lambda: (gr.update(visible=True)),
            outputs=[feedback_acc],
        ).success(
            fn=partial(finish_interview, router=router), inputs=[description, code, previous_code, chat_history, ctx, diagram_xml], outputs=[feedback]
        )
        graded.success(fn=get_duration_string, inputs=[start_time], outputs=[interview_time])
        graded.then(fn=lambda: "finished", outputs=[session_state])

        def add_typed_message(text, chat):
            if not text or not text.strip():
                return "", chat
            return "", chat + [[fence_code(text.strip()), None]]

        replies = []
        for trigger in (msg.submit, send_btn.click):
            replies.append(trigger(fn=add_typed_message, inputs=[msg, chat], outputs=[msg, chat]).then(
                fn=send_request_partial,
                inputs=[code, previous_code, chat_history, chat, ctx, diagram_xml],
                outputs=[chat_history, chat, previous_code, audio_output],
            ))
        start_btn.click(fn=None, cancels=[*replies, writing_tests])  # not generating: it would race the run this click starts

        hidden_text = gr.State("")
        is_transcribing = gr.State(False)

        audio_input.stream(
            stt.process_audio_chunk,
            inputs=[audio_input, audio_buffer],
            outputs=[audio_buffer, audio_to_transcribe],
        ).success(fn=lambda: True, outputs=[is_transcribing]).success(
            fn=stt.transcribe_audio, inputs=[audio_to_transcribe, hidden_text], outputs=[hidden_text]
        ).success(
            fn=stt.add_to_chat, inputs=[hidden_text, chat], outputs=[chat]
        ).success(
            fn=lambda: False, outputs=[is_transcribing]
        )

        # We need to wait until the last chunk of audio is transcribed before sending the request
        # I didn't find a native way of gradio to handle this, and used a workaround
        WAIT_TIME = 3
        TIME_STEP = 0.3
        STEPS = int(WAIT_TIME / TIME_STEP)

        stop_audio_recording = audio_input.stop_recording(fn=lambda: gr.update(visible=False), outputs=[audio_input])
        for _ in range(STEPS):
            stop_audio_recording = stop_audio_recording.success(fn=lambda x: time.sleep(TIME_STEP) if x else None, inputs=[is_transcribing])

        stop_audio_recording.success(
            fn=send_request_partial,
            inputs=[code, previous_code, chat_history, chat, ctx, diagram_xml],
            outputs=[chat_history, chat, previous_code, audio_output],
            show_progress="full",
        ).then(fn=lambda: (np.array([], dtype=np.int16), "", False), outputs=[audio_buffer, hidden_text, is_transcribing]).then(
            fn=lambda: gr.update(visible=True), outputs=[audio_input]
        )

        # "Start" on a Plan task lands here: fill in the form, leave the Generate click to the user
        pick = gr.Textbox(show_label=False, container=False, elem_id="pick_bridge", elem_classes=["offscreen"])
        pick_go = gr.Button(elem_id="pick_bridge_go", elem_classes=["offscreen"])

        def prefill(message):
            try:
                type_, difficulty, topic = json.loads(json.loads(message)["key"])
            except (ValueError, KeyError, TypeError):
                return [gr.update()] * 6
            return (None, gr.update(value=type_, interactive=True), gr.update(value=difficulty, interactive=True),
                    gr.update(choices=topic_choices(type_), value=[topic], interactive=True), gr.update(value="Generate a problem"), HOME_HEADING)

        pick_go.click(fn=prefill, inputs=[pick], outputs=[replay_id, interview_type_select, difficulty_select, topic_select, start_btn, hi_markdown])

        interview_type_select.input(
            fn=lambda x: gr.update(choices=topic_choices(x), value=[db.RANDOM]), inputs=[interview_type_select], outputs=[topic_select]
        )

        stored_outputs = [replay_id, resume_id, interview_type_select, difficulty_select, topic_select, start_btn, hi_markdown]

        def stored(retry_id: str, resume: str):
            """A stored problem (retry) or an unfinished attempt (resume) opens as practice, never as an interview."""
            db.expire_stale()
            attempt = db.get_attempt(int(resume)) if resume.isdigit() else None
            p = db.get_problem(attempt["problem_id"] if attempt else int(retry_id)) if attempt or retry_id.isdigit() else None
            if not p:
                return None, None, gr.update(), gr.update(), gr.update(), gr.update(), gr.update()
            return (
                p["id"],
                attempt["id"] if attempt else None,
                gr.update(value=p["type"], interactive=False),
                gr.update(value=p["difficulty"], interactive=False),
                gr.update(choices=[p["topic"]], value=[p["topic"]], interactive=False),
                gr.update(value="Resume as practice" if attempt else "Practice this problem"),
                gr.update(value=f"### {'Resuming' if attempt else 'Practising'} #{p['id']}: {p['title']}"),
            )

        def load_retry(request: gr.Request):
            return stored(request.query_params.get("retry", ""), request.query_params.get("resume", ""))

        # Practice means start now: press the button for the user, and drop the query so a refresh doesn't start another attempt.
        # A tab opened from another page (?back=problems) remembers where Save and exit should lead.
        demo.load(fn=load_retry, outputs=stored_outputs).then(
            fn=None,
            js="""() => {
                const q = new URLSearchParams(location.search);
                if (!q.has("retry") && !q.has("resume")) return;
                if (q.get("back")) sessionStorage.setItem("practiceReturn", JSON.stringify({ hash: "#" + q.get("back") }));
                history.replaceState(null, "", location.pathname + "#interview");
                window.pressStart();
            }""",
        )

        # the same thing from inside the page (Solve, Practice, Resume): no reload, so the page you left stays exactly as it was
        practice_box = gr.Textbox(show_label=False, container=False, elem_id="practice_bridge", elem_classes=["offscreen"])
        practice_go = gr.Button(elem_id="practice_bridge_go", elem_classes=["offscreen"])

        def open_stored(message):
            try:
                m = json.loads(message)
                return stored(str(m.get("retry") or ""), str(m.get("resume") or ""))
            except (ValueError, TypeError, AttributeError):
                return [gr.update()] * 7

        practice_go.click(open_stored, inputs=[practice_box], outputs=stored_outputs).then(fn=None, js="() => window.pressStart()")

        timed.change(fn=lambda x: (gr.update(visible=x), gr.update(visible=x), gr.update(visible=x)), inputs=[timed], outputs=[minutes, timed_note, count_select])
    return problem_tab
