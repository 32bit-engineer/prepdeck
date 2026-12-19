"""Dashboard: practice stats, plus curated interview experiences and engineering blog posts."""

import datetime as dt
import html
import time

import gradio as gr

import json

from api import bank, db, feed, plan, reset, roadmap, saved
from resources.data import interview_types
from api import game
from ui.achievements import donut, quests_html
from ui.plan import heatmap, today_parts

TYPE_LABELS = {v: k for k, v in interview_types}
VIEWS = ["All experiences", "DSA", "LLD", "HLD", "Engineering blogs"]
SECTIONS = ["Overview", "Activity", "Interview experiences", "Engineering blogs"]
AREAS = VIEWS[:4]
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


def stats() -> dict:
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
    return {"progress": bars, "solved": solved, "coding": coding, "graded": graded, "avg": avg, "problems": len(problems), "rows": rows}


def stat(caption: str, value: str, small: str = "") -> str:
    return f'<div class="stat"><span>{e(caption)}</span><b>{value}<small>{small}</small></b></div>'


def next_pattern_html() -> str:
    """One card pointing at the next pattern on the roadmap and its quiz. Empty until the problem bank exists."""
    if not bank.count():
        return ""
    have = roadmap.progress()
    name = roadmap.next_up(have)
    l = next((x for x in bank.all_ladders() if x["name"] == name), None)
    if not l:
        return ""
    started = sum(1 for p in have.values() if p["state"])
    return (f'<div class="card dash-next"><div><div class="card-label">Next on your roadmap · {started} of {len(have)} patterns started</div>'
            f'<b>{e(name)}</b><p>{e(l["spot"])}</p></div><div class="dash-next-act">'
            f'<a class="cta" href="#problems" data-roadmap="{e(name)}">Open on the roadmap</a>'
            f'<a class="ghost-link" href="#quiz" data-bridge="quiz_bridge" data-act="start" data-key="{e("pq:" + name)}" data-go="quiz" data-first="1">Quiz me on it</a></div></div>')


def overview_html() -> str:
    d = stats()
    g = d["graded"]
    label, text, cta = today_parts()
    avg = (d["avg"], " / 5") if g["n"] else ("-", "")
    return f"""<div class="page dash">
  <div class="page-head"><h1>Dashboard</h1><p>Your practice so far.</p></div>
  <div class="card dash-stats">{stat("DSA accepted", str(d["solved"]), f" / {d['coding']}")}{stat("Interviews graded", str(g["n"]))}{stat("Average score", *avg)}{stat("Problems generated", str(d["problems"]))}</div>
  <div class="dash-cols">
    <div class="card dash-today"><div class="today-line"><div><div class="card-label">{label}</div><p>{text}</p></div><a class="cta" href="#plan">{cta}</a></div>{quests_html(game.state(), card=False)}</div>
    <div class="card dash-progress"><div class="card-label">Graded by area</div><div class="meters">{d['progress']}</div></div>
  </div>
  {next_pattern_html()}
</div>"""


def activity_html() -> str:
    return f"""<div class="page"><div class="card"><div class="card-label">Recent activity</div>{stats()['rows']}</div>
  {heatmap(plan.daily(), dt.date.today())}</div>"""


