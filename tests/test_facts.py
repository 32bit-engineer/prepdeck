"""The AI may not guess what the platform can check: limits, whether the code is right, and what an input really gives."""

import json
import zlib

import pytest

from api import bank, db, facts, runner
from api.llm import CODE_MARK, INTERVIEW_NOTE, PRACTICE_NOTE
from tests.test_interview_flow import fake_llm
from ui import coding

STATEMENT = "## Strong Pair\nPick two numbers.\n\n**Constraints:**\n\n- `1 <= nums.length <= 50`\n- `1 <= nums[i] <= 100`"
PAIR = "class Solution:\n    def pair(self, nums):\n        return max(x ^ y for x in nums for y in nums if abs(x - y) <= min(x, y))"
WRONG = "class Solution:\n    def pair(self, nums):\n        return 7"
P = {"slug": "strong-pair", "title": "Strong Pair", "method": "pair", "ordering": 0, "statement": STATEMENT, "ntests": 2,
     "starter": bank.java_starter("pair", ["nums"], ["int[]"], "int"), "tests": zlib.compress(json.dumps([[[[1, 2, 3, 4, 5]], 7], [[[10, 100]], 0]]).encode())}


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(bank, "get", lambda slug: P if slug == P["slug"] else None)
    monkeypatch.setattr(facts, "_known", {})
    monkeypatch.setattr(facts, "CHAT_WAIT", 30)
    pid = db.add_problem("coding", "Arrays", "Easy", STATEMENT, P["starter"], "m")
    db.execute("UPDATE problems SET bank_slug = ? WHERE id = ?", P["slug"], pid)
    return {"type": "coding", "problem_id": pid, "attempt_id": db.add_attempt(pid, "m", lang="python"), "lang": "python", "minutes": 0, "model": "m"}


def said(*texts):
    return [{"role": "system", "content": "s"}, *({"role": "assistant" if i % 2 else "user", "content": t} for i, t in enumerate(texts))]


needs_python = pytest.mark.skipif(bool(runner.unavailable_exposed()), reason="no sandbox here")


@needs_python
def test_the_model_gets_the_limits_the_verdict_and_the_true_values(ctx):
    note = coding.checked(said("n is at most 1000\n| [10, 15] | 9 |\n| [100000,200000] | 165120 |"), PAIR, ctx)
    assert "1 <= nums.length <= 50" in note and "1 <= nums[i] <= 100" in note
    assert "Accepted 2/2" in note and "It is correct" in note
    assert "pair([10, 15]) = 5;" in note
    assert "pair([100000, 200000]) = 166880 (this input is outside the problem's limits)" in note


@needs_python
def test_wrong_code_brings_a_real_failing_input_and_no_values(ctx):
    note = coding.checked(said("is [10, 15] 9?"), WRONG, ctx)
    assert "Wrong answer 1/2" in note and "pair([10,100])" in note and "Right answers" not in note and "It is correct" not in note


@needs_python
def test_the_tool_runs_one_input_and_says_whether_to_trust_it(ctx):
    tool = coding.interviewer_tools(PAIR, ctx)["run_input"][2]
    for call in ("[10,15]", "pair([10,15])", "nums = [10,15]"):
        assert "returns 5. Their code is accepted" in tool(call)
    assert "can differ" in coding.interviewer_tools(WRONG, ctx)["run_input"][2]("[10,15]")
    assert "not one input" in tool("the empty array")


def test_only_the_limits_when_there_is_no_code_or_no_answer_in_time(ctx, monkeypatch):
    monkeypatch.setattr(facts, "_check", lambda *a: pytest.fail("nothing to run"))
    assert "1 <= nums.length <= 50" in coding.checked(said("hi"), P["starter"], ctx)
    monkeypatch.setattr(facts, "_check", lambda *a: __import__("time").sleep(0.3) or ["late"])
    monkeypatch.setattr(facts, "CHAT_WAIT", 0.01)
    assert "late" not in coding.checked(said("hi"), PAIR, ctx)


def test_a_check_that_could_not_run_is_not_remembered_as_a_result(ctx, monkeypatch):
    monkeypatch.setattr(bank, "submit", lambda *a: "The code runner is busy. Try again in a moment.")
    assert "Their code" not in coding.checked(said("hi"), PAIR, ctx) and not facts._known


def test_inputs_are_read_the_ways_people_write_them():
    two = {**P, "method": "twoSum", "starter": bank.java_starter("twoSum", ["nums", "target"], ["int[]", "int"], "int[]")}
    assert facts.inputs("try twoSum([2,7], 9), or nums = [3,3], target = 6; nums=[1,2]", two) == [[[2, 7], 9], [[3, 3], 6]]
    assert facts.inputs("nums[0] and [1,2] then [10, 15] | 9, [\"a\"], [1,", P) == [[[1, 2]], [[10, 15]]]
    grid = {**P, "method": "go", "starter": bank.java_starter("go", ["grid"], ["int[][]"], "int")}
    assert facts.inputs("[[1,2],[3,4]]", grid) == [[[[1, 2], [3, 4]]]]


def test_the_facts_reach_the_model_and_never_the_chat(ctx):
    llm, seen = fake_llm(), []
    llm.get_text = lambda messages, **k: seen.append(messages) or iter(["ok"])
    history = said("earlier", "yes")
    *_, (stored, _, _) = coding.send_request("code", "", history, [["my message", None]], llm, None, lambda h: facts.HEAD + "- x\n]")
    last = seen[0][-1]["content"]
    assert last.index("my message") < last.index("CHECKED FACTS") < last.index(CODE_MARK)
    assert "CHECKED FACTS" not in json.dumps(stored)


@needs_python
def test_the_grader_gets_them_for_the_whole_conversation(ctx, monkeypatch):
    llm, seen = fake_llm(), []
    llm.get_text = lambda messages, **k: seen.append(messages) or iter(["OVERALL: 4/5"])
    router = type("R", (), {"get": lambda self, spec: llm})()
    talk = said("[10,15] gives 9", "ok", "a", "b", "c", "d")
    list(coding.grade_interview(STATEMENT, PAIR, PAIR, talk, ctx, router))
    assert "pair([10, 15]) = 5" in seen[0][1]["content"] and "outrank the transcript" in seen[0][0]["content"]


def test_both_sessions_carry_the_rule():
    for note in (INTERVIEW_NOTE, PRACTICE_NOTE):
        assert note.count("only source of limits") == 1


def test_a_written_test_needs_a_second_source(monkeypatch):
    cases = [("f(1)", "1"), ("f(2)", "9"), ("f(3)", "3"), ("f(4)", "4")]
    monkeypatch.setattr(coding.runlang, "run_tests", lambda *a: "PASS  Test 1  f(1)  ->  1\nFAIL  Test 2  f(2)")
    llm, asked = fake_llm(), []
    llm.get_text = lambda messages, **k: asked.append(messages[1]["content"]) or iter(["work\nANSWER 1: 2\n**ANSWER 2:** `3`\nANSWER 3: INVALID"])
    assert coding.confirmed(cases, "p", "code", "python", llm) == [("f(1)", "1"), ("f(3)", "3")]
    assert "f(1)" not in asked[0] and "9" not in asked[0]  # only the open ones, without the first answer
