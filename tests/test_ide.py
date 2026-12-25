import pytest

from api import runner

pytestmark = pytest.mark.skipif(bool(runner.unavailable()), reason="needs a JDK")

BUNDLE = """// File: Counter.java
public class Counter {
    private int n;
    public int next() { return ++n; }
}

// File: Main.java
public class Main {
    public static void main(String[] args) {
        Counter c = new Counter();
        c.next();
        System.out.println("count=" + c.next());
    }
}
"""


def test_plain_code_is_one_file_named_after_its_public_class():
    assert runner.split_files("public class Cache { }") == [("Cache.java", "public class Cache { }")]
    assert runner.split_files("class Solution { }")[0][0] == "Solution.java"


def test_bundle_splits_into_files():
    files = runner.split_files(BUNDLE)
    assert [n for n, _ in files] == ["Counter.java", "Main.java"]
    assert "private int n" in files[0][1] and "Counter c" not in files[0][1]


def test_text_before_the_first_marker_is_its_own_file():
    files = runner.split_files("public class A { }\n// File: B.java\nclass B { }")
    assert [n for n, _ in files] == ["A.java", "B.java"]


def test_run_project_compiles_every_file_and_runs_main():
    assert runner.run_project(BUNDLE).strip() == "count=2"


def test_run_project_reports_the_file_that_does_not_compile():
    out = runner.run_project(BUNDLE.replace("++n", "++missing"))
    assert out.startswith("Compilation failed") and "Counter.java" in out


def test_run_project_without_main_says_so():
    out = runner.run_project("// File: A.java\npublic class A { }\n// File: B.java\nclass B { }")
    assert out.startswith("Compiled successfully") and "main" in out


def test_compile_code_handles_several_files():
    assert runner.compile_code(BUNDLE).startswith("Compiled successfully")
    assert runner.compile_code(BUNDLE.replace("++n", "++missing")).startswith("Compilation failed")


def test_main_in_a_package_is_run_by_its_qualified_name():
    code = "// File: Main.java\npackage app;\npublic class Main { public static void main(String[] a) { System.out.println(\"hi\"); } }\n"
    assert runner.run_project(code).strip() == "hi"


def test_infinite_loop_is_stopped(monkeypatch):
    monkeypatch.setattr(runner, "RUN_TIMEOUT", 2)
    out = runner.run_project("public class Main { public static void main(String[] a) { while (true) {} } }")
    assert "Stopped after" in out


@pytest.mark.parametrize("code, name", [
    ("public class Main { enum State { ON } public static void main(String[] a) { } }", "Main"),
    ("public class Main {\n  static class Node { int v; }\n  // the last class wins\n  String s = \"class Fake {\";\n  public static void main(String[] a) { } }", "Main"),
    ("package app;\nclass Helper { }\npublic class Main { static class Runner { public static void main(String[] a) { } } }", "app.Main$Runner"),
])
def test_the_class_around_main_is_run(code, name):
    assert runner._main_class({"Main.java": code}) == name


def test_an_enum_above_main_does_not_stop_the_program():
    assert runner.run_project("public class Main { enum State { ON }\n public static void main(String[] a) { System.out.println(State.ON); } }").strip() == "ON"
