"""Quiz tab: revision as a game. Questions come from resources/mcq.json, so no model is called.

Modes: a daily challenge (the same ten for the whole day), survival (three lives), a rematch of the questions you
last got wrong, and ten-question rounds per area. Every right answer earns XP. A running round is kept until it is finished."""

import datetime as dt
import hashlib
import html
import json
import random
import uuid
import re
from pathlib import Path

import gradio as gr

from api import db, plan
from ui.plan import button

e = html.escape
BANK = json.loads((Path(__file__).resolve().parent.parent / "resources" / "mcq.json").read_text())
INDEX = {hashlib.sha1(row[0].encode()).hexdigest()[:12]: (cat, row) for cat, rows in BANK.items() for row in rows}
PATTERNS = json.loads((Path(__file__).resolve().parent.parent / "resources" / "pattern_quiz.json").read_text())  # {pattern name: questions}, one short quiz each
ROUND = 10
LIVES = 3
MODES = {"daily": "Daily challenge", "survival": "Survival", "rematch": "Rematch"}


def code(text: str) -> str:
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", e(text))


def name_of(mode: str) -> str:
    if mode.startswith("pq:"):
        return mode[3:] + " quiz"
    return MODES.get(mode) or plan.QUIZZES[mode]


def missed():
    """Questions whose most recent answer was wrong."""
    rows = db.query("SELECT key FROM activity WHERE id IN (SELECT MAX(id) FROM activity WHERE kind = 'answer' GROUP BY key) AND score = 0 ORDER BY id")
    return [r["key"] for r in rows if r["key"] in INDEX]


def pattern_start(name: str, rng=random):
    """A short quiz on one roadmap pattern (mode 'pq:<name>')."""
    rows = PATTERNS.get(name)
    if not rows:
        return None
    questions = []
    for text, right, wrong, why in rng.sample(rows, len(rows)):
        options = rng.sample([right] + wrong, len(wrong) + 1)
        questions.append({"id": hashlib.sha1(text.encode()).hexdigest()[:12], "area": "Roadmap", "q": text, "options": options, "answer": options.index(right), "why": why})
    return {"id": uuid.uuid4().hex, "mode": "pq:" + name, "questions": questions, "i": 0, "correct": 0, "answered": 0, "chosen": None, "combo": 0, "best_combo": 0, "lives": None, "done": False}


def start(mode: str, rng=random):
    if mode.startswith("pq:"):
        return pattern_start(mode[3:], rng)
    if mode in BANK:
        pool = [k for k, (cat, _) in INDEX.items() if cat == mode]
        ids = rng.sample(pool, min(ROUND, len(pool)))
    elif mode == "daily":
        ids = random.Random(dt.date.today().isoformat()).sample(sorted(INDEX), ROUND)
    elif mode == "survival":
        ids = rng.sample(sorted(INDEX), len(INDEX))
    elif mode == "rematch":
        ids = missed()[:ROUND]
    else:
        return None
    if not ids:
        return None
    questions = []
    for k in ids:
        cat, (text, right, wrong, why) = INDEX[k]
        options = rng.sample([right] + wrong, len(wrong) + 1)
        questions.append({"id": k, "area": plan.QUIZZES[cat], "q": text, "options": options, "answer": options.index(right), "why": why})
    return {"id": uuid.uuid4().hex, "mode": mode, "questions": questions, "i": 0, "correct": 0, "answered": 0, "chosen": None,
            "combo": 0, "best_combo": 0, "lives": LIVES if mode == "survival" else None, "done": False}


def step(state, message: str, rng=random):
    """The next state after a click. A finished run is recorded once."""
    try:
        m = json.loads(message)
        act, key = m["act"], str(m["key"])
    except (ValueError, KeyError, TypeError):
        return state
    if act == "start":
        return start(key, rng)
    if act == "home":
        return None
    if act == "resume":
        return kept()
    if not state or state["done"]:
        return state
    q = state["questions"][state["i"]]
    if act == "answer" and state["chosen"] is None and key.isdigit() and int(key) < len(q["options"]):
        hit = int(key) == q["answer"]
        plan.log("answer", q["id"], int(hit))
        combo = state["combo"] + 1 if hit else 0
        lives = state["lives"] - (not hit) if state["lives"] is not None else None
        return {**state, "chosen": int(key), "correct": state["correct"] + hit, "answered": state["answered"] + 1,
                "combo": combo, "best_combo": max(combo, state["best_combo"]), "lives": lives}
    if act == "next" and state["chosen"] is not None:
        over = state["i"] + 1 == len(state["questions"]) or state["lives"] == 0
        if not over:
            return {**state, "i": state["i"] + 1, "chosen": None}
        plan.log("quiz", state["mode"], state["correct"] / state["answered"])
        if state["mode"] == "survival":
            plan.log("survival", "run", state["correct"])
        return {**state, "done": True}
    return state


