import shutil
import sys

import pytest

from api import runner

pytestmark = pytest.mark.skipif(not shutil.which("javac"), reason="needs a JDK")

GOOD = """class Solution {
    public int[] twoSum(int[] nums, int target) {
        Map<Integer, Integer> seen = new HashMap<>();
        for (int i = 0; i < nums.length; i++) {
            Integer j = seen.get(target - nums[i]);
            if (j != null) return new int[]{j, i};
            seen.put(nums[i], i);
        }
        return null;
    }
}"""
TESTS = "twoSum(new int[]{2,7,11,15}, 9) => new int[]{0,1}\ntwoSum(new int[]{3,2,4}, 6) => new int[]{1,2}"


def body(java):
    return "class Solution { int f(int x) throws Exception { %s } }" % java


def test_compiles_without_explicit_imports():
    assert runner.compile_code(GOOD).startswith("Compiled successfully")


def test_compile_error_has_the_editor_line_number():
    out = runner.compile_code("class Solution {\n  int f() {\n    return nope;\n  }\n}")
    assert "Compilation failed" in out and "Solution.java:3" in out


def test_public_interface_gets_the_right_filename():
    assert runner.compile_code("public interface ParkingLot {}").startswith("Compiled successfully")


def test_all_pass():
    assert "2/2 tests passed" in runner.run_tests(GOOD, TESTS)


def test_wrong_answer_shows_expected_and_got():
    out = runner.run_tests(body("return x + 1;"), "f(1) => 1")
    assert "expected: 1" in out and "got:      2" in out and "0/1" in out


def test_exception_shows_stack_trace():
    out = runner.run_tests(body("return x / 0;"), "f(1) => 1")
    assert "ArithmeticException" in out and "Solution.java" in out


def test_infinite_loop_is_stopped():
    assert "took longer than" in runner.run_tests(body("while (true) {}"), "f(1) => 1")


def test_broken_test_case_is_not_blamed_on_the_code():
    assert "one of your test cases doesn't" in runner.run_tests(GOOD, "nope(1) => 1")


def test_debug_prints():
    assert "indices: [0, 1]" in runner.debug(GOOD, 'System.out.println("indices: " + Arrays.toString(new Solution().twoSum(new int[]{2,7}, 9)));')


def test_parse_tolerates_model_formatting():
    assert runner.parse_tests("```java\n1. f(1) => 2;\n- f(-1) => 0\nsome chatter\n```") == [("f(1)", "2"), ("f(-1)", "0")]


@pytest.mark.skipif(sys.platform != "darwin", reason="sandbox-exec is macOS only")
def test_sandbox_blocks_reading_home():
    out = runner.debug(GOOD, 'System.out.println("listed: " + java.nio.file.Files.list(java.nio.file.Path.of("/Users/Shared")).count());')
    assert "listed:" not in out and "Exception" in out


@pytest.mark.skipif(sys.platform != "darwin", reason="sandbox-exec is macOS only")
def test_sandbox_blocks_network():
    out = runner.debug(GOOD, 'new java.net.Socket("127.0.0.1", 7860); System.out.println("connected");')
    assert "connected" not in out and "Exception" in out


def test_child_does_not_see_api_keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
    assert "null" in runner.debug(GOOD, 'System.out.println(System.getenv("OPENAI_API_KEY"));')


def test_refuses_when_exposed_on_the_network(monkeypatch):
    monkeypatch.setenv("GRADIO_SERVER_NAME", "0.0.0.0")
    monkeypatch.delenv("ALLOW_CODE_RUN", raising=False)
    monkeypatch.delenv("SANDBOX_URL", raising=False)  # with a sandbox service configured, running code is allowed even when exposed
    assert "off because" in runner.compile_code(GOOD)
