"""Plan tab: a study plan towards a goal, today's tasks, and daily activity."""

import datetime as dt
import html
import json

import gradio as gr

from api import bank, models, plan, sprints
from ui.problems import link
from utils.errors import APIError
from utils.ui import FAILED, box, empty, five

e = html.escape


def nice(day: str) -> str:
    d = dt.date.fromisoformat(day)
    return f"{d:%a} {d.day} {d:%b}"


def button(label: str, bridge: str, act: str, key, go: str = "", cls: str = "", confirm: str = "") -> str:
    extra = (f' data-go="{go}"' if go else "") + (f' data-confirm="{e(confirm)}"' if confirm else "")
    return f'<button type="button" class="{cls}" data-bridge="{bridge}" data-act="{act}" data-key="{e(str(key))}"{extra}>{e(label)}</button>'


def tasks_word(n: int) -> str:
    return f"{n} task{'s' if n != 1 else ''}"


def task_html(t, first: bool = False, today: str = "") -> str:
    """One line: tick, title, kind and minutes, then what to do. `first` gives it the page's one main button."""
    d = t["data"]
    kind = {"practice": "Practice", "read": "Read", "quiz": "Quiz"}[t["kind"]]
    by_hand = t["ref"] == "manual"  # what the app ticked for work it saw cannot be taken back

    def tick(cls, says):
        return (f'<button type="button" class="check {cls}" title="{says}. Click to take it back" aria-label="Take back: {e(t["title"])}" data-bridge="plan_bridge" data-act="undo" data-key="{t["id"]}"></button>'
                if by_hand else f'<span class="check {cls}" title="{says}"></span>')

    note, right = "", ""
    if t["status"] == "todo":
        points = {"read": 25, "quiz": 100}.get(t["kind"]) or (40 if d["type"] == "coding" else 100)
        note = f'<small>{"up to " if t["kind"] == "quiz" else ""}+{points} XP</small>'
        check = f'<button type="button" class="check" title="Mark as done" aria-label="Mark as done: {e(t["title"])}" data-bridge="plan_bridge" data-act="done" data-key="{t["id"]}"></button>'
        cls = "primary" if first else "secondary"
        if t["kind"] == "practice" and d.get("slug"):
            open_ = link("Start", "solve", d["slug"], cls)
        elif t["kind"] == "practice":
            open_ = button("Start", "pick_bridge", "pick", json.dumps([d["type"], d["difficulty"], d["topic"]]), "#interview", cls)
        elif t["kind"] == "read":
            open_ = button("Read", "learn_bridge", "open", d["key"], "#learn", cls)
        else:
            open_ = button("Take quiz", "quiz_bridge", "start", d["category"], "#quiz", cls)
        stuck = button("I'm stuck", "plan_bridge", "struggled", t["id"], cls="ghost stuck")
        right = f'<div class="task-actions">{stuck}{open_}</div>'
    else:
        check = tick("on", "Done") if t["status"] == "done" else tick("again", "Needs revision")
        note = ('<small class="again">Needs revision</small>' if t["status"] == "struggled" else "") + (f'<small>{nice(t["done_day"])}</small>' if t["done_day"] not in ("", today) else "")
    if t["kind"] == "practice" and d.get("slug"):
        title = link(t["title"], "solve", d["slug"], cls="task-link")  # a problem's name opens it in the coding canvas
    elif t["kind"] == "practice" and d["type"] == "coding":  # not tied to one problem yet: the next unsolved one for this pattern is picked when you click
        title = f'<a class="task-link" href="#plan" data-bridge="plan_bridge" data-act="open" data-key="{t["id"]}" data-guard="Leaves your running interview. Click again">{e(t["title"])}</a>'
    else:
        title = e(t["title"])
    return f'<li class="task {t["status"]}">{check}<div class="task-main"><span>{title}</span><small>{kind}, {t["minutes"]} min</small>{note}</div>{right}</li>'


def tasks_html(tasks, first: bool = False, today: str = "") -> str:
    return '<ul class="task-list">' + "".join(task_html(t, first and n == 0, today) for n, t in enumerate(tasks)) + "</ul>"


