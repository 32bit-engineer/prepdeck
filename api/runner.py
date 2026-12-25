"""Compile, test and debug the candidate's Java code locally.

Test cases are one per line: `twoSum(new int[]{2,7}, 9) => new int[]{0,1}`. Both sides are Java; the left is called on a new Solution().
On macOS everything runs under sandbox-exec: nothing is allowed except the toolchain and the run's own temp dir (see MAC_PROFILE)."""

import base64
import contextvars
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import List, Tuple

import httpx

from api import langs, users

COMPILE_TIMEOUT = 30
RUN_TIMEOUT = 25
TEST_TIMEOUT = 3
MAX_OUTPUT = 20_000

SEP = " => "


def sandbox_url() -> str:
    return os.getenv("SANDBOX_URL", "").rstrip("/")


def unavailable_exposed() -> str:
    """Code from the editor runs on this machine, so it is off when the app can be reached from elsewhere (any language) or when this system has
    no sandbox to run it in, unless SANDBOX_URL points at the sandbox service, which runs it somewhere that holds nothing of ours."""
    if sandbox_url():
        return ""
    if not shutil.which("sandbox-exec") and os.getenv("ALLOW_CODE_RUN") != "1":
        return "Running code is off because this system has no sandbox for it, so it could read your keys and files. Use ./start.sh --docker, or set ALLOW_CODE_RUN=1 in .env to run it unprotected."
    if os.getenv("GRADIO_SERVER_NAME", "127.0.0.1") not in ("127.0.0.1", "localhost") and os.getenv("ALLOW_CODE_RUN") != "1":
        return "Running code is off because the app is exposed beyond localhost. Set ALLOW_CODE_RUN=1 in .env if you trust everyone who can open it."
    return ""


def unavailable() -> str:
    """Why Java code can't be run here, or '' if it can."""
    if not shutil.which("javac"):
        return "No JDK found. Install one (brew install openjdk@21) and restart the app."
    return unavailable_exposed()


MAX_SEND = 6_000_000  # bytes of the working folder sent to the sandbox per run
RUNS_PER_MINUTE = int(os.getenv("CODE_RUNS_PER_MINUTE", "40"))  # per user; compiling and then running is two of these
_gate, _running, _recent = threading.Lock(), set(), {}
checking = contextvars.ContextVar("checking", default=False)  # a run the app does by itself: it must not make the user's own Run wait


def _admit(who) -> str:
    """One user must not keep the shared sandbox busy at everyone else's cost: one run at a time each, and a cap per minute."""
    now = time.time()
    with _gate:
        if who in _running:
            return "Your code is still running. Wait for it to finish before starting another run."
        hits = [t for t in _recent.get(who, []) if now - t < 60]
        if len(hits) >= RUNS_PER_MINUTE:
            _recent[who] = hits
            return "You are running code too often. Wait a minute and try again."
        _recent[who] = hits + [now]
        _running.add(who)
    return ""


def _exec_remote(cmd: List[str], cwd: str, timeout: int) -> Tuple[int, str]:
    who = (users.current.get() or 0, checking.get())
    refused = _admit(who)
    if refused:
        return -1, refused
    try:
        return _send(cmd, cwd, timeout)
    finally:
        with _gate:
            _running.discard(who)


def _send(cmd: List[str], cwd: str, timeout: int) -> Tuple[int, str]:
    """Run the command in the sandbox service: send the folder's files, get the output back, and write back what the command created or
    changed (a compiler's output is needed by the next step, which is another call)."""
    base, files, total = Path(cwd), {}, 0
    for path in base.rglob("*"):
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            total += len(data)
            if total > MAX_SEND:
                return -1, "Your code is too large to run here."
            files[str(path.relative_to(base))] = {"data": base64.b64encode(data).decode(), "exec": os.access(path, os.X_OK)}
    url, transport = sandbox_url(), None
    if url.startswith("unix:"):  # a socket file shared with the sandbox container, which then needs no network at all
        url, transport = "http://sandbox", httpx.HTTPTransport(uds=url[5:])
    try:
        with httpx.Client(transport=transport, timeout=httpx.Timeout(timeout + 25, connect=5)) as client:
            reply = client.post(url + "/run", json={"cmd": cmd, "timeout": timeout, "files": files}, headers={"X-Sandbox-Token": os.getenv("SANDBOX_TOKEN", "")})
    except httpx.HTTPError:
        return -1, "The code runner is not reachable right now. Try again in a moment."
    if reply.status_code == 503:
        return -1, "The code runner is busy. Try again in a moment."
    if reply.status_code != 200:
        return -1, "The code runner could not run this."
    result = reply.json()
    for rel, f in result.get("files", {}).items():
        target = base.joinpath(*Path(rel).parts)
        if Path(rel).is_absolute() or ".." in Path(rel).parts or not target.resolve().is_relative_to(base.resolve()):
            continue  # a name that would land outside this folder
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(f["data"]))
        target.chmod(0o755 if f.get("exec") else 0o644)
    return int(result["status"]), str(result["output"])


