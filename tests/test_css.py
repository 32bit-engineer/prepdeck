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
        assert not [s.strip() for s in selectors if re.search(r"(^|,)\s*(html|body)\b", s)], start[0]


def test_no_screen_size_shows_the_problem_during_an_introduction():
    """On a phone a stronger rule laid the workspace out below the introduction: the problem, before the clock."""
    css = re.sub(r"/\*.*?\*/", "", (Path(__file__).parents[1] / "ui/assets/style.css").read_text(), flags=re.S)
    rules = [(one.strip(), body) for names, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css) for one in re.split(r",(?![^(]*\))", names)]
    ids = lambda selector: re.sub(r":not\(#[^)]*\)", "#", selector).count("#")
    hides = next(ids(s) for s, _ in rules if s.startswith("body[data-intro] #interview_session"))
    shows = [(ids(s), s) for s, body in rules if re.fullmatch(r"(#ide)+(:not\(\.off\))?", s) and re.search(r"display: (?!none)[^;]*!important", body)]
    assert shows and hides > max(shows)[0], shows