def route_html(p, every) -> str:
    """The plan from start to finish: one bar per phase, as wide as its share of the tasks and filled as far as it is done."""
    outline = json.loads(p["outline"]) if p.get("outline") else None
    finished = sum(t["status"] != "todo" for t in every)
    phases = [(x["title"], x["goal"], [t for t in every if t["data"].get("phase") == n]) for n, x in enumerate(outline["phases"])] if outline else [("The whole plan", "", every)]
    parts = ""
    for title, goal, mine in phases:
        done = sum(t["status"] != "todo" for t in mine)
        pct = 100 * done // len(mine) if mine else 0
        parts += (f'<li style="flex-grow:{max(1, len(mine))}"><div class="track"><i style="width:{pct}%"></i></div>'
                  f'<div class="route-name"><b>{e(title)}</b><span>{done} of {len(mine)}</span></div><p>{e(goal)}</p></li>')
    return (f'<section class="card route" aria-label="Your progress through the plan"><ol>{parts}</ol>'
            f'<div class="route-total"><b>{100 * finished // len(every) if every else 0}%</b><span>{finished} of {len(every)} tasks</span></div></section>')


def week_html(p, every, today: dt.date) -> str:
    """Monday to Sunday: how much was planned for each day, and how much of it is finished."""
    monday = today - dt.timedelta(today.weekday())
    days = []
    for n in range(7):
        d = monday + dt.timedelta(n)
        mine = [t for t in every if (t["done_day"] or t["day"]) == d.isoformat()]
        days.append((d, sum(t["minutes"] for t in mine), sum(t["minutes"] for t in mine if t["status"] != "todo")))
    top = max([p["minutes"], *(planned for _, planned, _ in days)])
    bars = "".join(f'<li{" class=now" if d == today else ""} title="{nice(d.isoformat())}: {done} of {planned} min"><span><i style="--h:{100 * planned // top}%;--f:{100 * done // planned if planned else 0}%"></i></span><small>{d:%a}</small></li>'
                   for d, planned, done in days)
    streak = plan.streak(plan.daily(), today)
    total, done = sum(x[1] for x in days), sum(x[2] for x in days)
    return (f'<section class="card"><div class="card-top"><h2>This week</h2><span class="muted small">{streak} day streak</span></div>'
            f'<ul class="week">{bars}</ul><p class="muted small">{done} of {total} min finished</p></section>')


def revision_html(limit: int = 5) -> str:
    """Solved problems that are due another go, and unsolved ones like those solved last. At most `limit` of each."""
    def rows(items):
        return '<ul class="rows">' + "".join(f'<li><div><b>{e(title)}</b><small>{e(note)}</small></div>{action}</li>' for title, note, action in items) + "</ul>"

    out = ""
    due = plan.due_for_revision(limit=limit)
    if due:
        out += f'<section class="card"><div class="card-top"><h2>Due for revision</h2></div>{rows((d["title"], "Last solved %d days ago" % d["days"], link("Solve again", "retry", d["id"], "quiet")) for d in due)}</section>'
    for group in bank.similar(limit=1, each=limit):
        out += (f'<section class="card"><div class="card-top"><h2>More {e(group["pattern"])}</h2></div><p class="muted small">Because you solved {e(group["because"])}</p>'
                f'{rows((s["title"], s["difficulty"], link("Solve", "solve", s["slug"], "quiet")) for s in group["problems"][:limit])}</section>')
    return f'<div class="plan-again">{out}</div>' if out else ""


def days_label(weekdays) -> str:
    """Mon to Sat, or each day when they are not in a row."""
    names, days = plan.WEEKDAYS, sorted(weekdays)
    return f"{names[days[0]]} to {names[days[-1]]}" if len(days) > 2 and days[-1] - days[0] == len(days) - 1 else ", ".join(names[i] for i in days)


