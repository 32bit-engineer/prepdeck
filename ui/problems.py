"""Problems tab: pattern ladders, a mystery problem, and search over the whole problem bank."""

import datetime as dt
import html
import json
import random
from pathlib import Path
from urllib.parse import quote

import gradio as gr

from starlette.responses import RedirectResponse
from starlette.routing import Route

from resources import questions

from api import bank, db, design, lists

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
    """Opens a problem. A real link, so the browser's own right-click menu can open it in a new tab; a plain click is handled in the page (bridge.js)."""
    target = "mystery" if act == "mystery" else quote(str(key), safe="")
    return (f'<a class="{cls}" href="/problem/{target}" data-bridge="problems_bridge" data-act="{act}" data-key="{e(str(key))}" '
            f'data-guard="Leaves your running interview. Click again">{e(label)}</a>')


async def open_route(request):
    """/problem/<slug | stored id | mystery>: the same page as clicking Solve, for a new tab or a bookmark."""
    key = request.path_params["key"]
    try:
        if key.split(":")[0] in design.KINDS:  # "lld:Parking Lot": a written design question
            pid = design.open_problem(*key.split(":", 1))
        else:
            pid = int(key) if key.isdigit() else bank.open_problem(mystery_slug() if key == "mystery" else key)
        if not db.get_problem(pid):
            raise ValueError
    except ValueError:
        return RedirectResponse("/#problems")
    back = request.query_params.get("back")
    return RedirectResponse(f"/?retry={pid}" + (f"&back={quote(back, safe='')}" if back else "") + "#interview")


routes = [Route("/problem/{key}", open_route)]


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
    return f'''<div class="page"><div class="mystery"><div><div class="eyebrow">Mystery problem</div><h3>Can you tell which pattern it needs?</h3>
      <p>A random unsolved problem from the ladders. In a real interview nobody tells you it's sliding window.</p></div>{link("Give me one", "mystery")}</div>
      <div class="ladder-head"><h3 class="section">Pattern ladders</h3><span>{solved} problem{"s" if solved != 1 else ""} solved · {done} of {len(ladders)} ladders complete</span></div>
      <div class="ladder-grid">{"".join(cards)}</div></div>'''


XP = '<u class="xp">+40 XP</u>'


def guide_html(name: str) -> str:
    """What the pattern is, how to spot it in a question, and a few worked examples."""
    g = GUIDE.get(name)
    if not g:
        return ""
    signs = "".join(f"<li>{e(t)}</li>" for t in g["signs"])
    examples = "".join(f'<li><b>{e(x["title"])}</b><span>{e(x["why"])}</span></li>' for x in g["examples"])
    return (f'<div class="guide"><div class="guide-what"><div class="eyebrow">What is {e(name)}?</div><p>{e(g["what"])}</p></div>'
            f'<div class="guide-spot"><div class="eyebrow">How to recognize it</div><ul>{signs}</ul>'
            f'<p class="remember"><b>To remember</b>{e(g["remember"])}</p></div>'
            f'<div class="guide-examples"><div class="eyebrow">Examples</div><ul>{examples}</ul></div></div>')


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
            note, action = "Solve step 2 again from an empty editor, without looking at your old code.", link("Solve", "solve", r["slug"])
        rows += (f'<li class="step{" done" if r["solved"] else ""}"><span class="step-n">{len(l["steps"]) + 1}</span>'
                 f'<div class="step-main"><div class="eyebrow">Revisit</div><div class="step-title">A week later</div><p>{note}</p></div>{action}</li>')
    quiz = f'<a class="ghost-link" href="#quiz" data-bridge="quiz_bridge" data-act="start" data-key="{e("pq:" + name)}" data-go="quiz" data-first="1">Quiz me on {e(name.split(" (")[0])}</a>'
    return f'''<div class="page ladder"><div class="ladder-nav">{button("All ladders", "home", cls="ghost back")}{quiz}</div>
      <div class="page-head"><h1>{e(l["name"])}</h1><p>{e(l["spot"])}</p></div>
      <div class="ladder-cols"><ol class="steps">{rows}</ol>
        <aside class="ladder-side"><div class="concept"><div><div class="eyebrow">The idea</div><p>{e(l["idea"])}</p></div><div class="trap"><div class="eyebrow">Where people slip</div><p>{e(l["trap"])}</p></div></div>
        {guide_html(l["name"])}</aside></div></div>'''


