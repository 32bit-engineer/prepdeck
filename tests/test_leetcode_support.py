import shutil

import pytest

from api import runner, workspace

needs_java = pytest.mark.skipif(bool(runner.unavailable()), reason="no JDK")

RIGHT_SIDE = """import java.util.ArrayList;
import java.util.List;

public class Solution {
    public List<Integer> rightSideView(TreeNode root) {
        // your code here
    }
}"""


@pytest.mark.parametrize("returns, value", [("List<Integer>", "null"), ("int", "0"), ("boolean", "false"), ("int[]", "null"), ("double", "0"), ("char", "' '")])
def test_placeholder_return(returns, value):
    code = "class Solution {\n    public %s f(int x) {\n        // your code here\n    }\n}" % returns
    assert f"return {value};" in runner.compilable_starter(code)


@pytest.mark.parametrize("code", [
    "class Solution {\n    public void f() {\n        // your code here\n    }\n}",
    "class Solution {\n    public Solution() {\n    }\n}",
    "public class ParkingLot {\n    // your design here\n}",
    "class Solution {\n    public int f() {\n        return 5;\n    }\n}",
    "interface Lot {\n    int free();\n}",
])
def test_nothing_to_add(code):
    assert runner.compilable_starter(code) == code


@needs_java
def test_right_side_view_starter_compiles_as_is():
    assert runner.compile_code(runner.compilable_starter(RIGHT_SIDE)).startswith("Compiled successfully")


@needs_java
def test_tree_runs_against_tests():
    code = """public class Solution {
    public List<Integer> rightSideView(TreeNode root) {
        List<Integer> out = new ArrayList<>();
        walk(root, 0, out);
        return out;
    }
    void walk(TreeNode n, int d, List<Integer> out) {
        if (n == null) return;
        if (d == out.size()) out.add(n.val);
        walk(n.right, d + 1, out);
        walk(n.left, d + 1, out);
    }
}"""
    tests = "rightSideView(new TreeNode(1, new TreeNode(2, null, new TreeNode(5)), new TreeNode(3, null, new TreeNode(4)))) => List.of(1, 3, 4)\nrightSideView(null) => List.of()"
    assert "2/2 tests passed" in runner.run_tests(code, tests)


@needs_java
def test_trees_and_lists_compare_by_value():
    code = "class Solution {\n    TreeNode t(TreeNode r) { return r; }\n    ListNode l(ListNode h) { return h; }\n}"
    out = runner.run_tests(code, "t(new TreeNode(1)) => new TreeNode(1)\nl(new ListNode(1, new ListNode(2))) => new ListNode(1, new ListNode(2))\nl(new ListNode(1)) => new ListNode(9)")
    assert "2/3 tests passed" in out


@needs_java
def test_user_defined_treenode_wins():
    code = "class TreeNode { int mine = 7; }\nclass Solution {\n    int f() { return new TreeNode().mine; }\n}"
    assert "1/1 tests passed" in runner.run_tests(code, "f() => 7")


@needs_java
def test_debug_can_use_listnode():
    assert "3" in runner.debug("class Solution {}", "System.out.println(new ListNode(3).val);")


def test_delete_only_touches_listed_workspaces(tmp_path, monkeypatch):
    root = tmp_path / "workspaces"
    keep = root / "problem-2-attempt-2-java"
    gone = root / "problem-1-attempt-1-express"
    other = root / "my-own-folder"
    outside = tmp_path / "outside"
    for d in (keep, gone, other, outside):
        d.mkdir(parents=True)
        (d / "f.txt").write_text("x" * 100)
    (root / "problem-3-attempt-3-java").symlink_to(outside)
    monkeypatch.setenv("WORKSPACES_DIR", str(root))
    assert {w["name"] for w in workspace.list_workspaces()} == {keep.name, gone.name}
    deleted = workspace.delete_workspaces([gone.name, "my-own-folder", "../outside", "problem-3-attempt-3-java"])
    assert deleted == [gone.name]
    assert keep.exists() and other.exists() and (outside / "f.txt").exists() and not gone.exists()


@needs_java
def test_private_entry_method_becomes_callable():
    code = runner.compilable_starter("class Solution {\n    private int f(int x) {\n        // your code here\n        return -1;\n    }\n}")
    assert "public int f" in code
    assert "1/1 tests passed" in runner.run_tests(code, "f(3) => -1")


def test_private_field_stays_private():
    code = "class Solution {\n    private int n = 0;\n    public void f() {\n        n++;\n    }\n}"
    assert runner.compilable_starter(code) == code
