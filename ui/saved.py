"""Saved tab: bookmarked posts (readable offline), problems and Learn topics."""

import html
import json
import zlib
from urllib.parse import urlsplit

import gradio as gr
from starlette.responses import Response
from starlette.routing import Route

from api import archive, db, feed, learn, reading, saved
from ui import reader
from ui.dashboard import ago
from ui.history import highlight
from ui.learn import BLURBS
from utils.ui import FAILED, empty

e = html.escape
KINDS = {"Blogs and experiences": "post", "Problems": "problem", "Topics": "topic"}
EMPTY = {  # (title, what to do, where, the link's words)
    "post": ("No saved posts", "Press Save on any post on the Dashboard. The full text is kept, so you can read it offline.", "#dashboard", "Browse posts"),
    "problem": ("No saved problems", "Press Save problem while you practice, or on a problem in History.", "#problems", "Find a problem"),
    "topic": ("No saved topics", "Press Save topic on any page in Learn.", "#learn", "Open Learn"),
}
THIN = 40  # words: with fewer there is no article on the page
BROKEN = (OSError, EOFError, ValueError, zlib.error)  # what a damaged copy raises


def about(kind: str, r) -> tuple:
    """(where it is from, its first words, how long it takes) for a card and for the top of its page."""
    if kind == "post":
        words = r["excerpt"] or ("" if r["size"] else "Its text is on the way." if saved.fetching(r["key"]) else "Only the link was saved.")
        return (urlsplit(r["url"] or "").hostname or "Post").removeprefix("www."), words, reader.minutes(r["words"]) if (r["words"] or 0) >= THIN else ""
    if kind == "topic":
        section = next(((label, BLURBS.get(cat, "")) for cat, label, _, _ in learn.CATALOG if r["key"].startswith(cat + "/")), ("Topic", ""))
        return *section, ""
    p = db.get_problem(r["key"])
    return (f"{p['difficulty']}, {p['topic']}", statement(p)["excerpt"], "") if p else ("Problem", "", "")


def statement(p) -> dict:
    return reading.article(archive.markdown_page(p["statement"]), p["title"], whole=True, code=highlight)


def line(long: str, created: float) -> str:
    return f"{long}, saved {ago(created)}" if long else f"Saved {ago(created)}"


def list_html(kind: str) -> str:
    rows = saved.listing(kind)
    if not rows:
        title, what, where, go = EMPTY[kind]
        return empty(title, what, f'<a class="primary" href="{where}">{go}</a>')
    out = []
    for r in rows:
        source, words, long = about(kind, r)
        out.append(
            f'<li class="kept"><small>{e(source)}</small><h2 id="kept-{r["id"]}"><a href="#saved/{r["id"]}"><b>{e(r["title"])}</b></a></h2>' + (f"<p>{e(words)}</p>" if words else "")
            + f'<div class="kept-foot"><span>{e(line(long, r["created"]))}</span><button type="button" class="quiet" aria-describedby="kept-{r["id"]}" data-bridge="saved_bridge" data-act="remove" data-key="{r["id"]}" data-confirm="Click again to remove" data-ask="Remove from Saved?">Remove</button></div></li>'
        )
    return f'<ul class="shelf">{"".join(out)}</ul>'


def detail_html(row) -> str:
    """The page one saved thing is read on."""
    kind, sid = row["kind"], row["id"]
    shelf = [(f"#saved/{r['id']}", r["title"]) for r in saved.listing(kind)]
    at = next((i for i, (href, _) in enumerate(shelf) if href == f"#saved/{sid}"), 0)
    near = shelf[max(0, at - 2):][:8]  # this one is among the first: beside the outline there is room for five (style.css)
    source, _, long = about(kind, {**row, "size": len(row["page"] or b"")})
    url = feed.web_url(row["url"]) if kind == "post" else ""
    body, more = "", {}

    def original(cls):
        return f'<a class="{cls}" href="{e(url)}" target="_blank" rel="noopener noreferrer">Open the original</a>' if url else ""

    def text(a, **rest):
        return a["html"], {"outline": a["outline"], "line": line(long or reader.minutes(a["words"]), row["created"]), **rest}

    if kind == "topic":
        try:
            body, more = text(reading.article(learn.page(row["key"]), row["title"], whole=True, code=highlight))
        except archive.ArchiveError as err:
            body = reader.nothing("That did not load", str(err))
    elif kind == "problem":
        p = db.get_problem(row["key"])
        if p:
            body, more = text(statement(p), line=line("", row["created"]), lead=f'<div class="page"><a class="primary" data-load href="/?retry={p["id"]}#interview">Solve this problem</a></div>')
        else:
            body = reader.nothing("This problem is gone", "It is no longer in your history.")
    elif row["page"]:
        try:
            page = archive.unpack(row["page"])
            ours = archive.READER_CSS in page  # written in markdown: nothing but the text
            a = reading.article(page, row["title"], row["url"] or "", whole=ours, image=lambda data: f"/saved/{sid}/img/{reading.picture_key(data)}", code=highlight)
            if a["words"] < THIN and "<img" not in a["html"]:
                body = reader.nothing("This page could not be turned into an article", "It was saved as it is, with its own look.", f'<a class="primary" href="/saved/{sid}" target="_blank">Open the saved page</a>')
            else:
                body, more = text(a, end="" if ours else f'<p class="read-note">Something missing? <a href="/saved/{sid}" target="_blank">Open the page as it was saved</a>.</p>')
        except BROKEN:
            body = reader.nothing("This copy cannot be opened", "It is damaged. The original may still be there.", original("primary"))
    elif saved.fetch_again(row["key"]):
        body, more = reader.nothing("Getting the text", "This page opens by itself as soon as it is here."), {"again": True}
    else:
        body = reader.nothing("Only the link was saved", "The text of this page could not be copied.", original("primary"))
    acts = (f'<div class="read-acts">{original("quiet")}'
            f'<button type="button" class="quiet" data-bridge="saved_bridge" data-act="remove" data-key="{sid}" data-confirm="Click again to remove" data-ask="Remove from Saved?">Remove</button></div>')
    return reader.page(sid, ("#saved", "Saved"), row["title"], body, **{
        "source": source, "line": line(long, row["created"]), "acts": acts, "others": ("More in Saved", [(*s, None) for s in near]) if len(shelf) > 1 else ("", ()),
        "before": shelf[at - 1] if at else None, "after": shelf[at + 1] if at + 1 < len(shelf) else None, **more})


