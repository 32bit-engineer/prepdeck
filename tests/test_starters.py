"""A starter shows the signature, whatever the model wrote around it (#69)."""

import shutil
import subprocess

import pytest

from api import langs, runner, starters
from api.llm import LLMManager

SOLVED = {
    "java": """import java.util.HashMap;
import java.util.List;
class Solution {
    private Map<Integer, Integer> seen = new HashMap<>();
    // SECRET: keep what you have seen
    public List<Integer> twoSum(int[] nums, final int target) {
        for (int i = 0; i < nums.length; i++) { if (SECRET(nums, i)) { return List.of(i); } }
        return null;
    }
    public boolean SECRET(int[] nums, int i) { char c = '}'; return seen.containsKey(nums[i]); }
    public static void main(String[] args) { new Solution().twoSum(null, 1); }
}""",
    "python": '''import SECRET
class Solution:
    """SECRET: use a map"""
    SEEN = SECRET.make()
    def twoSum(self, nums: List[int], target: int = SECRET.go()) -> List[int]:
        # SECRET
        return self.SECRET(nums, {})
    def SECRET(self, nums, seen):
        return [seen[n] for n in nums]
''',
    "javascript": """class Solution {
  /** SECRET @param {number[]} nums */
  seen = { SECRET: 1 };
  twoSum(nums, target = SECRET) { const s = "}"; for (const n of nums) { if (this.SECRET(n)) { return [n]; } } }
  SECRET(n) { return this.seen[n]; }
}""",
    "cpp": """#include <SECRET>
using namespace std;
class Solution {
    unordered_map<int, int> SECRET;
    bool helper(int SECRET) { return true; }
public:
    vector<int> twoSum(vector<int>& nums, int target) {
        for (int i = 0; i < nums.size(); i++) { if (SECRET.count(nums[i])) { return {i}; } }
        return {};
    }
};""",
    "c": """#include "SECRET.h"
#define SECRET 1
static int SECRET2(int a) { return a; }
int SECRETcmp(const void* a, const void* b) { return 0; }
int* twoSum(int* nums, int numsSize, int target, int* returnSize) { for (;;) { SECRETcmp(nums, nums); } return SECRET2(1); }""",
}


@pytest.mark.parametrize("lang", langs.LANGS)
@pytest.mark.parametrize("cut", (None, 0.9))
def test_a_solution_never_gets_through(lang, cut):
    reply = SOLVED[lang][:int(len(SOLVED[lang]) * cut) if cut else None]
    llm = LLMManager.__new__(LLMManager)
    llm.get_text = lambda *a, **k: iter([f"Here you go:\n```\n{reply}"])
    code = llm.get_starter_code("p", "coding", lang)[0]
    assert "twoSum" in code and "SECRET" not in code and "seen" not in code.lower() and "for " not in code and "HashMap" not in code, code


@pytest.mark.parametrize("lang", langs.LANGS)
def test_what_has_no_signature_becomes_the_plain_starter(lang):
    for reply in ("I cannot do that.", "", "for (;;) { SECRET }", "class Solution { int SECRET = 1; }", "SECRET = 1"):
        for kind in ("coding", "lld"):
            llm = LLMManager.__new__(LLMManager)
            llm.get_text = lambda *a, **k: iter([reply])
            assert "SECRET" not in llm.get_starter_code("p", kind, lang)[0]
            if "class" not in reply:
                assert llm.get_starter_code("p", kind, lang)[0].strip() == langs.fallback_starter(lang, kind).strip()


def test_a_type_the_signature_uses_comes_with_its_fields_only():
    java = starters.bare("""class Solution { public Interval[] merge(Interval[] a) { return new Best().run(a); } }
class Interval { int start, end = 3; Interval(int s, int e) { start = s; end = e; } int SECRET() { return 1; } }
class Best { int SECRET; }""", "java", "coding")
    assert "int start, end;" in java and "Interval(int s, int e) { start = s; end = e; }" in java and "SECRET" not in java and "Best" not in java
    cpp = starters.bare("struct Interval { int start; Interval(int s) : start(s) {} int SECRET() { return 1; } };\nclass Solution { public: int f(vector<Interval>& a) { SECRET(); } };", "cpp", "coding")
    assert "Interval(int s) : start(s) {}" in cpp and "SECRET" not in cpp and cpp.index("struct Interval") < cpp.index("class Solution")
    python = starters.bare("class Interval:\n    def __init__(self, s):\n        self.s = s\n    def SECRET(self): return 1\nclass Solution:\n    def f(self, a: List[Interval]) -> int:\n        return SECRET", "python", "coding")
    assert "self.s = s" in python and "SECRET" not in python


