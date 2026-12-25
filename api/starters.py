"""The starter a model wrote, reduced to what the editor may show: the signatures, and the data types they need.

It is built up from the parts that are allowed, never cut down from the reply, so a model that solves the problem cannot get its solution through (#69)."""

import ast
import re
from typing import List, NamedTuple, Optional

BUILT_IN = {"TreeNode", "ListNode"}  # the runner has them
NOTE = {"coding": "your code here", "lld": "your design here"}
MASK = re.compile(r"//[^\n]*|/\*.*?(?:\*/|\Z)|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`", re.S)
TYPE = re.compile(r"\b(class|interface|struct|record|enum)\b\s*(\w*)")
PLAIN = re.compile(r"(?:\s*(?:this\s*(?:\.|->)\s*)?\w+\s*=\s*[\w.]+\s*;)*\s*")  # a constructor that only stores what it is given
CALLS = r"(?<![\w.>]){0}\s*\(|\b(?:this|self)\s*(?:\.|->)\s*{0}\b"  # map.get() is not a call of our own get()
MAKES = re.compile(r"(?:create|init|new)\w*\s*\(", re.I)


class Part(NamedTuple):
    head: str
    body: Optional[str]  # None for a declaration that ends in ;
    tail: str = ""  # after the closing brace: the name in C's `typedef struct {..} Name;`


def bare(code: str, lang: str, kind: str) -> str:
    """"" when there is no signature in it."""
    try:
        return (_python if lang == "python" else _braces)(code, lang, kind)
    except (ValueError, RecursionError):
        return ""


def _uncalled(methods: list, name, body) -> list:
    """Without the helpers: a method another one calls is part of a solution, not of the question."""
    kept = [m for m in methods if not any(o is not m and re.search(CALLS.format(re.escape(name(m))), body(o) or "") for o in methods)]
    return kept or methods[:1]


# ---------------------------------------------------------------- Python

def _python(code: str, lang: str, kind: str) -> str:
    lines = code.expandtabs(4).splitlines()
    while lines:
        try:
            tree = ast.parse("\n".join(lines))
            break
        except SyntaxError:  # cut off in the middle
            lines.pop()
    else:
        return ""
    classes = {c.name: c for c in tree.body if isinstance(c, ast.ClassDef)}
    methods = {n: [f for f in c.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))] for n, c in classes.items()}
    main = _main([(n, False, len(m), ast.unparse(classes[n])) for n, m in methods.items()], kind)
    if not main:
        return ""
    if kind == "lld":
        return f"class {main}:\n    # {NOTE[kind]}\n    pass\n"

    def head(f):
        for a in [*f.args.args, *f.args.kwonlyargs]:
            a.annotation = _quoted(a.annotation)
        plain = [d if isinstance(d, ast.Constant) else ast.Constant(None) for d in f.args.defaults]
        f.args.defaults, f.args.kw_defaults = plain, [d if d is None or isinstance(d, ast.Constant) else ast.Constant(None) for d in f.args.kw_defaults]
        back = _quoted(f.returns)
        return f"    def {f.name}({ast.unparse(f.args)})" + (f" -> {ast.unparse(back)}" if back else "") + ":\n"

    public = [f for f in methods[main] if f.name == "__init__" or not f.name.startswith("_")]
    wanted = public if main != "Solution" and public else _uncalled(public or methods[main], lambda f: f.name, lambda f: "\n".join(ast.unparse(x) for x in f.body))
    if not any(f.name != "__init__" for f in wanted):
        return ""
    heads = [head(f) for f in wanted]
    out = [f"class {main}:\n" + "\n".join(h + "        pass\n" for h in heads)]
    seen, text = {main, *BUILT_IN}, "".join(heads)
    while more := [n for n in classes if n not in seen and re.search(rf"\b{n}\b", text)]:
        for n in more:
            seen.add(n)
            keep = [s for s in classes[n].body if isinstance(s, ast.AnnAssign) and (s.value is None or isinstance(s.value, ast.Constant)) or isinstance(s, ast.FunctionDef) and s.name == "__init__" and all(map(_stores, s.body))]
            if not keep:
                keep = [ast.parse(head(f).replace("    def", "def", 1) + "    pass").body[0] for f in methods[n] if not f.name.startswith("_") or f.name == "__init__"]
            decorated = [d for d in classes[n].decorator_list if isinstance(d, ast.Name) and d.id == "dataclass"]
            made = ast.unparse(ast.ClassDef(name=n, bases=[], keywords=[], body=keep or [ast.Pass()], decorator_list=decorated, type_params=[])) + "\n"
            out.insert(0, made)
            text += made
    used = [ast.unparse(i) for i in tree.body if isinstance(i, (ast.Import, ast.ImportFrom)) and any(re.search(rf"\b{re.escape(a.asname or a.name)}\b", text) for a in i.names if a.name != "*")]
    return ("\n".join(used) + "\n\n" if used else "") + "\n".join(out)


def _quoted(node):
    """An annotation, unless there is something to run in it."""
    return None if node is None or any(isinstance(x, (ast.Call, ast.Lambda)) for x in ast.walk(node)) else node


