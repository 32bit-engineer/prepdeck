import json
from pathlib import Path

import pytest

from api import bank, search, vectors

CASES = json.loads((Path(__file__).with_name("search_cases.json")).read_text())
needs_bank = pytest.mark.skipif(not bank.count(), reason="the problem bank is not built here")


def test_words_drop_the_little_ones_and_plurals():
    assert search.words("The islands of a grid") == ["island", "grid"] and search.words("class") == ["class"]


@needs_bank
def test_words_alone_find_most_of_the_example_searches():
    hit = sum(slug in search.bm25(q, 3) for q, slug in CASES.items())
    assert hit / len(CASES) >= 0.65, f"{hit} of {len(CASES)}"  # measured 17 of 23 with words alone; lower means the ranking broke


@needs_bank
def test_find_gives_nothing_without_a_model_so_search_stays_as_it_was(monkeypatch):
    for name in ("EMBED_URL", "EMBED_NAME", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_URL", "https://api.example.com/v1")
    assert search.find("merge overlapping intervals", 3) == []


@needs_bank
def test_a_model_that_is_down_does_not_break_or_slow_search(monkeypatch):
    monkeypatch.setenv("EMBED_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("EMBED_NAME", "x")
    monkeypatch.setattr(vectors, "_down_until", 0.0)
    assert search.find("merge overlapping intervals", 3) == []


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
def test_similar_without_a_model_still_gives_neighbours(monkeypatch):
    monkeypatch.delenv("EMBED_URL", raising=False)
    monkeypatch.setenv("LLM_URL", "https://api.example.com/v1")
    near = search.similar("two-sum", 5)
    assert near and "two-sum" not in near
