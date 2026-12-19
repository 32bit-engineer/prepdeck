"""The Roadmap: the pattern ladders laid out as a tree of stages, with your progress on each node."""

import json
from pathlib import Path
from typing import Any, Dict, List

from api import bank

LAYOUT = json.loads((Path(__file__).resolve().parent.parent / "resources" / "roadmap.json").read_text())


def names() -> List[str]:
    return [n["name"] for row in LAYOUT["rows"] for g in row for n in g["nodes"]]


def progress() -> Dict[str, Dict[str, Any]]:
    """name -> {done, total, state} where state is "", "started" or "complete"."""
    out = {}
    for l in bank.all_ladders():
        state = "complete" if l["done"] == l["total"] else "started" if l["done"] else ""
        out[l["name"]] = {"done": l["done"], "total": l["total"], "state": state}
    return out


def next_up(have: Dict[str, Dict[str, Any]]) -> str:
    """Where to go next: the first pattern in reading order that is not finished and whose prerequisites are all started."""
    needs: Dict[str, List[str]] = {}
    for a, b in LAYOUT["edges"]:
        needs.setdefault(b, []).append(a)
    for n in names():
        if have.get(n, {}).get("state") != "complete" and all(have.get(p, {}).get("state") for p in needs.get(n, [])):
            return n
    return ""


# The roadmap is drawn on a fixed canvas (like a locked flow): every box and arrow has a set position, computed here once.
NODE_W, NODE_H = 148, 70
GAP_X, PAD_X, TITLE_H, PAD_B = 20, 14, 24, 14
GROUP_GAP, ROW_GAP, MARGIN = 44, 88, 28


def geometry() -> Dict[str, Any]:
    """{width, height, groups: [{title, x, y, w, h}], nodes: {name: {x, y, w, h, level}}, edges: [{a, b, d}]} in canvas pixels."""
    sizes = []
    for row in LAYOUT["rows"]:
        widths = [len(g["nodes"]) * NODE_W + (len(g["nodes"]) - 1) * GAP_X + 2 * PAD_X for g in row]
        sizes.append((widths, sum(widths) + (len(row) - 1) * GROUP_GAP))
    width = max(w for _, w in sizes) + 2 * MARGIN
    box_h = TITLE_H + NODE_H + PAD_B
    groups, nodes, y = [], {}, MARGIN
    for row, (widths, total) in zip(LAYOUT["rows"], sizes):
        x = (width - total) / 2
        for g, w in zip(row, widths):
            groups.append({"title": g["title"], "x": round(x), "y": y, "w": w, "h": box_h})
            for i, n in enumerate(g["nodes"]):
                nodes[n["name"]] = {"x": round(x + PAD_X + i * (NODE_W + GAP_X)), "y": y + TITLE_H, "w": NODE_W, "h": NODE_H, "level": n["level"]}
            x += w + GROUP_GAP
        y += box_h + ROW_GAP
    # Where an arrow leaves or enters a box: several arrows on one side are spread along it, ordered so they do not cross.
    centre = lambda n: nodes[n]["x"] + nodes[n]["w"] / 2
    out_of, into = {}, {}
    for a, b in LAYOUT["edges"]:
        out_of.setdefault(a, []).append(b)
        into.setdefault(b, []).append(a)
    port = lambda n, others, other: nodes[n]["x"] + nodes[n]["w"] * (sorted(others, key=centre).index(other) + 1) / (len(others) + 1)
    edges = []
    for a, b in LAYOUT["edges"]:
        p, q = nodes[a], nodes[b]
        x1, y1, x2, y2 = port(a, out_of[a], b), p["y"] + p["h"], port(b, into[b], a), q["y"] - 1
        k = (y2 - y1) / 2
        edges.append({"a": a, "b": b, "d": f"M{x1:g},{y1:g} C{x1:g},{y1 + k:g} {x2:g},{y2 - k:g} {x2:g},{y2:g}"})
    return {"width": round(width), "height": y - ROW_GAP + MARGIN, "groups": groups, "nodes": nodes, "edges": edges}
