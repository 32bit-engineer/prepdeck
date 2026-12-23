"""Achievements tab: your rank, today's quests and badges, and the other people here."""

import html
import json

import gradio as gr

from api import db, game, users
from ui import profile
from ui.quiz import rank_html
from utils.ui import FAILED, empty

e = html.escape


def donut(pct: float, tone: str = "", center: str = "", size: str = "") -> str:
    """A circular progress graph. pathLength=100 makes the dash length equal to the percentage."""
    pct = max(0.0, min(100.0, pct))
    arc = f'<circle class="donut-fg {tone}" cx="18" cy="18" r="15.5" pathLength="100" stroke-dasharray="{pct:.1f} 100"/>' if pct else ""
    return f'<div class="donut {size}"><svg viewBox="0 0 36 36" aria-hidden="true"><circle class="donut-bg" cx="18" cy="18" r="15.5"/>{arc}</svg><b>{center}</b></div>'


def quests_html(s, card: bool = True) -> str:
    done = sum(q["have"] >= q["need"] for q in s["quests"])
    rows = ""
    for q in s["quests"]:
        ok = q["have"] >= q["need"]
        action = '<span class="badge green">Done</span>' if ok else f'<a class="quest-go" href="{q["go"]}">Open</a>'
        rows += (f'<li class="quest{" done" if ok else ""}">{donut(100 * q["have"] / q["need"], "green", "&#10003;" if ok else "", "sm")}<div class="quest-main"><span>{e(q["name"])}</span></div><u>{q["have"]} / {q["need"]}</u>{action}</li>')
    note = f'All three done. +{s["bonus"]} XP earned today.' if done == len(s["quests"]) else f'Finish all three today for a +{s["bonus"]} XP bonus.'
    return f'<div class="{"card " if card else ""}quests"><div class="quests-head"><div class="card-label">Daily quests</div><b>{done} / {len(s["quests"])}</b></div><ul>{rows}</ul><p>{note}</p></div>'


def badges_html(s) -> str:
    cards = ""
    for b in sorted(s["badges"], key=lambda b: (b["have"] < b["need"], -b["have"] / b["need"])):
        ok = b["have"] >= b["need"]
        foot = "<u>Earned</u>" if ok else f'<div class="track"><i style="width:{100 * b["have"] // b["need"]}%"></i></div><u>{b["have"]} of {b["need"]}</u>'
        cards += f'<li class="medal{" got" if ok else ""}"><span class="medal-icon {b["icon"]}"></span><b>{e(b["name"])}</b><p>{e(b["how"])}</p>{foot}</li>'
    got = sum(b["have"] >= b["need"] for b in s["badges"])
    return f'<section><div class="card-top"><h2>Badges</h2><span class="muted">{got} of {len(s["badges"])} earned</span></div><ul class="medals">{cards}</ul></section>'


PEOPLE = 20


def people_html(search: str = "") -> str:
    """Who else practices here, most solved first: the top of the list, or the usernames that contain `search`. You are always in it."""
    me = users.current.get()
    if users.is_guest(me):
        return empty("Sign in to see the others", "Find people by username, compare and follow them.", '<a class="cta" href="/login">Sign in</a>')
    search = (search or "").strip()
    if len(search) == 1:
        return '<p class="muted">Type at least 2 letters.</p>'
    pattern = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = db.query("SELECT id, username, avatar, profile FROM users WHERE verified = 1 AND username != '' AND (username LIKE ? ESCAPE '\\' OR id = ?)", pattern, me or 0, shared=True)
    counts = profile._solved_counts()
    rows.sort(key=lambda r: (-counts.get(r["id"], 0), r["username"].lower()))
    best = sorted(counts.values(), reverse=True)
    following = {r["followed"] for r in db.query("SELECT followed FROM follows WHERE follower = ?", me or 0, shared=True)}
    out = ""
    for r in rows[:PEOPLE] + [r for r in rows[PEOPLE:] if r["id"] == me]:
        name, solved = e(r["username"]), counts.get(r["id"], 0)
        action = '<span class="badge">You</span>' if r["id"] == me else (
            f'<button type="button" class="quiet" data-bridge="people_bridge" data-act="follow" data-key="{name}">{"Unfollow" if r["id"] in following else "Follow"}</button>')
        work = json.loads(r["profile"] or "{}").get("work")
        out += (f'<li><div class="person"><a href="/?profile={name}#profile">{name}</a><small>{e(work) if work else ""}</small></div>'
                f'<small class="rank-n">{best.index(solved) + 1 if solved in best else ""}</small>{profile.picture_html(r["username"], r["avatar"])}<small>{solved} solved</small>{action}</li>')
    nobody = '<p class="muted">No one else has that in their username.</p>' if search and not any(r["id"] != me for r in rows) else ""
    return f'{nobody}<ul class="rows people">{out}</ul>'


def page_html() -> tuple:
    """(your side, the people side). Both are drawn at once, so changing sides needs no trip to the server."""
    s = game.state()
    return f'<div class="page achievements">{rank_html()}{quests_html(s)}{badges_html(s)}</div>', people_html()


def get_achievements_ui(demo: gr.Blocks) -> None:
    with gr.Tab("Achievements") as tab:
        with gr.Column(elem_id="achievements_page"):
            gr.HTML('<div class="page-head"><h1>Achievements</h1><p>Everything you do here moves you up. New quests every day.</p></div>')
            gr.Radio(["You", "People"], value="You", interactive=True, show_label=False, container=False, elem_classes=["segmented"], elem_id="achievements_side")
            view = gr.HTML(FAILED, elem_id="side_you")
            with gr.Column(elem_id="side_people"):
                search = gr.Textbox(label="Find someone", placeholder="Username", max_lines=1, elem_id="people_search")
                people = gr.HTML(FAILED)
        bridge = gr.Textbox(show_label=False, container=False, elem_id="people_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="people_bridge_go", elem_classes=["offscreen"])

        def act(message, text):
            profile.follow(json.loads(message)["key"])
            return people_html(text)

        tab.select(page_html, outputs=[view, people])
        search.change(people_html, inputs=[search], outputs=[people], trigger_mode="always_last", show_progress="hidden")
        go.click(act, inputs=[bridge, search], outputs=[people])
