"""The problem bank: LeetCode-style problems with test cases, built once from the public newfacade/LeetCodeDataset.

The bank is not part of the repository. The first time the app starts without it, `ensure_async()` downloads the dataset
(about 100 MB) in the background and builds data/problem_bank.db; the Problems tab shows the progress. Set
BANK_AUTO_DOWNLOAD=0 to turn that off and run `python -m api.bank --download` (or `python -m api.bank <folder with the two
.jsonl files>`) yourself. Nothing from the dataset is executed: signatures are read with ast.parse, values with ast.literal_eval. Test cases are stored as JSON and fed to the
candidate's method by a small Java reflection harness, so trees, lists and large inputs need no code generation."""

import ast
import hashlib
import json
import os
import random
import re
import sqlite3
import shutil
import sys
import threading
import time
import urllib.request
import zlib
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any, Dict, List, Optional

from api import db, runner

ROOT = Path(__file__).resolve().parent.parent
DATASET = "https://huggingface.co/datasets/newfacade/LeetCodeDataset/resolve/main/LeetCodeDataset-{}.jsonl"
PARTS = ("train", "test")
LADDERS = json.loads((ROOT / "resources" / "ladders.json").read_text())
MAX_CASES = 120
MAX_TEST_BYTES = 1_500_000
REVISIT_DAYS = 7


def path() -> Path:
    return Path(os.getenv("BANK_DB") or ROOT / "data" / "problem_bank.db")


# ---------------------------------------------------------------- import

TREE, NODE, NODES = "TreeNode", "ListNode", "ListNode[]"
TYPES = {  # python annotation -> kind
    "int": "int", "float": "double", "bool": "boolean", "str": "String",
    "List[int]": "int[]", "List[float]": "double[]", "List[bool]": "boolean[]", "List[str]": "String[]",
    "List[List[int]]": "int[][]", "List[List[str]]": "String[][]",
    "Optional[TreeNode]": TREE, "TreeNode": TREE, "Optional[ListNode]": NODE, "ListNode": NODE,
    "List[Optional[ListNode]]": NODES,
}
RETURNS = {"List[List[int]]": "List<List<Integer>>", "List[List[str]]": "List<List<String>>", "List[str]": "List<String>", "List[bool]": "List<Boolean>"}
SEVERAL_ANSWERS = re.compile(
    r"return any(?! order)|any of (them|the)|any valid|any such|any one of|multiple (valid )?(answers|solutions)|find any (matrix|peak)|represent a valid split|is also a valid|is also accepted|also be accepted|are also valid|also correct|you may return any",
    re.I,
)
# How answers are compared where the statement's own words do not settle it. 0: as they are, 1: the outer list in any order,
# 2: the lists inside it too, 3: only the lists inside (answer[0] and answer[1] mean different things)
ORDER = {
    **dict.fromkeys(("3sum", "4sum", "group-anagrams", "subsets", "subsets-ii", "combination-sum", "combination-sum-ii", "combinations", "combination-sum-iii",
                     "factor-combinations", "group-shifted-strings", "find-duplicate-file-in-system"), 2),
    **dict.fromkeys(("find-critical-and-pseudo-critical-edges-in-minimum-spanning-tree", "find-the-difference-of-two-arrays"), 3),
    # "return all ..." without naming an order
    **dict.fromkeys(("palindrome-partitioning", "word-search-ii", "path-sum-ii", "palindrome-pairs", "expression-add-operators", "majority-element-ii",
                     "find-all-duplicates-in-an-array", "find-all-numbers-disappeared-in-an-array", "concatenated-words"), 1),
    "reveal-cards-in-increasing-order": 0,  # "any order" is about the deck you start from: the answer is that order
}
SEVERAL_SLUGS = {"rearrange-string-k-distance-apart"}  # more than one right answer, and the statement does not say so


def _pairs(nums, target) -> int:
    seen, n = {}, 0
    for x in nums:
        n += seen.get(target - x, 0)
        seen[x] = seen.get(x, 0) + 1
    return n


def _nearest_sums(nums, target) -> int:
    """How many different sums of three numbers are equally near the target."""
    nums, best, sums = sorted(nums), None, set()
    for i in range(len(nums) - 2):
        lo, hi = i + 1, len(nums) - 1
        while lo < hi:
            total = nums[i] + nums[lo] + nums[hi]
            away = abs(total - target)
            if best is None or away < best:
                best, sums = away, set()
            if away == best:
                sums.add(total)
            lo, hi = (lo + 1, hi) if total < target else (lo, hi - 1)
    return len(sums)


def _smallest_windows(s, t, expected) -> int:
    need, size = Counter(t), len(expected)
    if not size:
        return 1
    have = Counter(s[:size])
    found = set()
    for i in range(len(s) - size + 1):
        if i:
            have[s[i - 1]] -= 1
            have[s[i + size - 1]] += 1
        if all(have[c] >= n for c, n in need.items()):
            found.add(s[i:i + size])
    return len(found)