def adjust_html(p) -> str:
    def choice(kind, name, value, label, checked, cls=""):
        return f'<label class="pf-choice {cls}"><input type="{kind}" name="{name}" value="{e(str(value))}"{" checked" if checked else ""}><span>{e(label)}</span></label>'

    options = sorted(set(MINUTE_CHOICES + [p["minutes"]]))
    minutes = "".join(choice("radio", "new-minutes", m, minutes_label(m), m == p["minutes"]) for m in options)
    week = "".join(choice("checkbox", "weekday", d, d, i in p["weekdays"], "pf-day") for i, d in enumerate(plan.WEEKDAYS))
    return f'''<section class="card adjust" id="plan_adjust" aria-label="Adjust this plan" hidden><div class="plan-adjust" data-plan="{p["id"]}">
      <div class="adjust-col"><label class="pf-label">Plan name<input class="pf-text" type="text" name="name" maxlength="80" value="{e(p["goal"])}"></label>
        <div class="pf-label">Time on a study day</div><div class="pf-chips">{minutes}</div>
        <div class="pf-label">Study days</div><div class="pf-week">{week}</div>
        <div><button type="button" class="secondary pa-save" data-bridge="plan_bridge" data-act="update" data-key="">Save changes</button></div></div>
      <div class="adjust-col"><label class="pf-label">Or tell the AI what to change<textarea class="pf-text" name="change" maxlength="1500" placeholder="My interview moved to next month. Skip low-level design, and give me more graphs and dynamic programming."></textarea></label>
        <div><button type="button" class="secondary pa-ai" data-bridge="plan_bridge" data-act="adjust" data-key="">Rewrite the rest of my plan</button></div>
        <p class="pf-hint">Tasks you have finished stay as they are.</p></div></div></section>'''


def rating_html(r) -> str:
    return f'<span class="rating" role="img" aria-label="{r["stars"]:g} out of 5">{five(r["stars"])}<b>{r["stars"]:g}</b></span>'


def review_ask(n: int, s, perf, saved) -> str:
    """The button that asks the two reviewers, or says why it is not there. Nothing once their review is up to date."""
    if not perf["finished"]:
        return '<p class="muted small">Finish a task and you can ask the Product Owner and the Engineering Lead to review this sprint.</p>'
    if not saved:
        label = "Get the sprint review" if sprints.state(s, dt.date.today()) == "done" else "Review my progress so far"
        return (f'<div class="sprint-ask">{button(label, "plan_bridge", "review", n, cls="secondary")}'
                '<p class="muted small">An AI Product Owner and an AI Engineering Lead read what you did and rate the sprint. It takes about half a minute.</p></div>')
    if saved["finished"] != perf["finished"]:
        return f'<div class="sprint-ask">{button("Update the review", "plan_bridge", "review", n, cls="secondary")}<p class="muted small">You have done more since this review.</p></div>'
    return ""


def review_html(saved) -> str:
    """What the two reviewers wrote."""
    cols = ""
    for key, (name, _) in sprints.REVIEWERS.items():
        r = saved["reviews"][key]
        block = "".join(
            f'<h5>{title}</h5><ul>{"".join(f"<li>{e(x)}</li>" for x in r[field])}</ul>'
            for title, field in (("What went well", "went_well"), ("What went wrong", "went_wrong"), ("How to improve", "improve")) if r[field])
        cols += f'<div class="reviewer"><div class="reviewer-head"><b>{e(name)}</b><span>{r["score"]:g} out of 5</span></div><p class="reviewer-say">{e(r["summary"])}</p>{block}</div>'
    return f'<div class="reviews">{cols}</div>'


def now_html(s, saved) -> str:
    """The sprint being worked on, in the side column: its dates, counts, rating and the way to a review."""
    perf = sprints.performance(s)
    r = sprints.rating(perf, saved["reviews"] if saved else None)
    facts = [("Tasks", f'{perf["finished"]} of {perf["tasks"]}'), ("Problems solved", f'{perf["solved"]} of {perf["problems"]}'), ("Need revision", perf["struggled"])]
    if saved:
        facts += [(sprints.REVIEWERS[k][0], f'{saved["reviews"][k]["score"]:g} out of 5') for k in sprints.REVIEWERS]
    rated = f'<div class="sprint-rate">{rating_html(r)}<span class="muted small">{e(r["label"])}{"" if r["reviewed"] else ", from your problems only"}</span></div>' if perf["finished"] else ""
    return (f'<section class="card sprint-now"><div class="card-top"><h2>Sprint {s["n"]}</h2><span class="muted small">Current sprint</span></div><p class="muted small">{nice(s["start"])} to {nice(s["end"])}</p>'
            f'<dl>{"".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)}</dl>{rated}{review_ask(s["n"], s, perf, saved)}</section>')


