"""History tab: every generated problem, with each attempt's chat, submissions and feedback."""

import datetime
import html
import re
import time

import gradio as gr
import pygments
from markdown_it import MarkdownIt
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

from api import ade, db, jobs, lists, models, runner, saved, users
from api.jobs import grading_now
from api.llm import CODE_MARK, NOTES_MARK
from resources.data import interview_types
from ui.progress import NAMES
from utils.maths import readable
from utils.ui import Prose, empty, visible_if


def when(ts: float) -> str:
    return time.strftime("%d %b %Y, %H:%M", time.localtime(ts))


def verdict_label(verdict: str) -> str:
    return re.sub(r"^[^\w]+", "", verdict or "") or "Code snapshot"  # older rows were saved with an emoji in front


def verdict_html(verdict: str) -> str:
    label = verdict_label(verdict)
    tone = "ok" if label.startswith("Accepted") else "bad" if label.startswith(("Wrong", "Compile", "Runtime")) else "warn" if label.startswith(("Time limit", "Memory limit")) else ""
    return f'<span class="{tone}">{html.escape(label)}</span>' if tone else html.escape(label)


def highlight(code: str, lang: str, attrs: str = "") -> str:
    """A code block with coloured tokens (colours in style.css, one set per theme). Pygments escapes everything it wraps."""
    try:
        body = pygments.highlight(code, get_lexer_by_name(lang), HtmlFormatter(nowrap=True))
    except ClassNotFound:  # no language on the fence, or one it doesn't know: plain text
        body = html.escape(code)
    return f'<pre class="hl"><button type="button" class="copy-code">Copy</button><code>{body}</code></pre>'


# model output is untrusted: raw HTML is shown as text
MD = MarkdownIt("commonmark", {"html": False, "highlight": highlight}).enable("table")
ATTEMPTS_PER_PAGE = 5


def md(text: str) -> str:
    return MD.render(readable(text or ""))


def chat_of(attempt_id) -> list:
    """The saved conversation, as chat bubbles: your messages (with any code you sent) and the interviewer's replies."""
    chat = []
    fence = (db.get_attempt(attempt_id) or {}).get("lang", "java")  # the language the code was written in (markdown knows cpp, javascript, python, c)
    for m in db.query("SELECT role, content FROM messages WHERE attempt_id = ? ORDER BY id", attempt_id):
        if m["role"] == "user":
            text, _, code = m["content"].partition(CODE_MARK)
            if code:
                text += f"\n\n```{fence}\n{code}\n```"
            chat.append([text.strip(), None])
        else:
            chat.append([None, m["content"].split(NOTES_MARK)[0].strip()])
    return chat


def is_empty(a, starter: str) -> bool:
    """An attempt opened and left alone: nothing sent, submitted, graded or typed."""
    if a["feedback"] or a["mode"] == "interview" and a["id"] in jobs.mine() or db.drafts_of(a) or a["code"].strip() not in ("", starter.strip()):
        return False
    return not db.query("SELECT 1 FROM messages WHERE attempt_id = ? UNION SELECT 1 FROM submissions WHERE attempt_id = ? LIMIT 1", a["id"], a["id"])


def attempts_of(problem_id, starter_code: str) -> list:
    """The attempts at a problem that hold something, newest first."""
    starter = runner.compilable_starter(starter_code.strip())
    return [a for a in db.query("SELECT * FROM attempts WHERE problem_id = ? ORDER BY id DESC", problem_id) if not is_empty(a, starter)]


def attempt_status(a) -> str:
    if a["score"] is not None:
        return badge(f"Graded {a['score']:g}/5", "green" if a["score"] >= 4 else "amber" if a["score"] >= 3 else "red")
    if a["mode"] == "practice":
        return badge("Saved", "")
    if a["id"] in grading_now():
        return badge("Being graded", "amber")
    if a["id"] in jobs.mine():
        return badge("Grading failed", "red")
    return {"expired": badge("Closed, unfinished", "amber"), "active": badge("In progress", "amber")}.get(a["status"], badge("Not graded", ""))