def test_a_class_to_design_keeps_all_its_public_methods_and_none_of_its_parts():
    java = starters.bare("""class Node { int key; Node next; }
class LRUCache { private Node head; private Map<Integer, Node> map; LRUCache(int capacity) { map = new HashMap<>(); }
  public int get(int key) { return map.get(key).key; } public void put(int key, int value) { if (get(key) < 0) move(head); } private void move(Node n) { } }""", "java", "coding")
    assert all(x in java for x in ("LRUCache(int capacity)", "int get(int key)", "void put(int key, int value)")) and not any(x in java for x in ("Node", "Map", "move"))
    c = starters.bare("""typedef struct { int size; int* table; } LRUCache;
bool cmp(int a, int b) { return a == b; }
LRUCache* create(int capacity) { return malloc(1); }
int get(LRUCache* obj, int key) { return cmp(key, 1); }""", "c", "coding")
    assert "} LRUCache;" in c and "create(int capacity)" in c and "int get(" in c and "table" not in c and "cmp" not in c


@pytest.mark.parametrize("lang,reply,name", [
    ("java", "enum Size { S, L }\npublic class ParkingLot { private Map<String, Spot> spots; public Ticket park(Car c) { return null; } }", "public class ParkingLot"),
    ("python", "class Spot:\n    pass\nclass ParkingLot:\n    def __init__(self):\n        self.spots = {}\n    def park(self, car): pass", "class ParkingLot"),
    ("javascript", "class ParkingLot { constructor() { this.spots = {}; } park(car) {} }", "class ParkingLot"),
    ("cpp", "class ParkingLot { public: bool park(int spots); };", "class ParkingLot"),
    ("c", "typedef struct { int spots; } ParkingLot;\nvoid park(ParkingLot* p);", "} ParkingLot;"),
])
def test_a_design_starts_with_a_name_only(lang, reply, name):
    code = starters.bare(reply, lang, "lld")
    assert name in code and langs.LANGS[lang]["comment"] + " your design here" in code
    assert not any(x in code.lower().replace("parkinglot", "") for x in ("spot", "park", "enum", "map"))


@pytest.mark.skipif(not shutil.which("javac"), reason="needs a JDK")
def test_the_java_starter_compiles(tmp_path):
    code = runner.compilable_starter(starters.bare(SOLVED["java"], "java", "coding"))
    (tmp_path / "Solution.java").write_text(code)
    done = subprocess.run(["javac", "-d", str(tmp_path), str(tmp_path / "Solution.java")], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


def test_a_type_that_is_only_methods_keeps_what_there_is_to_call():
    java = runner.compilable_starter(starters.bare("""interface NestedInteger { boolean isInteger(); int getInteger(); }
class Solution { public int depth(List<NestedInteger> a) { return SECRET; } }
class Box { public int size() { return SECRET; } }""", "java", "coding"))
    assert "boolean isInteger();" in java and "int getInteger();" in java and "SECRET" not in java and "Box" not in java
    java = runner.compilable_starter(starters.bare("class Solution { public Cache make(int n) { return null; } }\nclass Cache { Cache(int n) { SECRET(); } int get(int key) { return SECRET; } }", "java", "coding"))
    assert "public int get(int key) {" in java and java.count("return") == 2 and "SECRET" not in java
    cpp = starters.bare("class NestedInteger { public: bool isInteger() const; };\nclass Solution { public: int depth(vector<NestedInteger>& a) { return SECRET; } };", "cpp", "coding")
    assert "bool isInteger() const;" in cpp and "SECRET" not in cpp
    python = starters.bare("class NestedInteger:\n    def isInteger(self) -> bool:\n        return SECRET\nclass Solution:\n    def depth(self, a: List[NestedInteger]) -> int:\n        return SECRET", "python", "coding")
    assert "def isInteger(self) -> bool:" in python and "SECRET" not in python
