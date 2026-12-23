"""Plan tab: a study plan towards a goal, today's tasks, and daily activity."""

import datetime as dt
import html
import json

import gradio as gr

from api import bank, models, plan, sprints
from ui.problems import link
from utils.errors import APIError
from utils.ui import FAILED, visible_if, box

e = html.escape


def nice(day: str) -> str:
    d = dt.date.fromisoformat(day)
    return f"{d:%a} {d.day} {d:%b}"


def button(label: str, bridge: str, act: str, key, go: str = "", cls: str = "", confirm: str = "") -> str:
    extra = (f' data-go="{go}"' if go else "") + (f' data-confirm="{e(confirm)}"' if confirm else "")
    return f'<button type="button" class="{cls}" data-bridge="{bridge}" data-act="{act}" data-key="{e(str(key))}"{extra}>{e(label)}</button>'


def task_html(t, actions: bool, today: str = "") -> str:
    d = t["data"]
    kind = {"practice": "Practice", "read": "Read", "quiz": "Quiz"}[t["kind"]]
    check, right = '<span class="check"></span>', ""
    by_hand = actions and t["ref"] == "manual"  # what the app ticked for work it saw cannot be taken back

    def tick(cls, says):
        return (f'<button type="button" class="check {cls}" title="{says}. Click to take it back" aria-label="Take back: {e(t["title"])}" data-bridge="plan_bridge" data-act="undo" data-key="{t["id"]}"></button>'
                if by_hand else f'<span class="check {cls}" title="{says}"></span>')

    points = {"read": 25, "quiz": 100}.get(t["kind"]) or (40 if d["type"] == "coding" else 100)
    reward = f'<u class="xp">{"up to " if t["kind"] == "quiz" else ""}+{points} XP</u>' if t["status"] == "todo" else ""
    if t["status"] == "done":
        check, right = tick("on", "Done"), '<span class="badge green">Done</span>'
    elif t["status"] == "struggled":
        check, right = tick("again", "Needs revision"), '<span class="badge amber">Needs revision</span>'
    elif actions:
        check = f'<button type="button" class="check" title="Mark as done" aria-label="Mark as done: {e(t["title"])}" data-bridge="plan_bridge" data-act="done" data-key="{t["id"]}"></button>'
        if t["kind"] == "practice" and d.get("slug"):
            open_ = link("Start", "solve", d["slug"])
        elif t["kind"] == "practice":
            open_ = button("Start", "pick_bridge", "pick", json.dumps([d["type"], d["difficulty"], d["topic"]]), "#interview", "primary")
        elif t["kind"] == "read":
            open_ = button("Read", "learn_bridge", "open", d["key"], "#learn", "primary")
        else:
            open_ = button("Take quiz", "quiz_bridge", "start", d["category"], "#quiz", "primary")
        right = button("I'm stuck", "plan_bridge", "struggled", t["id"], cls="ghost") + open_
    if t["kind"] == "practice" and d.get("slug"):
        title = link(t["title"], "solve", d["slug"], cls="task-link")  # a problem's name opens it in the coding canvas
    elif t["kind"] == "practice" and d["type"] == "coding":  # not tied to one problem yet: the next unsolved one for this pattern is picked when you click
        title = f'<a class="task-link" href="#plan" data-bridge="plan_bridge" data-act="open" data-key="{t["id"]}" data-guard="Leaves your running interview. Click again">{e(t["title"])}</a>'
    else:
        title = e(t["title"])
    when = ""
    if today and t["status"] == "todo":
        when = f'<b class="when{" late" if t["day"] < today else " now" if t["day"] == today else ""}">{"Today" if t["day"] == today else nice(t["day"])}</b>'
    elif t["done_day"]:
        when = f'<b class="when">Finished {"today" if t["done_day"] == today else nice(t["done_day"])}</b>'
    return (f'<div class="task {t["status"]}">{check}<div class="task-main"><span>{title}</span>'
            f'<i><b class="kind k-{t["kind"]}">{kind}</b>{when}{t["minutes"]} min{reward}</i></div><div class="task-actions">{right}</div></div>')


