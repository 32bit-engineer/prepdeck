import json
import logging
import gradio as gr
import html
import os
import queue
import random
import re
import threading
import time
import uuid
import contextvars
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, List, Dict, Generator, Optional, Tuple, Any
from functools import partial

from resources.data import fixed_messages, topic_lists, interview_types
from utils.ui import Chat, Prose, add_candidate_message, add_interviewer_message, fence_code, five, tip, visible_if, box
from api import ade, bank, design, facts, integrity, jobs, keys, langs, memory, reference, runlang, db, lists, models, runner, saved
from api.diagram import with_diagram
from api import agent, coder, debrief, intro, persona, warmup
from api.llm import CODE_MARK, GRILL_GRADING, GRILL_TYPES, INTERVIEW_NOTE, LAST, MODE_MARK, MORE_PROBLEMS, NOTES_MARK, PRACTICE_NOTE, SIM_MARK, grill_note, load_resume_text, unforge, CUT_MARK, with_teaching, with_voice
from api.jobs import being_graded
from api.models import Router
from utils.errors import APIError
from api.llm import LLMManager
from ui import community, problem_tabs, problems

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


BROKEN = "\n\n*(This answer broke off here.)*"


def send_request(
    code: str,
    previous_code: str,
    chat_history: List[Dict[str, str]],
    chat_display: List[List[Optional[str]]],
    llm: LLMManager,
    tools: Optional[agent.Tools] = None,
    known: Optional[Callable[[list], str]] = None,
    check: Optional[Callable[[str], str]] = None,
    work: Optional[Callable[[list], Generator[str, None, None]]] = None,
) -> Generator[Tuple[List[Dict[str, str]], List[List[Optional[str]]], str], None, None]:
    """Ask the model and stream its reply: (chat history, chat display, code). With `tools` the interviewer is an agent; None keeps the plain chat.
    `known` gives the checked facts for this conversation; only the model gets them, they are never stored.
    `check` turns the whole reply into what may be shown of it: nothing is shown before that.
    `work` answers in place of the interviewer: the coding agent."""
    if chat_display[-1][0] is None and code == previous_code:
        yield chat_history, chat_display, code
        return

    chat_history = llm.update_chat_history(code, previous_code, chat_history, chat_display)
    chat_display.append([None, ""])
    chat_history.append({"role": "assistant", "content": ""})
    start, text = len(chat_display) - 1, ""
    asked = facts.attach(chat_history[:-1], known(chat_history[:-1]) if known else "")
    replies = work(asked) if work else agent.chat(llm, asked, tools, code) if tools else llm.chat(asked, code)
    try:
        for chunk in [check("".join(replies))] if check else replies:
            text += chunk
            chat_display[start:] = [[None, m] for m in split_paragraphs(text.split(NOTES_MARK)[0])]  # the private notes are never shown
            chat_history[-1]["content"] = text
            yield chat_history, chat_display, code
    except APIError:
        shown, notes, _ = text.partition(NOTES_MARK)
        if not shown.strip():
            raise
        if not notes:  # the page keeps what was said so far, and the chat is stored: neither may look like a whole answer
            chat_history[-1]["content"] = text + ("\n```" if text.count("```") % 2 else "") + BROKEN
            chat_display[start:] = [[None, m] for m in split_paragraphs(chat_history[-1]["content"])]
            yield chat_history, chat_display, code
            raise
        logging.getLogger(__name__).warning("a reply broke off in its private notes; the answer itself is whole")

    if chat_display and len(chat_display) > 1 and chat_display[-1][1] == "" and chat_display[-2][1]:
        chat_display.pop()
    yield chat_history, chat_display, code


RANDOM_CHOICE = ("Random", db.RANDOM)
HOME_HEADING = "# New interview\nPick a type, or let us choose."


TILES = [("Build with AI", "ade"), ("Surprise me", db.RANDOM), ("Coding", "coding"), ("Low-level design", "lld"), ("System design", "system_design"), ("Resume", "resume"), ("Concepts", "concepts"), ("SQL", "sql"), ("Custom", "custom")]


ADE_ABOUT = (f'<p class="ade-about">A conversation of up to {ade.WARMUP} minutes about your work, then up to {ade.BUILD} minutes to finish a feature in a small codebase, and a review of up to {ade.REVIEW} minutes about what you built. '
             "The questions come from what you say here and in the interview. A resume helps, but you do not need one.</p>")
ADE_YOURS = '<p class="ade-about">You write the code. An AI assistant explains syntax and errors, but it does not build the feature for you.</p>'
CONDUCT = ("If you agree, we count how often you leave this window, paste more than a few lines or leave full screen, and remind you gently. Only counts are kept: no pasted text, no camera, no recording. "
           "You see them afterwards and they never change your score. If you use a screen reader, dictation or other helper apps, \"Note nothing\" suits you better.")


def form_head(title: str, note: str = "") -> None:
    gr.HTML(f'<h3 class="form-head">{title}{f"<small>{note}</small>" if note else ""}</h3>')


def meta_html(kind: str, difficulty: str, model: str, *tags: str) -> str:
    e = html.escape
    return (f'<div class="meta-chips"><span class="kind">{e(kind)}</span><span class="diff {e(difficulty.lower())}">{e(difficulty)}</span><span>{e(model)}</span>'
            + "".join(f"<span>{e(t)}</span>" for t in tags) + "</div>")


def list_button(c) -> str:
    p = db.get_problem(c["problem_id"]) if c.get("attempt_id") else None
    return lists.button_html(f"problem:{p['id']}", p["title"]) if p else ""


def handed_in(ctx) -> str:
    """In the review: what they built, file by file, as the interviewer has it."""
    build = debrief.rounds(ctx["interview_id"]).get("build")
    changed = ade.changed_files(ade.base_of(db.get_problem(build["problem_id"])), build["code"]) if build else []
    files = "".join(f"<h4>{html.escape(name)}</h4>{diff_html(diff, f'Your changes to {name}')}" for name, diff in changed)
    return f'<section class="handed-in"><h3>Your changes</h3>{files or "<p>You changed nothing in the build round.</p>"}</section>'


def problem_extras(c) -> str:
    """Under the statement: a note if this problem was solved before, and a collapsed list of its tags."""
    p = db.get_problem(c["problem_id"]) if c.get("attempt_id") else None
    if not p:
        return ""
    if ade.round_of(c) == "review":
        return handed_in(c)
    out = ""
    if db.query("SELECT 1 FROM submissions s JOIN attempts a ON a.id = s.attempt_id WHERE a.problem_id = ? AND s.verdict LIKE '%Accepted%' LIMIT 1", p["id"]):
        out += '<p class="solved-note"><b>Already solved.</b> You have had this problem Accepted before.</p>'
    tags = [p["topic"]] if p["topic"] and not p["bank_slug"] and p["type"] != "ade" else []
    if p["bank_slug"]:
        row = bank.get(p["bank_slug"]) or {}
        tags = row.get("tags") or []
        tags = json.loads(tags) if isinstance(tags, str) else tags
        tags += [f"{l['name']} pattern" for l in bank.LADDERS if p["bank_slug"] in l["warmup"] + l["build"] + l["disguised"]]
    if tags:
        out += f'<details class="extra"><summary>Tags</summary><p class="tags">{"".join(f"<span>{html.escape(t)}</span>" for t in tags)}</p></details>'
    return out


GRILL_LEVELS = [("25% Gentle", 25), ("50% Realistic", 50), ("75% Tough", 75), ("100% Relentless", 100)]  # what each does: GRILL in api/llm.py

_GRILL_TIPS = ("2 questions close to the problem.", "3 to 4 questions on changed limits, trade-offs and scale.",
               "5 to 6 questions, each harder than the last, challenging every claim.", "At least 8 questions, going deeper until you reach your limit.")
TIPS = tip("tip_ai", "#ai_written label", """<ul>
<li>An AI writes a brand-new problem for your topic and difficulty, so you cannot have seen it before.</li>
<li>Handy for extra practice once you have worked through the problem bank, and it follows your notes closely.</li>
<li>It uses your chat model, so it counts toward your key's usage.</li>
<li>Being new, it has not been checked by anyone: the limits can be vague, the expected answer can be wrong, or the statement can be unclear. If something looks off, ask the interviewer.</li>
<li>Left off, you get a problem from the problem bank, with proven test cases.</li>
<li>Coding, low-level design and system design only.</li></ul>""") + "".join(
    tip(f"tip_grill_{level}", f"#grill_level label:nth-of-type({i})", f"<b>{label}</b><p>{text}</p>") for i, ((label, level), text) in enumerate(zip(GRILL_LEVELS, _GRILL_TIPS), 1))


def start_label(interview_type: str) -> str:
    return "Start the interview" if interview_type == "ade" else "Generate a problem"


def topic_choices(interview_type: str) -> list:
    return [RANDOM_CHOICE] + topic_lists.get(interview_type, [])


def prepare_interview(interview_type: str, difficulty: str, topic, replay_id, timed: bool, minutes, router: Router,
                      resume_id=None, count="1", group: Optional[Dict[str, Any]] = None, stored: bool = False, grill: int = 0) -> Dict[str, Any]:
    """Settle what this session is: random picks, a revision or retry of a stored problem, and the model to use.

    Anything that opens a stored problem (Retry, Solve, Resume) is practice, except resuming an interview that is still
    running (the page was reloaded or closed): that goes on. Otherwise only a problem drawn here, new or as a revision, is an interview. An interview can have several problems; group carries one already running."""
    choice = {"type": interview_type, "difficulty": difficulty, "topic": topic}
    running = running_interview(resume_id)
    practice = replay_id is not None and not running
    problem_id = replay_id
    try:
        planned = random.choice((1, 2, 3)) if count == "random" else max(1, min(5, int(count)))
    except (TypeError, ValueError):
        planned = 1
    used = db.query("SELECT DISTINCT p.id, p.type, p.topic, p.bank_slug FROM attempts a JOIN problems p ON p.id = a.problem_id WHERE a.interview_id = ?", group["interview_id"]) if group else []
    if problem_id is None:
        turn = ""
        if (group or planned > 1) and interview_type != db.RANDOM:  # every chosen topic has its turn before one comes again
            names = [t for t in ([topic] if isinstance(topic, str) else topic or []) if t and t != db.RANDOM]
            if names and not group:
                names = choice["topic"] = db.topic_order(interview_type, names)  # kept with the interview, so a reload does not change it
            turn = names[(group["index"] - 1 if group else 0) % len(names)] if names else ""
        if interview_type == db.RANDOM and not models.has_ai():
            # the types with written questions; coding only once the problem bank is there
            interview_type = random.choice(("coding", "lld", "system_design") if bank.count() else ("lld", "system_design"))
        chance = float(db.get_setting("revision_chance", "20")) / 100
        interview_type, difficulty, topic, problem_id = db.resolve(interview_type, difficulty, topic, chance, turn=turn, skip={p["id"] for p in used})
    if stored and problem_id is None and models.has_ai():  # the default: a problem that is already in the bank, not one a model just made up
        named = {choice["topic"]} if isinstance(choice["topic"], str) else set(choice["topic"] or [])
        problem_id = stored_problem(interview_type, difficulty, topic, bool(named - {db.RANDOM}) and choice["type"] != db.RANDOM, used)
    if not models.has_ai():  # no key: nothing can grade, so it is practice, on a written question
        practice = True
        if problem_id is None:
            problem_id = written_problem(interview_type, difficulty, topic)
    if problem_id is not None:
        p = db.get_problem(problem_id)
        if not p:
            raise gr.Error(f"Problem #{problem_id} is not in your history.", duration=None)
        interview_type, difficulty, topic = p["type"], p["difficulty"], p["topic"]
    spec = models.assigned(interview_type)
    if running:
        minutes = running["minutes"]
    else:
        minutes = int(minutes) if timed and not practice else 0
    chat_spec = models.assigned("lld_sim") if minutes and interview_type == "lld" else spec
    ctx = {"type": interview_type, "difficulty": difficulty, "topic": topic, "problem_id": problem_id, "model": spec, "chat_model": chat_spec,
           "minutes": minutes, "mode": "practice" if practice else "interview", "resume": resume_id if practice or running else None, "stored": stored, "grill": 0 if practice else grill}
    if running:
        # an interview from before the pick was stored: the later problems follow this one's type and difficulty
        picked = running.pop("choice", None) or {"type": interview_type, "difficulty": difficulty, "topic": db.RANDOM, "stored": True}
        ctx.update({k: v for k, v in running.items() if k != "minutes"}, stored=picked.pop("stored"), choice=picked)
        attempt = db.get_attempt(resume_id)
        ctx["watch"] = attempt["signals"] is not None
        if attempt["intro_open"]:
            ctx["intro"] = True
        if interview_type == "ade":
            about, round_ = ade.kept(resume_id), ade.round_of(ctx)
            ctx.update(ade=about, minutes=ade.minutes(about, round_), chat_model=build_model(about, spec) if round_ == "build" else spec)
    elif group:
        ctx.update(group)
    elif not practice:
        if minutes or planned > 1:
            ctx.update(planned=planned, index=1, choice=choice)  # begin_attempt stores the interview, once there is a problem in it
    return ctx


def prepare_ade(about: Dict[str, Any], router: Router) -> Dict[str, Any]:
    """A Build with AI interview, at its warmup. Without a model nobody can hold or grade it, so it is practice on a codebase."""
    difficulty = ade.LEVELS[about["level"]]
    if not models.has_ai():
        return prepare_interview("ade", difficulty, "", ade.open_build(about["lang"], difficulty), False, 0, router)
    spec = models.assigned("ade")
    return {"type": "ade", "difficulty": difficulty, "topic": ade.WARMUP_TOPIC, "problem_id": ade.open_warmup(about), "model": spec, "chat_model": spec, "minutes": ade.minutes(about, "warmup"),
            "mode": "interview", "resume": None, "stored": True, "grill": 0, "planned": len(ade.MINUTES), "index": 1, "choice": None, "ade": about}


def build_model(about: Dict[str, Any], interviewer: str) -> str:
    """Who answers in the build round: the coding agent needs the interviewer's model, the limited assistant a small one."""
    return interviewer if about.get("agent") else models.assigned("lld_sim")


NO_AGENT = ("The coding agent needs a model that is good with tools: one from Anthropic, OpenAI, Google Gemini, OpenRouter or DeepSeek. "
            "Pick one for Build with AI on the Models page, or choose the limited assistant.")


def prepare_build(ctx) -> Dict[str, Any]:
    """The build round after this warmup, with a clock of its own. The problem is drawn here, on the server; the page only asks to go on."""
    about = ctx["ade"]
    pid = ade.open_build(about["lang"], ade.LEVELS[about["level"]], ade.with_agent(ctx))
    problem = db.get_problem(pid)
    return {"type": "ade", "difficulty": ade.base_of(problem)["level"], "topic": problem["topic"], "problem_id": pid, "model": ctx["model"], "chat_model": build_model(about, ctx["model"]),
            "minutes": ade.minutes(about, "build"), "index": 2, **_same_interview(ctx)}


def prepare_review(ctx) -> Dict[str, Any]:
    """The review of what was built, by the interviewer of the warmup."""
    base, about = ade.base_for(ctx), ctx["ade"]
    return {"type": "ade", "difficulty": base["level"], "topic": ade.REVIEW_TOPIC, "problem_id": ade.open_review(base, about), "model": ctx["model"], "chat_model": ctx["model"],
            "minutes": ade.minutes(about, "review"), "index": 3, **_same_interview(ctx)}


def _same_interview(ctx) -> Dict[str, Any]:
    return {"mode": "interview", "resume": None, "stored": True, "grill": 0, "planned": ctx["planned"], "choice": None, "ade": ctx["ade"],
            "interview_id": ctx["interview_id"], "previous": ctx["attempt_id"], "watch": ctx.get("watch")}


def book_review(ctx) -> None:
    """The work is done by the time of the review, so one that is walked away from is graded when its clock has run out."""
    if ade.round_of(ctx) == "review":
        jobs.book(ctx["attempt_id"], ctx["deadline"] + 30)  # the page itself is usually faster


