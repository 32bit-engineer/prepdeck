import time

import pytest
from PIL import Image

from api import auth, db, users
from ui import achievements, admin, community, profile


@pytest.fixture(autouse=True)
def two_users(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.setattr(db, "DATA", tmp_path)
    for uid, name in ((1, "alice1"), (2, "bob2")):
        db.execute("INSERT INTO users (id, email, pw_hash, verified, created, username) VALUES (?,?,'x',1,?,?)",
                   uid, f"u{uid}@x.co", time.time(), name, shared=True)
    token = users.current.set(1)
    yield
    users.current.reset(token)


def submit(user, title, slug, verdict, code="SECRET_CODE"):
    token = users.current.set(user)
    try:
        pid = db.add_problem("coding", "Arrays", "Easy", f"## {title}", "", "m")
        db.execute("UPDATE problems SET bank_slug = ? WHERE id = ?", slug, pid)
        db.add_submission(db.add_attempt(pid, "m", "practice"), code, verdict, "java")
    finally:
        users.current.reset(token)


def test_a_username_can_be_changed_once_in_30_days(monkeypatch):
    assert auth.change_username(1, "alice1") == "alice1"  # unchanged: does not start the clock
    assert auth.change_username(1, "carol") == "carol"
    with pytest.raises(auth.AuthError, match="30 days"):
        auth.change_username(1, "dave")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 31 * 86400)
    with pytest.raises(auth.AuthError, match="taken"):
        auth.change_username(1, "BOB2")
    with pytest.raises(auth.AuthError, match="letters and digits"):
        auth.change_username(1, "no way")
    assert auth.change_username(1, "dave") == "dave"  # a refused change does not count against you


def test_others_see_what_you_solved_but_never_your_code_email_or_private_problems():
    submit(2, "Two Sum", "two-sum", "Accepted 3/3")
    submit(2, "Valid Anagram", "valid-anagram", "Wrong answer 1/3")
    submit(2, "My resume project", "", "Accepted 1/1")
    out = profile.page("BOB2")
    assert "bob2" in out and "Two Sum" in out
    assert "Valid Anagram" not in out and "My resume project" not in out and "SECRET_CODE" not in out and "u2@x.co" not in out
    assert users.current.get() == 1  # reading someone's page leaves you as yourself
    assert "No one" in profile.page("nobody9") and "No one" in profile.page("")


def test_saving_your_profile():
    assert profile.save("alice1", "I like <b>graphs</b>", github="https://github.com/alice?tab=x", linkedin="www.linkedin.com/in/al-ice/") == {}
    out = profile.page("alice1")
    assert "I like &lt;b&gt;graphs" in out
    assert 'href="https://github.com/alice"' in out and "/in/al-ice" in out  # a pasted address is fine
    assert "taken" in profile.save("bob2", "changed")["username"] and "changed" not in profile.page("alice1")
    wrong = profile.save("alice1", "x" * 301, name="W" * 80, github="javascript:alert(1)", skills="ok, " + "y" * 40)
    assert set(wrong) == {"about", "name", "github", "skills"} and "300" in wrong["about"]


def grade(user, type_, title, *scores):
    token = users.current.set(user)
    try:
        pid = db.add_problem(type_, "T", "Medium", f"## {title}", "", "m")
        for s in scores:
            db.finish_attempt(db.add_attempt(pid, "m"), "feedback", s)
    finally:
        users.current.reset(token)


def test_your_rounds_are_yours_alone():
    grade(1, "lld", "Parking lot", 2, 5), grade(1, "coding", "Merge", 4)
    grade(2, "lld", "Secret grade", 1)
    mine = profile.page("alice1")
    assert "Rounds" in mine and "Last scores: 2, 5" in mine and "<u>3.5</u>" in mine and "Getting there" in mine and "Parking lot" in mine and "Not tried" in mine
    theirs = profile.page("bob2")
    assert "Rounds" not in theirs and "Secret grade" not in theirs and "/5" not in theirs and "Latest" not in theirs


def test_people_are_found_by_username_and_ranked():
    submit(2, "Two Sum", "two-sum", "Accepted 3/3")
    profile._ranks.clear()
    everyone = achievements.people_html()
    assert everyone.index("bob2") < everyone.index("alice1") and "@x.co" not in everyone and ">You<" in everyone
    assert "bob2" in achievements.people_html("OB") and "bob2" not in achievements.people_html("b%2") and "2 letters" in achievements.people_html("b")
    assert "Unfollow" not in everyone and profile.follow("bob2") and "Unfollow" in achievements.people_html()
    users.current.set(users.GUEST + "a" * 32)
    assert "bob2" not in achievements.people_html() and "Sign in" in achievements.people_html()


