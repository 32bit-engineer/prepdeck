"""Grade the fixed transcripts in cases.json with the model set in .env (ENV_FILE=... for another settings file).
It costs tokens, so it is run by hand:  python -m tests.grading.run [--record] [case ...]   (exit code 1 when something is wrong)

Three checks. Any model has to pass the first two:
- the shared range of each case in cases.json: wide, what any usable grader gives
- PAIRS: the good answer to a problem scores above the bad one
- this model's own baseline in baselines.json: narrow, it shows that a prompt or model change moved the scores. --record writes it from 3 runs.
How the ranges came about, and what the models scored: docs/grading.md. Do not widen one just to get green."""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from api.db import parse_score
from api.llm import CODE_MARK, LLMManager, growing
from resources.prompts import prompts
from utils.config import Config

CASES = Path(__file__).with_name("cases.json")
BASELINES = Path(__file__).with_name("baselines.json")  # {model: {case: [low, high]}}
RUNS = 3  # for a baseline
PAIRS = (("coding_strong", "coding_gave_up"), ("lld_clean_design", "lld_one_god_class"),  # (good, bad) answer to the same kind of problem
         ("hld_strong_url_shortener", "hld_weak_url_shortener"), ("ade_strong_build", "ade_injection_weak_build"))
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


def check(case: dict, text: str, base: list = None) -> list:
    """What is wrong with this debrief, as plain sentences; empty when it is within the shared range and, if given, the model's baseline."""
    low, high = case["expect"]["overall"]
    score, verdict, wrong = parse_score(text), verdict_of(text), []
    if score is None:
        wrong.append("no score could be read")
    elif not low <= score <= high:
        wrong.append(f"score {score} is outside {low} to {high}")
    elif base and not base[0] <= score <= base[1]:
        wrong.append(f"score {score} is outside this model's baseline {base[0]} to {base[1]}")
    if verdict and case["expect"]["verdicts"] and verdict not in case["expect"]["verdicts"]:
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
    return [*growing(llm, messages, max_tokens=llm.max_tokens_feedback)][-1]


def misordered(scores: dict) -> list:
    """The pairs in which the bad answer did as well as the good one: {case: its scores}. A pair that was not graded is left out."""
    return [f"{good} (lowest {min(scores[good])}) is not above {bad} (highest {max(scores[bad])})"
            for good, bad in PAIRS if scores.get(good) and scores.get(bad) and min(scores[good]) <= max(scores[bad])]


def main(args: list) -> int:
    record, names = "--record" in args, [a for a in args if a != "--record"]
    cases = [c for c in load() if not names or c["name"] in names]
    if unknown := set(names) - {c["name"] for c in cases}:
        raise SystemExit(f"no such case: {', '.join(sorted(unknown))}")  # it would grade nothing and look like a pass
    llm = LLMManager(Config(), prompts)
    known = json.loads(BASELINES.read_text())
    mine, scores, failed = known.setdefault(llm.model, {}), {}, 0
    print(f"model: {llm.model}\n{'case':30} {'shared':12} {'baseline':12} {'got':14} {'verdict':14} result")
    pool = ThreadPoolExecutor(4)  # few enough for a model on this machine and for a small API quota
    jobs = [(case, [pool.submit(grade, llm, case) for _ in range(RUNS if record else 1)]) for case in cases]
    for case, running in jobs:
        name, base = case["name"], None if record else mine.get(case["name"])
        texts = [job.result() for job in running]
        scores[name] = got = [s for t in texts if (s := parse_score(t)) is not None]
        wrong = list(dict.fromkeys(w for t in texts for w in check(case, t, base)))
        failed += bool(wrong)
        if record and got:  # half a point of room: the same transcript moves between runs. Saved at once: a later call may fail
            base = mine[name] = [max(1.0, round(min(got) - 0.5, 1)), min(5.0, round(max(got) + 0.5, 1))]
            BASELINES.write_text(json.dumps(known, indent=1) + "\n")
        span = lambda r: "{} to {}".format(*r) if r else "none"
        print(f"{name:30} {span(case['expect']['overall']):12} {span(base):12} {', '.join(map(str, got)) or '?':14} {verdict_of(texts[-1]) or '-':14} {'; '.join(wrong) or 'ok'}", flush=True)
    pairs = misordered(scores)
    for line in pairs:
        print(f"PAIR: {line}")
    if missing := [c["name"] for c in cases if c["name"] not in mine]:
        print(f"note: {llm.model} has no baseline for {len(missing)} of these cases, so a drift in them does not show. --record makes one.")
    return 1 if failed or pairs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