LABELS = {"submissions": ("submission", "submissions"), "interviews": ("interview", "interviews"), "read": ("article", "articles"), "quiz": ("quiz", "quizzes")}


def describe(counts) -> str:
    return ", ".join(f"{n} {LABELS[k][n != 1]}" for k, n in counts.items() if k in LABELS)


def longest_streak(days) -> int:
    best = run = 0
    previous = None
    for d in sorted(dt.date.fromisoformat(k) for k in days):
        run = run + 1 if previous and (d - previous).days == 1 else 1
        best, previous = max(best, run), d
    return best


def heatmap(days, today: dt.date, title: str = "Your year") -> str:
    """The last 53 weeks, one square per day, with what was done that day on hover."""
    start = today - dt.timedelta(today.weekday() + 7 * 52)
    cells, months, last_month, last_label = [], [], None, -9
    totals = dict.fromkeys(LABELS, 0)
    active = {}
    for n in range((today - start).days + 1):
        d = start + dt.timedelta(n)
        week, row = divmod(n, 7)
        if row == 0 and d.month != last_month:
            if week - last_label >= 3 and week < 51:
                months.append(f'<span style="grid-column:{week + 2} / span 3">{d:%b}</span>')
                last_label = week
            last_month = d.month
        counts = days.get(d.isoformat(), {})
        total = sum(counts.values())
        if total:
            active[d.isoformat()] = counts
            for k, v in counts.items():
                totals[k] = totals.get(k, 0) + v
        level = 0 if not total else 1 if total < 3 else 2 if total < 6 else 3 if total < 10 else 4
        tip = f"{nice(d.isoformat())} {d.year}: " + (describe(counts) or "no activity")
        side = " left" if week > 38 else ""
        cells.append(f'<i class="l{level}{side}{" now" if d == today else ""}" style="grid-column:{week + 2};grid-row:{row + 2}" data-tip="{e(tip)}"></i>')
    week_days = "".join(f'<em style="grid-row:{r + 2}">{n}</em>' for r, n in ((0, "Mon"), (2, "Wed"), (4, "Fri")))
    count = sum(sum(c.values()) for c in active.values())
    stats = [(count, "activities this year"), (len(active), "active days"), (plan.streak(days, today), "current streak"), (longest_streak(active), "longest streak")]
    tiles = "".join(f"<div><b>{v}</b><span>{label}</span></div>" for v, label in stats)
    mix = "".join(f'<span class="mix"><b>{totals[k]}</b> {LABELS[k][totals[k] != 1]}</span>' for k in LABELS)
    t = days.get(today.isoformat(), {})
    return f'''<div class="card activity"><div class="activity-head"><div><h3>{e(title)}</h3><p>Today: {e(describe(t) or "nothing yet")}</p></div>
      <div class="legend">Less<i class="l0"></i><i class="l1"></i><i class="l2"></i><i class="l3"></i><i class="l4"></i>More</div></div>
      <div class="year-scroll" dir="rtl"><div class="year" dir="ltr" role="img" aria-label="{count} activities on {len(active)} days in the last year">{"".join(months)}{week_days}{"".join(cells)}</div></div>
      <div class="activity-stats">{tiles}</div><div class="activity-mix">{mix}</div></div>'''


def outline_html(p, every) -> str:
    outline = json.loads(p["outline"]) if p.get("outline") else None
    if not outline:
        return ""
    rows = ""
    for n, phase in enumerate(outline["phases"]):
        mine = [t for t in every if t["data"].get("phase") == n]
        done = sum(t["status"] != "todo" for t in mine)
        pct = 100 * done // len(mine) if mine else 0
        rows += (f'<li class="phase{" done" if mine and done == len(mine) else ""}"><span class="phase-n">{n + 1}</span><div><b>{e(phase["title"])}</b><p>{e(phase["goal"])}</p>'
                 f'<div class="phase-bar"><div class="track"><i class="blue" style="width:{pct}%"></i></div><u>{done} of {len(mine)} tasks</u></div></div></li>')
    summary = f'<p class="approach">{e(outline["summary"])}</p>' if outline.get("summary") else ""
    return f'<div class="card phases"><h3>How this plan gets you there</h3>{summary}<ol>{rows}</ol></div>'


