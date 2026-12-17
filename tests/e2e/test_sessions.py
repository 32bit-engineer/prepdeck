"""Staying signed in, end to end: real servers, a browser-style cookie jar, and real waiting for tokens to expire.
A and B run side by side on localhost with the same JWT secret; A's JWT lives 3 s and its refresh token 2 minutes; C's refresh token lives 7 s."""

import concurrent.futures
import time

import httpx

from tests.e2e.harness import PAGE, browser, sign_in


JAR_HOST = "localhost.local"  # how Python's cookie jar files cookies the server set for "localhost"


def cookie_names(client):
    return sorted(c.name for c in client.cookies.jar)


def test_signing_in_sets_httponly_cookies_named_after_the_port(servers):
    a = servers["a"]
    with browser() as c:
        r = c.post(a.url + "/auth/login", json={"email": "a@example.test", "password": "Correct-horse-9"})
        assert cookie_names(c) == [f"li_access_{a.port}", f"li_refresh_{a.port}"]
        mine = [h for h in r.headers.get_list("set-cookie") if h.startswith(("li_access_", "li_refresh_"))]
        assert len(mine) == 2
        for header in mine:
            assert "HttpOnly" in header and "SameSite=lax" in header and "Path=/" in header
        assert "refresh_token" in r.json() and c.get(a.url + "/", headers=PAGE).status_code == 200


def test_an_expired_jwt_is_replaced_on_the_same_request_for_pages_and_api_calls(servers):
    a = servers["a"]
    with browser() as c:
        sign_in(c, a, "a@example.test")
        time.sleep(a.access + 1)  # the browser would have dropped the 3-second access cookie by now
        c.cookies.delete(f"li_access_{a.port}")
        page = c.get(a.url + "/", headers=PAGE)
        assert page.status_code == 200 and f"li_access_{a.port}=" in page.headers["set-cookie"]  # not bounced to /login, and given a new JWT
        c.cookies.delete(f"li_access_{a.port}")
        assert c.get(a.url + "/config").status_code == 200  # Gradio's own endpoints go through the same gate
        c.cookies.delete(f"li_access_{a.port}")
        assert c.post(a.url + "/queue/join", json={}).status_code not in (301, 302, 303, 307, 401)  # an event started with only the refresh cookie


def test_an_expired_jwt_cookie_that_the_browser_still_sends_is_replaced_too(servers):
    a = servers["a"]
    with browser() as c:
        sign_in(c, a, "a@example.test")
        stale = c.cookies.get(f"li_access_{a.port}")
        time.sleep(a.access + 1)
        c.cookies.set(f"li_access_{a.port}", stale, domain=JAR_HOST)  # a lapsed token is present, not just missing
        assert c.get(a.url + "/", headers=PAGE).status_code == 200


def test_many_requests_at_the_moment_the_jwt_lapses_all_succeed(servers):
    a = servers["a"]
    with browser() as c:
        sign_in(c, a, "a@example.test")
        c.cookies.delete(f"li_access_{a.port}")
        with concurrent.futures.ThreadPoolExecutor(24) as pool:
            codes = list(pool.map(lambda _: httpx.get(a.url + "/auth/me", cookies=dict(c.cookies), timeout=15).status_code, range(24)))
        assert codes == [401] * 24  # /auth/me is the one page-less probe that does not re-issue: it says "refresh me"
        with concurrent.futures.ThreadPoolExecutor(24) as pool:
            codes = list(pool.map(lambda _: httpx.get(a.url + "/", headers=PAGE, cookies=dict(c.cookies), timeout=30).status_code, range(24)))
        assert codes == [200] * 24  # a page load fans out into dozens of requests at once, each of which may need a new JWT


def test_the_refresh_endpoint_keeps_the_original_expiry(servers):
    a = servers["a"]
    with browser() as c:
        first = sign_in(c, a, "a@example.test")
        time.sleep(2)
        again = c.post(a.url + "/auth/refresh").json()
        assert again["refresh_token"] == first["refresh_token"] and again["refresh_expires_in"] <= first["refresh_expires_in"] - 1  # never extended


def test_signing_in_to_another_copy_on_the_same_host_does_not_sign_you_out(servers):
    a, b = servers["a"], servers["b"]
    with browser() as c:  # one jar for both, as a browser keeps one set of cookies per host
        sign_in(c, a, "a@example.test")
        sign_in(c, b, "b@example.test")
        assert len(cookie_names(c)) == 4
        time.sleep(a.access + 1)
        c.cookies.delete(f"li_access_{a.port}")
        c.cookies.delete(f"li_access_{b.port}")
        assert c.get(a.url + "/", headers=PAGE).status_code == 200  # this was a forced logout before the cookies carried the port
        assert c.get(b.url + "/", headers=PAGE).status_code == 200
        assert c.get(a.url + "/auth/refresh") is not None


