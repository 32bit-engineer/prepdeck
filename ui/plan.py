"""Plan tab: a study plan towards a goal, today's tasks, and daily activity."""

import datetime as dt
import html
import json

import gradio as gr

from api import bank, models, plan
from ui.problems import link
from utils.errors import APIError

e = html.escape


def nice(day: str) -> str:
    d = dt.date.fromisoformat(day)
    return f"{d:%a} {d.day} {d:%b}"


def button(label: str, bridge: str, act: str, key, go: str = "", cls: str = "", confirm: str = "") -> str:
    extra = (f' data-go="{go}"' if go else "") + (f' data-confirm="{e(confirm)}"' if confirm else "")
    return f'<button type="button" class="{cls}" data-bridge="{bridge}" data-act="{act}" data-key="{e(str(key))}"{extra}>{e(label)}</button>'


def task_html(t, actions: bool) -> str:
    d = t["data"]
    kind = {"practice": "Practice", "read": "Read", "quiz": "Quiz"}[t["kind"]]
    check, right = '<span class="check"></span>', ""
    points = {"read": 25, "quiz": 100}.get(t["kind"]) or (40 if d["type"] == "coding" else 100)
    reward = f'<u class="xp">{"up to " if t["kind"] == "quiz" else ""}+{points} XP</u>' if t["status"] == "todo" else ""
    if t["status"] == "done":
        check, right = '<span class="check on" title="Done"></span>', '<span class="badge green">Done</span>'
    elif t["status"] == "struggled":
        check, right = '<span class="check again" title="Needs revision"></span>', '<span class="badge amber">Needs revision</span>'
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
    return (f'<div class="task {t["status"]}">{check}<div class="task-main"><span>{e(t["title"])}</span>'
            f'<i><b class="kind k-{t["kind"]}">{kind}</b>{t["minutes"]} min{reward}</i></div><div class="task-actions">{right}</div></div>')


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