# What a toolchain needs from macOS itself. Everything else is refused: other people's and other programs' files, the network, the clipboard,
# the keychain, scripting or signalling other apps.
# shortcut: macOS has no rule against reading the environment another process of yours was started with (KERN_PROCARGS2). The keys in .env are not
# in there (they are loaded after the start), but ones exported in a shell are; the Docker sandbox has no such gap.
MAC_PROFILE = """(version 1)(deny default)
(allow process-fork)(allow process-exec)
(allow signal (target same-sandbox))(allow process-info* (target same-sandbox))
(allow sysctl-read)
(allow file-read-metadata)
(allow file-read* (literal "/") (subpath "/usr") (subpath "/bin") (subpath "/sbin") (subpath "/System") (subpath "/Library/Developer") (subpath "/Library/Java")
  (subpath "/Library/Apple") (subpath "/Applications/Xcode.app") (subpath "/opt/homebrew/Cellar") (subpath "/opt/homebrew/opt") (subpath "/opt/homebrew/lib")
  (subpath "/private/var/db/timezone") (subpath "/private/var/db/dyld") (literal "/private/var/select/sh") (literal "/private/var/db/xcode_select_link")
  (literal "/dev/null") (literal "/dev/zero") (literal "/dev/random") (literal "/dev/urandom"))
(deny file-read* (subpath "/System/Volumes/Data"))
(allow file-write* (literal "/dev/null"))
"""


def _mac_profile(program: str, cwd: str) -> str:
    """sandbox-exec rules for one run: MAC_PROFILE, plus the run's own folder and the toolchain when it is installed somewhere else."""
    q = lambda p: json.dumps(os.path.realpath(p))
    extra = ""
    if os.path.isabs(program) or "/" not in program:  # not ./run: a compiled program has no toolchain, and its folder is allowed below
        home = Path(os.path.realpath(shutil.which(program) or program)).parent.parent
        if len(home.parts) > 3:  # a JDK or an interpreter's own folder, never / or a home folder
            extra = f"(allow file-read* (subpath {q(str(home))}))"
    return MAC_PROFILE + extra + f"(allow file-read* file-write* (subpath {q(cwd)}))"


def _exec(cmd: List[str], cwd: str, timeout: int) -> Tuple[int, str]:
    status, out = _run(cmd, cwd, timeout)
    if status in (-signal.SIGKILL, 128 + signal.SIGKILL):  # a run that takes too long is stopped with -1, so this was the system
        out = f"{out.rstrip()}\n\nStopped: your code used too much memory.".strip()
    return status, out


def _run(cmd: List[str], cwd: str, timeout: int) -> Tuple[int, str]:
    if sandbox_url():
        return _exec_remote(cmd, cwd, timeout)
    if shutil.which("sandbox-exec"):
        profile = _mac_profile(cmd[0], cwd)
        cmd = ["sandbox-exec", "-p", profile] + cmd
    env = {"PATH": os.environ.get("PATH", ""), "HOME": cwd, "TMPDIR": cwd}  # no API keys in the child's environment; compilers write temp files to TMPDIR
    # shortcut: output is spooled to disk and only truncated afterwards; cap while reading if print floods become a problem
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            status = proc.wait(timeout)
            note = ""
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            status, note = -1, f"\nStopped after {timeout}s. Infinite loop?"
        out.seek(0)
        text = out.read(MAX_OUTPUT).decode(errors="replace")
    return status, text + note