def _starts(gas, cost) -> int:
    def round_trip(at):
        tank = 0
        for k in range(len(gas)):
            tank += gas[(at + k) % len(gas)] - cost[(at + k) % len(gas)]
            if tank < 0:
                return False
        return True
    return sum(map(round_trip, range(len(gas)))) if sum(gas) >= sum(cost) else 1


def _cut_is_clear(ranked, k) -> bool:
    """Is the k-th best really better than the next one?"""
    ranked = sorted(ranked)
    return not 0 < k < len(ranked) or ranked[k - 1] != ranked[k]


# These statements promise one right answer, but some generated cases have several, so a right solution would fail them.
# slug -> does this case keep the promise?
ONE_ANSWER = {
    "two-sum": lambda a, e: _pairs(*a) == 1,
    "length-of-last-word": lambda a, e: bool(a[0].strip()),  # "at least one word"
    "two-sum-ii-input-array-is-sorted": lambda a, e: _pairs(*a) == 1 and a[0] == sorted(a[0]),
    "3sum-closest": lambda a, e: _nearest_sums(*a) == 1,
    "minimum-window-substring": lambda a, e: _smallest_windows(*a, e) == 1,
    "gas-station": lambda a, e: _starts(*a) == 1,
    "top-k-frequent-elements": lambda a, e: _cut_is_clear([-n for n in Counter(a[0]).values()], a[1]),
    "closest-binary-search-tree-value-ii": lambda a, e: _cut_is_clear([abs(x - a[1]) for x in a[0] if x is not None], a[2]),
    "most-frequent-number-following-key-in-an-array": lambda a, e: _cut_is_clear([-n for n in Counter(y for x, y in zip(a[0], a[0][1:]) if x == a[1]).values()], 1),
}
# "- `1 <= nums[i] <= 10^4`", as markdown() writes it. A number like 230 may be a damaged 2^30, so a limit with one of those is not used.
_NUMBER = r"(-?(?:\d+ \* )?\d+(?:\^\d+)?)"
LIMIT = re.compile(rf"^- `{_NUMBER} <= (\w+)(\.length|\[i\])? <= {_NUMBER}`$", re.M)
DAMAGED = re.compile(r"-?2([3-9]|[1-6]\d)")


def _number(text: str) -> int:
    sign, times, base, power = re.fullmatch(r"(-?)(?:(\d+) \* )?(\d+)(?:\^(\d+))?", text).groups()
    return (-1 if sign else 1) * int(times or 1) * int(base) ** int(power or 1)


def _limits(statement: str, starter: str) -> list:
    """The simple limits a statement gives: [(which argument, "" or ".length" or "[i]", lowest, highest)]."""
    names = [p.split()[-1] for p in re.search(r"\w+\((.*)\) \{", starter)[1].split(", ") if p]
    return [(names.index(name), part, _number(low), _number(high)) for low, name, part, high in LIMIT.findall(statement.rpartition("**Constraints:**")[2])
            if name in names and not DAMAGED.fullmatch(low) and not DAMAGED.fullmatch(high)]


def _within(args, limits) -> bool:
    for i, part, low, high in limits:
        value = args[i]
        if part and not isinstance(value, (list, str) if part == ".length" else list):
            continue
        for x in [len(value)] if part == ".length" else value if part else [value]:
            if isinstance(x, (int, float)) and not isinstance(x, bool) and not low <= x <= high:
                return False
    return True


# Cases whose stored answer is wrong or whose input the problem forbids: {slug: [mark of the case]}. Each one was checked against solutions by
# different authors or against the rules in its own statement. Most stored answers here are Python error messages.
WRONG = json.loads((ROOT / "resources" / "wrong_cases.json").read_text())


def _mark(args, expected) -> str:
    return hashlib.sha256(json.dumps([args, expected], separators=(",", ":")).encode()).hexdigest()[:16]


MIN_CASES = 10
MIN_REVIEWED = 6  # enough for a problem whose cases were checked one by one (WRONG)
CHECKED = 6  # PRAGMA user_version of a bank whose cases went through settle()


