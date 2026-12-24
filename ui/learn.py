"""Learn tab: an accordion of topics on the left and the reader on the right."""

import html
import json

import gradio as gr

from api import archive, db, learn, plan, saved
from utils.ui import FAILED, box, empty

e = html.escape
BLURBS = {
    "playbook": "Walk in with a plan for every minute of the round.",
    "solid": "The five principles behind designs that survive change.",
    "creational": "How objects get made without hard-wiring their classes.",
    "structural": "How classes and objects fit together into larger shapes.",
    "behavioral": "How objects talk to each other and share work.",
    "architecture": "How whole services and systems are organized.",
    "system-design": "Full designs worked through, from requirements to scaling.",
}


def _button(key: str, title: str, cls: str, current: bool = False) -> str:
    here = ' aria-current="true"' if current else ""
    return f'<button type="button" class="{cls}"{here} data-bridge="learn_bridge" data-act="open" data-key="{e(key)}">{e(title)}</button>'


def read_keys() -> set:
    return {r["key"] for r in db.query("SELECT DISTINCT key FROM activity WHERE kind = 'read'")}


def head_html() -> str:
    read = read_keys()
    keys = [f"{cat}/{s}" for cat, _, _, topics in learn.CATALOG for s, _ in topics]
    return f'<div class="page"><div class="page-head"><h1>Learn</h1><p>{len(keys)} short reads for your interviews. {sum(k in read for k in keys)} read.</p></div></div>'


def intro_html() -> str:
    """Shown beside the topic menu until a topic is open: the next unread one, and what each group is about."""
    read = read_keys()
    topics = [(f"{cat}/{s}", title, label) for cat, label, _, group in learn.CATALOG for s, title in group]
    nxt = next((t for t in topics if t[0] not in read), None)
    if not nxt:
        return '<div class="page"><section class="card learn-next"><div><h2>You have read everything</h2><p>Open any topic to read it again.</p></div></section></div>'
    return (f'<div class="page"><section class="card learn-next"><div><small>{"Continue" if read else "Start here"}</small><h2>{e(nxt[1])}</h2><p>{e(nxt[2])}</p></div>'
            f'<button type="button" class="primary" data-bridge="learn_bridge" data-act="open" data-key="{nxt[0]}">Read</button></section>{_sections_html(read)}</div>')


def _sections_html(read: set) -> str:
    """A card per category with the topic to read next in it, so the page beside the menu is not empty."""
    cards = ""
    for cat, label, _, topics in learn.CATALOG:
        done = sum(f"{cat}/{s}" in read for s, _ in topics)
        slug, title = next(((s, t) for s, t in topics if f"{cat}/{s}" not in read), topics[0])
        cards += (f'<section class="card"><div class="card-top"><h2>{e(label)}</h2><small class="muted">{done} of {len(topics)} read</small></div>'
                  f'<div class="track"><i style="width:{100 * done // len(topics)}%"></i></div><p>{e(BLURBS.get(cat, ""))}</p>'
                  f'{_button(f"{cat}/{slug}", f"Read again: {title}" if done == len(topics) else title, "secondary")}</section>')
    return f'<div class="learn-grid">{cards}</div>'


def menu_html(selected: str = "") -> str:
    """Every category is an accordion of its topics; the open topic's category stays open."""
    read = read_keys()
    out = ['<nav class="learn-menu" aria-label="Topics">']
    for cat, label, _, topics in learn.CATALOG:
        done = sum(f"{cat}/{s}" in read for s, _ in topics)
        items = "".join(_button(f"{cat}/{s}", t, "read" if f"{cat}/{s}" in read else "", f"{cat}/{s}" == selected) for s, t in topics)
        out.append(f'<details{" open" if selected.startswith(cat + "/") else ""}><summary><span>{e(label)}<small>{e(BLURBS.get(cat, ""))}</small></span><i>{done}/{len(topics)}</i></summary>{items}</details>')
    return "".join(out) + '<p class="none" hidden>No topic with that name.</p></nav>'


def show(message: str):
    """Outputs: current key, page head, menu, reader, the buttons above it, save button."""
    try:
        m = json.loads(message)
        key = str(m["key"])
    except (ValueError, KeyError, TypeError):
        return [gr.update()] * 6
    if m.get("act") == "home":
        return "", head_html(), menu_html(), intro_html(), box(), gr.update()
    try:
        body = archive.reader(learn.page(key))
        plan.log("read", key)
    except archive.ArchiveError as err:
        body = empty("That did not load", str(err), _button(key, "Try again", "secondary"))
    return key, head_html(), menu_html(key), f'<div class="topic-open" data-topic="{e(key)}">{body}</div>', box(True), save_label(key)


def save_label(key: str):
    return gr.update(value="Remove from Saved" if key in saved.keys("topic") else "Save topic")


def save(key: str):
    """Save the open topic, or take it out again."""
    row = next((r for r in saved.listing("topic") if r["key"] == key), None)
    if row:
        saved.remove(row["id"])
    gr.Info("Removed from Saved." if row else saved.add_topic(key), duration=4)
    return save_label(key)


def refresh(key: str):
    """Coming back to the tab: the read counts may have changed, and with no topic open the next one is on show."""
    return head_html(), menu_html(key), gr.update() if key else intro_html(), save_label(key)


def get_learn_ui() -> None:
    with gr.Tab("Learn") as tab, gr.Column(elem_id="learn_page"):
        current = gr.State("")
        bridge = gr.Textbox(show_label=False, container=False, elem_id="learn_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="learn_bridge_go", elem_classes=["offscreen"])
        head = gr.HTML('<div class="page"><div class="page-head"><h1>Learn</h1><p>Short reads for your interviews.</p></div></div>')
        gr.HTML('<label class="field" id="learn_search"><span>Find a topic</span><input type="search" placeholder="Strategy, web crawler ..." autocomplete="off"></label>')
        with gr.Row(elem_id="learn_cols"):
            with gr.Column(scale=0, min_width=0):
                menu = gr.HTML()
            with gr.Column(scale=1, min_width=0):
                with gr.Row(elem_id="topic_bar", elem_classes=["off"]) as actions:
                    gr.HTML('<button type="button" class="back" data-bridge="learn_bridge" data-act="home" data-key="">Back to topics</button>')
                    save_btn = gr.Button("Save topic", size="sm", scale=0, min_width=0)
                view = gr.HTML(FAILED)
        go.click(show, inputs=[bridge], outputs=[current, head, menu, view, actions, save_btn])
        tab.select(refresh, inputs=[current], outputs=[head, menu, view, save_btn])
        save_btn.click(save, inputs=[current], outputs=[save_btn])
