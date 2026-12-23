"""Study material for design interviews.

SOLID is written for this app (resources/learn/). Patterns come from iluwatar/java-design-patterns (MIT) and the system designs
from donnemartin/system-design-primer (CC BY 4.0), downloaded the first time a topic is opened and cached in the database."""

import html
import re
from pathlib import Path
from typing import Optional

from api import archive, db

LOCAL = Path(__file__).resolve().parent.parent / "resources" / "learn"
PATTERNS = "https://raw.githubusercontent.com/iluwatar/java-design-patterns/master/{}/README.md"
DESIGNS = "https://raw.githubusercontent.com/donnemartin/system-design-primer/master/solutions/system_design/{}/README.md"


def _patterns(*slugs):
    return [(s, s.replace("-", " ").capitalize().replace(" api ", " API ")) for s in slugs]


CATALOG = [
    ("playbook", "Interview playbook", None, [
        ("starting-an-interview", "How to start an interview"), ("answering-questions", "How to start answering a question"),
        ("ending-an-interview", "How to end an interview"), ("negotiation", "Negotiating the offer"),
    ]),
    ("solid", "SOLID principles", None, [
        ("single-responsibility", "Single responsibility"), ("open-closed", "Open/closed"), ("liskov-substitution", "Liskov substitution"),
        ("interface-segregation", "Interface segregation"), ("dependency-inversion", "Dependency inversion"),
    ]),
    ("creational", "Creational patterns", PATTERNS, _patterns("factory-method", "abstract-factory", "builder", "singleton", "prototype")),
    ("structural", "Structural patterns", PATTERNS, _patterns("adapter", "bridge", "composite", "decorator", "facade", "flyweight", "proxy")),
    ("behavioral", "Behavioral patterns", PATTERNS, _patterns("chain-of-responsibility", "command", "iterator", "mediator", "observer", "state", "strategy", "template-method")),
    ("architecture", "Architectural patterns", PATTERNS, _patterns(
        "layered-architecture", "hexagonal-architecture", "microservices-api-gateway", "event-driven-architecture",
        "command-query-responsibility-segregation", "event-sourcing", "saga", "circuit-breaker",
    )),
    ("system-design", "System designs", DESIGNS, [
        ("pastebin", "Pastebin / URL shortener"), ("twitter", "Twitter timeline and search"), ("web_crawler", "Web crawler"),
        ("social_graph", "Social network graph"), ("query_cache", "Search query cache"), ("sales_rank", "Amazon sales ranking"),
        ("mint", "Personal finance (Mint)"), ("scaling_aws", "Scaling to millions of users on AWS"),
    ]),
]


def _find(key: str):
    category, _, slug = key.partition("/")
    for cat, _, source, topics in CATALOG:
        for s, title in topics:
            if (cat, s) == (category, slug):
                return source, slug, title
    return None


def title_of(key: str) -> Optional[str]:
    found = _find(key)
    return found[2] if found else None


def page(key: str) -> str:
    """The topic as a self-contained HTML document that starts with its name. Raises archive.ArchiveError."""
    out = _page(key)
    first = re.search(r"<article>\s*(<h1\b)?", out)
    return out if not first or first[1] else out.replace("<article>", f"<article><h1>{html.escape(title_of(key))}</h1>", 1)


def _page(key: str) -> str:
    found = _find(key)
    if not found:
        raise archive.ArchiveError("That topic does not exist.")
    source, slug, _ = found
    if source is None:
        return archive.markdown_page((LOCAL / f"{slug}.md").read_text())
    rows = db.query("SELECT page FROM learn_pages WHERE key = ?", key, shared=True)
    if rows:
        return archive.unpack(rows[0]["page"])
    url = source.format(slug)
    try:
        body, _, _ = archive.fetch(url, 1_000_000)
    except OSError as e:
        raise archive.ArchiveError(f"Could not download this topic: {e}")
    text = re.sub(r"\A---\n.*?\n---\n", "", body.decode("utf-8", "replace"), flags=re.S)
    if source == DESIGNS:
        credit = "From [system-design-primer](https://github.com/donnemartin/system-design-primer) by Donne Martin, CC BY 4.0."
    else:
        credit = "From [java-design-patterns](https://github.com/iluwatar/java-design-patterns) by Ilkka Seppälä and contributors, MIT license."
    out = archive.markdown_page(f"{text}\n\n---\n\n{credit}", url)
    db.execute("INSERT OR REPLACE INTO learn_pages VALUES (?, ?)", key, archive.pack(out), shared=True)
    return out
