"""Self-contained offline copies of articles: HTML with its stylesheets and images inlined, gzipped into the database.

Pages are untrusted. They are only ever displayed through reader(), a sandboxed iframe that cannot run scripts."""

import base64
import gzip
import html
import ipaddress
import json
import re
import socket
import urllib.request
from typing import Optional, Tuple
from urllib.parse import urljoin, urlparse

from markdown_it import MarkdownIt

MAX_PAGE = 4_000_000
MAX_CSS = 1_500_000
MAX_IMAGES = 3_000_000
MAX_IMAGE = 800_000
AGENT = "Mozilla/5.0 (compatible; prepdeck)"


class ArchiveError(Exception):
    pass


def _check_public(url: str) -> None:
    """The server does the fetching, so a link must not be able to point it at this machine or the local network."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ArchiveError("Only http and https links can be saved.")
    for info in socket.getaddrinfo(parts.hostname, None):
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise ArchiveError("That link points to a private address.")


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_PublicRedirects)


def fetch(url: str, limit: int) -> Tuple[bytes, str, str]:
    """(body, content type, final url). Raises ArchiveError if it is larger than limit."""
    _check_public(url)
    with _opener.open(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=15) as r:
        body = r.read(limit + 1)
        if len(body) > limit:
            raise ArchiveError("That file is too large to save.")
        return body, r.headers.get_content_type(), r.geturl()


def markdown_page(text: str, base: str = "") -> str:
    body = MarkdownIt("commonmark", {"html": True}).enable("table").render(text)
    return _document(f"<style>{READER_CSS}</style><article>{body}</article>", base)


READER_CSS = """
:root { --bg: #141416; --text: #e7e7ea; --link: #6ea8ff; --code: #0f0f10; --line: #242428; --inline: #232327; --cell: #2d2d33; --quote: #b9b9c0; color-scheme: dark; }
html[data-theme=light] { --bg: #ffffff; --text: #1c1c1f; --link: #2563c9; --code: #f4f4f6; --line: #dcdce1; --inline: #ececf0; --cell: #dcdce1; --quote: #55555d; color-scheme: light; }
body { margin: 0; background: var(--bg); color: var(--text); font: 15px/1.7 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
article { max-width: 50rem; margin: 0 auto; padding: 1.5rem 1.5rem 4rem; }
h1, h2, h3, h4 { line-height: 1.3; margin: 1.6em 0 .6em; } h1 { font-size: 1.6rem; } h2 { font-size: 1.25rem; } h3 { font-size: 1.05rem; }
a { color: var(--link); } img { max-width: 100%; height: auto; background: #fff; border-radius: 8px; }
pre { background: var(--code); border: 1px solid var(--line); border-radius: 8px; padding: .75rem 1rem; overflow-x: auto; font-size: 13px; line-height: 1.55; }
code { font-family: ui-monospace, "SF Mono", Menlo, monospace; } :not(pre) > code { background: var(--inline); padding: .1em .35em; border-radius: 5px; font-size: .9em; }
table { border-collapse: collapse; display: block; overflow-x: auto; } th, td { border: 1px solid var(--cell); padding: .4rem .65rem; text-align: left; }
blockquote { margin: 1em 0; padding: .1em 1em; border-left: 3px solid #2f7df6; color: var(--quote); }
"""


def _document(inner: str, base: str) -> str:
    csp = "default-src 'none'; style-src 'unsafe-inline'; img-src data: https:; font-src data: https:; form-action 'none'; upgrade-insecure-requests"
    base_tag = f'<base href="{html.escape(base)}" target="_blank">' if base else '<base target="_blank">'
    return f'<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{csp}">{base_tag}</head><body>{inner}</body></html>'


def _attr(tag: str, name: str) -> Optional[str]:
    m = re.search(rf"""\b{name}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", tag, re.I)
    return html.unescape(next(g for g in m.groups() if g is not None)) if m else None


def _absolute_css(css: str, base: str) -> str:
    return re.sub(r"""url\(\s*(['"]?)(?!data:)([^'")]+)\1\s*\)""", lambda m: f'url("{urljoin(base, m[2])}")', css).replace("</", "<\\/")


def self_contained(page: str, url: str) -> str:
    page = re.sub(r"<!--.*?-->", "", page, flags=re.S)
    page = re.sub(r"<(script|noscript|iframe|object|template)\b.*?</\1\s*>", "", page, flags=re.S | re.I)
    page = re.sub(r"<(?:base|meta|embed)\b[^>]*>", "", page, flags=re.I)
    css_left = [MAX_CSS]

    def stylesheet(m):
        tag = m[0]
        href = _attr(tag, "href")
        if "stylesheet" not in (_attr(tag, "rel") or "").lower() or not href:
            return ""
        try:
            body, _, final = fetch(urljoin(url, href), css_left[0])
        except (ArchiveError, OSError, ValueError):
            return ""
        css_left[0] -= len(body)
        return "<style>" + _absolute_css(body.decode("utf-8", "replace"), final) + "</style>"

    page = re.sub(r"<link\b[^>]*>", stylesheet, page, flags=re.I)
    images_left = [MAX_IMAGES]

    def image(m):
        tag = m[0]
        src = _attr(tag, "src") or _attr(tag, "data-src")
        if not src or src.startswith("data:") or images_left[0] <= 0:
            return tag
        full = urljoin(url, src)
        try:
            body, kind, _ = fetch(full, min(MAX_IMAGE, images_left[0]))
            if not kind.startswith("image/"):
                raise ArchiveError("not an image")
            images_left[0] -= len(body)
            full = f"data:{kind};base64," + base64.b64encode(body).decode()
        except (ArchiveError, OSError, ValueError):
            pass  # keep the remote link
        alt = html.escape(_attr(tag, "alt") or "")
        return f'<img src="{html.escape(full)}" alt="{alt}" style="max-width:100%;height:auto">'

    page = re.sub(r"<img\b[^>]*>", image, page, flags=re.I)
    page = re.sub(r"</?(?:!doctype|html|head|body)\b[^>]*>", "", page, flags=re.I)
    return _document(page, url)


def visible_text(page: str) -> str:
    text = re.sub(r"<(style|script|svg)\b.*?</\1\s*>", " ", page, flags=re.S | re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())


def _leetcode_post(url: str, topic_id: str) -> str:
    query = "query($t: ID!) { ugcArticleDiscussionArticle(topicId: $t) { title content } }"
    req = urllib.request.Request(
        "https://leetcode.com/graphql/", data=json.dumps({"query": query, "variables": {"t": topic_id}}).encode(),
        headers={"User-Agent": AGENT, "Content-Type": "application/json", "Referer": "https://leetcode.com/"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        post = json.load(r)["data"]["ugcArticleDiscussionArticle"]
    if not post or not post.get("content"):
        raise ArchiveError("LeetCode did not return the text of this post. It may have been deleted.")
    content = post["content"]
    if "\n" not in content:
        content = content.replace("\\n", "\n")
    return markdown_page(f"# {post['title']}\n\n{content}", url)  # the saved view already links to the original


def capture(url: str) -> str:
    """A self-contained HTML document for the article at url."""
    try:
        m = re.match(r"https://leetcode\.com/discuss/(?:post|topic)/(\d+)", url)
        if m:
            return _leetcode_post(url, m[1])
        body, kind, final = fetch(url, MAX_PAGE)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ArchiveError(f"Could not download it: {e}")
    if kind not in ("text/html", "application/xhtml+xml"):
        raise ArchiveError(f"That link is a {kind} file, not an article.")
    charset = re.search(rb"""charset=["']?([\w-]+)""", body[:2048])
    try:
        page = body.decode(charset[1].decode() if charset else "utf-8", "replace")
    except LookupError:
        page = body.decode("utf-8", "replace")
    out = self_contained(page, final)
    if len(visible_text(out)) < 400:
        raise ArchiveError("This site builds its pages with JavaScript, so there is no text to save. Open the original instead.")
    return out


def pack(page: str) -> bytes:
    return gzip.compress(page.encode(), 6)


def unpack(blob: bytes) -> str:
    return gzip.decompress(blob).decode()


# READER_CSS is stored inside every page saved so far, so the app's colors are added when a page is shown. Pages copied whole from a site keep their own.
PALETTE = """<style>
:root { --bg: #1d1f1a; --text: #f3f2ea; --link: #bccf74; --code: #0f100d; --line: #2c2e28; --inline: #2b2d26; --cell: #45483e; --quote: #a5a699; }
html[data-theme=light] { --bg: #fffefa; --text: #1b1c16; --link: #55691f; --code: #f4f2ea; --line: #dfdbcd; --inline: #eae7db; --cell: #dfdbcd; --quote: #62645a; }
article > :first-child { margin-top: 0; } blockquote { border-left-color: var(--link); }
/* read from the left edge like the rest of the page, in a comfortable measure */
body { font: 16px/1.75 ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; } article { max-width: 46rem; margin: 0; padding: 2rem 2.5rem 4rem; }
h1 { font-size: 1.75rem; letter-spacing: -0.02em; margin-top: 0; } h2 { margin-top: 2em; padding-top: 0.25em; } li + li { margin-top: .25em; }
@media (max-width: 640px) { article { padding: 1.25rem 1.25rem 3rem; } }
</style>"""
# for a saved post at its own address; theme.js gives the frame the same
SANDBOX = "allow-popups allow-popups-to-escape-sandbox"


def _absolute_links(page: str) -> str:
    """The app's own policy (base-uri 'self') switches <base> off inside the frame, so relative addresses are completed here."""
    base = re.search(r'<base href="([^"]+)"', page)
    if not base:
        return page

    def complete(m):
        address = html.unescape(m[3])
        return m[0] if address.startswith(("#", "data:")) else f"{m[1]}{m[2]}{html.escape(urljoin(html.unescape(base[1]), address))}{m[2]}"

    return re.sub(r"""(<(?:img|a)\b[^>]*?\s(?:src|href)=)(["'])(.*?)\2""", complete, page, flags=re.I | re.S)


def restyle(page: str) -> str:
    page = _absolute_links(page)
    head, end, tail = page.rpartition("</body>")
    return head + PALETTE + end + tail if end and READER_CSS in page else page


def reader(page: str = "", src: str = "") -> str:
    """The holder of the sandboxed frame an article is read in: a small page travels with it, a saved post has an address (theme.js adds the theme and puts the frame in)."""
    what = f'data-src="{html.escape(src, quote=True)}"' if src else f'data-doc="{html.escape(restyle(page), quote=True)}"'
    return f'<div class="reader-holder" {what}></div>'
