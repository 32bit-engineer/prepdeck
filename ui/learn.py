"""Learn tab: an accordion of topics on the left and the reader on the right."""

import html
import json

import gradio as gr

from api import archive, db, learn, plan, saved

e = html.escape
BLURBS = {
    "playbook": "Walk in with a plan for every minute of the round.",
    "solid": "The five principles behind designs that survive change.",
    "creational": "How objects get made without hard-wiring their classes.",
    "structural": "How classes and objects fit together into larger shapes.",
    "behavioral": "How objects talk to each other and share work.",
    "architecture": "How whole services and systems are organised.",
    "system-design": "Full designs worked through, from requirements to scaling.",
}


def _button(key: str, title: str, cls: str) -> str:
    return f'<button type="button" class="{cls}" data-bridge="learn_bridge" data-act="open" data-key="{key}">{e(title)}</button>'


def read_keys() -> set:
    return {r["key"] for r in db.query("SELECT DISTINCT key FROM activity WHERE kind = 'read'")}


def intro_html() -> str:
    """Shown beside the topic menu until a topic is open: your total, and a way into the next unread one."""
    read = read_keys()
    keys = [f"{cat}/{s}" for cat, _, _, topics in learn.CATALOG for s, _ in topics]
    done = sum(k in read for k in keys)
    nxt = next((k for k in keys if k not in read), None)
    go = f'<button type="button" class="primary" data-bridge="learn_bridge" data-act="open" data-key="{nxt}">Read {e(learn.title_of(nxt))}</button>' if nxt else ""
    return f'''<div class="page"><div class="page-head"><h1>Learn</h1><p>Interview playbook, design principles, patterns and worked system designs, with industry examples. Pick a topic from the list.</p></div>
      <div class="learn-total"><b>{done}</b><span>of {len(keys)} topics read</span></div>{go}</div>'''


def menu_html(selected: str = "") -> str:
    """Every category is an accordion of its topics; the open topic's category stays open."""
    read = read_keys()
    # on a narrow screen the list comes first, so the page title goes above it (the one beside the list is hidden there)
    out = ['<div class="page learn-narrow-head"><div class="page-head"><h1>Learn</h1><p>Interview playbook, design principles, patterns and worked system designs. Pick a topic.</p></div></div>',
           '<nav class="learn-menu" aria-label="Topics">']
    for cat, label, _, topics in learn.CATALOG:
        done = sum(f"{cat}/{s}" in read for s, _ in topics)
        items = "".join(_button(f"{cat}/{s}", t, ("on " if f"{cat}/{s}" == selected else "") + ("read" if f"{cat}/{s}" in read else "")) for s, t in topics)
        out.append(f'<details{" open" if selected.startswith(cat + "/") else ""}><summary><span>{e(label)}<small>{e(BLURBS.get(cat, ""))}</small></span><i>{done} / {len(topics)}</i></summary>{items}</details>')
    return "".join(out) + "</nav>"


def show(message: str):
    """Outputs: current key, menu, reader, save button."""
    nothing = [gr.update()] * 4
    try:
        m = json.loads(message)
        key = m["key"]
    except (ValueError, KeyError, TypeError):
        return nothing
    try:
        body = archive.reader(learn.page(key))
        plan.log("read", key)
    except archive.ArchiveError as err:
        body = f'<p class="empty">{e(str(err))}</p>'
    return key, menu_html(key), body, gr.update(interactive=bool(learn.title_of(key)))


def refresh(key: str):
    """Coming back to the tab: the read counts may have changed, and with no topic open the total is on show."""
    return menu_html(key), gr.update() if key else intro_html()


def get_learn_ui() -> None:
    with gr.Tab("Learn") as tab:
        current = gr.State("")
        bridge = gr.Textbox(show_label=False, container=False, elem_id="learn_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="learn_bridge_go", elem_classes=["offscreen"])
        with gr.Row(elem_id="learn_cols"):
            with gr.Column(scale=0, min_width=300):
                menu = gr.HTML(menu_html())
            with gr.Column(scale=1):
                view = gr.HTML(intro_html())
                with gr.Row(elem_classes=["action-row"]):
                    save_btn = gr.Button("Save topic", size="sm", interactive=False, scale=0, min_width=130)
        go.click(show, inputs=[bridge], outputs=[current, menu, view, save_btn])
        tab.select(refresh, inputs=[current], outputs=[menu, view])

        def save(key):
            gr.Info(saved.add_topic(key))

        save_btn.click(save, inputs=[current])
