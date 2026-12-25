"""Compile, run, test and debug the candidate's code in Python, JavaScript, C++ and C. Java stays in api/runner.py; every function here
takes the language and hands Java back to it, so callers have one entry point.

Same rules as the Java runner: a temp directory per run, a time limit, no API keys in the child's environment, and on macOS the
sandbox (no network, no reading /Users, writes only to the temp dir). The helpers in api/harness/ are copied next to the code."""

import json
import os
import re
import shutil
import signal
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from api import langs, runner

HARNESS = Path(__file__).parent / "harness"
COMPILE_TIMEOUT = runner.COMPILE_TIMEOUT
RUN_TIMEOUT = runner.RUN_TIMEOUT

INSTALL = {
    "python": "Python is part of this app, so this should not happen. Restart the app.",
    "javascript": "Node.js was not found. Install it from https://nodejs.org (or `brew install node`) and restart the app.",
    "cpp": "No C++ compiler found. Install one (macOS: `xcode-select --install`; Linux: `sudo apt install g++`) and restart the app.",
    "c": "No C compiler found. Install one (macOS: `xcode-select --install`; Linux: `sudo apt install gcc`) and restart the app.",
}


def _find(*names: str) -> str:
    return next((p for n in names if (p := shutil.which(n))), "")


def tool(lang: str) -> str:
    """The program that runs (or compiles) this language, or ''."""
    return {"python": os.path.realpath(sys.executable), "javascript": _find("node"), "cpp": _find("clang++", "g++", "c++"), "c": _find("clang", "gcc", "cc")}.get(lang, "")


def unavailable(lang: str) -> str:
    if lang == "java":
        return runner.unavailable()
    if not tool(lang):
        return INSTALL[lang]
    return runner.unavailable_exposed()


def _put(d: str, files: Dict[str, str]) -> None:
    for name, text in files.items():
        Path(d, name).write_text(text)


def _copy(d: str, *names: str) -> None:
    for n in names:
        shutil.copy(HARNESS / n, Path(d, n))


def _py(*args: str) -> List[str]:
    return [tool("python"), "-I", "-S", *args]  # -I -S: the app's packages and the user's site directory are not visible to candidate code


def _clean(text: str) -> str:
    return text.replace("\r", "")


def _wrap(status: int, out: str, what: str) -> str:
    return f"{what}\n\n{out}" if status != 0 else out


# ---------------------------------------------------------------- Python and JavaScript

def _script_run(code: str, lang: str, mode: str, extra: Dict[str, str]) -> str:
    ext = langs.LANGS[lang]["ext"]
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        _put(d, {f"solution.{ext}": code, **extra})
        _copy(d, f"prelude.{ext}", f"run.{ext}")
        cmd = _py("run.py", mode) if lang == "python" else [tool("javascript"), "run.js", mode]
        _, out = runner._exec(cmd, d, RUN_TIMEOUT)
        return out or "(finished with no output)"


def run_sql(setups: List[str], queries: List[str]) -> str:
    """One line of JSON from harness/sql.py: what the first of the queries that works returns, on the tables of the first setup that works. Anything else is a message saying why it did not run."""
    if reason := unavailable("python"):
        return reason
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        _put(d, {"job.json": json.dumps([setups, queries])})
        _copy(d, "sql.py")
        return runner._exec(_py("sql.py"), d, runner.TEST_TIMEOUT * 2)[1]


def _syntax(code: str, lang: str) -> str:
    ext = langs.LANGS[lang]["ext"]
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        _put(d, {f"solution.{ext}": code})
        if lang == "python":
            check = "import sys, traceback\ntry:\n    compile(open('solution.py').read(), 'solution.py', 'exec')\nexcept SyntaxError:\n    traceback.print_exc(limit=0); sys.exit(1)\n"
            status, out = runner._exec(_py("-c", check), d, COMPILE_TIMEOUT)
        else:
            status, out = runner._exec([tool("javascript"), "--check", "solution.js"], d, COMPILE_TIMEOUT)
        return "Compiled successfully (no syntax errors found)" if status == 0 else "Compilation failed\n\n" + _clean(out)


