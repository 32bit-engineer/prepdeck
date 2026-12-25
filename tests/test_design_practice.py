import pytest

from api import db, design, llm
from resources import questions
from ui import problems


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))


def test_every_design_topic_opens_as_a_problem_once():
    for kind in design.KINDS:
        assert questions.topics(kind)
    a = design.open_problem("lld", "Parking Lot")
    assert design.open_problem("lld", "Parking Lot") == a
    assert db.get_problem(a)["type"] == "lld" and db.get_problem(a)["difficulty"] == "Medium"
    assert design.open_problem("lld", "Parking Lot", "Hard") == a and db.get_problem(a)["difficulty"] == "Hard"
    assert design.open_problem("lld", "Parking Lot") == a and db.get_problem(a)["difficulty"] == "Hard"  # nothing was asked for: it stays
    with pytest.raises(ValueError):
        design.open_problem("lld", "No Such Topic")


def test_only_a_review_of_four_or_better_counts_as_done():
    assert design.split_score("Fine.\n\nSCORE: 4/5") == ("Fine.", 4)
    assert design.split_score("No score here") == ("No score here", None)
    assert design.record("system_design", "Web Crawler", 3) is False and design.done() == set()
    assert design.record("system_design", "Web Crawler", 4) is True
    assert design.record("system_design", "Web Crawler", 5) is False  # already done
    assert design.done() == {"system_design:Web Crawler"}
    assert "Web Crawler" in problems.design_html() and "1 of" in problems.design_html()


def test_teaching_rules_switch_on_and_off_without_touching_the_rest():
    history = [{"role": "system", "content": "base" + llm.PRACTICE_NOTE + "\n\n[LANGUAGE] python"}, {"role": "user", "content": "hi"}]
    on = llm.with_teaching(history, True)
    assert on[0]["content"].startswith("base") and llm.TEACH_NOTE in on[0]["content"] and "[LANGUAGE] python" in on[0]["content"]
    assert llm.with_teaching(llm.with_teaching(on, True), True)[0]["content"].count(llm.TEACH_START) == 1
    assert llm.with_teaching(on, False)[0]["content"] == history[0]["content"]
    assert llm.reminder_for(on[0]["content"]) == llm.TEACH_REMINDER and llm.reminder_for(history[0]["content"]) == llm.PRACTICE_REMINDER