def continue_label(a) -> str:
    return "Continue" if a["mode"] == "practice" else "Continue the interview" if a["status"] == "active" else "Resume as practice"


def together(a) -> tuple:
    """(which problem of its interview this attempt is, every problem opened in it), or (0, []) when it was the only one. The rounds of Build with AI are no problems."""
    rows = db.query("""SELECT a.id, a.problem_id, p.title, i.planned, i.score FROM attempts a JOIN problems p ON p.id = a.problem_id JOIN interviews i ON i.id = a.interview_id
                       WHERE a.interview_id = ? AND i.planned > 1 AND p.type <> 'ade' ORDER BY a.id""", a["interview_id"]) if a["interview_id"] else []
    return next((n for n, r in enumerate(rows, 1) if r["id"] == a["id"]), 0), rows


def together_html(a) -> str:
    n, rows = together(a)
    if not n:
        return ""
    score = f", {rows[0]['score']:g}/5 overall" if rows[0]["score"] is not None else ""
    others = ", ".join(f'<a href="#history/{r["problem_id"]}">{html.escape(r["title"])}</a>' for r in rows if r["id"] != a["id"])
    return (f'<p class="together">Problem {n} of {rows[0]["planned"]} in one interview{score}.{" The feedback is about the whole interview." if a["feedback"] else ""}'
            f'{f" Also in it: {others}." if others else ""}</p>')


def attempt_html(a, p, opened: bool) -> str:
    building = p["type"] == "ade" and bool(p["starter_code"])  # not its warmup, which has notes only
    fence = a["lang"] if p["type"] in ("coding", "lld") or building else ""
    subs = db.query("SELECT created_at, code, verdict FROM submissions WHERE attempt_id = ? ORDER BY id", a["id"])
    final = a["code"].strip() or (subs[-1]["code"] if subs else "")
    if a["feedback"]:
        feedback = md(a["feedback"])
    elif job := jobs.mine().get(a["id"]):
        why = "It is being graded. The result will be here in a minute or two."
        if job["failed"]:
            why = f"This interview could not be graded. {job['error']} Your chat and code are saved: use Grade again above."
        feedback = f'<p class="muted">{html.escape(why)}</p>'
    else:
        why = {"practice": "Practice sessions are not graded.", "expired": "This interview was closed before it was finished, so there is no verdict."}.get(
            a["mode"] if a["mode"] == "practice" else a["status"], "This attempt was not finished, so there is no verdict.")
        feedback = f'<p class="muted">{why}</p>'
    code = md(f"```{fence}\n{final}\n```") if final else '<p class="muted">No code was saved in this attempt.</p>'
    if subs:
        rows = "".join(f'<details><summary><span>{verdict_html(x["verdict"])}</span><span class="muted">{when(x["created_at"])}</span></summary>{md(f"```{fence}" + chr(10) + x["code"] + chr(10) + "```")}</details>' for x in reversed(subs))
        code += f'<div class="subs"><div class="muted small">{len(subs)} submission{"s" if len(subs) != 1 else ""}, newest first</div>{rows}</div>'
    bubbles = "".join(
        f'<div class="bubble {"you" if you else "them"}"><b>{"You" if you else "Teacher" if a["mode"] == "practice" else "Assistant" if building else "Interviewer"}</b>{md(you or them)}</div>' for you, them in chat_of(a["id"]))
    chat = bubbles or '<p class="muted">No messages were sent to the interviewer in this attempt.</p>'
    resume = "" if db.ended_interview(a) or a["id"] in jobs.mine() else f'<a class="secondary" href="/?resume={a["id"]}#interview">{continue_label(a)}</a>'
    kind = badge("Practice" if a["mode"] == "practice" else "Interview", "")
    return (f'<details class="attempt"{" open" if opened else ""}><summary><span>{when(a["started_at"])}</span>{kind}{attempt_status(a)}'
            f'<span class="muted">{html.escape(models.label(a["model"]))}</span></summary><div class="attempt-body">{resume}{together_html(a)}'
            f'<h4 class="part">Feedback</h4>{feedback}<h4 class="part">Code</h4>{code}<h4 class="part">Chat</h4>{chat}</div></details>')