def _script_tests(code: str, lang: str, pairs: List[Tuple[str, str]]) -> str:
    ext = langs.LANGS[lang]["ext"]
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        _put(d, {f"solution.{ext}": code, "tests.json": json.dumps(pairs)})
        _copy(d, f"prelude.{ext}", f"tests.{ext}")
        cmd = _py("tests.py") if lang == "python" else [tool("javascript"), "tests.js"]
        _, out = runner._exec(cmd, d, RUN_TIMEOUT)
        return out or "(finished with no output)"


def _script_bank(code: str, lang: str, method: str, ordering: int, quiet: bool, kinds: List[str], data: str) -> str:
    ext = langs.LANGS[lang]["ext"]
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        _put(d, {f"solution.{ext}": code, "cases.tsv": data})
        _copy(d, f"prelude.{ext}", f"bank.{ext}")
        argv = [method, str(ordering), "quiet" if quiet else "all", ",".join(kinds)]
        cmd = _py("bank.py", *argv) if lang == "python" else [tool("javascript"), "bank.js", *argv]
        _, out = runner._exec(cmd, d, RUN_TIMEOUT)
        return out or "(finished with no output)"


# ---------------------------------------------------------------- C and C++

CPP_HEADERS = """#pragma once
#if __has_include(<bits/stdc++.h>)
#include <bits/stdc++.h>
#else
#include <algorithm>
#include <array>
#include <bitset>
#include <cassert>
#include <chrono>
#include <cerrno>
#include <climits>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <functional>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <iterator>
#include <limits>
#include <list>
#include <map>
#include <memory>
#include <numeric>
#include <optional>
#include <queue>
#include <random>
#include <set>
#include <sstream>
#include <stack>
#include <string>
#include <tuple>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>
#endif
using namespace std;
"""
CPP_NODES = {
    "ListNode": "struct ListNode {\n    int val;\n    ListNode *next;\n    ListNode() : val(0), next(nullptr) {}\n    ListNode(int x) : val(x), next(nullptr) {}\n    ListNode(int x, ListNode *next) : val(x), next(next) {}\n};\n",
    "TreeNode": "struct TreeNode {\n    int val;\n    TreeNode *left;\n    TreeNode *right;\n    TreeNode() : val(0), left(nullptr), right(nullptr) {}\n    TreeNode(int x) : val(x), left(nullptr), right(nullptr) {}\n    TreeNode(int x, TreeNode *left, TreeNode *right) : val(x), left(left), right(right) {}\n};\n",
}
C_HEADERS = """#pragma once
#include <ctype.h>
#include <limits.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
"""
C_NODES = {
    "ListNode": "struct ListNode {\n    int val;\n    struct ListNode *next;\n};\n",
    "TreeNode": "struct TreeNode {\n    int val;\n    struct TreeNode *left;\n    struct TreeNode *right;\n};\n",
}


def _strip_comments(code: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", code, flags=re.S)


def _prelude(code: str, lang: str, always: bool = False) -> str:
    """Standard headers plus the node types the candidate has not declared, force-included before their code (no line numbers shift)."""
    head, nodes = (CPP_HEADERS, CPP_NODES) if lang == "cpp" else (C_HEADERS, C_NODES)
    bare = _strip_comments(code)
    declared = lambda n: re.search(rf"\b(?:struct|class|typedef\s+struct)\s+{n}\b", bare)
    return head + "".join(src for n, src in nodes.items() if (always or re.search(rf"\b{n}\b", bare)) and not declared(n))


def _cc(lang: str) -> List[str]:
    return [tool(lang), *(["-std=c++17"] if lang == "cpp" else ["-std=gnu11"]), "-O1", "-w", "-include", "prelude.h"]


def _cstr(s: str) -> str:
    out = s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "").replace("?", "\\?")
    return f'"{out}"'


def _c_files(code: str, lang: str, always: bool = False) -> Dict[str, str]:
    return {f"solution.{langs.LANGS[lang]['ext']}": code, "prelude.h": _prelude(code, lang, always)}


