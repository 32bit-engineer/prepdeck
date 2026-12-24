"""api/reading.py turns any page of the web into an article of our own: nothing of its markup may pass, and its text must."""

import base64
import io
import re
import time
from html.parser import HTMLParser

import pytest
from PIL import Image

from api import archive, reading

TEXT = "This is a paragraph with enough words in it to count as a real part of an article, and not as a menu or a date."
TAGS = {"a", "b", "strong", "i", "em", "code", "kbd", "samp", "var", "sub", "sup", "mark", "s", "del", "ins", "abbr", "cite", "q", "small", "br", "img", "p", "ul", "ol", "li", "dl", "dt", "dd", "blockquote", "pre",
        "figure", "figcaption", "hr", "details", "summary", "div", "table", "tbody", "tr", "td", "th", "h2", "h3", "h4"}
ATTRS = {"href", "target", "rel", "data-to", "id", "src", "alt", "width", "height", "loading", "decoding", "referrerpolicy", "class", "tabindex", "role", "aria-label", "colspan", "rowspan", "start"}
HOSTILE = [
    "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<svg onload=alert(1)><script>alert(1)</script></svg>", "<iframe srcdoc='<script>alert(1)</script>'></iframe>", "<math><mi xlink:href='javascript:alert(1)'>x</mi></math>",
    "<a href='javascript:alert(1)'>x</a>", "<a href=' java\nscript:alert(1)'>x</a>", "<a href='&#106;avascript:alert(1)'>x</a>", "<a href='data:text/html,<script>alert(1)</script>'>x</a>", "<a href='//evil.example/x' onclick=alert(1)>x</a>",
    "<a href='https://a.example/\"onmouseover=\"alert(1)'>x</a>", "<img src='https://a.example/x.png\" onerror=\"alert(1)'>", "<img alt='\" onerror=\"alert(1)' src='https://a.example/x.png'>", "<img src='data:text/html;base64,PHNjcmlwdD4='>",
    "<h2 id='\"><script>alert(1)</script>'>A heading</h2><a href='#\"><script>alert(1)</script>'>there</a>", "<pre class='language-\"><script>alert(1)</script>'>x &lt;script&gt;</pre>", "<style>*{display:none}</style>", "<base href='javascript:alert(1)//'>",
    "<form action=https://evil.example><input name=password><button>Go</button></form>", "<table><tr><td colspan='9999999' onclick=alert(1)>a</td><td>b</td></tr></table>", "<ol start='1\" onclick=\"alert(1)'><li>x</li></ol>", "&lt;script&gt;alert(1)&lt;/script&gt;",
    "<p style='position:fixed;inset:0' class='topbar' data-bridge='learn_bridge' data-act='x'>over the app</p>", "<custom-tag onclick=alert(1)>x</custom-tag>", "<scr<script>ipt>alert(1)</scr</script>ipt>", "<!--><script>alert(1)</script>-->", "<details ontoggle=alert(1) open><summary onclick=alert(1)>x</summary>y</details>",
]


class Check(HTMLParser):
    """Fails on anything that is not on our lists."""

    def handle_starttag(self, tag, attrs):
        assert tag in TAGS, f"<{tag}>"
        for name, value in attrs:
            assert name in ATTRS, f"{name} on <{tag}>"
            assert name not in ("href", "src") or re.match(r"(https?://|mailto:|#$|/)", value), value
            assert name != "class" or value == "read-table", value
            assert name != "id" or re.fullmatch(r"[sx]-[\w-]+", value), value


def page(inner: str) -> str:
    return f"<html><head><title>T</title></head><body><nav><a href='/'>Home</a></nav><article><h1>The title</h1><p>{TEXT}</p>{inner}<p>{TEXT}</p></article><footer>Copyright</footer></body></html>"


