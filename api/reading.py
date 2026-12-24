"""A saved page as an article of our own.

The text is found in the page and rebuilt from a short list of tags, with every word escaped and every address checked. Nothing of the page's
own markup is passed on, so the result can stand in the app itself: the same type, the same colours, one scroll bar, and no script in it."""

import base64
import binascii
import html
import io
import re
import zlib
from html.parser import HTMLParser
from itertools import islice
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin

from PIL import Image

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
GONE = {"script", "style", "noscript", "template", "svg", "math", "canvas", "iframe", "object", "embed", "video", "audio", "button", "select", "textarea", "input", "label", "title", "head", "dialog", "nav", "link", "meta"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCKS = HEADINGS | {"p", "ul", "ol", "dl", "blockquote", "pre", "table", "figure", "hr", "details"}
HOLDERS = {"html", "address", "article", "aside", "body", "center", "dd", "div", "dt", "fieldset", "figcaption", "footer", "form", "header", "li", "main", "section", "summary", "tbody", "td", "tfoot", "th", "thead", "tr", "caption"}
INLINE = {"a", "b", "strong", "i", "em", "code", "kbd", "samp", "var", "sub", "sup", "mark", "s", "del", "ins", "abbr", "cite", "q", "small"}
CELL = {"td", "th", "table", "caption"}
# what opening a tag ends: (these, looking no further than those)
ENDS = {"li": ({"li"}, {"ul", "ol"}), "dt": ({"dt", "dd"}, {"dl"}), "dd": ({"dt", "dd"}, {"dl"}), "tr": ({"tr"}, {"table"}), "td": ({"td", "th"}, {"tr", "table"}), "th": ({"td", "th"}, {"tr", "table"}),
        "thead": ({"thead", "tbody"}, {"table"}), "tbody": ({"thead", "tbody"}, {"table"}), "tfoot": ({"thead", "tbody"}, {"table"})}
JUNK = re.compile(r"(?:^|[\s_-])(comments?|disqus|respond|shar(?:e|ing)|social|related|recommend\w*|sidebar|newsletter|subscribe|sign-?up|promo|breadcrumbs?|cookies?|consent|pagination|pager|toc|table-of-contents|"
                  r"author-(?:bio|box|card|info)|avatar|byline|post-?meta|tags|tag-list|site-(?:header|footer|nav)|menu|navbar|skip-?link|sr-only|visually-hidden|screen-reader-text|advert\w*|popup|modal|noprint|gutter|line-?numbers?(?:-rows)?|linenos?)(?:$|[\s_-])", re.I)
MAX_DEPTH = 100  # tags inside tags; real pages stay under 40, and every level costs the program some of its own depth
SPACE = re.compile(r"\s+")
UNSEEN = re.compile("[\u00ad\u200b-\u200f\u2060\ufeff]")
EDGES = re.compile("^(?:\\s|<br>|[\u200b-\u200f\u2060\ufeff])+|(?:\\s|<br>|[\u200b-\u200f\u2060\ufeff])+$")
IMAGES = re.compile(r'src="data:(image/(?:png|jpe?g|gif|webp|avif|bmp|svg\+xml|x-icon));base64,([A-Za-z0-9+/=\s]+)"', re.I)


class Node:
    __slots__ = ("tag", "attrs", "kids", "size", "links", "inside")
    weight = property(lambda self: self.size - self.links)  # words that are not links: menus weigh nothing

    def __init__(self, tag: str, attrs: Dict[str, str]):
        self.tag, self.attrs, self.kids, self.size, self.links, self.inside = tag, attrs, [], 0, 0, set()

    def marks(self) -> str:
        return " ".join(self.attrs.get(k, "") for k in ("class", "id", "role"))

    def text(self) -> str:
        return "".join(k if isinstance(k, str) else "\n" if k.tag == "br" else k.text() for k in self.kids)

    def all(self):
        """This node and everything in it, in the order of the page."""
        todo = [self]
        while todo:
            n = todo.pop()
            yield n
            todo.extend(k for k in reversed(n.kids) if isinstance(k, Node))


class _Tree(HTMLParser):
    """The page as a tree, forgiving about tags nobody closed."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("body", {})
        self.open = [self.root]

    def _end(self, tags, stop) -> None:
        for i in range(len(self.open) - 1, 0, -1):
            if self.open[i].tag in tags:
                del self.open[i:]
                return
            if self.open[i].tag in stop:
                return

    def handle_starttag(self, tag, attrs):
        if tag in BLOCKS or tag in HOLDERS and tag not in CELL:
            self._end({"p"}, CELL)
        if tag in ENDS:
            self._end(*ENDS[tag])
        node = Node(tag, {k: v or "" for k, v in attrs})
        self.open[-1].kids.append(node)
        if tag not in VOID and len(self.open) < MAX_DEPTH:
            self.open.append(node)

    def handle_endtag(self, tag):
        if tag not in VOID:
            self._end({tag}, () if tag in CELL or tag in ("tr", "tbody", "thead", "tfoot") else CELL)

    def handle_data(self, data):
        self.open[-1].kids.append(data)


def _measure(n: Node, in_link: bool = False) -> Tuple[int, int]:
    """Characters of text, and how many of them are links, in everything that can be shown; and which blocks and pictures are inside."""
    size = links = 0
    if n.tag not in GONE:
        for k in n.kids:
            if isinstance(k, str):
                s = len(k.strip())
                size, links = size + s, links + (s if in_link else 0)
            else:
                s, l = _measure(k, in_link or k.tag == "a")
                size, links = size + s, links + l
                n.inside |= k.inside
                if k.tag in BLOCKS or k.tag in HOLDERS or k.tag == "img":
                    n.inside.add(k.tag)
    n.size, n.links = size, links
    return size, links


def _find(root: Node) -> Node:
    """The part of the page that is the article: what the page itself calls one, and in it the smallest box that holds nearly all of the text."""
    named = sorted((n for n in root.all() if n.tag in ("article", "main") or n.attrs.get("role") in ("main", "article") or "articleBody" in n.attrs.get("itemprop", "")), key=lambda n: n.weight)
    own = bool(named) and named[-1].weight > .3 * root.weight
    n = next(n for n in named if n.weight >= .55 * named[-1].weight) if own else root
    while True:
        boxes = [k for k in n.kids if isinstance(k, Node) and k.tag in HOLDERS | {"table", "span", "font"}]
        best = max(boxes, key=lambda k: k.weight, default=None)
        if not best or best.weight < .9 * n.weight:
            return n
        if own and any(k.tag == "p" and k.weight > 120 for b in boxes[:boxes.index(best)] for k in b.all()):  # an introduction in a box of its own
            return n
        n = best


class _Writer:
    """Rebuilds the article. A block is (tag, html, characters, characters in links)."""

    def __init__(self, root: Node, title: str, base: str, image: Callable[[str], str], code: Callable[[str, str], str]):
        self.total, self.title, self.base, self.image, self.code = root.size or 1, _plain(title), base, image, code
        self.outline: List[Tuple[str, str, str]] = []
        self.targets = {n.attrs["href"][1:] for n in root.all() if n.tag == "a" and len(n.attrs.get("href", "")) > 1 and n.attrs["href"][0] == "#"}

    def junk(self, n: Node) -> bool:
        if n.tag in GONE or "hidden" in n.attrs or n.attrs.get("aria-hidden") == "true" or re.search(r"display\s*:\s*none", n.attrs.get("style", "")):
            return True
        if n.tag in ("pre", "code", "table", "tbody", "tr") or n.size > .4 * self.total:
            return False
        return n.tag in ("footer", "header") or bool(JUNK.search(n.marks()))

    def anchor(self, n: Node) -> str:
        key = n.attrs.get("id") or (n.attrs.get("name") if n.tag == "a" else "")
        return f' id="{_id(key)}"' if key and key in self.targets else ""

    # ---- words and what sits among them
    def inline(self, n: Node, heading: bool = False) -> str:
        return "".join(html.escape(SPACE.sub(" ", k), False) if isinstance(k, str) else self.word(k, heading) for k in n.kids)

    def word(self, n: Node, heading: bool = False) -> str:
        if n.tag == "br":
            return "<br>"
        if n.tag == "img":
            return "" if heading else self.picture(n)
        if self.junk(n):
            return ""
        inner = self.inline(n, heading)
        if n.tag == "a":
            if heading:
                return "" if not re.search(r"\w", n.text()) else inner
            href, at = n.attrs.get("href", "").strip(), self.anchor(n)
            if href.startswith("#"):
                return f'<a href="#" data-to="{_id(href[1:])}"{at}>{inner}</a>' if inner.strip() and len(href) > 1 else f"<a{at}></a>{inner}" if at else inner
            link = web_url(href, self.base)
            return f'<a href="{html.escape(link)}" target="_blank" rel="noopener noreferrer"{at}>{inner}</a>' if link and inner.strip() else f"<a{at}></a>{inner}" if at else inner
        if n.tag in INLINE and inner.strip() and not (heading and n.tag in ("b", "strong", "small")):
            return f"<{n.tag}{self.anchor(n)}>{inner}</{n.tag}>"
        return inner

    def picture(self, n: Node) -> str:
        if JUNK.search(n.marks()) or re.search(r"\b(emoji|icon|logo|pixel)\b", n.marks(), re.I):
            return html.escape(n.attrs.get("alt", "")) if "emoji" in n.marks().lower() else ""
        if any(v.strip().isdigit() and int(v) < 40 for v in (n.attrs.get("width", ""), n.attrs.get("height", ""))):
            return ""
        src = n.attrs.get("src", "").strip() or n.attrs.get("data-src", "").strip()
        given = [n.attrs.get(k, "").strip() for k in ("width", "height")]
        w, h = given if all(re.fullmatch(r"\d{2,4}", v) for v in given) else _pixels(src)
        size = f' width="{w}" height="{h}"' if w and h else ""  # keeps its place, so the text does not jump when it arrives
        src = self.image(src) if src.startswith("data:") else web_url(src, self.base)
        return f'<img src="{html.escape(src)}" alt="{html.escape(SPACE.sub(" ", n.attrs.get("alt", "")))}"{size} loading="lazy" decoding="async" referrerpolicy="no-referrer">' if src else ""

    # ---- blocks
    def flow(self, n: Node) -> list:
        """The blocks inside a node. Loose words between blocks become paragraphs, and two line breaks in a row end one."""
        out, run = [], []

        def flush():
            text = "".join(run)
            run.clear()
            for part in re.split(r"(?:\s*<br>\s*){2,}", text):
                part = EDGES.sub("", part)
                if _strip(part) or "<img" in part:
                    only = "<img" in part and not _strip(part)
                    out.append(("figure" if only else "p", f"<figure>{part}</figure>" if only else f"<p>{part}</p>", *_count(part)))

        for k in n.kids:
            if isinstance(k, str):
                run.append(html.escape(SPACE.sub(" ", k), False))
            elif k.tag in BLOCKS or k.inside - {"img"}:
                flush()
                if not self.junk(k):
                    out += self.block(k)
            elif k.tag in HOLDERS:
                flush()
                if not self.junk(k):
                    run.append(self.inline(k))
                    flush()
            else:
                run.append(self.word(k))
        flush()
        return out

    def block(self, n: Node) -> list:
        make = getattr(self, "_" + ("heading" if n.tag in HEADINGS else "list" if n.tag in ("ul", "ol") else n.tag), None)
        return make(n) if make else self.flow(n)

    def _p(self, n):
        return self.flow(n)

    def _hr(self, n):
        return [("hr", "<hr>", 0, 0)]

    def _heading(self, n):
        inner = self.inline(n, True).strip()
        words = _strip(inner)
        if not words or _plain(words) == self.title:
            return []
        key = f"s-{len(self.outline) + 1}"
        self.outline.append((key, words, n.tag))
        at = self.anchor(n)
        return [(n.tag, f'<{n.tag} id="{key}">{f"<a{at}></a>" if at else ""}{inner}</{n.tag}>', len(words), 0)]

    def _inside(self, n) -> str:
        """The content of a list item or a cell: plain words when that is all there is."""
        blocks = self.flow(n)
        return blocks[0][1][3:-4] if len(blocks) == 1 and blocks[0][0] == "p" else "".join(b[1] for b in blocks)

    # Lists and tables nest, so each reads what is in it once: twice at every level would double the work with each one.
    def _list(self, n):
        items = [k for k in n.kids if isinstance(k, Node) and k.tag == "li"]
        if not items:
            return self.flow_loose(n)
        rows = "".join(f"<li>{r}</li>" for r in (self._inside(k) for k in items if not self.junk(k)) if r.strip())
        first = n.attrs.get("start", "")
        return [(n.tag, f'<{n.tag}{f" start={chr(34)}{int(first)}{chr(34)}" if first.isdigit() and len(first) < 6 else ""}>{rows}</{n.tag}>', *_count(rows))] if rows else []

    def flow_loose(self, n):
        return [b for k in n.kids if isinstance(k, Node) and not self.junk(k) for b in (self.block(k) if k.tag in BLOCKS else self.flow(k))]

    def _dl(self, n):
        items = list(_own(n, ("dt", "dd"), "dl"))
        if not items:
            return self.flow_loose(n)
        rows = "".join(f"<{k.tag}>{self._inside(k)}</{k.tag}>" for k in items)
        return [("dl", f"<dl>{rows}</dl>", *_count(rows))] if rows else []

    def _blockquote(self, n):
        inner = "".join(b[1] for b in self.flow(n))
        return [("blockquote", f"<blockquote>{inner}</blockquote>", *_count(inner))] if inner else []

    def _pre(self, n):
        text = _code_text(n, self).strip("\n").rstrip()
        marks = " ".join(k.marks() for k in islice(n.all(), 3))
        lang = re.search(r"(?:lang(?:uage)?|highlight-source|brush:?)[-_\s]*([a-z0-9+#]+)", marks, re.I)
        return [("pre", self.code(text, lang[1].lower() if lang else ""), len(text), 0)] if text.strip() else []

    def _figure(self, n):
        if "img" not in n.inside or n.inside & {"pre", "table", "ul", "ol"}:
            return self.flow(n)
        pictures = "".join(self.picture(k) for k in n.all() if k.tag == "img")
        note = next((self.inline(k).strip() for k in n.all() if k.tag == "figcaption"), "")
        return [("figure", f'<figure>{pictures}{f"<figcaption>{note}</figcaption>" if note else ""}</figure>', *_count(note))] if pictures else self.flow(n)

    def _details(self, n):
        top = next((k for k in n.kids if isinstance(k, Node) and k.tag == "summary"), None)
        rest = Node("div", {})
        rest.kids = [k for k in n.kids if k is not top]
        inner = "".join(b[1] for b in self.flow(rest))
        name = self.inline(top).strip() if top else ""
        return [("details", f"<details><summary>{name or 'Details'}</summary>{inner}</details>", *_count(inner))] if inner else []

    def _table(self, n):
        cells = [[c for c in r.kids if isinstance(c, Node) and c.tag in ("td", "th") and not JUNK.search(c.marks())] for r in _own(n, ("tr",), "table")]
        if not any(cells):
            return self.flow_loose(n)
        code = [c for row in cells for c in row if "pre" in c.inside]
        if code or max(map(len, cells), default=0) < 2 or any(c.size > 900 for row in cells for c in row) or "table" in n.inside:  # it lays the page out
            return [b for row in cells for c in row for b in self.flow(c)]
        out = ""
        for row in cells:
            line = ""
            for c in row:
                span = "".join(f' {k}="{int(c.attrs[k])}"' for k in ("colspan", "rowspan") if re.fullmatch(r"[1-9]\d?", c.attrs.get(k, "")))
                line += f"<{c.tag}{span}>{self._inside(c)}</{c.tag}>"
            out += f"<tr>{line}</tr>" if line else ""
        return [("table", f'<div class="read-table" tabindex="0" role="region" aria-label="Table"><table><tbody>{out}</tbody></table></div>', *_count(out))]


def _own(n: Node, tags: Tuple[str, ...], kind: str):
    """The rows of this table (or the items of this list), not those of a table inside it."""
    for k in n.kids:
        if isinstance(k, Node) and k.tag != kind:
            if k.tag in tags:
                yield k
            else:
                yield from _own(k, tags, kind)


def _code_text(n: Node, w: _Writer) -> str:
    out = ""
    for k in n.kids:
        if isinstance(k, str):
            out += k
        elif k.tag == "br":
            out += "\n"
        elif k.tag not in GONE and not (k.tag in ("span", "td", "div", "a") and re.search(r"gutter|line-?no|line-?numbers|linenos?|copy", k.marks(), re.I)):
            inner = _code_text(k, w)
            out += inner + ("\n" if k.tag in ("div", "p", "li", "tr") and not inner.endswith("\n") else "")
    return out


def _id(key: str) -> str:
    return "x-" + re.sub(r"[^\w-]", "_", key)[:60]


def _strip(markup: str) -> str:
    return SPACE.sub(" ", UNSEEN.sub("", html.unescape(re.sub(r"<[^>]*>", "", markup)))).strip()


def _plain(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text.lower()).strip()


def _count(markup: str) -> Tuple[int, int]:
    return len(_strip(markup)), sum(len(_strip(m)) for m in re.findall(r"<a\b[^>]*>(.*?)</a>", markup, re.S))


def web_url(address: str, base: str = "") -> str:
    """The whole http(s) or mailto address, or "" for anything else."""
    try:
        full = urljoin(base, address.strip())
    except ValueError:
        return ""
    return full if re.match(r"(https?://[^\s<>\"']|mailto:[^\s<>\"']+@)", full, re.I) else ""


def _real(b) -> bool:
    return b[0] in ("p", "blockquote", "ul", "ol", "pre", "table", "dl") and b[2] >= 80 and b[3] <= .5 * b[2]


AFTER = re.compile(r"(related|recommended|more (recent|from|like|articles|posts|stories)|you (may|might) (also )?(like|enjoy)|read next|up next|keep reading|latest (posts|articles)|subscribe|newsletter|(\d+ )?comments?$|"
                   r"leave a (reply|comment)|share this|about the authors?|enjoyed reading)", re.I)


def _trim(blocks: list) -> list:
    """Without what a page puts around its article: menus and dates before the first real paragraph, tags and teasers after the last one."""
    late = len(blocks) // 2
    blocks = blocks[:next((i for i, b in enumerate(blocks) if i > late and b[0] in HEADINGS and AFTER.match(_strip(b[1]))), len(blocks))]
    start = next((i for i, b in enumerate(blocks) if _real(b)), 0)
    while start and (blocks[start - 1][0] in HEADINGS or blocks[start - 1][0] == "figure" or blocks[start - 1][0] == "p" and blocks[start - 1][2] >= 40 and not blocks[start - 1][3]):
        start -= 1
    end = len(blocks)
    while end > start + 1:
        tag, _, size, links = blocks[end - 1]
        if tag in HEADINGS or tag == "hr" or size < 25 and tag not in ("pre", "figure") or links > .6 * size and not (tag in ("ul", "ol") and end > 1 and re.search(r"refer|read|sourc|note|link|see", _strip(blocks[end - 2][1]), re.I)):
            end -= 1
        else:
            break
    return blocks[start:end]


def plain_code(text: str, lang: str) -> str:
    return f"<pre><code>{html.escape(text, False)}</code></pre>"


def article(page: str, title: str = "", base: str = "", whole: bool = False, image: Callable[[str], str] = lambda data: "", code: Callable[[str, str], str] = plain_code) -> Dict[str, Any]:
    """{html, outline: [(id, words, level 2 or 3)], words, excerpt}. whole: there is nothing but the article on the page (one written in markdown), so nothing is left out.
    image() turns an embedded picture into an address, code() draws a program."""
    tree = _Tree()
    tree.feed(page)
    tree.close()
    _measure(tree.root)
    found = re.search(r'<base href="([^"]+)"', page)
    root = tree.root if whole else _find(tree.root)
    w = _Writer(root, title, base or (html.unescape(found[1]) if found else ""), image, code)
    blocks = w.flow(root) if whole else _trim(w.flow(root))
    if blocks and blocks[0][0] == "h1":  # the page's own title: ours stands above the article
        blocks.pop(0)
    shown = "".join(b[1] for b in blocks)
    levels = sorted({b[0] for b in blocks if b[0] in HEADINGS})
    rank = {tag: min(4, 2 + i) for i, tag in enumerate(levels)}  # whatever levels a page uses, ours start at 2 and skip none
    shown = re.sub(r"(</?)(h[1-6])\b", lambda m: f"{m[1]}h{rank.get(m[2], 4)}", shown)
    lead = next((_strip(b[1]) for b in blocks if b[0] == "p" and b[2] >= 60), "")
    return {"html": shown, "outline": [(k, t, rank[tag]) for k, t, tag in w.outline if tag in rank and f'id="{k}"' in shown and rank[tag] < 4],
            "words": sum(len(_strip(b[1]).split()) // (2 if b[0] == "pre" else 1) for b in blocks), "excerpt": lead if len(lead) <= 220 else lead[:220].rsplit(" ", 1)[0] + " ..."}


def _pixels(data: str) -> Tuple[int, int]:
    """The size of an embedded picture, read from its first bytes; (0, 0) for one that cannot be read, like a drawing (SVG)."""
    if not data.startswith("data:image/"):
        return 0, 0
    try:
        return Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[1])), formats=("PNG", "JPEG", "GIF", "WEBP", "BMP", "ICO", "AVIF")).size
    except Exception:  # whatever a damaged file makes the decoder raise
        return 0, 0


def picture_key(data: str) -> str:
    """How an embedded picture is asked for: by its content, so an address never shows another picture."""
    return f"{zlib.crc32(SPACE.sub('', data).split(',', 1)[-1].encode()):08x}"


def picture(page: str, key: str) -> Optional[Tuple[bytes, str]]:
    for m in IMAGES.finditer(page):
        if picture_key(m[2]) == key:
            try:
                return base64.b64decode(SPACE.sub("", m[2]), validate=True), m[1].lower()
            except (binascii.Error, ValueError):
                return None
    return None