def _compile_c(d: str, lang: str, sources: List[str], out: str = "run", syntax_only: bool = False) -> Tuple[int, str]:
    cmd = _cc(lang) + (["-fsyntax-only"] if syntax_only else ["-o", out]) + sources + ([] if syntax_only else ["-lm"] + (["-lpthread"] if lang == "cpp" else []))
    return runner._exec(cmd, d, COMPILE_TIMEOUT)


CRASH = {signal.SIGSEGV: "segmentation fault (a bad pointer, or recursion that never ends)", signal.SIGBUS: "segmentation fault (a bad pointer, or recursion that never ends)",
         signal.SIGABRT: "aborted (an uncaught exception, a failed assert or a bad free)", signal.SIGFPE: "arithmetic error (division by zero?)"}  # as in harness/rt.hpp


def _run_c(d: str) -> str:
    """The output of the built program, and why it ended when it crashed: nothing else says so."""
    status, out = runner._exec(["./run"], d, RUN_TIMEOUT)
    out = _clean(out)
    if status < -1 and status != -signal.SIGKILL:  # for a kill, and for -1 (too long, or no runner), the output already says which
        return f"{out}\n\nThe program crashed: {CRASH.get(-status, f'killed by signal {-status}')}".strip()
    return out or "(finished with no output)"


def _c_compile_check(code: str, lang: str, run: bool) -> str:
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        ext = langs.LANGS[lang]["ext"]
        _put(d, _c_files(code, lang))
        status, out = _compile_c(d, lang, [f"solution.{ext}"], syntax_only=not run or not re.search(r"\bmain\s*\(", _strip_comments(code)))
        if status != 0:
            return "Compilation failed\n\n" + _clean(out)
        if not run:
            return "Compiled successfully" + (f"\n\n{_clean(out)}" if out.strip() else "")
        if not re.search(r"\bmain\s*\(", _strip_comments(code)):
            return "Compiled successfully\n\nNothing to run: there is no main function. Add one, or use Run tests."
        return _run_c(d)


def _c_debug(code: str, statements: str, lang: str) -> str:
    ext = langs.LANGS[lang]["ext"]
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        # the candidate's own main (an LLD program) is renamed so the statements get one
        harness = f'#define main candidate_main_unused\n#include "solution.{ext}"\n#undef main\n{"int main() {" if lang == "cpp" else "int main(void) {"}\n{statements}\nreturn 0;\n}}\n'
        _put(d, {**_c_files(code, lang), f"debug.{ext}": harness})
        status, out = _compile_c(d, lang, [f"debug.{ext}"])
        if status != 0:
            return "Compilation failed\n\n" + _clean(out)
        return _run_c(d)


CPP_BANK_MAIN = r"""
int main() {
    const int ordering = %(ordering)d;
    const bool quiet = %(quiet)s;
    const string method = %(method)s;
    ifstream in("cases.tsv");
    vector<string> lines;
    for (string l; getline(in, l);) if (!l.empty()) lines.push_back(l);
    int passed = 0, shown = 0, n = 0;
    for (const string& line : lines) {
        n++;
        size_t tab = line.find('\t');
        string raw = line.substr(0, tab);
        J args = parse_json(raw), expected = parse_json(line.substr(tab + 1));
        string call = cut(method + "(" + raw.substr(1, raw.size() - 2) + ")");
        string out;
        int st = run_isolated([&]() { return solve_case(args); }, out);
        if (st == 2) { printf("TIMEOUT  Test %%d  %%s\n      took longer than 3s. Infinite loop, or too slow. Remaining tests skipped.\n", n, call.c_str()); return 0; }
        if (st != 0) {
            if (!quiet || shown++ < 3) printf("ERROR  Test %%d  %%s\n      %%s\n", n, call.c_str(), out.c_str());
            continue;
        }
        J got = parse_json(out);
        bool ok = same(unordered(got, ordering), unordered(expected, ordering));
        if (ok) passed++;
        if (ok && !quiet) printf("PASS  Test %%d  %%s  ->  %%s\n", n, call.c_str(), cut(text(got)).c_str());
        if (!ok && (!quiet || shown++ < 3)) printf("FAIL  Test %%d  %%s\n      expected: %%s\n      got:      %%s\n", n, call.c_str(), cut(text(expected)).c_str(), cut(text(got)).c_str());
    }
    printf("\n%%d/%%d tests passed\n", passed, (int)lines.size());
    return 0;
}
"""