def _stores(s) -> bool:
    if isinstance(s, ast.AnnAssign):
        targets = [s.target]
    elif isinstance(s, ast.Assign):
        targets = s.targets
    else:
        return isinstance(s, ast.Pass)
    return all(isinstance(t, ast.Attribute) for t in targets) and isinstance(s.value, (ast.Name, ast.Constant))


# ---------------------------------------------------------------- Java, JavaScript, C++ and C

def _parts(text: str) -> List[Part]:
    """What stands side by side in a file or a class body. A reply that was cut off ends where it ends."""
    out, start, i = [], 0, 0
    while i < len(text):
        if text[i] == ";":
            out.append(Part(text[start:i].strip(), None))
            start = i + 1
        elif text[i] == "{":
            head, depth, j = text[start:i].strip(), 1, i + 1
            while j < len(text) and depth:
                depth += {"{": 1, "}": -1}.get(text[j], 0)
                j += 1
            body, tail = text[i + 1:j - 1 if not depth else j], ""
            if TYPE.search(head.split("(")[0]) or "=" in head.split("(")[0]:  # C and C++ go on to a ; and so does a field with a value
                if end := re.match(r"[^;{}]*;", text[j:]):
                    tail, j = end[0][:-1].strip(), j + end.end()
            out.append(Part(head, body, tail))
            start, i = j, j
            continue
        i += 1
    return out


def _is_type(p: Part) -> bool:
    return p.body is not None and bool(TYPE.search(p.head.split("(")[0])) and not (")" in p.head and "record" not in p.head)


def _name(p: Part) -> str:
    return TYPE.search(p.head)[2] or re.sub(r"\W.*", "", p.tail)


def _signature(p: Part) -> Optional[str]:
    """`int[] twoSum(int[] nums, int target)`: no body, no initialisers, no default values."""
    head = re.sub(r"^(?:\s*(?:public|private|protected)\s*:)+|@\w+(?:\([^)]*\))?|#[^\n]*", "", p.head).strip()
    m = re.match(r"([^()=]*?[\w>*&\]\s]?)\b(\w+)\s*\(", head)
    if not m or re.search(r"\b(?:new|return|if|for|while|switch|else|using|operator)\b", m[1] + " " + m[2]):
        return None
    depth, i = 1, m.end()
    while i < len(head) and depth:
        depth += {"(": 1, ")": -1}.get(head[i], 0)
        i += 1
    args = head[m.end():i - 1]
    if depth or re.search(r"[^\w\s<>,\[\]*&:?=.\"'-]", args) or re.search(r"[^\w\s<>,\[\]*&:?.]|[.:]\s*$", m[1]):  # a call is no signature
        return None
    after = re.match(r"\s*(const\b|throws\s+[\w.,\s]+)?", head[i:])[1] or ""
    args = ", ".join(re.sub(r"\s*=.*", "", a, flags=re.S).strip() for a in args.split(","))
    return re.sub(r"\s+", " ", f"{m[1]}{m[2]}({args}) {after}").strip()


def _called(signature: str) -> str:
    return re.search(r"(\w+)\s*\(", signature)[1]


def _methods(parts: List[Part], lang: str, typ: str = "class") -> list:
    """[(signature, body)] of what can be called from outside."""
    out, hidden = [], lang == "cpp" and typ == "class"
    for p in parts:
        for word in re.findall(r"\b(public|private|protected)\s*:", p.head):
            hidden = word != "public"
        sig = None if _is_type(p) else _signature(p)
        if sig and (p.body is not None or lang in ("java", "cpp", "c")) and _called(sig) != "main":
            private = hidden or bool(re.search(r"\b(?:private|static)\b", sig) if lang == "c" else re.search(r"\bprivate\b", sig))
            out.append((private, re.sub(r"\b(?:private|protected|public|async|inline|final|synchronized)\s+", "", sig), p.body))
    seen = [(s, b) for private, s, b in out if not private] or [(s, b) for _, s, b in out[:1]]
    return list({s: (s, b) for s, b in seen}.values())


def _main(types: list, kind: str) -> str:
    """The class the question is about, of [(name, public, number of methods, its text)]: not one that another class is built on."""
    types = [t for t in types if t[0] and t[0] not in BUILT_IN]
    if kind == "coding" and any(t[0] == "Solution" for t in types):
        return "Solution"
    used = {t[0] for t in types for o in types if o is not t and re.search(rf"\b{t[0]}\b", o[3])}
    return max(types, key=lambda t: (t[1], t[0] not in used, t[2]))[0] if types else ""