# Types LeetCode defines for you. Added to a build only when referenced and not declared by the candidate.
# toString is what the test runner compares, so two trees or lists with the same values are equal.
HELPERS = {
    "TreeNode": """public class TreeNode {
    public int val; public TreeNode left, right;
    public TreeNode() {}
    public TreeNode(int val) { this.val = val; }
    public TreeNode(int val, TreeNode left, TreeNode right) { this.val = val; this.left = left; this.right = right; }
    public String toString() {
        java.util.List<String> out = new java.util.ArrayList<>();
        java.util.LinkedList<TreeNode> q = new java.util.LinkedList<>();
        q.add(this);
        while (!q.isEmpty() && out.size() < 10000) {
            TreeNode n = q.poll();
            out.add(n == null ? "null" : String.valueOf(n.val));
            if (n != null) { q.add(n.left); q.add(n.right); }
        }
        while (out.get(out.size() - 1).equals("null")) out.remove(out.size() - 1);
        return out.toString();
    }
}
""",
    "ListNode": """public class ListNode {
    public int val; public ListNode next;
    public ListNode() {}
    public ListNode(int val) { this.val = val; }
    public ListNode(int val, ListNode next) { this.val = val; this.next = next; }
    public String toString() {
        java.util.List<Integer> out = new java.util.ArrayList<>();
        for (ListNode n = this; n != null && out.size() < 10000; n = n.next) out.add(n.val);
        return out.toString();
    }
}
""",
}


def helpers_for(code: str, *more: str) -> dict:
    text = "\n".join((code,) + more)
    return {
        f"{name}.java": src
        for name, src in HELPERS.items()
        if re.search(rf"\b{name}\b", text) and not re.search(rf"\b(?:class|record|interface)\s+{name}\b", code)
    }


def compilable_starter(code: str) -> str:
    """Give empty non-void methods a placeholder return, so the untouched starter compiles."""
    defaults = {"int": "0", "long": "0", "short": "0", "byte": "0", "double": "0", "float": "0", "boolean": "false", "char": "' '"}
    pattern = r"(public\s+(?:static\s+)?(?!class\b|void\b|static\b)([\w.]+(?:\s*<[^(){}]*>)?(?:\s*\[\])*)\s+\w+\s*\([^)]*\)\s*(?:throws[^{]+)?\{)((?:\s*//[^\n]*)*)(\n?[ \t]*)\}"

    def fill(m):
        indent = m[4].lstrip("\n") + "    "
        return f"{m[1]}{m[3]}\n{indent}return {defaults.get(m[2], 'null')};{m[4]}}}"

    # the tests call the method from outside the class, and small models sometimes make it private
    code = re.sub(r"(\bclass\s+Solution\s*\{\s*)private\s+(?=[^;=]*\()", r"\1public ", code, count=1)
    return re.sub(pattern, fill, code)


def _source(code: str) -> Tuple[str, str]:
    m = re.search(r"^\s*public\s+(?:(?:final|abstract|sealed)\s+)*(?:class|interface|enum|record)\s+(\w+)", code, re.M)
    name = m.group(1) if m else "Solution"
    if not re.search(r"^\s*package\s", code, re.M):
        code = "import java.util.*; " + code  # same line, so error line numbers still match the editor
    return f"{name}.java", code


FILE_MARK = re.compile(r"^// ?File: ?([A-Za-z0-9_][A-Za-z0-9_.-]{0,63})[ \t]*$", re.M)  # any name and extension, like editor.js; no folders


def has_files(code: str) -> bool:
    return bool(FILE_MARK.search(code))


def split_files(code: str) -> List[Tuple[str, str]]:
    """The editor's contents as [(file name, text)]. An LLD answer is several files kept in one box, each under a `// File: Name.ext` line.
    Code without those lines is one file, named after its public class (the same rule as editor.js)."""
    marks = list(FILE_MARK.finditer(code))
    if not marks:
        return [(_source(code)[0], code)]
    files = [(_source(code[: marks[0].start()])[0], code[: marks[0].start()])] if code[: marks[0].start()].strip() else []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(code)
        files.append((m[1], code[m.end() + 1 : end].strip("\n") + "\n"))
    return files


