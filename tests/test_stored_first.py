import pytest

from ui import coding


def test_stored_problem_is_none_for_types_only_a_model_can_write():
    assert coding.stored_problem("resume", "Easy", "x") is None
    assert coding.stored_problem("sql", "Easy", "x") is None


def test_lld_picks_the_written_question_and_unknown_topics_ask_for_ai(monkeypatch):
    monkeypatch.setattr(coding.design, "open_problem", lambda kind, topic, difficulty: 7)
    assert coding.stored_problem("lld", "Easy", "Parking Lot") == 7

    def none(*a):
        raise ValueError
    monkeypatch.setattr(coding.design, "open_problem", none)
    with pytest.raises(Exception, match="Surprise me"):
        coding.stored_problem("lld", "Easy", "No such topic")


def test_coding_prefers_unseen_bank_problems_and_asks_for_ai_when_none_fit(monkeypatch):
    calls = []
    monkeypatch.setattr(coding.bank, "for_pattern", lambda name, d, skip, n: calls.append(skip) or [{"slug": "two-sum"}] if skip else [])
    monkeypatch.setattr(coding.bank, "open_problem", lambda slug, topic: 42)
    monkeypatch.setattr(coding.db, "query", lambda sql, *a: [{"bank_slug": "x"}])
    assert coding.stored_problem("coding", "Easy", "Sliding Window") == 42
    monkeypatch.setattr(coding.bank, "for_pattern", lambda *a: [])
    with pytest.raises(Exception, match="Surprise me"):
        coding.stored_problem("coding", "Easy", "Made up")


def test_any_slug_skips_what_was_had(monkeypatch):
    monkeypatch.setattr(coding.bank, "_query", lambda sql, difficulty, limit: [{"slug": s} for s in "abc"][:limit])
    assert coding.bank.any_slug("Hard") == "a" and coding.bank.any_slug("Hard", {"a", "b"}) == "c" and coding.bank.any_slug("Hard", {"a", "b", "c"}) == ""


def test_a_topic_nobody_named_gives_way_when_the_bank_has_nothing_for_it(monkeypatch):
    monkeypatch.setattr(coding.bank, "for_pattern", lambda *a: [])
    monkeypatch.setattr(coding.bank, "any_slug", lambda difficulty, skip=(): "two-sum")
    monkeypatch.setattr(coding.bank, "open_problem", lambda slug, topic="": slug)
    monkeypatch.setattr(coding.db, "query", lambda sql, *a: [])
    assert coding.stored_problem("coding", "Easy", "Shortest Paths", named=False) == "two-sum"
    with pytest.raises(Exception, match="Surprise me"):
        coding.stored_problem("coding", "Easy", "Shortest Paths")
