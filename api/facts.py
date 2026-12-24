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

from api import bank, db, langs, runner
from api.llm import CODE_MARK, NOTES_MARK

HEAD = "\n\n[CHECKED FACTS from the platform. The candidate does not see this block. It outranks your own reading, your arithmetic and anything said earlier:\n"
CHAT_WAIT = 4  # seconds a reply may wait for the check; a slower one is finished in the background and is there for the next message
GRADE_WAIT = 60
MAX_INPUTS = 8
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
                _keep((*base, json.dumps(new[int(n) - 1])), got[1].strip() if got else "no answer: it crashes or runs too long on this input")
    return [(a, _known[(*base, json.dumps(a))]) for a in cases if (*base, json.dumps(a)) in _known]


def show(p, args: list) -> str:
    return f"{p['method']}({', '.join(json.dumps(a) for a in args)})"


def outside(p, args: list) -> str:
    return "" if bank._within(args, bank._limits(p["statement"], p["starter"])) else " (this input is outside the problem's limits)"


def _verdict(code: str, ctx, lang: str, slug: str, judge: Judge) -> Tuple[str, str]:
    tests = "" if slug else db.get_problem(ctx["problem_id"])["tests"] or ""
    key = ("verdict", slug or ctx["problem_id"], lang, hashlib.sha256(f"{tests}\0{code}".encode()).hexdigest())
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
    if cases:
        lines.append("Right answers for the inputs in this conversation, from running that accepted code: "
                     + "; ".join(f"{show(p, a)} = {got}{outside(p, a)}" for a, got in outputs(code, p, cases, lang))
                     + ". A different answer from anyone, you included, is wrong: say which one and what it really is.")
    return lines


def visible(message) -> str:
    return message["content"].split(CODE_MARK)[0].split(NOTES_MARK)[0]


def note(history: List[dict], code: str, ctx, lang: str, judge: Optional[Judge], final: bool = False) -> str:
    """The block of checked facts for the latest message, or for the whole conversation when it is graded. "" when there is nothing to say."""
    if (ctx or {}).get("type") != "coding" or not ctx.get("problem_id"):
        return ""
    slug, problem = bank.slug_of(ctx), db.get_problem(ctx["problem_id"])
    lines = [f"The problem's limits, word for word: {found}"] if (found := limits(problem["statement"])) else []
    if not slug:
        lines.append("An AI wrote this problem, so an example or a limit in it can be wrong. If the candidate finds a contradiction, check it and admit it.")
    starter = ((ctx.get("starters") or {}).get(lang) or problem["starter_code"] or "").strip()
    if judge and code.strip() and code.strip() != starter:
        said = [visible(m) for m in history if m["role"] != "system"]
        job = _pool.submit(contextvars.copy_context().run, _background, code, ctx, lang, slug, judge, "\n".join(said if final else said[-3:]), final)
        try:
            lines += job.result(GRADE_WAIT if final else CHAT_WAIT)
        except TooSlow:
            logging.info("the code check is still running; this message goes without it")
        except Exception:  # a check that breaks must not end the interview
            logging.exception("checking the code failed")
    return HEAD + "\n".join(f"- {line}" for line in lines) + "\n]" if lines else ""


def _background(*args) -> List[str]:
    runner.checking.set(True)
    return _check(*args)


def attach(history: List[dict], block: str) -> List[dict]:
    """A copy of the history with the facts on the candidate's latest message. The stored chat never holds them."""
    at = max((i for i, m in enumerate(history) if m["role"] == "user"), default=-1)
    if not block or at < 0:
        return history
    text, mark, code = history[at]["content"].partition(CODE_MARK)
    return [*history[:at], {**history[at], "content": text + block + mark + code}, *history[at + 1:]]