CPP_TESTS_MAIN = r"""
int main() {
    int passed = 0, n = 0;
    for (const Test& t : tests) {
        n++;
        string out;
        int st = run_isolated([&]() { return t.got() + "\x01" + t.want(); }, out);
        if (st == 2) { printf("TIMEOUT  Test %d  %s\n      took longer than 3s. Infinite loop, or too slow. Remaining tests skipped.\n", n, t.call); return 0; }
        if (st != 0) { printf("ERROR  Test %d  %s\n      %s\n", n, t.call, out.c_str()); continue; }
        size_t cut_at = out.find('\x01');
        string got = out.substr(0, cut_at), want = out.substr(cut_at + 1);
        if (same(parse_json(got), parse_json(want))) { passed++; printf("PASS  Test %d  %s  ->  %s\n", n, t.call, cut(got).c_str()); }
        else printf("FAIL  Test %d  %s\n      expected: %s\n      got:      %s\n", n, t.call, cut(want).c_str(), cut(got).c_str());
    }
    printf("\n%d/%d tests passed\n", passed, (int)tests.size());
    return 0;
}
"""


def _cpp_bank_glue(method: str, params: List[Tuple[str, str]]) -> str:
    decl = "".join(f"    {langs.cpp_type(k)} a{i}{{}}; from_json(A.a[{i}], a{i});\n" for i, (k, _) in enumerate(params))
    call = ", ".join(f"a{i}" for i in range(len(params)))
    return (f"static string solve_case(const J& A) {{\n    if (A.a.size() != {len(params)}) throw runtime_error(\"The test has \" + to_string(A.a.size()) + \" arguments, the method takes {len(params)}.\");\n"
            f"{decl}    Solution sol;\n    auto r = sol.{method}({call});\n    return to_json(r);\n}}\n")


def _cpp_run_harness(d: str, code: str, source: str, main: str) -> str:
    """Compile solution + runtime + generated glue, then run it. The first compile is the candidate's code alone, so their errors read as theirs."""
    status, out = _compile_c(d, "cpp", ["solution.cpp"], syntax_only=True)
    if status != 0:
        return "Compilation failed\n\n" + _clean(out)
    _put(d, {"harness.cpp": f'#include "solution.cpp"\n#include "rt.hpp"\n{source}{main}'})
    _copy(d, "rt.hpp")
    status, out = _compile_c(d, "cpp", ["harness.cpp"])
    if status != 0:
        return "Your code compiles, but the test runner doesn't (keep the class name Solution, the method name and the parameter types)\n\n" + _clean(out)
    _, out = runner._exec(["./run"], d, RUN_TIMEOUT)
    return _clean(out) or "(finished with no output)"


def _cpp_bank(code: str, method: str, ordering: int, quiet: bool, params: List[Tuple[str, str]], data: str) -> str:
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        _put(d, {**_c_files(code, "cpp", always=True), "cases.tsv": data})
        main = CPP_BANK_MAIN % {"ordering": ordering, "quiet": "true" if quiet else "false", "method": _cstr(method)}
        return _cpp_run_harness(d, code, _cpp_bank_glue(method, params), main)


def split_call(call: str) -> Optional[Tuple[str, List[str]]]:
    """'twoSum(vector<int>{2,7}, 9)' -> ('twoSum', ['vector<int>{2,7}', '9']); None when it isn't a plain call."""
    m = re.fullmatch(r"\s*([A-Za-z_]\w*)\s*\((.*)\)\s*", call, flags=re.S)
    if not m:
        return None
    args, depth, cur, quote = [], 0, "", ""
    body = m[2]
    for i, ch in enumerate(body):
        if quote:
            cur += ch
            if ch == quote and body[i - 1] != "\\":
                quote = ""
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "([{" or (ch == "<" and i and (body[i - 1].isalnum() or body[i - 1] == "_")):
            depth += 1
        elif ch in ")]}>" and depth:
            depth -= 1
        elif ch == "," and depth == 0:
            args.append(cur.strip())
            cur = ""
            continue
        cur += ch
    if cur.strip():
        args.append(cur.strip())
    return m[1], args


