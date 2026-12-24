"""Saved tab: bookmarked posts (readable offline), problems and Learn topics."""

import html
import json
import zlib
from urllib.parse import urlsplit

import gradio as gr
from starlette.responses import Response
from starlette.routing import Route

from api import archive, db, feed, learn, saved
from ui.dashboard import ago
from utils.ui import FAILED, empty

KINDS = {"Blogs and experiences": "post", "Problems": "problem", "Topics": "topic"}
EMPTY = {  # (title, what to do, where, the link's words)
    "post": ("No saved posts", "Press Save on any post on the Dashboard. The full text is kept, so you can read it offline.", "#dashboard", "Browse posts"),
    "problem": ("No saved problems", "Press Save problem while you practice, or on a problem in History.", "#problems", "Find a problem"),
    "topic": ("No saved topics", "Press Save topic on any page in Learn.", "#learn", "Open Learn"),
}


def about(r) -> str:
    """The line above a title: where a post is from, what a problem is about."""
    if r["kind"] == "post":
        return (urlsplit(r["url"] or "").hostname or "Post").removeprefix("www.")
    p = db.get_problem(int(r["key"])) if r["kind"] == "problem" and r["key"].isdigit() else None
    return f"{p['difficulty']}, {p['topic']}" if p else "Problem" if r["kind"] == "problem" else "Topic"


def list_html(kind: str, current: int = 0) -> str:
    rows = saved.listing(kind)
    if not rows:
        title, what, where, go = EMPTY[kind]
        return empty(title, what, f'<a class="primary" href="{where}">{go}</a>')
    out = []
    for r in rows:
        meta = [ago(r["created"])]
        if kind == "post":
            meta.append(f"full text, {max(1, r['size'] // 1024)} KB" if r["size"] else "fetching the text" if saved.fetching(r["key"]) else "link only")
        here = ' aria-current="true"' if r["id"] == current else ""
        out.append(
            f'<div class="saved-row {kind}"><button type="button" class="open"{here} data-bridge="saved_bridge" data-act="open" data-key="{r["id"]}">'
            f'<em>{html.escape(about({**r, "kind": kind}))}</em><b>{html.escape(r["title"])}</b></button>'
            f'<div class="saved-foot"><span>{html.escape(", ".join(meta))}</span>'
            f'<button type="button" class="remove" data-bridge="saved_bridge" data-act="remove" data-key="{r["id"]}" data-confirm="Click again to remove">Remove</button></div></div>'
        )
    return f'<div class="saved-list">{"".join(out)}</div>'


def detail_html(row) -> str:
    url = feed.web_url(row["url"]) if row["kind"] == "post" else ""
    bar = (
        '<div class="saved-bar">'
        f'<button type="button" class="back" data-bridge="saved_bridge" data-act="close" data-key="{row["id"]}">Back to saved</button>'
        + (f'<a class="secondary sm" href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">Open the original</a>' if url else "")
        + f'<button type="button" class="secondary sm close" data-bridge="saved_bridge" data-act="close" data-key="{row["id"]}">Close</button></div>'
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
        solve = f'<p class="page solve"><a class="primary" data-load href="/?retry={p["id"]}#interview">Solve this problem</a></p>'
        return bar + solve + archive.reader(archive.markdown_page(p["statement"]))
    if row["page"]:
        try:
            archive.unpack(row["page"])
            return bar + archive.reader(src=f"/saved/{row['id']}")
        except (OSError, EOFError, ValueError, zlib.error):  # a damaged copy
            return bar + '<p class="empty">This copy cannot be opened. Open the original instead.</p>'
    if saved.fetch_again(row["key"]):
        return bar + '<p class="empty">The text is still being fetched. Open this again in a moment.</p>'
    return bar + '<p class="empty">Only the link could be saved for this one.</p>'


def article(request) -> Response:
    """The text of one of your own saved posts. It is a foreign page: the headers keep it without scripts, forms and this site's cookies wherever it is opened."""
    row = saved.get(db.sane_id(request.path_params["id"]))
    try:
        page = archive.restyle(archive.unpack(row["page"]))
    except (TypeError, OSError, EOFError, ValueError, zlib.error):  # no such post, no text, or a damaged copy
        return Response("This copy cannot be opened.", 404)
    if request.query_params.get("theme") == "light":
        page = page.replace("<html", '<html data-theme="light"', 1)
    tag = f'"{zlib.crc32(page.encode())}"'
    # no-cache: kept by the browser, but asked for again each time, because the same number is another post in another account
    headers = {"ETag": tag, "Cache-Control": "private, no-cache", "Content-Security-Policy": f"sandbox {archive.SANDBOX}; script-src 'none'; object-src 'none'; form-action 'none'; frame-ancestors 'self'"}
    return Response(status_code=304, headers=headers) if request.headers.get("if-none-match") == tag else Response(page, headers=headers, media_type="text/html")


routes = [Route("/saved/{id:int}", article)]


def get_saved_ui() -> None:
    with gr.Tab("Saved") as tab, gr.Column(elem_id="saved_page"):
        gr.HTML('<div class="page"><div class="page-head"><h1>Saved</h1><p>Posts, problems and topics you want to come back to.</p></div></div>')
        kind = gr.Radio(list(KINDS), value=next(iter(KINDS)), show_label=False, container=False, elem_classes=["segmented"])
        bridge = gr.Textbox(show_label=False, container=False, elem_id="saved_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="saved_bridge_go", elem_classes=["offscreen"])
        with gr.Row(elem_id="saved_cols"):
            with gr.Column(scale=0, min_width=320):
                items = gr.HTML(FAILED)
            with gr.Column(scale=1):
                view = gr.HTML()

        def refresh(label):
            return list_html(KINDS[label]), ""

        def visit(label):
            """Opens on a tab that has something in it, when there is one."""
            label = next((k for k in (label, *KINDS) if saved.listing(KINDS[k])), label)
            return label, *refresh(label)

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
                gr.Info("Removed from Saved.", duration=4)
                return refresh(label)
            if m.get("act") == "close":
                return list_html(KINDS[label]), ""
            return list_html(KINDS[label], row["id"]), detail_html(row)

        tab.select(visit, inputs=[kind], outputs=[kind, items, view])
        kind.input(refresh, inputs=[kind], outputs=[items, view])
        go.click(act, inputs=[bridge, kind], outputs=[items, view])
