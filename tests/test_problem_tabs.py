import io
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from api import db, runlang, users
from ui import coding, community, problem_tabs


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(problem_tabs.models, "grader_for", lambda s: "g")


@pytest.mark.parametrize("output, verdict", [
    ("3/3 tests passed", "Accepted 3/3"),
    ("FAIL  Test 1\n2/3 tests passed", "Wrong answer 2/3"),
    ("ERROR  Test 1\njava.lang.ArithmeticException\n2/3 tests passed", "Runtime error 2/3"),
    ("ERROR  Test 1\njava.lang.OutOfMemoryError: Java heap space\n0/1 tests passed", "Memory limit exceeded 0/1"),
    ("TIMEOUT  Test 1  f()\n      took longer than 3s.", "Time limit exceeded"),
    ("Compilation failed\n\nx", "Compile error"),
    ("The code runner is not reachable right now.", ""),
])
def test_verdicts(output, verdict):
    assert coding.verdict_of(output) == verdict


@pytest.mark.parametrize("lang, code, verdict", [
    ("python", "class Solution:\n    def f(self, x):\n        return [0,1\n", "Compile error"),
    ("python", "class Solution:\n  def f(self, x):\n      a = 1\n    return x\n", "Compile error"),
    ("python", "y = missing\nclass Solution:\n    def f(self, x):\n        return x\n", "Runtime error"),
    ("javascript", "class Solution { f(x) { return [0,1 }", "Compile error"),
    ("javascript", "missing(); class Solution { f(x) { return x } }", "Runtime error"),
])
def test_code_that_fails_before_any_test_gets_a_verdict(lang, code, verdict):
    assert coding.verdict_of(runlang.run_tests(code, "f(1) => 1", lang)) == verdict
    assert coding.verdict_of("ERROR  Solution has no method twoSum.") == "Runtime error"


def test_submissions_list_every_attempt_and_escape_the_code():
    pid = db.add_problem("coding", "Arrays", "Easy", "## Sum", "", "m")
    db.add_submission(db.add_attempt(pid, "m"), "<script>1</script>", "Wrong answer 0/1", "java")
    second = db.add_attempt(pid, "m")
    db.add_submission(second, "x = 1", "Accepted 1/1", "python")
    db.add_submission(second, "chat snapshot")  # not judged, so not a submission
    out = problem_tabs.submissions_html({"problem_id": pid})
    assert "2 submissions" in out and out.index("Accepted") < out.index("Wrong answer")
    assert "<script>" not in out and "&lt;" in out and "chat snapshot" not in out and 'class="hl"' in out


def test_solutions_are_refused_in_an_interview_and_written_once_in_practice():
    pid = db.add_problem("coding", "Arrays", "Easy", "## Sum", "", "m")
    calls = []
    llm = SimpleNamespace(get_text=lambda *a, **k: calls.append(1) or iter(["### Brute", " force"]))
    router = SimpleNamespace(get=lambda spec: llm)
    interview = {"problem_id": pid, "mode": "interview", "model": "m"}
    assert "hidden during an interview" in "".join(problem_tabs.solutions(interview, "java", router)) and not calls
    practice = {**interview, "mode": "practice"}
    assert "<h3>Brute force</h3>" in list(problem_tabs.solutions(practice, "java", router))[-1]
    assert "Brute force" in "".join(problem_tabs.solutions(practice, "java", router)) and len(calls) == 1