def test_a_token_from_another_copy_is_refused_even_with_the_same_secret(servers):
    a, b = servers["a"], servers["b"]
    with browser() as ca, browser() as cb:
        token = sign_in(ca, a, "a@example.test")["access_token"]
        sign_in(cb, b, "b@example.test")
        assert httpx.get(b.url + "/auth/me", headers={"authorization": "Bearer " + token}).status_code == 401
        assert httpx.get(a.url + "/auth/me", headers={"authorization": "Bearer " + token}).status_code == 200


def test_sign_out_ends_the_session_everywhere_it_was_used(servers):
    a = servers["a"]
    with browser() as c, browser() as other:
        tokens = sign_in(c, a, "a@example.test")
        other.cookies.set(f"li_refresh_{a.port}", tokens["refresh_token"], domain=JAR_HOST)
        assert other.get(a.url + "/", headers=PAGE).status_code == 200
        assert c.post(a.url + "/auth/logout").status_code == 200
        assert cookie_names(c) == []
        assert c.get(a.url + "/", headers=PAGE).status_code == 307
        time.sleep(a.access + 1)  # a JWT already handed out stays good until it lapses (10 minutes in real use), then nothing can renew it
        other.cookies.delete(f"li_access_{a.port}")
        assert other.get(a.url + "/", headers=PAGE).status_code == 307  # the refresh token itself is gone, not just this browser's copy
        assert httpx.post(a.url + "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401


def test_when_the_refresh_token_expires_the_user_is_signed_out_for_real(servers):
    c_server = servers["c"]  # 2 s JWT, 7 s refresh token
    with browser() as c:
        sign_in(c, c_server, "c@example.test")
        time.sleep(3)
        c.cookies.delete(f"li_access_{c_server.port}")
        assert c.get(c_server.url + "/", headers=PAGE).status_code == 200  # JWT lapsed, refresh token alive: still in
        time.sleep(6)
        c.cookies.delete(f"li_access_{c_server.port}")
        r = c.get(c_server.url + "/", headers=PAGE)
        assert r.status_code == 307 and r.headers["location"].startswith("/login")  # the refresh token's time is up: a real logout
        assert c.get(c_server.url + "/config").status_code == 401
        assert c.post(c_server.url + "/auth/refresh").status_code == 401


def test_a_restart_of_the_server_keeps_everyone_signed_in(servers):
    a = servers["a"]  # hot reload restarts the server on every code change
    with browser() as c:
        sign_in(c, a, "a@example.test")
        a.restart()
        assert c.get(a.url + "/", headers=PAGE).status_code == 200
        time.sleep(a.access + 1)
        c.cookies.delete(f"li_access_{a.port}")
        assert c.get(a.url + "/", headers=PAGE).status_code == 200


def test_changing_the_jwt_secret_does_not_sign_anyone_out(servers):
    a = servers["a"]
    with browser() as c:
        sign_in(c, a, "a@example.test")
        a.restart(secret="a-completely-different-secret")  # edited .env, or the stored key was regenerated
        r = c.get(a.url + "/", headers=PAGE)
        assert r.status_code == 200  # the old JWT no longer verifies, but the refresh token still works and issues a new one
        assert f"li_access_{a.port}=" in r.headers["set-cookie"]
        a.restart(secret="e2e-shared-secret")


def test_the_generated_secret_survives_restarts_and_concurrent_first_use(servers):
    d = servers["d"]  # no JWT_SECRET: the key is created on first use and stored
    with concurrent.futures.ThreadPoolExecutor(12) as pool:  # a fresh server, a dozen sign-ins at once: they must all agree on one key
        tokens = list(pool.map(lambda _: httpx.post(d.url + "/auth/login", json={"email": "d@example.test", "password": "Correct-horse-9"}, timeout=30).json()["access_token"], range(12)))
    assert all(httpx.get(d.url + "/auth/me", headers={"authorization": "Bearer " + t}).status_code == 200 for t in tokens)
    d.restart()
    assert all(httpx.get(d.url + "/auth/me", headers={"authorization": "Bearer " + t}).status_code == 200 for t in tokens)


def test_cookies_split_over_several_headers_still_work(servers):
    a = servers["a"]  # HTTP/2 clients and proxies send each cookie in a header of its own
    with browser() as c:
        tokens = sign_in(c, a, "a@example.test")
        request = httpx.Request("GET", a.url + "/", headers=[("accept", "text/html"), ("cookie", "theme=dark"), ("cookie", f"li_refresh_{a.port}={tokens['refresh_token']}")])
        assert httpx.Client(follow_redirects=False).send(request).status_code == 200


def test_the_old_shared_cookie_names_still_sign_people_in_once(servers):
    a = servers["a"]  # someone signed in before the names carried the port
    with browser() as c:
        tokens = sign_in(c, a, "a@example.test")
        old = browser()
        old.cookies.set("li_refresh", tokens["refresh_token"], domain=JAR_HOST)
        r = old.get(a.url + "/", headers=PAGE)
        assert r.status_code == 200 and "li_access_" in r.headers["set-cookie"]
        old.close()