QUIET_JAVA = re.compile(r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|//[^\n]*|/\*[\s\S]*?\*/')  # strings and comments


def _main_class(files: dict) -> str:
    """Qualified name of the class whose braces enclose main, preferring Main.java; '' if none does."""
    for name in sorted(files, key=lambda n: n != "Main.java"):
        text = QUIET_JAVA.sub(" ", files[name])
        around, declared = [], ""  # one entry for each open brace: the class it belongs to, or ""
        for m in re.finditer(r"\b(?:class|enum|record|interface)\s+(\w+)|[{};]|static\s+void\s+main\s*\(", text):
            if m[1]:
                declared = m[1]
            elif m[0] in "{};":
                if m[0] == "{":
                    around.append(declared)
                elif m[0] == "}" and around:
                    around.pop()
                declared = ""
            else:
                pkg = re.search(r"^\s*package\s+([\w.]+)\s*;", text, re.M)
                return (f"{pkg[1]}." if pkg else "") + ("$".join(filter(None, around)) or Path(name).stem)
    return ""


def run_project(code: str, run: bool = True) -> str:
    """Compile every file in the editor and run the class that has main (just compile when run is False)."""
    reason = unavailable()
    if reason:
        return reason
    if not code.strip():
        return "The editor is empty."
    everything = dict(split_files(code))
    files = {n: t for n, t in everything.items() if n.endswith(".java")}  # the others (a .json, a .txt) are data the program may read
    if not files:
        return "There is no .java file to compile. Add a class, for example Main.java."
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        for name, text in everything.items():
            Path(d, name).write_text(_source(text)[1] if name in files else text)
        helpers = helpers_for("\n".join(files.values()))
        for helper, text in helpers.items():
            Path(d, helper).write_text(text)
        status, out = _exec(["javac", "-J-XX:-UsePerfData", "-g", "-encoding", "utf-8", "-d", ".", *files, *helpers], d, COMPILE_TIMEOUT)
        if status != 0:
            return "Compilation failed\n\n" + out
        main = _main_class(files)
        if not run:
            return "Compiled successfully" + (f"\n\n{out}" if out.strip() else "")
        if not main:
            return "Compiled successfully\n\nNothing to run: no class has `public static void main(String[] args)`. Add one, for example in a Main class."
        _, out = _exec(["java", "-XX:-UsePerfData", "-Xmx256m", "-cp", ".", main], d, RUN_TIMEOUT)
        return out or "(finished with no output)"


def _build_and_run(code: str, main_class: str = "", main_source: str = "", args: tuple = (), data: dict = {}) -> str:
    reason = unavailable()
    if reason:
        return reason
    if not code.strip():
        return "The editor is empty."
    with tempfile.TemporaryDirectory(prefix="interview-run-") as d:
        name, src = _source(code)
        helpers = helpers_for(code, main_source)
        for helper, text in helpers.items():
            Path(d, helper).write_text(text)
        files = [name, *helpers]
        Path(d, name).write_text(src)
        status, out = _exec(["javac", "-J-XX:-UsePerfData", "-g", "-encoding", "utf-8"] + files, d, COMPILE_TIMEOUT)
        if status != 0:
            return "Compilation failed\n\n" + out
        if not main_class:
            return "Compiled successfully" + (f"\n\n{out}" if out.strip() else "")
        Path(d, f"{main_class}.java").write_text(main_source)
        for data_name, text in data.items():
            Path(d, data_name).write_text(text)
        files.append(f"{main_class}.java")
        status, out = _exec(["javac", "-J-XX:-UsePerfData", "-g", "-encoding", "utf-8"] + files, d, COMPILE_TIMEOUT)
        if status != 0:
            if re.search(r"cannot access Solution|symbol: +class Solution\b", out):  # nothing of ours in the message: the file it names is not the user's
                return "Compilation failed\n\nThere is no class named Solution. Reset code brings the starter back."
            what = {"RunTests": "one of your test cases", "RunBank": "the test runner (keep the class name Solution and the method name)"}.get(main_class, "")
            return f"Your code compiles, but {what + ' does' if what else 'your debug statements do'}n't\n\n" + out
        _, out = _exec(["java", "-XX:-UsePerfData", "-Xmx256m", "-cp", ".", main_class, *args], d, RUN_TIMEOUT)
        return out or "(finished with no output)"


def compile_code(code: str) -> str:
    return run_project(code, run=False) if len(split_files(code)) > 1 else _build_and_run(code)


def parse_tests(text: str) -> List[Tuple[str, str]]:
    tests = []
    for line in text.splitlines():
        line = line.strip().strip("`").strip()
        if line.endswith(SEP.strip()) and not line.endswith("=>=>"):
            line = line[:-2].rstrip() + SEP  # "call =>" with the expected value still empty: keep it so Run tests can say so
        elif line.startswith(SEP.lstrip()):
            line = " " + line  # "=> value" with the input still empty: the same
        if SEP in line and not line.startswith(("//", "#")):
            call, expected = line.split(SEP, 1)
            call = re.sub(r"^(?:\d+[.)]\s*|[-*]\s+)", "", call).strip().strip("`")
            tests.append((call, expected.strip().rstrip(";").strip("`")))
    return tests


def run_tests(code: str, tests_text: str) -> str:
    tests = parse_tests(tests_text)
    if not tests:
        return "No test cases. Click 'Generate tests', or write one per line like:\ntwoSum(new int[]{2,7}, 9) => new int[]{0,1}"
    checks = "\n".join(
        f"        check({i}, {json.dumps(call)}, () -> new Solution().{call}, () -> {expected});" for i, (call, expected) in enumerate(tests, 1)
    )
    harness = """import java.util.*;
import java.util.concurrent.*;

public class RunTests {
    static int passed = 0;
    interface Code { Object get() throws Throwable; }

    static String show(Object o) {
        String s = Arrays.deepToString(new Object[]{o});
        return s.substring(1, s.length() - 1);
    }

    static void check(int n, String call, Code actual, Code expected) throws Throwable {
        FutureTask<Object> task = new FutureTask<>(() -> {
            try { return actual.get(); }
            catch (Exception | Error e) { throw e; }
            catch (Throwable t) { throw new RuntimeException(t); }
        });
        Thread t = new Thread(task);
        t.setDaemon(true);
        t.start();
        try {
            String got = show(task.get(%d, TimeUnit.SECONDS)), want = show(expected.get());
            if (got.equals(want)) { passed++; System.out.println("PASS  Test " + n + "  " + call + "  ->  " + got); }
            else System.out.println("FAIL  Test " + n + "  " + call + "\\n      expected: " + want + "\\n      got:      " + got);
        } catch (TimeoutException e) {
            System.out.println("TIMEOUT  Test " + n + "  " + call + "\\n      took longer than %ds. Infinite loop, or too slow. Remaining tests skipped.");
            System.exit(0);
        } catch (ExecutionException e) {
            System.out.println("ERROR  Test " + n + "  " + call);
            e.getCause().printStackTrace(System.out);
        }
    }

    public static void main(String[] args) throws Throwable {
%s
        System.out.println("\\n" + passed + "/%d tests passed");
        System.exit(0);
    }
}
""" % (TEST_TIMEOUT, TEST_TIMEOUT, checks, len(tests))
    return _build_and_run(code, "RunTests", harness)


def debug(code: str, statements: str) -> str:
    if not statements.strip():
        return "Write some Java to run, e.g.\nSystem.out.println(Arrays.toString(new Solution().twoSum(new int[]{2,7}, 9)));"
    main = "import java.util.*;\npublic class Debug {\n    public static void main(String[] args) throws Throwable {\n" + statements + "\n    }\n}\n"
    return _build_and_run(code, "Debug", main)


def test_prompt(problem: str, code: str, lang: str = "java") -> list:
    if lang == "java":
        how = ("Write 8 test cases for this interview problem, to be run against the Java method in the given code. "
               "Output ONLY the test cases, one per line, in exactly this format:\n"
               "methodName(javaArg1, javaArg2) => javaExpectedValue\n"
               "Both sides are Java expressions (e.g. new int[]{1,2}, List.of(1,2), \"abc\", true). The call is prefixed with `new Solution().` automatically. "
               "TreeNode(val), TreeNode(val, left, right), ListNode(val) and ListNode(val, next) already exist. ")
    else:
        how = f"Write 8 test cases for this interview problem, to be run against the {langs.label(lang)} code given. " + langs.test_instructions(lang) + " "
    return [
        {"role": "system", "content": how + (
            "Cover the examples, edge cases (empty, single element, duplicates, negatives, boundaries) and one larger case. "
            "Only use inputs with exactly one correct output, and only inputs inside every limit the problem gives. Compute each expected value from the problem statement, "
            "not from the code, which may be wrong. No comments, no numbering, no solution code."
        )},
        {"role": "user", "content": f"PROBLEM:\n{problem}\n\nCODE:\n{code}"},
    ]


def recheck_prompt(problem: str, calls: List[str]) -> list:
    """Work the answers out a second time, without seeing the first ones."""
    return [
        {"role": "system", "content": "For each numbered call below, work out the one correct result from the problem statement, step by step. Check first that the input is inside every limit "
                                      "the problem gives. Then finish with one line per call, exactly `ANSWER <number>: <value>`, with the value written the way the call writes its values, "
                                      "or `ANSWER <number>: INVALID` when the input breaks a limit or has no single correct result."},
        {"role": "user", "content": f"PROBLEM:\n{problem}\n\nCALLS:\n" + "\n".join(f"{i}. {c}" for i, c in enumerate(calls, 1))},
    ]
