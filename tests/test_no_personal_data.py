"""The repository must stay free of secrets and of anything tied to one person's machines or network."""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = {
    "a private key": r"BEGIN (?:RSA |OPENSSH |EC |DSA )?PRIVATE KEY",
    "an API key": r"\b(?:sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16})\b",
    "a Tailscale name or address": r"tailscale(?!\.com)|\.ts\.net|\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b",
    "a private network address": r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b",
    "a path in someone's home folder": r"/(?:Users|home)/(?!runner/|app/|user/)[A-Za-z][\w.-]*/",
}


def tracked_files():
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [ROOT / f for f in out.splitlines() if not f.startswith("tests/") and (ROOT / f).is_file()]


@pytest.mark.parametrize("what,pattern", PATTERNS.items())
def test_nothing_personal_or_secret_is_committed(what, pattern):
    found = []
    for path in tracked_files():
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        found += [f"{path.relative_to(ROOT)}:{text.count(chr(10), 0, m.start()) + 1}" for m in re.finditer(pattern, text, re.I)]
    assert not found, f"{what} in tracked files: {found[:10]}"


def test_settings_and_data_stay_out_of_git():
    ignored = (ROOT / ".gitignore").read_text()
    for entry in (".env", "data/"):
        assert any(line.strip().rstrip("/") == entry.rstrip("/") for line in ignored.splitlines()), f"{entry} must be in .gitignore"
    tracked = [p.name for p in tracked_files()]
    assert ".env" not in tracked and not any(n.endswith((".db", ".sqlite", ".pem")) for n in tracked)