def _cpp_call(owner: str, call: str) -> str:
    """The test's call as a lambda body. Arguments go into variables first, so a temporary can be passed to a `vector<int>&` parameter."""
    parts = split_call(call)
    if not parts:
        return f"return to_json({owner}{call});"
    name, args = parts
    decls = "".join(f"auto a{i} = ({a}); " for i, a in enumerate(args))
    return f"{decls}return to_json({owner}{name}({', '.join(f'a{i}' for i in range(len(args)))}));"


def _cpp_tests(code: str, pairs: List[Tuple[str, str]]) -> str:
    owner = "Solution()." if re.search(r"\b(?:class|struct)\s+Solution\b", _strip_comments(code)) else ""
    rows = ",\n".join(f"    {{{_cstr(c)}, []() {{ {_cpp_call(owner, c)} }}, []() {{ return to_json({e}); }}}}" for c, e in pairs)
    source = f"struct Test {{ const char* call; function<string()> got, want; }};\nstatic vector<Test> tests = {{\n{rows}\n}};\n"
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        _put(d, _c_files(code, "cpp", always=True))
        return _cpp_run_harness(d, code, source, CPP_TESTS_MAIN)


C_HEAD = r"""
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>
static char* show_ll(long long v) { char* s = malloc(32); snprintf(s, 32, "%lld", v); return s; }
static char* show_ull(unsigned long long v) { char* s = malloc(32); snprintf(s, 32, "%llu", v); return s; }
static char* show_double(double v) { char* s = malloc(40); snprintf(s, 40, "%.10g", v); return s; }
static char* show_char(char v) { char* s = malloc(4); snprintf(s, 4, "'%c'", v); return s; }
static char* show_bool(bool v) { return strdup(v ? "true" : "false"); }
static char* show_str(const char* v) { if (!v) return strdup("null"); char* s = malloc(strlen(v) + 3); sprintf(s, "\"%s\"", v); return s; }
static char* show_other(const void* v) { (void)v; return strdup("(this type is not supported: return a number, a char or a string)"); }
#define SHOW(x) _Generic((x), char: show_char, _Bool: show_bool, signed char: show_ll, short: show_ll, int: show_ll, long: show_ll, long long: show_ll, \
    unsigned char: show_ull, unsigned short: show_ull, unsigned: show_ull, unsigned long: show_ull, unsigned long long: show_ull, \
    float: show_double, double: show_double, long double: show_double, char*: show_str, const char*: show_str, default: show_other)(x)
typedef struct { const char* call; char* (*got)(void); char* (*want)(void); } Test;
"""