@pytest.mark.parametrize("evil", HOSTILE)
@pytest.mark.parametrize("whole", [False, True])
def test_nothing_of_a_page_but_its_text_gets_through(evil, whole):
    shown = reading.article(page(evil) + evil, "The title", "https://a.example/post/", whole, image=lambda data: "/saved/1/img/00")["html"]
    Check().feed(shown)
    assert shown.count(TEXT) == 2 and "<script" not in shown.lower() and "evil.example/x\" onclick" not in shown


def test_the_article_is_found_and_what_stands_around_it_is_left_out():
    inner = f"<h2>First part</h2><p>{TEXT}</p><h4>A detail</h4><p>{TEXT}</p><div class='related-posts'><a href='/other'>Read this next</a></div>"
    a = reading.article(page(inner), "The title", "https://a.example/post/")
    assert a["html"].startswith("<p>This is a paragraph") and a["html"].count(TEXT) == 4
    assert all(x not in a["html"] for x in ("Home", "Copyright", "Read this next", "The title"))
    assert a["outline"] == [("s-1", "First part", 2), ("s-2", "A detail", 3)] and '<h2 id="s-1">First part</h2>' in a["html"] and '<h3 id="s-2">' in a["html"]  # no level is skipped
    assert a["excerpt"] == TEXT and a["words"] == 4 * len(TEXT.split()) + 4


def test_a_page_written_in_markdown_is_shown_whole():
    a = reading.article(archive.markdown_page("# Bridge\n\nShort.\n\n## Example\n\n```java\nint a = 1 < 2;\n```\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\nFrom a book, under the MIT license.", "https://raw.example.org/repo/bridge/"), "Bridge", whole=True, code=lambda text, lang: f"<pre>{lang}|{text.replace('<', '&lt;')}</pre>")
    assert a["html"].startswith("<p>Short.</p>") and "<pre>java|int a = 1 &lt; 2;</pre>" in a["html"] and a["html"].endswith("under the MIT license.</p>")
    assert "<th>A</th><th>B</th>" in a["html"] and "<td>1</td><td>2</td>" in a["html"]


def test_addresses_are_completed_and_links_inside_the_page_stay_inside():
    shown = reading.article(page("<p><a href='../c?d=1&amp;e=2'>there</a> <a href='#note'>below</a> <img src='etc/a.png'></p><p id='note'>The note.</p>"), "", "https://a.example/repo/bridge/")["html"]
    assert 'href="https://a.example/repo/c?d=1&amp;e=2" target="_blank" rel="noopener noreferrer"' in shown and 'src="https://a.example/repo/bridge/etc/a.png"' in shown
    assert 'data-to="x-note"' in shown and "#note" not in shown  # the address of the page stays the article's


def test_a_picture_keeps_its_place_until_it_is_there():
    png = io.BytesIO()
    Image.new("RGB", (640, 360)).save(png, "PNG")
    data = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()
    kept = page(f"<img src='{data}'><img src=\"data:image/png;base64,AAAA\"><img src='https://a.example/i.png' width='800' height='600'>").replace("'", '"')
    shown = reading.article(kept, image=lambda d: "/img/" + reading.picture_key(d))["html"]
    key = re.search(r'src="/img/(\w+)" alt="" width="640" height="360"', shown)[1]
    assert reading.picture(kept, key) == (png.getvalue(), "image/png") and reading.picture(kept, "nope") is None
    assert 'width="800" height="600"' in shown and shown.count("width=") == 2  # a damaged one has no size, and breaks nothing


@pytest.mark.parametrize("tag, inner", [("div", ""), ("span", ""), ("b", ""), ("blockquote", ""), ("ul", "<li>"), ("ol", "<li><p>"), ("dl", "<dd>"), ("table", "<tr><td>"), ("details", ""), ("figure", ""), ("pre", ""), ("a", "")])
def test_a_page_cannot_hang_or_break_the_reader(tag, inner):
    start = time.time()
    for deep in (30, 5000):
        reading.article(f"<{tag}>{inner}" * deep + TEXT + f"</{tag}>" * deep)
        reading.article(f"<{tag}>{inner}" * deep)  # nothing in it
    assert time.time() - start < 5
