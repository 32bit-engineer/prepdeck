"""Python, JavaScript, C++ and C in the code editor: starters, running, the problem bank, and what a language switch keeps."""
import sys

import pytest

from api import bank, db, langs, runlang
from ui import coding

JAVA = "public class Solution {\n    public int[] twoSum(int[] nums, int target) {\n        \n    }\n}"
CASES = [([[2, 7, 11, 15], 9], [0, 1]), ([[3, 2, 4], 6], [1, 2]), ([[1], 2], [5])]
BANK = {"starter": JAVA, "ordering": 1}
SOLUTIONS = {
    "python": "class Solution:\n    def twoSum(self, nums: List[int], target: int) -> List[int]:\n        seen = {}\n        for i, x in enumerate(nums):\n            if target - x in seen: return [seen[target - x], i]\n            seen[x] = i\n",
    "javascript": "class Solution {\n  twoSum(nums, target) { const m = new Map(); for (let i = 0; i < nums.length; i++) { if (m.has(target - nums[i])) return [m.get(target - nums[i]), i]; m.set(nums[i], i); } }\n}\n",
    "cpp": "class Solution {\npublic:\n    vector<int> twoSum(vector<int>& nums, int target) {\n        unordered_map<int,int> m;\n        for (int i = 0; i < (int)nums.size(); i++) { if (m.count(target - nums[i])) return {m[target - nums[i]], i}; m[nums[i]] = i; }\n        return {};\n    }\n};\n",
}
needs = lambda lang: pytest.mark.skipif(not runlang.tool(lang), reason=f"no {lang} toolchain here")


def test_signature_and_starters():
    assert langs.signature(JAVA) == ("int[]", "twoSum", [("int[]", "nums"), ("int", "target")])
    assert "def twoSum(self, nums: List[int], target: int) -> List[int]:" in langs.starter_from_bank("python", JAVA)
    assert "twoSum(nums, target) {" in langs.starter_from_bank("javascript", JAVA)
    assert "vector<int> twoSum(vector<int>& nums, int target)" in langs.starter_from_bank("cpp", JAVA)
    assert "int* twoSum(int* nums, int numsSize, int target, int* returnSize)" in langs.starter_from_bank("c", JAVA)
    assert langs.starter_from_bank("java", JAVA) == JAVA
    grouped = "public class Solution {\n    public List<List<String>> group(String[] strs) {\n    }\n}"
    assert "def group(self, strs: List[str]) -> List[List[str]]:" in langs.starter_from_bank("python", grouped)
    assert "vector<vector<string>> group(vector<string>& strs)" in langs.starter_from_bank("cpp", grouped)
    assert "Solution:" in langs.starter_from_bank("python", "class Odd {}")  # never Java text under another language's name
    assert langs.norm("nonsense") == "java" and langs.of_label("C++") == "cpp"


GROUPED = {
    "python": "class Solution:\n    def odd(self, n):\n        return [[i % 2 == 1] for i in range(n)]\n",
    "javascript": "class Solution {\n  odd(n) { return [...Array(n).keys()].map((i) => [i % 2 === 1]); }\n}\n",
    "cpp": "class Solution {\npublic:\n    vector<vector<bool>> odd(int n) { vector<vector<bool>> r; for (int i = 0; i < n; i++) r.push_back({i % 2 == 1}); return r; }\n};\n",
}


@pytest.mark.parametrize("lang", ["python", "javascript", "cpp"])
def test_a_problem_that_returns_a_java_list_can_be_submitted(lang):
    if not runlang.tool(lang):
        pytest.skip("no toolchain")
    p = {"starter": "public class Solution {\n    public List<List<Boolean>> odd(int n) {\n    }\n}", "ordering": 0}
    assert "2/2 tests passed" in runlang.run_bank(GROUPED[lang], p, [([2], [[False], [True]]), ([0], [])], False, lang)


@pytest.mark.parametrize("lang", ["python", "javascript", "cpp"])
def test_bank_cases(lang):
    if not runlang.tool(lang):
        pytest.skip("no toolchain")
    out = runlang.run_bank(SOLUTIONS[lang], BANK, CASES, False, lang)
    assert "PASS  Test 1" in out and "PASS  Test 2" in out
    assert "FAIL  Test 3" in out and "expected: [5]" in out and "2/3 tests passed" in out
    assert coding.verdict_of(out) == "Wrong answer 2/3"


@pytest.mark.parametrize("lang", ["python", "javascript", "cpp"])
def test_text_tests_and_errors(lang):
    if not runlang.tool(lang):
        pytest.skip("no toolchain")
    call = {"cpp": "twoSum(vector<int>{2,7}, 9) => vector<int>{0,1}"}.get(lang, "twoSum([2,7], 9) => [0,1]")
    assert "1/1 tests passed" in runlang.run_tests(SOLUTIONS[lang], call, lang)  # a temporary also binds to vector<int>&
    broken = {"python": "def f(:\n", "javascript": "class {\n", "cpp": "class Solution { int x }"}[lang]
    assert runlang.compile_code(broken, lang).startswith("Compilation failed")
    assert coding.verdict_of(runlang.compile_code(broken, lang)) == "Compile error"


