"""Written solutions for bank problems: several approaches each, from the simplest to the best, adapted from the MIT-licensed articles of
github.com/neetcode-gh/leetcode (licence in resources/solutions/). resources/solutions/articles.zip holds only what passed the bank's own tests.

Rebuild it with: python -m api.articles <folder with the articles/*.md> <cache file>. It runs every approach in every language, about an hour."""

import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from api import bank

STORE = Path(__file__).resolve().parent.parent / "resources" / "solutions" / "articles.zip"
LANGS = ("python", "java", "cpp", "javascript")
CREDIT = "*Adapted from the [NeetCode articles](https://github.com/neetcode-gh/leetcode) (MIT licence, © 2022 neetcode-gh). The code was run against this problem's tests.*"


def body(slug: str, lang: str) -> str:
    """The approaches for this problem in this language as markdown, or "" when there is no tested article."""
    if not slug or not STORE.exists():
        return ""
    with zipfile.ZipFile(STORE) as store:
        return render(json.loads(store.read(f"{slug}.json")), lang) if f"{slug}.json" in store.NameToInfo else ""


def render(article: Dict[str, Any], lang: str) -> str:
    parts = []
    for run in article["runs"].get(lang, []):
        a = article["approaches"][run["at"]]
        note = "Too slow for the largest tests" if run["slow"] else "Passes all tests"
        title = a["title"] if run["label"].lower() in a["title"].lower() else f"{run['label']}: {a['title']}"
        parts.append(f"### {title}\n\n**{note}**\n\n{a['text']}\n\n```{lang}\n{a['code'][lang]}\n```\n\n{a['cost']}\n")
    return "\n".join([*parts, CREDIT]) if parts else ""


# ---------------------------------------------------------------- reading an article

SIGNS = {"cdot": "*", "times": "*", "log": "log", "le": "<=", "leq": "<=", "ge": ">=", "geq": ">=", "neq": "!=", "lfloor": "floor(", "rfloor": ")", "lceil": "ceil(", "rceil": ")",
         "oplus": "XOR", "dots": "...", "ldots": "...", "cdots": "...", "approx": "~", "bmod": "mod", "equiv": "=", "in": "in", "infty": "infinity", "pm": "+/-", "left": "", "right": ""}


def _math(m) -> str:
    """$O(n \\log n)$ as `O(n log n)`: the page has no maths renderer, and as code its * and _ stay as they are."""
    t = (m[1] or m[2]).strip()
    for _ in range(3):
        t = re.sub(r"\\d?frac\{([^{}]*)\}\{([^{}]*)\}", r"(\1)/(\2)", t)
        t = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", t)
        t = re.sub(r"\\(?:text|mathbin|mathrm|vec)\{([^{}]*)\}", r"\1", t)
    t = re.sub(r"\\binom\{([^{}]*)\}\{([^{}]*)\}", r"C(\1, \2)", t)
    t = re.sub(r"\\pmod\{([^{}]*)\}", r"(mod \1)", t)
    t = re.sub(r"\\([a-zA-Z]+)", lambda s: SIGNS.get(s[1], s[1]), t)
    t = re.sub(r"\\([,;! ])", " ", t).replace("\\", "")
    t = re.sub(r"\{([^{}]*)\}", lambda s: s[1] if len(s[1]) < 2 else f"({s[1]})", t)
    return "`" + " ".join(t.split()) + "`"


def tidy(text: str) -> str:
    """Prose as this app shows it. Fenced and inline code is left alone."""
    out = []
    for part in re.split(r"(```.*?```|`[^`\n]*`)", text, flags=re.S):
        if not part.startswith("`"):
            part = re.sub(r"\$\$(.+?)\$\$|\$([^$\n]+)\$", _math, part, flags=re.S)
            part = re.sub(r"<br\s*/?>|^---\s*$", "", part, flags=re.M)
            part = re.sub(r"^#{3,}\s+(.+)$", r"**\1**", part, flags=re.M)
        out.append(part)
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()


def parse(text: str) -> List[Dict[str, Any]]:
    """The numbered approaches of one article: title, explanation, complexity and the code in each language."""
    out = []
    for part in re.split(r"(?m)^(?=## )", text):
        head = re.match(r"## \d+\.\s*(.+)", part)
        tabs = re.search(r"::tabs-start(.*?)::tabs-end", part, re.S)
        if not head or not tabs:
            continue
        code = {lang: c.strip() for lang, c in re.findall(r"^```(\w+)\n(.*?)^```", tabs[1], re.M | re.S) if lang in LANGS}
        before, after = part[head.end():tabs.start()], part[tabs.end():]
        cost = re.split(r"(?m)^### Time & Space Complexity\s*$", after)[-1]
        out.append({"title": head[1].strip(), "text": tidy(before), "cost": tidy(cost), "code": code})
    return out