def revision_html() -> str:
    out = ""
    due = plan.due_for_revision()
    if due:
        rows = "".join(f'<div class="task"><div class="task-main"><span>{e(d["title"])}</span><i>{e(d["topic"])} · last solved {d["days"]} days ago</i></div>'
                       f'<div class="task-actions">{link("Solve again", "retry", d["id"])}</div></div>' for d in due)
        out += f'<div class="card tasks"><h3>Due for revision</h3>{rows}</div>'
    for group in bank.similar():
        rows = "".join(f'<div class="task"><div class="task-main"><span>{e(s["title"])}</span><i>{e(s["difficulty"])}</i></div>'
                       f'<div class="task-actions">{link("Solve", "solve", s["slug"])}</div></div>' for s in group["problems"])
        out += f'<div class="card tasks"><h3>More {e(group["pattern"])}<small>because you solved {e(group["because"])}</small></h3>{rows}</div>'
    return out


def adjust_html(p) -> str:
    def choice(kind, name, value, label, checked, cls=""):
        return f'<label class="pf-choice {cls}"><input type="{kind}" name="{name}" value="{e(str(value))}"{" checked" if checked else ""}><span>{e(label)}</span></label>'

    options = sorted(set(MINUTE_CHOICES + [p["minutes"]]))
    minutes = "".join(choice("radio", "new-minutes", m, minutes_label(m), m == p["minutes"]) for m in options)
    week = "".join(choice("checkbox", "weekday", d, d, i in p["weekdays"], "pf-day") for i, d in enumerate(plan.WEEKDAYS))
    return f'''<details class="card adjust"><summary>Adjust this plan</summary><div class="plan-adjust" data-plan="{p["id"]}">
      <div class="adjust-col"><label class="pf-label">Plan name<input class="pf-text" type="text" name="name" maxlength="80" value="{e(p["goal"])}"></label>
        <div class="pf-label">Time on a study day</div><div class="pf-chips">{minutes}</div>
        <div class="pf-label">Study days</div><div class="pf-week">{week}</div>
        <div><button type="button" class="primary pa-save" data-bridge="plan_bridge" data-act="update" data-key="">Save changes</button></div></div>
      <div class="adjust-col"><label class="pf-label">Or tell the AI what to change<textarea class="pf-text" name="change" maxlength="1500" placeholder="My interview moved to next month. Skip low-level design, and give me more graphs and dynamic programming."></textarea></label>
        <div><button type="button" class="primary pa-ai" data-bridge="plan_bridge" data-act="adjust" data-key="">Rewrite the rest of my plan</button></div>
        <p class="pf-hint">Tasks you have finished stay as they are.</p></div></div></details>'''


def stars(value: float) -> str:
    """Five stars filled to the given value (drawn in CSS, so the half star is exact)."""
    return f'<span class="stars" style="--v:{value / 5 * 100:g}%" role="img" aria-label="{value:g} out of 5"></span>'


def rating_html(r, perf) -> str:
    note = "" if r["reviewed"] else '<span class="muted small">from your problems only, not reviewed yet</span>'
    return f'<div class="sprint-rating">{stars(r["stars"])}<u>{r["stars"]:g} / 5</u><span>{e(r["label"])}</span>{note}</div>'


