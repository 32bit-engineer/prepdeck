"""Dashboard: practice stats, plus curated interview experiences and engineering blog posts."""

import html
import time

import gradio as gr

import json

from api import bank, db, feed, roadmap, saved
from api import game
from ui import profile
from ui.achievements import quests_html
from ui.plan import button, today_parts
from ui.problems import link
from utils.ui import visible_if, box, empty, five

VIEWS = ["All experiences", "DSA", "LLD", "HLD", "Engineering blogs"]
SECTIONS = ["Overview", "Experiences", "Blogs"]
AREAS = VIEWS[:4]
STALE_AFTER = 12 * 3600
SHOWN = 60
SORT = "Newest first"
e = html.escape


def ago(ts: float) -> str:
    days = int((time.time() - ts) // 86400)
    return "today" if days < 1 else "yesterday" if days == 1 else f"{days} days ago" if days < 60 else f"{days // 30} months ago"


ROUNDS = (("coding", "Coding"), ("lld", "Low-level design"), ("system_design", "System design"), ("sql", "SQL"), ("concepts", "Concepts"), ("resume", "Resume"), ("ade", "Build with AI"))


def grades() -> dict:
    """type -> (average grade, how many), of the kinds of interview that have one."""
    return {r["type"]: (r["avg"], r["n"]) for r in db.query(f"SELECT p.type, AVG(a.score) AS avg, COUNT(*) AS n FROM attempts a JOIN problems p ON p.id = a.problem_id WHERE a.score IS NOT NULL AND {db.ONCE} GROUP BY p.type")}


def finding() -> str:
    """What the grades say, in one line."""
    have = grades()
    known = sorted(((have[t][0], label) for t, label in ROUNDS if t in have), key=lambda x: -x[0])
    untried = [label for t, label in ROUNDS if t not in have]
    if not known:
        return "Nothing is graded yet. One interview fills in your first round."
    says = f"{known[0][1]} is your strongest round, at {known[0][0]:.1f} out of 5."
    if untried:
        return f'{says} {" and ".join(", ".join(untried).rsplit(", ", 1))} {"is" if len(untried) == 1 else "are"} still untested.'
    return f"{says} {known[-1][1]} needs the most work, at {known[-1][0]:.1f}."


def head_html() -> str:
    return f'<div class="page"><div class="page-head"><h1>Dashboard</h1><p>{finding()}</p></div></div>'


def next_html() -> str:
    """The one next step: the first unsolved problem of the next pattern on the roadmap. Empty until the problem bank exists."""
    if not bank.count():
        return ""
    name = roadmap.next_up(roadmap.progress())
    l = next((x for x in bank.all_ladders() if x["name"] == name), None)
    step = next((s for s in l["steps"] if not s["solved"]), None) if l else None
    if not step:
        return ""
    named = lambda s: "A problem in disguise" if s["stage"] == "disguised" and not s["solved"] else s["title"]
    steps = "".join(f'<li{" class=done" if s["solved"] else " class=now" if s is step else ""}><i></i><span>{e(named(s))}</span><small>{"Solved" if s["solved"] else e(s["difficulty"])}</small></li>' for s in l["steps"])
    return (f'<section class="card dash-next"><div class="card-top"><h2>Next step</h2><small class="muted">{e(name)}, {l["done"]} of {l["total"]} done</small></div>'
            f'<h3>{e(named(step))}</h3><p>{e(step["difficulty"])}. The next problem of this pattern on your roadmap.</p><ul class="dash-steps">{steps}</ul>'
            f'<div class="dash-act">{link("Solve it", "solve", step["slug"])}'
            f'<a class="quiet" href="#quiz" data-bridge="quiz_bridge" data-act="start" data-key="{e("pq:" + name)}" data-go="quiz" data-first="1">Quiz me on it</a>'
            f'<a class="quiet" href="#problems" data-roadmap="{e(name)}">See the roadmap</a></div></section>')


def ready_html() -> str:
    """How ready you are for each round of a loop. A round without a grade says so: 0 would look like a result."""
    have, cells = grades(), ""
    for type_, label in ROUNDS:
        if type_ in have:
            avg, n = have[type_]
            cells += f'<li><span>{label}</span><b>{avg:.1f}</b>{five(avg)}<small>{n} graded</small></li>'
        else:
            start = button("Start one", "pick_bridge", "pick", json.dumps([type_, db.RANDOM, db.RANDOM]), "#interview", "text")
            cells += f'<li class="untried"><span>{label}</span><b>-</b>{five(0)}<small>Not tried. {start}</small></li>'
    counts = db.query(f"SELECT (SELECT COUNT(*) FROM attempts a JOIN problems p ON p.id = a.problem_id WHERE a.score IS NOT NULL AND {db.ONCE}) AS graded, (SELECT COUNT(DISTINCT key) FROM activity WHERE kind = 'read') AS topics")[0]
    done = f'{len(bank.solved())} solved, {counts["graded"]} graded, {counts["topics"]} topic{"" if counts["topics"] == 1 else "s"} read'
    return f'<section class="card ready"><div class="card-top"><h2>Readiness</h2><small class="muted">{done}</small></div><ul class="strip">{cells}</ul></section>'


def overview_html() -> str:
    db.expire_stale()
    label, text, cta = today_parts()
    cols = lambda *cards: f'<div class="dash-cols">{"".join(cards)}</div>'
    return f"""<div class="page dash">{ready_html()}
  {cols(next_html(), f'''<section class="card dash-today">{quests_html(game.state(), card=False)}
    <div class="today-line"><div><b>{label}</b><p>{text}</p></div><a class="quiet" href="#plan">{cta}</a></div></section>''')}
  {cols(profile.latest(3),profile.work_on_next(roadmap.progress() if bank.count() else {}))}
</div>"""


def whole_words(text: str) -> str:
    """The stored excerpt is cut at 280 characters, often inside a word."""
    return text if len(text) < 280 else text.rsplit(" ", 1)[0].rstrip(" ,.;:") + "..."


def feed_view(view: str, search: str = "", page: int = 0, sort: str = SORT):
    """(html, page, pages): one page of the archive. The page is clamped, so a filter that leaves fewer posts still shows something."""
    errors = [] if feed.refreshing() else feed.last_errors
    done = saved.keys("post")
    notes = "".join(f'<p class="warn">{e(x)}</p>' for x in errors)
    blogs = view == "Engineering blogs"
    kind, area = ("blogs", "") if blogs else ("experiences", "" if view == VIEWS[0] else view)
    rows, total = feed.page(kind, area, search, page, sort=sort)
    pages = max(1, -(-total // feed.PAGE_SIZE))
    if page >= pages:
        page = pages - 1
        rows, total = feed.page(kind, area, search, page, sort=sort)
    updated = float(db.get_setting("feed.updated", "0", shared=True))
    if not rows:
        nothing = (empty("No posts yet", "They are being fetched. Look again in a minute.") if not updated else
                   empty(f'No posts match "{e(search)}"', "Try a company or a topic.", '<button type="button" class="secondary" data-clear="feed_search">Clear search</button>') if search else empty("No posts here yet", "Try another area."))
        return f'<div class="page">{notes}{nothing}</div>', 0, 1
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
            f'<p>{e(whole_words(x["excerpt"]))}</p><div class="item-meta">{"".join(f"<span class=chip>{e(a)}</span>" for a in x["areas"])}'
            f'<span>{x["votes"]} upvote{"" if x["votes"] == 1 else "s"}</span><span>{ago(x["created"])}</span><span>LeetCode</span>{save_button(x["url"], done)}</div></div>'
            for x in rows
        ]
    status = "updating in the background" if feed.refreshing() else f"updated {ago(updated)}"
    return f'<div class="page">{notes}<div class="feed">{"".join(items)}</div><p class="muted small">{total} post{"s" if total != 1 else ""}, {status}</p></div>', page, pages


def feed_html(view: str, search: str = "", page: int = 0) -> str:
    return feed_view(view, search, page)[0]


def save_button(url: str, done: set) -> str:
    if url in done:
        return '<span class="badge green save">Saved</span>'
    return f'<button type="button" class="save" data-bridge="feed_bridge" data-act="save" data-key="{e(url)}">Save</button>'


def draw(section: str, area: str, query: str, sort: str, page: int = 0):
    """The feed outputs: the page's HTML, the page number kept, whether Previous / Next can be used, and where you are."""
    html_, page, pages = feed_view("Engineering blogs" if section == SECTIONS[2] else area, query, page, sort)
    return html_, page, gr.update(interactive=page > 0), gr.update(interactive=page < pages - 1), f"Page {page + 1} of {pages}"


def get_dashboard_ui(demo: gr.Blocks) -> None:
    with gr.Tab("Dashboard") as tab:
        head = gr.HTML(elem_id="dash_head")
        section = gr.Radio(SECTIONS, value=SECTIONS[0], show_label=False, container=False, elem_classes=["segmented"], elem_id="dash_sections")
        with gr.Column(elem_id="dash_overview") as overview_box:
            stats_view = gr.HTML()
        with gr.Column(elem_classes=["off"]) as feed_box:
            with gr.Row(elem_id="feed_bar", equal_height=True):
                search = gr.Textbox(show_label=False, container=False, placeholder="Search posts by company, topic or title", max_lines=1, elem_id="feed_search", scale=1)
                sort = gr.Dropdown(list(feed.SORTS), value=SORT, label="Sort posts by", show_label=False, container=False, filterable=False, elem_id="feed_sort", scale=0, min_width=150)
                refresh_btn = gr.Button("Refresh", size="sm", scale=0, min_width=0)
            area = gr.Radio(AREAS, value=AREAS[0], show_label=False, container=False, elem_classes=["choice"], elem_id="feed_area")
            items = gr.HTML()
            with gr.Row(equal_height=True, elem_classes=["pager"], elem_id="feed_pager"):
                prev_btn = gr.Button("Previous", size="sm", scale=0, min_width=120)
                where = gr.Markdown()
                next_btn = gr.Button("Next", size="sm", scale=0, min_width=120)
        page = gr.State(0)
        bridge = gr.Textbox(show_label=False, container=False, elem_id="feed_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="feed_bridge_go", elem_classes=["offscreen"])

        def save_post(message, current, chosen, query, order, at):
            try:
                url = json.loads(message)["key"]
            except (ValueError, KeyError, TypeError):
                return [gr.update()] * 5
            gr.Info(saved.add_post(url), duration=4)
            return draw(current, chosen, query, order, at)

        def refresh(current, chosen, query, order):
            gr.Info("Refreshing in the background. Posts you have not seen show up next time you open this tab.", duration=4)
            feed.refresh_async()
            return draw(current, chosen, query, order)

        def switch(current, chosen, query, order, before):
            """Show one section; the others are hidden and only the open one is drawn."""
            if current in SECTIONS[1:] and time.time() - float(db.get_setting("feed.updated", "0", shared=True)) > STALE_AFTER:
                feed.refresh_async()  # in the background: show what is archived now, the new posts come with the next visit
            shown = draw(current, chosen, query, order) if current in SECTIONS[1:] else [gr.update()] * 5
            overview, head_ = overview_html() if current == SECTIONS[0] else None, head_html()  # only sent when they are not what the page already has
            return (
                box(current == SECTIONS[0]), box(current in SECTIONS[1:]),
                gr.update(visible=visible_if(current == SECTIONS[1])),
                gr.skip() if overview in (None, before.get("overview")) else overview, gr.skip() if head_ == before.get("head") else head_,
                *shown, {"overview": overview or before.get("overview"), "head": head_},
            )

        filters = [section, area, search, sort]
        sent = gr.State({})
        parts = [overview_box, feed_box, area, stats_view, head, items, page, prev_btn, next_btn, where, sent]
        feed_out = [items, page, prev_btn, next_btn, where]
        for event in (tab.select, section.input):
            event(switch, inputs=filters + [sent], outputs=parts, trigger_mode="always_last").failure(fn=None, js="() => window.pageFailed()")
        for event in (area.input, search.change, sort.input):
            event(lambda *now: draw(*now), inputs=filters, outputs=feed_out)
        refresh_btn.click(refresh, inputs=filters, outputs=feed_out)
        prev_btn.click(lambda *now: draw(*now[:-1], now[-1] - 1), inputs=filters + [page], outputs=feed_out)
        next_btn.click(lambda *now: draw(*now[:-1], now[-1] + 1), inputs=filters + [page], outputs=feed_out)
        go.click(save_post, inputs=[bridge] + filters + [page], outputs=feed_out)
