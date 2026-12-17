"""Learn tab: a page of topic cards, and a reader with a topic menu once one is opened."""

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


def home_html() -> str:
    """One card per category, all the same shape. A card opens the first topic you have not read yet; the reader's menu lists the rest."""
    read = {r["key"] for r in db.query("SELECT DISTINCT key FROM activity WHERE kind = 'read'")}
    cards, done_all, total_all = [], 0, 0
    for cat, label, _, topics in learn.CATALOG:
        keys = [f"{cat}/{s}" for s, _ in topics]
        done = sum(k in read for k in keys)
        done_all, total_all = done_all + done, total_all + len(keys)
        first = next((k for k in keys if k not in read), keys[0])
        cards.append(f'''<button type="button" class="topic-card" data-bridge="learn_bridge" data-act="open" data-key="{first}">
          <h3>{e(label)}</h3><p>{e(BLURBS.get(cat, ""))}</p>
          <div class="topic-progress"><div class="track"><i style="width:{100 * done / len(keys):.0f}%"></i></div><span>{done} of {len(keys)} read</span></div></button>''')
    return f'''<div class="page"><div class="page-head split"><div><h1>Learn</h1><p>Interview playbook, design principles, patterns and worked system designs, with industry examples.</p></div>
      <div class="learn-total"><b>{done_all}</b><span>of {total_all} topics read</span></div></div><div class="topic-grid">{"".join(cards)}</div></div>'''


def menu_html(selected: str = "") -> str:
    out = ['<nav class="learn-menu" aria-label="Topics"><button type="button" class="back" data-bridge="learn_bridge" data-act="home" data-key="">All topics</button>']
    for cat, label, _, topics in learn.CATALOG:
        items = "".join(_button(f"{cat}/{s}", t, "on" if f"{cat}/{s}" == selected else "") for s, t in topics)
        out.append(f'<details{" open" if selected.startswith(cat + "/") else ""}><summary>{e(label)}<i>{len(topics)}</i></summary>{items}</details>')
    return "".join(out) + "</nav>"


def show(message: str):
    """Outputs: current key, menu, reader, save button, home page, reader row."""
    nothing = [gr.update()] * 6
    try:
        m = json.loads(message)
        key, act = m["key"], m.get("act")
    except (ValueError, KeyError, TypeError):
        return nothing
    if act == "home":
        return "", menu_html(), "", gr.update(interactive=False), gr.update(value=home_html(), visible=True), gr.update(visible=False)
    try:
        body = archive.reader(learn.page(key))
        plan.log("read", key)
    except archive.ArchiveError as err:
        body = f'<p class="empty">{e(str(err))}</p>'
    return key, menu_html(key), body, gr.update(interactive=bool(learn.title_of(key))), gr.update(visible=False), gr.update(visible=True)


def get_learn_ui() -> None:
    with gr.Tab("Learn") as tab:
        current = gr.State("")
        bridge = gr.Textbox(show_label=False, container=False, elem_id="learn_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="learn_bridge_go", elem_classes=["offscreen"])
        home = gr.HTML(home_html())
        with gr.Row(elem_id="learn_cols", visible=False) as reader:
            with gr.Column(scale=0, min_width=270):
                menu = gr.HTML(menu_html())
            with gr.Column(scale=1):
                with gr.Row(elem_classes=["action-row"]):
                    save_btn = gr.Button("Save topic", size="sm", interactive=False, scale=0, min_width=130)
                view = gr.HTML()
        go.click(show, inputs=[bridge], outputs=[current, menu, view, save_btn, home, reader])
        tab.select(home_html, outputs=[home])

        def save(key):
            gr.Info(saved.add_topic(key))

        save_btn.click(save, inputs=[current])