def sprint_html(s, saved, today: dt.date) -> str:
    """A finished or a coming sprint: one row of the list, which opens on its tasks and review."""
    perf = sprints.performance(s)
    r = sprints.rating(perf, saved["reviews"] if saved else None)
    said = f'{rating_html(r)}<span>{e(r["label"])}{", reviewed" if r["reviewed"] else ""}</span>' if perf["finished"] and s["start"] <= today.isoformat() else f'<span>{s["minutes"]} min planned</span>'
    counts = f'{perf["solved"]} of {perf["problems"]} problems solved' + (f', {perf["struggled"]} need{"s" if perf["struggled"] == 1 else ""} revision' if perf["struggled"] else "") + f', {s["minutes"]} min'
    return (f'<details class="sprint"><summary><b>Sprint {s["n"]}</b><span>{nice(s["start"])} to {nice(s["end"])}</span><span>{perf["finished"]} of {perf["tasks"]}</span><span class="sprint-said">{said}</span></summary>'
            f'<div class="sprint-body"><p class="muted small">{counts}</p>{tasks_html(s["tasks"])}'
            f'{review_ask(s["n"], s, perf, saved) if perf["finished"] or sprints.state(s, today) != "open" else ""}{review_html(saved) if saved else ""}</div></details>')


def import_html() -> str:
    """Make an Excel sheet the plan (see api/sheet.py). The file is sent by ui/assets/bridge.js."""
    return '<label class="plan-import">Import from Excel<input type="file" accept=".xlsx" data-plan-import></label>'


def today_html(every, now, today: dt.date) -> str:
    """What to do now: today's open tasks and the ones finished today, then the rest of the sprint by day, then what was finished in it before today."""
    iso, tomorrow = today.isoformat(), (today + dt.timedelta(1)).isoformat()
    todo = [t for t in every if t["status"] == "todo"]
    if not todo:
        return f'<section class="card">{empty("You finished every task in this plan", "Adjust it to add more, or import a new one.")}</section>'
    due, done = [t for t in todo if t["day"] <= iso], [t for t in every if t["status"] != "todo" and t["done_day"] == iso]
    later = [t for t in now["tasks"] if t["status"] == "todo" and t["day"] > iso]
    if due:
        out = f'<div class="card-top"><h2>Today</h2><span class="muted small">{len(due)} left, {sum(t["minutes"] for t in due)} min</span></div>{tasks_html(due + done, True, iso)}'
    else:
        day = min(t["day"] for t in todo)
        up, later = [t for t in todo if t["day"] == day], [t for t in later if t["day"] != day]
        out = (f'<div class="card-top"><h2>Today</h2><span class="muted small">{"All done" if done else "Nothing planned"}</span></div>{tasks_html(done, today=iso) if done else ""}'
               f'<h3>Next up, {"tomorrow" if day == tomorrow else nice(day)}</h3>{tasks_html(up, True)}')
    for day in sorted({t["day"] for t in later}):
        out += f'<h3>{"Tomorrow" if day == tomorrow else nice(day)}</h3>{tasks_html([t for t in later if t["day"] == day])}'
    before = [t for t in now["tasks"] if t["status"] != "todo" and t["done_day"] != iso]
    if before:
        out += f'<details class="finished"><summary>{len(before)} finished earlier in this sprint</summary>{tasks_html(before)}</details>'
    return f'<section class="card today">{out}</section>'