def rank_html() -> str:
    r = plan.rank(plan.xp())
    ahead = f'{r["to_go"]:,} XP to {e(r["next"])}' if r["next"] else "Top of the ladder"
    steps = "".join(f'<li class="{"reached" if r["xp"] >= need else ""}{" here" if name == r["name"] else ""}">{e(name)}</li>' for need, name in plan.RANKS)
    return (f'''<div class="rank"><div class="rank-badge"><span>LV</span><b>{r["level"]}</b></div>
      <div class="rank-main"><div class="rank-top"><div><div class="eyebrow">Your rank</div><div class="rank-name">{e(r["name"])}</div></div><div class="rank-xp"><b>{r["xp"]:,}</b> XP</div></div>
        <div class="xpbar"><i style="width:{r["percent"]}%"></i></div><div class="rank-sub">{ahead}. Right answer +10, topic read +25, problem solved +40, graded interview +100, all daily quests +100.</div>
        <ol class="ladder">{steps}</ol></div></div>''')


def keep(state) -> None:
    """The running round is stored for the user, so a reload or another page does not lose it."""
    db.set_setting("quiz_round", json.dumps(state) if state and not state["done"] else "")


def kept():
    raw = db.get_setting("quiz_round", "")
    return json.loads(raw) if raw else None


def play(current, message: str):
    """One click, on the round as it is stored and not as this page last saw it: a click sent twice, or a second tab, neither
    answers a question again nor finishes a round again."""
    try:
        act = json.loads(message)["act"]
    except (ValueError, KeyError, TypeError):
        return current
    with db.transaction():
        stored = kept()
        base = current or stored
        if act in ("answer", "next") and current:
            if (stored or {}).get("id") != current.get("id"):  # finished, or another round was started, elsewhere
                return current if current["done"] else stored
            if (stored["i"], stored["chosen"]) != (current["i"], current["chosen"]):
                return stored
        new = step(base, message)
        if new is not None:
            keep(new)
        return new


def home_html() -> str:
    midnight = dt.datetime.combine(dt.date.today(), dt.time()).timestamp()
    daily = db.query("SELECT score FROM activity WHERE kind = 'quiz' AND key = 'daily' AND at >= ? ORDER BY id LIMIT 1", midnight)
    best = db.query("SELECT COALESCE(MAX(score), 0) AS n FROM activity WHERE kind = 'survival'")[0]["n"]
    wrong = len(missed())
    open_round = kept()

    def mode(key, blurb, stat, cta, enabled=True):
        action = button(cta, "quiz_bridge", "start", key, cls="quiet") if enabled else ""
        return f'<div class="mode {key}"><h3>{MODES[key]}</h3><p>{blurb}</p><div class="mode-foot"><span>{stat}</span>{action}</div></div>'

    daily_stat = f"Today: {round(daily[0]['score'] * 10)} of 10" if daily else "Not played today"
    if open_round:
        n = open_round["i"] + 1
        at = f"Question {n}" if open_round["lives"] is not None else f'Question {n} of {len(open_round["questions"])}'
        top = ("In progress", name_of(open_round["mode"]), f'{at}, {open_round["correct"]} right so far', button("Continue", "quiz_bridge", "resume", "", cls="primary"))
    else:
        top = ("Today's quiz", "Ten questions, one from every corner", daily_stat, button("Play again" if daily else "Play", "quiz_bridge", "start", "daily", cls="primary"))
    lead = f'<section class="card lead"><div><small>{top[0]}</small><h2>{e(top[1])}</h2><p>{e(top[2])}</p></div>{top[3]}</section>'
    modes = (
        (mode("daily", "Ten questions from every area. A new set each day.", daily_stat, "Play again" if daily else "Play") if open_round and open_round["mode"] != "daily" else "")
        + (mode("survival", "Three lives. Keep answering until you run out.", f"Your best: {best:g}", "Play") if not open_round or open_round["mode"] != "survival" else "")
        + mode("rematch", "The questions that beat you come back until you beat them.", f"{wrong} waiting" if wrong else "Nothing to redo yet", "Fight back", wrong > 0)
    )
    rows = db.query("SELECT key, score FROM activity WHERE kind = 'answer'")
    seen = {}
    for r in rows:
        if r["key"] in INDEX:
            c = seen.setdefault(INDEX[r["key"]][0], [0, 0])
            c[0] += r["score"]
            c[1] += 1
    areas = ""
    for k, v in BANK.items():
        right, total = seen.get(k, (0, 0))
        acc = round(100 * right / total) if total else 0
        note = f"{acc}% accuracy over {total}" if total else "Not tried yet"
        areas += (f'<div class="area {k}"><div class="area-top"><b>{e(plan.QUIZZES[k])}</b><span>{len(v)} questions</span></div>'
                  f'<div class="track"><i style="width:{acc}%"></i></div><div class="area-foot"><span>{note}</span>{button("Start", "quiz_bridge", "start", k, cls="quiet")}</div></div>')
    patterns = "".join(button(name, "quiz_bridge", "start", "pq:" + name, cls="secondary") for name in PATTERNS)
    return f'''<div class="page quiz-home"><div class="page-head"><h1>Quiz</h1><p>Short rounds that keep concepts sharp. Every right answer earns 10 XP.</p></div>
      {lead}<div class="modes">{modes}</div><h2 class="section">One area at a time</h2><div class="areas">{areas}</div>
      <h2 class="section">One coding pattern at a time</h2><div class="card"><div class="facts">{patterns}</div></div></div>'''


