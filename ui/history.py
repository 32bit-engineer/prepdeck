"""History tab: every generated problem, with each attempt's chat, submissions and feedback."""

import html
import re
import time

import gradio as gr
import pygments
from markdown_it import MarkdownIt
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

from api import db, lists, models, runner, saved
from api.llm import CODE_MARK, NOTES_MARK
from resources.data import interview_types

TYPE_LABELS = {v: k for k, v in interview_types}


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
    return MD.render(text or "")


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
    if a["feedback"] or a["code"].strip() not in ("", starter.strip()):
        return False
    return not db.query("SELECT 1 FROM messages WHERE attempt_id = ? UNION SELECT 1 FROM submissions WHERE attempt_id = ? LIMIT 1", a["id"], a["id"])


def attempt_status(a) -> str:
    if a["score"] is not None:
        return badge(f"Graded {a['score']:g}/5", "green" if a["score"] >= 4 else "amber" if a["score"] >= 3 else "red")
    if a["mode"] == "practice":
        return badge("Finished" if a["status"] == "finished" else "Open", "")
    return {"expired": badge("Closed, unfinished", "amber"), "active": badge("In progress", "amber")}.get(a["status"], badge("Not graded", ""))


def attempt_html(a, p, opened: bool) -> str:
    fence = a["lang"] if p["type"] in ("coding", "lld") else ""
    subs = db.query("SELECT created_at, code, verdict FROM submissions WHERE attempt_id = ? ORDER BY id", a["id"])
    final = a["code"].strip() or (subs[-1]["code"] if subs else "")
    if a["feedback"]:
        feedback = md(a["feedback"])
    else:
        why = {"practice": "Practice sessions are not graded.", "expired": "This interview was closed before it was finished, so there is no verdict."}.get(
            a["mode"] if a["mode"] == "practice" else a["status"], "This attempt was not finished, so there is no verdict.")
        feedback = f'<p class="muted">{why}</p>'
    code = md(f"```{fence}\n{final}\n```") if final else '<p class="muted">No code was saved in this attempt.</p>'
    if subs:
        rows = "".join(f'<details><summary>{verdict_html(x["verdict"])} · {when(x["created_at"])}</summary>{md(f"```{fence}" + chr(10) + x["code"] + chr(10) + "```")}</details>' for x in reversed(subs))
        code += f'<div class="subs"><div class="muted small">{len(subs)} submission{"s" if len(subs) != 1 else ""}, newest first</div>{rows}</div>'
    bubbles = "".join(
        f'<div class="bubble {"you" if you else "them"}"><b>{"You" if you else "Interviewer"}</b>{md(you or them)}</div>' for you, them in chat_of(a["id"]))
    chat = bubbles or '<p class="muted">No messages were sent to the interviewer in this attempt.</p>'
    resume = f'<a class="cta" href="/?resume={a["id"]}#interview">Resume as practice</a>' if a["status"] != "finished" else ""
    kind = badge("Practice" if a["mode"] == "practice" else "Interview", "")
    return (f'<details class="attempt"{" open" if opened else ""}><summary><span>{when(a["started_at"])}</span>{kind}{attempt_status(a)}'
            f'<span class="muted">{html.escape(models.label(a["model"]))}</span></summary><div class="attempt-body">{resume}'
            f'<h4>Feedback</h4>{feedback}<h4>Code</h4>{code}<h4>Chat</h4>{chat}</div></details>')


