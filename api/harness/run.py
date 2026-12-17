"""Runs the candidate's Python. argv: script | debug.  `script`: solution.py as the main program. `debug`: solution.py, then debug.py in the same namespace."""
import sys

mode = sys.argv[1]
g = {"__name__": "__main__"}
exec(compile(open("prelude.py").read(), "prelude.py", "exec"), g)
sys.setrecursionlimit(20000)
try:
    exec(compile(open("solution.py").read(), "solution.py", "exec"), g)
    if mode == "debug":
        exec(compile(open("debug.py").read(), "debug.py", "exec"), g)
except SystemExit:
    raise
except BaseException:
    import traceback
    tb = traceback.extract_tb(sys.exc_info()[2])
    mine = [f for f in tb if f.filename in ("solution.py", "debug.py")]
    print("Traceback (most recent call last):")
    for f in mine[-6:]:
        print(f'  File "{f.filename}", line {f.lineno}, in {f.name}')
        if f.line:
            print("    " + f.line)
    print("".join(traceback.format_exception_only(*sys.exc_info()[:2])).rstrip())
    sys.exit(1)