def review_html(n: int, s, perf, saved) -> str:
    """The two reviewers, or the button that asks for them."""
    if not perf["finished"]:
        return '<p class="muted small sprint-hint">Finish a task and you can ask the Product Owner and the Engineering Lead to review this sprint.</p>'
    done = sprints.state(s, dt.date.today()) == "done"
    if not saved:
        label = "Get the sprint review" if done else "Review my progress so far"
        return (f'<div class="sprint-ask"><div>{button(label, "plan_bridge", "review", n, cls="primary")}</div>'
                '<p class="muted small">An AI Product Owner and an AI Engineering Lead read what you did and rate the sprint. It takes about half a minute.</p></div>')
    cols = ""
    for key, (name, _) in sprints.REVIEWERS.items():
        r = saved["reviews"][key]
        block = "".join(
            f'<h5>{title}</h5><ul>{"".join(f"<li>{e(x)}</li>" for x in r[field])}</ul>'
            for title, field in (("What went well", "went_well"), ("What went wrong", "went_wrong"), ("How to improve", "improve")) if r[field])
        cols += (f'<div class="reviewer"><div class="reviewer-head"><b>{e(name)}</b><span class="badge {"green" if r["score"] >= 4 else "amber" if r["score"] >= 2.5 else "red"}">{r["score"]:g} / 5</span></div>'
                 f'<p class="reviewer-say">{e(r["summary"])}</p>{block}</div>')
    stale = ""
    if saved["finished"] != perf["finished"]:
        stale = f'<p class="plan-note">You have done more since this review. {button("Update the review", "plan_bridge", "review", n, cls="ghost")}</p>'
    return f'<div class="reviews">{cols}</div>{stale}'


def sprint_html(s, saved, today: dt.date, now: bool) -> str:
    """One sprint: its rating, counts, tasks and review. The one being worked on is open, the others fold away."""
    perf = sprints.performance(s)
    r = sprints.rating(perf, saved["reviews"] if saved else None)
    iso = today.isoformat()
    state = sprints.state(s, today)
    head = "Current sprint" if now else "Completed" if state == "done" else "Coming up"
    facts = (f'<span><b>{perf["finished"]}</b> of {perf["tasks"]} tasks</span><span><b>{perf["solved"]}</b> of {perf["problems"]} problems solved</span>'
             + (f'<span><b>{perf["struggled"]}</b> need revision</span>' if perf["struggled"] else "") + f'<span>{s["minutes"]} min</span>')
    when = f'{nice(s["start"])} to {nice(s["end"])}'
    body = (f'<div class="sprint-facts">{facts}</div>'
            + "".join(task_html(t, True, iso) for t in s["tasks"])
            + (review_html(s["n"], s, perf, saved) if state != "open" or now or perf["finished"] else ""))
    top = (f'<div class="sprint-head"><div><div class="eyebrow">Sprint {s["n"]} · {head}</div><div class="sprint-title">{when}</div></div>'
           f'{rating_html(r, perf) if perf["finished"] or state == "done" else ""}</div>')
    if now:
        return f'<div class="card sprint now tasks">{top}{body}</div>'
    summary = (f'<summary><span><b>Sprint {s["n"]}</b> · {when}</span><i>{perf["finished"]} of {perf["tasks"]} tasks'
               + (f' · {stars(r["stars"])} {r["stars"]:g}' if perf["finished"] else "") + "</i></summary>")
    return f'<details class="card sprint tasks{" past" if state == "done" else ""}">{summary}{body}</details>'


def sheet_html(import_label: str, export: bool) -> str:
    """Export the plan to an Excel sheet, or make one the plan (see api/sheet.py). The file is sent by ui/assets/bridge.js."""
    down = '<a class="btn ghost" href="/plan/export.xlsx" download>Export to Excel</a>' if export else ""
    return f'{down}<label class="btn ghost plan-import">{e(import_label)}<input type="file" accept=".xlsx" data-plan-import hidden></label>'