def test_solutions_are_kept_only_once_the_optimal_one_passes():
    pid = db.add_problem("coding", "Arrays", "Easy", "## Sum", "", "m")
    ctx = {"problem_id": pid, "mode": "practice", "model": "m"}
    editorial = "### Brute\n\n```java\nslow\n```\n\n### Best\n\n```java\n{}\n```\n"
    replies = iter([editorial.format("bug"), editorial.format("good")])
    router = SimpleNamespace(get=lambda spec: SimpleNamespace(get_text=lambda *a, **k: iter([next(replies)])))
    judge = lambda code: {"slow\n": ("Time limit exceeded", ""), "bug\n": ("Wrong answer 1/2", "FAIL"), "good\n": ("Accepted 2/2", "")}[code]
    shown = list(problem_tabs.solutions(ctx, "java", router, "class Solution {}", judge))
    assert not any("bug" in s for s in shown)  # a failing optimal solution is never shown
    assert "Passes all tests" in shown[-1] and "Time limit exceeded" in shown[-1]  # the slow one stays, labelled

    other = db.add_problem("coding", "Arrays", "Easy", "## Max", "", "m")
    router = SimpleNamespace(get=lambda spec: SimpleNamespace(get_text=lambda *a, **k: iter([editorial.format("bug")])))
    last = list(problem_tabs.solutions({**ctx, "problem_id": other}, "java", router, "", judge))[-1]
    assert "could not write" in last and not db.query("SELECT 1 FROM solutions WHERE problem_id = ?", other)


def test_the_judge_runs_real_code():
    pid = db.add_problem("coding", "Arrays", "Easy", "## Add", "", "m")
    db.save_tests(pid, "add(1, 2) => 3")
    judge = coding.solution_judge({"problem_id": pid}, "java")
    assert judge("class Solution { int add(int a, int b) { return a + b; } }")[0] == "Accepted 1/1"
    assert judge("class Solution { int add(int a, int b) { return 0; } }")[0] == "Wrong answer 0/1"
    assert coding.solution_judge({"problem_id": pid}, "python") is None


def test_bank_solutions_are_shared_between_users_and_own_problems_are_not(tmp_path, monkeypatch):
    calls = []
    llm = SimpleNamespace(get_text=lambda *a, **k: calls.append(1) or iter(["### Best\n\n```java\nclass Solution {}\n```\n"]))
    router = SimpleNamespace(get=lambda spec: llm)
    judge = lambda code: ("Accepted 1/1", "")
    monkeypatch.delenv("DB_PATH")
    monkeypatch.setattr(db, "DATA", tmp_path)

    def ask(user, slug):
        token = users.current.set(user)
        try:
            pid = db.add_problem("coding", "Arrays", "Easy", "## Sum", "", "m")
            db.execute("UPDATE problems SET bank_slug = ? WHERE id = ?", slug, pid)
            return list(problem_tabs.solutions({"problem_id": pid, "mode": "practice", "model": "m"}, "java", router, "", judge))[-1]
        finally:
            users.current.reset(token)

    assert "Best" in ask(1, "no-article") and "Best" in ask(2, "no-article") and len(calls) == 1
    ask(1, "")
    ask(2, "")
    assert len(calls) == 3


