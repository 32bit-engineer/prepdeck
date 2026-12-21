import pytest

from api import bank, db, models
from resources import questions
from resources.data import topic_lists
from ui.coding import generate_problem, prepare_interview


@pytest.fixture
def no_key(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "w.db"))
    monkeypatch.setenv("SELF_HOST", "false")


def test_every_design_topic_has_a_written_question():
    for kind in ("lld", "system_design"):
        assert all(questions.statement(kind, topic) for topic in topic_lists[kind])


def test_random_never_lands_on_a_type_that_needs_a_model(no_key):
    for _ in range(25):
        ctx = prepare_interview(db.RANDOM, "Medium", db.RANDOM, None, False, 0, models.Router(None))
        assert ctx["type"] in ("coding", "lld", "system_design")


@pytest.mark.parametrize("kind", ["lld", "system_design"])
def test_design_question_opens_without_a_key(no_key, kind):
    ctx = prepare_interview(kind, "Medium", topic_lists[kind][0], None, True, 45, models.Router(None))
    assert ctx["mode"] == "practice" and ctx["minutes"] == 0
    shown = [text for text, _ in generate_problem(ctx, "", None, models.Router(None))]
    assert shown[-1] == db.get_problem(ctx["problem_id"])["statement"] and shown[-1].startswith("# ")


def test_coding_without_a_key_comes_from_the_problem_bank(no_key):
    if not bank.count():
        pytest.skip("the problem bank is not downloaded")
    ctx = prepare_interview("coding", "Easy", db.RANDOM, None, False, 0, models.Router(None))
    assert db.get_problem(ctx["problem_id"])["bank_slug"]
