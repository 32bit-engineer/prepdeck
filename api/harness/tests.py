"""Runs `call => expected` tests (both sides Python expressions) from tests.json. The call is made on Solution()."""
import json, os, sys, threading, traceback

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
tests = json.load(open("tests.json"))
threading.stack_size(1 << 27)


def show(o):
    return repr(o)


def numbers_close(a, b):
    return a == b or (isinstance(a, float) or isinstance(b, float)) and abs(a - b) <= 1e-5 * max(1, abs(b))


def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return numbers_close(a, b)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


passed = 0
for n, (call, expected) in enumerate(tests, 1):
    box = {}

    def work():
        try:
            want = eval(expected, g)
            box["want"] = want
            box["got"] = eval("Solution()." + call if "Solution" in g and not call.startswith("Solution") else call, g)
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
        print(f"ERROR  Test {n}  {call}")
        print("      " + "".join(traceback.format_exception_only(type(e), e)).rstrip())
        for f in [f for f in traceback.extract_tb(e.__traceback__) if f.filename == "solution.py"][-3:]:
            print(f"        at solution.py:{f.lineno} in {f.name}")
        continue
    got, want = box["got"], box["want"]
    if same(got, want):
        passed += 1
        print(f"PASS  Test {n}  {call}  ->  {show(got)}")
    else:
        print(f"FAIL  Test {n}  {call}\n      expected: {show(want)}\n      got:      {show(got)}")
print(f"\n{passed}/{len(tests)} tests passed")
sys.stdout.flush()
os._exit(0)