def settle(con) -> None:
    """Leave only problems and cases with one right answer, and cases inside the limits the statement gives: a right solution may
    size an array by them, or read the first letter of a word that is never empty. Also run once on a bank built by an earlier version."""
    con.executemany("UPDATE bank SET ordering = ? WHERE slug = ?", [(order, slug) for slug, order in ORDER.items()])
    for slug, title, statement in con.execute("SELECT slug, title, statement FROM bank WHERE instr(statement, ?) > 0", ("\\r\n",)).fetchall():
        con.execute("UPDATE bank SET statement = ? WHERE slug = ?", (mended(title, statement), slug))
    for slug, statement in con.execute("SELECT slug, statement FROM bank").fetchall():
        if slug in SEVERAL_SLUGS or SEVERAL_ANSWERS.search(statement):
            con.execute("DELETE FROM bank WHERE slug = ?", (slug,))
    for slug, statement, starter, blob in con.execute("SELECT slug, statement, starter, tests FROM bank").fetchall():
        limits, one = _limits(statement, starter), ONE_ANSWER.get(slug)
        cases = json.loads(zlib.decompress(blob))
        bits = 63 if "long" in starter else 31
        wrong = set(WRONG.get(slug, ()))
        kept = [c for c in cases if _holds(c, bits) and not (wrong and _mark(*c) in wrong)]  # a number the solution's own types cannot hold fails every answer
        if len(kept) < (MIN_REVIEWED if wrong else MIN_CASES):
            con.execute("DELETE FROM bank WHERE slug = ?", (slug,))
            continue
        for fine in (one, lambda args, _: _within(args, limits)):
            left = [c for c in kept if fine(*c)] if fine else kept
            if len(left) >= MIN_CASES:
                kept = left
        if len(kept) < len(cases):
            con.execute("UPDATE bank SET tests = ?, ntests = ? WHERE slug = ?", (_pack(kept), len(kept), slug))
    con.execute(f"PRAGMA user_version = {CHECKED}")


def _pack(cases) -> bytes:
    return zlib.compress(json.dumps(cases, separators=(",", ":")).encode(), 9)


def _literal(node):
    for n in ast.walk(node):
        for field, value in ast.iter_fields(n):
            values = value if isinstance(value, list) else [value]
            for i, x in enumerate(values):
                if isinstance(x, ast.Name) and x.id in ("null", "true", "false"):
                    c = ast.Constant({"null": None, "true": True, "false": False}[x.id])
                    if isinstance(value, list):
                        value[i] = c
                    else:
                        setattr(n, field, c)
    if isinstance(node, ast.Name) and node.id in ("null", "true", "false"):
        return {"null": None, "true": True, "false": False}[node.id]
    return ast.literal_eval(node)


def _fits(value, kind: str) -> bool:
    """Is this a usable value for that Java type?"""
    num = lambda x: isinstance(x, int) and not isinstance(x, bool)
    checks = {
        "int": num, "long": num, "double": lambda x: num(x) or isinstance(x, float),
        "boolean": lambda x: isinstance(x, bool), "String": lambda x: isinstance(x, str),
    }
    if kind in checks:
        return checks[kind](value)
    if kind == TREE:
        return value is None or (isinstance(value, list) and all(x is None or num(x) for x in value))
    if kind == NODE:
        return value is None or (isinstance(value, list) and all(num(x) for x in value))
    if kind == NODES:
        return isinstance(value, list) and all(_fits(x, NODE) for x in value)
    if kind.endswith("[]"):
        return isinstance(value, (list, tuple)) and all(_fits(x, kind[:-2]) for x in value)
    return False


def _holds(value, bits: int) -> bool:
    if isinstance(value, (list, tuple)):
        return all(_holds(x, bits) for x in value)
    return not isinstance(value, int) or -2**bits <= value < 2**bits


def _big(value) -> bool:
    if isinstance(value, (list, tuple)):
        return any(_big(x) for x in value)
    return isinstance(value, int) and not isinstance(value, bool) and not -2**31 <= value < 2**31


def _signature(starter: str):
    tree = ast.parse(starter.rstrip() + "\n        pass")
    defs = [f for c in tree.body if isinstance(c, ast.ClassDef) and c.name == "Solution" for f in c.body if isinstance(f, ast.FunctionDef)]
    if len(defs) != 1 or defs[0].returns is None:
        return None
    f = defs[0]
    clean = lambda a: ast.unparse(a).replace("'", "") if a is not None else ""
    params = [(a.arg, clean(a.annotation)) for a in f.args.args[1:]]
    ret = clean(f.returns)
    if ret not in TYPES or any(t not in TYPES for _, t in params):
        return None
    if sum(TYPES[t] == TREE for _, t in params) > 1 and any(t == "TreeNode" for _, t in params):
        return None  # nodes that must be the same object as one inside the tree, e.g. lowest common ancestor
    return f.name, params, ret


