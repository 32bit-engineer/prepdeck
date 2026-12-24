"""The Models tab's Test button always answers, with a worked/failed flag, whatever the model server does."""

import pytest

from api import models
from ui import models as page
from utils.errors import APIError


class Router:
    def __init__(self, error=None):
        self.error = error

    def get(self, spec, retest=False):
        if self.error:
            raise self.error


def test_reachable_model():
    ok, message = page.test_model(Router(), "ollama:qwen2.5:7b-instruct")
    assert ok and "works" in message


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


class Client:
    status = True
    test_status = None

    def __init__(self, answers, code=None):
        self.answers, self.code, self.asked = answers, code, 0

    def test_llm(self):
        self.asked, self.test_status = self.asked + 1, self.code
        return self.answers


def test_the_default_model_is_really_asked(monkeypatch):
    monkeypatch.setenv("SELF_HOST", "true")
    good, bad = Client(True), Client(False, 401)
    assert page.test_model(models.Router(good), models.ENV_DEFAULT)[0] and good.asked == 1
    ok, message = page.test_model(models.Router(bad), models.ENV_DEFAULT)
    assert not ok and "did not accept the API key" in message


def test_only_a_model_that_can_run_is_kept(monkeypatch):
    monkeypatch.setenv("SELF_HOST", "true")
    models.check("ollama:some-new-model"), models.check(models.ENV_DEFAULT), models.check(models.SAME, grading=True)
    for bad in ("nonsense", "nope:x", "openai:", models.SAME):
        with pytest.raises(APIError, match="not a valid model"):
            models.check(bad)
    monkeypatch.setenv("SELF_HOST", "false")
    with pytest.raises(APIError, match="OpenAI key first"):
        models.check("openai:gpt")


def test_the_tile_for_every_interview_shows_a_model_only_when_they_agree(tmp_path, monkeypatch):
    from api import db
    from resources.data import interview_types
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    for _, type_ in interview_types:
        db.set_setting(f"model.{type_}", "ollama:a")
    assert page.shared() == "ollama:a"
    db.set_setting("model.coding", "ollama:b")
    assert page.shared() is None
