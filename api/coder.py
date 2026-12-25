"""The coding agent of a "Build with AI" build round, for a candidate who chose it over the limited assistant.
It reads their files, runs the checks that came with the codebase and proposes changes. A proposal is only a line in attempt_events until the candidate accepts it.
It never has the rubric, the hidden checks or the solution: they are in neither its prompt nor its tools."""

import difflib
import json
import re
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from api import ade, agent, db, runlang, runner
from api.llm import CODE_MARK, _env_int, bounded, unforge

ROUNDS = 8  # model calls for one message; the last may not call tools, so a reply always comes out
MAX_CALLS = 30  # tool calls for one message: a round can hold several
MAX_CHANGES, MAX_RUNS = 6, 3  # of those, proposals and runs
MAX_EDIT = 12000  # characters of one proposal, old and new together
MAX_PROJECT, MAX_FILES = 200_000, 40  # of all files together; the editor's own limit
CLIP = 12000  # characters of one tool result
KEEP = 16  # messages of the conversation the model gets; what became of its proposals is told apart from them
NOTES = "NOTES.md"
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")  # as in editor.js: no folders


# ---- proposals: {id, file, old, new, why, diff, outcome}; outcome None while it waits

def proposals(attempt_id) -> List[Dict[str, Any]]:
    out: Dict[int, Dict[str, Any]] = {}
    for e in db.query("SELECT id, kind, data FROM attempt_events WHERE attempt_id = ? AND kind IN ('proposed', 'accepted', 'declined', 'replaced', 'outdated') ORDER BY id", attempt_id):
        data = json.loads(e["data"])
        if e["kind"] == "proposed":
            out[e["id"]] = {**data, "id": e["id"], "outcome": None}
        elif data["change"] in out:
            out[data["change"]]["outcome"] = e["kind"]
    return list(out.values())


def waiting(attempt_id) -> List[Dict[str, Any]]:
    return [c for c in proposals(attempt_id) if not c["outcome"]]


def fits(files: Dict[str, str], change: Dict[str, Any]) -> Optional[str]:
    """The file with this change in it, or None when the text it replaces is not there exactly once (any more)."""
    have, old = files.get(change["file"], ""), change["old"]
    if not old:
        return None if have.strip() else change["new"]
    return have.replace(old, change["new"], 1) if have.count(old) == 1 else None


def decide(ctx, code: str, change_id, accept: bool, save: Callable[[str], bool]) -> Tuple[Optional[str], str]:
    """The candidate's answer to one proposal: (the code with it, "") when it was accepted, else (None, what to tell them). save keeps the code and says if it could."""
    with db.transaction():
        if not db.is_open(ctx["attempt_id"]):
            return None, "This interview has ended, so nothing more is saved."
        change = next((c for c in waiting(ctx["attempt_id"]) if c["id"] == change_id), None)
        if not change:
            return None, "That change is no longer open."
        note = lambda actor, kind: db.add_event(ctx["attempt_id"], actor, kind, change=change["id"])
        if not accept:
            note("candidate", "declined")
            return None, ""
        files = dict(runner.split_files(code))
        text = fits(files, change)
        if text is None or runner.FILE_MARK.search(text):
            note("platform", "outdated")
            return None, f"{change['file']} has changed since, so this proposal no longer fits. Ask the agent to look again."
        code = ade._bundle({**files, change["file"]: text})
        if not save(code):
            return None, "This interview has ended, so nothing more is saved."
        note("candidate", "accepted")
        return code, ""


# ---- what the model can do

def _clean(text: str) -> str:
    """Text a model wrote, as it can be stored and shown everywhere: no NUL, no half characters, one kind of line end."""
    return str(text).replace("\r\n", "\n").replace("\x00", "").encode("utf-8", "replace").decode()