def test_community_posts_are_shared_only_when_they_pass_and_can_be_edited_and_deleted(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH")
    monkeypatch.setattr(db, "DATA", tmp_path)
    for uid, name in ((1, "alice1"), (2, "bob2"), (3, "")):
        db.execute("INSERT INTO users (id, email, pw_hash, verified, created, username) VALUES (?,?,'x',1,0,?)", uid, f"u{uid}@x.co", name, shared=True)
    judged = []
    good = lambda c: judged.append(c) or ("Accepted 1/1", "")
    bad = lambda c: ("Wrong answer 0/1", "")

    def as_user(user, mode="practice"):
        users.current.set(user)
        pid = db.add_problem("coding", "Arrays", "Easy", "## Sum", "", "m")
        db.execute("UPDATE problems SET bank_slug = 'two-sum' WHERE id = ?", pid)
        return {"problem_id": pid, "mode": mode}

    token = users.current.set(None)
    try:
        fence = lambda code: f"```java\n{code}\n```"
        assert "username" in community.publish(as_user(3), "java", "t", fence("x"), good)
        one = as_user(1)
        assert "Not shared" in community.publish(one, "java", "t", fence("x"), bad) and community.mine(one, "java") is None
        assert "code block" in community.publish(one, "java", "t", "no code, or ```python\nx\n```", good)
        assert community.publish(one, "java", "<b>mine</b>", "first\n\n" + fence("int a;"), good).startswith("Shared")
        two = as_user(2)
        out = community.listing(two, "java")
        assert "alice1" in out and "u1@x.co" not in out and "<b>mine" not in out
        community.delete(two, "java")  # somebody else's stays
        assert "alice1" in community.listing(two, "java")
        assert community.listing({**two, "mode": "interview"}, "java") == ""

        one = as_user(1)
        before, judged[:] = community.mine(one, "java")["created"], []
        assert community.publish(one, "java", "new title", "second\n\n" + fence("int a;"), bad).startswith("Saved")  # same code: not judged again
        assert not judged and community.mine(one, "java")["created"] == before and community.mine(one, "java")["body"].startswith("second")
        assert "Not shared" in community.publish(one, "java", "new title", fence("int b;"), bad)
        assert community.mine(one, "java")["code"] == "int a;"
        # of several blocks, any one passing is enough, and the full solution is tried first
        only_full = lambda c: ("Accepted 1/1", "") if c == "full" else ("Compile error", "")
        assert community.publish(one, "java", "t", fence("full") + "\n\n" + fence("snippet"), only_full).startswith("Saved")
        assert community.mine(one, "java")["code"] == "full"
        community.delete(one, "java")
        assert "Nobody" in community.listing(one, "java")
        # a post from before the code moved into the text still shows it
        db.execute("INSERT INTO community_solutions (slug, lang, user_id, created, title, notes, code) VALUES ('two-sum','java',1,0,'old','words','int z;')", shared=True)
        assert community.mine(one, "java")["body"] == "words\n\n```java\nint z;\n```\n"
    finally:
        users.current.reset(token)


def test_posts_keep_formatting_but_cannot_run_code_or_call_other_sites():
    ours = "/community/image/" + "a" * 32
    out = community.render(
        "**bold**\n\n- one\n\n```java\nint x;\n```\n\n[site](https://example.com) ![mine](" + ours + ")\n\n"
        "<script>a</script> ![track](https://evil.example/p.png) ![rel](/auth/me) [js](javascript:alert(1)) [local](/auth/logout)")
    assert "<strong>bold</strong>" in out and "<li>one</li>" in out and 'class="hl"' in out
    assert 'href="https://example.com"' in out and 'rel="noopener noreferrer nofollow ugc"' in out and 'target="_blank"' in out
    assert f'src="{ours}"' in out and out.count("<img") == 1
    assert "<script" not in out and "evil.example/p.png" not in out and 'href="javascript' not in out and 'href="/auth' not in out


def test_checklists_tables_and_the_starting_text():
    out = community.render("- [ ] todo\n- [x] done\n\n| a | b |\n|---|---|\n| 1 | 2 |")
    assert "disabled> todo" in out and "disabled checked> done" in out and "<table>" in out
    assert community.code_blocks(community.template("java", "class Solution {}\n"), "java") == ["class Solution {}"]


def test_images_are_re_encoded_limited_and_cleaned_up(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "one.db"))
    buf = io.BytesIO()
    exif = Image.Exif()
    exif[0x010E] = "secret place"
    Image.new("RGB", (3000, 20), "red").save(buf, "JPEG", exif=exif)
    url = community.save_image(1, buf.getvalue())
    mime, data = community.load_image(url.rsplit("/", 1)[1])
    assert mime == "image/jpeg" and b"secret place" not in data and Image.open(io.BytesIO(data)).width == 1600
    for junk in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"not a picture", b""):
        with pytest.raises(ValueError):
            community.save_image(1, junk)
    assert community.load_image("nope") is None
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 2 * 86400)
    community.save_image(1, buf.getvalue())  # the day-old one that no post uses goes
    assert community.load_image(url.rsplit("/", 1)[1]) is None


def test_the_build_round_has_no_submit_button_to_name():
    assert "Press Run" in problem_tabs.submissions_html({"problem_id": 1, "type": "ade", "mode": "interview"})
    assert "not kept" in problem_tabs.submissions_html({"problem_id": 1, "type": "ade", "mode": "practice"})
    assert "Press Submit" in problem_tabs.submissions_html({"problem_id": 1, "type": "coding"})
