"""The languages the code editor can use, and what is language specific: starter code, test-case syntax and the AI prompts.

Java is the original and the default. The problem bank stores one Java starter per problem; the others are derived from its signature."""

import re
from typing import Dict, List, Optional, Tuple

LANGS: Dict[str, Dict[str, str]] = {
    "java": {"label": "Java", "monaco": "java", "ext": "java", "comment": "//"},
    "python": {"label": "Python", "monaco": "python", "ext": "py", "comment": "#"},
    "javascript": {"label": "JavaScript", "monaco": "javascript", "ext": "js", "comment": "//"},
    "cpp": {"label": "C++", "monaco": "cpp", "ext": "cpp", "comment": "//"},
    "c": {"label": "C", "monaco": "c", "ext": "c", "comment": "//"},
}
CHOICES: List[Tuple[str, str]] = [(v["label"], k) for k, v in LANGS.items()]
DEFAULT = "java"


def norm(lang: Optional[str]) -> str:
    return lang if lang in LANGS else DEFAULT


def label(lang: str) -> str:
    return LANGS[norm(lang)]["label"]


def monaco(lang: str) -> str:
    return LANGS[norm(lang)]["monaco"]


def of_label(text: str) -> str:
    """'C++' -> 'cpp'. Accepts an id too."""
    return next((k for k, v in LANGS.items() if text in (k, v["label"])), DEFAULT)


# ---------------------------------------------------------------- signatures

def _plain(java: str) -> str:
    """List<List<Integer>> as int[][]: the other languages have one kind of list."""
    java = re.sub(r"\bInteger\b", "int", re.sub(r"\bBoolean\b", "boolean", java))
    while (out := re.sub(r"\bList<([\w\[\]]+)>", r"\1[]", java)) != java:
        java = out
    return java


SIGNATURE = re.compile(r"public\s+([\w\[\]]+)\s+(\w+)\s*\(([^)]*)\)")


def signature(java_starter: str) -> Optional[Tuple[str, str, List[Tuple[str, str]]]]:
    """(return kind, method name, [(kind, parameter name)]) read from a problem-bank Java starter, or None."""
    m = SIGNATURE.search(_plain(java_starter or ""))
    if not m:
        return None
    params = []
    for part in filter(None, (x.strip() for x in m[3].split(","))):
        kind, _, name = part.rpartition(" ")
        params.append((kind.strip(), name.strip()))
    return m[1], m[2], params


def _elem(kind: str) -> Tuple[str, int]:
    depth = kind.count("[]")
    return kind.replace("[]", ""), depth


PY = {"int": "int", "long": "int", "double": "float", "boolean": "bool", "String": "str", "char": "str", "TreeNode": "Optional[TreeNode]", "ListNode": "Optional[ListNode]", "void": "None"}
CPP = {"int": "int", "long": "long long", "double": "double", "boolean": "bool", "String": "string", "char": "char", "TreeNode": "TreeNode*", "ListNode": "ListNode*", "void": "void"}
C_ = {"int": "int", "long": "long long", "double": "double", "boolean": "bool", "String": "char*", "char": "char", "void": "void", "TreeNode": "struct TreeNode*", "ListNode": "struct ListNode*"}


JS = {"int": "number", "long": "number", "double": "number", "boolean": "boolean", "String": "string", "char": "string", "TreeNode": "TreeNode", "ListNode": "ListNode"}


def js_type(kind: str) -> str:
    base, depth = _elem(kind)
    return JS.get(base, "*") + "[]" * depth


def py_type(kind: str) -> str:
    base, depth = _elem(kind)
    t = PY.get(base, "Any")
    for _ in range(depth):
        t = f"List[{t}]"
    return t


def cpp_type(kind: str, param: bool = False) -> str:
    base, depth = _elem(kind)
    t = CPP.get(base, "auto")
    for _ in range(depth):
        t = f"vector<{t}>"
    return t + "&" if param and depth else t


def starter_from_bank(lang: str, java_starter: str) -> str:
    """The editor's starting text for a problem-bank problem."""
    lang = norm(lang)
    sig = signature(java_starter)
    if lang == "java":
        return java_starter
    if not sig:
        return fallback_starter(lang, "coding")
    ret, name, params = sig
    names = ", ".join(n for _, n in params)
    if lang == "python":
        args = "".join(f", {n}: {py_type(k)}" for k, n in params)
        return f"class Solution:\n    def {name}(self{args}) -> {py_type(ret)}:\n        pass\n"
    if lang == "javascript":
        docs = "".join(f"     * @param {{{js_type(k)}}} {n}\n" for k, n in params)
        return f"class Solution {{\n    /**\n{docs}     */\n    {name}({names}) {{\n        \n    }}\n}}\n"
    if lang == "cpp":
        args = ", ".join(f"{cpp_type(k, True)} {n}" for k, n in params)
        return f"class Solution {{\npublic:\n    {cpp_type(ret)} {name}({args}) {{\n        \n    }}\n}};\n"
    # C: LeetCode's convention, an array comes with its length and an array result with returnSize
    args, ret_c = [], C_.get(_elem(ret)[0], "int")
    for k, n in params:
        base, depth = _elem(k)
        t = C_.get(base, "int")
        if depth == 0:
            args.append(f"{t} {n}")
        elif depth == 1 and base == "char":
            args.append(f"char* {n}")
        else:
            args.append(f"{t}{'*' * depth} {n}, int {n}Size" + (f", int* {n}ColSize" if depth == 2 else ""))
    if _elem(ret)[1]:
        ret_c += "*" * _elem(ret)[1]
        args.append("int* returnSize")
    return f"{ret_c} {name}({', '.join(args)}) {{\n    \n}}\n"


