import pytest

from ui import history
from utils.maths import readable
from utils.ui import Chat, Prose


@pytest.mark.parametrize("text, shown", [
    (r"It is $O(N \cdot k)$, with $n \le 10^4$.", "It is `O(N * k)`, with `n <= 10^4`."),
    (r"So $$\mathcal{O}(n \log n)$$ and the $i$th item of $n$-long input", "So `O(n log n)` and the `i`th item of `n`-long input"),
    (r"$\frac{n}{2}$ or $\text{max\_len}$", "`(n)/(2)` or `max_len`"),
])
def test_formulas_are_readable(text, shown):
    assert readable(text) == shown


@pytest.mark.parametrize("text", [
    "It costs $5 and $10, or $5/$10.", "Set $HOME/$USER or ${a}-${b}.", "The quotes '$' and '$' or \"$\" and \"$\".", "`$x$` stays", "```sh\necho $A$\n```", "```\nstill written $x$",
    "one `open $x$", "^a$ or ^b$", "It is $O(n", "", None,
])
def test_money_code_and_unfinished_text_stay(text):
    assert readable(text) == text


def test_every_place_that_shows_model_text():
    raw = "It is $O(n^2)$."
    said = Chat().postprocess([[raw, None], [None, raw]]).model_dump()
    assert [m["content"][0]["text"] for m in said] == [raw, "It is `O(n^2)`."]  # what you typed is yours
    assert Prose().postprocess(raw) == "It is `O(n^2)`." and Prose().get_block_name() == "markdown"
    assert "<code>O(n^2)</code>" in history.md(raw)