C_TAIL = r"""
/* result: 0 finished (out = "got\x01want"), 2 timed out, 3 crashed (out = reason) */
static int run_isolated(const Test* t, char* out, size_t cap) {
    int fd[2];
    if (pipe(fd) != 0) return 3;
    fflush(stdout);
    pid_t pid = fork();
    if (pid == 0) {
        close(fd[0]);
        alarm(3);
        char* g = t->got(); char* w = t->want();
        fflush(stdout);
        dprintf(fd[1], "%s\x01%s", g, w);
        _exit(0);
    }
    close(fd[1]);
    size_t used = 0; ssize_t n;
    while (used + 1 < cap && (n = read(fd[0], out + used, cap - 1 - used)) > 0) used += (size_t)n;
    out[used] = 0;
    close(fd[0]);
    int status = 0;
    waitpid(pid, &status, 0);
    if (WIFSIGNALED(status)) {
        int sig = WTERMSIG(status);
        if (sig == SIGALRM) return 2;
        snprintf(out, cap, "%s", sig == SIGSEGV || sig == SIGBUS ? "segmentation fault (a bad pointer, or recursion that never ends)" : sig == SIGABRT ? "aborted (a failed assert or a bad free)" : sig == SIGFPE ? "arithmetic error (division by zero?)" : "the program was killed");
        return 3;
    }
    return used ? 0 : 3;
}
int main(void) {
    int passed = 0, n = 0, total = (int)(sizeof tests / sizeof tests[0]);
    static char out[1 << 16];
    for (int i = 0; i < total; i++) {
        n++;
        int st = run_isolated(&tests[i], out, sizeof out);
        if (st == 2) { printf("TIMEOUT  Test %d  %s\n      took longer than 3s. Infinite loop, or too slow. Remaining tests skipped.\n", n, tests[i].call); return 0; }
        if (st != 0) { printf("ERROR  Test %d  %s\n      %s\n", n, tests[i].call, out[0] ? out : "the program stopped without a result"); continue; }
        char* sep = strchr(out, 1);
        if (!sep) { printf("ERROR  Test %d  %s\n      no result\n", n, tests[i].call); continue; }
        *sep = 0;
        if (strcmp(out, sep + 1) == 0) { passed++; printf("PASS  Test %d  %s  ->  %s\n", n, tests[i].call, out); }
        else printf("FAIL  Test %d  %s\n      expected: %s\n      got:      %s\n", n, tests[i].call, sep + 1, out);
    }
    printf("\n%d/%d tests passed\n", passed, total);
    return 0;
}
"""




def _c_tests(code: str, pairs: List[Tuple[str, str]]) -> str:
    funcs = "".join(f"static char* got_{i}(void) {{ return SHOW({c}); }}\nstatic char* want_{i}(void) {{ return SHOW({e}); }}\n" for i, (c, e) in enumerate(pairs))
    table = ",\n".join(f"    {{{_cstr(c)}, got_{i}, want_{i}}}" for i, (c, _) in enumerate(pairs))
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        # the candidate's main (an LLD program) is renamed away so the runtime can have one
        source = f'#define main candidate_main_unused\n#include "solution.c"\n#undef main\n{C_HEAD}{funcs}static const Test tests[] = {{\n{table}\n}};\n{C_TAIL}'
        _put(d, {**_c_files(code, "c"), "harness.c": source})
        status, out = _compile_c(d, "c", ["solution.c"], syntax_only=True)
        if status != 0:
            return "Compilation failed\n\n" + _clean(out)
        status, out = _compile_c(d, "c", ["harness.c"])
        if status != 0:
            return "Your code compiles, but one of your test cases doesn't\n\n" + _clean(out)
        _, out = runner._exec(["./run"], d, RUN_TIMEOUT)
        return _clean(out) or "(finished with no output)"


# ---------------------------------------------------------------- several files (an LLD project, in any language)

RESERVED = re.compile(r"^(prelude|run|tests|bank|project|debug|solution|harness)(\.|$)|^(cases\.tsv|tests\.json)$", re.I)  # the names the runner writes next to the candidate's files
SOURCE = {"python": (".py",), "javascript": (".js", ".mjs", ".cjs"), "cpp": (".cpp", ".cc", ".cxx"), "c": (".c",)}
ENTRY = {"python": ("main.py",), "javascript": ("main.js", "index.js", "app.js", "main.mjs", "index.mjs")}
ESM = re.compile(r"^\s*(?:import\s+(?:[\w$*{]|[\"'])|export\s+(?:default|const|let|var|function|class|async|\{|\*))", re.M)


def project_files(code: str, lang: str) -> Optional[List[Tuple[str, str]]]:
    """The files of a multi-file answer, or None when the editor holds one plain file (which keeps the single-file behaviour)."""
    if not runner.has_files(code):
        return None
    files = runner.split_files(code)
    if code[: runner.FILE_MARK.search(code).start()].strip():  # text above the first marker is the program's first file
        files[0] = (f"main{SOURCE[lang][0]}", files[0][1])
    seen, out = set(), []
    for name, text in files:
        if name.lower() not in seen:  # two names that differ only in case would overwrite each other on a Mac
            seen.add(name.lower())
            out.append((name, text))
    return out


def _sources(files: List[Tuple[str, str]], lang: str) -> List[str]:
    return [n for n, _ in files if n.lower().endswith(SOURCE[lang])]


