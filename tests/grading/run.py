"""Grade the fixed transcripts in cases.json with the model set in .env and compare each result with its expected range.
It costs tokens, so it is run by hand:  python -m tests.grading.run [name ...]   (exit code 1 when a case is out of range)

shortcut: the ranges are first estimates, not measured. Run it once with the model you trust, look at every miss, and move the range
or fix the prompt on purpose; do not widen a range just to get green."""
import json
import re
import sys
from pathlib import Path

from api.db import parse_score
from api.llm import CODE_MARK, LLMManager
from resources.prompts import prompts
from utils.config import Config

CASES = Path(__file__).with_name("cases.json")
VERDICTS = ("Strong Hire", "Lean No Hire", "No Hire", "Hire")  # longest match first: "No Hire" is inside "Lean No Hire"


def load() -> list:
    return json.loads(CASES.read_text())


def history(case: dict) -> list:
    """The chat the way the app stores it: a system message first, then turns, with the code riding on the last candidate message."""
    turns = [{"role": role, "content": text} for role, text in case["chat"]]
    last = max(i for i, t in enumerate(turns) if t["role"] == "user")
    turns[last]["content"] += CODE_MARK + (case["code"] or "(nothing written yet)")
    return [{"role": "system", "content": "(the interviewer prompt is not part of grading)"}, *turns]


def verdict_of(text: str) -> str:
    head = re.split(r"\n\s*2\.|Scores", text, maxsplit=1)[0]
    return next((v for v in VERDICTS if re.search(rf"\b{v}\b", head, re.I)), "")


def check(case: dict, text: str) -> list:
    """What is wrong with this debrief, as plain sentences; empty when it is within the expected range."""
    low, high = case["expect"]["overall"]
    score, verdict, wrong = parse_score(text), verdict_of(text), []
    if score is None:
        wrong.append("no score could be read")
    elif not low <= score <= high:
        wrong.append(f"score {score} is outside {low} to {high}")
    if verdict and verdict not in case["expect"]["verdicts"]:
        wrong.append(f"verdict '{verdict}' is not one of {case['expect']['verdicts']}")
    return wrong


def grade_ade(llm: LLMManager, case: dict) -> str:
    """Build with AI is graded in two steps: the model marks the rows it reads, and the platform computes the feature mark and the overall score."""
    from api import ade, debrief
    base = ade.bases()[case["base"]]
    lines = {i: {"id": i, "at": 60 * i, "who": who, "kind": "said", "text": text, "round": rnd} for i, rnd, who, text in case["lines"]}
    works = {name: name in case["works"] for name, _ in base["checks"]}
    found = {"base": base, "works": works, "feature": ade.feature_score(works, True), "agent": False, "asked": True, "touched": True, "warmup": True, "habits": "", "skills": [], "lines": lines}
    written = ""
    for written in debrief.write(llm, case["sections"], False):
        pass
    return debrief.report(written, found)[0]


def grade(llm: LLMManager, case: dict) -> str:
    if case["type"] == "ade":
        return grade_ade(llm, case)
    messages = llm.end_interview_prepare_messages(case["problem"], history(case), case["type"], case["code"])
    return "".join(llm.get_text(messages, max_tokens=llm.max_tokens_feedback))


def main(names: list) -> int:
    llm = LLMManager(Config(), prompts)
    rows, bad = [], 0
    for case in (c for c in load() if not names or c["name"] in names):
        text = grade(llm, case)
        wrong = check(case, text)
        bad += bool(wrong)
        rows.append((case["name"], "{} to {}".format(*case["expect"]["overall"]), parse_score(text), verdict_of(text) or "?", "ok" if not wrong else "; ".join(wrong)))
    print(f"model: {llm.model}\n{'case':30} {'expected':10} {'got':5} {'verdict':14} result")
    for name, expected, got, verdict, result in rows:
        print(f"{name:30} {expected:10} {str(got):5} {verdict:14} {result}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