def _cases(record, names: List[str], kinds: List[str], ret: str):
    out, size = [], 0
    for io in record.get("input_output") or []:
        try:
            call = ast.parse(f"f({io['input']})", mode="eval").body
            given = {k.arg: _literal(k.value) for k in call.keywords}
            args = [given[n] for n in names]
            raw = io["output"]
            if not isinstance(raw, str):
                continue
            if ret == "String":
                expected = raw[1:-1] if len(raw) > 1 and raw[0] == raw[-1] and raw[0] in "'\"" else raw
                if raw == "None":
                    continue
            else:
                expected = _literal(ast.parse(raw.strip(), mode="eval").body)
        except (SyntaxError, ValueError, KeyError, TypeError, MemoryError, RecursionError):
            continue
        if len(given) != len(names) or not _fits(expected, ret) or not all(_fits(a, k) for a, k in zip(args, kinds)):
            continue  # includes generated cases whose expected value is None: those break the problem's own constraints
        line = json.dumps([args, expected], separators=(",", ":"))
        if size + len(line) > MAX_TEST_BYTES:
            continue
        out.append((args, expected))
        size += len(line)
        if len(out) == MAX_CASES:
            break
    return out


def java_starter(name: str, names: List[str], kinds: List[str], ret: str) -> str:
    params = ", ".join(f"{k} {n}" for k, n in zip(kinds, names))
    return f"public class Solution {{\n    public {ret} {name}({params}) {{\n        \n    }}\n}}"


STRAY = re.compile(r"(?:\\r)+[ \t]*$", re.M)  # some texts of the dataset end their lines with a written-out \\r


def mended(title: str, statement: str) -> str:
    """A stored statement that still has the stray marks: they hid its examples and constraints from markdown(), so it is taken apart and made again."""
    text, block = [], False
    for line in statement.split("\n")[1:]:  # without its title
        if line.startswith("```"):
            block = not block
            text.append("")
        else:
            text.append(line if block else re.sub(r"\\([\\`*_<>\[\]#|])", r"\1", line))
    return tidy(markdown(title, "\n".join(text)))


def markdown(title: str, text: str) -> str:
    out, block = [f"## {title}", ""], []
    constraints = False

    def flush():
        if block:
            out.extend(["```text", *block, "```", ""])
            block.clear()

    for line in STRAY.sub("", text.replace("\xa0", " ")).split("\n"):
        s = line.strip()
        if re.match(r"(Example \d+:|Example:)$", s):
            flush()
            out.extend([f"**{s}**", ""])
        elif s == "Constraints:":
            flush()
            constraints = True
            out.extend(["**Constraints:**", ""])
        elif s.startswith(("Input:", "Output:", "Explanation:")) or (block and s):
            block.append(line.rstrip())
        elif not s:
            flush()
        elif constraints and not s.startswith("Follow"):
            s = re.sub(r"(?<![\d.])10([3-9]|1[0-8])(?!\d)", r"10^\1", s)
            s = re.sub(r"(?<![\d.])231(?!\d)", "2^31", s)
            out.append("- `" + s.replace("`", "") + "`")
        else:
            out.extend([re.sub(r"([\\`*_<>\[\]#|])", r"\\\1", s), ""])
    flush()
    return "\n".join(out).strip()


def title_of(slug: str) -> str:
    small = {"a", "an", "and", "at", "for", "in", "of", "on", "or", "the", "to", "with"}
    roman = {"i", "ii", "iii", "iv", "v"}
    words = slug.split("-")
    return " ".join(w.upper() if w in roman and i else w if w in small and i else w[:1].upper() + w[1:] for i, w in enumerate(words))


def convert(record) -> Optional[Dict[str, Any]]:
    description = record.get("problem_description") or ""
    if SEVERAL_ANSWERS.search(description) or record["task_id"] in SEVERAL_SLUGS:
        return None  # more than one correct output: comparing with one expected value would fail right answers
    try:
        sig = _signature(record["starter_code"])
    except SyntaxError:
        return None
    if not sig:
        return None
    name, params, ret_py = sig
    names = [n for n, _ in params]
    kinds = [TYPES[t] for _, t in params]
    ret = TYPES[ret_py]
    cases = _cases(record, names, kinds, ret)
    if len(cases) < MIN_CASES:
        return None
    # a few generated cases ignore the constraints and overflow an int: drop those, unless big values are the norm here
    fitting = [(a, e) for a, e in cases if not (ret in ("int", "int[]") and _big(e)) and not any(_big(x) for x, k in zip(a, kinds) if k in ("int", "int[]", "int[][]"))]
    if len(fitting) >= max(MIN_CASES, 0.8 * len(cases)):
        cases = fitting
    for i, k in enumerate(kinds):
        if k in ("int", "int[]", "int[][]") and any(_big(a[i]) for a, _ in cases):
            kinds[i] = k.replace("int", "long")
        if k == "String[][]" and names[i] in ("board", "grid", "matrix") and all(len(c) == 1 for a, _ in cases for row in a[i] for c in row):
            kinds[i] = "char[][]"
    shown_ret = RETURNS.get(ret_py, ret)
    if ret in ("int", "int[]") and any(_big(e) for _, e in cases):
        shown_ret = ret.replace("int", "long")
    slug = record["task_id"]
    title = title_of(slug)
    order = ORDER.get(slug, 1 if re.search(r"\bany order\b", description, re.I) and ret not in ("int", "double", "boolean", "String", TREE, NODE) else 0)
    return {
        "slug": slug, "num": record.get("question_id") or 0, "title": title, "difficulty": record["difficulty"],
        "tags": record.get("tags") or [], "statement": tidy(markdown(title, description)),
        "starter": java_starter(name, names, kinds, shown_ret), "method": name, "ordering": order, "cases": cases,
    }