def plan_html(today: dt.date, moved: int = 0) -> str:
    p = plan.current()
    if not p:
        return f'<div class="page"><div class="page-head"><h1>Plan</h1><p>Weekly sprints with a review after each one.</p><div class="page-acts">{import_html()}</div></div></div>'
    every = plan.tasks()
    end = max([t["day"] for t in every], default=p["target"])
    late = (dt.date.fromisoformat(end) - dt.date.fromisoformat(p["target"])).days
    status = f'<span class="badge amber">{late} day{"s" if late != 1 else ""} past your target</span>' if late > 0 else '<span class="badge green">On track</span>'
    role = json.loads(p["brief"]).get("role") if p.get("brief") else ""
    finish = dt.date.fromisoformat(end)
    line = ([e(role)] if role and role != p["goal"] else []) + [f'{minutes_label(p["minutes"])} a day, {days_label(p["weekdays"])}', f"finishes {finish.day} {finish:%b %Y}"]
    menu = (f'<details class="plan-more"><summary>More</summary><div class="plan-menu"><a href="/plan/export.xlsx" download>Export to Excel</a>{import_html()}<small>An import replaces this plan.</small>'
            f'{button("Delete this plan", "plan_bridge", "delete", p["id"], cls="danger", confirm="Click again to delete the plan")}</div></details>')
    out = [f'<div class="page-head"><h1>{e(p["goal"])}</h1><p class="plan-line">{status}<span>{", ".join(line)}</span></p>'
           f'<div class="page-acts"><button type="button" class="secondary" data-toggle="plan_adjust" aria-controls="plan_adjust" aria-expanded="false">Adjust</button>{menu}</div></div>']
    if moved:
        out.append(f'<p class="plan-note">{tasks_word(moved)} {"were" if moved != 1 else "was"} left from earlier days. I moved {"them" if moved != 1 else "it"} to today and shifted the rest of the plan.</p>')
    out += [adjust_html(p), route_html(p, every)]
    made, saved = sprints.build(p, every), sprints.reviews()
    now = next((x for x in made if sprints.state(x, today) != "done"), None)
    mine = saved.get(now["n"]) if now else None
    wrote = f'<section class="card"><div class="card-top"><h2>Sprint {now["n"]} review</h2></div>{review_html(mine)}</section>' if mine else ""
    out.append(f'<div class="plan-cols"><div class="plan-main">{today_html(every, now, today)}{wrote}</div>'
               f'<div class="plan-side">{week_html(p, every, today)}{now_html(now, mine) if now else ""}{revision_html()}</div></div>')
    rest = [x for x in made if not now or x["n"] < now["n"]] + [x for x in made if now and x["n"] > now["n"]][:8]
    if rest:
        more = len(made) - len(rest) - bool(now)
        about = json.loads(p["outline"]).get("summary") if p.get("outline") else ""
        out.append(f'<section class="sprint-list"><h2 class="section">{"Other sprints" if now else "Sprints"}</h2>{f"<p>{e(about)}</p>" if about else ""}<div class="sprints">{"".join(sprint_html(x, saved.get(x["n"]), today) for x in rest)}</div>'
                   + (f'<p>And {more} more sprint{"s" if more != 1 else ""} after these.</p>' if more else "") + "</section>")
    return f'<div class="page plan-page">{"".join(out)}</div>'


def today_parts():
    """(label, message, button text) for the dashboard: where today's plan stands."""
    today = dt.date.today()
    p = plan.current()
    if not p:
        return "Study plan", "Set a goal and get a day-by-day plan for it.", "Create a plan"
    plan.sync(today)
    left = sum(t["status"] == "todo" and t["day"] <= today.isoformat() for t in plan.tasks())
    streak = plan.streak(plan.daily(), today)
    text = f'{left} task{"s" if left != 1 else ""} left today' if left else "Nothing left for today"
    keep = f"{streak} day streak." if streak else "Finish one task today to start a streak."
    return e(p["goal"]), f"<b>{text}.</b> {keep}", "Open plan"


def today_card() -> str:
    label, text, cta = today_parts()
    return f'<div class="card today-card"><div><div class="card-label">{label}</div><p>{text}</p></div><a class="cta" href="#plan">{cta}</a></div>'


MINUTE_CHOICES = [30, 60, 90, 120, 180]
ROLES = ["SDE 1", "SDE 2", "SDE 3", "Backend engineer", "Full-stack engineer", "Staff engineer"]
EXPERIENCE = ["Student", "Under 2 years", "2 to 5 years", "5+ years"]
LEVEL_LABELS = {"new": "New to it", "some": "Some practice", "comfortable": "Comfortable", "skip": "Skip"}


