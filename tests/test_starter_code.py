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
    code = "class Solution {\n    public int f(int n) {\n        // your code here\n    }\n}\n"
    assert make(f"```java\n{code}```").get_starter_code("p", "coding") == (code, code)


def test_falls_back_on_error():
    assert "class Solution" in make(APIError("down")).get_starter_code("p", "coding")[0]


def test_empty_for_non_code_interviews():
    assert make("x").get_starter_code("p", "system_design") == ("", "")