def heatmap(days, today: dt.date) -> str:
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
    return f'''<div class="card activity"><div class="activity-head"><div><h3>Your year</h3><p>Today: {e(describe(t) or "nothing yet")}</p></div>
      <div class="legend">Less<i class="l0"></i><i class="l1"></i><i class="l2"></i><i class="l3"></i><i class="l4"></i>More</div></div>
      <div class="year-scroll"><div class="year" role="img" aria-label="{count} activities on {len(active)} days in the last year">{"".join(months)}{week_days}{"".join(cells)}</div></div>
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
    minutes = "".join(choice("radio", "minutes", m, minutes_label(m), m == p["minutes"]) for m in options)
    week = "".join(choice("checkbox", "weekday", d, d, i in p["weekdays"], "pf-day") for i, d in enumerate(plan.WEEKDAYS))
    return f'''<details class="card adjust"><summary>Adjust this plan</summary><div class="plan-adjust">
      <div class="adjust-col"><label class="pf-label">Plan name<input class="pf-text" type="text" name="name" maxlength="80" value="{e(p["goal"])}"></label>
        <div class="pf-label">Time on a study day</div><div class="pf-chips">{minutes}</div>
        <div class="pf-label">Study days</div><div class="pf-week">{week}</div>
        <div><button type="button" class="primary pa-save" data-bridge="plan_bridge" data-act="update" data-key="">Save changes</button></div></div>
      <div class="adjust-col"><label class="pf-label">Or tell the AI what to change<textarea class="pf-text" name="change" maxlength="1500" placeholder="e.g. My interview moved to next month. Skip LLD, and give me more graphs and dynamic programming."></textarea></label>
        <div><button type="button" class="primary pa-ai" data-bridge="plan_bridge" data-act="adjust" data-key="">Rewrite the rest of my plan</button></div>
        <p class="pf-hint">Tasks you have finished stay as they are.</p></div></div></details>'''


def plan_html(today: dt.date, moved: int = 0) -> str:
    p = plan.current()
    head = '<div class="page-head"><h1>Plan</h1><p>A study plan written for you. It moves with you when you miss a day or get stuck.</p></div>'
    if not p:
        return f'<div class="page">{head}</div>'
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
    todays = [t for t in every if t["done_day"] == iso] + [t for t in todo if t["day"] <= iso]
    if todays:
        body = "".join(task_html(t, True) for t in todays)
    elif todo:
        body = f'<p class="empty">Nothing scheduled today. Next up on {nice(todo[0]["day"])}.</p>'
    else:
        body = '<p class="empty">You finished every task in this plan.</p>'
    out.append(f'<div class="card tasks"><h3>Today</h3>{body}</div>')
    out.append(revision_html())
    out.append(outline_html(p, every))
    out.append(heatmap(plan.daily(), today))
    ahead = {}
    for t in todo:
        if t["day"] > iso:
            ahead.setdefault(t["day"], []).append(t)
    if ahead:
        keys = sorted(ahead)
        rows = "".join(f'<details{" open" if i == 0 else ""}><summary>{nice(k)}<i>{len(ahead[k])} task{"s" if len(ahead[k]) != 1 else ""}</i></summary>{"".join(task_html(t, True) for t in ahead[k])}</details>' for i, k in enumerate(keys[:10]))
        more = f'<p class="muted small">And {len(keys) - 10} more study days after these.</p>' if len(keys) > 10 else ""
        out.append(f'<div class="card tasks"><h3>Coming up</h3>{rows}{more}</div>')
    out.append(adjust_html(p))
    out.append('<div class="plan-foot">' + button("Delete this plan", "plan_bridge", "delete", "", cls="danger", confirm="Click again to delete the plan") + "</div>")
    return f'<div class="page">{"".join(out)}</div>'


def today_card() -> str:
    """For the dashboard."""
    today = dt.date.today()
    p = plan.current()
    if not p:
        return '<div class="card today-card"><div><div class="card-label">Study plan</div><p>Set a goal and get a day-by-day plan for it.</p></div><a class="cta" href="#plan">Create a plan</a></div>'
    plan.sync(today)
    left = sum(t["status"] == "todo" and t["day"] <= today.isoformat() for t in plan.tasks())
    streak = plan.streak(plan.daily(), today)
    text = f'{left} task{"s" if left != 1 else ""} left today' if left else "Nothing left for today"
    keep = f"{streak} day streak." if streak else "Finish one task today to start a streak."
    return f'<div class="card today-card"><div><div class="card-label">{e(p["goal"])}</div><p><b>{text}.</b> {keep}</p></div><a class="cta" href="#plan">Open plan</a></div>'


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

    notes = '<textarea class="pf-text" name="notes" maxlength="1500" aria-label="Anything the plan should know" placeholder="Weak spots, what went wrong in past interviews, topics you love or dread, a fixed interview date... The more you say, the better the plan."></textarea>'
    return f'''<div class="plan-form"><div class="pf-main">
      {step(1, "Name it, and tell us what it is for", f"""
        <label class="pf-label">Plan name<input class="pf-text" type="text" name="name" maxlength="80" placeholder="e.g. Road to SDE 2"></label>
        <label class="pf-label">Role you are preparing for<input class="pf-text" type="text" name="role" maxlength="120" placeholder="Type it, or pick one below"></label>
        <div class="pf-chips pf-fills">{roles}</div>
        <label class="pf-label">Companies you are targeting (optional)<input class="pf-text" type="text" name="companies" maxlength="200" placeholder="e.g. Atlassian, Uber, Razorpay"></label>
        <div class="pf-label">Your experience (optional)</div><div class="pf-chips">{experience}</div>""")}
      {step(2, "Where are you today?", levels)}
      {step(3, "How much time do you have?", f"""
        <div class="pf-label">Until your interview</div><div class="pf-chips">{length}</div><label class="pf-custom" hidden><input class="pf-text" type="number" name="days" value="45" min="1" max="{plan.MAX_DAYS}"><span>days</span></label>
        <div class="pf-label">On a study day</div><div class="pf-chips">{minutes}</div>
        <div class="pf-label">Days you can study</div><div class="pf-week">{week}</div>""")}
      {step(4, "Anything the plan should know?", notes)}
      </div><aside class="pf-summary"><div class="eyebrow">Your plan</div>
        <div class="pf-big"><b data-sum="hours">0</b><span>hours of practice</span></div>
        <dl><div><dt>Study days</dt><dd data-sum="days">0</dd></div><div><dt>Days a week</dt><dd data-sum="week">0</dd></div><div><dt>Finishes</dt><dd data-sum="end"></dd></div></dl>
        <div class="pf-missing" hidden><span>Still needed</span><ul></ul></div>
        <button type="button" class="primary pf-create" data-bridge="plan_bridge" data-act="create" data-key="">Draft my plan with AI</button>
        <p>Written by your grading model, which you choose on the Models page. Takes up to a minute.</p></aside></div>'''


def get_plan_ui(demo: gr.Blocks, router) -> None:
    with gr.Tab("Plan") as tab:
        view = gr.HTML()
        with gr.Column(visible=False, elem_id="plan_form") as form:
            gr.HTML(form_html())
        below = gr.HTML()
        bridge = gr.Textbox(show_label=False, container=False, elem_id="plan_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="plan_bridge_go", elem_classes=["offscreen"])

        def show():
            today = dt.date.today()
            plan.sync(today)
            empty = plan.current() is None
            extra = f'<div class="page">{revision_html()}{heatmap(plan.daily(), today)}</div>' if empty else ""
            return plan_html(today, plan.moved_today(today)), gr.update(visible=empty), extra

        def llm():
            return router.get(models.grader_for(models.assigned("coding")))

        def act(message):
            try:
                m = json.loads(message)
                action, key = m["act"], m["key"]
            except (ValueError, KeyError, TypeError):
                return gr.update(), gr.update(), gr.update()
            today = dt.date.today()
            try:
                if action == "create":
                    raw = json.loads(key)
                    plan.check_brief(raw, today)  # before connecting, so a missing field is reported at once
                    plan.create(raw, llm(), today)
                    gr.Info("Your plan is ready.")
                elif action == "adjust":
                    change = json.loads(key)["change"]
                    if not str(change).strip():
                        raise ValueError("Say what you would like changed.")
                    plan.adjust(change, llm(), today)
                    gr.Info("The rest of your plan has been rewritten.")
                elif action == "update":
                    v = json.loads(key)
                    plan.update(v["name"], v["minutes"], v["weekdays"], today)
                    gr.Info("Plan updated.")
                elif action == "delete":
                    plan.delete()
                elif action in ("done", "struggled") and str(key).isdigit():
                    plan.finish(int(key), action, today)
                    if action == "struggled":
                        gr.Info("Added revision for this: a quick refresher next, and another go later.")
            except APIError as err:
                raise gr.Error(f"Could not reach the model: {err}", duration=15)
            except (KeyError, TypeError):
                raise gr.Error("Fill in the plan details and try again.")
            except ValueError as err:
                raise gr.Error(str(err), duration=10)
            return show()

        go.click(act, inputs=[bridge], outputs=[view, form, below], show_progress="hidden")
        tab.select(show, outputs=[view, form, below])
        demo.load(show, outputs=[view, form, below])
