"""The Models tab's Test button always answers, with a worked/failed flag, whatever the model server does."""

from api import models
from ui import models as page
from utils.errors import APIError


class Router:
    def __init__(self, error=None):
        self.error = error

    def get(self, spec):
        if self.error:
            raise self.error


def test_reachable_model():
    ok, message = page.test_model(Router(), "ollama:qwen2.5:7b-instruct")
    assert ok and "is reachable" in message


def test_nothing_chosen_is_a_failure_not_a_crash():
    assert page.test_model(Router(), None) == (False, "Pick a model first.")
    assert page.test_model(Router(), "")[0] is False


def test_grading_with_the_interview_model_needs_no_check():
    ok, message = page.test_model(Router(RuntimeError("must not be asked")), models.SAME)
    assert ok and "own model" in message


def test_api_error_is_reported():
    ok, message = page.test_model(Router(APIError("key is empty")), "anthropic:claude-opus-5-5")
    assert not ok and "key is empty" in message


def test_any_other_error_is_reported_too():
    ok, message = page.test_model(Router(TimeoutError("took too long")), "ollama:x")
    assert not ok and "TimeoutError" in message and "took too long" in message


def test_message_is_escaped_in_the_status_line():
    assert "<script>" not in page.say("<script>alert(1)</script>", "bad")
    assert page.say("") == ""
