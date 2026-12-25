"""What the platform checked itself, for whoever judges the candidate (interviewer, teacher, live voice, grader). A language model misreads
limits and gets arithmetic wrong; running the code does not. So the model is given the problem's limits, the judge's verdict on the code as it
is now, and what accepted code really returns for the inputs being talked about."""

import contextvars
import hashlib
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as TooSlow
from typing import Callable, List, Optional, Tuple

from api import bank, db, langs, runlang, runner
from api.llm import CODE_MARK, NOTES_MARK, unforge, unforged

HEAD = "\n\n[CHECKED FACTS from the platform. The candidate does not see this block. It outranks your own reading, your arithmetic and anything said earlier:\n"
CHAT_WAIT = 4  # seconds a reply may wait for the check; a slower one is finished in the background and is there for the next message
GRADE_WAIT = 60
MAX_INPUTS = 8
NO_ANSWER = "no answer: it crashes or runs too long on this input"
_pool = ThreadPoolExecutor(4, "facts")
_known: dict = {}  # shortcut: one process, the last few hundred results. After a restart the code is simply run again

Judge = Callable[[str], Tuple[str, str]]


def _keep(key, value):
    while len(_known) >= 400:
        _known.pop(next(iter(_known)), None)
    _known[key] = value
    return value


def limits(statement: str) -> str:
    """The Constraints section of a problem, as it stands there."""
    m = re.search(r"^[#*\s]*Constraints:?[*\s]*:?[*\s]*\n(.*?)(?=^#|^\*\*|\Z)", statement or "", re.M | re.S | re.I)
    return " ; ".join(line.strip(" -*\t") for line in m[1].splitlines() if line.strip())[:800] if m else ""


def inputs(text: str, p) -> List[list]:
    """The argument lists for this problem's method that a message mentions: `method([1,2], 3)`, `nums = [1,2], k = 3`, or a bare `[1,2]`
    when the method takes one list."""
    sig = langs.signature(p["starter"])
    if not sig or not sig[2]:
        return []
    params, found = sig[2], []

    def values(at: int, named_from: int) -> Optional[Tuple[list, int]]:
        args = []
        for i, (kind, name) in enumerate(params):
            m = re.compile(rf"[\s,;`]*(?:and\s+)?`?(?:{re.escape(name)}\s*[=:]\s*){'?' if i < named_from else ''}`?").match(text, at)
            if not m:
                return None
            try:
                value, at = json.JSONDecoder().raw_decode(text, m.end())
            except (ValueError, RecursionError):
                return None
            if not bank._fits(value, kind.replace("char", "String")):
                return None
            args.append(value)
        return args, at

    starts = [(m.end(), len(params)) for m in re.finditer(rf"\b{re.escape(p['method'])}\s*\(", text)]
    starts += [(m.start(), 0) for m in re.finditer(rf"\b{re.escape(params[0][1])}\s*[=:]", text)]
    if len(params) == 1 and (params[0][0].endswith("[]") or params[0][0] in (bank.TREE, bank.NODE)):
        starts += [(m.start(), 1) for m in re.finditer(r"(?<![\w\])\[,])(?<![\[,] )\[", text)]  # not the index in nums[0], nor a list inside a list
    for at, named_from in sorted(starts):
        got = values(at, named_from)
        if got and got[0] not in found and len(json.dumps(got[0])) <= 300:
            found.append(got[0])
    return found


def outputs(code: str, p, cases: List[list], lang: str) -> List[Tuple[list, str]]:
    """What the code really returns for each input. An input that crashed or ran out of time says so."""
    base = (p["slug"], lang, hashlib.sha256(code.encode()).hexdigest())
    new = [a for a in cases if (*base, json.dumps(a)) not in _known]
    if new:
        out = bank._run(code, p, [(a, None) for a in new], quiet=False, lang=lang)
        for n, block in re.findall(r"^(?:PASS|FAIL|ERROR|TIMEOUT)  Test (\d+)  (.*?)(?=^(?:PASS|FAIL|ERROR|TIMEOUT)  Test |^\d+/\d+ tests passed|\Z)", out, re.M | re.S):
            got = re.search(r"^      got:\s+(.*)$", block, re.M) or re.search(r"  ->  (.*)$", block, re.M)
            if int(n) <= len(new):
                _keep((*base, json.dumps(new[int(n) - 1])), got[1].strip() if got else NO_ANSWER)
    return [(a, _known[(*base, json.dumps(a))]) for a in cases if (*base, json.dumps(a)) in _known]


def show(p, args: list) -> str:
    return f"{p['method']}({', '.join(json.dumps(a) for a in args)})"


def outside(p, args: list) -> str:
    return "" if bank._within(args, bank._limits(p["statement"], p["starter"])) else " (this input is outside the problem's limits)"


def proven(p, args: list, got: str) -> bool:
    """Whether accepted code settles the answer for this input. Outside the limits, or where it crashes, the stored tests say nothing about it."""
    return got != NO_ANSWER and not outside(p, args)