def attempts_view(problem_id, page=0):
    """One page of this problem's attempts, newest first, each expandable. Returns (html, info, page, prev update, next update)."""
    p = db.get_problem(problem_id) if problem_id else None
    if not p:
        return "", "", 0, gr.update(interactive=False), gr.update(interactive=False)
    starter = runner.compilable_starter(p["starter_code"].strip())
    rows = [a for a in db.query("SELECT * FROM attempts WHERE problem_id = ? ORDER BY id DESC", problem_id) if not is_empty(a, starter)]
    pages = max(1, -(-len(rows) // ATTEMPTS_PER_PAGE))
    page = max(0, min(int(page or 0), pages - 1))
    shown = rows[page * ATTEMPTS_PER_PAGE:(page + 1) * ATTEMPTS_PER_PAGE]
    body = "".join(attempt_html(a, p, opened=(i == 0 and page == 0)) for i, a in enumerate(shown))
    info = f"Page {page + 1} of {pages} · {len(rows)} attempt{'s' if len(rows) != 1 else ''}" if rows else "No attempts yet."
    return (f'<div class="attempts">{body}</div>' if rows else '<p class="muted">Nothing was done on this problem yet.</p>'), info, page, gr.update(interactive=page > 0), gr.update(interactive=page + 1 < pages)


def show_problem(problem_id):
    p = db.get_problem(problem_id) if problem_id else None
    if not p:
        return ""
    return f"**{TYPE_LABELS.get(p['type'], p['type'])}** · {p['topic']} · {p['difficulty']}\n\n" + p["statement"]


COLUMNS = ["#", "Problem", "Interview", "Topic", "Difficulty", "Attempts", "Best", "Created", "Last attempt"]
PAGE_SIZE = 10


TYPE_BADGES = {"coding": ("DSA", "blue"), "lld": ("LLD", "violet"), "system_design": ("HLD", "teal"), "sql": ("SQL", "teal")}


def badge(text: str, tone: str) -> str:
    return f'<span class="badge {html.escape(tone)}">{html.escape(text)}</span>'


def score_badge(best) -> str:
    if best is None:
        return badge("ungraded", "")
    return badge(f"{best:g}/5", "green" if best >= 4 else "amber" if best >= 3 else "red")


def load_table(page, sort, status, type_, search):
    db.expire_stale()  # interviews left open too long become "closed, unfinished" before you look at them
    rows, total, page = db.problems_page(page, sort, status, type_, search, PAGE_SIZE)
    day = lambda ts: time.strftime("%d %b %Y", time.localtime(ts)) if ts else "-"
    table = [
        [p["id"], p["title"], badge(*TYPE_BADGES.get(p["type"], (TYPE_LABELS.get(p["type"], p["type"]), ""))), p["topic"],
         badge(p["difficulty"], p["difficulty"].lower()), p["attempts"], score_badge(p["best"]), day(p["created_at"]), day(p["last"])]
        for p in rows
    ]
    pages = max(1, -(-total // PAGE_SIZE))
    info = f"Page {page + 1} of {pages} · {total} problem{'s' if total != 1 else ''}" if total else "No problems match."
    return table, info, page, gr.update(interactive=page > 0), gr.update(interactive=page + 1 < pages)


def get_history_ui() -> None:
    with gr.Tab("History") as tab:
        gr.HTML('<div class="page"><div class="page-head"><h1>History</h1><p>Every problem you have generated. Click a row for its attempts, code, chat and feedback.</p></div></div>')
        page = gr.State(0)
        with gr.Row(equal_height=True, elem_id="history_filters"):
            search = gr.Textbox(label="Search", placeholder="Problem or topic", max_lines=1, scale=1)
            type_ = gr.Dropdown(label="Interview", choices=[("All", "All")] + interview_types, value="All", scale=1)
            status = gr.Dropdown(label="Status", choices=list(db.PROBLEM_STATUSES), value="All", scale=1)
            sort = gr.Dropdown(label="Sort by", choices=list(db.PROBLEM_SORTS), value="Newest first", scale=1)
        table = gr.Dataframe(headers=COLUMNS, interactive=False, wrap=True, elem_id="history_table",
                             datatype=["number", "str", "html", "str", "html", "number", "html", "str", "str"])
        with gr.Row(equal_height=True, elem_id="history_pager"):
            prev_btn = gr.Button("Previous", size="sm", scale=0, min_width=120)
            info = gr.Markdown(elem_id="history_page")
            next_btn = gr.Button("Next", size="sm", scale=0, min_width=120)

        problem = gr.Number(value=0, precision=0, show_label=False, container=False, elem_id="history_problem", elem_classes=["offscreen"])
        attempt_page = gr.State(0)
        with gr.Column(visible=False) as detail:
            with gr.Row():
                with gr.Column(scale=1):
                    statement = gr.Markdown(line_breaks=True)
                    with gr.Row():
                        practice = gr.HTML(elem_id="history_practice")
                        save_problem = gr.Button("Save problem", size="sm")
                    list_btn = gr.HTML()
                with gr.Column(scale=2):
                    gr.HTML('<div class="card-label">Attempts and retries</div>')
                    attempts = gr.HTML(elem_id="attempts_view")
                    with gr.Row(equal_height=True, elem_id="attempts_pager"):
                        attempts_prev = gr.Button("Previous", size="sm", scale=0, min_width=120)
                        attempts_info = gr.Markdown(elem_id="attempts_page")
                        attempts_next = gr.Button("Next", size="sm", scale=0, min_width=120)

        filters = [sort, status, type_, search]
        outputs = [table, info, page, prev_btn, next_btn]
        tab.select(load_table, inputs=[page] + filters, outputs=outputs)
        for control in (sort, status, type_):
            control.input(lambda *f: load_table(0, *f), inputs=filters, outputs=outputs)
        search.change(lambda *f: load_table(0, *f), inputs=filters, outputs=outputs)
        prev_btn.click(lambda p, *f: load_table(p - 1, *f), inputs=[page] + filters, outputs=outputs)
        next_btn.click(lambda p, *f: load_table(p + 1, *f), inputs=[page] + filters, outputs=outputs)

        def picked(evt: gr.SelectData):
            return int(evt.row_value[0])

        def open_problem(problem_id):
            text = show_problem(problem_id)
            p = db.get_problem(problem_id) if text else None
            add = lists.button_html(f"problem:{problem_id}", p["title"]) if p else ""
            go = f'<a class="cta" href="/problem/{problem_id}">Practice this problem</a>' if p else ""
            return (gr.update(visible=bool(text)), text, go, add, *attempts_view(problem_id, 0))

        view = [attempts, attempts_info, attempt_page, attempts_prev, attempts_next]
        table.select(picked, outputs=[problem]).then(open_problem, inputs=[problem], outputs=[detail, statement, practice, list_btn] + view)
        attempts_prev.click(lambda i, n: attempts_view(i, n - 1), inputs=[problem, attempt_page], outputs=view)
        attempts_next.click(lambda i, n: attempts_view(i, n + 1), inputs=[problem, attempt_page], outputs=view)
        save_problem.click(lambda i: gr.Info(saved.add_problem(i)), inputs=[problem])
