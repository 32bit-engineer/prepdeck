import re
import textwrap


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
