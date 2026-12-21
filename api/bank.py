"""The problem bank: LeetCode-style problems with test cases, built once from the public newfacade/LeetCodeDataset.

The bank is not part of the repository. The first time the app starts without it, `ensure_async()` downloads the dataset
(about 100 MB) in the background and builds data/problem_bank.db; the Problems tab shows the progress. Set
BANK_AUTO_DOWNLOAD=0 to turn that off and run `python -m api.bank --download` (or `python -m api.bank <folder with the two
.jsonl files>`) yourself. Nothing from the dataset is executed: signatures are read with ast.parse, values with ast.literal_eval. Test cases are stored as JSON and fed to the
candidate's method by a small Java reflection harness, so trees, lists and large inputs need no code generation."""

import ast
import json
import os
import re
import sqlite3
import shutil
import sys
import threading
import time
import urllib.request
import zlib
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
    r"return any(?! order)|any of (them|the)|any valid|any such|any one of|multiple (valid )?(answers|solutions)|is also a valid|is also accepted|also be accepted|are also valid|also correct|you may return any",
    re.I,
)
UNORDERED_INSIDE = {"3sum", "4sum", "group-anagrams", "subsets", "subsets-ii", "combination-sum", "combination-sum-ii", "combinations"}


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


def markdown(title: str, text: str) -> str:
    out, block = [f"## {title}", ""], []
    constraints = False

    def flush():
        if block:
            out.extend(["```text", *block, "```", ""])
            block.clear()

    for line in text.replace("\xa0", " ").split("\n"):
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
    if SEVERAL_ANSWERS.search(description):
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
    if len(cases) < 10:
        return None
    # a few generated cases ignore the constraints and overflow an int: drop those, unless big values are the norm here
    fitting = [(a, e) for a, e in cases if not (ret in ("int", "int[]") and _big(e)) and not any(_big(x) for x, k in zip(a, kinds) if k in ("int", "int[]", "int[][]"))]
    if len(fitting) >= max(10, 0.8 * len(cases)):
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
    order = 2 if slug in UNORDERED_INSIDE else 1 if re.search(r"\bany order\b", description, re.I) and ret not in ("int", "double", "boolean", "String", TREE, NODE) else 0
    return {
        "slug": slug, "num": record.get("question_id") or 0, "title": title, "difficulty": record["difficulty"],
        "tags": record.get("tags") or [], "statement": markdown(title, description),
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
                    blob = zlib.compress(json.dumps(p["cases"], separators=(",", ":")).encode(), 9)
                    con.execute("INSERT OR IGNORE INTO bank VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                (p["slug"], p["num"], p["title"], p["difficulty"], json.dumps(p["tags"]), p["statement"], p["starter"], p["method"], p["ordering"], len(p["cases"]), blob))
                    n += 1
                    if progress and n % 100 == 0:
                        progress(n)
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


def any_slug(difficulty: str) -> str:
    """A random problem of this difficulty, or "" when the bank is not there yet."""
    rows = _query("SELECT slug FROM bank WHERE difficulty = ? ORDER BY RANDOM() LIMIT 1", difficulty)
    return rows[0]["slug"] if rows else ""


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
    where = """(? = '' OR instr(lower(title), lower(?)) > 0 OR CAST(num AS TEXT) = ?)
               AND (? = 'All' OR difficulty = ?) AND (? = 'All' OR instr(tags, ?) > 0)"""
    text = (text or "").strip()
    args = (text, text, text, difficulty, difficulty, tag, json.dumps(tag))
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
    with db.connect() as con:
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
    return _run(code, p, _cases_of(p), quiet=True, lang=lang)


if __name__ == "__main__":
    if sys.argv[1:] == ["--download"]:
        setup()
        sys.exit(0 if status["state"] == "ready" else 1)
    if len(sys.argv) != 2:
        sys.exit("usage: python -m api.bank --download\n   or: python -m api.bank <folder with LeetCodeDataset-train.jsonl and LeetCodeDataset-test.jsonl>")
    print(f"{build(sys.argv[1])} problems written to {path()}")
