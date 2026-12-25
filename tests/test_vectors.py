import numpy as np
import pytest

from api import db, vectors

WORDS = ["window", "pointer", "tree", "graph", "heap", "cache"]


def fake(texts):
    """A pretend embedding model: one axis per word, so 'about the same words' is 'close'."""
    rows = np.array([[t.lower().count(w) for w in WORDS] for t in texts], dtype=np.float32) + 0.01
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setenv("EMBED_URL", "http://nowhere")
    monkeypatch.setenv("EMBED_NAME", "fake-1")
    calls = []
    monkeypatch.setattr(vectors, "_call", lambda texts, wait=0: calls.append(len(texts)) or fake(texts))
    vectors._matrix.clear()
    return calls


def test_search_finds_the_closest_meaning_first(model):
    vectors.store("problem", {"a": "sliding window maximum window", "b": "binary tree tree traversal", "c": "lru cache cache"})
    assert vectors.search("problem", "a window over an array", 3)[0][0] == "a"
    assert vectors.search("problem", "tree", 1)[0][0] == "b"
    assert [r for r, _ in vectors.search("problem", "cache", 3, only={"a", "b"})][0] in ("a", "b")


def test_only_new_or_changed_texts_are_embedded_again(model):
    assert vectors.store("problem", {"a": "heap heap", "b": "graph"}) == 2
    assert vectors.store("problem", {"a": "heap heap", "b": "graph"}) == 0
    assert vectors.store("problem", {"a": "heap heap", "b": "graph graph"}) == 1
    assert model == [2, 1]


def test_another_model_gets_its_own_vectors(model, monkeypatch):
    vectors.store("problem", {"a": "heap"})
    monkeypatch.setenv("EMBED_NAME", "fake-2")
    assert vectors.search("problem", "heap") is None  # nothing stored for fake-2 yet: the caller falls back to words
    assert vectors.store("problem", {"a": "heap"}) == 1


def test_no_model_means_none_and_never_an_error(monkeypatch):
    for name in ("EMBED_URL", "EMBED_NAME", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_URL", "https://api.example.com/v1")
    assert vectors.setup() is None and vectors.embed(["x"]) is None and vectors.store("p", {"a": "x"}) == 0 and vectors.search("p", "x") is None


def test_a_model_that_is_down_is_skipped_for_a_while(monkeypatch):
    monkeypatch.setenv("EMBED_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("EMBED_NAME", "x")
    monkeypatch.setattr(vectors, "_down_until", 0.0)
    assert vectors.embed(["a"]) is None
    assert vectors._down_until > 0  # the next call returns at once instead of waiting again


def test_a_shared_site_never_uses_the_servers_own_keys(monkeypatch):
    monkeypatch.setenv("SELF_HOST", "false")
    monkeypatch.delenv("EMBED_URL", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-server")
    monkeypatch.setenv("LLM_URL", "http://localhost:11434/v1")
    assert vectors.setup() is None
    monkeypatch.setenv("EMBED_URL", "https://embed.example/v1")
    monkeypatch.setenv("EMBED_NAME", "m")
    assert vectors.setup()[2] == "m"  # the operator chose it on purpose


def test_like_gives_the_neighbours_of_a_stored_ref(model):
    vectors.store("problem", {"a": "heap heap", "b": "heap graph", "c": "tree tree"})
    assert vectors.like("problem", "a", 2)[0][0] == "b"
    assert vectors.like("problem", "missing") is None
