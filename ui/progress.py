"""Progress tab: per-topic mastery and what to work on next."""

import html

import gradio as gr

from api import db, models
from api.models import Router
from utils.errors import APIError
from utils.ui import FAILED

ALL = "All"
FILTERS = [(ALL, ALL), ("Coding", "coding"), ("Low-level design", "lld"), ("System design", "system_design")]
NAMES = {**{key: label for label, key in FILTERS}, "concepts": "Concepts", "sql": "SQL", "resume": "Resume", "custom": "Custom"}
TONES = {"Not started": "", "Collecting": "blue", "Weak": "red", "Okay": "amber", "Strong": "green"}
e = html.escape


def group_html(s: dict) -> str:
    tone = TONES.get(s["level"], "")
    if s["mastery"] is None:
        pct, value = 100 * min(s["solved"], s["need"]) / s["need"], f"{s['solved']} of {s['need']}"
    else:
        pct, value = s["mastery"], f"{s['mastery']}%"
    body = ""
    if s["skills"]:
        body += '<div class="sub">Skills, weakest first</div>' + "".join(
            f'<div class="skill"><span>{e(name)}</span><div class="track"><i class="{"red" if v < 3 else "amber" if v < 4 else "green"}" style="width:{v * 20:.0f}%"></i></div><b>{v}/5</b></div>'
            for name, v in sorted(s["skills"].items(), key=lambda kv: kv[1])
        )
    if s["problems"]:
        body += '<div class="sub">Problems, latest score</div>' + "".join(
            f'<div class="row"><span class="row-title">{e(p["title"])}</span><span class="badge {e(p["difficulty"].lower())}">{e(p["difficulty"])}</span><span class="muted right">{p["score"]:g}/5</span></div>'
            for p in s["problems"]
        )
    if not body:
        body = f'<p class="empty">Your grade unlocks after {s["need"]} different graded problems.</p>'
    return (
        f'<details class="topic"><summary><span class="row-title"><b>{e(s["group"])}</b><small>{NAMES.get(s["type"], e(s["type"]))}, {e(s["level"].lower())}</small></span>'
        f'<div class="track"><i class="{tone}" style="width:{pct:.0f}%"></i></div><span class="count">{value}</span></summary>'
        f'<div class="topic-body">{body}</div></details>'
    )


def render(kind: str):
    stats = db.topic_stats()
    shown = [s for s in stats if kind == ALL or s["type"] == kind]
    started = [s for s in shown if s["attempts"]]
    rest = [s for s in shown if not s["attempts"]]
    out = "".join(map(group_html, started)) or '<p class="empty">Nothing practiced here yet.</p>'
    if rest:
        out += f'<details class="rest"><summary><span>Not started ({len(rest)})</span></summary>{"".join(map(group_html, rest))}</details>'
    unlocked = sum(s["mastery"] is not None for s in shown)
    head = f"""<div class="page"><div class="grid-3">
      <div class="card"><div class="card-label">Topics started</div><div class="big">{len(started)}<small> / {len(shown)}</small></div></div>
      <div class="card"><div class="card-label">Grades unlocked</div><div class="big">{unlocked}</div></div>
      <div class="card"><div class="card-label">Problems graded</div><div class="big">{sum(s["solved"] for s in shown)}</div></div>
    </div><div class="topics">{out}</div></div>"""
    return head, "\n".join(f"- {s}" for s in db.suggestions(shown))


def coach(router: Router):
    rows = db.query(
        """SELECT p.type, p.topic, p.difficulty, a.score, a.feedback FROM attempts a JOIN problems p ON p.id = a.problem_id
           WHERE a.score IS NOT NULL ORDER BY a.id DESC LIMIT 8"""
    )
    if not rows:
        yield "Finish at least one graded interview first."
        return
    yield "Reading your recent debriefs..."
    notes = "\n\n---\n\n".join(f"{r['type']} / {r['topic']} / {r['difficulty']} / {r['score']:g} of 5\n{r['feedback'][:1200]}" for r in rows)
    messages = [
        {"role": "system", "content": "You are a blunt interview coach for an SDE-2 candidate. From their recent graded mock interviews, give: 1) the 3 mistakes that repeat most, with evidence, 2) a concrete 7-day practice plan, 3) one habit to change in how they interview. Be specific and brief. Do not give solutions to the problems. No emojis. Markdown."},
        {"role": "user", "content": notes},
    ]
    text = ""
    try:
        for chunk in router.get(models.assigned("coding")).get_text(messages, max_tokens=900):
            text += chunk
            yield text
    except APIError as err:
        yield f"Could not get coaching: {err}"


def get_progress_ui(router: Router) -> None:
    with gr.Tab("Progress") as tab:
        gr.HTML(
            f'<div class="page"><div class="page-head"><h1>Progress</h1><p>A coding pattern is graded after {db.MIN_PROBLEMS["coding"]} different problems, '
            f'a family of similar design problems after {db.DEFAULT_MIN_PROBLEMS}. Each problem counts once, with your latest score.</p></div></div>'
        )
        kind = gr.Radio(FILTERS, value=ALL, show_label=False, container=False, elem_classes=["segmented"], elem_id="progress_filter")
        with gr.Row(elem_id="progress_cols", elem_classes=["two-cols"]):
            with gr.Column(scale=5, min_width=0):
                body = gr.HTML(FAILED)
            with gr.Column(scale=2, min_width=0, elem_id="progress_side"):
                gr.Markdown("#### Work on next")
                tips = gr.Markdown()
                gr.Markdown("#### Coach")
                advice = gr.Markdown("Reads your recent debriefs and finds the mistakes that repeat. Uses your coding model.")
                btn = gr.Button("Find my mistakes", variant="primary", size="sm")
        tab.select(render, inputs=[kind], outputs=[body, tips])
        kind.input(render, inputs=[kind], outputs=[body, tips])
        btn.click(lambda: (yield from coach(router)), outputs=[advice])
