"""An LLD answer is several files, in any language: they can use each other, any file name is allowed, and data files sit next to the code."""
import shutil
import subprocess

import pytest

from api import runlang, runner

needs = lambda lang: pytest.mark.skipif(not runlang.tool(lang), reason=f"no {lang} toolchain here")

PROJECTS = {
    "python": (
        "// File: seat.py\nclass Seat:\n    def __init__(self, no):\n        self.no = no\n        self.occupied = False\n    def occupy(self):\n        self.occupied = True\n\n"
        "// File: hall.py\nfrom seat import Seat\nclass Hall:\n    def __init__(self):\n        self.seats: List[Seat] = [Seat('A1'), Seat('A2')]\n"
        "    def free(self):\n        return sum(1 for s in self.seats if not s.occupied)\n\n"
        "// File: main.py\nfrom hall import Hall\nh = Hall()\nh.seats[0].occupy()\nprint('free', h.free(), open('notes.txt').read().strip())\n\n"
        "// File: notes.txt\nhello\n"),
    "javascript": (
        "// File: seat.js\nclass Seat { constructor(no) { this.no = no; this.occupied = false; } occupy() { this.occupied = true; } }\nmodule.exports = Seat;\n\n"
        "// File: hall.js\nconst Seat = require('./seat');\nclass Hall { constructor() { this.seats = [new Seat('A1'), new Seat('A2')]; } free() { return this.seats.filter((s) => !s.occupied).length; } }\nmodule.exports = Hall;\n\n"
        "// File: main.js\nconst Hall = require('./hall');\nconst h = new Hall();\nh.seats[0].occupy();\nconsole.log('free', h.free(), require('fs').readFileSync('notes.txt', 'utf8').trim());\n\n"
        "// File: notes.txt\nhello\n"),
    "cpp": (
        "// File: Seat.h\n#pragma once\nclass Seat {\npublic:\n    bool occupied = false;\n    void occupy();\n};\n\n"
        "// File: Seat.cpp\n#include \"Seat.h\"\nvoid Seat::occupy() { occupied = true; }\n\n"
        "// File: main.cpp\n#include \"Seat.h\"\nint main() {\n    vector<Seat> seats(2);\n    seats[0].occupy();\n    int free = 0;\n    for (auto& s : seats) if (!s.occupied) free++;\n"
        "    ifstream in(\"notes.txt\"); string word; in >> word;\n    cout << \"free \" << free << \" \" << word << endl;\n}\n\n// File: notes.txt\nhello\n"),
    "c": (
        "// File: seat.h\n#ifndef SEAT_H\n#define SEAT_H\ntypedef struct { int occupied; } Seat;\nvoid occupy(Seat* s);\n#endif\n\n"
        "// File: seat.c\n#include \"seat.h\"\nvoid occupy(Seat* s) { s->occupied = 1; }\n\n"
        "// File: main.c\n#include \"seat.h\"\nint main(void) {\n    Seat seats[2] = {{0}, {0}};\n    occupy(&seats[0]);\n    int free = 0;\n    for (int i = 0; i < 2; i++) if (!seats[i].occupied) free++;\n"
        "    char word[16]; FILE* f = fopen(\"notes.txt\", \"r\"); fscanf(f, \"%15s\", word);\n    printf(\"free %d %s\\n\", free, word);\n    return 0;\n}\n\n// File: notes.txt\nhello\n"),
}


@pytest.mark.parametrize("lang", ["python", "javascript", "cpp", "c"])
def test_files_use_each_other_and_read_a_data_file(lang):
    if not runlang.tool(lang):
        pytest.skip("no toolchain")
    assert runlang.run_project(PROJECTS[lang], lang).strip() == "free 1 hello"
    assert runlang.compile_code(PROJECTS[lang], lang).startswith("Compiled successfully")


@pytest.mark.parametrize("lang", ["python", "javascript", "cpp", "c"])
def test_a_mistake_in_one_file_is_reported_with_its_name(lang):
    if not runlang.tool(lang):
        pytest.skip("no toolchain")
    broken = PROJECTS[lang].replace("occupied = ", "occupied = (", 1) if lang == "python" else PROJECTS[lang].replace("occupied", "occupied +", 1)
    out = runlang.compile_code(broken, lang)
    assert out.startswith("Compilation failed")
    assert {"python": "seat.py", "javascript": "seat.js", "cpp": "Seat.", "c": "seat."}[lang] in out


@needs("python")
def test_debug_statements_see_every_class():
    out = runlang.debug(PROJECTS["python"], "s = Seat('B1'); s.occupy(); print(s.occupied, Hall().free())", "python")
    assert out.strip().splitlines()[-1] == "True 2"  # main.py's own top-level code runs first, as it does in a one-file answer


@needs("javascript")
def test_debug_statements_see_every_class_in_javascript():
    out = runlang.debug(PROJECTS["javascript"], "const s = new Seat('B1'); s.occupy(); console.log(s.occupied, new Hall().free());", "javascript")
    assert out.strip().splitlines()[-1] == "true 2"


@needs("cpp")
def test_debug_statements_see_every_class_in_cpp():
    out = runlang.debug(PROJECTS["cpp"], "Seat s; s.occupy(); cout << s.occupied << endl;", "cpp")
    assert out.strip() == "1"


@needs("javascript")
def test_es_modules_work_without_a_package_json():
    code = "// File: seat.js\nexport class Seat { occupy() { return 'taken'; } }\n\n// File: main.js\nimport { Seat } from './seat.js';\nconsole.log(new Seat().occupy());\n"
    assert runlang.run_project(code, "javascript").strip() == "taken"


@needs("python")
def test_a_file_the_runner_uses_itself_cannot_be_named_like_it():
    out = runlang.run_project("// File: prelude.py\nx = 1\n\n// File: main.py\nprint(1)\n", "python")
    assert "used by the runner" in out


@needs("python")
def test_text_above_the_first_marker_is_the_first_file_and_marker_case_does_not_clash():
    out = runlang.run_project("print('top')\n// File: other.py\nx = 1\n// File: OTHER.py\ny = 2\n", "python")
    assert out.strip() == "top"


@needs("python")
def test_a_run_error_names_the_file_and_line():
    out = runlang.run_project("// File: a.py\ndef boom():\n    return 1 / 0\n\n// File: main.py\nfrom a import boom\nboom()\n", "python")
    assert 'File "a.py", line 2' in out and "ZeroDivisionError" in out


@pytest.mark.skipif(bool(runner.unavailable()), reason="needs a JDK")
def test_java_ignores_data_files_when_compiling_and_can_read_them():
    code = ("// File: Main.java\nimport java.nio.file.*;\npublic class Main {\n    public static void main(String[] a) throws Exception {\n"
            "        System.out.println(Files.readString(Path.of(\"notes.txt\")).trim());\n    }\n}\n\n// File: notes.txt\nhello\n")
    assert runner.run_project(code).strip() == "hello"
    assert runner.split_files(code)[1][0] == "notes.txt"
    assert "no .java file" in runner.run_project("// File: notes.txt\nhello\n")


def test_any_file_name_is_a_marker_but_a_path_is_not():
    assert [n for n, _ in runner.split_files("// File: data.json\n{}\n// File: a-b_c.v2.txt\nx\n")] == ["data.json", "a-b_c.v2.txt"]
    assert runner.has_files("// File: ../x.py\n") is False and runner.has_files("// File: a/b.py\n") is False
