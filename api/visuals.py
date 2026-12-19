"""The widgets the Roadmap diagrams are drawn with (see ui/assets/stepper.js), and a check that a widget is well formed.

The frames themselves come from api/simulate.py: each step is {"note": str, "scene": [widget, ...]} and every step lists its whole scene.
Marks colour a cell, node or bar: "hl" (focus), "ok" (good), "bad" (wrong or dropped), "dim" (out of play), "a", "b" (two extra colours).

Widgets (type -> fields):
    array      cells: [..], label?, index?: false (hide the 0, 1, 2 numbers), marks?: {"<index>": mark}, pointers?: {"L": <index>}, window?: [first, last]
    vars       items: {"best": 3, "seen": "{a:1}"}                       small named values
    stack      items: [..], kind?: "stack" | "queue", label?, marks?: {"<index>": mark}
    linked     values: [..], pointers?: {"slow": <index>}, cycle?: <index the last node points back to>, marks?
    grid       cells: [[..]], label?, headers?: {"rows": [..], "cols": [..]}, marks?: {"<row>,<col>": mark}   (also DP tables)
    intervals  items: [[start, end], ..], max?, marks?: {"<index>": mark}
    tree       root: {"id": "a", "v": "5", "edge"?: "c", "kids": [<node> | null, ..]}, marks?: {"<id>": mark}
               kids may hold null to keep a missing left or right child in place; "edge" labels the line from the parent (tries)
    graph      nodes: [{"id": "A", "x": 0..1, "y": 0..1, "label"?, "note"?}], edges: [["A", "B"], ..], directed?, weights?: {"A-B": 3},
               marks?: {"<id>": mark}, edgeMarks?: {"A-B": mark}
"""

import re
from typing import Any, Dict, List

MARKS = {"hl", "ok", "bad", "dim", "a", "b"}


def slug(name: str) -> str:
    """'Binary Search (incl. on answer)' -> 'binary-search'; 'Trees (DFS/BFS)' -> 'trees'. The part in brackets is dropped."""
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"\(.*?\)", "", name).lower()).strip("-")


def _tree_ids(n, out: List[str]) -> None:
    if n:
        out.append(str(n.get("id")))
        for k in n.get("kids") or []:
            _tree_ids(k, out)


def _marks(w, valid, what) -> List[str]:
    out = []
    for k, m in (w.get("marks") or {}).items():
        if m not in MARKS:
            out.append(f"unknown mark {m!r}")
        if str(k) not in valid:
            out.append(f"mark on {what} {k!r} that does not exist")
    return out


def widget_problems(w) -> List[str]:
    t = w.get("type") if isinstance(w, dict) else None
    if t == "array":
        cells = w.get("cells")
        if not isinstance(cells, list) or not cells:
            return ["array without cells"]
        idx = {str(i) for i in range(len(cells))}
        out = _marks(w, idx, "index")
        out += [f"pointer {k} is outside the array" for k, i in (w.get("pointers") or {}).items() if str(i) not in idx]
        win = w.get("window")
        if win is not None and not (isinstance(win, list) and len(win) == 2 and all(isinstance(i, int) for i in win) and (win[0] > win[1] or 0 <= win[0] and win[1] < len(cells))):
            out.append("window is outside the array")
        return out
    if t == "vars":
        return [] if isinstance(w.get("items"), dict) and w["items"] else ["vars without items"]
    if t == "stack":
        items = w.get("items")
        if not isinstance(items, list):
            return ["stack without items"]
        return _marks(w, {str(i) for i in range(len(items))}, "index")
    if t == "linked":
        vals = w.get("values")
        if not isinstance(vals, list) or not vals:
            return ["linked without values"]
        idx = {str(i) for i in range(len(vals))}
        out = _marks(w, idx, "index") + [f"pointer {k} is outside the list" for k, i in (w.get("pointers") or {}).items() if str(i) not in idx]
        if w.get("cycle") is not None and str(w["cycle"]) not in idx:
            out.append("cycle points outside the list")
        return out
    if t == "grid":
        rows = w.get("cells")
        if not isinstance(rows, list) or not rows or not all(isinstance(r, list) for r in rows):
            return ["grid without rows"]
        return _marks(w, {f"{i},{j}" for i, r in enumerate(rows) for j in range(len(r))}, "cell")
    if t == "intervals":
        items = w.get("items")
        if not isinstance(items, list) or not items or not all(isinstance(x, list) and len(x) == 2 for x in items):
            return ["intervals need [start, end] pairs"]
        return _marks(w, {str(i) for i in range(len(items))}, "interval")
    if t == "tree":
        if not isinstance(w.get("root"), dict):
            return ["tree without root"]
        ids: List[str] = []
        _tree_ids(w["root"], ids)
        out = ["tree node ids must be unique and set"] if len(set(ids)) != len(ids) or "None" in ids else []
        return out + _marks(w, set(ids), "node")
    if t == "graph":
        nodes = w.get("nodes")
        if not isinstance(nodes, list) or not nodes:
            return ["graph without nodes"]
        ids = {str(n.get("id")) for n in nodes}
        out = [f"node {n.get('id')} needs x and y between 0 and 1" for n in nodes if not all(isinstance(n.get(a), (int, float)) and 0 <= n[a] <= 1 for a in "xy")]
        out += [f"edge {e} uses an unknown node" for e in w.get("edges") or [] if len(e) != 2 or str(e[0]) not in ids or str(e[1]) not in ids]
        edges = {f"{a}-{b}" for a, b in (e for e in w.get("edges") or [] if len(e) == 2)}
        out += _marks(w, ids, "node")
        out += [f"edge mark on {k!r}, which is not an edge" for k in (w.get("edgeMarks") or {}) if k not in edges]
        out += [f"weight on {k!r}, which is not an edge" for k in (w.get("weights") or {}) if k not in edges]
        return out
    return [f"unknown widget type {t!r}"]
