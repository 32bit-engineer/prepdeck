"""LaTeX in model-written and imported text, as plain text: the page has no maths renderer."""
import re

SIGNS = {"cdot": "*", "times": "*", "log": "log", "le": "<=", "leq": "<=", "ge": ">=", "geq": ">=", "neq": "!=", "ne": "!=", "lfloor": "floor(", "rfloor": ")", "lceil": "ceil(", "rceil": ")",
         "oplus": "XOR", "dots": "...", "ldots": "...", "cdots": "...", "approx": "~", "bmod": "mod", "equiv": "=", "in": "in", "infty": "infinity", "pm": "+/-", "left": "", "right": "",
         "to": "->", "rightarrow": "->", "quad": " "}
# Stricter than an article needs: "$5 and $10", "$HOME/$USER" or '$' in a chat are not formulas.
FORMULA = re.compile(r"\$\$(.+?)\$\$|(?<![\\$\w])\$(?![\s$'\"`,.;:)])([^$\n]*?[^\s$\\])\$(?![\w${])|(?<![\\$\w])\$(\w)\$(?=(?:st|nd|rd|th)\b)", re.S)


def plain(m) -> str:
    """The match of a formula, $O(n \\log n)$, as `O(n log n)`: as code its * and _ stay as they are."""
    t = next(g for g in m.groups() if g is not None).strip()
    for _ in range(3):
        t = re.sub(r"\\d?frac\{([^{}]*)\}\{([^{}]*)\}", r"(\1)/(\2)", t)
        t = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", t)
        t = re.sub(r"\\(?:text|mathbin|mathrm|mathcal|mathbf|operatorname|vec)\{([^{}]*)\}", r"\1", t)
    t = re.sub(r"\\binom\{([^{}]*)\}\{([^{}]*)\}", r"C(\1, \2)", t)
    t = re.sub(r"\\pmod\{([^{}]*)\}", r"(mod \1)", t)
    t = re.sub(r"\\([a-zA-Z]+)", lambda s: SIGNS.get(s[1], s[1]), t)
    t = re.sub(r"\\([,;! ])", " ", t).replace("\\", "")
    t = re.sub(r"\{([^{}]*)\}", lambda s: s[1] if len(s[1]) < 2 else f"({s[1]})", t)
    return "`" + " ".join(t.split()) + "`"


def readable(text: str) -> str:
    """Markdown without LaTeX. Fenced and inline code, also while it is still being written, is left alone."""
    if not text or "$" not in text:
        return text
    return "".join(part if part.startswith("`") else FORMULA.sub(plain, part) for part in re.split(r"(```.*?(?:```|\Z)|`[^`\n]*(?:`|\Z))", text, flags=re.S))