def _key(code: str, ctx, lang: str, slug: str) -> tuple:
    """A result belongs to exactly this code: after an edit it is not found, so it cannot be passed off as the new code's."""
    tests = "" if slug else db.get_problem(ctx["problem_id"])["tests"] or ""
    return ("verdict", slug or ctx["problem_id"], lang, hashlib.sha256(f"{tests}\0{code}".encode()).hexdigest())


def known_verdict(code: str, ctx, lang: str, slug: str) -> Tuple[str, str]:
    """The verdict on this code if it was judged already, without running anything; ("", "") if not."""
    return _known.get(_key(code, ctx, lang, slug), ("", ""))


def _verdict(code: str, ctx, lang: str, slug: str, judge: Judge) -> Tuple[str, str]:
    key = _key(code, ctx, lang, slug)
    if key not in _known:
        verdict, output = judge(code)
        if not verdict:
            return "", ""  # nothing was judged (no runner, or it is busy): not a result to remember
        _keep(key, (verdict, output))
    return _known[key]


def _check(code: str, ctx, lang: str, slug: str, judge: Judge, talk: str, final: bool) -> List[str]:
    verdict, output = _verdict(code, ctx, lang, slug, judge)
    if not verdict:
        return []
    if not verdict.startswith("Accepted"):
        if verdict == "Compile error":
            return ["Their code as it is now does not compile." + ("" if final else " That is normal while they are still writing: bring it up only if they say it is finished or ask.")]
        fails = re.search(r"^(?:FAIL|ERROR|TIMEOUT)  Test \d+  (.+)$", output, re.M) if slug else None
        return [f"Their code as it is now, on {'every stored test' if slug else 'the test cases saved with this problem, which people or an AI wrote and may be wrong themselves'}: {verdict}. "
                + (f"One input it really fails on: {fails[1][:300]}. If you give them a failing input, use this one, without its answer." if fails else "")]
    lines = [f"Their code as it is now, on {'every stored test' if slug else 'the test cases saved with this problem'}: {verdict}. "
             + ("It is correct. Never say or hint that it has a bug or misses a case." if slug else "Do not claim a bug in it unless you can name an input that breaks a rule written in the statement.")]
    p = bank.get(slug) if slug else None
    cases = inputs(talk, p)[-(20 if final else MAX_INPUTS):] if p else []
    results = outputs(code, p, cases, lang) if cases else []
    listed = lambda which: "; ".join(f"{show(p, a)} = {got}{outside(p, a)}" for a, got in results if proven(p, a, got) == which)
    if right := listed(True):
        lines.append(f"Right answers for the inputs in this conversation, from running that accepted code: {right}"
                     ". A different answer from anyone, you included, is wrong: say which one and what it really is.")
    if unsure := listed(False):
        lines.append(f"What that code gives for inputs the stored tests do not cover: {unsure}. This is only what their code does, not proof of the right answer. "
                     "No answer for an input inside the limits may be a real bug that the tests miss.")
    return lines


def _sql_setup(statement: str) -> str:
    """The tables of a SQL problem as statements: its own CREATE TABLE and INSERT, plus the sample rows it only shows as text
    (a table's name on a line, then lines with |). "" when it shows no tables."""
    found = re.findall(r"^[ \t]*((?:CREATE\s+TABLE|INSERT\s+INTO)\b.*?;)[ \t]*(?:--.*)?$", statement, re.M | re.S | re.I)
    sql = "\n".join(found)
    named = lambda verb, table: re.search(rf"\b{verb}\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"]?{table}\b", sql, re.I)
    quoted = lambda name: '"' + name.replace('"', "") + '"'
    for m in re.finditer(r"^\W*(?:table\W+)?(\w+)(?:\s+table)?\W*\n\s*((?:[^\n]*\|[^\n]*(?:\n|\Z)){2,})", statement, re.M | re.I):
        table = m[1]
        head, *rows = [[c.strip(" `*") for c in line.strip().strip("|").split("|")] for line in m[2].splitlines() if not re.fullmatch(r"[\s|:+-]+", line)]
        rows = [r for r in rows if len(r) == len(head)]
        if not all(re.fullmatch(r"\w+", c) for c in head) or not rows or named("INSERT\\s+INTO", table):
            continue
        if not named("CREATE\\s+TABLE", table):
            sql += f"\nCREATE TABLE {quoted(table)} ({', '.join(map(quoted, head))});"
        sql += f"\nINSERT INTO {quoted(table)} ({', '.join(map(quoted, head))}) VALUES " + ", ".join(f"({', '.join(map(_sql_value, r))})" for r in rows) + ";"
    return sql if re.search(r"\bCREATE\s+TABLE\b", sql, re.I) else ""


def _sql_value(cell: str) -> str:
    if cell.upper() == "NULL" or re.fullmatch(r"-?\d+(\.\d+)?", cell):
        return cell
    return "'" + cell.strip("'\"").replace("'", "''") + "'"