# ---------------------------------------------------------------- generic starters and prompts

def fallback_starter(lang: str, interview_type: str) -> str:
    lang = norm(lang)
    if interview_type == "lld":
        return {
            "java": "class Solution {\n    // your code here\n}\n",
            "python": "class Design:\n    # your design here\n    pass\n",
            "javascript": "class Design {\n    // your design here\n}\n",
            "cpp": "class Design {\n    // your design here\n};\n",
            "c": "// your design here\n",
        }[lang]
    return {
        "java": "class Solution {\n    // your code here\n}\n",
        "python": "class Solution:\n    # your code here\n    pass\n",
        "javascript": "class Solution {\n    // your code here\n}\n",
        "cpp": "class Solution {\npublic:\n    // your code here\n};\n",
        "c": "// your code here\n",
    }[lang]


STARTER_RULES = {
    "python": {
        "coding": "a class Solution with the single method this problem needs, with type hints (List, Optional) and `pass` as its body. TreeNode and ListNode already exist, no imports are needed",
        "lld": "only the entry-point class named after the problem, with a '# your design here' comment and `pass`. No other classes or methods: designing those is the exercise",
    },
    "javascript": {
        "coding": "a class Solution with the single method this problem needs and an empty body with a '// your code here' comment. TreeNode and ListNode already exist",
        "lld": "only the entry-point class named after the problem, with a '// your design here' comment. No other classes or methods: designing those is the exercise",
    },
    "cpp": {
        "coding": "a class Solution { public: ... }; with the single method this problem needs, an empty body with a '// your code here' comment, and a placeholder return. The standard headers, `using namespace std;`, TreeNode and ListNode already exist: write no #include",
        "lld": "only the entry-point class or struct named after the problem, with a '// your design here' comment. Include only the headers it needs",
    },
    "c": {
        "coding": "the single C function with LeetCode's C signature (arrays come with a length parameter, array results with `int* returnSize`) and a placeholder return. stdio, stdlib, string, stdbool, math and limits are already included",
        "lld": "only the entry-point struct and a comment '// your design here'. Include only the headers it needs",
    },
}


def starter_rule(lang: str, interview_type: str) -> Optional[str]:
    return STARTER_RULES.get(norm(lang), {}).get(interview_type)


_TYPE = r"(?:(?:static|final|const|unsigned|struct|inline|virtual|public|protected|private)\s+)*[\w.:]+(?:\s+long)?(?:\s*<[^(){};=]*>)?(?:\s*\[\s*\])*"
_ARGS = r"\s*\([^(){};]*\)"
HEADS = {
    "java": _TYPE + r"\s+(\w+)" + _ARGS + r"(?:\s*throws\s+[\w.,\s]+?)?(?=\s*\{)",
    "cpp": _TYPE + r"(?:\s*[*&]+\s*|\s+)(\w+)" + _ARGS + r"(?=\s*(?:const\s*)?\{)",
    "javascript": r"(?:async\s+)?\b(\w+)" + _ARGS + r"(?=\s*\{)",
    "python": r"def\s+(\w+)\s*\(\s*self\b[^()]*\)[^:\n]*:",
}
HEADS["c"] = HEADS["cpp"]
NOT_METHODS = {"if", "for", "while", "switch", "catch", "Solution", "constructor", "main"}


def _whole(code: str, at: int, lang: str) -> str:
    """The class that starts here, to its end."""
    if lang == "python":
        return re.match(r".*(?:\n(?:[ \t].*)?)*", code[at:])[0].rstrip()
    depth = 0
    for i in range(code.find("{", at), len(code)):
        depth += {"{": 1, "}": -1}.get(code[i], 0)
        if not depth:
            return code[at:i + 1] + (";" if lang in ("cpp", "c") else "")
    return ""


