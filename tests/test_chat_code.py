from utils.ui import fence_code

CPP = """class Solution {
public:
    vector<int> twoSum(vector<int>& nums, int target) {
        unordered_map<int, int> seen;
        for (int i = 0; i < (int)nums.size(); i++) {
            seen[nums[i]] = i;
        }
        return {};
    }
};"""

PY = """def two_sum(nums, target):
    seen = {}
    for i, n in enumerate(nums):
        if target - n in seen:
            return [seen[target - n], i]
        seen[n] = i"""


def test_pasted_cpp_is_fenced_whole():
    assert fence_code(CPP) == "```\n" + CPP + "\n```"


def test_pasted_python_is_fenced_whole():
    assert fence_code(PY) == "```\n" + PY + "\n```"


def test_blank_line_inside_the_code_stays_in_the_block():
    code = "int a = 1;\n\nint b = 2;"
    assert fence_code(code) == "```\n" + code + "\n```"


def test_prose_around_code_is_kept_outside_the_block():
    out = fence_code("Here is my approach, it is O(n):\n" + PY + "\nDoes that look right?")
    assert out.startswith("Here is my approach, it is O(n):\n\n```\ndef two_sum")
    assert out.endswith("seen[n] = i\n```\n\nDoes that look right?")


def test_plain_sentences_are_left_alone():
    for text in (
        "I would use a hash map to store the complement.\nThen return the indices when I find it.",
        "First, sort the array.\nSecond, use two pointers; one at each end.",
        "return the indices of the two numbers\nfor each number check the complement",
        "hint",
        "int x = 5;",  # one line: nothing to box
    ):
        assert fence_code(text) == text


def test_already_fenced_text_is_untouched():
    text = "```python\n" + PY + "\n```"
    assert fence_code(text) == text


def test_uniform_leading_indent_is_removed():
    out = fence_code("    if (a) {\n        b();\n    }")
    assert out == "```\nif (a) {\n    b();\n}\n```"
