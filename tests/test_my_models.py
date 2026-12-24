import json

import pytest
from cryptography.fernet import Fernet

from api import db, keys, models, netguard, users
from utils.errors import APIError


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "m.db"))
    monkeypatch.setenv("SELF_HOST", "false")
    monkeypatch.setenv("KEY_ENCRYPTION_KEYS", Fernet.generate_key().decode())
    monkeypatch.setenv("SKIP_LLM_TEST", "1")
    models._listed.clear()
    token = users.current.set(1)
    yield monkeypatch
    users.current.reset(token)


def test_the_models_offered_by_the_key_are_what_can_be_picked(hosted):
    keys.save(1, "gemini", "gem-user-key-1234")
    hosted.setattr(models, "_fetch", lambda provider, key: ["gemini-9-pro", "gemini-3.5-flash-lite"])
    assert [s for _, s in models.choices()] == ["gemini:gemini-9-pro", "gemini:gemini-3.5-flash-lite"]
    with pytest.raises(APIError, match="does not offer"):
        models.check("gemini:gemini-3.8-flash")


def test_when_the_provider_cannot_be_asked_the_usual_suggestions_are_used(hosted):
    keys.save(1, "gemini", "gem-user-key-1234")
    hosted.setattr(models, "_fetch", lambda provider, key: [])
    assert "gemini:gemini-3.8-flash" in [s for _, s in models.choices()]
    models.check("gemini:gemini-3.8-flash")


def test_a_model_turned_off_is_not_offered_refused_and_shown_as_off(hosted):
    keys.save(1, "gemini", "gem-user-key-1234")
    hosted.setattr(models, "_fetch", lambda provider, key: [])
    db.set_setting("models.off", json.dumps(["gemini:gemini-3.8-flash"]))
    assert "gemini:gemini-3.8-flash" not in [s for _, s in models.choices()]
    assert (models.PAUSED + models.label("gemini:gemini-3.8-flash"), "gemini:gemini-3.8-flash") in models.unavailable()
    with pytest.raises(APIError, match="turned this model off"):
        models.check("gemini:gemini-3.8-flash")
    with pytest.raises(APIError, match="turned off"):
        models.Router(None).get("gemini:gemini-3.8-flash")


def test_models_of_providers_without_a_key_are_shown_locked(hosted):
    locked = dict((s, l) for l, s in models.unavailable())
    assert locked["openai:gpt-6-luna"].startswith(models.LOCKED)
    assert models.to_spec(locked["openai:gpt-6-luna"]) == "openai:gpt-6-luna"
    with pytest.raises(APIError, match="Add your OpenAI key"):
        models.check("openai:gpt-6-luna")


def test_a_custom_server_is_kept_sealed_listed_and_labelled(hosted):
    keys.save_custom(1, {"url": "https://m.example.com/v1", "key": "secret-abcd", "headers": {"api-key": "h"}, "models": ["llama-x"]})
    assert "secret" not in db.query("SELECT sealed FROM llm_keys")[0]["sealed"]
    assert models.my_providers() == ["custom"]
    assert [s for _, s in models.choices()] == ["custom:llama-x"]
    assert models.label("custom:llama-x") == "Cloud · llama-x (Your server)"
    assert models.to_spec("Cloud · llama-x (Your server)") == "custom:llama-x"
    models.check("custom:llama-x")
    with pytest.raises(APIError, match="does not offer"):
        models.check("custom:other")


def test_a_custom_server_is_refused_when_it_points_inside(hosted):
    keys.save_custom(1, {"url": "https://10.0.0.5/v1", "key": "", "headers": {}, "models": ["m"]})
    with pytest.raises(APIError, match="private network"):
        models.Router(None).get("custom:m")


def test_a_custom_server_gets_its_headers_and_the_guard(hosted):
    hosted.setattr(netguard.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0))])
    keys.save_custom(1, {"url": "https://m.example.com/v1", "key": "k" * 10, "headers": {"api-key": "h"}, "models": ["m"]})
    llm = models.Router(None).get("custom:m")
    assert llm.client.default_headers["api-key"] == "h"
    assert type(llm.client._client._transport).__name__ == "_Guarded"


def test_the_problem_writer_defaults_to_the_interviewer_and_can_be_another_model(hosted):
    keys.save(1, "gemini", "gem-user-key-1234")
    assert models.writer_for("gemini:gemini-3.5-flash-lite") == "gemini:gemini-3.5-flash-lite"
    db.set_setting("model.writer", "gemini:gemini-3.8-flash")
    assert models.writer_for("gemini:gemini-3.5-flash-lite") == "gemini:gemini-3.8-flash"
    db.set_setting("model.writer", "openai:gpt-6-luna")  # no key for it: the interviewer's model is used
    assert models.writer_for("gemini:gemini-3.5-flash-lite") == "gemini:gemini-3.5-flash-lite"