def running_interview(attempt_id) -> Optional[Dict[str, Any]]:
    """The clock and place in line of an interview that is still open, or None when this attempt is practice, finished or closed."""
    db.expire_stale()
    a = db.get_attempt(attempt_id) if attempt_id else None
    if not a or a["mode"] != "interview" or a["status"] != "active":
        return None
    group = db.query("SELECT * FROM interviews WHERE id = ?", a["interview_id"]) if a["interview_id"] else []
    if not group:
        return {"minutes": 0, "grill": a["grill"]}
    if a["ended_at"] and group[0]["deadline"] and group[0]["deadline"] < time.time() + 60 and not being_graded(a["id"]):
        # a restart cut off its grading: a minute on the clock, so it opens and is graded instead of being closed for being late
        group[0]["deadline"] = time.time() + 60
        db.set_deadline(a["interview_id"], group[0]["deadline"])
    index = db.query("SELECT COUNT(*) AS n FROM attempts WHERE interview_id = ? AND id <= ?", a["interview_id"], a["id"])[0]["n"]
    return {"minutes": group[0]["minutes"], "interview_id": a["interview_id"], "planned": group[0]["planned"], "index": index, "deadline": group[0]["deadline"], "grill": a["grill"],
            "choice": json.loads(group[0]["choice"] or "null")}


