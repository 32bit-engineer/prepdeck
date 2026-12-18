"""Dashboard: practice stats, plus curated interview experiences and engineering blog posts."""

import datetime as dt
import html
import time

import gradio as gr

import json

from api import db, feed, plan, reset, saved
from resources.data import interview_types
from api import game
from ui.achievements import donut, quests_html
from ui.plan import heatmap, today_card

TYPE_LABELS = {v: k for k, v in interview_types}
VIEWS = ["All experiences", "DSA", "LLD", "HLD", "Engineering blogs"]
STALE_AFTER = 12 * 3600
SHOWN = 60
e = html.escape


def ago(ts: float) -> str:
    days = int((time.time() - ts) // 86400)
    return "today" if days < 1 else "yesterday" if days == 1 else f"{days} days ago" if days < 60 else f"{days // 30} months ago"


def bar(label: str, done: int, total: int, tone: str) -> str:
    pct = 100 * done / total if total else 0
    return f'<div class="meter">{donut(pct, tone, f"{pct:.0f}%")}<span class="meter-label">{e(label)}</span><b>{done} / {total}</b></div>'


def status_badge(r) -> str:
    if r["score"] is not None:
        tone = "green" if r["score"] >= 4 else "amber" if r["score"] >= 3 else "red"
        return f'<span class="badge {tone}">{r["score"]:g}/5</span>'
    if r["mode"] == "practice":
        return '<span class="badge">Practice</span>'
    return {"expired": '<span class="badge amber">Closed</span>', "active": '<span class="badge amber">In progress</span>'}.get(r["status"], '<span class="badge">Not graded</span>')


def stats_html() -> str:
    db.expire_stale()
    problems = db.query(
        """SELECT p.type, EXISTS(SELECT 1 FROM submissions s JOIN attempts a ON a.id = s.attempt_id
                                 WHERE a.problem_id = p.id AND s.verdict LIKE '%Accepted%') AS solved
           FROM problems p"""
    )
    solved = sum(p["solved"] for p in problems if p["type"] == "coding")
    coding = sum(p["type"] == "coding" for p in problems)
    graded = db.query("SELECT COUNT(*) AS n, AVG(score) AS avg FROM attempts WHERE score IS NOT NULL")[0]
    bars = ""
    for type_, label, tone in (("coding", "DSA", "green"), ("lld", "LLD", "amber"), ("system_design", "HLD", "blue")):
        ids = db.query("""SELECT COUNT(*) AS total, COALESCE(SUM(EXISTS(SELECT 1 FROM attempts a WHERE a.problem_id = p.id AND a.score IS NOT NULL)), 0) AS done
                          FROM problems p WHERE p.type = ?""", type_)[0]
        bars += bar(f"{label} graded", ids["done"], ids["total"], tone)
    recent = db.query(
        """SELECT p.title, p.type, p.difficulty, a.score, a.ended_at, a.started_at, a.mode, a.status
           FROM attempts a JOIN problems p ON p.id = a.problem_id ORDER BY a.id DESC LIMIT 6"""
    )
    rows = "".join(
        f'<div class="row"><span class="row-title">{e(r["title"])}</span><span class="badge {e(r["difficulty"].lower())}">{e(r["difficulty"])}</span>'
        f'<span class="muted">{e(TYPE_LABELS.get(r["type"], r["type"]))}</span>'
        f'<span class="right">{status_badge(r)}</span><span class="muted">{ago(r["started_at"])}</span></div>'
        for r in recent
    ) or '<p class="empty">No interviews yet. Start one from the Interview page.</p>'
    avg = f"{graded['avg']:.1f}" if graded["n"] else "-"
    return f"""<div class="page">
  <div class="page-head"><h1>Dashboard</h1><p>Your practice so far.</p></div>
  {today_card()}
  {quests_html(game.state())}
  <div class="grid-2">
    <div class="card"><div class="card-label">Your progress</div>
      <div class="big">{solved}<small> / {coding} DSA problems accepted</small></div>
      <div class="meters">{bars}</div></div>
    <div class="card"><div class="card-label">Interviews</div>
      <div class="pair"><div><div class="big">{graded['n']}</div><div class="muted">graded</div></div>
      <div><div class="big">{avg}<small>{' / 5' if graded['n'] else ''}</small></div><div class="muted">average score</div></div>
      <div><div class="big">{len(problems)}</div><div class="muted">problems generated</div></div></div></div>
  </div>
  <div class="card"><div class="card-label">Recent activity</div>{rows}</div>
  {heatmap(plan.daily(), dt.date.today())}
</div>"""


def save_button(url: str, done: set) -> str:
    if url in done:
        return '<span class="badge green save">Saved</span>'
    return f'<button type="button" class="save" data-bridge="feed_bridge" data-act="save" data-key="{e(url)}">Save</button>'


def feed_html(view: str, search: str = "") -> str:
    data = feed.load(search)
    errors = [] if feed.refreshing() else feed.last_errors
    done = saved.keys("post")
    notes = "".join(f'<p class="warn">{e(x)}</p>' for x in errors)
    if view == "Engineering blogs":
        items = [
            f'<div class="item"><a href="{e(feed.web_url(b["url"]) or "#")}" target="_blank" rel="noopener noreferrer">{e(b["title"])}</a>'
            f'<div class="item-meta"><span>{e(b["site"])}</span><span>{b["points"]} points</span>'
            f'<a href="{e(feed.web_url(b["discussion"]) or "#")}" target="_blank" rel="noopener noreferrer">{b["comments"]} comments</a><span>{ago(b["created"])}</span>{save_button(b["url"], done)}</div></div>'
            for b in data["blogs"]
        ]
    else:
        items = [
            f'<div class="item"><a href="{e(feed.web_url(x["url"]) or "#")}" target="_blank" rel="noopener noreferrer">{e(x["title"])}</a>'
            f'<p>{e(x["excerpt"])}</p><div class="item-meta">{"".join(f"<span class=chip>{e(a)}</span>" for a in x["areas"])}'
            f'<span>{x["votes"]} upvotes</span><span>{ago(x["created"])}</span><span>LeetCode</span>{save_button(x["url"], done)}</div></div>'
            for x in data["experiences"] if view == VIEWS[0] or view in x["areas"]
        ]
    if not items:
        empty = "Nothing here yet. The latest posts are being fetched in the background, check back in a minute." if not data["updated"] else "Nothing matched this filter."
        return f'<div class="page">{notes}<p class="empty">{empty}</p></div>'
    count = f"Showing {SHOWN} of {len(items)}, search to find older ones" if len(items) > SHOWN else f"{len(items)} saved"
    status = "updating in the background" if feed.refreshing() else f"updated {ago(data['updated'])}"
    return f'<div class="page">{notes}<div class="feed">{"".join(items[:SHOWN])}</div><p class="muted small">{count}, {status}.</p></div>'


def get_dashboard_ui(demo: gr.Blocks) -> None:
    with gr.Tab("Dashboard") as tab:
        stats = gr.HTML()
        reset_open = gr.Button("Reset progress", size="sm", elem_id="reset_open")
        with gr.Group(visible=False, elem_id="reset_panel") as reset_panel:
            gr.HTML('<p class="reset-note"><b>Choose what to reset.</b> It is deleted for good and cannot be undone. Rank, XP, streaks, quests and badges are worked out from this data, so they reset with it.</p>')
            picks = gr.CheckboxGroup(show_label=False, container=False, elem_id="reset_choices")
            with gr.Row():
                reset_go = gr.Button("Reset selected", size="sm", elem_id="reset_go", scale=0, min_width=140)
                reset_cancel = gr.Button("Cancel", size="sm", scale=0, min_width=100)
        with gr.Row(elem_id="feed_bar", equal_height=True):
            view = gr.Radio(VIEWS, value=VIEWS[0], show_label=False, container=False, elem_classes=["segmented"], scale=5)
            refresh_btn = gr.Button("Refresh", size="sm", scale=0, min_width=110)
        search = gr.Textbox(show_label=False, container=False, placeholder="Search saved posts by company, topic or title", max_lines=1, elem_id="feed_search")
        items = gr.HTML()
        bridge = gr.Textbox(show_label=False, container=False, elem_id="feed_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="feed_bridge_go", elem_classes=["offscreen"])

        def save_post(message, current, query):
            try:
                url = json.loads(message)["key"]
            except (ValueError, KeyError, TypeError):
                return gr.update()
            gr.Info(saved.add_post(url))
            return feed_html(current, query)

        def refresh(current, query):
            gr.Info("Refreshing in the background. New posts show up next time you open this tab.")
            feed.refresh_async()
            return feed_html(current, query)

        def show(current, query):
            if time.time() - feed.load()["updated"] > STALE_AFTER:
                feed.refresh_async()  # in the background: show what is archived now, the new posts come with the next visit
            return stats_html(), feed_html(current, query)

        def open_reset():
            n = reset.counts()
            choices = [(f"{label} ({n[k]}): {what}", k) for k, (label, what, _, _) in reset.GROUPS.items()]
            return gr.update(visible=True), gr.update(choices=choices, value=[])

        def do_reset(chosen):
            if not chosen:
                gr.Warning("Tick at least one item to reset.")
                return gr.update(), gr.update(), gr.update()
            gr.Info("Reset: " + ", ".join(reset.reset(chosen)) + ".")
            return stats_html(), gr.update(visible=False), gr.update(value=[])

        filters = [view, search]
        reset_open.click(open_reset, outputs=[reset_panel, picks])
        reset_cancel.click(lambda: gr.update(visible=False), outputs=[reset_panel])
        reset_go.click(do_reset, inputs=[picks], outputs=[stats, reset_panel, picks])

        for event in (demo.load, tab.select):
            event(show, inputs=filters, outputs=[stats, items])
        view.input(feed_html, inputs=filters, outputs=[items])
        search.change(feed_html, inputs=filters, outputs=[items])
        refresh_btn.click(refresh, inputs=filters, outputs=[items])
        go.click(save_post, inputs=[bridge] + filters, outputs=[items])
