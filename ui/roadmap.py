"""Roadmap: every pattern on one tree, shown first in the Problems tab. Pick a node for a short panel: a diagram you can feed your own
input, how to spot the pattern, its practice problems, and links to the full lesson and a quiz."""

import html
import json
import logging

from starlette.responses import JSONResponse
from starlette.routing import Route

from api import bank, roadmap, simulate, visuals
from ui.problems import GUIDE, STAGES, badge, link

e = html.escape
log = logging.getLogger(__name__)
LEVELS = {1: "Easy", 2: "Medium", 3: "Hard"}


async def sim_route(request):
    slug = request.path_params["slug"]
    if slug not in simulate.SIMS:
        return JSONResponse({"error": "No diagram for that pattern."}, status_code=404)
    try:
        return JSONResponse(simulate.run(slug, dict(request.query_params)))
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except Exception:  # a simulator bug must not show a stack trace to the page
        log.exception("diagram %s failed", slug)
        return JSONResponse({"error": "That input could not be drawn. Try the example values."}, status_code=400)


routes = [Route("/roadmap/sim/{slug}", sim_route)]


def node_html(name: str, at: dict, have: dict, up: str, placed: bool = True) -> str:
    p = have.get(name, {"done": 0, "total": 1, "state": ""})
    pct = 100 * p["done"] // max(1, p["total"])
    pos = f'style="left:{at["x"]}px;top:{at["y"]}px;width:{at["w"]}px;height:{at["h"]}px"' if placed else ""
    flag = " next" if name == up else ""
    pill = '<u class="rm-pill">Start here</u>' if name == up and not p["done"] else '<u class="rm-pill">Up next</u>' if name == up else ""
    return (f'<button type="button" class="rm-node {p["state"]}{flag}" data-node="{e(name)}" aria-pressed="false" aria-label="{e(name)}, {p["done"]} of {p["total"]} done" '
            f'{pos}>'
            f'<span class="rm-top"><i class="rm-dot l{at["level"]}" title="{LEVELS[at["level"]]}"></i><b>{e(name.split(" (")[0])}</b></span>{pill}'
            f'<span class="rm-prog"><i style="width:{pct}%"></i></span><small>{p["done"]} of {p["total"]}</small></button>')


def practice_html(l: dict) -> str:
    rows, marked = "", False
    for s in l["steps"]:
        hidden = s["stage"] == "disguised" and not s["solved"]
        title = "Disguised problem" if hidden else e(s["title"])
        current = not s["solved"] and not marked
        marked = marked or current
        rows += (f'<li class="rm-prob{" done" if s["solved"] else ""}{" next" if current else ""}"><span class="rm-tick" aria-hidden="true"></span>'
                 f'<span class="rm-pt"><small>{STAGES[s["stage"]][0]}</small>{title}</span>{badge(s["difficulty"])}'
                 f'{link("Again" if s["solved"] else "Solve", "solve", s["slug"], "ghost" if s["solved"] else "primary")}</li>')
    return f'<ol class="rm-probs">{rows}</ol>'


def try_html(slug: str) -> str:
    if slug not in simulate.SIMS:
        return ""
    s = simulate.spec(slug)
    fields = "".join(f'<label><span>{e(i["label"])}</span><input type="text" name="{e(i["key"])}" value="{e(i["default"])}" maxlength="120" autocomplete="off" spellcheck="false"></label>' for i in s["inputs"])
    return (f'<section class="rm-try" data-slug="{e(slug)}"><h3>Try it <small>{e(s["title"])}</small></h3>'
            f'<div class="rm-inputs">{fields}<button type="button" class="primary rm-run">Run</button><button type="button" class="ghost rm-reset" title="Back to the example values">Reset</button></div>'
            f'<p class="rm-err" role="alert" hidden></p><div class="rm-visual"></div></section>')