def build(folder: str, out: Optional[Path] = None, progress=None) -> int:
    out = Path(out or path())
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    n = 0
    with closing(sqlite3.connect(tmp)) as con, con:
        con.execute("""CREATE TABLE bank (slug TEXT PRIMARY KEY, num INTEGER, title TEXT, difficulty TEXT, tags TEXT, statement TEXT,
                       starter TEXT, method TEXT, ordering INTEGER, ntests INTEGER, tests BLOB)""")
        for part in ("train", "test"):
            with open(Path(folder) / f"LeetCodeDataset-{part}.jsonl") as f:
                for line in f:
                    p = convert(json.loads(line))
                    if not p:
                        continue
                    con.execute("INSERT OR IGNORE INTO bank VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                (p["slug"], p["num"], p["title"], p["difficulty"], json.dumps(p["tags"]), p["statement"], p["starter"], p["method"], p["ordering"], len(p["cases"]), _pack(p["cases"])))
                    n += 1
                    if progress and n % 100 == 0:
                        progress(n)
        settle(con)
    tmp.replace(out)
    return n


# ---------------------------------------------------------------- first-run setup

status = {"state": "idle", "message": ""}  # idle | working | failed | ready
_lock = threading.Lock()


def _say(message: str) -> None:
    status["message"] = message
    print(f"[problem bank] {message}", flush=True)


def download(folder: Path) -> None:
    """Fetch the two dataset files. A finished file is kept, so a retry (or a restart) carries on where it stopped."""
    folder.mkdir(parents=True, exist_ok=True)
    for i, part in enumerate(PARTS, 1):
        target = folder / f"LeetCodeDataset-{part}.jsonl"
        if target.exists():
            continue
        partial = target.with_suffix(".part")
        with urllib.request.urlopen(DATASET.format(part), timeout=30) as r, open(partial, "wb") as f:
            total, got, shown = int(r.headers.get("Content-Length") or 0), 0, -1
            while chunk := r.read(1 << 20):
                f.write(chunk)
                got += len(chunk)
                if got // (8 << 20) != shown:  # a message every 8 MB
                    shown = got // (8 << 20)
                    _say(f"Downloading the problems, file {i} of {len(PARTS)}: {got >> 20}" + (f" of {total >> 20}" if total else "") + " MB")
        if total and got != total:
            partial.unlink()
            raise OSError("the download was cut short")
        partial.replace(target)


def setup() -> None:
    """Download and build the bank. Runs in a thread; the outcome is in `status`."""
    folder = path().parent / "bank-download"
    try:
        status["state"] = "working"
        download(folder)
        _say("Building the bank, about a minute. Nothing more to do after this.")
        n = build(str(folder), progress=lambda n: _say(f"Building the bank: {n} problems so far"))
        shutil.rmtree(folder, ignore_errors=True)
        status["state"] = "ready"
        _say(f"Ready: {n} problems.")
    except OSError as err:  # no network, a full disk, a cut connection
        status["state"] = "failed"
        _say(f"Could not download the problem bank ({err}). Check your internet connection and try again.")
    except Exception as err:  # a damaged download: start from scratch next time
        shutil.rmtree(folder, ignore_errors=True)
        status["state"] = "failed"
        _say(f"Could not build the problem bank ({type(err).__name__}: {err}). Try again.")


def ensure_async() -> str:
    """Start building the bank in the background when it is missing. Returns the state."""
    with _lock:
        if status["state"] == "working":
            return "working"
        if count():
            status["state"] = "ready"
            try:
                with closing(sqlite3.connect(path())) as con, con:
                    if con.execute("PRAGMA user_version").fetchone()[0] < CHECKED:
                        settle(con)
            except sqlite3.Error as err:  # a read-only or busy file: the bank still works as it was
                print(f"[problem bank] Could not check the stored cases ({err}).", flush=True)
        elif os.getenv("BANK_AUTO_DOWNLOAD", "1") == "0":
            status.update(state="failed", message="Automatic download is off (BANK_AUTO_DOWNLOAD=0). Run: .venv/bin/python -m api.bank --download")
        else:
            status.update(state="working", message="Starting the download...")
            threading.Thread(target=setup, name="problem-bank", daemon=True).start()
        return status["state"]


# ---------------------------------------------------------------- queries

def _query(sql: str, *args) -> List[Dict[str, Any]]:
    if not path().exists():
        return []
    try:
        with closing(sqlite3.connect(f"file:{path()}?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute(sql, args)]
    except sqlite3.DatabaseError:  # a file that is not a bank (yet): treat it as missing
        return []


def count() -> int:
    rows = _query("SELECT COUNT(*) AS n FROM bank")
    return rows[0]["n"] if rows else 0


def totals() -> Dict[str, int]:
    """How many questions the bank has of each difficulty."""
    return {r["difficulty"]: r["n"] for r in _query("SELECT difficulty, COUNT(*) AS n FROM bank GROUP BY difficulty")} if count() else {}


def any_slug(difficulty: str, skip=()) -> str:
    """A random problem of this difficulty that is not in skip, or "" when the bank is not there yet."""
    rows = _query("SELECT slug FROM bank WHERE difficulty = ? ORDER BY RANDOM() LIMIT ?", difficulty, len(skip) + 1)
    return next((r["slug"] for r in rows if r["slug"] not in skip), "")


def get(slug: str) -> Optional[Dict[str, Any]]:
    rows = _query("SELECT * FROM bank WHERE slug = ?", slug)
    return rows[0] if rows else None


def info(slugs: List[str]) -> Dict[str, Dict[str, Any]]:
    marks = ",".join("?" * len(slugs))
    return {r["slug"]: r for r in _query(f"SELECT slug, num, title, difficulty, ntests FROM bank WHERE slug IN ({marks})", *slugs)}


_tags_cache: Dict[Any, List[str]] = {}


def tags() -> List[str]:
    """Every tag in the bank. The bank only changes when it is rebuilt, so the list is kept until the file changes."""
    try:
        stamp = path().stat().st_mtime_ns
    except OSError:
        return []
    if stamp not in _tags_cache:
        _tags_cache.clear()
        _tags_cache[stamp] = sorted({t for r in _query("SELECT tags FROM bank") for t in json.loads(r["tags"])})
    return list(_tags_cache[stamp])


def search(text: str, difficulty: str, tag: str, page: int, size: int = 15):
    where = """(? = '' OR instr(replace(lower(title), '-', ' '), lower(?)) > 0 OR CAST(num AS TEXT) = ?)
               AND (? = 'All' OR difficulty = ?) AND (? = 'All' OR instr(tags, ?) > 0)"""
    text = " ".join((text or "").replace("-", " ").split())
    args = (text, text, text.lstrip("#0"), difficulty, difficulty, tag, json.dumps(tag))
    rows = _query(f"SELECT COUNT(*) AS n FROM bank WHERE {where}", *args)
    total = rows[0]["n"] if rows else 0
    page = max(0, min(page, (total - 1) // size))
    return _query(f"SELECT slug, num, title, difficulty, tags, ntests FROM bank WHERE {where} ORDER BY num LIMIT ? OFFSET ?", *args, size, page * size), total, page


def solved() -> Dict[str, List[float]]:
    """slug -> times of every accepted submission, oldest first."""
    out: Dict[str, List[float]] = {}
    for r in db.query("""SELECT p.bank_slug AS slug, s.created_at AS at FROM submissions s JOIN attempts a ON a.id = s.attempt_id JOIN problems p ON p.id = a.problem_id
                         WHERE p.bank_slug != '' AND s.verdict LIKE 'Accepted%' ORDER BY s.created_at"""):
        out.setdefault(r["slug"], []).append(r["at"])
    return out


def ladder_steps(ladder: Dict[str, Any], have: Dict[str, Any]) -> List[Dict[str, str]]:
    """The problems of one pattern, easiest first. Each slot takes its first candidates that are in the bank."""
    steps, used = [], set()
    for stage, wanted in (("warmup", 1), ("build", 2), ("disguised", 1)):
        picked = [s for s in ladder[stage] if s in have and s not in used][:wanted]
        used.update(picked)
        steps += [{"stage": stage, "slug": s} for s in picked]
    return steps


def all_ladders() -> List[Dict[str, Any]]:
    have = info(sorted({s for l in LADDERS for k in ("warmup", "build", "disguised") for s in l[k]}))
    done = solved()
    out = []
    for l in LADDERS:
        steps = [{**s, **have[s["slug"]], "solved": s["slug"] in done} for s in ladder_steps(l, have)]
        first = next((s for s in steps if s["stage"] == "build"), None)
        times = done.get(first["slug"], []) if first else []
        due = times[0] + REVISIT_DAYS * 86400 if times else None
        revisit = {"slug": first["slug"] if first else "", "due": due, "solved": bool(due) and any(t >= due for t in times)}
        out.append({**l, "steps": steps, "revisit": revisit, "done": sum(s["solved"] for s in steps) + revisit["solved"], "total": len(steps) + 1})
    return out


def for_pattern(name: str, difficulty: str, skip: set, limit: int) -> List[Dict[str, Any]]:
    """Problems to practise a pattern with: its ladder first, then others carrying the same tag."""
    ladder = next((l for l in LADDERS if l["name"] == name), None)
    if not ladder or limit <= 0:
        return []
    curated = [s for k in ("warmup", "build", "disguised") for s in ladder[k]]
    have = info(curated)
    out = [have[s] for s in dict.fromkeys(curated) if s in have and s not in skip and have[s]["difficulty"] == difficulty][:limit]
    if len(out) < limit and ladder.get("tag"):
        taken = skip | {r["slug"] for r in out}
        rows = _query("SELECT slug, num, title, difficulty, ntests FROM bank WHERE difficulty = ? AND instr(tags, ?) > 0 ORDER BY num", difficulty, json.dumps(ladder["tag"]))
        out += [r for r in rows if r["slug"] not in taken][: limit - len(out)]
    return out


def similar(limit: int = 2, each: int = 3) -> List[Dict[str, Any]]:
    """For the problems solved most recently: unsolved problems on the same pattern."""
    done = solved()
    out, seen = [], set()
    for slug in sorted(done, key=lambda s: -done[s][-1]):
        ladder = next((l for l in LADDERS if any(slug in l[k] for k in ("warmup", "build", "disguised"))), None)
        p = get(slug)
        if not ladder or not p or ladder["name"] in seen:
            continue
        seen.add(ladder["name"])
        skip = set(done)
        picks = for_pattern(ladder["name"], p["difficulty"], skip, each)
        if len(picks) < each and p["difficulty"] == "Easy":
            picks += for_pattern(ladder["name"], "Medium", skip, each - len(picks))
        if picks:
            out.append({"because": p["title"], "pattern": ladder["name"], "problems": picks})
        if len(out) == limit:
            break
    return out


def tidy(statement: str) -> str:
    """The dataset lost its superscripts, and its follow-up question sticks to the last constraint."""
    return re.sub(r"\n+(Follow[- ]up):[ \t]*", r"\n\n**\1:** ", statement.replace("O(n2)", "O(n^2)"))


def open_problem(slug: str, topic: str = "") -> int:
    """The id of this problem in the user's own history, created on first use."""
    p = get(slug)
    if not p:
        raise ValueError("That problem is not in the problem bank.")
    rows = db.query("SELECT id FROM problems WHERE bank_slug = ?", slug)
    if rows:
        return rows[0]["id"]
    if not topic:
        topic = next((l["name"] for l in LADDERS for k in ("warmup", "build", "disguised") if slug in l[k]), "") or (json.loads(p["tags"]) or ["Problem bank"])[0]
    with db.transaction() as con:  # looked up again inside: two tabs can open it for the first time at once
        if row := con.execute("SELECT id FROM problems WHERE bank_slug = ?", (slug,)).fetchone():
            return row["id"]
        return con.execute(
            "INSERT INTO problems (created_at, type, topic, difficulty, title, statement, starter_code, model, tests, bank_slug) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (time.time(), "coding", topic, p["difficulty"], p["title"], p["statement"], p["starter"], "problem-bank", visible_tests(p), slug),
        ).lastrowid


# ---------------------------------------------------------------- running

def _cases_of(p) -> list:
    return json.loads(zlib.decompress(p["tests"]))


def _line(method: str, args, expected) -> str:
    inside = ", ".join(json.dumps(a, separators=(",", ":")) for a in args)
    return f"{method}({inside}){runner.SEP}{json.dumps(expected, separators=(',', ':'))}"


def visible_tests(p) -> str:
    lines = [_line(p["method"], a, e) for a, e in _cases_of(p)]
    short = sorted(range(len(lines)), key=lambda i: (len(lines[i]) > 300, i))[:3]
    return "\n".join(lines[i] for i in short)


def with_examples(slug: str, text: str) -> str:
    """The test cases for a new attempt: the problem's own examples, whatever was deleted last time, then the ones the learner added."""
    p = get(slug)
    if not p:
        return text
    own = visible_tests(p).splitlines()
    return "\n".join(own + [line for line in (text or "").splitlines() if line.strip() not in ("", "=>") and line not in own])


def slug_of(ctx) -> str:
    p = db.get_problem(ctx["problem_id"]) if ctx and ctx.get("problem_id") else None
    return p["bank_slug"] if p else ""


def _run(code: str, p, cases: list, quiet: bool, lang: str = "java") -> str:
    if lang != "java":
        from api import runlang
        return runlang.run_bank(code, p, cases, quiet, lang)
    data = "".join(json.dumps(a, separators=(",", ":")) + "\t" + json.dumps(e, separators=(",", ":")) + "\n" for a, e in cases)
    harness = (Path(__file__).parent / "RunBank.java").read_text()
    return runner._build_and_run(code, "RunBank", harness, (p["method"], str(p["ordering"]), "quiet" if quiet else "all"), {"cases.tsv": data})


def _value(text: str):
    """A test value as JSON, or the same written the Java way: new int[]{1,2}, 'a', 5L."""
    try:
        return json.loads(text)
    except ValueError:
        pass
    parts = re.split(r'("(?:\\.|[^"\\])*")', text)  # leave string literals alone
    for i in range(0, len(parts), 2):
        t = re.sub(r"\bnew\s+\w+(?:\s*\[\s*\])+\s*", "", parts[i])
        t = re.sub(r"'(\\?.)'", lambda m: json.dumps(m[1]), t)
        t = re.sub(r"(?<=\d)[lLfFdD]\b", "", t).replace("{", "[").replace("}", "]")
        parts[i] = t
    return json.loads("".join(parts))


def run(code: str, tests_text: str, slug: str, lang: str = "java") -> str:
    """Run the test cases in the editor box, which the candidate may have changed or added to."""
    p = get(slug)
    if not p:
        return "This problem is no longer in the problem bank."
    cases = []
    for n, (call, expected) in enumerate(runner.parse_tests(tests_text), 1):
        m = re.fullmatch(r"\w+\((.*)\)", call, re.S)
        try:
            cases.append((_value(f"[{m[1]}]"), _value(expected)))
        except (TypeError, ValueError):
            return f"Test {n} isn't written in this problem's format. Use plain values, for example:\n{visible_tests(p).splitlines()[0]}"
    if not cases:
        return "No test cases. Add one per line, for example:\n" + visible_tests(p).splitlines()[0]
    return _run(code, p, cases, quiet=False, lang=lang)


def submit(code: str, slug: str, lang: str = "java") -> str:
    """Run every stored test case, including the ones never shown."""
    p = get(slug)
    if not p:
        return "This problem is no longer in the problem bank."
    cases = _cases_of(p)
    out = _run(code, p, cases, quiet=True, lang=lang)
    return out if not _all_passed(out, len(cases)) or _honest(code, p, cases, lang) else UNSURE


UNSURE = "Your code passed every test, but a second run to confirm it gave a different result, so nothing was saved. Submit again. If it keeps happening, look for random values, time limits it only just meets, or results that depend on an earlier call."


def _all_passed(output: str, n: int) -> bool:
    return re.findall(r"^(\d+/\d+) tests passed", output, re.M)[-1:] == [f"{n}/{n}"]


def _plain(value):
    """A value without what the judge may ignore: order, and None or [] for an empty tree or list."""
    return sorted((_plain(v) for v in value), key=json.dumps) if isinstance(value, list) else [] if value is None else value


def _decoy(cases: list, at: int):
    """A wrong answer for this case that looks like a right one: another case's answer, or its own a little changed."""
    right = cases[at][1]
    other = [e for _, e in cases if type(e) is type(right) and _plain(e) != _plain(right) and not (isinstance(e, float) and abs(e - right) < 0.01)]
    if other:
        return random.choice(other)
    if isinstance(right, bool):
        return not right
    if isinstance(right, (int, float)):
        return right + 1
    return right + "x" if isinstance(right, str) else [*right, right[-1]] if right else None


def _honest(code: str, p, cases: list, lang: str) -> bool:
    """The code runs in the same process as the judge, so it could print a perfect score itself, or read the expected answers from their file.
    So a perfect score is run again with a few answers secretly wrong: only code that works out its own results fails exactly those."""
    changed = list(cases)
    wrong = {}
    for at in random.sample(range(len(cases)), len(cases)):
        if len(wrong) < min(3, len(cases)) and (decoy := _decoy(cases, at)) is not None:  # 3: a quiet run names no more failures than that
            wrong[at + 1] = changed[at] = (cases[at][0], decoy)
    out = _run(code, p, changed, quiet=True, lang=lang)
    return ({int(n) for n in re.findall(r"^FAIL  Test (\d+)  ", out, re.M)} == set(wrong)
            and re.findall(r"^(\d+)/\d+ tests passed", out, re.M)[-1:] == [str(len(cases) - len(wrong))])


if __name__ == "__main__":
    if sys.argv[1:] == ["--download"]:
        setup()
        sys.exit(0 if status["state"] == "ready" else 1)
    if len(sys.argv) != 2:
        sys.exit("usage: python -m api.bank --download\n   or: python -m api.bank <folder with LeetCodeDataset-train.jsonl and LeetCodeDataset-test.jsonl>")
    print(f"{build(sys.argv[1])} problems written to {path()}")
