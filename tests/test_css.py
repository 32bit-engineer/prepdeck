import re
from pathlib import Path


def test_screen_size_rules_do_not_repeat_gradios_own_prefix():
    """Gradio adds `.gradio-container … .contain` inside @media, so a second one there never matches."""
    css = re.sub(r"/\*.*?\*/", "", (Path(__file__).parents[1] / "ui/assets/style.css").read_text(), flags=re.S)
    for start in re.finditer(r"@media[^{]*\{", css):
        depth, end = 1, start.end()
        while depth:
            depth, end = depth + {"{": 1, "}": -1}.get(css[end], 0), end + 1
        selectors = re.findall(r"([^{}]+)\{", css[start.end():end - 1])
        assert not [s.strip() for s in selectors if ".gradio-container" in s], start[0]
