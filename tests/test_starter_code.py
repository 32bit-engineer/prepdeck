import pytest
from api import langs, runner
from api.llm import LLMManager
from utils.errors import APIError


def make(reply):
    llm = LLMManager.__new__(LLMManager)

    def get_text(*a, **k):
        if isinstance(reply, Exception):
            raise reply
        yield reply

    llm.get_text = get_text
    return llm


def test_strips_fence():
    code = "class Solution {\n    public int f(int x) {\n        // your code here\n    }\n}\n"
    assert make(f"```java\n{code}```").get_starter_code("p", "coding") == (code, code)


def test_falls_back_on_error():
    assert "class Solution" in make(APIError("down")).get_starter_code("p", "coding")[0]


def test_empty_for_non_code_interviews():
    assert make("x").get_starter_code("p", "system_design") == ("", "")


# what the local 7B model wrote for "Shortest Path in a Grid": the whole search, around a "your code here"
LEAK = """import java.util.*;
class Solution {
    private int minCost = Integer.MAX_VALUE;
    private boolean usedJump = false;

    public int minPathCost(int[][] grid, int x, int y) {
        // your code here
        dfs(grid, 0, 0, x, y, 0);
        return minCost;
    }

    private void dfs(int[][] grid, int i, int j, int x, int y, int cost) {
        if (i == grid.length || j == grid[0].length) return;
        else if (cost > 5) { minCost = Math.min(minCost, cost); }
    }
}"""


def test_a_solution_in_the_starter_never_gets_through():
    code = make(LEAK).get_starter_code("p", "coding")[0]
    assert code == "class Solution {\n    public int minPathCost(int[][] grid, int x, int y) {\n        // your code here\n    }\n}\n"
    assert make(LEAK[:330]).get_starter_code("p", "coding")[0] == code  # the reply has a length limit
    helper_first = "class Solution {\n    private int go(int a) {\n        return a * 2;\n    }\n    public int twice(int n) {\n        return go(n);\n    }\n}"
    assert "go" not in make(helper_first).get_starter_code("p", "coding")[0] and "int twice(int n) {" in make(helper_first).get_starter_code("p", "coding")[0]


@pytest.mark.parametrize("lang, wrote, kept, gone", [
    ("python", "from typing import *\nclass Solution:\n    def _go(self, x):\n        return x\n    def paths(\n        self, grid: List[List[int]], k: int = 0\n    ) -> int:\n        def dfs(i, j):\n            return 1\n        return dfs(0, 0)",
     "grid: List[List[int]], k: int = 0", ["dfs", "_go", "return"]),
    ("javascript", "class Solution {\n    constructor() { this.best = 0; }\n    paths(grid, k) {\n        if (k > 1) { return this.best; }\n        for (const row of grid) { this.best++; }\n    }\n}", "paths(grid, k) {", ["best", "for", "if"]),
    ("cpp", "class Solution {\nprivate:\n    int go(int a) { return a; }\npublic:\n    vector<vector<int>> paths(vector<vector<int>>& grid, long long k) {\n        while (k > 0) { k--; }\n        return grid;\n    }\n};",
     "vector<vector<int>> paths(vector<vector<int>>& grid, long long k) {", ["go", "while", "return grid"]),
    ("c", "static int go(int a) { return a; }\n\nint* paths(int** grid, int gridSize, int* returnSize) {\n    if (gridSize == 0) { return 0; }\n    return go(1);\n}\n\nint main() { return 0; }",
     "int* paths(int** grid, int gridSize, int* returnSize) {", ["go", "main", "if"]),
])
def test_only_the_signature_is_kept_in_every_language(lang, wrote, kept, gone):
    code = make(f"```{lang}\n{wrote}\n```").get_starter_code("p", "coding", lang)[0]
    assert kept in code and not [g for g in gone if g in code], code


def test_a_type_the_signature_needs_is_kept_and_no_other():
    wrote = ("import java.math.BigInteger;\nimport java.util.List;\nclass Solution {\n    public List<Interval> merge(List<Interval> all, BigInteger n) {\n        return new Helper().run(all);\n    }\n}\n"
             "class Helper {\n    List<Interval> run(List<Interval> all) { return all; }\n}\npublic class Interval {\n    int start, end;\n    Interval(int s, int e) { start = s; end = e; }\n}\nclass TreeNode { int val; }")
    code = make(wrote).get_starter_code("p", "coding")[0]
    assert "Interval(int s, int e) { start = s; end = e; }\n}" in code and "Helper" not in code and "TreeNode" not in code and "public class" not in code
    assert code.startswith("import java.math.BigInteger;\n") and "java.util" not in code
    assert runner.compile_code(runner.compilable_starter(code)).startswith("Compiled successfully")
    python = make("class Interval:\n    def __init__(self, s, e):\n        self.s = s\n\nclass Solution:\n    def merge(self, all: List[Interval]) -> int:\n        return len(all)\n").get_starter_code("p", "coding", "python")[0]
    assert python.startswith("class Interval:\n    def __init__") and python.endswith("def merge(self, all: List[Interval]) -> int:\n        # your code here\n        pass\n") and "len(" not in python


@pytest.mark.parametrize("wrote", ["Here is how to solve it: use a map.", "class Solution {\n    int best = 0;\n}", "public int f(int x) { return x; }"])
def test_without_a_method_in_solution_it_is_the_plain_starter(wrote):
    assert make(wrote).get_starter_code("p", "coding")[0] == langs.fallback_starter("java", "coding")


@pytest.mark.parametrize("lang, wrote, code", [
    ("java", "public class ParkingLot {\n    private List<Spot> spots;\n    public Ticket park(Car c) { return null; }\n}\nclass Spot {}", "public class ParkingLot {\n    // your design here\n}\n"),
    ("java", "public interface RateLimiter {\n    boolean allow(String id);\n}", "public interface RateLimiter {\n    // your design here\n}\n"),
    ("python", "class ParkingLot:\n    def __init__(self):\n        self.spots = []", "class ParkingLot:\n    # your design here\n    pass\n"),
    ("cpp", "#include <vector>\nclass ParkingLot {\npublic:\n    void park();\n};", "class ParkingLot {\n    // your design here\n};\n"),
    ("c", "// your design here", langs.fallback_starter("c", "lld")),
])
def test_a_design_starter_has_a_name_and_nothing_designed(lang, wrote, code):
    assert make(wrote).get_starter_code("p", "lld", lang)[0] == code
