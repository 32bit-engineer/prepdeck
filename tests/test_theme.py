import re
from pathlib import Path

ASSETS = Path(__file__).parent.parent / "ui" / "assets"
CSS = (ASSETS / "tokens.css").read_text()


def tokens(block: str) -> set[str]:
    return set(re.findall(r"(--[a-z0-9-]+)\s*:", block))


def test_light_theme_sets_every_colour_the_dark_theme_sets():
    dark = CSS[CSS.index(":root, .dark, html[data-theme] {"):CSS.index("\n}\n", CSS.index(":root, .dark, html[data-theme] {"))]
    light = CSS[CSS.index("html[data-theme=light], html[data-theme=light] .dark {"):]
    light = light[:light.index("\n}\n")]
    # sizes, fonts and the focus colour don't change with the theme
    same = {"--sidebar", "--font", "--mono", "--primary-hover", "--input-border-color-focus", "--button-primary-text-color", "--button-primary-text-color-hover"} | {t for t in tokens(dark) if t.startswith(("--button-small", "--button-large", "--block-shadow", "--input-shadow", "--button-shadow"))}
    missing = {t for t in tokens(dark) - tokens(light) - same
               if re.search(rf"{t}:\s*(#|rgb)", dark)}  # only tokens given a literal colour must be redefined
    assert not missing, sorted(missing)


def test_colours_are_defined_in_the_tokens_only():
    css = (ASSETS / "style.css").read_text()
    # comments and data: addresses (icons) are not colours of the page, and a mask only uses its black for "show this"
    css = re.sub(r"/\*.*?\*/|url\(\"data:.*?\"\)|(?:-webkit-)?mask(?:-image)?:[^;}]*", "", css, flags=re.S)
    values = re.findall(r":([^;{}]*)[;}]", css)
    raw = [v.strip() for v in values if re.search(r"#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?)\((?!var\()|(?<![\w-])(?:white|black)(?![\w-])", v, re.I)]
    assert not raw, raw


def test_no_tab_row_moves_the_tab_you_click():
    """Gradio's default folds tabs it thinks do not fit into a menu, and swaps the clicked one back in next to the first."""
    calls = [line for file in Path("ui").glob("*.py") for line in file.read_text().splitlines() if "gr.Tabs(elem_id" in line]
    assert calls and all('overflow_behavior="wrap"' in line for line in calls)
