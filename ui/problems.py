"""Problems tab: pattern ladders, a mystery problem, and search over the whole problem bank."""

import datetime as dt
import html
import json
import random
from pathlib import Path
from urllib.parse import quote

import gradio as gr

from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Route

from resources import questions

from api import bank, db, design, learn, lists, search, users
from utils.ui import box, empty

e = html.escape
GUIDE = json.loads((Path(__file__).resolve().parent.parent / "resources" / "pattern_guide.json").read_text())
STAGES = {
    "warmup": ("Warm up", "Get the mechanics working."),
    "build": ("Build", "The standard interview form of the pattern."),
    "disguised": ("Stretch", "Same pattern, but the wording won't give it away."),
}


def button(label: str, act: str, key="", cls: str = "primary") -> str:
    return f'<button type="button" class="{cls}" data-bridge="problems_bridge" data-act="{act}" data-key="{e(str(key))}">{e(label)}</button>'


def link(label: str, act: str, key="", cls: str = "primary") -> str:
    """Opens a problem. A real link, so the browser's own right-click menu can open it in a new tab; a plain click is handled in the page (routing.js).
    It goes on with the last attempt; a button that says "again" starts from an empty editor."""
    target = "mystery" if act == "mystery" else quote(str(key), safe="")
    return (f'<a class="{cls}" href="/problem/{target}{"?fresh=1" if "again" in label.lower() else ""}">{e(label)}</a>')


def problem_id(key: str) -> int:
    """The stored problem behind /problem/<slug | stored id | mystery | lld:Parking Lot>. Raises ValueError when there is none."""
    if key.split(":")[0] in design.KINDS:
        return design.open_problem(*key.split(":", 1))
    pid = int(key) if key.isdigit() else bank.open_problem(mystery_slug() if key == "mystery" else key)
    if not db.get_problem(pid):
        raise ValueError(f"No problem {key}")
    return pid


def open_route(request):
    """/problem/<key>: the same page as clicking Solve, for a new tab or a bookmark."""
    try:
        pid = problem_id(request.path_params["key"])
    except (ValueError, TypeError):
        return RedirectResponse(f"/?retry={quote(request.path_params['key'], safe='')}#session")  # opening it there says why it cannot be opened
    back = request.query_params.get("back")
    return RedirectResponse(f"/?retry={pid}" + ("&fresh=1" if request.query_params.get("fresh") else "") + (f"&back={quote(back, safe='')}" if back else "") + "#interview")


def search_route(request):
    """/search?q=: the problems and the Learn topics for the search in the top bar (ui/assets/palette.js)."""
    text = " ".join(request.query_params.get("q", "").split())[:80]
    rows = bank.search(text, "All", "All", 0, 7)[0] if text else []
    if text and len(rows) < 7 and not users.is_guest():  # titles first, as before; then what the words and the meaning say it is about: that may call a paid model, so never for a visitor
        have = {r["slug"] for r in rows}
        near = [s for s in search.find(text, 7) if s not in have][:7 - len(rows)]
        found = bank.info(near) if near else {}
        rows = [*rows, *(found[s] for s in near if s in found)]
    topics = [{"key": f"{cat}/{slug}", "title": title, "group": group} for cat, group, _, items in learn.CATALOG for slug, title in items if text and text.lower() in f"{title} {group}".lower()]
    return JSONResponse({"problems": [{k: r[k] for k in ("slug", "num", "title", "difficulty")} for r in rows], "topics": topics[:5]})


routes = [Route("/problem/{key}", open_route), Route("/search", search_route)]


def badge(difficulty: str) -> str:
    return f'<span class="badge {e(difficulty.lower())}">{e(difficulty)}</span>'