def quiz_html(state) -> str:
    if not state:
        return home_html()
    n = len(state["questions"])
    name = e(name_of(state["mode"]))
    if state["done"]:
        c, total = state["correct"], state["answered"]
        pct = round(100 * c / total)
        verdict = "Flawless." if pct == 100 else "Strong round." if pct >= 80 else "Getting there." if pct >= 60 else "That one bit back." + ("" if state["mode"].startswith("pq:") else " The misses are waiting in Rematch.")
        return (f'<div class="page"><div class="card result"><div class="eyebrow">{name}</div><div class="ring big-ring" style="--p:{pct}"><div><b>{c}/{total}</b><span>correct</span></div></div>'
                f'<h2>{verdict}</h2><div class="result-stats"><div><b>+{c * 10}</b><span>XP earned</span></div><div><b>{state["best_combo"]}</b><span>best streak</span></div><div><b>{pct}%</b><span>accuracy</span></div></div>'
                f'<div class="result-actions">{button("Back to quizzes", "quiz_bridge", "home", "", cls="quiet")}{button("Play again", "quiz_bridge", "start", state["mode"], cls="primary")}</div></div></div>')
    q = state["questions"][state["i"]]
    opts = []
    for j, text in enumerate(q["options"]):
        letter = "ABCD"[j]
        if state["chosen"] is None:
            opts.append(f'<button type="button" class="opt" data-bridge="quiz_bridge" data-act="answer" data-key="{j}"><kbd>{letter}</kbd><span>{code(text)}</span></button>')
        else:
            cls, tag = ("is-right", "Correct answer") if j == q["answer"] else ("is-wrong", "Your answer") if j == state["chosen"] else ("is-dim", "")
            opts.append(f'<div class="opt {cls}"><kbd>{letter}</kbd><span>{code(text)}</span>{f"<i>{tag}</i>" if tag else ""}</div>')
    if state["lives"] is not None:
        hud = '<span class="hearts" aria-label="' + f'{state["lives"]} lives left">' + "".join(f'<i class="{"on" if x < state["lives"] else ""}"></i>' for x in range(LIVES)) + f'</span><span class="count">{state["correct"]} right</span>'
        bar = ""
    else:
        hud = f'<span class="count">{state["i"] + 1} / {n}</span>'
        bar = f'<div class="qbar"><i style="width:{100 * state["answered"] / n:.0f}%"></i></div>'
    combo = f'<span class="combo">{state["combo"]} in a row</span>' if state["combo"] >= 2 else ""
    after = ""
    if state["chosen"] is not None:
        hit = state["chosen"] == q["answer"]
        last = state["i"] + 1 == n or state["lives"] == 0
        after = (f'<div class="why {"good" if hit else "bad-note"}"><b>{"Nice. +10 XP" if hit else "Not this time"}</b><p>{code(q["why"])}</p></div>'
                 f'<div class="quiz-next">{button("See result" if last else "Next question", "quiz_bridge", "next", "", cls="primary")}<span class="keys">or press Enter</span></div>')
    else:
        after = '<div class="quiz-next"><span class="keys">Press 1 to 4 to answer</span></div>'
    return (f'<div class="page"><div class="card quiz"><div class="quiz-head"><span class="eyebrow">{name if name == e(q["area"]) else name + ", " + e(q["area"])}</span><div class="hud">{combo}{hud}{button("Leave", "quiz_bridge", "home", "", cls="quiet")}</div></div>{bar}'
            f'<h1>{code(q["q"])}</h1><div class="opts">{"".join(opts)}</div>{after}</div></div>')


def get_quiz_ui() -> None:
    with gr.Tab("Quiz") as tab:
        state = gr.State(None)
        view = gr.HTML()
        bridge = gr.Textbox(show_label=False, container=False, elem_id="quiz_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="quiz_bridge_go", elem_classes=["offscreen"])

        def act(current, message):
            new = play(current, message)  # a page opened before a restart has no state of its own
            return new, quiz_html(new)

        go.click(act, inputs=[state, bridge], outputs=[state, view])
        tab.select(quiz_html, inputs=[state], outputs=[view])
