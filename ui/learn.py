"""Learn tab: every topic by section, with the one to read next on top. A topic opens in the list's place (ui/reader.py)."""

import html
import json

import gradio as gr

from api import archive, db, learn, plan, reading, saved
from ui import reader
from ui.history import highlight
from utils.ui import FAILED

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
TOPICS = [(f"{cat}/{slug}", title, label) for cat, label, _, topics in learn.CATALOG for slug, title in topics]


def read_keys() -> set:
    return {r["key"] for r in db.query("SELECT DISTINCT key FROM activity WHERE kind = 'read'")}


def home_html() -> str:
    """The next unread topic, and under it every section with all of its topics."""
    read = read_keys()
    done = sum(key in read for key, _, _ in TOPICS)
    nxt = next((t for t in TOPICS if t[0] not in read), None)
    what = (f'<div><small>{"Continue" if done else "Start here"}</small><h2>{e(nxt[1])}</h2><p>{e(nxt[2])}</p></div>' if nxt
            else "<div><h2>You have read everything</h2><p>Open any topic to read it again.</p></div>")
    lead = (f'<section class="card lead">{what}<div class="lead-side"><p>{done} of {len(TOPICS)} read</p><div class="track"><i style="width:{100 * done // len(TOPICS)}%"></i></div></div>'
            + (f'<a class="primary" href="#learn/{nxt[0]}">Read</a>' if nxt else "") + "</section>")
    sections = ""
    for cat, label, _, topics in learn.CATALOG:
        rows = "".join(f'<li><a href="#learn/{cat}/{slug}">{reader.tick(f"{cat}/{slug}" in read)}<b>{e(title)}</b></a></li>' for slug, title in topics)
        sections += (f'<section class="card"><div class="card-top"><h2>{e(label)}</h2><small>{sum(f"{cat}/{slug}" in read for slug, _ in topics)} of {len(topics)}</small></div>'
                     f'<p>{e(BLURBS.get(cat, ""))}</p><ul>{rows}</ul></section>')
    return f'<div class="page learn-home">{lead}<div class="syllabus">{sections}</div><p class="none" hidden>No topic with that name.</p></div>'


def topic_html(key: str) -> str:
    """The page one topic is read on."""
    at = next(i for i, t in enumerate(TOPICS) if t[0] == key)
    _, title, label = TOPICS[at]
    group = [t for t in TOPICS if t[2] == label]
    a = {"html": "", "outline": (), "words": 0}
    try:
        a = reading.article(learn.page(key), title, whole=True, code=highlight)
        body = a["html"]
        plan.log("read", key)
    except archive.ArchiveError as err:
        body = reader.nothing("That did not load", str(err), '<button type="button" class="primary" data-ask-again>Try again</button>')
    save_ = (f'<div class="read-acts"><button type="button" class="quiet topic-save" data-bridge="topic_save" data-act="save" data-key="{e(key)}"><span>Save topic</span><span>Remove from Saved</span></button></div>')
    link, read = lambda t: (f"#learn/{t[0]}", t[1]), read_keys()
    return reader.page(key, ("#learn", "Learn"), title, body, source=f"{label}, {group.index(TOPICS[at]) + 1} of {len(group)}", line=reader.minutes(a["words"]) if a["words"] else "", outline=a["outline"], acts=save_,
                       others=(label, [(*link(t), t[0] in read) for t in group]), before=link(TOPICS[at - 1]) if at else None, after=link(TOPICS[at + 1]) if at + 1 < len(TOPICS) else None)


def show(message: str):
    """Outputs: current key, the list, what is read, the mark of a saved topic."""
    try:
        key = str(json.loads(message)["key"])
    except (ValueError, KeyError, TypeError):
        key = ""
    if not learn.title_of(key):
        gr.Info("That topic does not exist.", duration=4)
        return "", gr.skip(), reader.gone(), ""
    view = topic_html(key)
    return key, home_html(), view, saved_mark(key)


def saved_mark(key: str) -> str:
    """Whether the open topic is in Saved. The words on its button follow from it (style.css), so the article is not drawn again."""
    return "<i data-saved></i>" if key in saved.keys("topic") else ""


def save(message: str) -> str:
    """Save the open topic, or take it out again."""
    try:
        key = str(json.loads(message)["key"])
    except (ValueError, KeyError, TypeError):
        return gr.skip()
    row = next((r for r in saved.listing("topic") if r["key"] == key), None)
    if row:
        saved.remove(row["id"])
    gr.Info("Removed from Saved." if row else saved.add_topic(key), duration=4)
    return saved_mark(key)


def refresh(key: str):
    """Coming back to the tab: a quiz or the plan may have changed what counts as read, and Saved what is saved."""
    return home_html(), saved_mark(key)


def get_learn_ui() -> None:
    with gr.Tab("Learn") as tab, gr.Column(elem_id="learn_page"):
        current = gr.State("")
        bridge = gr.Textbox(show_label=False, container=False, elem_id="learn_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="learn_bridge_go", elem_classes=["offscreen"])
        save_bridge = gr.Textbox(show_label=False, container=False, elem_id="topic_save", elem_classes=["offscreen"])
        save_go = gr.Button(elem_id="topic_save_go", elem_classes=["offscreen"])
        mark = gr.HTML(elem_id="topic_mark", elem_classes=["offscreen"])
        gr.HTML('<div class="page"><div class="page-head"><h1>Learn</h1><p>Short reads for your interviews, from the first five minutes to whole system designs.</p>'
                '<div class="page-acts"><label class="field" id="learn_search"><input type="search" placeholder="Find a topic" aria-label="Find a topic" autocomplete="off"></label></div></div></div>')
        home = gr.HTML(FAILED, apply_default_css=False)
        view = reader.slot("learn", "Learn")
        go.click(show, inputs=[bridge], outputs=[current, home, view, mark])
        tab.select(refresh, inputs=[current], outputs=[home, mark])
        save_go.click(save, inputs=[save_bridge], outputs=[mark])