def _cost(approach, what: str) -> Optional[tuple]:
    """(size with every variable at 64, the variables), read from "Time complexity: `O(n log n)`", or None when it is not a plain formula."""
    m = re.search(what + r" complexity:?\**:?\s*`O\((.*)\)`", approach["cost"])
    if not m or "!" in m[1]:
        return None
    t = re.sub(r"(?<=\d)(?=[a-zA-Z(])|(?<=\))\s*(?=[\w(])", "*", m[1].replace("^", "**"))
    names = set(re.findall(r"[a-zA-Z]\w*", t)) - {"log", "sqrt"}
    t = re.sub(r"\bsqrt\s*(\w+|\([^()]*\))", "8", t)
    t = re.sub(r"\blog\s*(\w+|\([^()]*\))", "6", t)
    t = re.sub(r"(?<=[\w)])\s+(?=[\w(])", "*", t)
    t = re.sub(r"[a-zA-Z]\w*", "64", t)
    if not re.fullmatch(r"[\d+*/() ]{1,60}", t) or t.count("**") > 2:
        return None
    try:
        return float(eval(t, {"__builtins__": {}})), names  # digits and operators only, checked above
    except (SyntaxError, ArithmeticError, TypeError):
        return None


def label(approaches: List[Dict[str, Any]], runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Order the approaches that work so the best is last, and name each: Brute force, Better, Alternative (as good as the best) or Optimal."""
    time_of = lambda r: _cost(approaches[r["at"]], "Time")
    space_of = lambda r: _cost(approaches[r["at"]], "Space")
    fast = [r for r in runs if not r["slow"]]
    best = fast[-1]
    for r in reversed(fast):  # the last one, unless an earlier one is plainly faster: the same variables and a smaller formula
        a, b = time_of(r), time_of(best)
        if a and b and a[1] == b[1] and a[0] < b[0]:
            best = r
    rest = [r for r in runs if r is not best]
    for n, r in enumerate(rest):
        same = time_of(r) is not None and time_of(r) == time_of(best)
        brute = re.search(r"brute|naive", approaches[r["at"]]["title"], re.I) or (n == 0 and not same)
        r["label"] = "Alternative" if same and space_of(r) == space_of(best) else "Brute force" if brute else "Better"
    best["label"] = "Optimal"
    return [*rest, best]


# ---------------------------------------------------------------- building the store

def judge(code: str, p, cases: list, lang: str) -> str:
    out = bank._run(code, p, cases, quiet=True, lang=lang)
    return "ok" if bank._all_passed(out, len(cases)) else "slow" if re.search(r"^TIMEOUT|^Stopped after", out, re.M) else "bad: " + out[:300]


def build(folder: str, cache_file: str, only: Optional[set] = None, workers: int = 4) -> None:
    import hashlib
    import threading
    from concurrent.futures import ThreadPoolExecutor
    texts = {f.stem: parse(f.read_text()) for f in sorted(Path(folder).glob("*.md"))}
    problems = {r["slug"]: r for r in bank._query("SELECT * FROM bank")}
    cache_path, lock = Path(cache_file), threading.Lock()
    cache = dict(json.loads(line) for line in cache_path.read_text().splitlines()) if cache_path.exists() else {}

    def check(code: str, slug: str, lang: str) -> str:
        key = hashlib.sha256(f"{slug}\0{lang}\0{code}".encode()).hexdigest()
        if key not in cache:
            verdict = judge(code, problems[slug], bank._cases_of(problems[slug]), lang)
            with lock, cache_path.open("a") as f:
                cache[key] = verdict
                f.write(json.dumps([key, verdict]) + "\n")
        return cache[key]

    def named(name: str) -> str:
        """The bank's name for an article that goes by another: same method, and one of its Python solutions passes all of that problem's tests."""
        codes = [a["code"]["python"] for a in texts[name] if "python" in a["code"]]
        methods = {m[1] for c in codes if (m := re.search(r"class Solution\b.*?def (\w+)\(self", c, re.S))}
        return next((s for s, p in problems.items() if p["method"] in methods and s not in texts and any(check(c, s, "python") == "ok" for c in codes)), "")

    def one(name: str):
        slug = name if name in problems else named(name)
        if not slug or not texts[name] or (only and slug not in only):
            return None
        article = {"approaches": texts[name], "runs": {}}
        for lang in LANGS:
            runs = []
            for at, a in enumerate(texts[name]):
                verdict = check(a["code"][lang], slug, lang) if lang in a["code"] else "bad"
                if verdict in ("ok", "slow"):
                    runs.append({"at": at, "slow": verdict == "slow"})
            if any(not r["slow"] for r in runs):
                article["runs"][lang] = label(texts[name], runs)
        used = {r["at"] for runs in article["runs"].values() for r in runs}
        for at, a in enumerate(article["approaches"]):
            article["approaches"][at] = {**a, "code": {k: v for k, v in a["code"].items() if any(r["at"] == at for r in article["runs"].get(k, []))}} if at in used else {}
        return (slug, json.dumps(article, ensure_ascii=False)) if article["runs"] else None

    rows, order = [], sorted(texts, key=lambda n: not any(n in l[k] for l in bank.LADDERS for k in ("warmup", "build", "disguised")))
    if only:
        order = [n for n in order if n in only]
    with ThreadPoolExecutor(workers) as pool:
        for n, row in enumerate(pool.map(one, order), 1):
            rows += [row] if row else []
            if n % 25 == 0:
                print(f"{n} of {len(order)} articles, {len(rows)} usable", flush=True)
    out = STORE if not only else STORE.with_suffix(".sample")
    tmp = out.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as store:
        for slug, text in sorted(dict(reversed(rows)).items()):
            store.writestr(zipfile.ZipInfo(f"{slug}.json"), text, zipfile.ZIP_DEFLATED, 9)  # no date in it: the same articles make the same file
    tmp.replace(out)
    print(f"{len(dict(rows))} problems written to {out}")


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2], set(sys.argv[3:]))
