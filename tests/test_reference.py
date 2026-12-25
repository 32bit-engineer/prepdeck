import json

import pytest

from api import bank, reference
from ui.coding import session_rules


def test_a_graded_interview_and_a_limited_assistant_get_no_reference_at_all():
    for name, needs in reference.BY_TAG:
        tags = list(needs)
        assert reference.note("interview", tags) == "" and reference.note("practice", tags, limited=True) == ""
        assert reference.note("practice", tags) != ""


def test_the_reference_holds_no_example_and_no_code():
    for name, needs in reference.BY_TAG:
        g, block = reference._guides()[name], reference.note("practice", list(needs))
        assert block and "```" not in block
        for example in g["examples"]:
            assert example["why"] not in block and example["title"] not in block


def test_this_module_cannot_reach_a_solution():
    for name in ("articles", "db", "bank", "saved", "solutions"):
        assert not hasattr(reference, name)  # it reads one json file and nothing else


def test_dp_on_a_string_beats_plain_dp_and_an_unknown_tag_gives_nothing():
    assert reference.pattern_for(["Dynamic Programming", "String"]) == "DP on Strings"
    assert reference.pattern_for(["Dynamic Programming"]) == "1D Dynamic Programming"
    assert reference.pattern_for(["Array"]) is None and reference.note("practice", ["Array"]) == ""


class FakeLLM:
    def init_bot(self, description, kind):
        return [{"role": "system", "content": f"You are the {kind} interviewer.\n\nPROBLEM:\n{description}"}]


@pytest.fixture
def window(monkeypatch):
    monkeypatch.setattr(bank, "slug_of", lambda ctx: "longest-substring")
    monkeypatch.setattr(bank, "get", lambda slug: {"tags": json.dumps(["String", "Sliding Window"])})


def test_the_practice_coach_is_given_the_pattern_guide_and_the_interviewer_is_not(window):
    practice = session_rules({"type": "coding", "topic": "x", "mode": "practice"}, "p", FakeLLM(), "java", False)[0]["content"]
    interview = session_rules({"type": "coding", "topic": "x", "mode": "interview"}, "p", FakeLLM(), "java", False)[0]["content"]
    assert "[REFERENCE:" in practice and "our own guide to Sliding Window" in practice
    assert "The bank can be wrong" in practice  # said as a fact, a small model repeated a wrong tag to the learner (docs/reference-eval.md)
    assert "[REFERENCE:" not in interview and "REFERENCE" not in interview