def _entry(files: List[Tuple[str, str]], lang: str) -> str:
    names = _sources(files, lang)
    for want in ENTRY[lang]:
        if want in names:
            return want
    if lang == "python":
        return next((n for n, t in files if n in names and re.search(r"__name__\s*==", t)), names[0])
    return names[0]


def _project_dir(d: str, files: List[Tuple[str, str]], lang: str) -> str:
    """Write the files; returns a message when they cannot be run as they are."""
    for name, _ in files:
        if RESERVED.match(name):
            return f"The file name {name} is used by the runner. Rename it, for example to {Path(name).stem}_app{Path(name).suffix}."
    _put(d, dict(files))
    names = {n for n, _ in files}
    if lang == "javascript" and "package.json" not in names and any(ESM.search(t) for n, t in files if n in _sources(files, lang)):
        Path(d, "package.json").write_text('{"type": "module"}\n')  # import / export in a .js file, on every version of Node
    return ""


def _project(files: List[Tuple[str, str]], lang: str, mode: str, statements: str = "") -> str:
    """mode: run | check | debug."""
    sources = _sources(files, lang)
    if not sources:
        return f"There is no {' / '.join(SOURCE[lang])} file to {'check' if mode == 'check' else 'run'}. Add one, for example main{SOURCE[lang][0]}."
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        if problem := _project_dir(d, files, lang):
            return problem
        if lang == "python":
            if mode == "check":
                script = ("import glob, sys, traceback\nbad = 0\nfor f in sorted(glob.glob('*.py')):\n    try:\n        compile(open(f).read(), f, 'exec')\n"
                          "    except SyntaxError:\n        bad = 1\n        traceback.print_exc(limit=0)\nsys.exit(bad)\n")
                status, out = runner._exec(_py("-c", script), d, COMPILE_TIMEOUT)
                return "Compiled successfully (no syntax errors found)" if status == 0 else "Compilation failed\n\n" + _clean(out)
            _put(d, {"debug.py": statements} if mode == "debug" else {})
            _copy(d, "prelude.py", "project.py")
            _, out = runner._exec(_py("project.py", mode, _entry(files, lang)), d, RUN_TIMEOUT)
        elif lang == "javascript":
            node = tool("javascript")
            if mode == "check":
                script = ("const { spawnSync } = require('child_process'), fs = require('fs');\nlet bad = 0;\n"
                          "for (const f of fs.readdirSync('.').filter((f) => /\\.[mc]?js$/.test(f)).sort()) {\n"
                          "  const r = spawnSync(process.execPath, ['--check', f], { encoding: 'utf8' });\n  if (r.status) { bad = 1; process.stdout.write(r.stderr); }\n}\nprocess.exit(bad);\n")
                status, out = runner._exec([node, "-e", script], d, COMPILE_TIMEOUT)
                return "Compiled successfully (no syntax errors found)" if status == 0 else "Compilation failed\n\n" + _clean(out)
            if mode == "debug":
                _put(d, {"debug.js": statements})
                _copy(d, "project.mjs")
                _, out = runner._exec([node, "project.mjs", *sources], d, RUN_TIMEOUT)
            else:
                _, out = runner._exec([node, _entry(files, lang)], d, RUN_TIMEOUT)
        else:
            joined = "\n".join(t for n, t in files if n in sources)
            has_main = bool(re.search(r"\bmain\s*\(", _strip_comments(joined)))
            _put(d, {"prelude.h": _prelude(joined, lang)})
            flags = ["-I."]
            if mode == "debug":  # every source in one file, with the candidate's own main renamed so the statements get one
                ext = SOURCE[lang][0]
                includes = "".join(f'#include "{n}"\n' for n in sources)
                _put(d, {f"debug{ext}": f'#define main candidate_main_unused\n{includes}#undef main\n{"int main() {" if lang == "cpp" else "int main(void) {"}\n{statements}\nreturn 0;\n}}\n'})
                build = [f"debug{ext}"]
            else:
                build = sources
            if mode == "check" or (mode == "run" and not has_main):
                status, out = runner._exec(_cc(lang) + flags + ["-fsyntax-only", *build], d, COMPILE_TIMEOUT)
            else:
                status, out = runner._exec(_cc(lang) + flags + ["-o", "run", *build, "-lm"] + (["-lpthread"] if lang == "cpp" else []), d, COMPILE_TIMEOUT)
            if status != 0:
                return "Compilation failed\n\n" + _clean(out)
            if mode == "check":
                return "Compiled successfully" + (f"\n\n{_clean(out)}" if out.strip() else "")
            if mode == "run" and not has_main:
                return "Compiled successfully\n\nNothing to run: there is no main function. Add one, for example in main" + SOURCE[lang][0] + "."
            return _run_c(d)
        return _clean(out) or "(finished with no output)"


