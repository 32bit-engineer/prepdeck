"""Who the interviewer or teacher is in a session: a name that goes with the look it has on screen (ui/assets/voice-look.js).
The first look decides, and the name stays for the whole session, also when the look is changed. It introduces itself once, at the start."""

from typing import Dict, List

from api import db
from api.llm import SIM_MARK

NAMES = {"orb": "Lumi", "face": "Robin", "dial": "Toki", "dots": "Pip", "waves": "Kai", "particles": "Mica"}

# every attempt of the same session: the problems or rounds of one interview, or the attempt alone
SESSION = "(id = ? OR interview_id = (SELECT x.interview_id FROM attempts x WHERE x.id = ?))"


def name_of(attempt_id) -> str:
    rows = db.query(f"SELECT persona FROM attempts WHERE persona != '' AND {SESSION} ORDER BY id LIMIT 1", attempt_id, attempt_id) if attempt_id else []
    return rows[0]["persona"] if rows else ""


def choose(attempt_id, look, otherwise: str = "orb") -> str:
    """The name in this session: the one it has, or from now on the one of this look."""
    name = name_of(attempt_id)
    if not name:
        name = NAMES.get(look, NAMES[otherwise])
        db.execute("UPDATE attempts SET persona = ? WHERE id = ?", name, attempt_id)
    return name


def introduced(attempt_id) -> None:
    db.execute("UPDATE attempts SET introduced = 1 WHERE id = ?", attempt_id)


def is_new(attempt_id) -> bool:
    """Nobody has said their name in this session, and it is still at its first problem: later it would be in the middle."""
    return not db.query(f"SELECT 1 FROM attempts WHERE (introduced = 1 OR id < ?) AND {SESSION} LIMIT 1", attempt_id, attempt_id, attempt_id)


def told(history: List[Dict[str, str]], name: str) -> List[Dict[str, str]]:
    """The same conversation, with the name in the rules. Not for the limited assistant: it is somebody else."""
    if not name or not history or SIM_MARK in history[0]["content"]:
        return history
    note = f"\n\nYour name in this session is {name}. Say it when they ask for it, or when you are told to introduce yourself. Never introduce yourself at any other time."
    return [{**history[0], "content": history[0]["content"].replace(note, "") + note}, *history[1:]]