def panel_html(l: dict) -> str:
    g = GUIDE.get(l["name"]) or {"signs": [], "remember": ""}
    signs = "".join(f"<li>{e(t)}</li>" for t in g["signs"][:3])
    remember = f'<p class="rm-remember"><b>To remember</b>{e(g["remember"])}</p>' if g.get("remember") else ""
    return (f'<article class="rm-article" data-for="{e(l["name"])}" hidden>'
            f'<header><div><div class="eyebrow">Pattern · {l["done"]} of {l["total"]} done</div><h2>{e(l["name"])}</h2></div><button type="button" class="rm-close" aria-label="Close">×</button></header>'
            f'<p class="rm-spot">{e(l["spot"])}</p>{try_html(visuals.slug(l["name"]))}'
            f'<section><h3>Spot it</h3><ul class="rm-signs">{signs}</ul>{remember}<p class="rm-trap"><b>Where people slip.</b> {e(l["trap"])}</p></section>'
            f'<section><h3>Practice</h3>{practice_html(l)}</section>'
            f'<footer class="rm-foot"><button type="button" class="primary" data-bridge="problems_bridge" data-act="ladder" data-key="{e(l["name"])}">Read the full lesson</button>'
            f'<a class="ghost-link" href="#quiz" data-bridge="quiz_bridge" data-act="start" data-key="{e("pq:" + l["name"])}" data-go="quiz" data-first="1">Quiz me</a></footer></article>')


def html_page() -> str:
    if not bank.count():
        return ""
    have = roadmap.progress()
    up = roadmap.next_up(have)
    by_name = {l["name"]: l for l in bank.all_ladders()}
    g = roadmap.geometry()
    boxes = "".join(f'<div class="rm-group" style="left:{x["x"]}px;top:{x["y"]}px;width:{x["w"]}px;height:{x["h"]}px"></div>' for x in g["groups"])
    titles = "".join(f'<h4 class="rm-gtitle" style="left:{x["x"] + 12}px;top:{x["y"]}px">{e(x["title"])}</h4>' for x in g["groups"])
    lines = "".join(f'<path class="rm-line" data-a="{e(x["a"])}" data-b="{e(x["b"])}" d="{x["d"]}" marker-end="url(#rm-arrow)"/>' for x in g["edges"])
    nodes = "".join(node_html(n, g["nodes"][n], have, up) for n in roadmap.names())
    started = sum(1 for p in have.values() if p["state"])
    done = sum(1 for p in have.values() if p["state"] == "complete")
    panels = "".join(panel_html(by_name[n]) for n in roadmap.names() if n in by_name)
    # the same patterns as a plain list of stages, for screens too narrow for the graph (the CSS shows one or the other)
    stages = "".join(
        f'<section class="rm-stagebox"><h4>{e(grp["title"])}</h4><div class="rm-chips">'
        + "".join(node_html(n["name"], {"level": n["level"]}, have, up, placed=False) for n in grp["nodes"]) + '</div></section>'
        for row in roadmap.LAYOUT["rows"] for grp in row)
    tools = ('<div class="rm-tools" role="group" aria-label="Zoom"><button type="button" data-zoom="out" aria-label="Zoom out">−</button><button type="button" data-zoom="fit">Fit</button>'
             '<button type="button" data-zoom="in" aria-label="Zoom in">+</button></div>')
    return (f'<div class="page rm" id="rm_root"><div class="rm-summary"><span><b>{started}</b> of {len(have)} patterns started</span><span><b>{done}</b> complete</span>'
            f'<span class="rm-legend"><i class="rm-dot l1"></i>Easy<i class="rm-dot l2"></i>Medium<i class="rm-dot l3"></i>Hard</span>'
            f'<span class="rm-hint">Pick a pattern to try it and practise it. Drag sideways to move, Ctrl or Cmd + scroll to zoom.</span>'
            f'<span class="rm-hint-list">Tap a pattern to open it. Stages run in learning order, top to bottom.</span></div>'
            f'<div class="rm-wrap"><div class="rm-list">{stages}</div><div class="rm-view" tabindex="0" aria-label="Roadmap of patterns">{tools}'
            f'<div class="rm-stage" style="width:{g["width"]}px;height:{g["height"]}px" data-w="{g["width"]}" data-h="{g["height"]}">{boxes}'
            f'<svg class="rm-edges" width="{g["width"]}" height="{g["height"]}" aria-hidden="true"><defs>'
            f'<marker id="rm-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="9" markerHeight="9" orient="auto"><path d="M0,1 L9,5 L0,9 z" class="rm-head"/></marker>'
            f'<marker id="rm-arrow-on" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="11" markerHeight="11" orient="auto"><path d="M0,1 L9,5 L0,9 z" class="rm-head on"/></marker></defs>{lines}</svg>{titles}{nodes}</div></div>'
            f'<aside class="rm-panel" aria-label="Pattern details">{panels}</aside></div></div>')
