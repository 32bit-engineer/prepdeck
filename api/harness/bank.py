"""Feeds the problem bank's JSON cases (cases.tsv: args<TAB>expected) into a Solution method.
argv: method, ordering (0 exact / 1 outer order free / 2 inner order free too), quiet|all, kinds (comma separated Java kinds of the parameters)."""
import json, os, sys, threading, traceback

method, ordering, quiet, kinds = sys.argv[1], int(sys.argv[2]), sys.argv[3] == "quiet", sys.argv[4].split(",") if sys.argv[4] else []
TIMEOUT = 3
g = {"__name__": "solution"}
exec(compile(open("prelude.py").read(), "prelude.py", "exec"), g)
sys.setrecursionlimit(20000)
try:
    exec(compile(open("solution.py").read(), "solution.py", "exec"), g)
except BaseException as e:
    print("ERROR  The code failed before any test ran")
    print("      " + "".join(traceback.format_exception_only(type(e), e)).rstrip())
    sys.exit(0)
threading.stack_size(1 << 27)
LN, TN = g["ListNode"], g["TreeNode"]


def make_list(v):
    head = None
    for x in reversed(v or []):
        head = LN(x, head)
    return head


def make_tree(v):
    if not v or v[0] is None:
        return None
    root = TN(v[0])
    q, k = [root], 1
    while q and k < len(v):
        n = q.pop(0)
        if k < len(v):
            if v[k] is not None:
                n.left = TN(v[k])
                q.append(n.left)
            k += 1
        if k < len(v):
            if v[k] is not None:
                n.right = TN(v[k])
                q.append(n.right)
            k += 1
    return root


def convert(v, kind):
    if kind == "TreeNode":
        return make_tree(v)
    if kind == "ListNode":
        return make_list(v)
    if kind == "ListNode[]":
        return [make_list(x) for x in v]
    return v


def plain(o):
    if isinstance(o, LN):
        out = []
        while o is not None and len(out) < 1000000:
            out.append(o.val)
            o = o.next
        return out
    if isinstance(o, TN):
        out, q, i = [], [o], 0
        while i < len(q) and len(out) < 1000000:
            n = q[i]
            i += 1
            out.append(None if n is None else n.val)
            if n is not None:
                q += [n.left, n.right]
        while out and out[-1] is None:
            out.pop()
        return out
    if isinstance(o, (list, tuple)):
        return [plain(x) for x in o]
    if isinstance(o, (set, frozenset)):
        return sorted(plain(x) for x in o)
    return o


def text(o):
    return json.dumps(o, separators=(",", ":"), default=str)


def cut(t):
    return t if len(t) <= 400 else t[:400] + " ..."


def same(a, b):
    if a is None or b is None:
        other = b if a is None else a
        return other is None or (isinstance(other, list) and not other)  # an empty tree or list is [] in the data and None here
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if isinstance(a, int) and isinstance(b, int):
            return a == b
        return a == b or abs(a - b) <= 1e-5 * max(1, abs(b))
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def unordered(o, depth):
    if depth == 0 or not isinstance(o, list):
        return o
    if depth == 3:  # only the lists inside are free
        return [unordered(x, 1) for x in o]
    return sorted((unordered(x, depth - 1) for x in o), key=text)


if "Solution" in g and hasattr(g["Solution"], method):
    pick = lambda: getattr(g["Solution"](), method)
elif callable(g.get(method)):
    pick = lambda: g[method]
else:
    print(f"ERROR  Solution has no method {method}.")
    sys.exit(0)

lines = [l for l in open("cases.tsv").read().split("\n") if l]
passed = shown = 0
for n, line in enumerate(lines, 1):
    raw_args, raw_expected = line.split("\t", 1)
    given, expected = json.loads(raw_args), json.loads(raw_expected)
    call = cut(method + "(" + raw_args[1:-1] + ")")
    box = {}

    def work():
        try:
            box["got"] = plain(pick()(*[convert(v, k) for v, k in zip(given, kinds + [""] * len(given))]))
        except BaseException as e:
            box["err"] = e

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(TIMEOUT)
    if t.is_alive():
        print(f"TIMEOUT  Test {n}  {call}\n      took longer than {TIMEOUT}s. Infinite loop, or too slow. Remaining tests skipped.")
        sys.stdout.flush()
        os._exit(0)
    if "err" in box:
        e = box["err"]
        if not quiet or shown < 3:
            shown += 1
            print(f"ERROR  Test {n}  {call}")
            print("      " + "".join(traceback.format_exception_only(type(e), e)).rstrip())
            for f in [f for f in traceback.extract_tb(e.__traceback__) if f.filename == "solution.py"][-3:]:
                print(f"        at solution.py:{f.lineno} in {f.name}")
        continue
    got = box["got"]
    ok = same(unordered(got, ordering), unordered(expected, ordering))
    passed += ok
    if ok and not quiet:
        print(f"PASS  Test {n}  {call}  ->  {cut(text(got))}")
    if not ok and (not quiet or shown < 3):
        shown += 1
        print(f"FAIL  Test {n}  {call}\n      expected: {cut(text(expected))}\n      got:      {cut(text(got))}")
print(f"\n{passed}/{len(lines)} tests passed")
sys.stdout.flush()
os._exit(0)