def home_html() -> str:
    ladders = bank.all_ladders()
    solved = len(bank.solved())
    cards = ""
    for i, l in enumerate(ladders):
        pct = 100 * l["done"] // l["total"]
        state = "complete" if l["done"] == l["total"] else "started" if l["done"] else ""
        dots = "".join(f'<i class="{"on" if s["solved"] else ""}"></i>' for s in l["steps"]) + f'<i class="{"on" if l["revisit"]["solved"] else ""}"></i>'
        cards += (f'<button type="button" class="ladder-card {state}" data-bridge="problems_bridge" data-act="ladder" data-key="{e(l["name"])}">'
                  f'<span class="ladder-top"><b>{e(l["name"])}</b><em>{pct}%</em></span><span class="ladder-spot">{e(l["spot"])}</span>'
                  f'<span class="ladder-dots">{dots}<u>{l["done"]} of {l["total"]} steps</u></span></button>')
    done = sum(l["done"] == l["total"] for l in ladders)
    return f'''<div class="page"><section class="card lead"><div><small>Mystery problem</small><h2>Can you tell which pattern it needs?</h2>
      <p>A random unsolved problem from the ladders. In a real interview nobody tells you it's sliding window.</p></div>{link("Give me one", "mystery")}</section>
      <div class="ladder-head"><h3 class="section">Pattern ladders</h3><span>{solved} problem{"s" if solved != 1 else ""} solved · {done} of {len(ladders)} ladders complete</span></div>
      <div class="ladder-grid">{"".join(cards)}</div></div>'''


XP = '<u class="xp">+40 XP</u>'


def guide_html(name: str) -> str:
    """What the pattern is and how to spot it in a question."""
    g = GUIDE.get(name)
    if not g:
        return ""
    signs = "".join(f"<li>{e(t)}</li>" for t in g["signs"])
    return (f'<div class="guide"><div class="guide-what"><div class="eyebrow">What is {e(name)}?</div><p>{e(g["what"])}</p></div>'
            f'<div class="guide-spot"><div class="eyebrow">How to recognize it</div><ul>{signs}</ul>'
            f'<p class="remember"><b>To remember</b>{e(g["remember"])}</p></div></div>')


def examples_html(name: str) -> str:
    """A few worked examples of the pattern."""
    if name not in GUIDE:
        return ""
    examples = "".join(f'<li><b>{e(x["title"])}</b><span>{e(x["why"])}</span></li>' for x in GUIDE[name]["examples"])
    return f'<section class="card examples"><h2>Examples</h2><ul>{examples}</ul></section>'


def ladder_html(name: str, now: float = None) -> str:
    l = next((x for x in bank.all_ladders() if x["name"] == name), None)
    if not l:
        return home_html()
    rows, next_marked = "", False
    for n, s in enumerate(l["steps"], 1):
        label, hint = STAGES[s["stage"]]
        current = not s["solved"] and not next_marked
        next_marked = next_marked or current
        hidden = s["stage"] == "disguised" and not s["solved"]
        title = "Disguised problem" if hidden else e(s["title"])
        action = link("Solve again" if s["solved"] else "Solve", "solve", s["slug"], "ghost" if s["solved"] else "primary")
        rows += (f'<li class="step{" done" if s["solved"] else ""}{" next" if current else ""}"><span class="step-n">{n}</span>'
                 f'<div class="step-main"><div class="eyebrow">{label}</div><div class="step-title">{title} {badge(s["difficulty"])}{"" if s["solved"] else XP}</div><p>{hint} {s["ntests"]} test cases.</p></div><span class="row-actions">{"" if hidden else lists.button_html("bank:" + s["slug"], s["title"])}{action}</span></li>')
    r = l["revisit"]
    if r["slug"]:
        now = now if now is not None else dt.datetime.now().timestamp()
        if r["solved"]:
            note, action = "You solved it again a week later. It has stuck.", link("Solve again", "solve", r["slug"], "ghost")
        elif r["due"] is None:
            note, action = f"Opens {bank.REVISIT_DAYS} days after you first solve step 2.", '<span class="step-locked">Locked</span>'
        elif now < r["due"]:
            day = dt.date.fromtimestamp(r["due"])
            note, action = "Give it time to fade a little, then see if you can still do it.", f'<span class="step-locked">Opens {day.day} {day:%b}</span>'
        else:
            note, action = "Solve step 2 again from an empty editor, without looking at your old code.", link("Solve again", "solve", r["slug"])
        rows += (f'<li class="step{" done" if r["solved"] else ""}"><span class="step-n">{len(l["steps"]) + 1}</span>'
                 f'<div class="step-main"><div class="eyebrow">Revisit</div><div class="step-title">A week later</div><p>{note}</p></div>{action}</li>')
    quiz = f'<a class="ghost-link" href="#quiz" data-bridge="quiz_bridge" data-act="start" data-key="{e("pq:" + name)}" data-go="quiz" data-first="1">Quiz me on {e(name.split(" (")[0])}</a>'
    guide, examples = guide_html(l["name"]), examples_html(l["name"])
    return f'''<div class="page"><div class="ladder-nav">{button("All ladders", "home", cls="ghost back")}{quiz}</div>
      <div class="page-head"><h1>{e(l["name"])}</h1><p>{e(l["spot"])}</p></div>
      <div class="ladder-cols"><ol class="steps">{rows}</ol>
        <aside class="ladder-side"><div class="concept"><div><div class="eyebrow">The idea</div><p>{e(l["idea"])}</p></div><div class="trap"><div class="eyebrow">Where people slip</div><p>{e(l["trap"])}</p></div></div>
        {guide}</aside></div>{examples}</div>'''


