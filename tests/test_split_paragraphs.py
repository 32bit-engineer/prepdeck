from ui.coding import split_paragraphs


def test_blank_lines_split_prose():
    assert split_paragraphs("a\n\nb") == ["a", "b"]


def test_fenced_block_stays_whole():
    code = "```java\nclass A {\n\n  int x;\n\n}\n```"
    assert split_paragraphs(f"look\n\n{code}\n\nwhy?") == ["look", code, "why?"]


def test_unclosed_fence_while_streaming():
    assert split_paragraphs("```py\na = 1\n\nb = 2") == ["```py\na = 1\n\nb = 2"]
