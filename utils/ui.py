import html
import re
import textwrap

import gradio as gr

from utils.maths import readable


def box(on=False) -> dict:
    """Show or hide a Column or Group. Gradio 6 ignores visible="hidden" on a Column, and visible=False takes its contents out of the page."""
    return gr.update(elem_classes=[] if on else ["off"])


def visible_if(on):
    """The value for visible=. Hidden parts stay in the page (Gradio 6 removes them for False): the scripts in ui/assets read and fill them."""
    return True if on else "hidden"


def empty(title: str, text: str, action: str = "") -> str:
    """The one block for a page with nothing to show. `action` is the HTML of its one button."""
    return f'<div class="empty"><b aria-hidden="true"><i></i><i></i><i></i></b><h3>{html.escape(title)}</h3><p>{html.escape(text)}</p>{action}</div>'


def five(score: float) -> str:
    """The grade meter: five bars, filled as far as a score out of 5 goes."""
    return '<span class="five" aria-hidden="true">' + "".join(f'<i style="--f:{max(0, min(1, score - n)):.0%}"></i>' for n in range(5)) + "</span>"


# What a page holds until its first answer arrives. It shows after a moment (style.css), so it is only seen when that answer never comes.
FAILED = '<div class="failed">' + empty("That did not load", "Your work is safe.", '<button type="button" class="primary" data-retry>Try again</button>') + "</div>"


class Chat(gr.Chatbot):
    """A chatbot whose value in Python is [[candidate text or None, interviewer text or None], ...]; Gradio 6 itself only speaks a list of messages."""

    def get_block_name(self) -> str:
        return "chatbot"  # drawn by the stock component

    def preprocess(self, payload):
        said = [(m["role"], "".join(c.get("text", "") for c in m["content"])) for m in super().preprocess(payload)]
        return [[text, None] if role == "user" else [None, text] for role, text in said]

    def postprocess(self, value):
        sides = [(role, text) for pair in value or [] for role, text in zip(("user", "assistant"), pair) if text is not None]
        return super().postprocess([{"role": role, "content": readable(text) if role == "assistant" else text} for role, text in sides])


class Prose(gr.Markdown):
    """Markdown a model may have written: its formulas are shown as plain text."""

    def get_block_name(self) -> str:
        return "markdown"

    def postprocess(self, value):
        return super().postprocess(readable(value))


def add_interviewer_message(message):
    def f(chat, skip=False):
        if not skip:
            chat.append((None, message))
        return chat

    return f


def add_candidate_message(message, chat):
    if message and len(message) > 0:
        chat.append((message, None))
    return chat


_CODE_LINE = [
    re.compile(p)
    for p in (
        r"[{};]\s*$",  # a block opens or closes, or a statement ends
        r"^\s*[})\]]",  # a closing bracket starts the line
        r"^\s*(public|private|protected)\s*:\s*$",  # a C++ access label
        r"^\s*(def|class|if|elif|else|for|while|try|except|finally|with|switch|case)\b.*:\s*$",  # python block header
        r"^\s*(#include|import\s|from\s+\S+\s+import\s|using\s+namespace|public\s|private\s|protected\s|static\s|function\s|(const|let|var)\s+\w+\s*=)",
        r"^\s*[\w.\[\]]+\s*[-+*/%|&]?=[^=]\s*\S",  # an assignment: seen[x] = i
        r"^\s*return\b.*[;)\]}]\s*$",
        r"^(\s{2,}|\t).*[()\[\]{}=<>;]",  # indented and punctuated like code
    )
]


def _is_code_line(line: str) -> bool:
    return any(p.search(line) for p in _CODE_LINE)


def fence_code(text: str) -> str:
    """Wrap code pasted into the chat in a fenced block so it renders as code, with scrolling, instead of one run-on paragraph.

    Prose around the code is kept as it is. Text that already has a fence, a single line, or no run of two code-looking lines is returned unchanged.
    shortcut: no language hint, so the block is not syntax-highlighted; add one if a guess ever becomes worth it.
    """
    if "```" in text or "\n" not in text.strip():
        return text
    lines = text.split("\n")
    code = [_is_code_line(l) for l in lines]
    # a blank or indented line between two code lines belongs to the same block
    for i in range(1, len(lines) - 1):
        if not code[i] and code[i - 1] and (not lines[i].strip() or lines[i].startswith((" ", "\t"))):
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and code[j]:
                code[i] = True
    out, i = [], 0
    while i < len(lines):
        if not code[i]:
            out.append(lines[i])
            i += 1
            continue
        j = i
        while j < len(lines) and code[j]:
            j += 1
        run = lines[i:j]
        if sum(1 for l in run if l.strip()) < 2:
            out.extend(run)
        else:
            if out and out[-1].strip():
                out.append("")
            out += ["```", *textwrap.dedent("\n".join(run)).rstrip().split("\n"), "```"]
            if j < len(lines) and lines[j].strip():
                out.append("")
        i = j
    return "\n".join(out)


def tip(id_: str, about: str, body: str) -> str:
    """More about a control, shown while it is pointed at, focused with the keyboard or tapped (layout.js). about: the selector of what to point at."""
    return f'<div class="tip" id="{id_}" role="tooltip" popover="manual" data-for="{about}">{body}</div>'
