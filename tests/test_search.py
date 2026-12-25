import json
from pathlib import Path

import pytest

from api import bank, search, vectors

CASES = json.loads((Path(__file__).with_name("search_cases.json")).read_text())
needs_bank = pytest.mark.skipif(not bank.count(), reason="the problem bank is not built here")


@pytest.fixture
def no_model(monkeypatch):
    for name in ("EMBED_URL", "EMBED_NAME", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_URL", "https://api.example.com/v1")


def test_words_drop_the_little_ones_and_plurals():
    assert search.words("The islands of a grid") == ["island", "grid"] and search.words("class") == ["class"]


@needs_bank
def test_words_alone_find_most_of_the_example_searches():
    hit = sum(slug in search.bm25(q, 3) for q, slug in CASES.items())
    assert hit / len(CASES) >= 0.65, f"{hit} of {len(CASES)}"  # measured 17 of 23 with words alone; lower means the ranking broke


@needs_bank
def test_without_a_model_the_words_find_it_and_nonsense_finds_nothing(no_model):
    hit = sum(slug in search.find(q, 7) for q, slug in CASES.items())
    assert hit / len(CASES) >= 0.8, f"{hit} of {len(CASES)}"  # measured 20 of 23
    for nothing in ("'", "\U0001f44d", "?!", "", "zzzzqq", "banana smoothie recipe", "what is the weather today", "my cat is hungry"):
        assert search.find(nothing) == [], nothing


@needs_bank
def test_a_topics_name_finds_its_problems(no_model):
    for name, tag in (("dynamic programming", "Dynamic Programming"), ("Sliding-Window", "Sliding Window"), ("graphs", "Graph")):
        found = bank.info(search.find(name, 7))
        assert len(found) == 7 and all(tag in bank._query("SELECT tags FROM bank WHERE slug = ?", s)[0]["tags"] for s in found), name


@needs_bank
def test_a_hyphen_is_a_space_in_a_title():
    assert "two-sum" in [r["slug"] for r in bank.search("two-sum", "All", "All", 0, 7)[0]]


@needs_bank
def test_a_model_that_is_down_does_not_break_or_slow_search(monkeypatch):
    monkeypatch.setenv("EMBED_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("EMBED_NAME", "x")
    monkeypatch.setattr(vectors, "_down_until", 0.0)
    assert "merge-intervals" in search.find("merge overlapping intervals", 7)


@needs_bank
def test_nonsense_is_not_believed_and_real_questions_are(monkeypatch):
    """With a pretend model whose closeness is the words they share: nonsense stays under the floor, a real question gets through."""
    import numpy as np
    monkeypatch.setenv("EMBED_URL", "http://nowhere")
    monkeypatch.setenv("EMBED_NAME", "fake-search")
    vocab = {}

    def fake(texts, wait=0):
        rows = []
        for t in texts:
            v = np.zeros(4096, dtype=np.float32)
            for w in search.words(t):
                v[hash(w) % 4096] += 1
            rows.append(v / max(np.linalg.norm(v), 1e-9))
        return np.array(rows)

    monkeypatch.setattr(vectors, "_call", fake)
    vectors._matrix.clear()
    search._floor.clear()
    vectors.store("problem", search._built()["blurbs"])
    assert search.find("zzzzqq", 3) == []
    assert "merge-intervals" in search.find("merge overlapping intervals", 3)


@needs_bank
def test_similar_problems_share_a_topic_and_the_idea(no_model):
    near = search.similar("two-sum", 5)
    assert len(near) == 5 and near[0] == "two-sum-ii-input-array-is-sorted" and "two-sum" not in near
    assert "minimum-genetic-mutation" in search.similar("word-ladder", 5) and "house-robber-ii" in search.similar("house-robber", 5)
    assert search.similar("no-such-problem") == []