def minutes_label(m: int) -> str:
    return f"{m // 60} hours" if m >= 120 and m % 60 == 0 else f"{m} min"


def form_html() -> str:
    def choice(kind, name, value, inner, checked, cls=""):
        return f'<label class="pf-choice {cls}"><input type="{kind}" name="{name}" value="{e(str(value))}"{" checked" if checked else ""}><span>{inner}</span></label>'

    def step(title, body):
        return f'<fieldset class="pf-step"><legend>{title}</legend>{body}</fieldset>'

    roles = "".join(f'<button type="button" class="pf-fill" data-fill="{e(r)}">{e(r)}</button>' for r in ROLES)
    experience = "".join(choice("radio", "experience", x, e(x), False) for x in EXPERIENCE)
    levels = "".join(
        f'<div class="pf-level"><b>{e(label)}</b><div class="pf-chips">' + "".join(choice("radio", f"level-{k}", v, e(t), False) for v, t in LEVEL_LABELS.items()) + "</div></div>"
        for k, label in plan.AREAS.items()
    )
    length = "".join(choice("radio", "length", v, e(k), k == "3 months") for k, v in plan.DURATIONS.items()) + choice("radio", "length", "custom", "Custom", False)
    minutes = "".join(choice("radio", "minutes", m, minutes_label(m), m == 90) for m in MINUTE_CHOICES)
    week = "".join(choice("checkbox", "weekday", d, d, i < 6, "pf-day") for i, d in enumerate(plan.WEEKDAYS))

    notes = '<textarea class="pf-text" name="notes" maxlength="1500" aria-label="Anything the plan should know" placeholder="Weak spots, what went wrong in past interviews, topics you love or dread, a fixed interview date. The more you say, the better the plan."></textarea>'
    return f'''<div class="plan-form"><div class="pf-main">
      {step("Name and role", f"""
        <div class="pf-two"><label class="pf-label">Plan name<input class="pf-text" type="text" name="name" maxlength="80" placeholder="Road to SDE 2"></label>
        <label class="pf-label">Role you are preparing for<input class="pf-text" type="text" name="role" maxlength="120" placeholder="Type it, or pick one below"></label></div>
        <div class="pf-chips pf-fills">{roles}</div>""")}
      {step("Where are you today?", f'<div class="pf-levels">{levels}</div>')}
      {step("How much time do you have?", f"""
        <div class="pf-label">Until your interview</div><div class="pf-chips">{length}</div><label class="pf-custom" hidden><input class="pf-text" type="number" name="days" value="45" min="1" max="{plan.MAX_DAYS}"><span>days</span></label>
        <div class="pf-label">On a study day</div><div class="pf-chips">{minutes}</div>
        <div class="pf-label">Days you can study</div><div class="pf-week">{week}</div>""")}
      <details class="pf-more"><summary>More options</summary>
        <label class="pf-label">Companies you are targeting<input class="pf-text" type="text" name="companies" maxlength="200" placeholder="Atlassian, Uber, Razorpay"></label>
        <div class="pf-label">Your experience</div><div class="pf-chips">{experience}</div>
        <div class="pf-label">Anything the plan should know?</div>{notes}</details>
      </div><aside class="pf-summary"><div class="eyebrow">Your plan</div>
        <div class="pf-big"><b data-sum="hours">0</b><span>hours of practice</span></div>
        <dl><div><dt>Study days</dt><dd data-sum="days">0</dd></div><div><dt>Days a week</dt><dd data-sum="week">0</dd></div><div><dt>Finishes</dt><dd data-sum="end"></dd></div></dl>
        <div class="pf-missing" hidden><span>Still needed</span><ul></ul></div>
        <button type="button" class="primary pf-create" data-bridge="plan_bridge" data-act="create" data-key="">Draft my plan with AI</button>
        <p>Uses your grading model. Takes up to a minute.</p></aside></div>'''