def unfinished_html() -> str:
    """On the interview page: the interview that is still running, if there is one, with a way back into it."""
    db.expire_stale()
    rows = db.query("""SELECT a.id, a.problem_id, a.intro_open, p.title, i.deadline FROM attempts a JOIN problems p ON p.id = a.problem_id LEFT JOIN interviews i ON i.id = a.interview_id
                       WHERE a.mode = 'interview' AND a.status = 'active' ORDER BY a.id DESC LIMIT 1""")
    if not rows:
        return ""
    if being_graded(rows[0]["id"]):
        return f'<div class="unfinished"><p><b>Your interview is being graded</b><span>{html.escape(rows[0]["title"])}. The result will be in History in a minute or two.</span></p><a class="cta" href="#history">Open History</a></div>'
    if rows[0]["id"] in jobs.mine():
        return f'<div class="unfinished"><p><b>Your interview could not be graded</b><span>{html.escape(rows[0]["title"])}. Your chat and code are saved, and you can have it graded again.</span></p><a class="cta" href="#history/{rows[0]["problem_id"]}">Open it in History</a></div>'
    left = ""
    if rows[0]["deadline"]:
        mins = -int(-(rows[0]["deadline"] - time.time()) // 60)  # rounded up
        left = " Time is up." if mins <= 0 else f" {mins} minute{'s' if mins != 1 else ''} left on the clock."
    where = "You were still in the introduction." if rows[0]["intro_open"] else f"{html.escape(rows[0]['title'])}.{left} Your chat and code are saved."  # the problem has not been shown yet
    return (f'<div class="unfinished"><p><b>You left an interview running</b><span>{where}</span></p>'
            f'<a class="cta" href="/?resume={rows[0]["id"]}#interview">Continue the interview</a></div>')


def stored_problem(interview_type: str, difficulty: str, topic: str, named: bool = True, used=()):
    """A stored problem for this pick, one not practised yet when there is one; None for the types only a model can write (resume, concepts, SQL, custom).
    named: the person asked for this topic. One that was drawn for them gives way when it has nothing at this difficulty.
    used: the problems this interview has had already. None of them comes again: when the topic has no other, the problem is from another topic."""
    if interview_type not in ("coding", "lld", "system_design"):
        return None
    ask = f'Nothing in the problem bank fits {topic or "this pick"}. Pick another topic or difficulty, or tick "Surprise me with a problem never seen before" to have an AI write one.'
    other = lambda: named and gr.Info("Your topics have no ready problem left, so this one is from another topic.", duration=8)
    if interview_type != "coding":
        had = {p["topic"] for p in used if p["type"] == interview_type}  # there is one question for a topic
        try:
            if topic not in had:
                return design.open_problem(interview_type, topic, difficulty)
        except ValueError:
            if not used:
                raise gr.Error(ask, duration=None)
        other()
        return design.open_problem(interview_type, random.choice([t for t in topic_lists[interview_type] if t not in had]), difficulty)
    had = {p["bank_slug"] for p in used} - {""}
    seen = {r["bank_slug"] for r in db.query("SELECT bank_slug FROM problems WHERE bank_slug != ''")}
    found = bank.for_pattern(topic, difficulty, seen, 20) or bank.for_pattern(topic, difficulty, had, 20)
    if not found and (used or not named) and (slug := bank.any_slug(difficulty, had)):
        other()
        return bank.open_problem(slug)
    if not found:
        raise gr.Error(ask, duration=None)
    return bank.open_problem(random.choice(found)["slug"], topic)


def written_problem(interview_type: str, difficulty: str, topic: str) -> int:
    """A problem that needs no model to write it: from the problem bank for coding, from resources/questions.py for design."""
    if interview_type == "coding" and (slug := bank.any_slug(difficulty)):
        return bank.open_problem(slug)
    try:
        return design.open_problem(interview_type, topic, difficulty)
    except ValueError:
        raise gr.Error(f"An AI-written question needs your own key. {models.NEED_KEY} Without one you can solve coding, LLD and HLD problems from the listed topics.", duration=None)


def save_code(ctx, code: str, end: bool = False) -> bool:
    """Keep the editor's contents with the attempt, under the language they are written in. False: nothing was saved (see refusal)."""
    lang = langs.norm(ctx.get("lang")) if code_langs(ctx.get("type")) else None
    return db.touch(ctx["attempt_id"], code, lang, (ctx.get("starters") or {}).get(lang, ""), end, ctx.get("page"), ctx.get("base", ""))


def save_chat(ctx, chat_history, reply: bool = False) -> bool:
    if ctx.get("intro"):
        return intro.keep(ctx["attempt_id"], chat_history, ctx.get("page"), ctx.get("chat_rev", 0), reply)
    with db.transaction():
        kept = db.save_messages(ctx["attempt_id"], chat_history, ctx.get("page"), ctx.get("chat_rev", 0), reply)
        if kept and ctx.get("type") == "ade" and ctx.get("mode") == "interview":
            ade.log_chat(ctx, chat_history)
    return kept


def chat_current(ctx) -> bool:
    return db.chat_is_current(ctx["attempt_id"], ctx.get("page"), ctx.get("chat_rev", 0))


def refusal(ctx) -> str:
    """Why nothing is saved any more, for routing.js: the attempt's id, with "newer" when another browser went on with it."""
    return f"{ctx['attempt_id']} newer" if db.is_open(ctx["attempt_id"]) else str(ctx["attempt_id"])


def time_is_up(ctx) -> bool:
    return bool(ctx.get("deadline")) and time.time() > ctx["deadline"] - 1  # the page's clock presses the button up to half a second early


def out_of_date(ctx, why: str) -> str:
    """What a page says that may not end the interview, because another browser went on with it. When the time is up that browser may be closed,
    or out of date itself (one has the newer chat, the other the newer code), so what is stored is graded if nobody has ended it in a moment."""
    if not time_is_up(ctx):
        return why
    jobs.book(ctx["attempt_id"], time.time() + ELSEWHERE)
    return "**Time is up.** You went on with this interview in another browser, so the newest chat and code saved there are graded. The result will be in History in a minute or two."


ELSEWHERE = 6  # seconds the browser with the newest work has to end a round itself, once the time is up


def prepare_next(ctx, chat_history, code, previous_code, diagram, router: Router) -> Dict[str, Any]:
    """Leave the current problem of a multi-problem interview (everything on it is saved) and settle the next one."""
    if ctx.get("intro"):
        raise gr.Error("Finish or skip the introduction first.", duration=6)
    if not ctx.get("interview_id") or ctx.get("index", 1) >= ctx.get("planned", 1):
        raise gr.Error("This was the last problem. Use End the interview to get your verdict.", duration=None)
    aid = ctx["attempt_id"]
    code = with_diagram(code, diagram)
    try:
        with db.transaction():
            if not save_chat(ctx, chat_history):
                raise gr.Error(OLD_CHAT, duration=None)
            if code != previous_code and code.strip():
                db.add_submission(aid, code)
            if not save_code(ctx, code) and db.is_open(aid):
                raise gr.Error(OLD_CODE, duration=None)
    except gr.Error:
        if not time_is_up(ctx):
            raise
        time.sleep(ELSEWHERE)
        if not db.is_open(aid):
            raise  # the other browser went on; if not, this one does, with what is stored (see out_of_date)
    if ctx["type"] == "ade":
        return prepare_review(ctx) if ade.round_of(ctx) == "build" else prepare_build(ctx)
    # begin_attempt closes this problem once the next one is there: until then a reload or a model that fails comes back to it
    group = {k: ctx[k] for k in ("interview_id", "planned", "deadline", "choice")} | {"index": ctx["index"] + 1, "previous": aid, "watch": ctx.get("watch")}
    c = ctx["choice"]
    return prepare_interview(c["type"], c["difficulty"], c["topic"], None, True, ctx["minutes"], router, group=group, stored=ctx.get("stored", False), grill=ctx.get("grill", 0))


def connect(ctx, router: Router) -> None:
    """Check every model this interview needs, grader included: better to fail now than after 40 minutes. Raises APIError."""
    specs = {ctx["model"], ctx["chat_model"]}
    if ctx.get("problem_id") is None:  # the problem still has to be written
        specs.add(models.writer_for(ctx["model"]))
    if ctx.get("mode") != "practice":  # practice is never graded, so it doesn't need the grader to be reachable
        specs.add(models.grader_for(ctx["model"]))
    with ThreadPoolExecutor(len(specs)) as pool:  # a model's first use sends it a test request, so don't queue them up
        # each thread gets the request's context: it says whose key and settings to use
        list(pool.map(lambda job: job[0].run(router.get, job[1]), [(contextvars.copy_context(), s) for s in specs]))


def generate_problem(ctx, requirements, resume_file, router: Router):
    """Yields (description, session state)."""
    known = stored_statement(ctx)
    yield known, gr.update()
    try:
        if not known or (models.has_ai() and not ctx.get("resume") and ctx.get("mode") != "practice" and ade.round_of(ctx) not in ("build", "review")):  # an interview that has begun goes on without a model if it has to; a stored problem opens for practice without waiting for any model
            connect(ctx, router)
        for text in problem_text(ctx, requirements, resume_file, router):
            yield text, gr.update()
    except APIError as e:
        yield f"**This interview could not start.**\n\n{e}\n\nGo back to Interview to try again, or pick another model on the Models page.", ""
        raise gr.Error(str(e), duration=None)


PLACEHOLDERS = ("", "Connecting to the model...", "Writing your problem...")  # texts earlier versions could store in place of a statement


def stored_statement(ctx) -> str:
    """The saved text of the problem this session opens, or "" when it still has to be written."""
    pid = (ctx or {}).get("problem_id")
    text = (db.get_problem(pid) or {}).get("statement", "") if pid is not None else ""
    return "" if text.strip() in PLACEHOLDERS else bank.tidy(text)


def problem_text(ctx, requirements, resume_file, router: Router):
    """The stored statement when there is one: the model is only asked to write a problem that doesn't exist yet."""
    pid = ctx["problem_id"]
    stored = db.get_problem(pid)["statement"] if pid is not None else ""
    if stored.strip() not in PLACEHOLDERS:
        yield stored
        return
    seen = db.recent_titles(ctx["type"], ctx["topic"])
    if seen:
        requirements = (requirements or "") + " Make it different from these already practised problems (new problem or a clearly new variation): " + "; ".join(seen)
    text = ""
    for text in router.get(models.writer_for(ctx["model"])).get_problem(requirements, ctx["difficulty"], ctx["topic"], ctx["type"], resume_file):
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
    if base := ade.base_for(ctx):
        return base["starter"]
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


def starter_known(ctx, lang: str) -> bool:
    """True when the starter can be made again without a model: any other was written by one."""
    return code_langs(ctx["type"]) and (lang == "java" or bool(bank.slug_of(ctx)))


def language_note(lang: str) -> str:
    if lang == "java":  # what the rules are written for
        return ""
    return f"\n\n[LANGUAGE] The candidate is writing their solution in {langs.label(lang)}, not Java. Read and judge their code as {langs.label(lang)}; ignore any Java mentioned above."


def with_language(history: list, lang: str) -> list:
    """Tell the interviewer which language the candidate is writing, so their code is read and judged as that language. Everything else in the rules stays: some of it is added after this."""
    if not history:
        return history
    text = history[0]["content"]
    for old in langs.LANGS:
        text = text.replace(language_note(old), "")
    return [{**history[0], "content": text + language_note(lang)}, *history[1:]]


def with_mode(history: list, mode: str, grill: str = "") -> list:
    """Tell the model what kind of session this is: a strict interview that is graded, with the rules of its follow-up round if there is one, or practice with a coach. Put on before with_language."""
    if not history or SIM_MARK in history[0]["content"]:  # the timed LLD assistant has its own, narrower rules
        return history
    first = {**history[0], "content": history[0]["content"].split(MODE_MARK)[0] + (PRACTICE_NOTE if mode == "practice" else INTERVIEW_NOTE + grill)}
    return [first, *history[1:]]


def session_lang(ctx, lang) -> str:
    """The language of the editor: picked by the user in a code interview, given by the codebase in a build round."""
    return langs.norm(lang) if code_langs(ctx["type"]) else (ade.base_for(ctx) or {}).get("lang", "java")


def session_rules(ctx, description, llm, lang: str, limited) -> list:
    """The first message of the chat: who the model is in this session, and what it has to know about it."""
    mode = ctx.get("mode", "interview")
    if round_ := ade.round_of({**ctx, "mode": mode}):
        return debrief.review_rules(ctx, description) if round_ == "review" else ade.rules(ctx, description, llm)
    kind = "lld_sim" if limited else "lld" if ade.base_for(ctx) else ctx["type"]  # a codebase opened for practice has the design teacher
    rules = with_language(with_mode(llm.init_bot(description, kind), mode, grill_note(ctx["type"], ctx.get("grill", 0))), lang)
    if not limited and rules and (known := memory.note(ctx["type"], ctx.get("topic", ""), mode == "practice")):
        rules[0] = {**rules[0], "content": rules[0]["content"] + known}
    if (slug := bank.slug_of(ctx)) and (found := bank.get(slug)) and (guide := reference.note(mode, json.loads(found["tags"] or "[]"), limited)):
        rules[0] = {**rules[0], "content": rules[0]["content"] + guide}
    if mode == "interview" and not limited and rules and ctx.get("planned", 1) > ctx.get("index", 1):
        rules[0] = {**rules[0], "content": rules[0]["content"].replace(LAST, 'tell them to press "Next problem"') + MORE_PROBLEMS.format(**ctx)}
    return rules


def begin_attempt(ctx, description, router: Router):
    ready = ctx["type"] == "ade" or ctx["problem_id"] is not None and ctx.get("mode") == "practice" and (langs.norm(ctx.get("lang")) == "java" or bank.slug_of(ctx) or not code_langs(ctx["type"]))
    llm = models.Offline() if ready or ctx.get("resume") else router.maybe(ctx["model"])  # nothing to write: don't wait for the model to answer
    lang = session_lang(ctx, ctx.get("lang"))  # the language picked in the editor, set by start_attempt
    if ctx.get("resume"):  # pick up an unfinished attempt where it stopped: same chat, same code, same test cases
        going = ctx.get("mode") == "interview"
        if being_graded(ctx["resume"]):
            raise gr.Error(GRADING, duration=None)
        if int(ctx["resume"]) in jobs.mine():
            jobs.done(ctx["resume"])  # a grade that was given up: they go on instead
        if going:
            db.reopen(ctx["resume"])
        a = db.get_attempt(ctx["resume"]) if going else db.resume_attempt(ctx["resume"])
        lang = session_lang(ctx, a["lang"])
        last = db.query("SELECT code FROM submissions WHERE attempt_id = ? ORDER BY id DESC LIMIT 1", a["id"])
        if a["tests"] is not None and (lang == "java" or bank.slug_of(ctx)):  # another attempt may have changed them since
            db.save_tests(a["problem_id"], a["tests"])
        code = a["code"] or (last[0]["code"] if last else starter_for(a["problem_id"]))
        saved_chat = db.query("SELECT role, content FROM messages WHERE attempt_id = ? AND content != '' ORDER BY id", a["id"])
        limited = going and ctx.get("minutes") and ctx["type"] == "lld"
        bot = intro.rules(persona.name_of(a["id"])) + intro.talk(a["id"]) if ctx.get("intro") else after_intro({"mode": "practice", **ctx, "attempt_id": a["id"]}, description, llm, lang, limited) + saved_chat
        book_review({**ctx, "attempt_id": a["id"]})
        return {**ctx, "page": uuid.uuid4().hex, "base": a["code"], "chat_rev": a["chat_rev"], "problem_id": a["problem_id"], "attempt_id": a["id"], "deadline": ctx.get("deadline", 0) if going else 0, "lang": lang,
                "starters": {lang: starter_text(ctx, lang)} if starter_known(ctx, lang) else {}, "drafts": {k: {"code": v} for k, v in db.drafts_of(a).items()}}, bot, code, code
    if ctx["problem_id"] is None:
        # the problem is stored with a Java starter (what Java, the history and Reset code use); another language gets its own, made once
        java = runner.compilable_starter(llm.get_starter_code(description, ctx["type"])[0].strip()) if lang == "java" else langs.fallback_starter("java", ctx["type"]).strip()
        problem_id = db.add_problem(ctx["type"], ctx["topic"], ctx["difficulty"], description, java, ctx["model"])
        ctx = {**ctx, "problem_id": problem_id}
        code = java if lang == "java" else llm.get_starter_code(description, ctx["type"], lang)[0].strip()  # gr.Code strips it; must compare equal
    else:
        problem_id = ctx["problem_id"]
        code = starter_text(ctx, lang, description, llm)
    if slug := bank.slug_of(ctx):
        db.save_tests(problem_id, bank.with_examples(slug, db.get_problem(problem_id)["tests"]))
    ctx = {**ctx, "starters": {lang: code}}
    deadline = ctx.get("deadline") or (time.time() + 60 * ctx["minutes"] if ctx.get("minutes") and not ctx.get("intro") else 0)  # one clock for the whole interview; end_intro starts it when there is an introduction
    with db.transaction():
        if ctx.get("planned") and not ctx.get("interview_id"):
            ctx["interview_id"] = db.add_interview(ctx["minutes"], ctx["planned"], ctx.get("choice") and {**ctx["choice"], "stored": ctx.get("stored", False)})
            db.set_deadline(ctx["interview_id"], deadline)
        elif ctx["type"] == "ade" and ctx.get("interview_id"):  # each round has a clock of its own
            db.set_deadline(ctx["interview_id"], deadline)
        new = (problem_id, ctx["model"], ctx.get("mode", "interview"), ctx.get("interview_id"), lang, ctx.get("grill", 0))
        aid = db.next_attempt(ctx["previous"], *new) if ctx.get("previous") else db.add_attempt(*new)
        if aid is None:
            raise gr.Error(CLOSED if db.get_attempt(ctx["previous"])["status"] == "expired" else "You already went on to the next problem. Open the Interview page to continue it.", duration=None)
        db.touch(aid, code)
        if ctx.get("ade"):
            ade.keep(aid, ctx["ade"])
        if ctx.get("watch") and ctx.get("mode") == "interview":
            integrity.start(aid, True)
        if ctx.get("intro"):
            intro.begin(aid)
            if ctx.get("look"):
                persona.choose(aid, ctx["look"])
    ctx = {**ctx, "page": uuid.uuid4().hex, "base": code, "chat_rev": 0, "previous": None, "problem_id": problem_id, "deadline": deadline, "lang": lang, "attempt_id": aid}
    book_review(ctx)
    warmup.begin(ctx, router)
    if code_langs(ctx["type"]):
        db.set_setting("code.lang", lang)
    limited = ctx.get("minutes") and ctx["type"] == "lld"
    return ctx, intro.rules(persona.name_of(aid)) if ctx.get("intro") else session_rules(ctx, description, llm, lang, limited), code, code


def introduced(ctx) -> Dict[str, Any]:
    """An interview that is started now begins with an introduction. Practice has none, and neither has a later problem or round: they come from prepare_next."""
    return {**ctx, "intro": True} if ctx.get("mode") == "interview" else ctx


def after_intro(ctx, description, llm, lang: str, limited) -> list:
    """session_rules, with what was said in the introduction. Not for the limited assistant: it is somebody else."""
    rules = session_rules(ctx, description, llm, lang, limited)
    said = intro.known(ctx["attempt_id"]) if ctx["mode"] == "interview" and not limited else ""
    if said and ade.round_of(ctx) == "warmup":
        said += f'\n\nYou opened this part with: "{greeting(ctx)}"'
    return [{**rules[0], "content": rules[0]["content"] + said}, *rules[1:]] if said else rules


def end_intro(ctx, description) -> Tuple[Dict[str, Any], list]:
    """The introduction is over, or was skipped: (ctx, chat history) of the interview itself. Its clock starts here, and only once."""
    if is_closed(ctx):
        raise gr.Error(CLOSED, duration=None)
    with db.transaction():
        if intro.finish(ctx["attempt_id"]) and ctx.get("minutes") and ctx.get("interview_id"):
            db.set_deadline(ctx["interview_id"], time.time() + 60 * ctx["minutes"])
    clock = db.query("SELECT deadline FROM interviews WHERE id = ?", ctx["interview_id"]) if ctx.get("interview_id") else []
    ctx = {**{k: v for k, v in ctx.items() if k != "intro"}, "deadline": clock[0]["deadline"] if clock else 0}
    return ctx, after_intro(ctx, description, models.Offline(), session_lang(ctx, ctx.get("lang")), ctx.get("minutes") and ctx["type"] == "lld")


CLOSED = ("This interview was closed because it sat idle or its time ran out. Your chat, code and test cases are saved. "
          "Open History, pick the problem and choose Resume as practice to carry on.")


def is_closed(ctx) -> bool:
    """True when the interview behind this session was closed by the server (idle, or out of time with nobody there)."""
    if ctx.get("mode") == "practice" or not ctx.get("attempt_id"):
        return False
    db.expire_stale()
    return db.get_attempt(ctx["attempt_id"])["status"] == "expired"


def welcome(ctx) -> str:
    """The first words of the introduction, by name. It is on screen before the attempt is there."""
    return intro.first(persona.name_of(ctx.get("attempt_id") or ctx.get("resume")) or ("" if ctx.get("resume") else persona.NAMES.get(ctx.get("look"), "")))


def greeting(ctx) -> str:
    """The last thing on screen before anybody has said something."""
    if (ctx or {}).get("intro"):
        return welcome(ctx)
    if round_ := ade.round_of(ctx):
        met = round_ == "warmup" and intro.known(ctx.get("attempt_id") or ctx.get("resume"))
        return fixed_messages["intro_ade_known" if met else "intro_ade" if round_ == "warmup" else "start_review" if round_ == "review" else "start_build_agent" if ade.with_agent(ctx) else "start_build"]
    return fixed_messages["start_practice" if (ctx or {}).get("mode") == "practice" else "start"]


def first_lines(ctx) -> list:
    return ([[None, fixed_messages["start_ade"]]] if ade.round_of(ctx) == "warmup" and not ctx.get("intro") else []) + [[None, greeting(ctx)]]


BACK = "You are back. Your interview continues."


def restore_chat(ctx):
    """On resume: the conversation so far, as it was."""
    if not ctx.get("resume"):
        return gr.update()
    from ui.history import chat_of
    if ctx.get("mode") == "interview":
        gr.Info(BACK + (" The clock kept running." if ctx.get("deadline") else ""), duration=5)
    if ctx.get("intro"):
        return first_lines(ctx) + [[m["content"], None] if m["role"] == "user" else [None, m["content"].split(NOTES_MARK)[0].strip()] for m in intro.spoken(intro.talk(ctx["resume"]))]
    return first_lines(ctx) + chat_of(ctx["resume"])


def reset_chat(chat_history, ctx):
    """Forget the conversation, on screen, in what the model is sent and in the database: (chat history, chat display, previous code, refused).
    The session rules and the editor stay. The code counts as unsent again, so the next message, or the grader, still gets it."""
    if not chat_history or not ctx.get("attempt_id"):
        return gr.skip(), gr.skip(), gr.skip(), gr.skip()
    if ctx.get("type") == "ade" and ctx.get("mode") == "interview":
        raise gr.Error("This chat is part of what is graded, so it stays.", duration=6)
    if not db.is_open(ctx["attempt_id"], ctx.get("page"), ctx.get("base", "")):
        return gr.skip(), gr.skip(), gr.skip(), refusal(ctx)
    if not save_chat(ctx, []):
        raise gr.Error(OLD_CHAT, duration=None)
    return chat_history[:1], [[None, greeting(ctx)]], (ctx.get("starters") or {}).get(ctx.get("lang"), ""), gr.skip()


def autosave(code, diagram, ctx):
    """Keep the editor's contents on the server as you type, so a closed or crashed session loses nothing."""
    if not ctx or not ctx.get("attempt_id"):
        return gr.skip()
    kept = save_code(ctx, with_diagram(code, diagram)) if code and code.strip() else db.is_open(ctx["attempt_id"], ctx.get("page"), ctx.get("base", ""))  # an empty editor never replaces what is stored
    return gr.skip() if kept else refusal(ctx)


def exit_practice(code, diagram, chat_history, ctx, state="active"):
    """(session state, refusal): a page whose save is refused stays until its owner has been told."""
    if ctx.get("attempt_id"):
        with db.transaction():
            saved = save_code(ctx, with_diagram(code, diagram))
            if saved:
                save_chat(ctx, chat_history)
                db.close_attempt(ctx["attempt_id"])
        if not saved:
            return (gr.skip(), refusal(ctx)) if state == "active" else ("", "")
        gr.Info("Saved. Open this problem again to go on where you stopped.", duration=4)  # only events that go through the queue can say something
    return "", ""


OLD_CHAT = "This chat went on in another browser, so this page is out of date. Reload the page to go on here."
OLD_CODE = "You went on with this problem in another browser, so nothing more is saved here. Reload the page to go on with the newer code."
TEACH_OFF = "AI teaching is off. Switch it on at the top of this panel to ask how to solve this problem."
ASK = "Explain your approach or ask a clarifying question. Enter to send, 'hint' if stuck."
ASK_PRACTICE = "Ask how to solve it, why a choice works, or what goes wrong otherwise. Enter to send."
ASK_BUILD = "Ask about syntax, an API, an error, or where something is. Enter to send."
ASK_AGENT = "Tell the agent what to do, and what to leave alone. Enter to send."
ASK_ANSWER = "Your answer. Enter to send."
ASK_INTRO = "Type your answer. Enter to send"
ASK_OFF = "AI teaching is off. Switch it on above to ask questions."


def teaching_on() -> bool:
    return db.get_setting("teaching", "1") == "1"


def chat_inputs(ctx):
    """(send button, message box): a practice chat is closed while AI teaching is switched off, so nothing can be typed or sent."""
    practice = (ctx or {}).get("mode") == "practice"
    off = practice and models.has_ai() and not teaching_on()
    return gr.update(interactive=not off), gr.update(interactive=not off, placeholder=ASK_INTRO if (ctx or {}).get("intro") else ASK_OFF if off else ASK_PRACTICE if practice else (ASK_AGENT if ade.with_agent(ctx) else ASK_BUILD) if ade.building(ctx) else ASK_ANSWER if (ctx or {}).get("type") == "ade" else ASK)


def chat_panel(ctx):
    """Practice has an AI teacher (with a switch), an interview has the interviewer: this panel is one or the other."""
    practice = (ctx or {}).get("mode") == "practice"
    return gr.update(value=head_html("Chat" if practice else "Assistant" if ade.building(ctx) else "Interviewer")), gr.update(visible=visible_if(practice and bool((ctx or {}).get("attempt_id")) and models.has_ai()), value=teaching_on())


def set_teaching(on, ctx):
    db.set_setting("teaching", "1" if on else "0")
    return chat_inputs(ctx)


def practice_feedback(description, code, diagram, chat_history, ctx, router: Router):
    """A review at the end of a practice session, in the Feedback panel. It is not a grade, and nothing is marked finished."""
    typed, code = code, with_diagram(code, diagram)
    starter = (ctx.get("starters") or {}).get(ctx.get("lang", "java"), "")
    if not any(m["role"] == "user" for m in chat_history) and (not code.strip() or code.strip() == starter.strip()):
        yield "There is nothing to review yet. Write some code, or ask the coach something, then ask for feedback."
        return
    save_code(ctx, code)
    rated = ctx.get("type") in design.KINDS  # a design has no tests, so a good enough review is what counts it as done
    try:
        review = ""
        for review in router.get(models.grader_for(ctx["model"])).practice_review(description + db.judge_note(ctx["attempt_id"], code) + checked(chat_history, typed, ctx, final=True), chat_history, code, rated=rated):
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
        tools["run_tests"] = ("Run the candidate's current code on the test cases they can see. Returns the pass/fail output.", {}, lambda: unforge(run_solution(code, problem["tests"] or "", ctx, lang)))  # their code can print anything
    p = bank.get(bank.slug_of(ctx)) if ctx["type"] == "coding" and bank.slug_of(ctx) else None
    if p and lang != "c":
        def run_input(call: str) -> str:
            asked = facts.inputs(f"{p['method']}({call.strip()})", p) or facts.inputs(call, p)  # with or without the method's name
            if not asked:
                return f"That is not one input for this problem. Write it like this: {bank.visible_tests(p).splitlines()[0].split(runner.SEP)[0]}"
            got = facts.outputs(code, p, asked[:1], lang)
            if not got:
                return "Their code could not be run on it just now, so do not state a result for it."
            correct = facts._verdict(code, ctx, lang, p["slug"], solution_judge(ctx, lang))[0].startswith("Accepted")
            return f"{facts.show(p, asked[0])} returns {got[0][1]}{facts.outside(p, asked[0])}. " + (
                "Their code is not accepted, so this can differ from the right answer." if not correct
                else "Their code is accepted on every stored test, so this is the right answer." if facts.proven(p, *got[0])
                else "Their code is accepted, but the stored tests do not cover this, so it is not proof of the right answer.")

        tools["run_input"] = ("Run the candidate's current code on one input of your choice and get the real result.", {"call": f"The arguments as plain JSON values, for example {bank.visible_tests(p).splitlines()[0].split(runner.SEP)[0]}"}, run_input)
    return {**tools, **warmup.tools(ctx)}


def private(history, code, ctx) -> str:
    """What only the interviewer gets with this message: the plan of a warmup, or the checked facts."""
    return warmup.note(ctx) or checked(history, code, ctx)


def checked(history, code, ctx, final: bool = False) -> str:
    """The facts the platform can establish itself about this code and this conversation, for the model that answers or grades."""
    lang = langs.norm((ctx or {}).get("lang"))
    return facts.note(history, code, ctx, lang, solution_judge(ctx, lang), final)


def send_and_record(code, previous_code, chat_history, chat_display, ctx, diagram="", aloud="", *, router: Router):
    if ctx.get("deadline") and time.time() > ctx["deadline"]:
        chat_display.append([None, "Time is up. The interview ends now and is graded."])
        yield chat_history, chat_display, previous_code
        return
    if is_closed(ctx):
        chat_display.append([None, CLOSED])
        yield chat_history, chat_display, previous_code
        return
    build = ade.base_for(ctx) if ctx.get("mode") == "interview" else None  # the assistant of a build round answers
    if build and (no := ade.refusal(chat_display[-1][0] or "", chat_history)):
        chat_display.append([None, no])
        yield chat_history, chat_display, previous_code
        return
    raw_code, code = code, with_diagram(code, diagram)
    if not save_code(ctx, code):
        chat_display.append([None, OLD_CODE if refusal(ctx).endswith("newer")
                             else "This interview has ended, so nothing more is saved. Its feedback is in History." if ctx.get("mode") != "practice"
                             else "This attempt was deleted, so nothing more is saved. Open the problem again to go on."])
        yield chat_history, chat_display, previous_code
        return
    if ctx.get("mode") == "practice" and not teaching_on() and models.has_ai():  # the teacher is switched off: no model call, just say so
        chat_display.append([None, TEACH_OFF])
        yield chat_history, chat_display, previous_code
        return
    if meeting := bool(ctx.get("intro")):  # their code is not looked at yet, and still counts as new when the interview begins
        code = previous_code
    # The question is stored before the model is asked (which costs money and takes time): a page loaded meanwhile then has it too, and an older page stops here.
    sends = chat_display[-1][0] is not None or code != previous_code
    if not save_chat(ctx, LLMManager.update_chat_history(code, previous_code, [*chat_history], chat_display) if sends else chat_history):
        chat_display.append([None, OLD_CHAT])
        yield chat_history, chat_display, previous_code
        return
    before = len(chat_history)
    if code != previous_code and code.strip():
        db.add_submission(ctx["attempt_id"], code)
    try:
        llm = router.get(ctx.get("chat_model") or ctx["model"])
    except APIError as e:
        save_chat(ctx, chat_history, reply=True)  # it was not sent after all
        chat_display.append([None, str(e)])
        yield chat_history, chat_display, previous_code
        return
    if not build:
        chat_history[:] = persona.told(chat_history, persona.name_of(ctx.get("attempt_id")))
    if ctx.get("mode") == "practice":  # a lesson only in practice, never in a graded interview; read each turn, so the switch works mid-conversation
        chat_history[:] = with_teaching(chat_history, True)
    chat_history[:] = with_voice(chat_history, bool(aloud))  # aloud: this reply is read out by voice.js
    coding = with_coder(ctx)
    if coding and llm.provider not in agent.PROVIDERS:  # the model was changed since the interview began
        save_chat(ctx, chat_history, reply=True)
        chat_display.append([None, NO_AGENT])
        yield chat_history, chat_display, previous_code
        return
    tools = interviewer_tools(raw_code, ctx) if not coding and not meeting and db.get_setting("agent.enabled", "1") == "1" and agent.usable(llm, chat_history) else None
    try:
        if coding:
            yield from send_request(code, previous_code, chat_history, chat_display, llm, work=lambda history: coder.reply(llm, history, ctx, raw_code))
        elif meeting:
            yield from send_request(code, previous_code, chat_history, chat_display, llm, known=intro.note, work=lambda history: llm.chat(history))
        else:
            yield from send_request(code, previous_code, chat_history, chat_display, llm, tools, lambda history: private(history, raw_code, ctx),
                                    (lambda text: ade.guard(text, build, raw_code, chat_history)) if build else None)
    finally:
        if len(chat_history) != before and not chat_history[-1]["content"]:
            chat_history.pop()  # the model failed before its first word: no empty answer on screen later, or in what a model is sent
        if len(chat_history) != before:
            save_chat(ctx, chat_history, reply=True)


SIM_GRADING = (" In a timed low-level design problem the candidate sat next to a limited assistant instead of an interviewer. It is there to explain the problem and the language, "
               "so a question about syntax or a library costs nothing. Judge the design and the code.")


def timing_note(ctx) -> str:
    if not ctx.get("deadline"):
        return ""
    return _timing(ctx) + (SIM_GRADING if ctx.get("type") == "lld" else "")


def _timing(ctx) -> str:
    used = (ctx.get("ended", time.time()) - ctx["deadline"]) / 60 + ctx["minutes"]
    if used >= ctx["minutes"]:
        return f"\n\nThis was a timed interview of {ctx['minutes']} minutes and the candidate ran out of time. Grade what was finished; unfinished work is a failure."
    return f"\n\nThis was a timed interview of {ctx['minutes']} minutes. The candidate finished in {max(1, round(used))} minutes."


def grill_grading(ctx) -> str:
    """For the grader: a follow-up round was asked for. Not in a timed LLD simulation, whose assistant asks nothing."""
    level, alone = ctx.get("grill", 0), ctx.get("planned", 1) == 1
    if not level or alone and (ctx["type"] not in GRILL_TYPES or ctx.get("minutes") and ctx["type"] == "lld"):
        return ""
    return GRILL_GRADING.format(level=level)


def resume_for(path) -> str:
    """The resume text; says so on screen when it was too long and the end was left out."""
    try:
        text = load_resume_text(path)
    except APIError as e:
        raise gr.Error(str(e), duration=None)
    if CUT_MARK in text:
        gr.Warning("Your resume is longer than the limit, so the interviewer only read the first part. Shorten it" + (", or set RESUME_MAX_CHARS higher in .env." if keys.self_host() else "."), duration=8)
    return text


def clip(text: str, size: int = 6000) -> str:
    return text if len(text) <= size else text[: size // 3] + "\n[...]\n" + text[-size * 2 // 3:]


def transcript_of(history, who_answers: str = "Interviewer", size: int = 6000) -> str:
    lines = []
    for m in history:
        if m["role"] == "system":
            continue
        who, text = (who_answers, m["content"]) if m["role"] == "assistant" else ("Candidate", unforge(m["content"].split(CODE_MARK)[0]))
        lines.append(f"{who}: {text.strip()}")
    return clip("\n".join(lines), size) or "(no messages)"


def interview_sections(ctx, code, chat_history) -> Tuple[str, int, set, str]:
    """Everything the grader needs about every problem of a multi-problem interview: what was asked, how the candidate
    worked with the interviewer, what the judge said about each submission, and the code they ended with. Last, what the platform measured on each, for under the grade."""
    rows = db.query("SELECT * FROM attempts WHERE interview_id = ? ORDER BY id", ctx["interview_id"])
    now, parts, types, results = ctx.get("ended", time.time()), [], set(), []
    for i, a in enumerate(rows, 1):
        p = db.get_problem(a["problem_id"])
        live = a["id"] == ctx["attempt_id"]
        history = chat_history if live else [{"role": m["role"], "content": m["content"]} for m in db.query("SELECT role, content FROM messages WHERE attempt_id = ? ORDER BY id", a["id"])]
        last = db.query("SELECT code FROM submissions WHERE attempt_id = ? ORDER BY id DESC LIMIT 1", a["id"])
        final = code if live else (a["code"] or (last[0]["code"] if last else ""))
        spent = round(((rows[i]["started_at"] if i < len(rows) else now) - a["started_at"]) / 60)
        types.add(p["type"])
        about = {"type": p["type"], "problem_id": p["id"], "lang": a["lang"]}
        parts.append(f"=== PROBLEM {i} of {ctx['planned']}: {p['title']} ({TYPE_NAMES.get(p['type'], p['type'])}, {p['difficulty']}), about {max(1, spent)} min on it ===\n"
                     f"{clip(p['statement'], 1500)}{db.judge_note(a['id'], final)}{checked(history, final, about, final=True)}\n\nTRANSCRIPT:\n{transcript_of(history)}\n\nFINAL CODE/NOTES:\n{clip(unforge(final)) or '(nothing written)'}")
        results.append(measured({**about, "attempt_id": a["id"]}, final, f"Problem {i}: "))  # after checked(), which runs the code
    for i in range(len(rows) + 1, ctx["planned"] + 1):
        parts.append(f"=== PROBLEM {i} of {ctx['planned']}: never started ===")
    head = f"INTERVIEW: {ctx['planned']} problems planned, {len(rows)} attempted, {str(ctx['minutes']) + ' minutes allowed' if ctx['minutes'] else 'no time limit'}."
    return head + timing_note(ctx) + grill_grading(ctx) + "\n\n" + "\n\n".join(parts), len(rows), types, "".join(results)


def measured(ctx, code: str, label: str = "") -> str:
    """What the platform counted itself, printed next to the model's grade so the two can be compared. No model writes this."""
    if ctx["type"] != "coding":
        return ""
    slug = bank.slug_of(ctx)
    verdict, output = facts.known_verdict(code, ctx, langs.norm(ctx.get("lang")), slug)
    failed = re.findall(r"^(?:FAIL|ERROR|TIMEOUT)  Test (\d+)  ", output, re.M)
    tests = "every stored test" if slug else "the test cases saved with this problem"
    judged = [r["verdict"] for r in db.query("SELECT verdict FROM submissions WHERE attempt_id = ? AND verdict != '' ORDER BY id", ctx["attempt_id"])]
    first = next((i for i, v in enumerate(judged, 1) if v.startswith("Accepted")), 0)
    return (f"\n- {label}final code on {tests}: **{verdict or 'not run'}**" + (f" (first failing: test {', '.join(failed[:3])})" if failed else "")
            + f". Submitted {len(judged)} time{'' if len(judged) == 1 else 's'}" + (f", first accepted on try {first}." if first else "."))


TYPE_NAMES = {v: k for k, v in interview_types}


GRADING = "This interview is being graded. The result will be in History in a minute or two."


def hand_in(code, previous_code, chat_history, ctx) -> None:
    """Store the last words and the last code. From here on everything the grade needs is in the database."""
    if code != previous_code and code.strip():  # written but never sent: still a submission, and still graded
        db.add_submission(ctx["attempt_id"], code)
        if ctx["type"] != "ade":  # there it is no message: it would count as one to the assistant
            chat_history.append({"role": "user", "content": "(final code, submitted on finish)" + CODE_MARK + code})
    save_chat(ctx, chat_history)


def grade_stored(attempt_id: int, router: Router) -> None:
    """Grade an interview that has ended from what is stored of it: its page is gone, or was never told how it went (api/jobs.py). Raises when that does not work."""
    a = db.get_attempt(attempt_id)
    late = bool(a) and a["ended_at"] is None and db.time_up(attempt_id)  # nobody pressed End: see book_review and out_of_date
    if late:
        a = db.get_attempt(attempt_id)
    if not a or a["mode"] != "interview" or a["ended_at"] is None or a["feedback"] is not None:  # deleted, taken up again, or graded just before the app stopped
        return
    p, group = db.get_problem(a["problem_id"]), db.query("SELECT minutes, planned, deadline FROM interviews WHERE id = ?", a["interview_id"])
    ctx = {"type": p["type"], "mode": "interview", "problem_id": p["id"], "attempt_id": a["id"], "interview_id": a["interview_id"], "model": a["model"], "lang": a["lang"], "grill": a["grill"],
           "ended": a["ended_at"], **(group[0] if group else {"minutes": 0, "planned": 1, "deadline": 0})}
    if p["type"] == "ade":
        about = ade.kept(a["id"])
        ctx.update(ade=about, minutes=ade.minutes(about, ade.round_of(ctx)))
    history = [{"role": "system", "content": ""}, *db.query("SELECT role, content FROM messages WHERE attempt_id = ? ORDER BY id", a["id"])]
    if late and p["type"] != "ade" and (not code_langs(p["type"]) or a["lang"] in db.drafts_of(a)):  # there is no draft while the code is only the starter
        last = db.query("SELECT code FROM submissions WHERE attempt_id = ? ORDER BY id DESC LIMIT 1", a["id"])
        hand_in(a["code"], last[0]["code"] if last else "", history, ctx)
    for _ in grade_interview(p["statement"], a["code"], history, ctx, router):
        pass


def intro_after(ctx, chat_display):
    """The introduction once a reply is there, for the page. Without a model there is none (the chat says so, and does not keep the question): then it is over too."""
    if not ctx.get("intro") or not intro.is_open(ctx["attempt_id"]):  # it ended while the reply was on its way: nothing may bring it back
        return gr.skip()
    said = intro.spoken(intro.talk(ctx["attempt_id"]))
    unanswered = sum(user is not None for user, _ in chat_display) > sum(m["role"] == "user" for m in said)
    return "ready" if unanswered else intro.state(said)


def finish_interview(description, code, previous_code, chat_history, ctx, diagram="", *, router: Router):
    if is_closed(ctx):
        yield f"**This interview was closed**, so it was not graded.\n\n{CLOSED}"
        return
    if ctx.get("intro"):  # nothing said there is graded
        ctx, chat_history = end_intro(ctx, description)
    if not being_graded(ctx["attempt_id"]) and db.is_open(ctx["attempt_id"]) and not chat_current(ctx):  # it would be graded without what was said since
        yield out_of_date(ctx, OLD_CHAT)
        return
    code = with_diagram(code, diagram)
    if not save_code(ctx, code, end=True):
        if db.is_open(ctx["attempt_id"]):  # there is newer code than this page has: grading either one from here would lose work
            yield out_of_date(ctx, OLD_CODE)
            return
        yield "**This interview has already ended.** " + (GRADING if being_graded(ctx["attempt_id"]) else "Its feedback is in History.")
        return
    ctx = {**ctx, "ended": time.time()}
    try:
        hand_in(code, previous_code, chat_history, ctx)
        jobs.begin(ctx["attempt_id"])  # it outlives this page and this process
    except Exception:
        db.reopen(ctx["attempt_id"])  # nothing was graded: they can press End again
        raise
    said = queue.Queue()

    def work():
        error = None
        try:
            for text in grade_interview(description, code, chat_history, ctx, router):
                said.put((text, None))
        except Exception as e:
            if not isinstance(e, APIError):
                logging.getLogger(__name__).exception("grading failed")  # the page may be gone
            error = e
        try:
            said.put(not_graded(ctx, error) if error else (None, jobs.done(ctx["attempt_id"])))
        except Exception as e:
            logging.getLogger(__name__).exception("grading could not be closed")
            said.put((None, error or e))
        finally:
            said.put((None, None))

    # In a thread of its own: Gradio stops an event when its page is reloaded or closed.
    threading.Thread(target=contextvars.copy_context().run, args=(work,), daemon=True, name="grading").start()
    while True:
        text, error = said.get()
        if error:
            raise error
        if text is None:
            break
        yield text


def not_graded(ctx, error: Exception) -> Tuple[Optional[str], Optional[Exception]]:
    """(what the page says, the error it raises). With time left on the clock the interview goes on. When there is none it stays closed, and the grade is tried again."""
    if ctx.get("deadline") and time.time() > ctx["deadline"] - 5:  # the page pressed End when the clock ran out: there is nothing to go back to
        jobs.failed(ctx["attempt_id"], error)
        why = f"\n\n{error}" if isinstance(error, APIError) else ""
        return f"**Grading did not work yet**, so there is no score. It is tried again by itself in a minute, and the result will be in History. Your chat and code are saved.{why}", None
    jobs.done(ctx["attempt_id"])
    db.reopen(ctx["attempt_id"])
    book_review(ctx)
    return (f"**Grading failed**, so this attempt has no score. Your chat and code are saved in History.\n\n{error}", None) if isinstance(error, APIError) else (None, error)


def grade_interview(description, code, chat_history, ctx, router: Router):
    graded = any(m["role"] == "user" for m in chat_history)
    grader = models.grader_for(ctx["model"])
    group, ai_round = ctx.get("planned", 1) > 1, ctx["type"] == "ade" and ctx.get("interview_id")
    if ai_round:
        sections, found = debrief.evidence(ctx)
        graded = found["warmup"] or found["asked"] or found["touched"] or found["review"]
    elif group:
        sections, attempted, types, results = interview_sections(ctx, code, chat_history)
        graded = True
    feedback = ""
    if ai_round:
        stream = debrief.write(router.get(grader), sections, found["agent"]) if graded else ["You ended this interview before you said or built anything, so there is nothing to grade."]
    elif group:
        stream = router.get(grader).grade_interview(sections, types.pop() if len(types) == 1 else "custom", ctx["planned"])
    else:
        stream = router.get(grader).end_interview(description + timing_note(ctx) + grill_grading(ctx) + db.judge_note(ctx["attempt_id"], code) + checked(chat_history, code, ctx, final=True), chat_history, ctx["type"], code=code)
    for feedback in stream:
        feedback = db.unfence(feedback)
        yield feedback
    overall = None
    if graded and ai_round:
        feedback, overall = debrief.report(feedback, found)
    if graded:
        if not group:
            results = measured(ctx, code)
        if not ai_round and results:
            feedback += f"\n\n---\n**Measured by running the code**\n{results}"
        feedback += integrity.summary([r["id"] for r in db.query("SELECT id FROM attempts WHERE interview_id = ? ORDER BY id", ctx["interview_id"])] if ctx.get("interview_id") else [ctx["attempt_id"]])
        feedback += f"\n\n---\nGraded by {models.label(grader)}"
        yield feedback
    per = {}  # the score of each problem; without one it is the overall score
    if not ai_round:
        overall = db.parse_score(feedback) if graded else None
    if group and not ai_round:
        per = {int(n): float(v) for n, v in re.findall(r"^\W*PROBLEM\s+(\d+)\W+([1-5](?:\.\d+)?)\s*/\s*5", feedback, re.M | re.I)}
    with db.transaction():  # all problems of an interview get their grade together
        if group:
            for i, a in enumerate(db.query("SELECT id FROM attempts WHERE interview_id = ? ORDER BY id", ctx["interview_id"]), 1):
                db.finish_attempt(a["id"], feedback, per.get(i, overall))
        else:
            db.finish_attempt(ctx["attempt_id"], feedback, overall)
        if ctx.get("interview_id"):
            db.finish_interview_row(ctx["interview_id"], feedback, overall)
    if graded and not group and not ai_round:
        memory.remember(ctx["attempt_id"])  # after the grade is saved: it reads it back


def verdict_of(output: str) -> str:
    """What Submit records. Empty when nothing was judged (no runner, no tests), so that is not kept as a result."""
    # the last one: the candidate's own code can print such a line too, before the runner does (bank.submit catches one that also stops the runner)
    m = next(reversed([*re.finditer(r"^(\d+)/(\d+) tests passed", output, re.M)]), None)
    score = f" {m[1]}/{m[2]}" if m else ""
    if m and m[1] == m[2]:
        return "Accepted" + score
    if "Compilation failed" in output or "Your code compiles, but" in output:
        return "Compile error"
    if re.search(r"OutOfMemoryError|\bMemoryError\b|std::bad_alloc|heap out of memory", output):
        return "Memory limit exceeded" + score
    if re.search(r"^TIMEOUT\b|took longer than|Infinite loop", output, re.M):
        return "Time limit exceeded"
    if early := re.search(r"^ERROR  The code failed before any test ran\n([\s\S]*)", output, re.M):  # Python and JavaScript, which nothing compiles first
        return "Compile error" if re.search(r"^ *(SyntaxError|IndentationError|TabError)\b", early[1], re.M) else "Runtime error"
    if re.search(r"^ERROR  (?:Test|Solution has no method)|Exception in thread|StackOverflowError|segmentation fault|Traceback \(most recent", output, re.M):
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


def on_call(message, code, previous_code, history, display, ctx, diagram, router: Router):
    """The voice call ends with the warmup: in a build round, or on a page that still shows a warmup that was left, there is nobody to talk to."""
    from ui import voice  # it uses this module's session helpers

    if (ctx or {}).get("type") == "ade" and ctx.get("mode") == "interview" and (ade.building(ctx) or not db.is_open(ctx.get("attempt_id"))):
        try:
            asked = str(json.loads(message)["id"])
        except (ValueError, KeyError, TypeError):
            asked = ""
        return json.dumps({"error": "The interviewer has left, so there is no voice in the build round.", "id": asked}), history, display, previous_code
    return voice.on_call(message, code, previous_code, history, display, ctx, diagram, router=router)


def run_project(code, lang, ctx):
    return ade.run_files(code, lang, ctx)


def submit_solution(code, tests, ctx, lang="java"):
    slug = bank.slug_of(ctx)  # a problem from the bank is judged on all its tests, not just the ones in the box
    output = bank.submit(code, slug, lang) if slug else runlang.run_tests(code, tests, lang)
    verdict = verdict_of(output)
    if not verdict:
        return output
    saved = db.add_submission(ctx["attempt_id"], code, verdict, lang)
    return f"{verdict}{'   (saved to History)' if saved else ''}\n\n{output}"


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
    if not ctx.get("attempt_id"):
        return gr.skip()
    tests = "\n".join(line for line in (tests or "").splitlines() if line.strip() != "=>")  # a case with nothing in it would stop the next run
    if not db.save_attempt_tests(ctx["attempt_id"], tests, ctx.get("page"), ctx.get("base", "")):
        return refusal(ctx)
    # a bank problem's cases are plain values that fit every language; the others are written in one, and are stored for Java only
    if bank.slug_of(ctx) or ctx.get("lang", "java") == "java":
        db.save_tests(ctx["problem_id"], tests)
    return gr.skip()


def starter_of(ctx, router: Router):
    lang = ctx.get("lang", "java")
    return starter_text(ctx, lang, db.get_problem(ctx["problem_id"])["statement"], router.maybe(ctx["model"]) if lang != "java" else None)


def generate_tests(description, code, existing, ctx, lang, router: Router):
    """Append AI-written test cases to the ones already in the box. Uses the grading model: small models get expected values wrong.
    An expected value is kept only when a second source agrees with it: the learner's code, or else the model working it out again."""
    slug = bank.slug_of(ctx)
    if slug:
        return existing, f"This problem comes with {bank.get(slug)['ntests']} test cases, so none need generating. Run tests uses the ones shown here (you can add your own), and Submit runs all of them."
    try:
        llm = router.get(models.grader_for(ctx["model"]))
        reply = "".join(llm.get_text(runner.test_prompt(description, code, lang), stream=False, max_tokens=900))
        tests = runner.parse_tests(existing)
        written = [t for t in runner.parse_tests(reply) if t[0] and t not in tests]
        if not written:
            return existing, "The model didn't return any new test cases. Try again, or write one yourself."
        new = confirmed(written, description, code, lang, llm)
    except APIError as e:
        return existing, f"Could not generate test cases: {e}"
    dropped = len(written) - len(new)
    left_out = f" {dropped} left out, because the expected value could not be confirmed." if dropped else ""
    if not new:
        return existing, "The model wrote test cases, but none of their expected values could be confirmed, so none were added. Try again, or write one yourself."
    text = "\n".join(f"{call}{runner.SEP}{expected}" for call, expected in tests + new)
    return text, f"Added {len(new)} test cases.{left_out} They are AI-written, so if one looks wrong, check its expected value (you can edit it)."


def same_value(text: str) -> str:
    """One spelling per value: a model writes new int[]{18L} in one reply and [18] in the next. Text in quotes stays as it is."""
    parts = re.split(r"""("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""", text.strip().strip("`").rstrip(";"))
    for i in range(0, len(parts), 2):
        s = re.sub(r"\s+", "", parts[i])
        s = re.sub(r"new\w+\[0\](?:\[\])*", "[]", s)
        s = re.sub(r"new\w+(?:\[\])+(?=\{)|(?:std::)?vector<[\w:<>,]*>(?=\{)|(?:List\.of|Arrays\.asList)(?=\()", "", s)
        parts[i] = re.sub(r"(?<=\d)(?:\.0+)?[lLdDfF]?\b(?!\.)", "", s.translate(str.maketrans("{}()", "[][]")))
    return "".join(parts)


def confirmed(cases, description, code, lang, llm) -> list:
    """The AI-written cases whose expected value a second source agrees with."""
    output = runlang.run_tests(code, "\n".join(f"{call}{runner.SEP}{expected}" for call, expected in cases), lang)
    passed = {int(n) for n in re.findall(r"^PASS  Test (\d+)  ", output, re.M)}
    open_ = [i for i in range(1, len(cases) + 1) if i not in passed]
    if open_:
        reply = "".join(llm.get_text(runner.recheck_prompt(description, [cases[i - 1][0] for i in open_]), stream=False, max_tokens=3000))
        again = {int(n): same_value(value) for n, value in re.findall(r"^[\s*]*ANSWER (\d+)\**:[ *]*(.+?)\**$", reply, re.M)}
        passed |= {i for n, i in enumerate(open_, 1) if again.get(n) == same_value(cases[i - 1][1])}
    return [case for i, case in enumerate(cases, 1) if i in passed]


def change_html(change: Dict[str, Any], left: int) -> str:
    """One proposal of the coding agent: which file, why, and the lines as a diff."""
    e, (plus, minus) = html.escape, coder.count(change)
    file, why = e(change["file"]), f'<p>{e(change["why"])}</p>' if change["why"] else ""
    more = f"<span>{left} more after this</span>" if left else ""
    return (f'<section class="change" aria-label="Proposed change to {file}"><header><b>{file}</b><span>{plus} added, {minus} removed</span>{more}</header>{why}'
            f'{diff_html(change["diff"], "Lines that would change")}</section>')


def diff_html(diff: str, label: str) -> str:
    kinds, lines = {"+": ("add", "+"), "-": ("del", "\u2212")}, []
    for i, line in enumerate(diff.splitlines()):
        if line.startswith("@@"):
            lines += ['<span class="gap">...</span>'] if i else []  # the first one only says where the diff starts
            continue
        kind, sign = kinds.get(line[:1], ("same", " "))
        lines.append(f'<span class="{kind}"><i>{sign}</i>{html.escape(line[1:])}</span>')
    return f'<div class="changed-lines" tabindex="0" role="region" aria-label="{html.escape(label)}">{"".join(lines)}</div>'


def with_coder(ctx) -> bool:
    """A graded build round with the coding agent as the assistant."""
    return ade.with_agent(ctx) and ade.building(ctx)


def agent_parts(ctx, working: bool = False) -> list:
    """What stands between the chat and the message box in a round with the coding agent: what it did and its first open proposal, the buttons, and which proposal they are about."""
    if not (ctx or {}).get("attempt_id") or not with_coder(ctx):
        return [gr.update(value="", visible="hidden"), box(), 0]
    did, open_ = coder.steps(ctx["attempt_id"]), [] if working else coder.waiting(ctx["attempt_id"])
    did = f"{did} Working...".strip() if working else did
    text = (f'<p class="did" role="status">{html.escape(did)}</p>' if did else "") + (change_html(open_[0], len(open_) - 1) if open_ else "")
    return [gr.update(value=text, visible=visible_if(bool(text))), box(bool(open_)), open_[0]["id"] if open_ else 0]


def agent_turn(events, ctx):
    """The updates of the agent's reply, ten a second at most, and what it is doing. That is read again only when the text has not grown: then it took a step."""
    out, last, at = None, None, 0.0
    try:
        for out in events:
            text, now = "".join(m or "" for _, m in out[1]), time.monotonic()
            if text == last or last is None:
                yield *out, gr.skip(), *agent_parts(ctx, True)
            elif now - at >= 0.1:
                yield *out, gr.skip(), *[gr.skip()] * 3
                at = now
            last = text
    except Exception:
        if out:
            yield *out, gr.skip(), *agent_parts(ctx)  # what it proposed before it broke off is there to be decided
        raise
    if out:
        yield *out, gr.skip(), *agent_parts(ctx)


def decide_change(accept: bool, code, ctx, change_id):
    """Accept or decline: only this puts a proposal in the candidate's code. -> (code, what is open now)"""
    new, why = coder.decide(ctx, code, change_id, accept, lambda text: save_code(ctx, text)) if with_coder(ctx) else (None, "")
    if why:
        gr.Info(why, duration=6)
    return gr.skip() if new is None else new, *agent_parts(ctx)


RUNNING = '<p class="cases-empty" role="status">Running your code...</p>'
NOT_RUN = '<p class="cases-empty">This did not run.</p>'  # the message at the top says why


def result_html(output: str) -> str:
    """Test and compiler output, with success in green, failure in red and warnings in amber."""
    if not output:
        return '<p class="cases-empty">Run your code to see the result here.</p>'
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


def head_html(title: str) -> str:
    return (f'<div class="panel-head" title="Drag to move this panel"><span class="panel-title">{title}</span><i aria-hidden="true"></i>'
            f'<button type="button" class="icon-btn expand" aria-pressed="false" title="Expand {title}" aria-label="Expand {title}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7"/></svg></button></div>')


def panel_head(title: str, elem_id: str = None):
    """Title bar of a panel: drag it to swap panels, or expand the panel over the whole workspace (layout.js handles both)."""
    return gr.HTML(head_html(title), elem_id=elem_id)


# The bar above the panels. layout.js fills in the name, timer.js the clock; the buttons beside it are Gradio's.
SESSION_HEAD = """<button type="button" id="session_back" class="icon-btn" title="Back" aria-label="Back"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg></button><b id="session_name"></b><button type="button" id="intro_skip" data-intro-go>Skip introduction</button><span id="interview_timer" role="timer" aria-label="Time left" hidden></span>"""


def intro_html(ctx) -> str:
    """The screen of an introduction. intro.js fills in the talk from the chat, which is out of sight meanwhile, and answers through it."""
    if not ctx.get("intro"):
        return ""
    timed = ctx.get("minutes")
    return f"""<div id="intro"><div class="intro-top"><p id="intro_you"></p><p id="intro_words" aria-live="polite">{welcome(ctx)}</p></div>
<canvas id="intro_look" aria-hidden="true"></canvas>
<div class="intro-low"><div id="intro_bar"><div id="intro_call"></div><textarea id="intro_answer" rows="1" aria-label="Your answer" aria-describedby="intro_words" placeholder="{ASK_INTRO}"></textarea><button type="button" id="intro_send">Send</button></div>
<button type="button" id="intro_ready" data-intro-go>I'm ready, {"let's begin" if ctx.get("type") == "ade" else "show me the problem"}</button>
<p class="intro-open">Not graded{", and the clock has not started" if timed else ""}. Two or three easy questions, then the interview begins.</p>{'<p class="intro-ready">Your clock starts when you press it.</p>' if timed else ""}</div></div>"""


# Up to 900 px one panel is shown at a time
PANEL_TABS = '<div id="panel_tabs" role="tablist" aria-label="Panels">' + "".join(
    f'<button type="button" role="tab" data-show="{k}" aria-selected="{str(k == "problem").lower()}">{t}</button>' for k, t in (("problem", "Problem"), ("code", "Code"), ("console", "Tests"), ("chat", "Chat"))) + "</div>"

IDE_SHELL = """<div id="ide_shell">
  <aside id="ide_files" aria-label="Files"><div class="ide-files-head"><span>Files</span><button type="button" id="ide_new" title="New file" aria-label="New file">+</button></div><ul id="ide_filelist"></ul></aside>
  <div id="ide_size" role="separator" aria-orientation="vertical" aria-label="Resize the file list" title="Drag to resize" tabindex="0"></div>
  <div id="ide_main"><div id="ide_tabbar"><div id="ide_tabs" role="tablist"></div><button type="button" id="ide_close_all" hidden>Close all</button></div><p id="ide_empty" hidden>No file is open. Pick one from the list.</p><div id="monaco"></div>
    <div id="ide_status"><span id="ide_pos">Ln 1, Col 1</span><span id="ide_info"></span></div></div></div>"""


def change_code_area(interview_type: str, lang: str = "java") -> Tuple[str, str]:
    """Editor caption and Monaco language for the interview type (and, for the code interviews, the chosen language)."""
    return {
        "coding": ("Your code goes with your next message.", langs.monaco(lang)),
        "lld": ("Your files go with your next message.", langs.monaco(lang)),
        "sql": ("Your query goes with your next message.", "sql"),
        "system_design": ("Notes: requirements, estimates, APIs. Sent with your diagram.", "markdown"),
    }.get(interview_type, ("Your notes go with your next message.", "markdown"))


def lang_parts(lang: str, interview_type: str):
    """What changes with the language: editor caption, Monaco language, whether the multi-file IDE view applies (LLD, in any language), and the hints."""
    lang = langs.norm(lang) if code_langs(interview_type) else "java"
    label, monaco = change_code_area(interview_type, lang)
    info, hint = langs.DEBUG_HINT[lang]
    return label, monaco, "ide" if interview_type == "lld" else "", gr.update(info=info, placeholder=hint), langs.EXAMPLES[lang]


def switch_language(lang, code, tests, ctx, history, description, router: Router):
    """The language dropdown. Each language keeps its own draft, so switching back and forth loses nothing."""
    lang, old = langs.norm(lang), ctx.get("lang", "java")
    if lang == old or not ctx.get("attempt_id"):
        return [gr.skip()] * 9
    drafts = {**ctx.get("drafts", {}), old: {"code": code, "tests": tests}}
    starters = dict(ctx.get("starters", {}))
    draft = drafts.get(lang)
    if lang not in starters and (not draft or starter_known(ctx, lang)):  # a model is not asked for a starter nobody will see
        starters[lang] = starter_text({**ctx, "starters": starters}, lang, description, router.maybe(ctx["model"]))
    java_tests = db.get_problem(ctx["problem_id"])["tests"]
    new_tests = tests if bank.slug_of(ctx) else draft["tests"] if draft and "tests" in draft else java_tests if lang == "java" else ""
    if not save_code(ctx, code):  # the interview has ended, or there is newer code
        return [gr.skip()] * 9
    ctx = {**ctx, "lang": lang, "drafts": drafts, "starters": starters}
    shown = draft["code"] if draft else starters[lang]
    db.set_lang(ctx["attempt_id"], lang, shown, ctx.get("page"))
    db.set_setting("code.lang", lang)
    label, monaco, mode, debug_hint, example = lang_parts(lang, ctx["type"])
    return (ctx, shown, starters.get(lang, ""), gr.update(value=new_tests, placeholder=example),
            label, monaco, mode, debug_hint, with_language(history, lang))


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
    demo: gr.Blocks, router: Router
) -> gr.Tab:
    """
    Create the problem-solving UI for the interview application.

    Args:
        router (Router): Picks the LLM for each interview type.

    Returns:
        gr.Tab: Gradio tab containing the problem-solving UI.
    """
    from ui import voice  # it uses this module's session helpers

    def left(c) -> bool:
        """The introduction this event began in is over. The page has the interview's chat by now, which is what gets graded, and what was said before must not replace it."""
        return bool(c.get("intro")) and not intro.is_open(c["attempt_id"])

    def reply(*args):
        shown, c = args[3:5]
        if not c.get("intro") and shown and shown[0][1] == welcome(c):  # typed in the introduction, and Skip got here first: it is no answer of the interview, which is graded
            yield gr.skip(), first_lines(c), *[gr.skip()] * 5
            return
        events = send_and_record(*args, router=router)
        if with_coder(c):
            yield from agent_turn(events, c)
        else:
            for out in voice.spoken(events):
                if left(c):
                    return
                yield *out, *[gr.skip()] * 3

    with gr.Tab("Interview", render=False, elem_id="tab", id="interview") as problem_tab:
        if os.getenv("IS_DEMO"):
            gr.Markdown(DEMO_MESSAGE)
        chat_history = gr.State([])
        previous_code = gr.State("")
        ctx = gr.State({})
        with gr.Column(elem_id="interview_home"):
            hi_markdown = gr.Markdown(
                HOME_HEADING, elem_id="interview_head"
            )
            gr.HTML('<div id="resume_card" class="unfinished" hidden><p><b></b><span></span></p><a class="cta" href="#session"></a></div>')
            unfinished = gr.HTML(elem_id="unfinished")

            with gr.Row(elem_id="iv_cols"):  # side by side on a wide screen (style.css)
                with gr.Column(elem_id="iv_form"):
                    form_head("What do you want to practice?")
                    interview_type_select = gr.Radio(show_label=False, container=False, choices=TILES, value=db.RANDOM, elem_id="interview_type_select")
                    with gr.Column(elem_id="ade_box"):  # shown for Build with AI in place of the difficulty and topics (style.css)
                        gr.HTML(ADE_ABOUT + ("" if ade.agent_on() else ADE_YOURS))
                        with gr.Row():
                            ade_role = gr.Textbox(label="The role you are going for", placeholder="Backend Developer", max_lines=1, max_length=ade.LIMITS["role"], min_width=200, elem_id="ade_role")
                            ade_focus = gr.Textbox(label="What you work with", placeholder="Java, Spring, PostgreSQL, testing", max_lines=1, max_length=ade.LIMITS["focus"], min_width=240)
                        with gr.Row():
                            ade_level = gr.Radio(label="Level", choices=list(ade.LEVELS), value="Mid-level", elem_classes=["choice"], min_width=260)
                            ade_lang = gr.Radio(label="Language of the codebase", choices=[(name, key) for key, name in ade.LANGS.items()], value="python", elem_classes=["choice"], min_width=240)
                        ade_helper = gr.Radio(label="Your assistant in the build round", choices=[("Limited assistant", "limited"), ("Coding agent", "agent")], value="limited", elem_classes=["choice"], elem_id="ade_helper", visible=ade.agent_on(),
                                              info="The limited assistant explains syntax and errors, and you write the code. The coding agent reads your files, runs the checks and proposes changes, and you accept or decline each one. "
                                                   "It needs a cloud model for Build with AI.")
                        ade_background = gr.Textbox(label="Your background, if you like", placeholder="What you have built, and what you are good or less good at.", lines=3, max_length=ade.LIMITS["background"])
                        ade_time = gr.Checkbox(label="I need more time", value=False, container=False, info="Half as much again for every round. It is not mentioned as a weakness in the grade.")
                    form_head("How many problems?")
                    count_select = gr.Radio(label="How many problems?", show_label=False, container=False, choices=["1", "2", "3", "4", "5", ("Random (1 to 3)", "random")], value="1",
                                            elem_id="count_select", elem_classes=["choice"])
                    form_head("Difficulty")
                    difficulty_select = gr.Radio(show_label=False, container=False, choices=[RANDOM_CHOICE, "Easy", "Medium", "Hard"], value=db.RANDOM,
                                                 elem_id="difficulty_select", elem_classes=["choice"])
                    form_head("Topics", "Pick one or several, or type your own")
                    topic_select = gr.Dropdown(show_label=False, container=False, choices=topic_choices(db.RANDOM), value=[db.RANDOM], multiselect=True, allow_custom_value=True, elem_id="topic_select")
                    ai_written = gr.Checkbox(label="Surprise me with a problem never seen before", value=False, elem_id="ai_written")
                    gr.HTML(TIPS, elem_id="iv_tips")
                    with gr.Column(elem_id="grill_box"):  # layout.js hides it for the types it does not fit; the level shows once it is ticked (style.css)
                        grill = gr.Checkbox(label="Grill me with follow-up questions", value=False, elem_id="grill", container=False,
                                            info="Once your solution is done, the interviewer keeps going deeper on it. Your answers count toward the grade.")
                        grill_level = gr.Radio(label="How hard", choices=GRILL_LEVELS, value=50, elem_id="grill_level", elem_classes=["choice"], container=False)
                    with gr.Accordion("Your resume (PDF, MD or TXT)", open=False, elem_id="iv_resume"):
                        resume_file = gr.File(label="Resume file", show_label=False, file_types=[".pdf", ".md", ".txt"], type="filepath")
                    with gr.Accordion("More options: notes, timed simulation", open=False, elem_id="iv_more"):
                        requirements = gr.Textbox(label="Notes for the interviewer", placeholder="Extra requirements, a target company, or paste a job description.", lines=4, elem_id="requirements",
                                                  info="Used when a problem is written for you. Coding, Low-level design and System design use ready problems, unless you tick \"Surprise me with a problem never seen before\".")
                        timed = gr.Checkbox(label="Timed simulation", value=False, elem_id="timed", container=False, info="One clock for every problem. Time up means it is graded.")
                        minutes = gr.Slider(5, 180, value=45, step=5, label="Minutes", visible="hidden", elem_id="minutes")
                        timed_note = gr.Markdown(
                            "In a low-level design simulation the interviewer is replaced by a limited assistant: it explains the problem and shows small language examples, nothing more.",
                            visible="hidden", elem_id="timed_note",
                        )
                    with gr.Column(elem_id="conduct_box"):
                        conduct = gr.Radio(label="During a graded interview", choices=integrity.CHOICES, value=None, elem_id="conduct", elem_classes=["choice"], info=CONDUCT)
                    look = gr.Textbox("", show_label=False, container=False, elem_id="look_pick", elem_classes=["offscreen"])
                    with gr.Row(elem_id="iv_bar"):
                        gr.HTML('<b id="iv_summary"></b>', elem_id="iv_summary_host")  # layout.js writes what is chosen
                        start_btn = gr.Button("Generate a problem", variant="primary", elem_id="start_btn", scale=0, min_width=0)
                with gr.Column(elem_id="iv_side", min_width=0):
                    form_head("Ways to talk", "You choose once the interview is open")
                    gr.HTML('<div id="voice_pick"></div>')  # drawn by voice.js, which knows what this browser and this account can do

        with gr.Column(elem_id="interview_session"):
            # Workspace: four panels in a grid. ui/assets/layout.js makes them resizable and movable.
            with gr.Row(elem_id="session_bar"):
                gr.HTML(SESSION_HEAD, elem_id="session_head")
                next_btn = gr.Button("Next problem", size="sm", interactive=False, visible="hidden", elem_id="next_btn", min_width=80, scale=0)
                review_btn = gr.Button("Get feedback", size="sm", visible="hidden", elem_id="review_btn", min_width=80, scale=0)
                exit_btn = gr.Button("Save and exit", size="sm", visible="hidden", elem_id="exit_btn", min_width=80, scale=0)
                end_btn = gr.Button("End the interview", size="sm", interactive=False, variant="stop", elem_id="end_btn", min_width=80, scale=0)

            intro_box = gr.HTML(elem_id="intro_box")
            with gr.Column(elem_classes=["off"], elem_id="feedback_box") as feedback_acc:
                with gr.Accordion("Feedback", open=True):
                    interview_time = gr.HTML()
                    feedback = Prose(elem_id=f"feedback", line_breaks=True)
                    feedback_next = gr.HTML(elem_id="feedback_next")

            with gr.Column(elem_classes=["off"], elem_id="post_editor") as post_editor:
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

            gr.HTML(PANEL_TABS, elem_id="panel_tabs_host")
            with gr.Column(elem_classes=["off"], elem_id="ide") as solution_acc:
                with gr.Column(elem_id="panel_problem", min_width=0):
                    panel_head("Problem")
                    with gr.Tabs(elem_id="problem_tabs", overflow_behavior="wrap") as problem_tabset:
                        with gr.Tab("Description", id="description"):
                            problem_meta = gr.HTML(elem_id="problem_meta")
                            description = Prose(elem_id=f"problem_description", line_breaks=True)
                            problem_extra = gr.HTML(elem_id="problem_extra")
                            with gr.Row(elem_id="problem_actions") as problem_actions:
                                save_problem_btn = gr.Button("Save problem", size="sm", elem_id="save_problem_btn", scale=0, min_width=130)
                                list_btn = gr.HTML(elem_id="problem_list_btn")
                        with gr.Tab("Solutions", id="solutions") as solutions_tab:
                            solutions_view = gr.HTML(elem_id="solutions_view")
                            solutions_btn = gr.Button("Show solutions", size="sm", visible="hidden", scale=0, min_width=150, elem_id="solutions_btn")
                        with gr.Tab("Community", id="community", elem_id="community_tab") as community_tab:
                            community_none = gr.Markdown("Community solutions are shared on problem-bank problems in practice mode.")
                            with gr.Column(elem_classes=["off"]) as community_acc:
                                with gr.Row():
                                    write_btn = gr.Button("Write a solution", size="sm", scale=0, min_width=150)
                                    edit_btn = gr.Button("Edit my post", size="sm", elem_classes=["off"], scale=0, min_width=130)
                                    delete_btn = gr.Button("Delete my post", size="sm", elem_classes=["off"], scale=0, min_width=130, elem_id="delete_post")
                                community_view = gr.HTML(elem_id="community_view")
                                post_key = gr.State("")
                        with gr.Tab("Submissions", id="submissions"):
                            submissions_view = gr.HTML(elem_id="submissions_view")

                with gr.Column(elem_id="panel_code", min_width=0):
                    code_head = panel_head("Code")
                    with gr.Column(elem_classes=["off"]) as canvas_acc:
                        gr.HTML('<div id="drawio"></div>')
                    diagram_xml = gr.Textbox(show_label=False, container=False, elem_id="diagram_xml", elem_classes=["offscreen"])
                    with gr.Row(elem_id="code_bar"):
                        code_label = gr.Markdown(change_code_area("coding")[0], elem_id="code_label")
                        lang_select = gr.Dropdown(langs.CHOICES, value="java", show_label=False, container=False, interactive=False, visible="hidden",
                                                  elem_id="lang_select", scale=0, min_width=130, filterable=False)
                        format_btn = gr.Button("Format code", size="sm", elem_id="format_btn", scale=0, min_width=0)
                        reset_btn = gr.Button("Reset code", size="sm", elem_id="reset_btn", scale=0, min_width=0)
                    gr.HTML(IDE_SHELL, elem_id="monaco_host")
                    code = gr.Textbox(show_label=False, container=False, lines=25, max_lines=25, elem_id="code")
                    deadline = gr.Textbox("", show_label=False, container=False, elem_id="deadline", elem_classes=["offscreen"])
                    session_state = gr.Textbox("", show_label=False, container=False, elem_id="session_state", elem_classes=["offscreen"])
                    session_mode = gr.Textbox("", show_label=False, container=False, elem_id="session_mode", elem_classes=["offscreen"])  # "practice" or "interview": only an interview needs protecting
                    attempt_ref = gr.Textbox("", show_label=False, container=False, elem_id="attempt_ref", elem_classes=["offscreen"])  # the open attempt, so a reload can reopen it
                    intro_state = gr.Textbox("", show_label=False, container=False, elem_id="intro_state", elem_classes=["offscreen"])  # the introduction: "open", "ready" after its last question, "" without one
                    intro_go = gr.Button(elem_id="intro_go", elem_classes=["offscreen"])
                    refused = gr.Textbox("", show_label=False, container=False, elem_id="refused", elem_classes=["offscreen"])  # the last refused save, as refusal() says it
                    opened = gr.Textbox("", show_label=False, container=False, elem_id="opened", elem_classes=["offscreen"])  # which request the problem on screen answers
                    code_lang = gr.Textbox("java", show_label=False, container=False, elem_id="code_lang", elem_classes=["offscreen"])
                    code_mode = gr.Textbox("", show_label=False, container=False, elem_id="code_mode", elem_classes=["offscreen"])

                with gr.Column(elem_classes=["off"], elem_id="panel_console", min_width=0) as run_acc:
                    panel_head("Tests")
                    with gr.Row(elem_id="run_bar"):
                        play_btn = gr.Button("Run", size="sm", variant="primary", min_width=80, elem_id="play_btn")
                        run_btn = gr.Button("Run tests", size="sm", min_width=80, elem_id="run_tests_btn")
                        submit_btn = gr.Button("Submit", size="sm", variant="primary", min_width=80, elem_id="submit_btn")
                        compile_btn = gr.Button("Compile", size="sm", min_width=80, elem_id="compile_btn")
                        tests_btn = gr.Button("Generate tests", size="sm", min_width=80, elem_id="gen_tests_btn")
                    with gr.Tabs(elem_id="console_tabs", overflow_behavior="wrap") as console_tabs:
                        with gr.Tab("Testcase", id="cases"):
                            gr.HTML('<div id="cases_root" class="cases"></div>')  # drawn by cases.js from the box below
                            with gr.Row(elem_id="cases_foot"):
                                gr.HTML('<button type="button" id="tests_text_btn" class="quiet" aria-expanded="false" aria-controls="tests_text">Edit as text</button>')
                                restore_btn = gr.Button("Restore examples", size="sm", visible="hidden", elem_id="restore_tests", elem_classes=["quiet"], scale=0, min_width=0)
                            with gr.Column(elem_id="tests_text"):  # not an accordion: cases.js needs the box in the page while it is closed
                                tests_box = gr.Textbox(
                                    show_label=False,
                                    info="One per line:  call => expected",
                                    placeholder="twoSum(new int[]{2,7,11,15}, 9) => new int[]{0,1}",
                                    lines=5,
                                    max_lines=15,
                                    elem_id="tests_box",
                                )
                        with gr.Tab("Result", id="result"):
                            run_output = gr.Textbox(show_label=False, placeholder="Run your code to see the result here.", interactive=False, elem_id="run_output", elem_classes=["offscreen"])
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
                            debug_btn = gr.Button("Run", size="sm", scale=0, min_width=80, elem_id="debug_btn")

                with gr.Column(elem_id="panel_chat", min_width=0):
                    chat_head = panel_head("Interviewer")
                    teach = gr.Checkbox(label="AI teaching", value=True, visible="hidden", elem_id="teach_toggle", container=False,
                                        info="Explains how to solve it, why, and what goes wrong otherwise.")
                    gr.HTML('<div id="voice_host"></div>', elem_id="voice_host_block")
                    chat = Chat(label="Chat", show_label=False, buttons=[], elem_id="chat")
                    agent_box = gr.HTML(elem_id="agent_box", visible="hidden")
                    with gr.Row(elem_id="change_bar", elem_classes=["off"]) as change_bar:  # both look the same: neither is the expected answer
                        accept_btn = gr.Button("Accept", size="sm", elem_id="accept_btn", min_width=80)
                        decline_btn = gr.Button("Decline", size="sm", elem_id="decline_btn", min_width=80)
                    change_ref = gr.State(0)
                    msg = gr.Textbox(
                        show_label=False,
                        placeholder=ASK,
                        lines=3,
                        max_lines=3,  # equal to lines: turns off gradio autosize so the drag handle sticks
                        elem_id="msg",
                    )
                    with gr.Row(elem_id="chat_bar"):
                        clear_btn = gr.Button("Reset chat", size="sm", variant="secondary", elem_id="clear_chat", scale=0, min_width=96)
                        send_btn = gr.Button("Send", size="sm", variant="primary", elem_id="send_btn", min_width=80)
                    # voice.js: what the interviewer is saying (read aloud), and the hidden pair a running call uses
                    speech = gr.Textbox("", show_label=False, container=False, elem_id="speech", elem_classes=["offscreen"])
                    voice_on = gr.Textbox("", show_label=False, container=False, elem_id="voice_on", elem_classes=["offscreen"])  # "1" while replies are read aloud
                    voice_in = gr.Textbox("", show_label=False, container=False, elem_id="voice_in", elem_classes=["offscreen"])
                    voice_out = gr.Textbox("", show_label=False, container=False, elem_id="voice_out", elem_classes=["offscreen"])
                    voice_go = gr.Button(elem_id="voice_go", elem_classes=["offscreen"])

        # Event handlers
        def get_duration_string(c):
            began = db.query("SELECT MIN(started_at) AS t FROM attempts WHERE id = ? OR interview_id = ?", c.get("attempt_id"), c.get("interview_id") or -1)[0]["t"]
            return f"Interview duration: {max(1, round((time.time() - began) / 60))} min" if began else ""

        needs_attempt = [send_btn, msg, clear_btn, accept_btn, decline_btn, reset_btn, format_btn, play_btn, run_btn, submit_btn, compile_btn, tests_btn, debug_btn]
        for part in (*needs_attempt, lang_select, end_btn, next_btn):
            part.elem_classes.append("attempt-only")  # closed by editor.js once the interview is over

        note = "Everyone using this app can see what you share. One code block must pass all tests."

        def own_post(c, lang):
            """(write button, edit button, delete button, share button) for whether you already have a post here."""
            has = bool(community.mine(c, lang))
            return box(not has), box(has), box(has), gr.update(value="Save changes" if has else "Share")

        def reset_post(c, lang, key):
            """Clear the community part, only when the question or language changed: a half-written post survives everything else."""
            slug = community.shared_slug(c)
            new = f"{slug}|{lang}" if slug else ""
            if new == key:
                return [gr.skip()] * len(post_outputs)
            return [new, box(bool(slug)), "", box(), "", "", note, *own_post(c, lang), box(not slug)]

        post_outputs = [post_key, community_acc, community_view, post_editor, share_title, share_body, editor_status, write_btn, edit_btn, delete_btn, share_btn, community_none]

        def opening(c):
            """The workspace as it looks before the model starts writing, so the question streams into it."""
            kind = dict((v, k) for k, v in interview_types)[c["type"]]
            chosen = session_lang(c, db.get_setting("code.lang", "java"))
            build = c["type"] == "ade" and ade.base_for(c)
            shape = "lld" if build else c["type"]  # a codebase opens in the same editor as a low-level design
            graded_ade = c["type"] == "ade" and c.get("mode") == "interview"
            label, lang = change_code_area(shape, chosen)
            known = stored_statement(c)
            saved_chat = restore_chat(c) if c.get("resume") else first_lines(c)
            info, hint = langs.DEBUG_HINT[chosen]
            practice = c.get("mode") == "practice"
            more = c.get("planned", 1) > c.get("index", 1)
            tags = ["Practice"] if practice else [{"warmup": "Warmup", "build": "Build round", "review": "Review"}[ade.round_of(c)]] if graded_ade else [f"Problem {c['index']} of {c['planned']}"] if c.get("planned", 1) > 1 else []
            if c.get("problem_id") is None and c["type"] in ("coding", "lld", "system_design"):
                tags.append("AI-written: check it")
            busy = {b: gr.update(interactive=False) for b in needs_attempt}
            return {
                **busy, msg: gr.update(value="", interactive=False), clear_btn: gr.update(interactive=False, visible=visible_if(not graded_ade)),
                unfinished: "", agent_box: gr.update(value="", visible="hidden"), change_bar: box(), change_ref: 0,
                chat: saved_chat, feedback_acc: box(), feedback: "", feedback_next: "", interview_time: "", run_output: "", diagram_xml: "", attempt_ref: "", problem_extra: "",
                deadline: str(c.get("deadline") or ""),  # the clock of a multi-problem interview keeps running
                session_state: "starting", session_mode: c.get("mode", ""), intro_state: "open" if c.get("intro") else "", intro_box: intro_html(c),
                solution_acc: box(True), run_acc: box(shape in ("coding", "lld")), canvas_acc: box(c["type"] == "system_design"),
                problem_meta: meta_html(kind, c["difficulty"], models.label(c["model"]), *tags),
                description: known,
                code_label: label, code_lang: lang, code_mode: "ide" if build or shape == "lld" and chosen == "java" else "", code: "",
                console_tabs: gr.Tabs(selected="result" if shape == "lld" else "cases"),
                exit_btn: gr.update(visible=visible_if(practice)), review_btn: gr.update(visible="hidden"),
                end_btn: gr.update(interactive=False, visible=visible_if(not practice)),
                next_btn: gr.update(value="Go to the review" if build and graded_ade else "Go to the build round" if graded_ade else "Next problem",
                                    elem_classes=["attempt-only", *(["to-review" if build else "to-build"] if graded_ade else [])],  # ask.js, timer.js, routing.js
                                    visible=visible_if(more and not practice), interactive=False),
                lang_select: gr.update(value=chosen, visible=visible_if(code_langs(c["type"])), interactive=False),
                debug_box: gr.update(value="", info=info, placeholder=hint, interactive=False),
                tests_box: gr.update(value="", placeholder=langs.EXAMPLES[chosen]),
                **dict(zip((solutions_tab, community_tab, problem_actions), [gr.update(visible=visible_if(practice))] * 3)),  # for studying: an interview does not show them
                problem_tabset: gr.Tabs(selected="description"),
            }

        def ready(c, history, text, previous, key):
            """The workspace once the attempt has begun: everything that depends on which problem this is, in one go."""
            lang = c["lang"]
            build = c["type"] == "ade" and ade.base_for(c)
            label, monaco, mode, debug_hint, example = lang_parts(lang, "lld" if build else c["type"])
            tests = db.get_problem(c["problem_id"])["tests"] if bank.slug_of(c) or lang == "java" else db.get_attempt(c["attempt_id"])["tests"] or ""
            send, ask = chat_inputs(c)
            head, switch = chat_panel(c)
            panel, can_ask = problem_tabs.solutions_reset(c)
            return {
                **{b: gr.update(interactive=True) for b in needs_attempt}, send_btn: send, msg: ask,
                ctx: c, chat_history: history, code: text, previous_code: previous,
                interview_type_select: db.RANDOM, difficulty_select: db.RANDOM, topic_select: gr.update(choices=topic_choices(db.RANDOM), value=[db.RANDOM]),
                tests_box: gr.update(value=tests, placeholder=example), debug_box: {**debug_hint, "value": "", "interactive": True},
                end_btn: gr.update(interactive=True), next_btn: gr.update(interactive=True), review_btn: gr.update(visible=visible_if(c.get("mode") == "practice")),
                lang_select: gr.update(value=lang, interactive=code_langs(c["type"])), code_label: label, code_lang: monaco, code_mode: mode,
                chat_head: head, teach: switch, list_btn: list_button(c), problem_extra: problem_extras(c),
                solutions_view: panel, solutions_btn: gr.update(visible=visible_if(can_ask)), submissions_view: problem_tabs.submissions_html(c),
                **dict(zip(post_outputs, reset_post(c, lang, key))), **dict(zip((agent_box, change_bar, change_ref), agent_parts(c))),
                deadline: str(c["deadline"] or ""), session_state: "active", attempt_ref: str(c["attempt_id"]), intro_state: intro.state(history) if c.get("intro") else "",
                tests_btn: gr.update(visible=visible_if(not bank.slug_of(c)), interactive=True), restore_btn: gr.update(visible=visible_if(bool(bank.slug_of(c)))),
                code_head: head_html({"sql": "SQL", "coding": "Code", "lld": "Code"}.get("lld" if build else c["type"], "Notes")), run_view: result_html(""),
            }

        def merged(first, then):
            """Both sets of changes as one: a component in both keeps what the first says and the second does not."""
            both = dict(first)
            for part, new in then.items():
                old = both.get(part)
                both[part] = {**old, **new} if isinstance(old, dict) and isinstance(new, dict) and "__type__" in new else new
            return both

        def run_session(c, requirements, resume_file, key):
            """Open the workspace for the problem in ctx, write the problem if it is new, and begin the attempt.
            One event with as few page updates as possible: each one makes the browser redraw, and they used to add up to seconds."""
            first, text = opening(c), stored_statement(c)
            lang = db.get_setting("code.lang", "java")
            if text and (c.get("mode") == "practice" or c.get("resume")):  # nothing to write and nobody to wait for: one update
                yield merged(first, ready(*begin_attempt({**c, "lang": lang}, text, router), key))
                return
            yield first
            for text, state in generate_problem(c, requirements, resume_file, router):
                yield {description: text, session_state: state} if isinstance(state, str) else {description: text}
            try:
                started = begin_attempt({**c, "lang": lang}, text, router)
            except Exception:
                yield {session_state: ""}
                raise
            # all of it again: a busy browser can drop the first update, and only that one shows the workspace (#68)
            yield {**merged(first, ready(*started, key)), description: text}

        def start_context(type_, difficulty, topic, is_timed, mins, count, resume_path, ai_written, grill, grill_level, watch, look, *about):
            if models.has_ai():  # without a model it is practice, which is never watched
                if watch not in ("on", "off"):
                    raise gr.Error("Choose what may be noted during a graded interview, just above the Start button. We remember your choice.", duration=None)
                db.set_setting("conduct", watch)
            elif count != "1" and type_ != "ade":
                gr.Info("Without a model this is practice, which is one problem at a time.", duration=6)
            watched = {"watch": watch == "on", "look": look if look in persona.NAMES else "dots"}
            if type_ == "ade":
                role, focus, level, lang, background, more_time, helper = about
                said = ade.brief(role, level, lang, focus, background, resume_for(resume_path), more_time, helper == "agent")
                if said["agent"] and models.has_ai() and not router.has_tools(models.assigned("ade")):
                    raise gr.Error(NO_AGENT, duration=None)
                db.set_setting("ade.form", json.dumps([*(said[k] for k in ("role", "focus", "level", "lang", "background", "more_time")), "agent" if said["agent"] else "limited"]))
                return introduced({**prepare_ade(said, router), **watched})
            if type_ == "resume" and not resume_for(resume_path):
                raise gr.Error("Attach your resume first: a PDF, MD or TXT file under \"Your resume\".", duration=None)
            return introduced({**prepare_interview(type_, difficulty, topic, None, is_timed, mins, router, count=count, stored=not ai_written, grill=grill_level if grill else 0), **watched})

        def open_stored(message, requirements, key):
            """A stored problem or a saved attempt, from the click to the finished workspace in one event.
            It opens as practice; only an interview that is still running goes on as one.
            A problem you have practised goes on with that attempt, unless a new start is asked for ("Solve again")."""
            try:
                asked = json.loads(message)
                resume, problem, fresh = str(asked.get("resume") or ""), str(asked.get("problem") or ""), bool(asked.get("fresh"))
            except (ValueError, TypeError, AttributeError):
                raise gr.Error("That link could not be opened.", duration=None)
            db.expire_stale()
            attempt = db.get_attempt(int(resume)) if resume.isdigit() else None
            try:
                p = db.get_problem(attempt["problem_id"] if attempt else problems.problem_id(problem))
            except ValueError:
                p = None
            if not p:
                raise gr.Error("That problem is not here. It may have been deleted, or the link is wrong.", duration=None)
            if attempt and being_graded(attempt["id"]):
                raise gr.Error(GRADING, duration=None)
            if attempt and db.ended_interview(attempt):
                raise gr.Error("This interview has ended, so it cannot be continued. You can practice the problem from History.", duration=None)
            if not attempt and not fresh:
                attempt = db.last_practice(p["id"])
            if attempt and attempt["mode"] == "interview" and attempt["status"] == "expired":
                gr.Warning("This interview had already closed: it sat idle too long, or its time ran out. It is not graded. Your chat and code are saved, and you can carry on with it here as practice.", duration=8)
            c = prepare_interview(p["type"], p["difficulty"], p["topic"], p["id"], False, 0, router, resume_id=attempt["id"] if attempt else None)
            for update in run_session(c, requirements, None, key):
                yield {**update, opened: str(asked.get("t") or "")}

        # the workspace was cleared for it already, so the Interview page is told again which interview is still running
        failed = {"fn": unfinished_html, "js": "() => window.openFailed()", "outputs": [unfinished], "show_progress": "hidden"}
        session_parts = [*needs_attempt, agent_box, change_bar, change_ref, interview_type_select, difficulty_select, topic_select, unfinished, chat, feedback_acc,
                         feedback, feedback_next, interview_time, run_output, diagram_xml, attempt_ref, opened, deadline, session_state, session_mode, intro_state, intro_box, solution_acc, run_acc, canvas_acc, problem_meta,
                         description, code_label, code_lang, code_mode, code, console_tabs, exit_btn, review_btn, end_btn, next_btn, lang_select, tests_box, debug_box,
                         solutions_tab, community_tab, problem_actions, problem_tabset, ctx, chat_history, previous_code, chat_head, teach, list_btn, problem_extra,
                         solutions_view, solutions_btn, submissions_view, restore_btn, code_head, run_view, *post_outputs]

        def launch(event):
            """The page already shows the workspace under the loader (routing.js): it goes back if either step fails.
            Queued: Gradio shows the error of an event outside the queue to nobody."""
            event.failure(**failed)
            event.success(fn=run_session, inputs=[ctx, requirements, resume_file, post_key], show_progress="hidden", outputs=session_parts).failure(**failed)

        ade_form = [ade_role, ade_focus, ade_level, ade_lang, ade_background, ade_time, ade_helper]
        demo.load(fn=lambda: [db.get_setting("conduct", "") or gr.skip(), *[*(json.loads(db.get_setting("ade.form", "null")) or []), *[gr.skip()] * len(ade_form)][:len(ade_form)]],  # as it was last time
                  outputs=[conduct, *ade_form], show_progress="hidden")
        launch(start_btn.click(
            fn=start_context,
            inputs=[interview_type_select, difficulty_select, topic_select, timed, minutes, count_select, resume_file, ai_written, grill, grill_level, conduct, look, *ade_form],
            js="(...a) => a.map((v, i) => (i === 11 ? voiceLook.chosen('dots') : v))",  # look: only the browser knows it
            outputs=[ctx],
        ))
        launch(next_btn.click(
            fn=partial(prepare_next, router=router),
            inputs=[ctx, chat_history, code, previous_code, diagram_xml],
            outputs=[ctx],
        ))
        def begin_interview(c, text):
            """I'm ready, or Skip introduction. The workspace has been there all along (style.css hid it), so only the talk, the rules and the clock change."""
            c, history = end_intro(c, text)
            send, ask = chat_inputs(c)
            return {ctx: c, chat_history: history, chat: first_lines(c), deadline: str(c["deadline"] or ""), intro_state: "", send_btn: send, msg: {**ask, "value": ""}, clear_btn: gr.update(interactive=True)}

        code.change(fn=autosave, inputs=[code, diagram_xml, ctx], outputs=[refused], queue=False, show_progress="hidden", trigger_mode="always_last")
        diagram_xml.change(fn=autosave, inputs=[code, diagram_xml, ctx], outputs=[refused], queue=False, show_progress="hidden", trigger_mode="always_last")
        exit_btn.click(fn=exit_practice, inputs=[code, diagram_xml, chat_history, ctx, session_state], outputs=[session_state, refused]).then(
            fn=None, inputs=[refused], js="(told) => { if (!told) window.goBack(); }"
        )

        teach.input(fn=set_teaching, inputs=[teach, ctx], outputs=[send_btn, msg], show_progress="hidden", queue=False)
        review_btn.click(fn=lambda: box(True), outputs=[feedback_acc], queue=False).then(
            fn=partial(practice_feedback, router=router), inputs=[description, code, diagram_xml, chat_history, ctx], outputs=[feedback]
        ).then(fn=None, js="() => document.getElementById('feedback_box')?.scrollIntoView({ behavior: 'smooth', block: 'start' })")
        def show_solutions(c, lang):
            yield from problem_tabs.solutions(c, lang, router, starter_text(c, lang) if c.get("problem_id") else "", solution_judge(c, lang))

        def write_post(c, lang, title, body, editor_code):
            if not community.shared_slug(c):
                return [gr.update()] * 3
            fresh = not (title or "").strip() and not (body or "").strip()  # otherwise carry on with the draft
            return box(True), community.template(lang, editor_code) if fresh else gr.update(), note

        def edit_post(c, lang):
            post = community.mine(c, lang)
            if not post:
                return [gr.update()] * 4
            return box(True), post["title"], post["body"], note

        def share(c, lang, title, body):
            status = community.publish(c, lang, title, body, solution_judge(c, lang))
            done = status.startswith(("Shared", "Saved"))  # a refusal keeps the editor open, with the reason beside the button
            if done:
                gr.Info(status, duration=4)
            return [box(not done), note if done else f'<span class="bad">{status}</span>', community.listing(c, lang), *own_post(c, lang)]

        def delete_post(c, lang):
            status = community.delete(c, lang)
            if status:
                gr.Info(status, duration=4)
            return [community.listing(c, lang), "", "", *own_post(c, lang)]

        solutions_btn.click(fn=show_solutions, inputs=[ctx, lang_select], outputs=[solutions_view], show_progress="hidden")
        community_tab.select(fn=community.listing, inputs=[ctx, lang_select], outputs=[community_view], show_progress="hidden")
        preview_go.click(fn=community.render, inputs=[share_body], outputs=[share_preview], show_progress="hidden", queue=False)
        write_btn.click(fn=write_post, inputs=[ctx, code_lang, share_title, share_body, code], outputs=[post_editor, share_body, editor_status])
        edit_btn.click(fn=edit_post, inputs=[ctx, lang_select], outputs=[post_editor, share_title, share_body, editor_status])
        close_btn.click(fn=lambda: box(), outputs=[post_editor], queue=False)
        share_btn.click(fn=share, inputs=[ctx, lang_select, share_title, share_body],
                        outputs=[post_editor, editor_status, community_view, write_btn, edit_btn, delete_btn, share_btn])
        delete_btn.click(fn=delete_post, inputs=[ctx, lang_select],
                         outputs=[community_view, share_title, share_body, write_btn, edit_btn, delete_btn, share_btn])
        save_problem_btn.click(fn=lambda c: gr.Info(saved.add_problem(c.get("problem_id")), duration=4), inputs=[ctx])
        def change_language(lang, code, tests, c, history, text, key):
            """The new draft, and the parts beside the problem that are per language: the written solutions and the community posts."""
            changed = switch_language(lang, code, tests, c, history, text, router)
            return autosave(code, "", c), *changed, problem_tabs.solutions_reset(c)[0], *reset_post(c, langs.norm(lang), key)

        reset_btn.click(fn=partial(starter_of, router=router), inputs=[ctx], outputs=[code])
        # the menu follows the code: a change that failed, was refused or was dropped leaves both as they were (editor.js presses this:
        # Gradio runs no .failure when the line broke). What runs the code asks code_lang, never the menu
        menu_back = gr.Button(elem_id="menu_back", elem_classes=["offscreen"])
        menu_back.click(fn=None, js=f"(lang, menu) => {list(langs.LANGS)}.includes(lang) ? lang : menu", inputs=[code_lang, lang_select], outputs=[lang_select])
        lang_select.input(
            fn=change_language, inputs=[lang_select, code, tests_box, ctx, chat_history, description, post_key], show_progress="hidden",
            outputs=[refused, ctx, code, previous_code, tests_box, code_label, code_lang, code_mode, debug_box, chat_history, solutions_view, *post_outputs],
        ).then(fn=community.listing, inputs=[ctx, lang_select], outputs=[community_view], show_progress="hidden")
        format_btn.click(fn=None, js="() => window.formatCode && window.formatCode()")
        def show_result():
            """The Result tab, without the last result: it would look like the answer to this run."""
            return gr.Tabs(selected="result"), RUNNING

        def restore_tests(c):
            slug = bank.slug_of(c)
            return bank.visible_tests(bank.get(slug)) if slug else gr.skip()

        draw = {"fn": result_html, "inputs": [run_output], "outputs": [run_view], "show_progress": "hidden"}
        check = {"fn": autosave, "inputs": [code, diagram_xml, ctx], "outputs": [refused], "queue": False, "show_progress": "hidden"}  # says so when nothing is saved any more
        restore_btn.click(fn=restore_tests, inputs=[ctx], outputs=[tests_box], show_progress="hidden")

        def runs(button, fn, inputs, outputs=(run_output,)):
            """Press, say that it runs, run it, draw what came out. After a step that failed Gradio runs none of the next ones, so the panel is cleared for that too."""
            work = button.click(fn=show_result, outputs=[console_tabs, run_view], show_progress="hidden").then(fn=fn, inputs=inputs, outputs=list(outputs))
            work.failure(fn=None, js=f"() => {json.dumps(NOT_RUN)}", outputs=[run_view])
            work.then(**draw)
            return work

        runs(submit_btn, submit_solution, [code, tests_box, ctx, code_lang]).then(
            fn=problem_tabs.submissions_html, inputs=[ctx], outputs=[submissions_view], show_progress="hidden").then(**check)
        tests_box.change(fn=remember_tests, inputs=[tests_box, ctx], outputs=[refused], show_progress="hidden")
        runs(run_btn, run_solution, [code, tests_box, ctx, code_lang]).then(**check)
        runs(compile_btn, runlang.compile_code, [code, code_lang])
        runs(play_btn, run_project, [code, code_lang, ctx]).then(fn=problem_tabs.submissions_html, inputs=[ctx], outputs=[submissions_view], show_progress="hidden")
        runs(debug_btn, runlang.debug, [code, debug_box, code_lang])
        writing_tests = runs(tests_btn, partial(generate_tests, router=router), [description, code, tests_box, ctx, code_lang], [tests_box, run_output])

        def grade(description, code, previous_code, chat_history, shown, c, diagram):
            """The end of an interview: everything is closed in one update, then the review is written, then the score and what to do next."""
            wrote = c.get("planned", 1) > 1 or with_diagram(code, diagram) != previous_code or any(m["role"] == "user" for m in chat_history)
            before = [*shown]
            shown = add_interviewer_message(fixed_messages["end"] if wrote else "Interview over.")(add_candidate_message("Let's stop here.", shown))
            closed = {chat: shown, deadline: "", feedback_acc: box(True), next_btn: gr.update(interactive=False), end_btn: gr.update(interactive=False),
                      **{b: gr.update(interactive=False) for b in (*needs_attempt, lang_select)}}
            text = "Reading your chat and code..."
            yield {**closed, session_state: "grading", feedback: text}
            try:
                for text in finish_interview(description, code, previous_code, chat_history, c, diagram, router=router):
                    yield {feedback: text}
            except Exception:  # the state has to become "finished" whatever happens, or the page waits for ever. finish_interview has logged it
                text = "**Grading failed**, so this attempt has no score. Your chat and code are saved in History."
            if time_is_up(c):  # the clock pressed the button, maybe with another page on screen
                gr.Info('Time is up. Your interview has ended. <a href="#session">See the result</a>', duration=None)
            if db.get_attempt(c["attempt_id"])["status"] != "finished" and not being_graded(c["attempt_id"]) and not time_is_up(c):
                # grading got no further than an error: the interview is still open (the database says so too), so the page must not say it is over
                yield {**{b: gr.update(interactive=True) for b in (*needs_attempt, lang_select)}, chat: before, session_state: "active", deadline: str(c.get("deadline") or ""),
                       end_btn: gr.update(interactive=True), next_btn: gr.update(interactive=c.get("planned", 1) > c.get("index", 1)),
                       feedback: text if text in (OLD_CHAT, OLD_CODE) else text + "\n\n**Your interview is still open.** Sort out the problem above, then press End the interview to grade it again."}
                return
            whole = db.query("SELECT score FROM interviews WHERE id = ?", c.get("interview_id") or -1)  # of all its problems; the attempt has the one of the last
            score, pid = (whole or [db.get_attempt(c["attempt_id"])])[0]["score"], c["problem_id"]
            built = debrief.rounds(c["interview_id"]).get("build") if c["type"] == "ade" and ade.round_of(c) == "review" else None  # a review has nothing to practise, the codebase has
            # all of it once more: on a busy computer the pieces arrive together, and Gradio then drops some of the earlier ones
            yield {**closed, session_state: "finished", feedback: text, interview_time: f'<p class="score">{f"{five(score)}<b>{score:g} out of 5</b>" if score else ""}<span>{get_duration_string(c)}</span></p>', msg: gr.update(interactive=False, placeholder="This interview is over."),
                   feedback_next: f'<div class="page page-acts"><a class="primary" href="#interview">New interview</a><a class="secondary" href="/problem/{built["problem_id"] if built else pid}">Practice this problem</a><a class="quiet" href="#history/{pid}">See it in History</a></div>'}

        end_btn.click(fn=grade, inputs=[description, code, previous_code, chat_history, chat, ctx, diagram_xml], show_progress="hidden",
                      outputs=[session_state, chat, deadline, feedback_acc, feedback, feedback_next, interview_time, next_btn, end_btn, lang_select, *needs_attempt])

        def add_typed_message(text, chat):
            """Send stays shut until the answer is there: a second message in between used to vanish. What is typed meanwhile stays in the box."""
            if not text or not text.strip():
                return "", chat, gr.skip(), gr.skip()
            return "", chat + [[fence_code(text.strip()), None]], gr.update(interactive=False), gr.update(interactive=False)  # a reset now would be undone by the answer

        def after_reply(c, state, code, xml, shown):
            """The chat takes the next message, unless the session ended meanwhile."""
            back = (chat_inputs(c)[0], gr.update(interactive=True)) if state == "active" else (gr.skip(), gr.skip())
            return *back, autosave(code, xml, c), intro_after(c, shown)

        replies = []
        for trigger in (msg.submit, send_btn.click):
            answer = trigger(fn=add_typed_message, inputs=[msg, chat], outputs=[msg, chat, send_btn, clear_btn]).then(
                fn=reply,
                inputs=[code, previous_code, chat_history, chat, ctx, diagram_xml, voice_on],
                outputs=[chat_history, chat, previous_code, speech, agent_box, change_bar, change_ref],
            )
            replies.append(answer)
            # .then does not run after a failure. An introduction whose interviewer does not answer is over: nobody is kept in it
            answer.failure(fn=None, js="""(now) => [...Array(2).fill({ __type__: "update", interactive: true }), now && "ready"]""", inputs=[intro_state], outputs=[send_btn, clear_btn, intro_state])
            answer.then(fn=after_reply, inputs=[ctx, session_state, code, diagram_xml, chat], outputs=[send_btn, clear_btn, refused, intro_state], show_progress="hidden", queue=False)
        for button, accept in ((accept_btn, True), (decline_btn, False)):
            button.click(fn=partial(decide_change, accept), inputs=[code, ctx, change_ref], outputs=[code, agent_box, change_bar, change_ref], show_progress="hidden")
        clear_btn.click(fn=reset_chat, inputs=[chat_history, ctx], outputs=[chat_history, chat, previous_code, refused], show_progress="hidden")
        def speak(message, code, previous_code, history, shown, c, xml):
            out = on_call(message, code, previous_code, history, shown, c, xml, router=router)
            return (out[0], *[gr.skip()] * 4) if left(c) else (*out, intro.state(out[1]) if c.get("intro") else gr.skip())

        voice_go.click(
            fn=speak, inputs=[voice_in, code, previous_code, chat_history, chat, ctx, diagram_xml],
            outputs=[voice_out, chat_history, chat, previous_code, intro_state], show_progress="hidden",
        )

        # "Start" on a Plan task lands here: fill in the form, leave the Generate click to the user
        pick = gr.Textbox(show_label=False, container=False, elem_id="pick_bridge", elem_classes=["offscreen"])
        pick_go = gr.Button(elem_id="pick_bridge_go", elem_classes=["offscreen"])

        def prefill(message):
            try:
                type_, difficulty, topic = json.loads(json.loads(message)["key"])
            except (ValueError, KeyError, TypeError):
                return [gr.update()] * 4
            return type_, difficulty, gr.update(choices=topic_choices(type_), value=[topic]), start_label(type_)

        pick_go.click(fn=prefill, inputs=[pick], outputs=[interview_type_select, difficulty_select, topic_select, start_btn])

        interview_type_select.input(
            fn=lambda x: (gr.update(choices=topic_choices(x), value=[db.RANDOM]), start_label(x)), inputs=[interview_type_select], outputs=[topic_select, start_btn]
        )

        # an own choice replaces Random, and Random replaces everything else. Done with the tags' own x: a value set from here empties the field.
        topic_select.change(fn=None, inputs=[topic_select], js="""(v) => {
            if (v.length < 2 || !v.includes(%(r)s)) return;
            const last = v[v.length - 1] === %(r)s, tag = [...document.querySelectorAll('#topic_select .token')].find((t) => (t.textContent.trim() === 'Random') !== last);
            tag?.querySelector('.token-remove')?.click();
        }""" % {"r": json.dumps(db.RANDOM)})
        for shown in (demo.load, problem_tab.select):  # also on coming back to this page: it may be graded by now, or left for another problem
            shown(fn=unfinished_html, outputs=[unfinished], show_progress="hidden")
        # Solve, Practice, Resume, a link to a problem, a reload: routing.js asks for the problem here
        practice_box = gr.Textbox(show_label=False, container=False, elem_id="practice_bridge", elem_classes=["offscreen"])
        practice_go = gr.Button(elem_id="practice_bridge_go", elem_classes=["offscreen"])
        practice_go.click(open_stored, inputs=[practice_box, requirements, post_key], outputs=session_parts, show_progress="hidden", trigger_mode="always_last").failure(**failed)
        for way in (start_btn, next_btn, practice_go):  # an answer still being written belongs to the problem that is being left
            way.click(fn=None, cancels=[*replies, writing_tests])
        # Gradio runs the events of one click in order, each to its end: were the reply cut off second, a late piece of it could paint the introduction's chat over the interview's
        intro_go.click(fn=None, cancels=[*replies, writing_tests])
        intro_go.click(fn=begin_interview, inputs=[ctx, description], outputs=[ctx, chat_history, chat, deadline, intro_state, send_btn, msg, clear_btn], show_progress="hidden").failure(fn=None, js="() => window.uncover()")

        timed.change(fn=lambda x: [gr.update(visible=visible_if(x))] * 2, inputs=[timed], outputs=[minutes, timed_note])
    return problem_tab
