"""Saved tab: bookmarked posts (readable offline), problems and Learn topics."""

import html
import json

import gradio as gr

from api import archive, db, feed, learn, saved
from ui.dashboard import ago

KINDS = {"Blogs and experiences": "post", "Problems": "problem", "Topics": "topic"}
EMPTY = {
    "post": "Nothing saved yet. Click Save on any post on the Dashboard.",
    "problem": "Nothing saved yet. Click Save problem on a problem in History or during an interview.",
    "topic": "Nothing saved yet. Click Save topic on any page in Learn.",
}


def list_html(kind: str) -> str:
    rows = saved.listing(kind)
    if not rows:
        return f'<p class="empty">{EMPTY[kind]}</p>'
    out = []
    for r in rows:
        meta = [ago(r["created"])]
        if kind == "post":
            meta.append(f"full text, {max(1, r['size'] // 1024)} KB" if r["size"] else "link only")
        out.append(
            f'<div class="saved-row"><button type="button" class="open" data-bridge="saved_bridge" data-act="open" data-key="{r["id"]}">'
            f'<b>{html.escape(r["title"])}</b><span>{html.escape(" · ".join(meta))}</span></button>'
            f'<button type="button" class="remove" data-bridge="saved_bridge" data-act="remove" data-key="{r["id"]}" data-confirm="Click again to remove">Remove</button></div>'
        )
    return f'<div class="saved-list">{"".join(out)}</div>'


def detail_html(row) -> str:
    url = feed.web_url(row["url"]) if row["kind"] == "post" else ""
    bar = (
        '<div class="saved-bar">'
        + (f'<a href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">Open the original</a>' if url else "<span></span>")
        + f'<button type="button" class="close" aria-label="Close" data-bridge="saved_bridge" data-act="close" data-key="{row["id"]}">Close ×</button></div>'
    )
    if row["kind"] == "topic":
        try:
            return bar + archive.reader(learn.page(row["key"]))
        except archive.ArchiveError as e:
            return bar + f'<p class="empty">{html.escape(str(e))}</p>'
    if row["kind"] == "problem":
        p = db.get_problem(int(row["key"]))
        if not p:
            return bar + '<p class="empty">This problem is no longer in your history.</p>'
        solve = f'<p><a class="cta" href="/?retry={p["id"]}#interview">Solve this problem</a></p>'
        return bar + solve + archive.reader(archive.markdown_page(p["statement"]))
    if row["page"]:
        return bar + archive.reader(archive.unpack(row["page"]))
    return bar + '<p class="empty">Only the link could be saved for this one.</p>'


def get_saved_ui() -> None:
    with gr.Tab("Saved") as tab:
        gr.HTML('<div class="page"><div class="page-head"><h1>Saved</h1><p>Posts, problems and topics you want to come back to.</p></div></div>')
        kind = gr.Radio(list(KINDS), value=next(iter(KINDS)), show_label=False, container=False, elem_classes=["segmented"])
        bridge = gr.Textbox(show_label=False, container=False, elem_id="saved_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="saved_bridge_go", elem_classes=["offscreen"])
        with gr.Row(elem_id="saved_cols"):
            with gr.Column(scale=0, min_width=320):
                items = gr.HTML()
            with gr.Column(scale=1):
                view = gr.HTML()

        def refresh(label):
            return list_html(KINDS[label]), ""

        def act(message, label):
            try:
                m = json.loads(message)
                row = saved.get(int(m["key"]))
            except (ValueError, KeyError, TypeError):
                return gr.update(), gr.update()
            if not row:
                return refresh(label)
            if m.get("act") == "remove":
                saved.remove(row["id"])
                return refresh(label)
            if m.get("act") == "close":
                return gr.update(), ""
            return gr.update(), detail_html(row)

        tab.select(refresh, inputs=[kind], outputs=[items, view])
        kind.input(refresh, inputs=[kind], outputs=[items, view])
        go.click(act, inputs=[bridge, kind], outputs=[items, view])
