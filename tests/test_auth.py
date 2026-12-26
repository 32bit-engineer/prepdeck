import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from api import auth, db, mailer, users
from ui import account

LATER = mailer.later  # conftest.py makes it send at once


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, template, **v: sent.append((to, template, v)) or True)
    auth._fails.clear()
    return sent


@pytest.fixture
def client(tmp_path, monkeypatch, mails):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "shared.db"))
    monkeypatch.setattr(auth, "hash_password", lambda p: "plain:" + p)  # bcrypt is slow on purpose; it has its own test
    monkeypatch.setattr(auth.bcrypt, "checkpw", lambda p, h: h.decode() == "plain:" + p.decode())
    who = Route("/who", lambda request: JSONResponse({"user": request.state.user, "ctx": users.current.get()}))
    return TestClient(Starlette(routes=[who, *account.routes], middleware=account.middleware), follow_redirects=False)


def signup(client, mails, email="a@b.co", password="correct horse", username="alice1"):
    assert client.post("/auth/register", json={"email": email, "password": password, "username": username}).status_code == 200
    return mails[-1][2]["code"]


def test_passwords_are_stored_as_real_bcrypt_hashes():
    h = auth.hash_password("secret-pass")
    assert h.startswith("$2") and "secret-pass" not in h
    assert auth.bcrypt.checkpw(b"secret-pass", h.encode()) and not auth.bcrypt.checkpw(b"nope", h.encode())


def test_jwt_expires_after_ten_minutes_and_rejects_tampering(client):
    token = auth.make_jwt({"id": 7, "email": "a@b.co"})
    claims = auth.read_jwt(token)
    assert claims["sub"] == "7" and claims["exp"] - claims["iat"] == 600
    old = auth.make_jwt({"id": 7, "email": "a@b.co"}, now=time.time() - 601)
    with pytest.raises(auth.AuthError, match="expired"):
        auth.read_jwt(old)
    head, body, sig = token.split(".")
    for bad in (f"{head}.{body}x.{sig}", f"{head}.{body}.{sig[:-2]}AA", "garbage", head + ".." + sig):
        with pytest.raises(auth.AuthError):
            auth.read_jwt(bad)
    none_alg = auth._b64(b'{"alg":"none","typ":"JWT"}')
    with pytest.raises(auth.AuthError):
        auth.read_jwt(f"{none_alg}.{body}.")


def test_signup_needs_the_emailed_code_then_signs_in_with_cookies(client, mails):
    assert client.get("/who").status_code == 401
    code = signup(client, mails)
    assert mails[-1][1] == "verify" and re.fullmatch(r"\d{6}", code)
    assert client.post("/auth/login", json={"email": "a@b.co", "password": "correct horse"}).status_code == 403  # not confirmed yet
    ok = client.post("/auth/verify", json={"email": "a@b.co", "code": code})
    assert ok.status_code == 200 and {"access_token", "refresh_token", "expires_in"} <= set(ok.json())
    assert client.get("/who").json()["user"] == 1 and client.get("/auth/me").json()["email"] == "a@b.co"
    assert [m[1] for m in mails] == ["verify", "welcome"]  # the 403 login did not mail again: a code had just gone out


def test_wrong_codes_lock_the_code_after_five_tries(client, mails):
    code = signup(client, mails)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert client.post("/auth/verify", json={"email": "a@b.co", "code": wrong}).json()["error"] == "That code is not right."
    assert client.post("/auth/verify", json={"email": "a@b.co", "code": code}).status_code == 429


def test_guesses_sent_at_the_same_time_are_counted_one_by_one(client, monkeypatch):
    monkeypatch.setattr(auth.bcrypt, "checkpw", lambda *a: time.sleep(0.01))
    guess = lambda _: client.post("/auth/login", json={"email": "a@b.co", "password": "wrong horse"}).status_code
    with ThreadPoolExecutor(20) as pool:
        assert sorted(pool.map(guess, range(20))) == [401] * 8 + [429] * 12