def feed_view(view: str, search: str = "", page: int = 0):
    """(html, page, pages): one page of the archive. The page is clamped, so a filter that leaves fewer posts still shows something."""
    errors = [] if feed.refreshing() else feed.last_errors
    done = saved.keys("post")
    notes = "".join(f'<p class="warn">{e(x)}</p>' for x in errors)
    blogs = view == "Engineering blogs"
    kind, area = ("blogs", "") if blogs else ("experiences", "" if view == VIEWS[0] else view)
    rows, total = feed.page(kind, area, search, page)
    pages = max(1, -(-total // feed.PAGE_SIZE))
    if page >= pages:
        page = pages - 1
        rows, total = feed.page(kind, area, search, page)
    updated = float(db.get_setting("feed.updated", "0", shared=True))
    if not rows:
        empty = "Nothing here yet. The latest posts are being fetched in the background, check back in a minute." if not updated else "Nothing matched this filter."
        return f'<div class="page">{notes}<p class="empty">{empty}</p></div>', 0, 1
    if blogs:
        items = [
            f'<div class="item"><a href="{e(feed.web_url(b["url"]) or "#")}" target="_blank" rel="noopener noreferrer">{e(b["title"])}</a>'
            f'<div class="item-meta"><span>{e(b["site"])}</span><span>{b["points"]} points</span>'
            f'<a href="{e(feed.web_url(b["discussion"]) or "#")}" target="_blank" rel="noopener noreferrer">{b["comments"]} comments</a><span>{ago(b["created"])}</span>{save_button(b["url"], done)}</div></div>'
            for b in rows
        ]
    else:
        items = [
            f'<div class="item"><a href="{e(feed.web_url(x["url"]) or "#")}" target="_blank" rel="noopener noreferrer">{e(x["title"])}</a>'
            f'<p>{e(x["excerpt"])}</p><div class="item-meta">{"".join(f"<span class=chip>{e(a)}</span>" for a in x["areas"])}'
            f'<span>{x["votes"]} upvotes</span><span>{ago(x["created"])}</span><span>LeetCode</span>{save_button(x["url"], done)}</div></div>'
            for x in rows
        ]
    status = "updating in the background" if feed.refreshing() else f"updated {ago(updated)}"
    return f'<div class="page">{notes}<div class="feed">{"".join(items)}</div><p class="muted small">Page {page + 1} of {pages} · {total} saved, {status}.</p></div>', page, pages


def feed_html(view: str, search: str = "", page: int = 0) -> str:
    return feed_view(view, search, page)[0]


def save_button(url: str, done: set) -> str:
    if url in done:
        return '<span class="badge green save">Saved</span>'
    return f'<button type="button" class="save" data-bridge="feed_bridge" data-act="save" data-key="{e(url)}">Save</button>'


def draw(section: str, area: str, query: str, page: int = 0):
    """The feed outputs: the page's HTML, the page number kept, and whether Previous / Next can be used."""
    html_, page, pages = feed_view("Engineering blogs" if section == SECTIONS[3] else area, query, page)
    return html_, page, gr.update(interactive=page > 0), gr.update(interactive=page < pages - 1)


def get_dashboard_ui(demo: gr.Blocks) -> None:
    with gr.Tab("Dashboard") as tab:
        section = gr.Radio(SECTIONS, value=SECTIONS[0], show_label=False, container=False, elem_classes=["segmented"], elem_id="dash_sections")
        with gr.Column(elem_id="dash_overview") as overview_box:
            stats_view = gr.HTML()
            reset_open = gr.Button("Reset progress", size="sm", elem_id="reset_open")
            with gr.Group(visible=False, elem_id="reset_panel") as reset_panel:
                gr.HTML('<p class="reset-note"><b>Choose what to reset.</b> It is deleted for good and cannot be undone, and so is everything that depends on it: History entries, plan ticks, list and saved entries, sprint reviews. Rank, XP, streaks, quests and badges are worked out from this data, so they reset with it.</p>')
                picks = gr.CheckboxGroup(show_label=False, container=False, elem_id="reset_choices")
                with gr.Row():
                    reset_go = gr.Button("Reset selected", size="sm", elem_id="reset_go", scale=0, min_width=140)
                    reset_cancel = gr.Button("Cancel", size="sm", scale=0, min_width=100)
        with gr.Column(visible=False) as activity_box:
            activity_view = gr.HTML()
        with gr.Column(visible=False) as feed_box:
            with gr.Row(elem_id="feed_bar", equal_height=True):
                area = gr.Radio(AREAS, value=AREAS[0], show_label=False, container=False, elem_classes=["segmented"], scale=5)
                refresh_btn = gr.Button("Refresh", size="sm", scale=0, min_width=110)
            search = gr.Textbox(show_label=False, container=False, placeholder="Search saved posts by company, topic or title", max_lines=1, elem_id="feed_search")
            items = gr.HTML()
            with gr.Row(equal_height=True, elem_id="feed_pager"):
                prev_btn = gr.Button("Previous", size="sm", scale=0, min_width=120)
                next_btn = gr.Button("Next", size="sm", scale=0, min_width=120)
        page = gr.State(0)
        bridge = gr.Textbox(show_label=False, container=False, elem_id="feed_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="feed_bridge_go", elem_classes=["offscreen"])

        def save_post(message, current, chosen, query, at):
            try:
                url = json.loads(message)["key"]
            except (ValueError, KeyError, TypeError):
                return [gr.update()] * 4
            gr.Info(saved.add_post(url))
            return draw(current, chosen, query, at)

        def refresh(current, chosen, query):
            gr.Info("Refreshing in the background. Posts you have not seen show up next time you open this tab.")
            feed.refresh_async()
            return draw(current, chosen, query, 0)

        def switch(current, chosen, query):
            """Show one section; the others are hidden and only the open one is drawn."""
            if current in SECTIONS[2:] and time.time() - float(db.get_setting("feed.updated", "0", shared=True)) > STALE_AFTER:
                feed.refresh_async()  # in the background: show what is archived now, the new posts come with the next visit
            shown = draw(current, chosen, query, 0) if current in SECTIONS[2:] else [gr.update()] * 4
            return (
                gr.update(visible=current == SECTIONS[0]), gr.update(visible=current == SECTIONS[1]), gr.update(visible=current in SECTIONS[2:]),
                gr.update(visible=current == SECTIONS[2]),
                overview_html() if current == SECTIONS[0] else gr.update(),
                activity_html() if current == SECTIONS[1] else gr.update(),
                *shown,
            )

        def open_reset():
            n = reset.counts()
            choices = [(f"{label} ({n[k]}): {what}", k) for k, (label, what, _, _) in reset.GROUPS.items()]
            return gr.update(visible=True), gr.update(choices=choices, value=[])

        def do_reset(chosen):
            if not chosen:
                gr.Warning("Tick at least one item to reset.")
                return gr.update(), gr.update(), gr.update()
            gr.Info("Reset: " + ", ".join(reset.reset(chosen)) + ".")
            return overview_html(), gr.update(visible=False), gr.update(value=[])

        filters = [section, area, search]
        parts = [overview_box, activity_box, feed_box, area, stats_view, activity_view, items, page, prev_btn, next_btn]
        feed_out = [items, page, prev_btn, next_btn]
        reset_open.click(open_reset, outputs=[reset_panel, picks])
        reset_cancel.click(lambda: gr.update(visible=False), outputs=[reset_panel])
        reset_go.click(do_reset, inputs=[picks], outputs=[stats_view, reset_panel, picks])

        for event in (demo.load, tab.select, section.input):
            event(switch, inputs=filters, outputs=parts)
        area.input(lambda a, b, c: draw(a, b, c, 0), inputs=filters, outputs=feed_out)
        search.change(lambda a, b, c: draw(a, b, c, 0), inputs=filters, outputs=feed_out)
        refresh_btn.click(refresh, inputs=filters, outputs=feed_out)
        prev_btn.click(lambda a, b, c, at: draw(a, b, c, at - 1), inputs=filters + [page], outputs=feed_out)
        next_btn.click(lambda a, b, c, at: draw(a, b, c, at + 1), inputs=filters + [page], outputs=feed_out)
        go.click(save_post, inputs=[bridge] + filters + [page], outputs=feed_out)
