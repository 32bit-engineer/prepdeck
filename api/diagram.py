"""Turn a draw.io diagram into text, so the interviewer and grader (text models) can read it."""

import base64
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zlib


def _clean(label: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", label or "")).split())


def describe(xml: str) -> str:
    if not xml or not xml.strip():
        return ""
    try:
        root = ET.fromstring(xml)
        cells = []
        for d in root.iter("diagram"):
            if len(d) == 0 and (d.text or "").strip():  # draw.io's compressed page format
                raw = zlib.decompress(base64.b64decode(d.text), -15).decode()
                cells += list(ET.fromstring(urllib.parse.unquote(raw)).iter())
        cells += list(root.iter())
    except (ET.ParseError, ValueError, zlib.error):
        return ""
    labels, edges = {}, []
    for el in cells:
        if el.tag in ("object", "UserObject"):
            cell = el.find("mxCell")
            ident, label = el.get("id"), el.get("label", "")
        elif el.tag == "mxCell":
            cell, ident, label = el, el.get("id"), el.get("value", "")
        else:
            continue
        if cell is None or not ident:
            continue
        if cell.get("edge") == "1":
            edges.append((ident, cell.get("source"), cell.get("target"), _clean(label)))
        elif cell.get("vertex") == "1":
            labels[ident] = (_clean(label), cell.get("parent"))
    edge_ids = {e[0] for e in edges}
    extra = {}  # text dropped onto an arrow is a child vertex of that edge
    for ident, (label, parent) in list(labels.items()):
        if parent in edge_ids:
            extra[parent] = label
            del labels[ident]
    name = lambda i: (labels.get(i, ("",))[0] or "(unlabelled box)") if i else "(nothing)"
    lines = [f"- {label}" for label, _ in labels.values() if label]
    out = []
    if lines:
        out.append("Components:\n" + "\n".join(lines))
    if edges:
        out.append("Connections:\n" + "\n".join(
            f"- {name(s)} -> {name(t)}" + (f"  [{l or extra.get(i)}]" if l or extra.get(i) else "") for i, s, t, l in edges))
    return "\n".join(out)


def with_diagram(notes: str, xml: str) -> str:
    text = describe(xml)
    if not text:
        return notes
    return (notes.rstrip() + "\n\n" if notes.strip() else "") + "ARCHITECTURE DIAGRAM\n" + text