@needs("python")
def test_python_limits():
    loop = "class Solution:\n    def spin(self):\n        while True: pass\n"
    assert "took longer than 3s" in runlang.run_tests(loop, "spin() => 1", "python")
    if sys.platform == "darwin":  # the macOS sandbox hides /Users from the candidate's code
        assert "PermissionError" in runlang.run_project(f"print(open({__file__!r}).read())", "python")


@needs("c")
def test_c_scalars_and_no_bank():
    code = "int add(int a, int b) { return a + b; }\nint main(void) { printf(\"%d\\n\", add(1, 2)); return 0; }\n"
    out = runlang.run_tests(code, "add(2, 3) => 5\nadd(1, 1) => 3", "c")
    assert "PASS  Test 1" in out and "FAIL  Test 2" in out and "1/2 tests passed" in out
    assert runlang.run_project(code, "c").strip() == "3"
    assert "available in Java, Python, JavaScript and C++" in runlang.run_bank(code, BANK, CASES, False, "c")


def test_debug_and_empty_messages():
    assert "Write some Python" in runlang.debug("x = 1", "", "python")
    assert runlang.run_project("  ", "python") == "The editor is empty."


@pytest.mark.parametrize("lang", ["c", "cpp"])
def test_a_crash_is_said(lang):
    if runlang.unavailable(lang):
        pytest.skip("no compiler")
    bad = "volatile int *q = 0; *q = 1;"
    assert "The program crashed: segmentation fault" in runlang.debug("int x;", bad, lang)
    out = runlang.run_project('int main(void) { puts("before"); fflush(stdout); abort(); }', lang)
    assert out.startswith("before") and "The program crashed: aborted" in out
    files = f"// File: main.{lang}\nint main(void) {{ {bad} return 0; }}\n// File: other.{lang}\nint y;\n"
    assert runlang.project_files(files, lang) and "The program crashed" in runlang.run_project(files, lang)
    assert runlang.run_project("int main(void) { return 3; }", lang) == "(finished with no output)"  # not a crash


def test_java_still_goes_to_the_java_runner(monkeypatch):
    monkeypatch.setattr(runlang.runner, "run_project", lambda code: "java ran")
    assert runlang.run_project("class A {}", "java") == "java ran" and runlang.run_project("class A {}") == "java ran"


def test_language_note_for_the_interviewer():
    history = [{"role": "system", "content": "You are an interviewer."}, {"role": "user", "content": "hi"}]
    py = coding.with_language(history, "python")
    assert "Python, not Java" in py[0]["content"] and py[1] == history[1]
    assert coding.with_language(py, "cpp")[0]["content"].count("[LANGUAGE]") == 1 and "C++" in coding.with_language(py, "cpp")[0]["content"]
    assert coding.with_language(py, "java")[0]["content"] == "You are an interviewer."


def test_another_language_changes_nothing_else_in_the_rules():
    """What was said in the introduction, the notes on earlier sessions and the rule that more problems follow are all added after the language."""
    for first in ("java", "python"):
        rules = coding.with_language([{"role": "system", "content": "You are an interviewer."}], first)
        rules[0]["content"] += "\n\nThey said: I work on payments."
        for lang in ("cpp", "python", "java", "c"):
            rules = coding.with_language(rules, lang)
            text = rules[0]["content"]
            assert text.startswith("You are an interviewer.") and text.count("They said: I work on payments.") == 1
            assert text.count("[LANGUAGE]") == (lang != "java")
            assert lang == "java" or f"in {langs.label(lang)}, not Java" in text


def test_attempt_remembers_its_language():
    pid = db.add_problem("coding", "Arrays", "Easy", "## P\nbody", "class Solution {}", "m")
    a = db.add_attempt(pid, "m", lang="python")
    assert db.get_attempt(a)["lang"] == "python"
    db.set_lang(a, "cpp")
    assert db.get_attempt(a)["lang"] == "cpp" and db.get_attempt(db.add_attempt(pid, "m"))["lang"] == "java"


def test_starter_text_per_language():
    pid = db.add_problem("coding", "Arrays", "Easy", "## P\nbody", "class Solution {\n    // your code here\n}", "m")
    ctx = {"problem_id": pid, "type": "coding"}
    assert coding.starter_text(ctx, "python").startswith("class Solution:")  # no model: the template
    assert coding.starter_text({**ctx, "starters": {"python": "kept"}}, "python") == "kept"
    assert coding.starter_text(ctx, "c") == langs.fallback_starter("c", "coding").strip()


def test_test_prompt_names_the_language():
    from api import runner
    assert "Python" in runner.test_prompt("p", "c", "python")[0]["content"] and "Java" in runner.test_prompt("p", "c")[0]["content"]


def test_split_call_for_cpp_temporaries():
    assert runlang.split_call("twoSum(vector<int>{2,7}, 9)") == ("twoSum", ["vector<int>{2,7}", "9"])
    assert runlang.split_call('f("a,b", map<int,int>{}, 3)') == ("f", ['"a,b"', "map<int,int>{}", "3"])
    assert runlang.split_call("not a call") is None