# ---------------------------------------------------------------- one entry point per action

def run_project(code: str, lang: str = "java") -> str:
    lang = langs.norm(lang)
    if lang == "java":
        return runner.run_project(code)
    if reason := unavailable(lang):
        return reason
    if not code.strip():
        return "The editor is empty."
    if files := project_files(code, lang):
        return _project(files, lang, "run")
    return _script_run(code, lang, "script", {}) if lang in ("python", "javascript") else _c_compile_check(code, lang, run=True)


def compile_code(code: str, lang: str = "java") -> str:
    lang = langs.norm(lang)
    if lang == "java":
        return runner.compile_code(code)
    if reason := unavailable(lang):
        return reason
    if not code.strip():
        return "The editor is empty."
    if files := project_files(code, lang):
        return _project(files, lang, "check")
    return _syntax(code, lang) if lang in ("python", "javascript") else _c_compile_check(code, lang, run=False)


def debug(code: str, statements: str, lang: str = "java") -> str:
    lang = langs.norm(lang)
    if lang == "java":
        return runner.debug(code, statements)
    if not statements.strip():
        return f"Write some {langs.label(lang)} to run, e.g.\n{langs.DEBUG_HINT[lang][1]}"
    if reason := unavailable(lang):
        return reason
    if files := project_files(code, lang):
        return _project(files, lang, "debug", statements)
    if lang in ("python", "javascript"):
        return _script_run(code, lang, "debug", {f"debug.{langs.LANGS[lang]['ext']}": statements})
    return _c_debug(code, statements, lang)


def run_tests(code: str, tests_text: str, lang: str = "java") -> str:
    """The `call => expected` lines of the Testcase tab, written in this language."""
    lang = langs.norm(lang)
    if lang == "java":
        return runner.run_tests(code, tests_text)
    pairs = runner.parse_tests(tests_text)
    if not pairs:
        return f"No test cases. Click 'Generate tests', or write one per line like:\n{langs.EXAMPLES[lang]}"
    if reason := unavailable(lang):
        return reason
    if not code.strip():
        return "The editor is empty."
    if lang in ("python", "javascript"):
        return _script_tests(code, lang, pairs)
    return _cpp_tests(code, pairs) if lang == "cpp" else _c_tests(code, pairs)


NO_BANK_C = ("Run tests and Submit for problem-bank problems are available in Java, Python, JavaScript and C++. "
             "In C you can still Compile, and try your code in the Debug tab; switch language to submit this problem.")


def run_bank(code: str, p, cases: list, quiet: bool, lang: str) -> str:
    """The problem bank's JSON cases against the candidate's code."""
    lang = langs.norm(lang)
    sig = langs.signature(p["starter"])
    if lang == "c":
        return NO_BANK_C
    if not sig:
        return "This problem's signature could not be read, so it can only be run in Java."
    if reason := unavailable(lang):
        return reason
    if not code.strip():
        return "The editor is empty."
    _, method, params = sig
    data = "".join(json.dumps(a, separators=(",", ":")) + "\t" + json.dumps(e, separators=(",", ":")) + "\n" for a, e in cases)
    if lang == "cpp":
        return _cpp_bank(code, method, p["ordering"], quiet, params, data)
    return _script_bank(code, lang, method, p["ordering"], quiet, [k for k, _ in params], data)