def attempts_view(problem_id, page=0):
    """One page of this problem's attempts, newest first, each expandable. Returns (html, info, page, prev update, next update)."""
    p = db.get_problem(problem_id) if problem_id else None
    if not p:
        return "", "", 0, gr.update(interactive=False), gr.update(interactive=False)
    rows = attempts_of(problem_id, p["starter_code"])
    pages = max(1, -(-len(rows) // ATTEMPTS_PER_PAGE))
    page = max(0, min(int(page or 0), pages - 1))
    shown = rows[page * ATTEMPTS_PER_PAGE:(page + 1) * ATTEMPTS_PER_PAGE]
    body = "".join(attempt_html(a, p, opened=(i == 0 and page == 0)) for i, a in enumerate(shown))
    info = f"Page {page + 1} of {pages}, {len(rows)} attempt{'s' if len(rows) != 1 else ''}" if rows else ""
    return (f'<div class="attempts">{body}</div>' if rows else empty("Nothing done yet", "Your attempts at this problem appear here.")), info, page, gr.update(interactive=page > 0), gr.update(interactive=page + 1 < pages)


def given_up(problem_id) -> list:
    """The interviews on this problem that nobody tries to grade any more."""
    lost = [i for i, job in jobs.mine().items() if job["failed"]]
    return [i for i in lost if (a := db.get_attempt(i)) and a["problem_id"] == problem_id]


def problem_head(p) -> str:
    kind = NAMES.get(p["type"], p["type"])
    last = db.query("""SELECT * FROM attempts WHERE problem_id = ? AND NOT (mode = 'interview' AND status = 'finished')
                       ORDER BY COALESCE(last_active, started_at) DESC, id DESC LIMIT 1""", p["id"])
    acts = f'<a class="primary" href="/problem/{p["id"]}">Practice this problem</a>'
    if last and last[0]["id"] not in jobs.mine():
        acts = f'<a class="secondary" href="/problem/{p["id"]}?fresh=1">Start again</a><a class="primary" href="/?resume={last[0]["id"]}#interview">{continue_label(last[0])}</a>'
    if p["type"] == "ade" and ade.kind(p) == "review":  # there is nothing to practise: only one that is still running can be gone back to
        acts = f'<a class="primary" href="/?resume={last[0]["id"]}#interview">Continue the interview</a>' if last and last[0]["status"] == "active" and last[0]["id"] not in jobs.mine() else ""
    return (f'<div class="page" data-problem="{p["id"]}"><a class="quiet back" href="#history">Back to history</a><div class="page-head"><h1>{html.escape(p["title"])}</h1>'
            f'<p>{badge(kind, "")} {badge(p["difficulty"], p["difficulty"].lower())} {html.escape(p["topic"])}</p>'
            f'<div class="page-acts">{lists.button_html("problem:" + str(p["id"]), p["title"])}{acts}</div></div></div>')


PAGE_SIZE = 10


def badge(text: str, tone: str) -> str:
    return f'<span class="badge {html.escape(tone)}">{html.escape(text)}</span>'


def score_badge(best) -> str:
    if best is None:
        return badge("ungraded", "")
    return badge(f"{best:g}/5", "green" if best >= 4 else "amber" if best >= 3 else "red")


def load_table(page, sort, status, type_, search):
    db.expire_stale()  # interviews left open too long become "closed, unfinished" before you look at them
    rows, total, page = db.problems_page(page, sort, status, type_, search, PAGE_SIZE)
    items, heading = "", None
    graded_now = {a["problem_id"] for a in map(db.get_attempt, grading_now()) if a}
    for p in rows:
        at = (p["last"] or p["created_at"]) if sort == "Last attempted" else p["created_at"]
        day = day_name(at) if sort in ("Last attempted", "Newest first") else None  # headings only mean something in that order
        if day != heading:
            items += f'{"</ul>" if items else ""}<h2 class="day">{day}</h2><ul class="rows">'
            heading = day
        elif not items:
            items = '<ul class="rows">'
        kind = NAMES.get(p["type"], p["type"])
        mine = attempts_of(p["id"], p["starter_code"])
        many = len(mine)  # shortcut: "Most attempts" still sorts by all of them, until emptiness is stored with the attempt
        tries = f'{many} attempt{"s" if many != 1 else ""}' if many else "opened, nothing done yet"
        n, all_ = together(next((a for a in mine if a["interview_id"]), {"interview_id": None}))  # its latest interview
        tries += f', problem {n} of {all_[0]["planned"]} in an interview' if n else ""
        stamp = time.strftime("%H:%M" if day else "%d %b %Y", time.localtime(at))
        items += (f'<li class="log"><div><a href="#history/{p["id"]}">{html.escape(p["title"])}</a><small>{html.escape(kind)}, {html.escape(p["difficulty"])}, {html.escape(p["topic"])}, {tries}</small></div>'
                  f'{badge("Being graded", "amber") if p["id"] in graded_now else score_badge(p["best"])}<time>{stamp}</time></li>')
    if rows:
        table = f'<div class="page">{items}</ul></div>'
    elif (status, type_, search or "") != ("All", "All", ""):
        table = empty("Nothing matches", "Try fewer filters.")
    else:
        table = empty("Nothing here yet", "Problems you open appear here with your chat, code and grade.", '<a class="cta" href="/login">Sign in</a>' if users.is_guest() else '<a class="cta" href="#problems">Find a problem</a>')
    pages = max(1, -(-total // PAGE_SIZE))
    info = f"Page {page + 1} of {pages}, {total} problem{'s' if total != 1 else ''}" if total else ""
    return table, info, page, gr.update(interactive=page > 0), gr.update(interactive=page + 1 < pages)


def day_name(ts: float) -> str:
    day, now = time.localtime(ts), time.localtime()
    ago = (datetime.date(*now[:3]) - datetime.date(*day[:3])).days
    return {0: "Today", 1: "Yesterday"}.get(ago) or time.strftime("%d %B" if day.tm_year == now.tm_year else "%d %B %Y", day).lstrip("0")


def get_history_ui() -> None:
    with gr.Tab("History") as tab:
        page = gr.State(0)
        attempt_page = gr.State(0)
        # the list, or one problem: the address says which (#history/12), and routing.js shows it
        with gr.Column(elem_id="history_list"):
            gr.HTML('<div class="page"><div class="page-head"><h1>History</h1><p>Every problem you have opened, with its attempts, code, chat and feedback.</p></div></div>')
            with gr.Row(equal_height=True, elem_id="history_filters"):
                search = gr.Textbox(label="Search", placeholder="Problem or topic", max_lines=1, scale=1)
                type_ = gr.Dropdown(label="Interview", choices=[("All", "All")] + [(NAMES.get(key, label), key) for label, key in interview_types], value="All", scale=1, filterable=False)
                status = gr.Dropdown(label="Status", choices=list(db.PROBLEM_STATUSES), value="All", scale=1, filterable=False)
                sort = gr.Dropdown(label="Sort by", choices=list(db.PROBLEM_SORTS), value="Last attempted", scale=1, filterable=False)
            table = gr.HTML(elem_id="history_table")
            with gr.Row(equal_height=True, elem_id="history_pager", elem_classes=["pager"]):
                prev_btn = gr.Button("Previous", size="sm", scale=0, min_width=120)
                info = gr.Markdown(elem_id="history_page")
                next_btn = gr.Button("Next", size="sm", scale=0, min_width=120)
        with gr.Column(elem_id="history_detail"):
            head = gr.HTML()
            regrade = gr.Button("Grade again", variant="primary", size="sm", scale=0, min_width=130, visible="hidden", elem_id="regrade")
            attempts = gr.HTML(elem_id="attempts_view")
            with gr.Row(equal_height=True, elem_id="attempts_pager", elem_classes=["pager"]):
                attempts_prev = gr.Button("Previous", size="sm", scale=0, min_width=120)
                attempts_info = gr.Markdown(elem_id="attempts_page")
                attempts_next = gr.Button("Next", size="sm", scale=0, min_width=120)
            with gr.Accordion("The problem", open=False):
                statement = Prose(line_breaks=True)
                save_problem = gr.Button("Save problem", size="sm", scale=0, min_width=130)
            problem = gr.Number(value=0, precision=0, show_label=False, container=False, elem_id="history_problem", elem_classes=["offscreen"])
            go = gr.Button(elem_id="history_go", elem_classes=["offscreen"])

        filters = [sort, status, type_, search]
        shown = gr.State(0)  # what the page has: coming back to an unchanged list sends and redraws nothing
        timer = gr.Timer(3, active=False)  # runs while an interview is being graded, so its score appears by itself
        outputs = [table, info, page, prev_btn, next_btn, shown, timer]

        def show(before, *args):
            html_, *rest = load_table(*args)
            return gr.skip() if hash(html_) == before else html_, *rest, hash(html_), gr.Timer(active=bool(grading_now()))

        tab.select(lambda *a: show(*a), inputs=[shown, page] + filters, outputs=outputs, trigger_mode="always_last").failure(fn=None, js="() => window.pageFailed()")
        timer.tick(lambda *a: show(*a), inputs=[shown, page] + filters, outputs=outputs, show_progress="hidden")
        for event in (sort.input, status.input, type_.input, search.change):
            event(lambda before, *f: show(before, 0, *f), inputs=[shown] + filters, outputs=outputs, trigger_mode="always_last")
        prev_btn.click(lambda before, p, *f: show(before, p - 1, *f), inputs=[shown, page] + filters, outputs=outputs)
        next_btn.click(lambda before, p, *f: show(before, p + 1, *f), inputs=[shown, page] + filters, outputs=outputs)

        def open_problem(problem_id):
            p = db.get_problem(problem_id) if problem_id else None
            if not p:
                raise gr.Error("That problem is not in your history.", duration=None)
            return problem_id, problem_head(p), p["statement"], *attempts_view(problem_id, 0), gr.update(visible=visible_if(given_up(problem_id)))

        def grade_again(problem_id):
            """Its owner asks for the grade that was given up."""
            for attempt_id in given_up(problem_id):
                jobs.again(attempt_id)
            gr.Info("It is being graded again. The result will be in History in a minute or two.", duration=6)
            return *attempts_view(problem_id, 0), gr.update(visible="hidden")

        view = [attempts, attempts_info, attempt_page, attempts_prev, attempts_next]
        go.click(open_problem, js="() => [+document.body.dataset.history]", inputs=[problem], outputs=[problem, head, statement, *view, regrade], trigger_mode="always_last", show_progress="hidden").failure(fn=None, js="() => { location.hash = 'history'; }")
        regrade.click(grade_again, inputs=[problem], outputs=[*view, regrade], show_progress="hidden")
        attempts_prev.click(lambda i, n: attempts_view(i, n - 1), inputs=[problem, attempt_page], outputs=view)
        attempts_next.click(lambda i, n: attempts_view(i, n + 1), inputs=[problem, attempt_page], outputs=view)
        save_problem.click(lambda i: gr.Info(saved.add_problem(i), duration=4), inputs=[problem])
