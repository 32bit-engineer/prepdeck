"""The names of the interviewer and the teacher: one for a session, said once, at its start (api/persona.py)."""
import json
import re
from pathlib import Path

import pytest

from api import db, intro, persona, voice
from api.llm import SIM_MARK
from tests.test_ade import Model
from tests.test_intro import STATEMENT, call, reopen, start, start_ade, talked
from ui import coding


@pytest.fixture(autouse=True)
def own_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(coding.models, "has_ai", lambda: True)


def hello(ctx, history, look="orb"):
    return call(ctx, history, [], "hello", look=look)[0]["text"]


def practise():
    pid = db.add_problem("coding", "Arrays", "Easy", STATEMENT, "class Solution {}", "m")
    return coding.begin_attempt(coding.prepare_interview("coding", "Easy", "Arrays", pid, False, 0, Model()), STATEMENT, Model())[:2]


def test_the_page_and_the_server_use_the_same_names():
    source = (Path(__file__).parent.parent / "ui/assets/voice-look.js").read_text()
    assert dict(re.findall(r'(\w+): "(\w+)"', re.search(r"const NAMES = \{(.*?)\}", source)[1])) == persona.NAMES


def test_the_teacher_says_their_name_once_and_keeps_it():
    ctx, history = practise()
    assert hello(ctx, history, "waves").startswith("Hi, I'm Kai. I'll help you")
    for look in ("waves", "face"):  # called again, also with another look
        assert hello(ctx, history, look).startswith("I'm back.") and persona.name_of(ctx["attempt_id"]) == "Kai"
    ctx, history, _ = reopen(ctx)
    assert "Kai" not in hello(ctx, history)


def test_nobody_introduces_themselves_in_the_middle_of_a_conversation():
    ctx, history = practise()
    history += [{"role": "user", "content": "A map?"}, {"role": "assistant", "content": "Why?"}]
    assert hello(ctx, history) == "I'm back. Let's pick up where we stopped."


def test_the_interviewer_of_the_introduction_is_the_one_afterwards():
    ctx, history = start(look="dial")
    assert "I'm Toki" in coding.first_lines(ctx)[0][1] and "I'm Toki" in history[0]["content"]
    assert "I'm Toki" in hello(ctx, history) and "Toki" not in hello(ctx, history)
    assert "I'm Toki" in reopen(ctx)[2][0][1]  # it stays on screen
    talked(ctx, history, "I build payments.")
    assert "I'm Toki" in intro.known(ctx["attempt_id"])
    ctx, history = coding.end_intro(ctx, STATEMENT)
    assert hello(ctx, history, "orb").startswith("The problem is on your screen now.")


@pytest.mark.parametrize("begin", [start, start_ade])
def test_one_who_was_skipped_says_their_name_at_the_first_problem(begin):
    ctx, _ = begin()
    persona.choose(ctx["attempt_id"], "face")
    ctx, history = coding.end_intro(ctx, STATEMENT)
    first = hello(ctx, history)
    assert first.startswith("Hi, I'm Robin") and first.count("Hi") == 1 and "Robin" not in hello(ctx, history)


def test_the_next_problem_has_the_same_interviewer_who_does_not_introduce_themselves():
    ctx, history = start(count="2", look="face")
    ctx, history = coding.end_intro(ctx, STATEMENT)  # skipped, and never spoken to: it is too late for that now
    ctx, history, *_ = coding.begin_attempt({**coding.prepare_next(ctx, history, "", "", "", Model()), "problem_id": db.add_problem("coding", "Arrays", "Easy", "## B", "", "m")}, "## B", Model())
    assert "Robin" not in hello(ctx, history, "orb") and persona.name_of(ctx["attempt_id"]) == "Robin"


def test_a_live_call_introduces_itself_until_it_was_heard(monkeypatch):
    asked = []
    monkeypatch.setattr(voice, "live_session", lambda history, work, mode, sdp, state, facts, name: asked.append((mode, name)) or {"sdp": "x"})
    ctx, history = practise()
    live = lambda *turns: call(ctx, history, [], "live", turns, sdp="o", look="face")
    live(), live()  # the first one failed before a word
    live(("assistant", "Hi, I'm Robin."))
    assert asked == [("practice", "Robin"), ("practice", "Robin"), ("practice_met", "")]
    assert history[0]["content"].count("Your name in this session is Robin") == 1


def test_a_live_greeting_has_the_name_and_a_later_one_does_not(monkeypatch):
    from api import relay
    told = []
    for name, value in {"pick": lambda half: ("gemini", "live"), "problem": lambda *a: "", "key_for": lambda *a: "k"}.items():
        monkeypatch.setattr(voice, name, value)
    monkeypatch.setattr(relay, "ticket", lambda provider, url, key, model, rules, said, greet: told.append(greet) or "t")
    for mode in ("intro", "interview", "ade", "practice"):
        voice.live_session([{"role": "system", "content": "s"}], "", mode, "", name="Lumi")
    assert all("Hi, I'm Lumi" in greet for greet in told)
    told.clear()
    for mode in ("intro_met", "interview_known", "ade_met", "ade_known", "practice_met"):
        voice.live_session([{"role": "system", "content": "s"}], "", mode, "")
    voice.live_session([{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}], "", "practice", "", name="Lumi")
    assert len(told) == 6 and not any("I'm " in greet or "@" in greet for greet in told)


def test_they_know_their_name_in_the_chat_and_the_limited_assistant_has_none(monkeypatch):
    ctx, history = start(look="dots")
    ctx, history = coding.end_intro(ctx, STATEMENT)
    for _ in coding.send_and_record("", "", history, [["What is your name?", None]], ctx, router=Model()):
        pass
    assert "Your name in this session is Pip." in history[0]["content"]
    limited = [{"role": "system", "content": SIM_MARK}]
    assert persona.told(limited, "Pip") == limited
    assert "Pip" not in hello(ctx, limited)
