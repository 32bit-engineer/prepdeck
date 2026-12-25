import contextvars

import pytest
from cryptography.fernet import Fernet

from api import db, keys, models, users
from utils.errors import APIError


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "k.db"))
    monkeypatch.setenv("SELF_HOST", "false")
    monkeypatch.setenv("KEY_ENCRYPTION_KEYS", Fernet.generate_key().decode())
    monkeypatch.setenv("OPENAI_API_KEY", "sk-server-key-never-used")
    monkeypatch.setenv("SKIP_LLM_TEST", "1")
    token = users.current.set(1)
    yield monkeypatch
    users.current.reset(token)


def test_stored_encrypted_and_bound_to_its_owner(hosted):
    keys.save(1, "openai", "sk-user-secret-abcd")
    row = db.query("SELECT * FROM llm_keys")[0]
    assert "secret" not in row["sealed"] and row["tail"] == "abcd"
    assert keys.get(1, "openai") == "sk-user-secret-abcd" and keys.get(2, "openai") == ""
    db.execute("UPDATE llm_keys SET user_id = 2")
    assert keys.get(2, "openai") == ""  # a copied row opens for nobody


def test_rotation(hosted):
    old = __import__("os").environ["KEY_ENCRYPTION_KEYS"]
    keys.save(1, "openai", "sk-user-secret-abcd")
    new = Fernet.generate_key().decode()
    hosted.setenv("KEY_ENCRYPTION_KEYS", f"{new},{old}")
    assert keys.rekey() == (1, 0)
    hosted.setenv("KEY_ENCRYPTION_KEYS", new)
    assert keys.get(1, "openai") == "sk-user-secret-abcd"
    hosted.setenv("KEY_ENCRYPTION_KEYS", old)
    assert keys.get(1, "openai") == "" and keys.rekey() == (0, 1) and keys.saved(1)[0]["ok"] is False


def test_no_fallback_to_the_server_key(hosted):
    router = models.Router(None)
    assert not models.has_ai() and models.choices() == []
    for spec in ("openai:gpt-6-luna", "env:default", "ollama:x"):
        with pytest.raises(APIError):
            router.get(spec)
    assert router.maybe("env:default").init_bot("p")  # prompts still work without a model
    keys.save(1, "openai", "sk-user-secret-abcd")
    assert router.get("env:default").client.api_key == "sk-user-secret-abcd"
    assert models.assigned("coding").startswith("openai:")
    token = users.current.set(2)
    with pytest.raises(APIError):
        router.get("openai:gpt-6-luna")
    users.current.reset(token)


def test_no_encryption_key_means_nothing_is_stored(hosted):
    hosted.delenv("KEY_ENCRYPTION_KEYS")
    with pytest.raises(APIError):
        keys.save(1, "openai", "sk-user-secret-abcd")


def test_on_a_shared_site_the_owners_resume_and_the_sessions_folder_are_not_used(tmp_path, monkeypatch):
    from api import llm

    mine, theirs = tmp_path / "owner.md", tmp_path / "upload.md"
    mine.write_text("owner's resume")
    theirs.write_text("their resume")
    monkeypatch.setenv("RESUME_PATH", str(mine))
    monkeypatch.setenv("SELF_HOST", "false")
    assert llm.load_resume_text() == "" and llm.load_resume_text(str(theirs)) == "their resume"
    manager = llm.LLMManager.__new__(llm.LLMManager)
    manager.sessions_dir = str(tmp_path / "sessions")
    manager._save_session("p", [], "coding", "f")
    assert not (tmp_path / "sessions").exists()
    monkeypatch.setenv("SELF_HOST", "true")
    assert llm.load_resume_text() == "owner's resume"


def test_a_resume_that_cannot_be_read_says_why(tmp_path):
    from pypdf import PdfWriter
    from api import llm

    def pdf(name, password=""):
        writer = PdfWriter()
        writer.add_blank_page(100, 100)
        if password:
            writer.encrypt(password)
        writer.write(tmp_path / name)

    pdf("scan.pdf")
    pdf("locked.pdf", "secret")
    (tmp_path / "damaged.pdf").write_bytes(b"%PDF-1.4 cut off")
    (tmp_path / "empty.txt").write_text(" ")
    for name, why in (("scan.pdf", "no text"), ("locked.pdf", "password"), ("damaged.pdf", "damaged"), ("empty.txt", "no text")):
        with pytest.raises(APIError, match=why):
            llm.load_resume_text(str(tmp_path / name))


def test_removing_a_key_leaves_the_one_that_replaced_it(hosted):
    shown = keys.save(1, "openai", "sk-user-secret-abcd")
    now = keys.save(1, "openai", "sk-user-secret-efgh")
    assert not keys.remove(1, "openai", shown) and keys.get(1, "openai") == "sk-user-secret-efgh"
    assert keys.saved(1)[0]["added"] == now and keys.remove(1, "openai", now) and not keys.saved(1)
