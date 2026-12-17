import json
import shutil
import subprocess
from pathlib import Path

import pytest

FORMAT = Path(__file__).parent.parent / "ui" / "assets" / "format.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def fmt(src: str) -> str:
    code = f"console.log(JSON.stringify(require({json.dumps(str(FORMAT))}).formatJava({json.dumps(src)})))"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def test_reindents_by_bracket_depth_and_squeezes_blank_lines():
    out = fmt("class A {\n\n\nvoid f() {\nif (x) {\ny();\n} else {\nz();\n}\n}\n}")
    assert out == "class A {\n\n    void f() {\n        if (x) {\n            y();\n        } else {\n            z();\n        }\n    }\n}\n"


def test_never_touches_strings_comments_or_text_blocks():
    src = 'class A {\nString s = "{ (";\nchar c = \'}\';\n// {\nString t = """\n   keep {\n   """;\n}\n'
    out = fmt(src)
    assert '    String s = "{ (";' in out and "    char c = '}';" in out and "\n   keep {\n" in out
    assert out.endswith("    String t = \"\"\"\n   keep {\n   \"\"\";\n}\n")


def test_is_idempotent_and_indents_switch_bodies_and_lambdas():
    src = "class A {\nvoid f() {\nswitch (n) {\ncase 1:\nx++;\nbreak;\n}\nlist.forEach(x -> {\ng(x);\n});\n}\n}"
    once = fmt(src)
    assert "            case 1:\n                x++;" in once
    assert "        list.forEach(x -> {\n            g(x);\n        });" in once
    assert fmt(once) == once


def test_prettifies_one_line_code():
    out = fmt("class S{public int f(int a){if(a>0){return a;}else{a--;}for(int i=0;i<a;i++){a+=i;}return a<<1;}}")
    assert out == (
        "class S {\n    public int f(int a) {\n        if (a > 0) {\n            return a;\n        } else {\n            a--;\n        }\n"
        "        for (int i = 0; i < a; i++) {\n            a += i;\n        }\n        return a << 1;\n    }\n}\n"
    )
    assert fmt(out) == out


def test_returns_input_unchanged_if_it_cannot_be_formatted_safely():
    src = "class A { int x = \"unterminated; }"
    assert fmt(src).replace(" ", "").replace("\n", "") == src.replace(" ", "")