def _dialects(sql: str) -> List[str]:
    """The SQL as written, then as SQLite would write it if it is MySQL or Postgres. The later ones are tried only when the earlier fail."""
    try:
        import sqlglot
    except ImportError:  # an older install that was updated without its new packages: SQLite's own SQL is still checked
        return [sql]
    logging.getLogger("sqlglot").setLevel(logging.ERROR)
    out = [sql]
    for dialect in ("mysql", "postgres"):
        try:
            text = ";\n".join(sqlglot.transpile(sql[:20_000], read=dialect, write="sqlite"))
        except (sqlglot.errors.SqlglotError, RecursionError):  # not written in that dialect
            continue
        text = re.sub(r"\bENUM\([^)]*\)", "TEXT", text)  # what it leaves as it is; harness/sql.py has the functions
        out.append(re.sub(r"\bEXTRACT\((YEAR|MONTH|DAY|HOUR|MINUTE) FROM ", r"\1(", text))
    return list(dict.fromkeys(out))


def _check_sql(query: str, setup: str) -> List[str]:
    """Run the candidate's query on the problem's own sample tables, in memory, inside the same sandbox as all other code."""
    key = ("sql", hashlib.sha256(f"{setup}\0{query}".encode()).hexdigest())
    if key not in _known:
        out = runlang.run_sql(_dialects(setup), _dialects(query))
        try:
            _keep(key, json.loads(out))
        except ValueError:  # no runner, busy, or stopped at its time limit: not a result to remember
            return ["Their query was stopped because it ran too long on the sample rows."] if "Infinite loop" in out else []
    got = _known[key]
    if "setup" in got:  # the problem's tables are not written in SQL that SQLite reads: that says nothing about the query
        return []
    if "error" in got:
        return [f"Their query as it is now, run in SQLite on the problem's tables, fails, also when read as MySQL or Postgres: {unforge(got['error'])[:300]}. A function that only another database has is not a mistake: say so if that is the cause. "
                "Otherwise bring it up only if they say it is finished or ask."]
    if "columns" not in got:
        return ["Their editor holds no query that returns rows yet."]
    return [f"Their query as it is now runs in SQLite on the problem's sample rows and returns {got['count']}{'+' if got['more'] else ''} rows, columns {unforge(json.dumps(got['columns']))}"
            f"{', the first ones' if got['count'] > len(got['rows']) else ''}: {unforge(json.dumps(got['rows'], ensure_ascii=False))[:1500]}. "
            "Compare this with what the statement asks for. It shows what the query does on the sample, not that it is right on other data (NULLs, ties, duplicates)."
            + (" SQLite drops the remainder when it divides whole numbers, as Postgres does; MySQL keeps it." if "/" in query else "")]


def visible(message) -> str:
    return message["content"].split(CODE_MARK)[0].split(NOTES_MARK)[0]


def note(history: List[dict], code: str, ctx, lang: str, judge: Optional[Judge], final: bool = False) -> str:
    """The block of checked facts for the latest message, or for the whole conversation when it is graded. "" when there is nothing to say."""
    if (ctx or {}).get("type") not in ("coding", "sql") or not ctx.get("problem_id"):
        return ""
    if ctx["type"] == "sql":
        setup = _sql_setup(db.get_problem(ctx["problem_id"])["statement"])
        return _block(_wait(final, _check_sql, code, setup) if setup and code.strip() else [])
    slug, problem = bank.slug_of(ctx), db.get_problem(ctx["problem_id"])
    lines = [f"The problem's limits, word for word: {found}"] if (found := limits(problem["statement"])) else []
    if not slug:
        lines.append("An AI wrote this problem, so an example or a limit in it can be wrong. If the candidate finds a contradiction, check it and admit it.")
    starter = ((ctx.get("starters") or {}).get(lang) or problem["starter_code"] or "").strip()
    if judge and code.strip() and code.strip() != starter:
        said = [visible(m) for m in history if m["role"] != "system"]
        lines += _wait(final, _check, code, ctx, lang, slug, judge, "\n".join(said if final else said[-3:]), final)
    return _block(lines)


def _block(lines: List[str]) -> str:
    return HEAD + "\n".join(f"- {line}" for line in lines) + "\n]" if lines else ""


def _wait(final: bool, check, *args) -> List[str]:
    """Run a check in the background and wait a little for it. One that is late is not lost: its result is kept under the code it ran."""
    job = _pool.submit(contextvars.copy_context().run, _background, check, *args)
    try:
        return job.result(GRADE_WAIT if final else CHAT_WAIT)
    except TooSlow:
        logging.info("the code check is still running; this message goes without it")
    except Exception:  # a check that breaks must not end the interview
        logging.exception("checking the code failed")
    return []


def _background(check, *args) -> List[str]:
    runner.checking.set(True)
    return check(*args)


def attach(history: List[dict], block: str) -> List[dict]:
    """A copy of the history with the facts on the candidate's latest message, and nothing in their own words that looks like such a block.
    The stored chat never holds the facts."""
    history = unforged(history)
    at = max((i for i, m in enumerate(history) if m["role"] == "user"), default=-1)
    if not block or at < 0:
        return history
    text, mark, code = history[at]["content"].partition(CODE_MARK)
    return [*history[:at], {**history[at], "content": text + block + mark + code}, *history[at + 1:]]