def plan_html(today: dt.date, moved: int = 0) -> str:
    p = plan.current()
    head = '<div class="page-head"><h1>Plan</h1><p>Your study plan, run as weekly sprints. Each sprint is rated on how you solved its problems and reviewed by an AI Product Owner and an AI Engineering Lead.</p></div>'
    if not p:
        head = '<div class="page-head"><h1>Plan</h1><p>Weekly sprints with a review after each one.</p></div>'
        return f'<div class="page">{head}<p class="plan-import-row">Already have a plan sheet? {sheet_html("Import from Excel", False)}</p></div>'
    every = plan.tasks()
    iso = today.isoformat()
    finished = sum(t["status"] != "todo" for t in every)
    todo = [t for t in every if t["status"] == "todo"]
    end = max([t["day"] for t in every], default=p["target"])
    late = (dt.date.fromisoformat(end) - dt.date.fromisoformat(p["target"])).days
    finish_note = f'<span class="badge amber">{late} day{"s" if late != 1 else ""} past your target date</span>' if late > 0 else '<span class="badge green">On track</span>'
    streak = plan.streak(plan.daily(), today)
    pct = 100 * finished // len(every) if every else 0
    out = [head]
    if moved:
        out.append(f'<p class="plan-note">{moved} task{"s were" if moved != 1 else " was"} left from earlier days. I moved {"them" if moved != 1 else "it"} to today and shifted the rest of the plan.</p>')
    out.append(f'''<div class="card hero"><div class="ring" style="--p:{pct}"><div><b>{pct}%</b><span>complete</span></div></div>
      <div class="hero-main"><div class="eyebrow">Your plan</div><div class="hero-title">{e(p["goal"])}</div>
        <div class="hero-meta">{finish_note}<span>{finished} of {len(every)} tasks</span><span>Finishes {nice(end)}</span><span>{p["minutes"]} min a day · {", ".join(plan.WEEKDAYS[i] for i in p["weekdays"])}</span></div></div>
      <div class="hero-streak"><b>{streak}</b><span>day streak</span></div></div>''')
    made = sprints.build(p, every)
    saved = sprints.reviews()
    now = next((x["n"] for x in made if sprints.state(x, today) != "done"), None)
    if now is None:
        out.append('<div class="card tasks"><p class="empty">You finished every task in this plan.</p></div>')
    else:
        out.append(sprint_html(next(x for x in made if x["n"] == now), saved.get(now), today, True))
    out.append(revision_html())
    out.append(outline_html(p, every))
    closed = [x for x in made if sprints.state(x, today) == "done"]
    if closed:
        out.append('<div class="sprint-list"><h3>Finished sprints</h3>' + "".join(sprint_html(x, saved.get(x["n"]), today, False) for x in reversed(closed)) + "</div>")
    later = [x for x in made if now is not None and x["n"] > now]
    if later:
        out.append('<div class="sprint-list"><h3>Coming up</h3>' + "".join(sprint_html(x, saved.get(x["n"]), today, False) for x in later[:8]) + (f'<p class="muted small">And {len(later) - 8} more sprints after these.</p>' if len(later) > 8 else "") + "</div>")
    out.append(adjust_html(p))
    out.append('<div class="plan-foot">' + sheet_html("Import from Excel (replaces this plan)", True) + button("Delete this plan", "plan_bridge", "delete", plan.current()["id"], cls="danger", confirm="Click again to delete the plan") + "</div>")
    return f'<div class="page">{"".join(out)}</div>'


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

    def step(n, title, body):
        return f'<fieldset class="pf-step"><legend><em>{n}</em>{title}</legend>{body}</fieldset>'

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
      {step(1, "Name and role", f"""
        <div class="pf-two"><label class="pf-label">Plan name<input class="pf-text" type="text" name="name" maxlength="80" placeholder="Road to SDE 2"></label>
        <label class="pf-label">Role you are preparing for<input class="pf-text" type="text" name="role" maxlength="120" placeholder="Type it, or pick one below"></label></div>
        <div class="pf-chips pf-fills">{roles}</div>""")}
      {step(2, "Where are you today?", levels)}
      {step(3, "How much time do you have?", f"""
        <div class="pf-label">Until your interview</div><div class="pf-chips">{length}</div><label class="pf-custom" hidden><input class="pf-text" type="number" name="days" value="45" min="1" max="{plan.MAX_DAYS}"><span>days</span></label>
        <div class="pf-label">On a study day</div><div class="pf-chips">{minutes}</div>
        <div class="pf-label">Days you can study</div><div class="pf-week">{week}</div>""")}
      <details class="card pf-more"><summary>More options</summary>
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