def design_html() -> str:
    """LLD and HLD questions to practice: no tests to pass, so a design counts as done after a review that scores 4 of 5 or better."""
    finished = design.done()
    sections = ""
    for kind, name in design.KINDS.items():
        rows = ""
        for topic in questions.topics(kind):
            key = f"{kind}:{topic}"
            ok = key in finished
            rows += (f'<li class="bank-row design{" done" if ok else ""}"><span class="bank-check" title="{"Done" if ok else "Not done yet"}"></span>'
                     f'<span class="bank-title">{e(topic)}</span><span class="row-actions">{link("Practice again" if ok else "Practice", "design", key, "ghost" if ok else "primary")}</span></li>')
        count = sum(f"{kind}:{t}" in finished for t in questions.topics(kind))
        sections += f'<section><div class="ladder-head"><h3 class="section">{name}</h3><span>{count} of {len(questions.topics(kind))} done</span></div><ul class="bank-list">{rows}</ul></section>'
    return (f'<div class="page"><p class="muted">Each question opens as practice with a coach. Ask for feedback when you are ready: a review that scores {design.BAR} of 5 or better marks it done. '
            f'The review needs your own AI key; without one you can still work through the questions.</p><div class="design-cols">{sections}</div></div>')


def results_html(text: str, difficulty: str, tag: str, page: int):
    rows, total, page = bank.search(text, difficulty, tag, page)
    if not total:
        return f'<div class="page">{empty("Nothing matches", "Try fewer filters.")}</div>', 0
    solved = bank.solved()
    items = ""
    for r in rows:
        tags = "".join(f'<span class="chip">{e(t)}</span>' for t in json.loads(r["tags"])[:3])
        done = r["slug"] in solved
        first = next(iter(json.loads(r["tags"])), "")
        items += (f'<li class="bank-row{" done" if done else ""}"><span class="bank-check" title="{"Solved" if done else "Not solved yet"}"></span>'
                  f'<span class="bank-title"><b>{r["num"]}. {e(r["title"])}</b><small>{e(r["difficulty"])}{", " + e(first) if first else ""}</small></span><span class="bank-tags">{tags}</span>{badge(r["difficulty"])}'
                  f'<span class="row-actions">{lists.button_html("bank:" + r["slug"], r["title"])}{link("Solve again" if done else "Solve", "solve", r["slug"], "ghost" if done else "primary")}</span></li>')
    pages = -(-total // 15)
    pager = (f'<div class="bank-pager" data-page-now="{page}">{button("Previous", "page", page - 1, "secondary") if page else "<span></span>"}'
             f'<span>Page {page + 1} of {pages} · {total} problem{"s" if total != 1 else ""}</span>'
             f'{button("Next", "page", page + 1, "secondary") if page + 1 < pages else "<span></span>"}</div>')
    return f'<div class="page"><ul class="bank-list">{items}</ul>{pager}</div>', page


def lists_html(list_id: int = 0) -> str:
    every = lists.overview()
    current = next((l for l in every if l["id"] == list_id), None)
    refresh = '<button type="button" class="offscreen" tabindex="-1" data-bridge="problems_bridge" data-act="list_refresh" data-key=""></button>'
    if not current:
        cards = "".join(f'<button type="button" class="list-card" data-bridge="problems_bridge" data-act="list_open" data-key="{l["id"]}">'
                        f'<b>{e(l["name"])}</b><span>{l["count"]} problem{"s" if l["count"] != 1 else ""}</span></button>' for l in every)
        body = f'<div class="list-grid">{cards}</div>' if every else empty("No lists yet", "Name one above, then use Add to list on any problem.")
        return f'''<div class="page">{refresh}<div class="list-new"><input type="text" maxlength="60" placeholder="New list, e.g. Revise before Friday" aria-label="New list name">
          <button type="button" class="primary" data-bridge="problems_bridge" data-act="list_create" data-key="">Create list</button></div>{body}</div>'''
    found = lists.items(list_id)
    rows = ""
    for p in found:
        rows += (f'<li class="bank-row list-row{" done" if p["solved"] else ""}"><span class="bank-check" title="{"Solved" if p["solved"] else "Not solved yet"}"></span>'
                 f'<span class="bank-title">{e(p["title"])}</span>{badge(p["difficulty"])}<span class="row-actions">'
                 f'{button("Remove", "list_remove", p["ref"], "ghost")}{link("Solve again" if p["solved"] else "Solve", p["act"], p["key"])}</span></li>')
    done = sum(p["solved"] for p in found)
    body = f'<ul class="bank-list">{rows}</ul>' if found else empty("This list is empty", "Use Add to list on any problem in All problems, a pattern ladder, History or the interview page.")
    drop = f'<button type="button" class="danger" data-bridge="problems_bridge" data-act="list_delete" data-key="{list_id}" data-confirm="Click again to delete">Delete list</button>'
    return (f'<div class="page">{refresh}{button("All lists", "list_home", cls="quiet back")}<div class="page-head"><h2>{e(current["name"])}</h2>'
            f'<p>{done} of {len(found)} solved</p><div class="page-acts">{drop}</div></div>{body}</div>')


def mystery_slug(rng=random):
    solved = bank.solved()
    every = sorted({s["slug"] for l in bank.all_ladders() for s in l["steps"]})
    return rng.choice([s for s in every if s not in solved] or every) if every else ""


def bank_notice() -> str:
    """First run: the problem bank is downloaded and built in the background. Empty once it is there."""
    if bank.count():
        return ""
    state = bank.status["state"]
    if state == "idle":  # never started (a retry after a failure is the button, not a page visit)
        state = bank.ensure_async()
    message = bank.status["message"]
    if state == "failed":
        retry = "" if "BANK_AUTO_DOWNLOAD" in message else button("Try again", "bank_retry", cls="primary")
        return f'<div class="page"><div class="card bank-note"><div class="card-label">Problem bank</div><p>{e(message)}</p>{retry}</div></div>'
    return (f'<div class="page"><div class="card bank-note"><div class="card-label">Setting up the problem bank (first start only)</div>'
            f'<p><b>{e(message)}</b></p><p class="muted">About 100 MB. You can keep using the rest of the app meanwhile; this page fills in by itself.</p></div></div>')


VIEWS = ("Roadmap", "Patterns", "All problems", "Design", "Lists")  # routing.js has the short names used in the address


LEVELS = ["All", "Easy", "Medium", "Hard"]


def get_problems_ui() -> None:
    from ui.roadmap import html_page as roadmap_page  # imported here: the roadmap module uses this one

    with gr.Tab("Problems") as tab:
        gr.HTML('''<div class="page"><div class="page-head"><h1>Problems</h1><p>Learn a pattern, solve it, then solve it when it is disguised. Every problem comes with hidden test cases.</p></div></div>''')
        bridge = gr.Textbox(show_label=False, container=False, elem_id="problems_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="problems_bridge_go", elem_classes=["offscreen"])
        notice = gr.HTML(bank_notice(), elem_id="problems_notice")
        timer = gr.Timer(2, active=False)  # polls while the bank is being built

        opened = gr.State("")
        page = gr.State(0)
        opened_list = gr.State(0)
        sent = gr.State({})  # what each view last showed, so coming back does not send and redraw the same page
        view = gr.Radio(list(VIEWS), value="Roadmap", show_label=False, container=False, elem_classes=["segmented"], elem_id="problems_view")
        with gr.Column(elem_id="problems_roadmap") as road:
            road_body = gr.HTML()
        with gr.Column(elem_classes=["off"], elem_id="problems_ladders") as ladders:
            body = gr.HTML()
        with gr.Column(elem_classes=["off"], elem_id="problems_all") as browse:
            with gr.Row(equal_height=True, elem_id="problems_filters"):
                search = gr.Textbox(label="Search", placeholder="Title or problem number", max_lines=1)
                difficulty = gr.Dropdown(LEVELS, value="All", label="Difficulty")
                tag = gr.Dropdown(["All"] + bank.tags(), value="All", label="Topic")
            results = gr.HTML()
        with gr.Column(elem_classes=["off"], elem_id="problems_design") as designs:
            design_body = gr.HTML()
        with gr.Column(elem_classes=["off"], elem_id="problems_lists") as mine:
            mine_body = gr.HTML()
        parts = {"Roadmap": (road, road_body), "Patterns": (ladders, body), "All problems": (browse, results), "Design": (designs, design_body), "Lists": (mine, mine_body)}
        filters = [search, difficulty, tag]
        states = [view, opened, page, opened_list, sent, *filters]
        outputs = [*states[:5], notice, timer, tag, *(x for pair in parts.values() for x in pair)]

        def refresh(v, current, at, list_id, before, search_, level, topic, kept=""):
            """Show view `v`: only its own content is made, and only sent when it is not what the page already has.
            After a reload the page also sends the filters and the page number it showed (routing.js): `kept`."""
            f, restored = (search_, level, topic), {}
            try:
                m = json.loads(kept)
                f = str(m["search"])[:200], m["difficulty"] if m["difficulty"] in LEVELS else "All", m["tag"] if m["tag"] in bank.tags() else "All"
                at, before = int(m["page"]), {**before, "filters": f, "tags": True}
                restored = {search: f[0], difficulty: f[1], tag: gr.update(choices=["All"] + bank.tags(), value=f[2])}
            except (ValueError, KeyError, TypeError):
                pass
            v = v if v in parts else "Roadmap"
            note = bank_notice()
            if v == "All problems":
                content, at = results_html(*f, at)
            else:
                content = {"Roadmap": roadmap_page, "Patterns": lambda: ladder_html(current) if current else home_html(), "Design": design_html, "Lists": lambda: lists_html(list_id)}[v]()
            if note and v not in ("Design", "Lists"):
                content = f'<div class="page">{empty("No problems yet", "This fills in once the problem bank is ready. Design and Lists work without it.")}</div>'
            out = {view: v, opened: current, page: at, opened_list: list_id, notice: note, timer: gr.Timer(active=bool(note) and bank.status["state"] == "working"),
                   **{column: box(name == v) for name, (column, _) in parts.items()}}
            if not note and not before.get("tags"):
                out[tag] = gr.update(choices=["All"] + bank.tags())
            if before.get(v) != hash(content):
                out[parts[v][1]] = content
            return {**out, **restored, sent: {**before, v: hash(content), "tags": not note}}

        def act(message, v, current, at, list_id, before, *f):
            """A button inside one of the views (bridge.js)."""
            try:
                m = json.loads(message)
                action, key = m["act"], str(m.get("key", ""))
            except (ValueError, KeyError, TypeError):
                return {sent: before}
            try:
                if action == "home":
                    current = ""
                elif action == "ladder":  # also from the roadmap ("Read the full lesson")
                    v, current = "Patterns", key
                elif action == "page" and key.isdigit():
                    at = int(key)
                elif action == "list_home":
                    list_id = 0
                elif action == "list_open" and key.isdigit():
                    v, list_id = "Lists", int(key)
                elif action == "list_create":
                    list_id = lists.create(key)
                elif action == "list_delete" and key.isdigit():
                    lists.delete(int(key))
                    gr.Info("List deleted.", duration=4)
                    list_id = 0
                elif action == "list_remove" and list_id:
                    lists.put(list_id, key, False)
                elif action == "bank_retry":
                    bank.ensure_async()
            except ValueError as err:
                raise gr.Error(str(err), duration=None)
            return refresh(v, current, at, list_id, before, *f)

        def fresh(before, *f):
            if before.get("filters") == f:  # put back by refresh, which has already shown them
                return gr.skip(), gr.skip(), {**before, "filters": None}
            content, _ = results_html(*f, 0)
            return content, 0, {**before, "All problems": hash(content), "filters": None}

        go.click(act, inputs=[bridge, *states], outputs=outputs)
        view.input(refresh, inputs=states, outputs=outputs)
        # the address may name the view (#problems/lists): routing.js puts it in the first input
        tab.select(refresh, inputs=[*states, bridge], outputs=[*outputs, search, difficulty], js="(v, ...rest) => [window.problemsView(v), ...rest.slice(0, -1), window.problemsKept()]", trigger_mode="always_last").failure(fn=None, js="() => window.pageFailed()")
        timer.tick(refresh, inputs=states, outputs=outputs)
        for event in (search.change, difficulty.input, tag.input):
            event(fresh, inputs=[sent, *filters], outputs=[results, page, sent])