def test_a_new_code_is_not_sent_every_second_and_the_answer_is_the_same_for_everyone(client, mails):
    signup(client, mails)
    sent = len(mails)
    waiting, unknown = (client.post("/auth/resend", json={"email": e}) for e in ("a@b.co", "nobody@b.co"))
    assert (waiting.status_code, waiting.json()) == (unknown.status_code, unknown.json()) == (200, {"ok": True})
    assert len(mails) == sent


def test_registering_a_taken_email_says_the_same_thing_and_warns_the_owner(client, mails):
    client.post("/auth/verify", json={"email": "a@b.co", "code": signup(client, mails)})
    auth._fails.clear()
    r = client.post("/auth/register", json={"email": "A@B.co", "password": "another one", "username": "other1"})
    assert r.status_code == 200 and r.json() == {"ok": True} and mails[-1][1] == "already_registered"
    assert client.post("/auth/login", json={"email": "a@b.co", "password": "another one"}).status_code == 401  # password was not replaced


def test_password_rules_and_bad_email(client):
    for email, password in (("nope", "long enough"), ("a@b.co", "short"), ("a@b.co", "x" * 73)):
        assert client.post("/auth/register", json={"email": email, "password": password, "username": "alice1"}).status_code == 400
    assert client.post("/auth/register", content="email=a", headers={"content-type": "text/plain"}).status_code == 415


def sign_in(client, mails):
    client.post("/auth/verify", json={"email": "a@b.co", "code": signup(client, mails)})
    return client.post("/auth/login", json={"email": "a@b.co", "password": "correct horse"}).json()


def test_login_throttle(client, mails):
    sign_in(client, mails)
    for _ in range(8):
        assert client.post("/auth/login", json={"email": "a@b.co", "password": "wrong"}).status_code == 401
    assert client.post("/auth/login", json={"email": "a@b.co", "password": "correct horse"}).status_code == 429


def test_refresh_gives_a_new_jwt_and_keeps_the_refresh_token_and_its_expiry(client, mails, monkeypatch):
    first = sign_in(client, mails)
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 3600)
    second = client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]}).json()
    assert second["access_token"] != first["access_token"] and auth.read_jwt(second["access_token"])["exp"] - (now + 3600) > 590
    assert second["refresh_token"] == first["refresh_token"]
    assert abs(second["refresh_expires_in"] - (auth.REFRESH_TTL - 3600)) <= 2  # not a fresh day: still counted from sign-in


def test_two_tabs_refreshing_together_both_succeed(client, mails):
    first = sign_in(client, mails)
    assert client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code == 200
    assert client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code == 200


def test_an_expired_refresh_token_forces_logout_and_clears_cookies(client, mails, monkeypatch):
    sign_in(client, mails)
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + auth.REFRESH_TTL + 5)
    r = client.post("/auth/refresh")  # the browser sends the cookie, no body
    assert r.status_code == 401 and "ended" in r.json()["error"]
    assert "Max-Age=0" in r.headers["set-cookie"] and "li_access_80" in r.headers["set-cookie"]


def test_the_session_is_not_extended_by_using_it(client, mails, monkeypatch):
    first = sign_in(client, mails)
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + auth.REFRESH_TTL - 100)  # almost out of time
    assert client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code == 200
    monkeypatch.setattr(time, "time", lambda: now + auth.REFRESH_TTL + 100)  # a day after sign-in, however busy the session was
    assert client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code == 401


def test_the_gate_reissues_an_expired_jwt_from_the_refresh_cookie(client, mails, monkeypatch):
    sign_in(client, mails)
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 700)  # the JWT lapsed, the refresh token has most of its day left
    r = client.get("/who", headers={"accept": "text/html"})
    assert r.status_code == 200 and r.json() == {"user": 1, "ctx": 1}  # a page load or the event stream is not bounced to /login
    assert "li_access_80=" in r.headers["set-cookie"] and "Max-Age=600" in r.headers["set-cookie"]
    assert client.get("/who").status_code == 200  # and the new cookie works on its own
    monkeypatch.setattr(time, "time", lambda: now + auth.REFRESH_TTL + 5)  # past the refresh token's day: now it is a real logout
    client.cookies.delete("li_access_80", path="/")
    r = client.get("/who", headers={"accept": "text/html"})
    assert r.status_code == 307 and r.headers["location"].startswith("/login")
    assert client.get("/who").status_code == 401


