"""Runs a multi-file Python project. argv: run <entry> | debug <entry>. The files sit in the current directory, so `from seat import Seat` works.
`debug`: every file is imported, its public names are put together in one namespace, and debug.py runs there."""
import builtins, importlib, os, runpy, sys, traceback

mode, entry = sys.argv[1], sys.argv[2]
sys.setrecursionlimit(20000)
mine_files = {f for f in os.listdir(".") if f.endswith(".py")} - {"prelude.py", "project.py"}
pre = {"__name__": "prelude"}
exec(compile(open("prelude.py").read(), "prelude.py", "exec"), pre)  # before the folder is on the path, so a file called math.py cannot replace the real one
for k, v in pre.items():  # what a LeetCode-style environment has ready (typing names, deque, ListNode) is ready in every file
    if not k.startswith("__") and not hasattr(builtins, k):
        setattr(builtins, k, v)
sys.path.insert(0, os.getcwd())
try:
    if mode == "debug":
        g = {"__name__": "__main__"}
        for name in sorted(mine_files - {"debug.py"}):  # debug.py is the statements, run last
            if name[:-3].isidentifier():
                g.update({k: v for k, v in vars(importlib.import_module(name[:-3])).items() if not k.startswith("_")})
        exec(compile(open("debug.py").read(), "debug.py", "exec"), g)
    else:
        runpy.run_path(entry, run_name="__main__")
except SystemExit:
    raise
except BaseException:
    tb = traceback.extract_tb(sys.exc_info()[2])
    mine = [f for f in tb if os.path.basename(f.filename) in mine_files | {"debug.py"}]
    print("Traceback (most recent call last):")
    for f in mine[-6:]:
        print(f'  File "{os.path.basename(f.filename)}", line {f.lineno}, in {f.name}')
        if f.line:
            print("    " + f.line)
    print("".join(traceback.format_exception_only(*sys.exc_info()[:2])).rstrip())
    sys.exit(1)