def _data(p: Part, lang: str) -> str:
    """A type the signatures use: its fields, and a constructor that only fills them. Without fields its methods are what there is to use (NestedInteger)."""
    typ, name = TYPE.search(p.head)[1], _name(p)
    if typ == "record":
        args = re.search(r"\(([^()]*)\)", p.head)
        return f"record {name}({args[1].strip() if args else ''}) {{}}\n"
    if typ == "enum":
        names = ", ".join(re.findall(r"\w+", re.sub(r"\([^)]*\)|=\s*\w+", "", p.body.split(";")[0]))) if "{" not in p.body.split(";")[0] else ""
        return f"enum {name} {{ {names} }}" + (";" if lang in ("cpp", "c") else "") + "\n"
    lines, fields = [], 0
    for x in _parts(p.body):
        head = re.sub(r"\s+", " ", x.head).strip()
        if x.body is None and "(" not in head:
            field = re.sub(r"\s*=[^,]*", "", head)
            if field:
                lines.append(field + ";")
                fields += 1
        elif x.body is not None and re.match(rf"(?:(?:public|private)\s*:?\s*)?(?:explicit )?(?:{name}|constructor)\s*\(", head) and PLAIN.fullmatch(x.body) \
                and re.fullmatch(r"[^()]*\([^(){}]*\)\s*(?::(?:\s*\w+\s*\([\w.]*\)\s*,?)+)?", head):
            lines.append(f"{head} {{ {re.sub(chr(92) + 's+', ' ', x.body).strip()} }}".replace("{  }", "{}"))
    if not fields and lang != "c":
        access = "public " if lang == "java" and typ != "interface" else ""
        lines = [f"{access}{sig}" + (";" if body is None else " {}") for sig, body in _methods(_parts(p.body), lang, typ)]
        if lang == "java" and typ != "interface":
            lines = [line.replace(") {}", ") {\n    }") for line in lines]  # the shape runner.compilable_starter gives a return
    if lang == "cpp" and typ == "class":
        lines.insert(0, "public:")
    inside = "".join(f"    {line}\n" for line in lines)
    if lang == "c" and p.head.startswith("typedef"):
        tag = TYPE.search(p.head)[2]
        return f"typedef struct {tag + ' ' if tag else ''}{{\n{inside}}} {p.tail or name};\n"
    return f"{typ} {name} {{\n{inside}}}" + (";" if lang in ("cpp", "c") else "") + "\n"


def _braces(code: str, lang: str, kind: str) -> str:
    docs = " ".join(re.findall(r"@(?:param|returns?)\s*\{([^}]*)\}", code)) if lang == "javascript" else ""
    code = MASK.sub(" ", code)
    imports = re.findall(r"^\s*import\s+(?:static\s+)?[\w.]+;", code, re.M) if lang == "java" else []
    parts = _parts(re.sub(r"^\s*(?:#|import\b|package\b|using\b|export\s+(?:default\s+)?(?=\{))[^\n]*", "", code, flags=re.M))
    types = {_name(p): p for p in parts if _is_type(p)}
    note = f"    // {NOTE[kind]}\n"
    if kind == "lld" or lang != "c":
        inner = {n: _methods(_parts(p.body), lang, TYPE.search(p.head)[1]) for n, p in types.items() if TYPE.search(p.head)[1] != "enum"}
        main = _main([(n, bool(re.search(r"\bpublic\b", types[n].head)), len(m), types[n].body) for n, m in inner.items()], kind)
        if not main:
            return ""
        typ = TYPE.search(types[main].head)[1].replace("record", "class")
    if kind == "lld":
        if lang == "c":
            return f"typedef struct {{\n{note}}} {main};\n"
        return f"{'public ' if lang == 'java' and 'public' in types[main].head else ''}{typ} {main} {{\n{note}}}" + (";\n" if lang == "cpp" else "\n")
    methods = _methods(parts, lang) if lang == "c" else inner[main]
    if lang == "c" or main == "Solution":  # in a class of its own name every public method is part of the question, also when another one uses it
        design = [m for m in methods if lang == "c" and any(re.search(rf"\b{n}\b", m[0]) and MAKES.search(o[0]) and re.search(rf"\b{n}\b", o[0]) for n in types for o in methods)]
        methods = design or _uncalled(methods, lambda m: _called(m[0]), lambda m: m[1])
    if lang == "c":
        if not methods:
            return ""
        shown = "\n".join(f"{s} {{\n{note}}}\n" for s, _ in methods)
        made = {n for n in types for s, _ in methods if MAKES.search(s) and re.search(rf"\b{n}\b", s)}  # theirs to design, as on LeetCode
    else:
        if all(_called(s) in (main, "constructor") for s, _ in methods):
            return ""
        access = "public " if lang == "java" and typ != "interface" else ""
        body = "\n".join(f"    {access}{s} {{\n    {note}    }}\n" for s, _ in methods)
        shown = f"class {main} {{\n" + ("public:\n" if lang == "cpp" else "") + body + ("};\n" if lang == "cpp" else "}\n")
        made = set()
    seen, text, before = {*BUILT_IN, *([] if lang == "c" else [main])}, shown + docs, []
    while more := [n for n in types if n not in seen and re.search(rf"\b{n}\b", text)]:
        for n in more:
            seen.add(n)
            before.insert(0, f"typedef struct {{\n{note.replace('code', 'design')}}} {n};\n" if n in made else _data(types[n], lang))
            text += before[0]
    used = [i.strip() for i in imports if re.search(rf"\b{re.escape(i.strip()[:-1].split('.')[-1])}\b", text)]
    return "\n".join((["\n".join(used) + "\n"] if used else []) + ([shown, *before] if lang in ("java", "javascript") else [*before, shown]))
