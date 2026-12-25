import datetime as dt
import io
import json
import shutil
import sqlite3
import urllib.error

import pytest

from api import bank, db, runner


def record(slug, starter, cases, description="Do the thing.", difficulty="Easy"):
    return {"task_id": slug, "question_id": 1, "difficulty": difficulty, "tags": ["Array"], "problem_description": description,
            "starter_code": starter, "input_output": [{"input": i, "output": o} for i, o in cases]}


def py(signature):
    return "class Solution:\n    def " + signature + ":\n        "


ADD = record("two-sum", py("add(self, nums: List[int], k: int) -> int"), [(f"nums = [{i},1], k = 2", str(i + 3)) for i in range(20)] + [("nums = [1], k = 1", "None")])
DEPTH = record("maximum-depth-of-binary-tree", py("maxDepth(self, root: Optional[TreeNode]) -> int"), [("root = [1,null,2]", "2")] * 6 + [("root = []", "0")] * 6)
REVERSE = record("reverse-linked-list", py("reverse(self, head: Optional[ListNode]) -> Optional[ListNode]"), [("head = [1,2,3]", "[3, 2, 1]")] * 6 + [("head = []", "None"), ("head = [7]", "[7]")] * 3)


@pytest.fixture
def filled(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("BANK_DB", str(tmp_path / "bank.db"))
    for part, rows in (("train", [ADD, DEPTH]), ("test", [REVERSE])):
        (tmp_path / f"LeetCodeDataset-{part}.jsonl").write_text("\n".join(map(json.dumps, rows)))
    assert bank.build(str(tmp_path)) == 3


def test_signature_becomes_a_java_method():
    p = bank.convert(ADD)
    assert "public int add(int[] nums, int k)" in p["starter"]


def test_cases_with_an_impossible_expected_value_are_dropped():
    assert len(bank.convert(ADD)["cases"]) == 20


def test_cases_known_to_be_wrong_are_dropped(filled, monkeypatch):
    before = bank._cases_of(bank.get("two-sum"))
    wrong = [c for c in before if c[1] == 5]
    monkeypatch.setattr(bank, "WRONG", {"two-sum": [bank._mark(*wrong[0])], "gone": ["x"]})
    with sqlite3.connect(bank.path()) as con:
        bank.settle(con)
    after = bank._cases_of(bank.get("two-sum"))
    assert wrong and after == [c for c in before if c not in wrong] and bank.get("two-sum")["ntests"] == len(after)


@pytest.mark.parametrize("left, stays", [(bank.MIN_REVIEWED, True), (bank.MIN_REVIEWED - 1, False)])
def test_a_checked_problem_may_keep_fewer_cases(filled, monkeypatch, left, stays):
    monkeypatch.setattr(bank, "WRONG", {"two-sum": [bank._mark(*c) for c in bank._cases_of(bank.get("two-sum"))[left:]]})
    with sqlite3.connect(bank.path()) as con:
        bank.settle(con)
    kept = bank.get("two-sum")
    assert (kept["ntests"] == left) if stays else not kept


def test_a_stray_overflowing_case_does_not_change_the_signature():
    cases = [(f"nums = [{i}], k = 1", str(i)) for i in range(30)] + [("nums = [99999999999], k = 1", "1")]
    p = bank.convert(record("x", py("f(self, nums: List[int], k: int) -> int"), cases))
    assert "int[] nums" in p["starter"] and len(p["cases"]) == 30


def test_problems_with_several_right_answers_are_left_out():
    assert bank.convert({**ADD, "problem_description": "If there are several, return any of them."}) is None
    assert bank.convert({**ADD, "problem_description": "You can return the answer in any order."}) is not None


def test_unsupported_signatures_are_left_out():
    assert bank.convert({**ADD, "starter_code": py("f(self, p: 'HtmlParser') -> int")}) is None


def test_dataset_values_are_never_evaluated(tmp_path):
    marker = tmp_path / "pwned"
    evil = f"nums = __import__('pathlib').Path({str(marker)!r}).touch(), k = 1"
    assert bank.convert({**ADD, "input_output": [{"input": evil, "output": "1"}] * 20}) is None
    assert not marker.exists()


def test_statement_formatting():
    out = bank.markdown("T", "Add them.\nExample 1:\n\nInput: a = 1\nOutput: 2\n\nConstraints:\n\n1 <= n <= 105")
    assert "```text\nInput: a = 1\nOutput: 2\n```" in out and "`1 <= n <= 10^5`" in out


def test_opening_a_problem_twice_reuses_the_history_row(filled):
    first = bank.open_problem("two-sum")
    assert bank.open_problem("two-sum") == first
    p = db.get_problem(first)
    assert p["bank_slug"] == "two-sum" and p["topic"] == "Prefix Sums / Hashing" and p["tests"].count(" => ") == 3
    with pytest.raises(ValueError):
        bank.open_problem("nope")


def test_search(filled):
    rows, total, _ = bank.search("reverse", "All", "All", 0)
    assert total == 1 and rows[0]["slug"] == "reverse-linked-list"
    assert bank.search("", "Hard", "All", 0)[1] == 0


def test_ladder_progress_and_revisit(filled, monkeypatch):
    monkeypatch.setattr(bank, "LADDERS", [{"name": "P", "spot": "", "idea": "", "trap": "", "warmup": ["two-sum"], "build": ["maximum-depth-of-binary-tree"], "disguised": ["reverse-linked-list"]}])
    pid = bank.open_problem("maximum-depth-of-binary-tree")
    attempt = db.add_attempt(pid, "m")
    db.add_submission(attempt, "code", "Wrong answer 3/12")
    assert bank.all_ladders()[0]["done"] == 0
    db.add_submission(attempt, "code", "Accepted 12/12")
    l = bank.all_ladders()[0]
    assert (l["done"], l["total"], l["revisit"]["solved"]) == (1, 4, False)
    db.execute("UPDATE submissions SET created_at = created_at - ?", 8 * 86400)
    db.add_submission(attempt, "code", "Accepted 12/12")
    assert bank.all_ladders()[0]["revisit"]["solved"]


def test_every_ladder_has_candidates_for_each_stage():
    assert len(bank.LADDERS) == 23
    for l in bank.LADDERS:
        assert l["warmup"] and len(l["build"]) >= 2 and l["disguised"], l["name"]


# Listed in the ladders but not in today's bank, so the next candidate takes their place.
SPARES = {"k-closest-points-to-origin", "non-overlapping-intervals", "find-if-path-exists-in-graph", "open-the-lock", "redundant-connection", "decode-ways",
          "extra-characters-in-a-string"}


def test_ladder_problems_exist_and_show_once():
    for l in bank.LADDERS:
        for stage in ("warmup", "build", "disguised"):
            assert len(l[stage]) == len(set(l[stage])), (l["name"], stage)
    if not bank.count():
        pytest.skip("no problem bank here")
    have = bank.info(sorted({s for l in bank.LADDERS for k in ("warmup", "build", "disguised") for s in l[k]}))
    assert all(p["ntests"] > 0 for p in have.values())
    for l in bank.LADDERS:
        assert {s for k in ("warmup", "build", "disguised") for s in l[k]} - set(have) <= SPARES, l["name"]
        steps = bank.ladder_steps(l, have)
        assert [s["stage"] for s in steps] == ["warmup", "build", "build", "disguised"], l["name"]
        assert len({s["slug"] for s in steps}) == 4, l["name"]


def test_disguised_title_stays_hidden_until_solved(filled, monkeypatch):
    from ui.problems import ladder_html

    monkeypatch.setattr(bank, "LADDERS", [{"name": "P", "spot": "", "idea": "", "trap": "", "warmup": ["two-sum"], "build": ["maximum-depth-of-binary-tree"], "disguised": ["reverse-linked-list"]}])
    assert "Disguised problem" in ladder_html("P") and "Reverse Linked List" not in ladder_html("P")


needs_java = pytest.mark.skipif(bool(runner.unavailable()), reason="no JDK")


@needs_java
def test_submit_runs_every_case_on_trees(filled):
    code = "public class Solution { public int maxDepth(TreeNode r) { return r == null ? 0 : 1 + Math.max(maxDepth(r.left), maxDepth(r.right)); } }"
    assert "12/12 tests passed" in bank.submit(code, "maximum-depth-of-binary-tree")


@needs_java
def test_submit_runs_every_case_on_linked_lists(filled):
    code = "public class Solution { public ListNode reverse(ListNode h) { ListNode p = null; while (h != null) { ListNode n = h.next; h.next = p; p = h; h = n; } return p; } }"
    assert "12/12 tests passed" in bank.submit(code, "reverse-linked-list")


@needs_java
def test_wrong_code_shows_expected_and_actual(filled):
    out = bank.submit("public class Solution { public int add(int[] nums, int k) { return 0; } }", "two-sum")
    assert "0/20 tests passed" in out and "expected: 3" in out and out.count("FAIL") == 3


@needs_java
def test_run_uses_the_cases_in_the_box(filled):
    code = "public class Solution { public int add(int[] nums, int k) { return nums[0] + nums[1] + k; } }"
    assert "1/1 tests passed" in bank.run(code, "add([10,5], 1) => 16", "two-sum")
    assert "isn't written in this problem's format" in bank.run(code, "add(oops, 1) => 2", "two-sum")


def test_plan_tasks_point_at_real_problems_and_tick_off_when_solved(filled, monkeypatch):
    from api import plan

    monkeypatch.setattr(bank, "LADDERS", [{"name": "Sliding Window", "tag": "", "spot": "", "idea": "", "trap": "", "warmup": ["two-sum"], "build": [], "disguised": []}])
    outline = {"summary": "", "phases": [{"title": "p", "goal": "", "items": [{"kind": "practice", "type": "coding", "topic": "Sliding Window", "difficulty": "Easy", "count": 2}]}]}
    today = dt.date.today()
    plan.save({"name": "n", "days": 30, "minutes": 90, "weekdays": plan.WEEKDAYS}, outline, today)
    first, second = plan.tasks()
    assert first["data"]["slug"] == "two-sum" and "slug" not in second["data"]
    db.execute("UPDATE plan_tasks SET created = created - 60")
    attempt = db.add_attempt(bank.open_problem("two-sum"), "m")
    db.add_submission(attempt, "code", "Accepted 20/20")
    plan.sync(today)
    assert next(t for t in plan.tasks() if t["id"] == first["id"])["status"] == "done"


def test_similar_problems_share_the_pattern_and_are_unsolved(filled, monkeypatch):
    monkeypatch.setattr(bank, "LADDERS", [{"name": "P", "tag": "Array", "spot": "", "idea": "", "trap": "", "warmup": ["two-sum"], "build": [], "disguised": []}])
    attempt = db.add_attempt(bank.open_problem("two-sum"), "m")
    db.add_submission(attempt, "code", "Accepted 20/20")
    [group] = bank.similar()
    assert group["because"] == "Two Sum" and group["problems"] and "two-sum" not in [p["slug"] for p in group["problems"]]


def test_every_ladder_has_a_pattern_guide():
    from ui import problems
    for l in bank.LADDERS:
        g = problems.GUIDE[l["name"]]
        assert g["what"] and g["remember"] and len(g["signs"]) >= 3 and len(g["examples"]) >= 3
        assert g["what"][:20] in problems.guide_html(l["name"])
    assert problems.guide_html("No such pattern") == ""


# ---- first run: the bank is downloaded and built by the app itself

class Served:
    def __init__(self, data: bytes):
        self.data, self.headers = io.BytesIO(data), {"Content-Length": str(len(data))}

    def read(self, n=-1):
        return self.data.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def first_run(tmp_path, monkeypatch):
    monkeypatch.setenv("BANK_DB", str(tmp_path / "data" / "bank.db"))
    monkeypatch.delenv("BANK_AUTO_DOWNLOAD", raising=False)
    monkeypatch.setattr(bank, "status", {"state": "idle", "message": ""})
    return tmp_path


def test_setup_downloads_and_builds_the_bank(first_run, monkeypatch):
    files = {bank.DATASET.format("train"): "\n".join(map(json.dumps, [ADD, DEPTH])), bank.DATASET.format("test"): json.dumps(REVERSE)}
    monkeypatch.setattr(bank.urllib.request, "urlopen", lambda url, timeout=0: Served(files[url].encode()))
    assert bank.count() == 0
    bank.setup()
    assert bank.status["state"] == "ready" and bank.count() == 3
    assert not (first_run / "data" / "bank-download").exists()  # the downloaded files are cleaned up


def test_offline_first_start_says_so_and_can_be_retried(first_run, monkeypatch):
    def offline(url, timeout=0):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(bank.urllib.request, "urlopen", offline)
    bank.setup()
    assert bank.status["state"] == "failed" and "internet" in bank.status["message"] and bank.count() == 0


def test_a_damaged_download_is_discarded(first_run, monkeypatch):
    monkeypatch.setattr(bank.urllib.request, "urlopen", lambda url, timeout=0: Served(b"not json at all"))
    bank.setup()
    assert bank.status["state"] == "failed" and not (first_run / "data" / "bank-download").exists()


def test_auto_download_can_be_turned_off(first_run, monkeypatch):
    monkeypatch.setenv("BANK_AUTO_DOWNLOAD", "0")
    assert bank.ensure_async() == "failed" and "BANK_AUTO_DOWNLOAD" in bank.status["message"]


def test_an_existing_bank_is_left_alone(filled, monkeypatch):
    monkeypatch.setattr(bank, "status", {"state": "idle", "message": ""})
    monkeypatch.setattr(bank.urllib.request, "urlopen", lambda *a, **k: pytest.fail("must not download"))
    assert bank.ensure_async() == "ready"


def test_cases_that_break_the_promise_of_one_answer_are_dropped(tmp_path, monkeypatch):
    """Two Sum promises one right pair; [1..10] with 17 has two (7+10, 8+9), so a right solution would fail it."""
    monkeypatch.setenv("BANK_DB", str(tmp_path / "bank.db"))
    fine = [(f"nums = [{i},{i + 1},50], target = {2 * i + 1}", "[0, 1]") for i in range(12)]
    several = [("nums = [1,2,3,4,5,6,7,8,9,10], target = 17", "[7, 8]"), ("nums = [5,5,5], target = 10", "[0, 1]")]
    pair = record("two-sum", py("twoSum(self, nums: List[int], target: int) -> List[int]"), several + fine, "You can return the answer in any order.")
    either = record("rearrange-string-k-distance-apart", py("rearrangeString(self, s: str, k: int) -> str"), [('s = "aabb", k = 2', '"abab"')] * 12)
    for part, rows in (("train", [pair, either]), ("test", [])):
        (tmp_path / f"LeetCodeDataset-{part}.jsonl").write_text("\n".join(map(json.dumps, rows)))
    bank.build(str(tmp_path))
    assert bank.get("rearrange-string-k-distance-apart") is None
    assert bank.get("two-sum")["ntests"] == 12
    loop = "class Solution:\n    def twoSum(self, n, t):\n        for i in range(len(n)):\n            for j in range(i):\n                if n[i] + n[j] == t: return [i, j]\n"
    assert "12/12 tests passed" in bank.submit(loop, "two-sum", "python")


def test_an_older_bank_is_checked_once_at_start(filled, monkeypatch):
    with sqlite3.connect(bank.path()) as con:
        con.execute("PRAGMA user_version = 0")
        con.execute("UPDATE bank SET slug = '4sum', ordering = 0 WHERE slug = 'reverse-linked-list'")
    assert bank.ensure_async() == "ready"
    assert bank.get("4sum")["ordering"] == 2


@pytest.mark.parametrize("slug, args, clear", [
    ("3sum-closest", [[-1, 2, 1, -4], 1], True), ("3sum-closest", [[0, 0, 1, 3], 2], False),
    ("gas-station", [[1, 2, 3, 4, 5], [3, 4, 5, 1, 2]], True), ("gas-station", [[2, 2], [2, 2]], False),
    ("top-k-frequent-elements", [[1, 1, 1, 2, 2, 3], 2], True), ("top-k-frequent-elements", [[1, 2, 3], 2], False),
    ("closest-binary-search-tree-value-ii", [[4, 2, 5, 1, 3], 3.7, 2], True), ("closest-binary-search-tree-value-ii", [[2, 1, 3], 2.0, 2], False),
])
def test_one_answer_checks(slug, args, clear):
    assert bank.ONE_ANSWER[slug](args, None) == clear


def test_smallest_window_check():
    fine = bank.ONE_ANSWER["minimum-window-substring"]
    assert fine(["ADOBECODEBANC", "ABC"], "BANC") and not fine(["abba", "ab"], "ab") and fine(["a", "b"], "")


@pytest.mark.parametrize("lang, code", [
    ("java", "class Solution { public int[][] f(int[] a) { return new int[][]{{2, 1}, {3}}; } }"),
    ("python", "class Solution:\n    def f(self, a): return [[2, 1], [3]]\n"),
    ("javascript", "var f = function(a) { return [[2, 1], [3]]; };"),
    ("cpp", "class Solution { public: vector<vector<int>> f(vector<int>& a) { return {{2, 1}, {3}}; } };"),
])
def test_only_the_inner_lists_may_be_in_any_order(lang, code):
    p = {"method": "f", "ordering": 3, "starter": "public class Solution {\n    public int[][] f(int[] a) {\n        \n    }\n}"}
    assert "1/2 tests passed" in bank._run(code, p, [[[[1]], [[1, 2], [3]]], [[[1]], [[3], [1, 2]]]], quiet=True, lang=lang)


def test_deleted_examples_return_in_a_new_attempt(filled):
    examples = bank.visible_tests(bank.get("reverse-linked-list"))
    assert bank.with_examples("reverse-linked-list", "") == examples
    mine = "reverse([9,8]) => [8,9]"
    assert bank.with_examples("reverse-linked-list", examples.splitlines()[0] + "\n" + mine) == examples + "\n" + mine


def test_cases_outside_the_stated_limits_are_dropped(tmp_path, monkeypatch):
    """A right solution may size an array by the largest value the statement allows."""
    monkeypatch.setenv("BANK_DB", str(tmp_path / "bank.db"))
    limits = "Count.\n\nConstraints:\n\n1 <= n <= 104\n2 <= nums.length <= 5\n0 <= nums[i] <= {top}"
    inside = [(f"n = {i + 1}, nums = [1,{i}]", str(i)) for i in range(12)]
    outside = [("n = 10001, nums = [1,2]", "0"), ("n = 1, nums = [1]", "0"), ("n = 1, nums = [1,-1]", "0")]
    code = py("count(self, n: int, nums: List[int]) -> int")
    rows = [record("small", code, outside + inside, limits.format(top=50)),
            record("few", code, outside + inside[:9], limits.format(top=50)),  # too few would be left: kept as it was
            record("damaged", code, [("n = 1, nums = [1,1000]", "0")] + inside, limits.format(top=210))]  # 210 was 2^10
    for part, some in (("train", rows), ("test", [])):
        (tmp_path / f"LeetCodeDataset-{part}.jsonl").write_text("\n".join(map(json.dumps, some)))
    bank.build(str(tmp_path))
    assert {s: bank.get(s)["ntests"] for s in ("small", "few", "damaged")} == {"small": 12, "few": 12, "damaged": 13}
    sized = "class Solution:\n    def count(self, n, nums):\n        seen = [0] * 10001\n        seen[n] = 1\n        return [0, *range(50)].index(nums[1], 1) - 1\n"
    assert "12/12 tests passed" in bank.submit(sized, "small", "python")


def test_numbers_no_java_type_can_hold_are_dropped(tmp_path, monkeypatch):
    monkeypatch.setenv("BANK_DB", str(tmp_path / "bank.db"))
    code, fine = py("count(self, n: int) -> int"), [(f"n = {i}", str(i)) for i in range(12)]
    rows = [record("mixed", code, [(f"n = {2 ** 70}", "1")] + fine, "Count."), record("hopeless", code, [(f"n = {2 ** 70 + i}", "1") for i in range(12)], "Count.")]
    for part, some in (("train", rows), ("test", [])):
        (tmp_path / f"LeetCodeDataset-{part}.jsonl").write_text("\n".join(map(json.dumps, some)))
    bank.build(str(tmp_path))
    assert bank.get("mixed")["ntests"] == 12 and not bank.get("hopeless")


def test_line_ends_written_out_as_text_are_removed(filled):
    """32 texts of the dataset end their lines with a written-out \\r, which also hid their examples and constraints."""
    raw = "Take [nums].\\r\n\\r\n\\r\nExample 1:\\r\n\\r\nInput: k = 1\\r\nOutput: 2\\r\n \\r\nConstraints:\\r\n\\r\n1 <= k <= 104\\r"
    good = bank.tidy(bank.markdown("Two Sum", raw))
    assert "\\r" not in good and good.endswith("```text\nInput: k = 1\nOutput: 2\n```\n\n**Constraints:**\n\n- `1 <= k <= 10^4`")
    stored = "## Two Sum\n\nTake \\[nums\\].\\\\r\n\n\\\\r\n\nExample 1:\\\\r\n\n```text\nInput: k = 1\\r\nOutput: 2\\r\n \\r\nConstraints:\\r\n\\r\n1 <= k <= 104\\r\n```"
    with sqlite3.connect(bank.path()) as con:  # a bank built by an earlier version
        con.execute("UPDATE bank SET statement = ? WHERE slug = 'two-sum'", (stored,))
        bank.settle(con)
    assert bank.get("two-sum")["statement"] == good
