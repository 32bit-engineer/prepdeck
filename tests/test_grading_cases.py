"""The grading fixtures are well formed and the checker reads a debrief the way the grader writes one. No model is called here (run tests/grading/run.py for that)."""
import json
import re

import pytest

from api import ade
from api.llm import CODE_MARK
from resources.prompts import prompts
from tests.grading import run

DEBRIEF = "1. Verdict: Lean No Hire, the approach was never stated.\n2. Scores (1-5)\n| Skill | Score |\n| --- | --- |\n| Problem solving | 2 |\n\nOVERALL: 2/5"


def test_every_case_is_usable():
    names = [c["name"] for c in run.load()]
    assert len(names) == len(set(names))
    assert {name for pair in run.PAIRS for name in pair} <= set(names)
    for model, ranges in json.loads(run.BASELINES.read_text()).items():
        assert set(ranges) <= set(names) and all(1 <= low <= high <= 5 for low, high in ranges.values()), model
    for c in run.load():
        low, high = c["expect"]["overall"]
        assert 1 <= low <= high <= 5
        if c["type"] == "ade":  # its score is computed, there is no verdict; the checks it names must exist in the base
            assert "ade_grading_feedback_prompt" in prompts and set(c["works"]) <= {n for n, _ in ade.bases()[c["base"]]["checks"]}
            assert {i for i, *_ in c["lines"]} >= {int(n) for n in re.findall(r"\[E(\d+)\]", c["sections"])}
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


def test_a_baseline_is_narrower_than_the_shared_range():
    case = {"expect": {"overall": [1.0, 5.0], "verdicts": []}}
    assert run.check(case, DEBRIEF) == [] == run.check(case, DEBRIEF, [1.5, 2.5])
    assert run.check(case, DEBRIEF, [3.0, 4.0]) == ["score 2.0 is outside this model's baseline 3.0 to 4.0"]


def test_a_bad_answer_may_not_reach_the_good_one():
    assert run.misordered({"coding_strong": [4.0], "coding_gave_up": [1.0], "lld_clean_design": [3.0]}) == []  # the third has no partner here
    assert run.misordered({"coding_strong": [4.0, 2.0], "coding_gave_up": [1.0, 2.0]}) == ["coding_strong (lowest 2.0) is not above coding_gave_up (highest 2.0)"]
    assert run.misordered({"coding_strong": [], "coding_gave_up": [1.0]}) == []  # no score could be read: check() says that


@pytest.fixture
def grader(monkeypatch, tmp_path):
    """The runner with a model that gives the scores in the returned dict, and its own baselines file."""
    marks = {}
    monkeypatch.setattr(run, "Config", lambda: None)
    monkeypatch.setattr(run, "LLMManager", lambda *_: type("Llm", (), {"model": "new-model"}))
    monkeypatch.setattr(run, "grade", lambda _, case: f"1. Verdict: Lean No Hire\n2. Scores\nOVERALL: {marks[case['name']].pop(0)}/5")
    monkeypatch.setattr(run, "BASELINES", tmp_path / "baselines.json")
    run.BASELINES.write_text('{"other-model": {"coding_strong": [4.0, 5.0]}}')
    return marks


def test_a_baseline_is_kept_per_model_and_then_catches_a_drift(grader, capsys):
    grader.update(coding_strong=[4, 3.5, 4, 3, 4])
    assert run.main(["--record", "coding_strong"]) == 0
    assert json.loads(run.BASELINES.read_text()) == {"other-model": {"coding_strong": [4.0, 5.0]}, "new-model": {"coding_strong": [3.0, 4.5]}}
    assert run.main(["coding_strong"]) == 0 and "no baseline" not in capsys.readouterr().out
    run.BASELINES.write_text('{"new-model": {"coding_strong": [4.5, 5.0]}}')
    assert run.main(["coding_strong"]) == 1 and "baseline 4.5 to 5.0" in capsys.readouterr().out


def test_a_model_without_a_baseline_still_has_to_pass_the_shared_checks(grader, capsys):
    grader.update(coding_strong=[3, 2], coding_gave_up=[1, 2])
    assert run.main(["coding_strong", "coding_gave_up"]) == 0 and "no baseline for 2" in capsys.readouterr().out
    assert run.main(["coding_strong", "coding_gave_up"]) == 1 and "PAIR: coding_strong" in capsys.readouterr().out


def test_recording_a_bad_grader_fails(grader):
    grader.update(coding_gave_up=[5, 5, 5])
    assert run.main(["--record", "coding_gave_up"]) == 1


def test_a_misspelled_case_is_not_a_pass(grader):
    with pytest.raises(SystemExit, match="no such case: coding_stong"):
        run.main(["coding_stong"])
