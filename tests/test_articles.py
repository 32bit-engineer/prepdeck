import json
import zipfile
from types import SimpleNamespace

import pytest

from api import articles, db
from ui import problem_tabs

ARTICLE = """## Prerequisites

- Arrays

## 1. Brute Force

### Intuition

Try every pair, so $O(n ^ 2)$ and `$x$` stays.

::tabs-start

```python
slow
```

```ruby
no
```

::tabs-end

### Time & Space Complexity

- Time complexity: $O(n ^ 2)$
- Space complexity: $O(1)$

---

## 2. Sorting

### Intuition

Sort <br> first.

::tabs-start

```python
sorted
```

::tabs-end

### Time & Space Complexity

- Time complexity: $O(n \\log n)$
- Space complexity: $O(1)$

## 3. Hash Map

::tabs-start

```python
best
```

::tabs-end

### Time & Space Complexity

- Time complexity: $O(n)$
- Space complexity: $O(n)$

## Common Pitfalls

Not an approach.
"""


@pytest.fixture
def store(tmp_path, monkeypatch):
    found = articles.parse(ARTICLE)
    runs = {"python": articles.label(found, [{"at": i, "slow": i == 0} for i in range(3)])}
    path = tmp_path / "articles.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("two-sum.json", json.dumps({"approaches": found, "runs": runs}))
    monkeypatch.setattr(articles, "STORE", path)


def test_an_article_is_read_into_its_approaches():
    found = articles.parse(ARTICLE)
    assert [a["title"] for a in found] == ["Brute Force", "Sorting", "Hash Map"]
    assert found[0]["code"] == {"python": "slow"}  # only the languages of the editor
    assert "`O(n ^ 2)` and `$x$` stays" in found[0]["text"] and "**Intuition**" in found[0]["text"] and "<br" not in found[1]["text"]
    assert "`O(n log n)`" in found[1]["cost"] and "---" not in found[0]["cost"]


def test_approaches_go_from_brute_force_to_optimal(store):
    out = articles.body("two-sum", "python")
    heads = [line for line in out.splitlines() if line.startswith("### ")]
    assert heads == ["### Brute Force", "### Better: Sorting", "### Optimal: Hash Map"]
    assert out.index("Too slow for the largest tests") < out.index("Passes all tests") and "MIT licence" in out
    assert not articles.body("two-sum", "java") and not articles.body("3sum", "python") and not articles.body("", "python")


@pytest.mark.parametrize("times, best", [(["2^n", "log n", "n"], 1), (["n^2", "n", "n"], 2), (["n", "k"], 1), (["n", "odd!"], 1)])
def test_optimal_is_the_last_unless_an_earlier_one_is_plainly_faster(times, best):
    approaches = [{"title": "x", "cost": f"- Time complexity: `O({t})`\n- Space complexity: `O(1)`"} for t in times]
    out = articles.label(approaches, [{"at": i, "slow": False} for i in range(len(times))])
    assert out[-1] == {"at": best, "slow": False, "label": "Optimal"} and sum(r["label"] == "Optimal" for r in out) == 1


def test_a_slow_approach_is_never_optimal():
    approaches = [{"title": "x", "cost": "- Time complexity: `O(n)`"}] * 2
    assert articles.label(approaches, [{"at": 0, "slow": False}, {"at": 1, "slow": True}])[-1]["at"] == 0


def test_a_ready_solution_needs_no_model_and_stays_hidden_in_an_interview(store):
    pid = db.add_problem("coding", "Arrays", "Easy", "## Sum", "", "m")
    db.execute("UPDATE problems SET bank_slug = 'two-sum' WHERE id = ?", pid)
    router = SimpleNamespace(get=lambda spec: pytest.fail("the model was asked"))
    ctx = {"problem_id": pid, "mode": "practice", "model": "m"}
    shown = list(problem_tabs.solutions(ctx, "python", router))
    assert len(shown) == 1 and "Optimal: Hash Map" in shown[0]
    assert "hidden during an interview" in "".join(problem_tabs.solutions({**ctx, "mode": "interview"}, "python", router))


def test_the_shipped_store_can_be_read():
    with zipfile.ZipFile(articles.STORE) as z:
        names = z.namelist()
    for name in names[::50]:
        slug = name.removesuffix(".json")
        shown = [articles.body(slug, lang) for lang in articles.LANGS]
        assert any(shown) and all("Passes all tests" in s and "MIT licence" in s for s in shown if s), slug
