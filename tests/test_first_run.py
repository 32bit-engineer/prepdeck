import importlib.util
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_first_run_creates_env_from_the_example_and_keeps_an_existing_one(tmp_path, monkeypatch):
    (tmp_path / "utils").mkdir()
    shutil.copy(ROOT / "utils" / "config.py", tmp_path / "utils" / "config.py")
    (tmp_path / ".env.example").write_text("LLM_NAME=from-example\n")
    spec = importlib.util.spec_from_file_location("config_copy", tmp_path / "utils" / "config.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.chdir(tmp_path)

    module.Config()
    assert (tmp_path / ".env").read_text() == "LLM_NAME=from-example\n"

    (tmp_path / ".env").write_text("LLM_NAME=mine\n")
    module.Config()
    assert (tmp_path / ".env").read_text() == "LLM_NAME=mine\n"


def test_nothing_the_app_creates_at_runtime_is_tracked():
    ignored = (ROOT / ".gitignore").read_text().split()
    for entry in ("data/", "logs/", "sessions/", "resume/", ".env", ".pid", "__pycache__/", "*.db"):
        assert entry in ignored, entry
    docker = (ROOT / ".dockerignore").read_text().split()
    assert "data" in docker and ".env" in docker
