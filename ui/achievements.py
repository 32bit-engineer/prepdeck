"""Achievements tab: rank, today's quests and badges."""

import html

import gradio as gr

from api import game
from ui.quiz import rank_html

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
        action = '<span class="badge green">Done</span>' if ok else f'<a class="quest-go" href="{q["go"]}">Go</a>'
        rows += (f'<li class="quest{" done" if ok else ""}">{donut(100 * q["have"] / q["need"], "green", "&#10003;" if ok else "", "sm")}<div class="quest-main"><span>{e(q["name"])}</span></div><u>{q["have"]} / {q["need"]}</u>{action}</li>')
    note = f'All three done. +{s["bonus"]} XP earned today.' if done == len(s["quests"]) else f'Finish all three today for a +{s["bonus"]} XP bonus.'
    return f'<div class="{"card " if card else ""}quests"><div class="quests-head"><div class="card-label">Daily quests</div><b>{done} / {len(s["quests"])}</b></div><ul>{rows}</ul><p>{note}</p></div>'


def badges_html(s) -> str:
    cards = ""
    for b in sorted(s["badges"], key=lambda b: (b["have"] < b["need"], -b["have"] / b["need"])):
        ok = b["have"] >= b["need"]
        foot = "Unlocked" if ok else f'{b["have"]} / {b["need"]}'
        cards += (f'<li class="medal{" got" if ok else ""}"><span class="medal-icon {b["icon"]}"></span><b>{e(b["name"])}</b><p>{e(b["how"])}</p>'
                  f'<div class="track"><i style="width:{100 * b["have"] // b["need"]}%"></i></div><u>{foot}</u></li>')
    got = sum(b["have"] >= b["need"] for b in s["badges"])
    return (f'<details class="acc"><summary><span>Badges</span><i>{got} of {len(s["badges"])} unlocked</i></summary>'
            f'<ul class="medals">{cards}</ul></details>')


def page_html() -> str:
    s = game.state()
    return f'''<div class="page achievements"><div class="page-head"><h1>Achievements</h1><p>Everything you do here moves you up. Come back tomorrow for new quests.</p></div>
      {rank_html()}{quests_html(s)}{badges_html(s)}</div>'''


def get_achievements_ui(demo: gr.Blocks) -> None:
    with gr.Tab("Achievements") as tab:
        view = gr.HTML()
        tab.select(page_html, outputs=[view])
        demo.load(page_html, outputs=[view])