def test_a_name_you_give_up_stays_yours(monkeypatch):
    auth.change_username(1, "carol")
    with pytest.raises(auth.AuthError, match="taken"):
        auth.claim_username(2, "ALICE1")  # choosing it
    with pytest.raises(auth.AuthError, match="taken"):
        auth.change_username(2, "alice1")  # renaming to it
    with pytest.raises(auth.AuthError, match="taken"):
        auth.register("new@x.co", "long enough", "alice1")  # signing up with it
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 31 * 86400)
    assert auth.change_username(1, "alice1") == "alice1"  # but you can go back
    with pytest.raises(auth.AuthError, match="taken"):
        auth.claim_username(2, "carol")  # and the one in between is held too


@pytest.fixture
def posts(monkeypatch):
    for name in ("ADMIN_EMAIL", "ADMIN_EMAILS", "ADMIN_PASSWORD", "ADMIN_USERNAME"):
        monkeypatch.delenv(name, raising=False)
    for uid, title in ((1, "Spam <script>"), (2, "Good one")):
        db.execute("INSERT INTO community_solutions (slug, lang, user_id, created, title, notes, code) VALUES ('two-sum','java',?,0,?,'n','c')", uid, title, shared=True)


def test_everyone_else_is_refused_every_admin_action(posts, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "U1@x.co")
    submit(2, "Two Sum", "two-sum", "Accepted")
    for who in (2, None):
        users.current.set(who)
        assert not auth.is_admin()
        assert admin.people() == [] and admin.activity(1) == "" and community.admin_posts("") == [] and community.admin_post(1) is None
        assert "Only an admin" in community.admin_edit(1, "x", "y") and "Only an admin" in community.admin_delete(1)
        assert "for the admin account" in admin.refresh("", "")[0]
    assert db.query("SELECT COUNT(*) AS n FROM community_solutions WHERE title = 'Spam <script>'", shared=True)[0]["n"] == 1


def test_an_admin_sees_activity_and_moderates_posts(posts, monkeypatch):
    submit(2, "Two Sum <b>", "two-sum", "Accepted")
    monkeypatch.setenv("ADMIN_EMAILS", "someone@else.co, U1@x.co")
    assert auth.is_admin()
    bob = next(r for r in admin.people("bob") if r["id"] == 2)
    assert (bob["solved"], bob["submissions"], bob["practice"], bob["posts"]) == (1, 1, 1, 1) and users.current.get() == 1
    page = admin.activity(2)
    assert "Two Sum &lt;b&gt;" in page and "SECRET_CODE" not in page
    for search in ("2", "#2", "bob2", "good"):
        assert [r["id"] for r in community.admin_posts(search)] == [2], search
    assert "saved" in community.admin_edit(2, "Better", "words") and community.admin_post(2) == ("Better", "words")
    assert "needs 1 to" in community.admin_edit(2, "", "words")
    assert "no longer exists" in community.admin_delete("two; DROP TABLE users") and "deleted" in community.admin_delete(1)
    assert [r["id"] for r in community.admin_posts("")] == [2]


def test_the_admin_account_comes_from_the_settings(posts, monkeypatch, caplog):
    auth.ensure_admin()  # nothing set: nothing happens
    monkeypatch.setenv("ADMIN_EMAIL", "Boss@x.co")
    monkeypatch.setenv("ADMIN_PASSWORD", "too short")
    auth.ensure_admin()  # logged, never fatal: the site still starts
    assert "12 characters" in caplog.text and not db.query("SELECT * FROM users WHERE email = 'boss@x.co'", shared=True)
    monkeypatch.setenv("ADMIN_PASSWORD", "Quite-a-long-one-1")
    auth.ensure_admin(), auth.ensure_admin()
    row, = db.query("SELECT * FROM users WHERE email = 'boss@x.co'", shared=True)
    assert row["verified"] and row["username"] == "admin" and "Quite" not in row["pw_hash"] and auth.is_admin(row["id"])
    old = auth.login("boss@x.co", "Quite-a-long-one-1")
    monkeypatch.setenv("ADMIN_PASSWORD", "Another-long-one-2")
    auth.ensure_admin()
    with pytest.raises(auth.AuthError):
        auth.login("boss@x.co", "Quite-a-long-one-1")
    with pytest.raises(auth.AuthError):
        auth.refresh(old["refresh_token"])  # every device that used the old password is signed out


def test_the_year_of_activity_is_yours_and_counts_today():
    import datetime as dt
    submit(1, "Two Sum", "two-sum", "Accepted 3/3")
    mine = profile.page("alice1")
    assert "1 active day in the last year" in mine and mine.count("<i data-n=") == 52 * 7 + dt.date.today().weekday() + 1 and mine.count('data-n="0"') == mine.count("<i data-n=") - 1
    assert "active day" not in profile.page("bob2") and "Streak" not in profile.page("bob2")