def article(request) -> Response:
    """One of your own saved posts with the look of its site. It is a foreign page: the headers keep it without scripts, forms and this site's cookies wherever it is opened."""
    row = saved.get(db.sane_id(request.path_params["id"]))
    try:
        page = archive.unpack(row["page"])
    except (TypeError, *BROKEN):  # no such post, no text, or a damaged copy
        return Response("This copy cannot be opened.", 404)
    tag = f'"{zlib.crc32(page.encode())}"'
    # no-cache: kept by the browser, but asked for again each time, because the same number is another post in another account
    headers = {"ETag": tag, "Cache-Control": "private, no-cache", "Content-Security-Policy": f"sandbox {archive.SANDBOX}; script-src 'none'; object-src 'none'; form-action 'none'; frame-ancestors 'self'"}
    return Response(status_code=304, headers=headers) if request.headers.get("if-none-match") == tag else Response(page, headers=headers, media_type="text/html")


def picture(request) -> Response:
    """A picture inside a saved post. The address names its content, so it may be kept for good. Opened by itself it can do nothing: a drawing (svg) may hold a script."""
    row = saved.get(db.sane_id(request.path_params["id"]))
    try:
        found = reading.picture(archive.unpack(row["page"]), request.path_params["key"])
    except (TypeError, *BROKEN):
        found = None
    if not found:
        return Response("No such picture.", 404)
    return Response(found[0], media_type=found[1], headers={"Cache-Control": "private, max-age=31536000, immutable", "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'"})


routes = [Route("/saved/{id:int}", article), Route("/saved/{id:int}/img/{key}", picture)]


def get_saved_ui() -> None:
    with gr.Tab("Saved") as tab, gr.Column(elem_id="saved_page"):
        gr.HTML('<div class="page"><div class="page-head"><h1>Saved</h1><p>Posts, problems and topics you want to come back to.</p></div></div>')
        kind = gr.Radio(list(KINDS), value=next(iter(KINDS)), show_label=False, container=False, elem_classes=["segmented"])
        bridge = gr.Textbox(show_label=False, container=False, elem_id="saved_bridge", elem_classes=["offscreen"])
        go = gr.Button(elem_id="saved_bridge_go", elem_classes=["offscreen"])
        items = gr.HTML(FAILED, apply_default_css=False)
        view = reader.slot("saved", "Saved")

        def refresh(label):
            return list_html(KINDS[label])

        def visit(label):
            """Opens on a tab that has something in it, when there is one."""
            label = next((k for k in (label, *KINDS) if saved.listing(KINDS[k])), label)
            return label, refresh(label)

        def act(message, label):
            """Outputs: the tab, its list, and what is read."""
            try:
                m = json.loads(message)
                row = saved.get(db.sane_id(m["key"]))
            except (ValueError, KeyError, TypeError):
                return gr.skip(), gr.skip(), reader.gone()
            if not row:
                gr.Info("That is no longer in Saved.", duration=4)
                return label, refresh(label), reader.gone()
            if m.get("act") == "remove":
                saved.remove(row["id"])
                gr.Info("Removed from Saved.", duration=4)
                return label, refresh(label), reader.gone()
            label = next((k for k, v in KINDS.items() if v == row["kind"]), label)
            return label, refresh(label), detail_html(row)

        tab.select(visit, inputs=[kind], outputs=[kind, items])
        kind.input(refresh, inputs=[kind], outputs=[items])
        go.click(act, inputs=[bridge, kind], outputs=[kind, items, view])