def bare_starter(code: str, lang: str, interview_type: str) -> str:
    """What is left of a starter that a model wrote when everything that could be an answer is gone: the signature, and the types it names. "" when there is none.
    Models are asked for an empty body, but small ones write the solution into it."""
    lang = norm(lang)
    classes = {m[2]: m for m in re.finditer(r"^[ \t]*((?:(?:public|private|static|final|abstract)\s+)*(?:class|interface|enum|record|struct)\s+(\w+)[^\n{:(]*)", code, re.M)}
    if interview_type == "lld":  # the name only: the rest is the exercise
        head = next((m[1].strip() for m in classes.values()), "")
        return head and (f"{head}:\n    # your design here\n    pass" if lang == "python" else f"{head} {{\n    // your design here\n}}" + (";" if lang in ("cpp", "c") else ""))
    if lang != "c" and "Solution" not in classes:
        return ""
    body = code if lang == "c" else _whole(code, classes["Solution"].start(), lang) or code[classes["Solution"].start():]  # a long answer is cut off before its end
    if lang == "cpp":
        body = body[max(body.find("public:"), 0):]
    heads = [m for m in re.finditer(HEADS[lang], body) if m[1] not in NOT_METHODS]
    if lang in ("java", "python"):  # helpers are private, or start with _
        heads = [m for m in heads if (m[0].startswith("public") if lang == "java" else not m[1].startswith("_"))] or heads
    if not heads:
        return ""
    head = heads[-1 if lang == "c" else 0][0].strip()  # in C a helper has to come before what uses it
    types = [re.sub(r"^(?:(?:public|private|static)\s+)+", "", _whole(code, m.start(1), lang)) for name, m in classes.items()
             if name not in ("Solution", "TreeNode", "ListNode") and re.search(rf"\b{name}\b", head)]
    if lang == "python":
        return "\n\n\n".join([*types, f"class Solution:\n    {head}\n        # your code here\n        pass"])
    if lang == "java":
        named = [line for line in re.findall(r"^import\s+(?!java\.util\.\w+;)[\w.]+;", code, re.M) if re.search(rf"\b{line[:-1].rpartition('.')[2]}\b", head)]
        return "\n".join([*named, f"class Solution {{\n    {head} {{\n        // your code here\n    }}\n}}", *types])
    if lang == "javascript":
        return f"class Solution {{\n    {head} {{\n        // your code here\n    }}\n}}"
    empty = "" if re.match(r"(?:static\s+)?void\s+\w", head) else "return {};" if lang == "cpp" else "return 0;"
    pad = "" if lang == "c" else "    "
    method = f"{pad}{head} {{\n{pad}    // your code here\n" + (f"{pad}    {empty}\n" if empty else "") + f"{pad}}}"
    return "\n\n".join([*types, method if lang == "c" else f"class Solution {{\npublic:\n{method}\n}};"])


def test_instructions(lang: str) -> str:
    """How the AI should write test cases in this language."""
    lang = norm(lang)
    shared = "Output ONLY the test cases, one per line, in exactly this format:\ncall => expectedValue\n"
    return shared + {
        "python": "Both sides are Python expressions, e.g. twoSum([2,7], 9) => [0,1]. The call is prefixed with `Solution().` automatically, so write only the method call. ListNode(val, next) and TreeNode(val, left, right) exist.",
        "javascript": "Both sides are JavaScript expressions, e.g. twoSum([2,7], 9) => [0,1]. The call is prefixed with `new Solution().` automatically, so write only the method call. ListNode(val, next) and TreeNode(val, left, right) exist (use `new`).",
        "cpp": "Both sides are C++ expressions, e.g. twoSum(vector<int>{2,7}, 9) => vector<int>{0,1}. Always write the type of a vector or string value (a bare {..} does not compile). The call is prefixed with `Solution().` automatically, so write only the method call.",
        "c": "Both sides are C expressions that produce a number or a string, e.g. add(2, 3) => 5. Only test functions that return a number, a char or a string. The function is called directly.",
    }[lang] if lang != "java" else ""


EXAMPLES = {
    "java": "twoSum(new int[]{2,7,11,15}, 9) => new int[]{0,1}",
    "python": "twoSum([2,7,11,15], 9) => [0,1]",
    "javascript": "twoSum([2,7,11,15], 9) => [0,1]",
    "cpp": "twoSum(vector<int>{2,7,11,15}, 9) => vector<int>{0,1}",
    "c": "add(2, 3) => 5",
}

DEBUG_HINT = {
    "java": ("Java statements to run against your code. Print whatever you want to inspect.", "var s = new Solution();\nSystem.out.println(s.yourMethod(...));"),
    "python": ("Python statements to run after your code. Print whatever you want to inspect.", "s = Solution()\nprint(s.your_method(...))"),
    "javascript": ("JavaScript statements to run after your code. Print whatever you want to inspect.", "const s = new Solution();\nconsole.log(s.yourMethod(...));"),
    "cpp": ("C++ statements to run inside main(), after your code. Print whatever you want to inspect.", "Solution s;\ncout << s.yourMethod(...) << endl;"),
    "c": ("C statements to run inside main(), after your code. Print whatever you want to inspect.", 'printf("%d\\n", yourFunction(...));'),
}