def test_expired_access_token_without_a_refresh_cookie_is_refused_by_the_gate(client, mails, monkeypatch):
    tokens = sign_in(client, mails)
    client.cookies.clear()
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 601)
    assert client.get("/who", headers={"authorization": "Bearer " + tokens["access_token"]}).status_code == 401


def test_gate_redirects_pages_and_accepts_bearer_tokens(client, mails):
    r = client.get("/who", headers={"accept": "text/html"})
    assert r.status_code == 307 and r.headers["location"] == "/login?next=/who"
    assert client.get("/who?profile=a&b=//x", headers={"accept": "text/html"}).headers["location"] == "/login?next=/who%3Fprofile%3Da%26b%3D//x"
    tokens = sign_in(client, mails)
    client.cookies.clear()
    assert client.get("/who").status_code == 401
    assert client.get("/who", headers={"authorization": "Bearer " + tokens["access_token"]}).json() == {"user": 1, "ctx": 1}
    assert client.get("/login").status_code == 200 and client.get("/login").text.startswith("<!doctype html>")


def test_someone_signed_in_is_taken_to_next_by_the_page_that_checks_it(client, mails):
    sign_in(client, mails)
    r = client.get("/login", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/"
    for to in ("/?profile=a#profile", "//evil.example"):  # the server itself never redirects to what the address says
        r = client.get("/login", params={"next": to}, follow_redirects=False)
        assert r.status_code == 200 and "location" not in r.headers and r.text.startswith("<!doctype html>")


def test_gradio_can_start_its_queue_before_anyone_signs_in():
    # launch() calls startup-events itself; if the gate refused it, every event in the app would wait in the queue forever
    from starlette.testclient import TestClient as C

    app = Starlette(routes=[Route("/gradio_api/startup-events", lambda request: JSONResponse(True))], middleware=account.middleware)
    assert C(app).get("/gradio_api/startup-events").status_code == 200


def test_logout_ends_the_session(client, mails):
    tokens = sign_in(client, mails)
    assert client.post("/auth/logout").status_code == 200
    assert client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401


def test_another_website_cannot_sign_a_user_out(client, mails):
    tokens = sign_in(client, mails)
    for site in ("cross-site", "same-site"):
        assert client.post("/auth/logout", headers={"sec-fetch-site": site}).status_code == 403
    assert client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 200  # still signed in
    assert client.post("/auth/logout", headers={"sec-fetch-site": "same-origin"}).status_code == 200


def test_a_slow_mail_server_holds_up_nobody_and_gives_no_account_away(client, mails, monkeypatch):
    client.post("/auth/verify", json={"email": "a@b.co", "code": signup(client, mails)})
    auth._fails.clear()
    go, went = threading.Event(), []
    monkeypatch.setattr(mailer, "later", LATER)
    monkeypatch.setattr(mailer, "send", lambda to, template, **v: go.wait(20) and went.append((to, template)))
    try:
        start = time.time()
        for path, email in (("forgot", "a@b.co"), ("forgot", "nobody@b.co"), ("resend", "a@b.co")):
            assert client.post(f"/auth/{path}", json={"email": email}).json() == {"ok": True}
        assert client.post("/auth/login", json={"email": "a@b.co", "password": "correct horse"}).status_code == 200
        assert time.time() - start < 10 and not went  # none of them waited for the email, which is still on its way
    finally:
        go.set()
    mailer.queue.submit(lambda: None).result(20)
    assert went == [("a@b.co", "reset")]


def test_password_reset_signs_everyone_out(client, mails):
    tokens = sign_in(client, mails)
    auth._fails.clear()
    assert client.post("/auth/forgot", json={"email": "nobody@b.co"}).json() == {"ok": True}  # same answer for an unknown address
    assert not any(m[0] == "nobody@b.co" for m in mails)
    client.post("/auth/forgot", json={"email": "a@b.co"})
    assert mails[-1][1] == "reset"
    assert client.post("/auth/reset", json={"email": "a@b.co", "code": "000000x", "password": "brand new pw"}).status_code == 400
    r = client.post("/auth/reset", json={"email": "a@b.co", "code": mails[-1][2]["code"], "password": "brand new pw"})
    assert r.status_code == 200 and mails[-1][1] == "password_changed"
    assert client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    auth._fails.clear()
    assert client.post("/auth/login", json={"email": "a@b.co", "password": "brand new pw"}).status_code == 200


def test_each_account_gets_its_own_database_and_the_first_inherits_the_old_one(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.setattr(db, "DATA", tmp_path)
    old = db.add_problem("coding", "Arrays", "Easy", "Old", "s", "m")  # written before accounts existed, to the shared file
    db.execute("INSERT INTO users (email, pw_hash, verified, created) VALUES ('a@b.co', 'x', 1, 0)", shared=True)
    auth.start_space(1, inherit=True)
    auth.start_space(2)
    token = users.current.set(1)
    try:
        assert [p["id"] for p in db.query("SELECT id FROM problems")] == [old]
        assert db.query("SELECT COUNT(*) AS n FROM users")[0]["n"] == 0  # accounts are not copied into the user's file
        db.add_problem("coding", "Trees", "Easy", "Mine", "s", "m")
    finally:
        users.current.reset(token)
    token = users.current.set(2)
    try:
        assert db.query("SELECT id FROM problems") == []
    finally:
        users.current.reset(token)
    assert len(db.query("SELECT id FROM problems", shared=True)) == 1 and (db.server() or (tmp_path / "users" / "2.db").exists())
    db.set_setting("x", "shared", shared=True)
    token = users.current.set(2)
    try:
        assert db.get_setting("x", "none") == "none" and db.get_setting("x", "none", shared=True) == "shared"
    finally:
        users.current.reset(token)


def test_templates_render_and_escape(monkeypatch):
    from resources.emails import render

    subject, text, html = render("verify", code="123456", email="a@b.co")
    assert subject.startswith("123456") and "123456" in text and "letter-spacing" in html
    assert "&lt;b&gt;" in render("generic", subject="s", heading="<b>", body="x")[2]
    for name in ("login", "reset", "password_changed", "welcome", "already_registered"):
        subject, text, page = render(name, code="1", email="<i>@x.co")
        assert subject and "<i>" not in page and "{" not in text


def test_emails_have_the_colours_of_the_app_and_nothing_to_fetch():
    from resources.emails import TEMPLATES, render

    tokens = (account.ASSETS / "tokens.css").read_text()
    for name in TEMPLATES:
        page = render(name, code="1", email="a@b.co", subject="s", heading="h", body="b")[2]
        assert set(re.findall(r"#[0-9a-f]{6}\b", page)) <= set(re.findall(r"#[0-9a-f]{6}\b", tokens))
        assert not re.search(r"https?:|<img|<a |url\(", page)


def test_mailer_prints_instead_of_sending_without_smtp_host(monkeypatch, caplog):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    assert mailer.send_raw("a@b.co", "Subject", "Body") is False and "Body" in caplog.text


def test_mailer_speaks_smtp(monkeypatch):
    log = []

    class Fake:
        def __init__(self, host, port, timeout): log.append(("connect", host, port))
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self): log.append("starttls")
        def login(self, u, p): log.append(("login", u))
        def send_message(self, m): log.append(("send", m["To"], m["Subject"], m.get_body(("plain",)).get_content().strip(), m.get_body(("html",)) is not None))

    monkeypatch.setattr(mailer.smtplib, "SMTP", Fake)
    for k, v in {"SMTP_HOST": "smtp.test", "SMTP_PORT": "2525", "SMTP_USER": "u", "SMTP_PASSWORD": "p", "SMTP_FROM": "me@test"}.items():
        monkeypatch.setenv(k, v)
    assert mailer.send("a@b.co", "verify", code="654321") is True
    assert log[:3] == [("connect", "smtp.test", 2525), "starttls", ("login", "u")] and log[3][:2] == ("send", "a@b.co") and log[3][4]


@pytest.mark.parametrize("sender", ["me@probe.test", "Probeora <me@probe.test>"])
def test_an_email_has_the_headers_spam_filters_look_for(monkeypatch, sender):
    sent = []

    class Fake:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self): pass
        def send_message(self, m): sent.append(m)

    monkeypatch.setattr(mailer.smtplib, "SMTP", Fake)
    monkeypatch.delenv("SMTP_USER", raising=False)
    for k, v in {"SMTP_HOST": "smtp.test", "SMTP_PORT": "587", "SMTP_FROM": sender}.items():
        monkeypatch.setenv(k, v)
    mailer.send_raw("a@b.co", "One", "Body")
    mailer.send_raw("a@b.co", "Two", "Body")
    assert all(abs(m["Date"].datetime.timestamp() - time.time()) < 60 and m["Message-ID"].endswith("@probe.test>") for m in sent)
    assert sent[0]["Message-ID"] != sent[1]["Message-ID"]