def tools(ctx, code: str) -> agent.Tools:
    """For one message. The agent works on the candidate's files with its own proposals of this message in them; the candidate's code stays as it is."""
    files, attempt = dict(runner.split_files(code)), ctx["attempt_id"]
    lang = ade.base_for(ctx)["lang"]
    used = {"calls": 0, "runs": 0, "changes": 0}

    def read_file(file: str) -> str:
        if file not in files:
            return f"There is no file {file}. The files are: {', '.join(files)}."
        db.add_event(attempt, "assistant", "read", file=file)
        return unforge(files[file])

    def search_code(text: str) -> str:
        db.add_event(attempt, "assistant", "searched", text=_clean(text)[:200])
        found = [f"{name}:{n}: {line.strip()[:200]}" for name, body in files.items() for n, line in enumerate(body.splitlines(), 1) if text.lower() in line.lower()] if text.strip() else []
        return unforge("\n".join(found[:50])) or "Not found."

    def run_checks() -> str:
        used["runs"] += 1
        if used["runs"] > MAX_RUNS:
            return "No more runs for this message. Say what you know."
        out = runlang.run_project(ade._bundle(files), lang)
        passed = ade.passed(out)
        if not out.startswith(ade.NOT_A_RUN):
            db.add_event(attempt, "assistant", "ran", passed=passed and passed[0], of=passed and passed[1])
        return unforge(out)

    def propose_change(file: str, old: str, new: str, why: str) -> str:
        change = {"file": file, "old": _clean(old), "new": _clean(new), "why": " ".join(_clean(why).split())[:300]}
        if not NAME.fullmatch(file) or file.endswith("."):
            return "A file name has letters, digits, _ . - and no folder."
        if file == NOTES:
            return f"{NOTES} is where the engineer writes down their own decisions. You cannot change it."
        if file not in files and file.lower() in {name.lower() for name in files}:
            return "There is a file with the same name in other capitals. Use its exact name."
        if len(change["old"]) + len(change["new"]) > MAX_EDIT:
            return f"That is more than {MAX_EDIT} characters. Propose a smaller change."
        text = fits(files, change)
        if text is None:
            count = files.get(file, "").count(change["old"]) if change["old"] else 0
            return (f"{file} exists already: give the text to replace in old." if not change["old"] else f"There is no file {file}. The files are: {', '.join(files)}." if file not in files
                    else f"The old text is in {file} {count} times. Copy more lines around it, so that it is there once." if count else f"The old text is not in {file}. Read the file and copy the text exactly.")
        if text == files.get(file):
            return "That changes nothing."
        after = {**files, file: text}
        if runner.FILE_MARK.search(text):
            return "A line that starts with // File: divides the files here, so it cannot be part of one."
        if len(after) > MAX_FILES or sum(map(len, after.values())) > MAX_PROJECT:
            return "The project would get too large."
        if used["changes"] >= MAX_CHANGES:
            return f"{MAX_CHANGES} changes is the most for one message. Let the engineer look at these first."
        diff = "\n".join(line for line in list(difflib.unified_diff(files.get(file, "").splitlines(), text.splitlines(), lineterm="", n=3))[2:])
        with db.transaction():
            if not used["changes"]:  # a new set of changes takes the place of what still waited from an earlier message
                for c in waiting(attempt):
                    db.add_event(attempt, "assistant", "replaced", change=c["id"])
            if not db.add_event(attempt, "assistant", "proposed", **change, diff=diff):
                return "Nothing more can be proposed in this round."
        used["changes"] += 1
        files.update(after)
        return "Proposed. It waits for the engineer's decision. What you read and run from here on has it in it."

    def counted(fn):
        def run(**args):
            used["calls"] += 1
            return fn(**args) if used["calls"] <= MAX_CALLS else "No more tool calls for this message. Answer with what you have."
        return run

    return {
        "read_file": ("Read one file.", {"file": "Its name."}, counted(read_file)),
        "search_code": ("Find the lines, in all files, that contain a text.", {"text": "The text, not a pattern."}, counted(search_code)),
        "propose_change": ("Propose one edit in one file. The engineer sees it as a diff and accepts or declines it.",
                           {"file": "The file's name, or the name of a new file.", "old": "The exact text to replace, which must be in the file once. Empty for a new file.",
                            "new": "The text that takes its place, or the whole new file.", "why": "One sentence for the engineer: what this change does."}, counted(propose_change)),
        "run_checks": ("Run the project with your proposals of this message in it. Returns the output of the checks that came with it.", {}, counted(run_checks)),
    }


def _told(attempt_id) -> str:
    """What became of the latest proposals, for the model: the candidate decides without a message."""
    all_ = proposals(attempt_id)
    lines = [f"{n}. {c['file']} ({c['why']}): {c['outcome'] or 'still waiting; a new proposal takes the place of all that wait'}" for n, c in enumerate(all_, 1)][-10:]
    return "\nYour proposals so far:\n" + "\n".join(lines) if lines else ""


def reply(llm, history: List[Dict[str, str]], ctx, code: str) -> Iterator[str]:
    """The agent's answer to the latest message, as pieces of text. An empty piece says that a step was taken."""
    said = [{"role": m["role"], "content": unforge(m["content"].split(CODE_MARK)[0]) if m["role"] == "user" else m["content"]} for m in history[1:]][-KEEP:]
    files = ", ".join(f"{name} ({len(text.splitlines())} lines)" for name, text in runner.split_files(code))
    said[-1]["content"] += f"\n\n[From the workspace, not from the engineer. Files: {files}. Their code may have changed since your last message.{_told(ctx['attempt_id'])}]"
    run, spoke = agent._anthropic if llm.provider == "anthropic" else agent._openai, False
    first = max((c["id"] for c in proposals(ctx["attempt_id"])), default=0)
    for piece in bounded(lambda: run(llm, [history[0], *said], tools(ctx, code), _env_int("MAX_TOKENS_AGENT", 4000), ROUNDS, CLIP)):
        spoke = spoke or bool(piece.strip())
        yield piece
    if not spoke:
        yield "My proposal is below." if any(c["id"] > first for c in proposals(ctx["attempt_id"])) else "I did not get anywhere with that. Ask me for a smaller step."


# ---- what the page is told

def steps(attempt_id) -> str:
    """What the agent did for the latest message, in a line."""
    since = db.query("SELECT MAX(id) AS id FROM attempt_events WHERE attempt_id = ? AND actor = 'candidate' AND kind = 'said'", attempt_id)[0]["id"] or 0
    done = [(e["kind"], json.loads(e["data"])) for e in db.query("SELECT kind, data FROM attempt_events WHERE attempt_id = ? AND actor = 'assistant' AND id > ? ORDER BY id", attempt_id, since)]
    read = list(dict.fromkeys(d["file"] for kind, d in done if kind == "read"))
    ran = [d for kind, d in done if kind == "ran"]
    out = [f"Read {', '.join(read)}."] if read else []
    out += ["Searched the code."] if any(kind == "searched" for kind, _ in done) else []
    out += [f"Ran the checks with its changes: {ran[-1]['passed']} of {ran[-1]['of']} pass." if ran[-1]["of"] else "Ran the project: it stopped before its checks."] if ran else []
    return " ".join(out)


def count(change: Dict[str, Any]) -> Tuple[int, int]:
    """(lines added, lines removed)"""
    lines = change["diff"].splitlines()
    return sum(line.startswith("+") for line in lines), sum(line.startswith("-") for line in lines)

