import time

import pytest
from PIL import Image

from api import auth, db, users
from ui import community, profile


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
    assert profile.save("alice1", "I like <b>graphs</b>").startswith("Saved")
    out = profile.page("alice1")
    assert "I like &lt;b&gt;graphs" in out
    assert "taken" in profile.save("bob2", "changed") and "changed" not in profile.page("alice1")
    assert "300" in profile.save("alice1", "x" * 301)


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


def test_only_admins_can_list_and_delete_posts(monkeypatch):
    for uid, title in ((1, "Spam <script>"), (2, "Good one")):
        db.execute("INSERT INTO community_solutions (slug, lang, user_id, created, title, notes, code) VALUES ('two-sum','java',?,0,?,'n','c')",
                   uid, title, shared=True)
    monkeypatch.delenv("ADMIN_EMAILS", raising=False)
    assert not community.is_admin() and community.admin_list("") == "" and "Only an admin" in community.admin_delete("1")
    monkeypatch.setenv("ADMIN_EMAILS", "someone@else.co, U1@x.co")
    assert community.is_admin()
    everything = community.admin_list("")
    assert "#1" in everything and "#2" in everything and "<script" not in everything and "u2@x.co" not in everything
    for filtered in ("2", "#2", "bob2", "good"):
        assert "#2" in community.admin_list(filtered) and "#1" not in community.admin_list(filtered), filtered
    users.current.set(2)
    assert not community.is_admin() and "Only an admin" in community.admin_delete("1")
    users.current.set(1)
    assert "Enter" in community.admin_delete("two; DROP TABLE users")
    assert community.admin_delete("2, #1, 99") == "Deleted 2 post(s). Not found: #99."
    assert "No posts" in community.admin_list("")


def test_the_numbers_on_a_profile_languages_rank_and_recent():
    profile._ranks.clear()
    submit(2, "Two Sum", "two-sum", "Accepted 3/3")
    submit(2, "Two Sum", "two-sum", "Accepted 3/3")  # solved once however often it is submitted
    submit(2, "Valid Anagram", "valid-anagram", "Wrong answer 1/3")
    got = profile.records(2)
    assert list(got["solved"]) == ["two-sum"] and got["attempting"] == 1 and got["languages"] == {"java": 1}
    assert sum(d.get("submissions", 0) for d in got["days"].values()) == 3 and any(b["name"] == "First solve" for b in got["badges"])
    out = profile.page("bob2")
    assert "Rank <b>1</b>" in out and "<b>3</b> submissions" in out and "Recent solved" in out and "First solve" in out
    assert "All submissions" not in out and "My solutions" not in out and "Recent activity" not in out  # only on your own page
    assert "Rank <b>2</b>" in profile.page("alice1") and "All submissions" in profile.page("alice1")


def test_following_and_views():
    assert profile.follow("bob2") is True and "<b>1</b> Followers" in profile.page("bob2") and "<b>1</b> Following" in profile.page("alice1")
    assert profile.follow("bob2") is False and "<b>0</b> Followers" in profile.page("bob2")
    assert profile.follow("alice1") is False and profile.follow("nobody9") is False  # not yourself, not a ghost
    for _ in range(3):
        profile.viewed("bob2")
    profile.viewed("alice1")  # your own visit is not a view
    assert "Views <b>1</b>" in profile.page("bob2") and "Views <b>0</b>" in profile.page("alice1")


def test_profile_details_are_escaped_and_links_cannot_go_anywhere_else():
    assert profile.save("alice1", "", "<i>Al</i>", "Acme <script>", "India", "Uni", "octo-cat", "al_1", "java, <b>x</b>").startswith("Saved")
    out = profile.page("alice1")
    assert "&lt;i&gt;Al" in out and "<script" not in out and "<b>x</b>" not in out
    assert 'href="https://github.com/octo-cat"' in out and 'href="https://www.linkedin.com/in/al_1"' in out
    for bad in ("javascript:alert(1)", "a/../b", 'x" onclick="y'):
        assert "letters" in profile.save("alice1", "", github=bad)
    assert "10 skills" in profile.save("alice1", "", skills=",".join("abcdefghijk"))


def test_a_profile_picture_is_stored_replaced_and_survives_cleanup(tmp_path, monkeypatch):
    def picture(color):
        path = tmp_path / f"{color}.png"
        Image.new("RGB", (600, 600), color).save(path)
        return str(path)

    def stored():
        return [r["id"] for r in db.query("SELECT id FROM community_images", shared=True)]

    assert profile.set_picture(picture("red")) == "Picture saved."
    first = stored()
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 2 * 86400)
    community._drop_unused(1)
    assert stored() == first and f"/community/image/{first[0]}" in profile.page("alice1")
    profile.set_picture(picture("blue"))
    assert len(stored()) == 1 and stored() != first  # the old one goes
    (tmp_path / "x.png").write_text("not a picture")
    assert "PNG" in profile.set_picture(str(tmp_path / "x.png"))
