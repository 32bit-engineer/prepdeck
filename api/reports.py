"""Real interview reports from the feed (api/feed.py) to ground a problem written for a company.
When the candidate asks for a company ("Amazon", "Atlassian LLD"), the best reports about it are told to the problem writer as reference, and shown to the candidate under the problem.
Only what the feed keeps is used: the title and a 280-character excerpt, never a full post. It is a filter by company and then the feed's own quality score, not a search by meaning:
there are about 130 reports, and the company name is what a person asks by. Nothing here runs unless a company in the request has reports."""
import json
import re
from typing import Any, Dict, List

from api import db

NOT_A_COMPANY = {"interview", "experience", "sde", "software", "senior", "technical", "the", "my", "how", "got", "cracked", "selected", "offer", "intern", "internship", "campus"}
MAX = 3


def companies() -> set:
    """The names the reports are about: the first word of a title that starts at least two reports."""
    firsts = [(re.findall(r"[A-Za-z]{3,}", r["title"]) or [""])[0].lower() for r in db.query("SELECT title FROM feed_items WHERE kind = 'experiences'", shared=True)]
    return {w for w in set(firsts) if w and w not in NOT_A_COMPANY and firsts.count(w) >= 2}


def pick(requirements: str) -> List[Dict[str, Any]]:
    """The best reports about the company named in the request, best first; [] when it names none that has reports."""
    asked = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", requirements or "")} & companies()
    if not asked:
        return []
    rows = [json.loads(r["data"]) for r in db.query("SELECT data FROM feed_items WHERE kind = 'experiences' ORDER BY rank DESC", shared=True)]
    return [d for d in rows if any(re.search(rf"\b{c}\b", d["title"], re.I) for c in asked)][:MAX]


def note(reports: List[Dict[str, Any]]) -> str:
    if not reports:
        return ""
    return ("\n\nREAL INTERVIEW REPORTS about the company asked for (what candidates wrote about their rounds; reference for what this company asks and how it asks it. "
            "Write a new problem in that spirit, never a question copied from a report, and do not mention the reports):\n"
            + "\n".join(f"- {r['title']}: {r['excerpt']}" for r in reports))


def sources(reports: List[Dict[str, Any]]) -> str:
    """The line under the problem that says what it drew on."""
    return "\n\n*Written with these real interview reports in mind: " + "; ".join(f"[{r['title'][:70]}]({r['url']})" for r in reports) + "*" if reports else ""