def design_html() -> str:
    """LLD and HLD questions to practise: no tests to pass, so a design counts as done after a review that scores 4 of 5 or better."""
    finished = design.done()
    sections = ""
    for kind, name in design.KINDS.items():
        rows = ""
        for topic in questions.topics(kind):
            key = f"{kind}:{topic}"
            ok = key in finished
            rows += (f'<li class="bank-row design{" done" if ok else ""}"><span class="bank-check" title="{"Done" if ok else "Not done yet"}"></span>'
                     f'<span class="bank-title">{e(topic)}</span><span class="row-actions">{link("Practise again" if ok else "Practise", "design", key, "ghost" if ok else "primary")}</span></li>')
        count = sum(f"{kind}:{t}" in finished for t in questions.topics(kind))
        sections += f'<div class="ladder-head"><h3 class="section">{name}</h3><span>{count} of {len(questions.topics(kind))} done</span></div><ul class="bank-list">{rows}</ul>'
    return (f'<div class="page"><p class="muted">Each question opens as practice with a coach. Ask for feedback when you are ready: a review that scores {design.BAR} of 5 or better marks it done. '
            f'The review needs your own AI key; without one you can still work through the questions.</p>{sections}</div>')


def results_html(text: str, difficulty: str, tag: str, page: int):
    rows, total, page = bank.search(text, difficulty, tag, page)
    if not total:
        return '<div class="page"><p class="empty">No problems match.</p></div>', 0
    solved = bank.solved()
    items = ""
    for r in rows:
        tags = "".join(f'<span class="chip">{e(t)}</span>' for t in json.loads(r["tags"])[:3])
        done = r["slug"] in solved
        items += (f'<li class="bank-row{" done" if done else ""}"><span class="bank-check" title="{"Solved" if done else "Not solved yet"}"></span>'
                  f'<span class="bank-num">{r["num"]}</span><span class="bank-title">{e(r["title"])}{"" if done else XP}</span><span class="bank-tags">{tags}</span>{badge(r["difficulty"])}'
                  f'<span class="row-actions">{lists.button_html("bank:" + r["slug"], r["title"])}{link("Solve", "solve", r["slug"])}</span></li>')
    pages = -(-total // 15)
    pager = (f'<div class="bank-pager">{button("Previous", "page", page - 1, "ghost") if page else "<span></span>"}'
             f'<span>Page {page + 1} of {pages} · {total} problem{"s" if total != 1 else ""}</span>'
             f'{button("Next", "page", page + 1, "ghost") if page + 1 < pages else "<span></span>"}</div>')
    return f'<div class="page"><ul class="bank-list">{items}</ul>{pager}</div>', page


def lists_html(list_id: int = 0) -> str:
    every = lists.overview()
    current = next((l for l in every if l["id"] == list_id), None)
    refresh = '<button type="button" class="offscreen" tabindex="-1" data-bridge="problems_bridge" data-act="list_refresh" data-key=""></button>'
    if not current:
        cards = "".join(f'<button type="button" class="list-card" data-bridge="problems_bridge" data-act="list_open" data-key="{l["id"]}">'
                        f'<b>{e(l["name"])}</b><span>{l["count"]} problem{"s" if l["count"] != 1 else ""}</span></button>' for l in every)
        body = f'<div class="list-grid">{cards}</div>' if every else '<p class="empty">No lists yet. Create one above, then use <b>Add to list</b> on any problem.</p>'
        return f'''<div class="page">{refresh}<div class="list-new"><input type="text" maxlength="60" placeholder="New list, e.g. Revise before Friday" aria-label="New list name">
          <button type="button" class="primary" data-bridge="problems_bridge" data-act="list_create" data-key="">Create list</button></div>{body}</div>'''
    found = lists.items(list_id)
    rows = ""
    for p in found:
        rows += (f'<li class="bank-row list-row{" done" if p["solved"] else ""}"><span class="bank-check" title="{"Solved" if p["solved"] else "Not solved yet"}"></span>'
                 f'<span class="bank-title">{e(p["title"])}</span>{badge(p["difficulty"])}<span class="row-actions">'
                 f'{button("Remove", "list_remove", p["ref"], "ghost")}{link("Solve again" if p["solved"] else "Solve", p["act"], p["key"])}</span></li>')
    done = sum(p["solved"] for p in found)
    body = f'<ul class="bank-list">{rows}</ul>' if found else '<p class="empty">This list is empty. Use <b>Add to list</b> on any problem in All problems, a pattern ladder, History or the interview page.</p>'
    drop = f'<button type="button" class="danger" data-bridge="problems_bridge" data-act="list_delete" data-key="{list_id}" data-confirm="Click again to delete the list">Delete list</button>'
    return (f'<div class="page">{refresh}<div class="list-head">{button("All lists", "list_home", cls="ghost")}<div><h3>{e(current["name"])}</h3>'
            f'<span>{done} of {len(found)} solved</span></div>{drop}</div>{body}</div>')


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


def get_problems_ui() -> None:
    from ui.roadmap import html_page as roadmap_page  # imported here: the roadmap module uses this one

    with gr.Tab("Problems") as tab:
        gr.HTML('''<div class="page"><div class="page-head"><h1>Problems</h1><p>Learn a pattern, solve it, then solve it when it is disguised. Every problem comes with hidden test cases, and none of them costs tokens to generate.</p></div></div>''')
        bridge = gr.Textbox(show_label=False, container=False, elem_id="problems_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="problems_bridge_go", elem_classes=["offscreen"])
        url = gr.Textbox(show_label=False, container=False, elem_classes=["offscreen"])
        notice = gr.HTML(bank_notice())
        timer = gr.Timer(2, active=False)  # polls while the bank is being built

        def retry(message):
            try:
                m = json.loads(message)
                key = str(m["key"]) if m.get("act") == "retry" else ""
            except (ValueError, KeyError, TypeError, AttributeError):
                return ""
            return f"/?retry={key}#interview" if key.isdigit() else ""

        go.click(retry, inputs=[bridge], outputs=[url]).then(fn=None, inputs=[url], js="(u) => { if (u) window.openPractice(u); }")
        opened = gr.State("")
        page = gr.State(0)
        opened_list = gr.State(0)
        view = gr.Radio(["Roadmap", "Pattern ladders", "All problems", "LLD & HLD", "My lists"], value="Roadmap", show_label=False, container=False, elem_classes=["segmented"], elem_id="problems_view")
        with gr.Column(elem_id="problems_roadmap") as road:
            road_body = gr.HTML(roadmap_page)
        with gr.Column(visible=False, elem_id="problems_ladders") as ladders:
            body = gr.HTML()
        with gr.Column(visible=False, elem_id="problems_all") as browse:
            with gr.Row(equal_height=True, elem_id="problems_filters"):
                search = gr.Textbox(label="Search", placeholder="Title or problem number", max_lines=1)
                difficulty = gr.Dropdown(["All", "Easy", "Medium", "Hard"], value="All", label="Difficulty")
                tag = gr.Dropdown(["All"] + bank.tags(), value="All", label="Topic")
            results = gr.HTML()
        with gr.Column(visible=False, elem_id="problems_design") as designs:
            design_body = gr.HTML()
        with gr.Column(visible=False, elem_id="problems_lists") as mine:
            mine_body = gr.HTML()
        link = gr.Textbox(show_label=False, container=False, elem_classes=["offscreen"])
        filters = [search, difficulty, tag]

        def list_act(message, current):
            try:
                m = json.loads(message)
                action, key = m["act"], str(m.get("key", ""))
            except (ValueError, KeyError, TypeError):
                return gr.update(), current
            if not action.startswith("list_"):
                return gr.update(), current
            try:
                if action == "list_home":
                    current = 0
                elif action == "list_open" and key.isdigit():
                    current = int(key)
                elif action == "list_create":
                    current = lists.create(key)
                elif action == "list_delete" and key.isdigit():
                    lists.delete(int(key))
                    current = 0
                elif action == "list_remove" and current:
                    lists.put(current, key, False)
            except ValueError as err:
                raise gr.Error(str(err))
            return lists_html(current), current

        go.click(list_act, inputs=[bridge, opened_list], outputs=[mine_body, opened_list])

        def act(message, current, at, text, level, topic):
            keep = [gr.update(), current, gr.update(), at, ""]
            try:
                m = json.loads(message)
                action, key = m["act"], str(m.get("key", ""))
            except (ValueError, KeyError, TypeError):
                return keep
            if action == "home":
                return [home_html(), "", gr.update(), at, ""]
            if action == "ladder":
                return [ladder_html(key), key, gr.update(), at, ""]
            if action == "page" and key.isdigit():
                found, at = results_html(text, level, topic, int(key))
                return [gr.update(), current, found, at, ""]
            if action == "design":
                try:
                    pid = design.open_problem(*key.split(":", 1))
                except (ValueError, TypeError) as err:
                    raise gr.Error(str(err))
                return [gr.update(), current, gr.update(), at, f"/?retry={pid}#interview"]
            if action in ("solve", "mystery"):
                try:
                    pid = bank.open_problem(mystery_slug() if action == "mystery" else key)
                except ValueError as err:
                    raise gr.Error(str(err))
                return [gr.update(), current, gr.update(), at, f"/?retry={pid}#interview"]
            return keep

        go.click(act, inputs=[bridge, opened, page] + filters, outputs=[body, opened, results, page, link]).then(
            fn=None, inputs=[link], js="(u) => { if (u) window.openPractice(u); }"
        )

        def refresh(current, at, *f):
            note = bank_notice()
            busy = bank.status["state"] == "working" and bool(note)
            if not bank.count():
                return note, gr.Timer(active=busy), "", "", 0, gr.update(), ""
            found, at = results_html(*f[:3], at)
            return note, gr.Timer(active=False), ladder_html(current) if current else home_html(), found, at, gr.update(choices=["All"] + bank.tags()), roadmap_page()

        def bank_act(message):
            try:
                if json.loads(message)["act"] == "bank_retry":
                    bank.ensure_async()
                    return bank_notice(), gr.Timer(active=True)
            except (ValueError, KeyError, TypeError):
                pass
            return gr.update(), gr.update()

        go.click(bank_act, inputs=[bridge], outputs=[notice, timer])

        def fresh(*f):
            return results_html(*f, 0)

        search.change(fresh, inputs=filters, outputs=[results, page])
        difficulty.input(fresh, inputs=filters, outputs=[results, page])
        tag.input(fresh, inputs=filters, outputs=[results, page])
        def switch(v, current):
            return (gr.update(visible=v == "Roadmap"), gr.update(visible=v == "Pattern ladders"), gr.update(visible=v == "All problems"),
                    gr.update(visible=v == "LLD & HLD"), design_html() if v == "LLD & HLD" else gr.update(), gr.update(visible=v == "My lists"), lists_html(current))

        def open_ladder(message):
            """'Read the full lesson' on the roadmap (or a remembered ladder after a reload) shows the ladder pages."""
            try:
                if json.loads(message)["act"] != "ladder":
                    return [gr.update()] * 5
            except (ValueError, KeyError, TypeError):
                return [gr.update()] * 5
            return ["Pattern ladders", gr.update(visible=False), gr.update(visible=True), gr.update(visible=False), gr.update(visible=False)]

        go.click(open_ladder, inputs=[bridge], outputs=[view, road, ladders, browse, mine])
        view.input(switch, inputs=[view, opened_list], outputs=[road, ladders, browse, designs, design_body, mine, mine_body])
        tab.select(lists_html, inputs=[opened_list], outputs=[mine_body])
        shown = [notice, timer, body, results, page, tag, road_body]
        tab.select(refresh, inputs=[opened, page] + filters, outputs=shown)
        timer.tick(refresh, inputs=[opened, page] + filters, outputs=shown)
