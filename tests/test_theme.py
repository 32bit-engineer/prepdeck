import re
from pathlib import Path

CSS = (Path(__file__).parent.parent / "ui" / "assets" / "style.css").read_text()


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


def test_no_hard_coded_dark_surfaces_left_outside_the_palettes():
    body = CSS[CSS.index("\n}\n", CSS.index(":root, .dark, html[data-theme] {")):CSS.index("/* ---- light theme")]
    for dark_hex in ("#1e1e1e", "#5c5c5c", "#4f5158", "#34353b", "#25262b"):
        assert dark_hex not in body, dark_hex
