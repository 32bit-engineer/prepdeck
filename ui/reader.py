"""The page something is read on: a Learn topic, or a post, a problem or a topic kept in Saved.

It takes the place of the list it was opened from and has an address of its own (#learn/solid/open-closed, #saved/12).
ui/assets/reader.js opens and closes it."""

import html
import time
from typing import Optional, Sequence, Tuple

import gradio as gr

from utils.ui import FAILED, empty

e = html.escape
Link = Tuple[str, str]  # address, title


def gone() -> str:
    """What was asked for is not there (any more): reader.js goes back to the list. The time makes two of them in a row two answers."""
    return f'<i data-gone="{time.time()}"></i>'


def minutes(words: int) -> str:
    return f"{max(1, round(words / 220))} min read"


def tick(done: bool) -> str:
    return '<i class="tick" role="img" aria-label="Read"></i>' if done else '<i class="tick" aria-hidden="true"></i>'


def slot(name: str, back: str) -> gr.HTML:
    """The place on a page where something is read. Until it is there: its title, which reader.js takes from the link, over grey lines."""
    gr.HTML(f'<div class="read" aria-busy="true"><div class="page read-bar"><a class="back" href="#{name}">{back}</a></div><div class="read-page"><header class="read-head"><p>&nbsp;</p><h1 tabindex="-1"></h1><p>&nbsp;</p></header>'
            f'<div class="read-text"><div class="read-lines" aria-hidden="true">{"<i></i>" * 9}</div>{FAILED}</div></div></div>', elem_classes=["reader-wait"], apply_default_css=False)
    return gr.HTML(elem_id=f"{name}_view", elem_classes=["reader-view"], apply_default_css=False)  # Gradio would centre every link


def page(key, back: Link, title: str, body: str, *, source: str = "", line: str = "", outline: Sequence[tuple] = (), acts: str = "", lead: str = "", end: str = "",
         others: Tuple[str, Sequence[tuple]] = ("", ()), before: Optional[Link] = None, after: Optional[Link] = None, again: bool = False) -> str:
    """outline: (id, words, level) of api/reading.py. acts: buttons for the bar. lead: the one thing to do, under the title. end: under the text.
    others: a heading and what else is on that shelf, (address, title, read before: True, False or None for "does not matter").
    before, after: its neighbours. again: the text is on its way, so reader.js asks once more in a moment."""
    here = f"{back[0]}/{key}"
    toc = "".join(f'<li{" class=sub" if level > 2 else ""}><a href="{e(here)}" data-to="{e(at)}">{e(words)}</a></li>' for at, words, level in outline) if len(outline) > 1 else ""
    rail = f'<details class="read-toc"><summary>On this page</summary><nav aria-label="On this page"><ul>{toc}</ul></nav></details>' if toc else ""
    if others[1]:
        rows = "".join(f'<li><a href="{e(href)}"{" aria-current=page" if href == here else ""}>{"" if done is None else tick(done)}<b>{e(name)}</b></a></li>' for href, name, done in others[1])
        rail += f'<nav class="read-more" aria-label="{e(others[0])}"><h2>{e(others[0])}</h2><ul>{rows}</ul></nav>'
    turn = "".join(f'<a href="{e(to[0])}" class="{side}"><small>{word}</small><b>{e(to[1])}</b></a>' for to, side, word in ((before, "before", "Previous"), (after, "after", "Next")) if to)
    return (f'<div class="read" data-key="{e(str(key))}"{" data-again" if again else ""}>'
            f'<div class="page read-bar"><a class="back" href="{e(back[0])}">{e(back[1])}</a><span class="read-name" aria-hidden="true">{e(title)}</span>{acts}</div>'
            f'<article class="read-page{"" if toc else " no-toc"}"><header class="read-head"><p>{e(source) or "&nbsp;"}</p><h1 tabindex="-1">{e(title)}</h1><p>{e(line) or "&nbsp;"}</p>{lead}</header>'
            + (f'<aside class="read-rail">{rail}</aside>' if rail else "")
            + f'<div class="read-text">{body}{end}' + (f'<nav class="read-turn" aria-label="Previous and next">{turn}</nav>' if turn else "") + "</div></article></div>")


def nothing(title: str, text: str, action: str = "") -> str:
    """In place of the text: why there is none."""
    return f'<div class="page">{empty(title, text, action)}</div>'