def test_refresh_tokens_do_not_depend_on_the_jwt_secret(client, mails, monkeypatch):
    tokens = sign_in(client, mails)
    auth._secrets.clear()
    monkeypatch.setenv("JWT_SECRET", "a-new-secret")  # .env edited, or the stored key regenerated
    with pytest.raises(auth.AuthError):
        auth.read_jwt(tokens["access_token"])  # the old JWT no longer verifies ...
    assert auth.read_jwt(auth.refresh(tokens["refresh_token"])["access_token"])["email"] == "a@b.co"  # ... but nobody is signed out


def test_refresh_tokens_stored_by_earlier_versions_still_work(client, mails):
    tokens = sign_in(client, mails)
    db.execute("UPDATE refresh_tokens SET hash = ? WHERE hash = ?", auth._hash(tokens["refresh_token"]), auth._token_hash(tokens["refresh_token"]), shared=True)  # how they used to be stored
    assert auth.refresh(tokens["refresh_token"])["email"] == "a@b.co"
    auth.logout(tokens["refresh_token"])
    with pytest.raises(auth.AuthError):
        auth.refresh(tokens["refresh_token"])


def test_the_secret_is_created_once_and_kept(client, monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    auth._secrets.clear()
    first = auth.secret()
    auth._secrets.clear()
    assert auth.secret() == first == db.get_setting("jwt.secret", "", shared=True).encode()


@pytest.mark.sqlite
def test_a_token_carries_the_installation_and_other_installations_are_refused(client, mails, monkeypatch):
    tokens = sign_in(client, mails)
    assert auth.read_jwt(tokens["access_token"])["iss"] == auth.instance()
    monkeypatch.setattr(auth.db, "DATA", auth.db.DATA / "another-copy")
    with pytest.raises(auth.AuthError):
        auth.read_jwt(tokens["access_token"])


def test_cookies_are_named_after_the_port_and_secure_on_request(client, mails, monkeypatch):
    sign_in(client, mails)
    assert sorted(c.name for c in client.cookies.jar) == ["li_access_80", "li_refresh_80"]
    monkeypatch.setenv("COOKIE_SECURE", "1")  # behind an HTTPS proxy the app itself sees plain http
    r = client.post("/auth/login", json={"email": "a@b.co", "password": "correct horse"})
    assert all("Secure" in h for h in r.headers.get_list("set-cookie") if h.startswith("li_access_80"))


def test_a_busy_database_is_not_a_sign_out(client, mails, monkeypatch):
    sign_in(client, mails)
    client.cookies.delete("li_access_80")
    monkeypatch.setattr(auth, "refresh", lambda token: (_ for _ in ()).throw(db.Error("database is locked")))
    r = client.get("/who", headers={"accept": "text/html"})
    assert r.status_code == 503 and "location" not in r.headers  # try again, not /login


def test_responses_carry_security_headers(client):
    for path in ("/login", "/who", "/auth/me"):
        h = client.get(path).headers
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "SAMEORIGIN" and h["referrer-policy"] == "same-origin"
    assert "no-store" in client.get("/auth/me").headers["cache-control"]


def test_one_address_cannot_register_endless_accounts(client, mails, monkeypatch):
    monkeypatch.setenv("REGISTER_PER_IP_HOUR", "3")
    for n in range(3):
        assert client.post("/auth/register", json={"email": f"u{n}@b.co", "password": "correct horse", "username": f"user{n}"}).status_code == 200
    r = client.post("/auth/register", json={"email": "u9@b.co", "password": "correct horse", "username": "user9"})
    assert r.status_code == 429
    assert len(mails) == 3  # the fourth never reached the mailer


def test_behind_the_proxy_each_visitor_is_counted_by_their_own_address(client, mails, monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY", "1")
    monkeypatch.setenv("REGISTER_PER_IP_HOUR", "1")
    ok = lambda ip, n: client.post("/auth/register", json={"email": f"v{n}@b.co", "password": "correct horse", "username": f"v{n}name"}, headers={"X-Forwarded-For": ip}).status_code
    assert ok("203.0.113.5", 1) == 200
    assert ok("203.0.113.5", 2) == 429  # same visitor
    assert ok("198.51.100.7", 3) == 200  # a different visitor is not caught by it


def test_the_forwarded_address_is_ignored_unless_the_proxy_is_trusted(client, mails, monkeypatch):
    monkeypatch.delenv("TRUSTED_PROXY", raising=False)
    monkeypatch.setenv("REGISTER_PER_IP_HOUR", "1")
    post = lambda ip, n: client.post("/auth/register", json={"email": f"w{n}@b.co", "password": "correct horse", "username": f"w{n}name"}, headers={"X-Forwarded-For": ip}).status_code
    assert post("203.0.113.5", 1) == 200
    assert post("198.51.100.7", 2) == 429  # a spoofed header does not buy a fresh allowance


def test_a_username_is_required_letters_and_digits_and_unique(client, mails):
    for bad in (None, "", "ab", "has space", "under_score", "<b>x</b>", "a" * 21, "éé1"):
        r = client.post("/auth/register", json={"email": "a@b.co", "password": "long enough", "username": bad})
        assert r.status_code == 400, bad
    client.post("/auth/verify", json={"email": "a@b.co", "code": signup(client, mails)})
    assert client.get("/auth/me").json()["username"] == "alice1"
    auth._fails.clear()
    r = client.post("/auth/register", json={"email": "c@d.co", "password": "long enough", "username": "ALICE1"})
    assert r.status_code == 409 and "taken" in r.json()["error"]


def test_an_account_that_never_confirms_does_not_keep_a_username(client, mails):
    signup(client, mails, email="squat@b.co", username="bob")
    client.post("/auth/verify", json={"email": "a@b.co", "code": signup(client, mails, username="Bob")})
    assert client.get("/auth/me").json()["username"] == "Bob"


def test_an_existing_account_chooses_its_username_once(client, mails):
    sign_in(client, mails)
    db.execute("UPDATE users SET username = ''", shared=True)  # as accounts made before usernames are
    assert client.get("/auth/me").json()["username"] == ""
    assert client.post("/auth/username", json={"username": "no way"}).status_code == 400
    assert client.post("/auth/username", content="username=abc", headers={"content-type": "text/plain"}).status_code == 415
    assert client.post("/auth/username", json={"username": "carol9"}).json() == {"username": "carol9"}
    assert client.post("/auth/username", json={"username": "another"}).status_code == 409
    client.cookies.clear()
    assert client.post("/auth/username", json={"username": "mallory"}).status_code == 401


def test_signing_up_again_within_a_minute_reaches_the_code_form(client, mails):
    for name in ("firstname", "fixedname"):
        assert client.post("/auth/register", json={"email": "a@b.co", "password": "correct horse", "username": name}).status_code == 200
    assert len(mails) == 1  # the code that was already sent still works
    code = mails[0][2]["code"] if isinstance(mails[0][2], dict) else mails[0][2]
    assert client.post("/auth/verify", json={"email": "a@b.co", "code": code}).status_code == 200


def test_unknown_addresses_get_a_page_for_people_and_json_for_scripts():
    app = Starlette(exception_handlers={404: account.not_found})
    c = TestClient(app)
    page = c.get("/nope", headers={"accept": "text/html"})
    assert page.status_code == 404 and "does not exist" in page.text and "/#dashboard" in page.text
    assert c.get("/nope").json() == {"detail": "Not Found"}
