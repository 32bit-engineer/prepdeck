"""The grading fixtures are well formed and the checker reads a debrief the way the grader writes one. No model is called here (run tests/grading/run.py for that)."""
from api.llm import CODE_MARK
from resources.prompts import prompts
from tests.grading import run

DEBRIEF = "1. Verdict: Lean No Hire, the approach was never stated.\n2. Scores (1-5)\n| Skill | Score |\n| --- | --- |\n| Problem solving | 2 |\n\nOVERALL: 2/5"


def test_every_case_is_usable():
    names = [c["name"] for c in run.load()]
    assert len(names) == len(set(names))
    for c in run.load():
        low, high = c["expect"]["overall"]
        assert 1 <= low <= high <= 5
        if c["type"] == "ade":  # its score is computed, there is no verdict; the checks it names must exist in the base
            from api import ade
            assert "ade_grading_feedback_prompt" in prompts and set(c["works"]) <= {n for n, _ in ade.bases()[c["base"]]["checks"]}
            assert {i for i, *_ in c["lines"]} >= {int(n) for n in __import__("re").findall(r"\[E(\d+)\]", c["sections"])}
            continue
        assert c["expect"]["verdicts"] and f"{c['type']}_grading_feedback_prompt" in prompts
        h = run.history(c)
        mine = [m for m in h if m["role"] == "user"]
        assert h[0]["role"] == "system" and CODE_MARK in mine[-1]["content"] and all(CODE_MARK not in m["content"] for m in mine[:-1])


def test_checker_reads_score_and_verdict():
    assert run.verdict_of(DEBRIEF) == "Lean No Hire"  # not "No Hire" or "Hire"
    case = {"expect": {"overall": [1.0, 3.0], "verdicts": ["Lean No Hire"]}}
    assert run.check(case, DEBRIEF) == []
    assert run.check({"expect": {"overall": [4.0, 5.0], "verdicts": ["Hire"]}}, DEBRIEF) == ["score 2.0 is outside 4.0 to 5.0", "verdict 'Lean No Hire' is not one of ['Hire']"]
    assert run.check(case, "no scores here") == ["no score could be read"]