def get_plan_ui(demo: gr.Blocks, router) -> None:
    with gr.Tab("Plan") as tab:
        view = gr.HTML(FAILED)
        with gr.Column(elem_classes=["off"], elem_id="plan_form") as form:
            gr.HTML(form_html())
        below = gr.HTML()
        url = gr.Textbox(show_label=False, container=False, elem_classes=["offscreen"])  # the problem to open: a State is not visible to the page script
        bridge = gr.Textbox(show_label=False, container=False, elem_id="plan_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="plan_bridge_go", elem_classes=["offscreen"])

        def show():
            today = dt.date.today()
            plan.sync(today)
            empty = plan.current() is None
            return plan_html(today, plan.moved_today(today)), box(empty), ""  # nothing under the form until a plan exists

        def practice_link(task_id: int) -> str:
            t = plan.task(task_id)
            slug = plan.next_problem(task_id)
            if not slug:
                if t["kind"] == "practice" and t["data"].get("type") == "coding":
                    raise gr.Error(f"There is no unsolved {t['data']['topic']} problem left in the problem bank. Try another pattern from Problems.", duration=None)
                return ""
            return f"/?retry={bank.open_problem(slug, t['data']['topic'])}#interview"

        def llm():
            return router.get(models.grader_for(models.assigned("coding")))

        def act(message):
            """Returns the page, the form, the extra cards, and a link to open (a problem to practise) or ""."""
            try:
                m = json.loads(message)
                action, key = m["act"], m["key"]
            except (ValueError, KeyError, TypeError):
                return gr.update(), gr.update(), gr.update(), ""
            today = dt.date.today()
            try:
                if action in ("adjust", "update") and json.loads(key).get("plan") != str((plan.current() or {}).get("id")):
                    raise plan.Replaced("This plan was replaced or deleted in another tab, so nothing was changed.")
                if action == "create":
                    raw = json.loads(key)
                    plan.check_brief(raw, today)  # before connecting, so a missing field is reported at once
                    plan.create(raw, llm(), today)
                    gr.Info("Your plan is ready.", duration=4)
                elif action == "adjust":
                    change = json.loads(key)["change"]
                    if not str(change).strip():
                        raise ValueError("Say what you would like changed.")
                    plan.adjust(change, llm(), today)
                    gr.Info("The rest of your plan has been rewritten.", duration=4)
                elif action == "update":
                    v = json.loads(key)
                    plan.update(v["name"], v["minutes"], v["weekdays"], today)
                    gr.Info("Plan updated.", duration=4)
                elif action == "delete":
                    plan.delete(key)
                    gr.Info("Your plan is deleted.", duration=4)
                elif action == "imported":  # the sheet was sent by the page script (api/sheet.py); this redraws and says so
                    gr.Info(f"Your plan is ready: {int(key) if str(key).isdigit() else 0} tasks imported.", duration=4)
                elif action == "import_failed":
                    raise ValueError(str(key)[:400])
                elif action == "open" and str(key).isdigit():
                    return (gr.update(), gr.update(), gr.update(), practice_link(int(key)))
                elif action == "review" and str(key).isdigit():
                    sprints.review(llm(), int(key), today)
                    gr.Info("The sprint review is ready.", duration=4)
                elif action == "undo" and str(key).isdigit():
                    plan.undo(int(key), today)
                elif action in ("done", "struggled") and str(key).isdigit():
                    plan.finish(int(key), action, today)
                    if action == "done":
                        gr.Info("Marked as done. Click the tick again to take it back.", duration=4)
                    if action == "struggled":
                        gr.Info("Added revision for this: a quick refresher next, and another go later.", duration=4)
            except plan.Replaced as err:
                gr.Warning(str(err), duration=8)  # and the page is drawn again, as it is now
            except APIError as err:
                raise gr.Error(f"Could not reach the model: {err}", duration=None)
            except (KeyError, TypeError):
                raise gr.Error("Fill in the plan details and try again.", duration=None)
            except ValueError as err:
                raise gr.Error(str(err), duration=None)
            return (*show(), "")

        go.click(act, inputs=[bridge], outputs=[view, form, below, url], show_progress="hidden").then(
            fn=None, inputs=[url], js="(u) => { if (u) window.openPractice(u); }"
        )
        tab.select(show, outputs=[view, form, below])
