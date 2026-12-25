"""Sign-in for the whole site: the /login page, the /auth/* API, and a gate in front of everything else.

The JWT and the refresh token travel as HttpOnly cookies (so the pages just work) and are also returned in the JSON, and a
"Authorization: Bearer <jwt>" header is accepted too. The gate puts the user's id in request.state.user and in api.users.current;
for Gradio events, which run later on another task, hook_gradio() copies it from the request that started the event.
"""

import asyncio
import functools
import inspect
import logging
import os
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import gradio as gr
from gradio import processing_utils
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from api import auth, bank, db, langs, mailer, runner, users

ASSETS = Path(__file__).parent / "assets"
log = logging.getLogger(__name__)
LEGACY = ("li_access", "li_refresh")  # before the names carried the port


def cookie_names(port) -> tuple:
    """Cookies belong to a host, not to a host and port, so two copies of the app on localhost (7860 and 7861) would overwrite each
    other's session. Each one keeps its own pair, named after the port it listens on."""
    return f"li_access_{port}", f"li_refresh_{port}"


def _port(scope_or_request) -> int:
    scope = getattr(scope_or_request, "scope", scope_or_request)
    server = scope.get("server")
    return server[1] if server else 0


def _secure(request_or_scope) -> bool:
    scope = getattr(request_or_scope, "scope", request_or_scope)
    return os.getenv("COOKIE_SECURE") == "1" or scope.get("scheme") in ("https", "wss")


def _cookies(response, secure: bool, port, tokens=None, refresh: bool = True):
    access, refresh_name = cookie_names(port)
    if tokens:
        response.set_cookie(access, tokens["access_token"], max_age=auth.ACCESS_TTL, httponly=True, samesite="lax", secure=secure, path="/")
        if refresh:  # sent with every request (path /), so the server can re-issue an expired JWT without the page's help
            response.set_cookie(refresh_name, tokens["refresh_token"], max_age=tokens.get("refresh_expires_in", auth.REFRESH_TTL), httponly=True, samesite="lax", secure=secure, path="/")
            for old in LEGACY:  # earlier versions, which every instance on this host shared
                response.delete_cookie(old, path="/")
            response.delete_cookie(LEGACY[1], path="/auth")
    else:
        response.delete_cookie(access, path="/")
        response.delete_cookie(refresh_name, path="/")
    return response


def _cookie(headers: dict, name: str) -> str:
    # a browser may split its cookies over several Cookie headers (HTTP/2, or a proxy in front): read all of them
    return next((p.strip()[len(name) + 1:] for p in headers.get("cookie", "").split(";") if p.strip().startswith(name + "=")), "")


def _headers(scope) -> dict:
    out: dict = {}
    for k, v in scope["headers"]:
        key = k.decode().lower()
        out[key] = f"{out[key]}; {v.decode()}" if key == "cookie" and key in out else v.decode()
    return out


def _identify(headers: dict, port):
    """The user id behind a Bearer token or this instance's access cookie, or None."""
    token = headers.get("authorization", "")[7:] if headers.get("authorization", "").lower().startswith("bearer ") else ""
    if not token:
        token = _cookie(headers, cookie_names(port)[0])
    try:
        return int(auth.read_jwt(token)["sub"]) if token else None
    except (auth.AuthError, ValueError):
        return None


def guest_cookie(port) -> str:
    return f"li_guest_{port}"


# What someone who is not signed in may do: look around, open problems and write in the editor. Everything else (running or
# submitting code, AI, sharing, profiles, files on the server, uploads) needs an account. A new event is refused until listed here.
GUEST_EVENTS = {
    "ui.coding": "<lambda> start_context run_session unfinished_html autosave "
                 "exit_practice show_solutions starter_of change_language "
                 "remember_tests result_html show_result leave_if_solved prefill load_retry open_stored add_typed_message reply after_reply "
                 "get_duration_string",
    "ui.problem_tabs": "submissions_html",
    "ui.community": "listing",
    "ui.problems": "retry list_act act bank_act fresh open_ladder switch lists_html refresh",
    "ui.dashboard": "<lambda> switch save_post",
    "ui.plan": "show",
    "ui.quiz": "act quiz_html",
    "ui.history": "<lambda> load_table picked open_problem",
    "ui.progress": "render",
    "ui.achievements": "page_html",
    "ui.learn": "show refresh",
    "ui.saved": "visit refresh act",
    "ui.models": "<lambda> load has_key",
    "ui.roadmap": "html_page",
    "utils.ui": "f",
}
# the pages and files a visitor's browser needs; uploads, Gradio's file and proxy routes and the other APIs are not here
GUEST_GET = re.compile(r"/(|config|theme\.css|manifest\.json|game/state|lists|search|gradio_api/(info|app_id|queue/data|heartbeat/.*)|(assets|static|svelte|problem|saved|roadmap/sim|community/image)/.*)")
GUEST_POST = {"/gradio_api/queue/join", "/gradio_api/run/predict", "/gradio_api/reset"}  # all of them end in hook_gradio, which checks the event
# The parts of Gradio's API this app uses. The rest (its proxy, code editing, profiling, run history ...) is closed to everyone.
# app_id is how the page finds out that a lost server is back: without it the page stays dead until it is reloaded by hand.
GRADIO_API = re.compile(r"/gradio_api/(info|app_id|queue/(join|data)|run/predict|reset|cancel|upload|upload_progress|(heartbeat|stream)/.*|file=.*)")


# what a refused event was for, in the words of the message that asks to sign in
LOCKED = {
    "submit_solution": "submit your code", "run_solution": "run your code", "run_project": "run your code", "compile_code": "compile your code", "debug": "debug your code",
    "generate_tests": "write tests with AI", "show_solutions": "see the solutions", "practice_feedback": "get feedback", "start_context": "start an interview",
    "write_post": "share a solution", "share": "share a solution", "add_problem": "save this problem", "open_reset": "reset your progress", "do_reset": "reset your progress",
    "check": "use a model", "save": "save this", "act": "do that",
}


def _plain(fn):
    while isinstance(fn, functools.partial):
        fn = fn.func
    return inspect.unwrap(fn)


def locked(fn) -> str:
    return LOCKED.get(getattr(_plain(fn), "__name__", ""), "use this")


def guest_may(fn) -> bool:
    fn = _plain(fn)
    name = getattr(fn, "__qualname__", "").rsplit(".", 1)[-1]
    return name in GUEST_EVENTS.get(getattr(fn, "__module__", ""), "").split()


async def _body(request: Request) -> dict:
    if "application/json" not in request.headers.get("content-type", ""):
        raise auth.AuthError("Send JSON.", 415)
    try:
        data = await request.json()
    except ValueError:
        raise auth.AuthError("Send JSON.", 400)
    return data if isinstance(data, dict) else {}


def _endpoint(fn):
    """Wrap a handler: AuthError becomes a JSON error with its status."""
    async def handler(request: Request):
        # another website's form or script must not act on this visitor's session; browsers always say where a request comes from
        if request.method == "POST" and request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
            return JSONResponse({"error": "This request came from another website."}, status_code=403)
        try:
            return await fn(request)
        except auth.AuthError as e:
            response = JSONResponse({"error": str(e), "needs_code": e.status == 403}, status_code=e.status)
            return _cookies(response, _secure(request), _port(request)) if e.status == 401 and request.url.path == "/auth/refresh" else response
    return handler


_desk = ThreadPoolExecutor(1)  # one after the other: the limits on guessing in api/auth.py count on it


async def _at_desk(fn, *args):
    """Off the event loop, where everybody would wait for the database and bcrypt. Emails wait in a queue of their own (mailer.later)."""
    return await asyncio.get_running_loop().run_in_executor(_desk, fn, *args)


def _where(request: Request) -> str:
    """The visitor's address. Behind our own reverse proxy (TRUSTED_PROXY=1) that is the last X-Forwarded-For entry, the one the proxy
    added itself; without it every visitor would share the proxy's address and one bot could lock everyone out of signing in."""
    if os.getenv("TRUSTED_PROXY") == "1":
        last = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if last:
            return last
    return request.client.host if request.client else ""


def bring_work(token: str, user_id: int) -> str:
    """Copy the code a visitor wrote into the account they sign in to, as practice they can pick up.
    Returns the address of the problem they had open last, or "". shortcut: their latest 20 bank problems; quizzes and saved items stay behind."""
    if not re.fullmatch(r"[0-9a-f]{32}", token) or not (db.DATA / "guests" / f"{token}.db").exists():
        return ""
    before = users.current.set(users.GUEST + token)
    try:
        rows = db.query("""SELECT p.bank_slug AS slug, p.topic, a.code, a.lang, a.drafts, p.starter_code AS starter FROM attempts a JOIN problems p ON p.id = a.problem_id
                           WHERE p.bank_slug != '' AND a.code != '' ORDER BY COALESCE(a.last_active, a.started_at) DESC LIMIT 20""")
        users.current.set(user_id)
        seen, address = set(), f"/problem/{quote(rows[0]['slug'])}" if rows else ""
        for r in rows:
            untouched = r["code"].strip() in {runner.compilable_starter(r["starter"].strip()), langs.starter_from_bank(r["lang"], r["starter"].strip()).strip() if r["lang"] != "java" else ""}
            if r["slug"] in seen or (untouched and not db.drafts_of(r)):
                continue
            seen.add(r["slug"])
            attempt = db.add_attempt(bank.open_problem(r["slug"], r["topic"]), "problem-bank", "practice", lang=r["lang"])
            db.touch(attempt, r["code"])
            for lang, code in db.drafts_of(r).items():
                db.touch(attempt, code, lang)
            if r is rows[0]:
                address = f"/?resume={attempt}#interview"
        return address
    except (ValueError, db.Error):  # never a reason to refuse the sign-in
        log.exception("could not bring a visitor's work along")
        return ""
    finally:
        users.current.reset(before)


async def _signed_in(request: Request, tokens: dict) -> JSONResponse:
    visitor = _cookie(_headers(request.scope), guest_cookie(_port(request)))
    problem = await run_in_threadpool(bring_work, visitor, int(auth.read_jwt(tokens["access_token"])["sub"])) if visitor else ""
    response = _cookies(JSONResponse({**tokens, "problem": problem}), _secure(request), _port(request), tokens)
    response.delete_cookie(guest_cookie(_port(request)), path="/")  # or an expired session would carry on quietly as a visitor
    return response


async def register(request):
    data = await _body(request)
    send = await _at_desk(auth.register, str(data.get("email", "")), str(data.get("password", "")), str(data.get("username") or ""), _where(request))
    await asyncio.wrap_future(mailer.queue.submit(send))  # not at the desk: nobody could sign in for as long as the email takes
    return JSONResponse({"ok": True})


async def verify(request):
    data = await _body(request)
    return await _signed_in(request, await _at_desk(auth.verify, str(data.get("email", "")), str(data.get("code", ""))))


async def login(request):
    data = await _body(request)
    return await _signed_in(request, await _at_desk(auth.login, str(data.get("email", "")), str(data.get("password", "")), _where(request)))


async def refresh(request):
    data = {}
    try:
        data = await _body(request)
    except auth.AuthError:
        pass  # the browser sends no body: its refresh token is in the cookie
    token = data.get("refresh_token") or _cookie(_headers(request.scope), cookie_names(_port(request))[1]) or _cookie(_headers(request.scope), LEGACY[1])
    return await _signed_in(request, await run_in_threadpool(auth.refresh, str(token)))


async def logout(request):
    cookies = _headers(request.scope)
    await run_in_threadpool(auth.logout, _cookie(cookies, cookie_names(_port(request))[1]))
    response = _cookies(JSONResponse({"ok": True}), _secure(request), _port(request))
    for old in LEGACY:
        response.delete_cookie(old, path="/")
    return response


async def resend(request):
    await _at_desk(auth.resend, str((await _body(request)).get("email", "")))
    return JSONResponse({"ok": True})


async def forgot(request):
    await _at_desk(auth.forgot, str((await _body(request)).get("email", "")))
    return JSONResponse({"ok": True})


async def reset(request):
    data = await _body(request)
    await _at_desk(auth.reset, str(data.get("email", "")), str(data.get("code", "")), str(data.get("password", "")))
    return JSONResponse({"ok": True})


async def me(request):
    headers = _headers(request.scope)
    uid = _identify(headers, _port(request))
    user = await run_in_threadpool(auth.user_by_id, uid) if uid else None
    if not user:
        return JSONResponse({"error": "Not signed in."}, status_code=401)
    token = headers.get("authorization", "")[7:] or _cookie(headers, cookie_names(_port(request))[0])
    return JSONResponse({"email": user["email"], "username": user["username"], "admin": await run_in_threadpool(auth.is_admin, uid), "exp": auth.read_jwt(token)["exp"]})


async def username(request):
    uid = _identify(_headers(request.scope), _port(request))  # /auth/* is outside the gate
    if not uid or not await run_in_threadpool(auth.user_by_id, uid):
        raise auth.AuthError("Not signed in.", 401)
    data = await _body(request)  # JSON only, so another site's form cannot post here
    return JSONResponse({"username": await run_in_threadpool(auth.set_username, uid, str(data.get("username") or ""))})


TOKENS = (ASSETS / "tokens.css").read_text()  # the colours, type and corners of the app, for the two pages outside it
NOT_FOUND = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Page not found · Prepdeck</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&display=swap">
<style>/*tokens*/
html{background:var(--frame);color:var(--text);font:var(--t-body)}body{display:grid;place-content:center;min-height:100vh;margin:0;padding:1rem;text-align:center;font-family:var(--font)}
h1{margin:0;font:var(--t-title)}p{color:var(--muted)}a{display:inline-flex;align-items:center;height:var(--ctl);padding:0 1rem;border-radius:var(--r-btn);background:var(--primary);color:var(--on-primary);font-weight:500;text-decoration:none}a:hover{background:var(--primary-hover)}a:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
b{display:flex;gap:.25rem;align-items:center;justify-content:center;height:1.75rem;margin-bottom:1.25rem}i{width:.3rem;height:45%;border-radius:9px;background:var(--accent)}i:nth-child(2){height:100%}i:nth-child(3){height:65%;background:var(--mark)}</style><script>try{document.documentElement.dataset.theme=localStorage.getItem("theme")==="light"?"light":"dark"}catch{}</script></head>
<body><b aria-hidden="true"><i></i><i></i><i></i></b><h1>This page does not exist</h1><p>The address may be old or have a typo.</p><p><a href="/#dashboard">Go to the dashboard</a></p></body></html>""".replace("/*tokens*/", TOKENS)


async def not_found(request, error):
    """A person gets a page, a script the short JSON it had before."""
    if "text/html" in request.headers.get("accept", ""):
        return HTMLResponse(NOT_FOUND, status_code=404)
    return JSONResponse({"detail": getattr(error, "detail", "Not Found")}, status_code=404)


async def login_page(request):
    # with a page to go to, login.html refreshes the session and goes there itself: only it checks that `next` is on this site
    if not request.query_params.get("next") and _identify(_headers(request.scope), _port(request)):
        return RedirectResponse("/")
    return HTMLResponse((ASSETS / "login.html").read_text().replace("/*tokens*/", TOKENS), headers={"Cache-Control": "no-store"})


routes = [Route("/login", login_page)] + [Route(f"/auth/{name}", _endpoint(fn), methods=["POST"]) for name, fn in
          (("register", register), ("resend", resend), ("verify", verify), ("login", login), ("refresh", refresh), ("logout", logout), ("forgot", forgot), ("reset", reset), ("username", username))] + [Route("/auth/me", _endpoint(me))]


class AuthGate:
    """Everything except the login page and /auth/* needs a valid JWT. Pages send you to /login, other requests get a 401."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        # /startup-events is how Gradio's own launch() starts its event queue: it calls it before anyone can be signed in
        if scope["type"] != "http" or path in ("/login", "/favicon.ico", "/manifest.json", "/gradio_api/startup-events") or path.startswith("/auth/"):
            return await self.app(scope, receive, send)
        if path.startswith("/gradio_api") and not GRADIO_API.fullmatch(path):
            return await JSONResponse({"detail": "Not found."}, status_code=404)(scope, receive, send)
        headers, port = _headers(scope), _port(scope)
        uid, fresh = _identify(headers, port), None
        refresh_token = _cookie(headers, cookie_names(port)[1]) or _cookie(headers, LEGACY[1])  # the old shared name, once, for people already signed in
        if uid is None and refresh_token:
            # the JWT lapsed but the one-day refresh token is still good: re-issue the JWT here, on whatever request this is
            # (a page load, the event stream, an upload), and only force a sign-in once the refresh token has expired too
            try:
                fresh = await run_in_threadpool(auth.refresh, refresh_token)
                uid = int(auth.read_jwt(fresh["access_token"])["sub"])
            except (auth.AuthError, ValueError):
                fresh = None
            except db.Error:  # the database is busy or briefly unavailable: that is not a sign-out, so do not send anyone to /login
                return await JSONResponse({"detail": "Temporarily unavailable. Try again."}, status_code=503, headers={"Retry-After": "2"})(scope, receive, send)
        new_guest = ""
        if uid is None and not refresh_token and "authorization" not in headers:  # someone whose session ran out is sent to sign in, not shown an empty app
            method, token = scope["method"], _cookie(headers, guest_cookie(port))
            known = re.fullmatch(r"[0-9a-f]{32}", token)
            allowed = GUEST_GET.fullmatch(path) if method in ("GET", "HEAD") else path in GUEST_POST
            if allowed and not known and method == "GET" and (path == "/" or path.startswith("/problem/")):
                token = new_guest = secrets.token_hex(16)  # only a page load makes a visitor
            if allowed and (known or new_guest):
                uid = users.GUEST + token
        if uid is None:
            page = scope["method"] == "GET" and "text/html" in headers.get("accept", "")
            asking = scope.get("query_string", b"").decode("latin-1")
            response = RedirectResponse("/login?next=" + quote(path + (f"?{asking}" if asking else ""), safe="/") + ("&ended=1" if refresh_token else "")) if page else JSONResponse({"detail": "Not signed in."}, status_code=401)
            if page and refresh_token:  # a session that is over: forget it, so the next visit can browse as a guest
                _cookies(response, _secure(scope), port)
            return await response(scope, receive, send)
        scope.setdefault("state", {})["user"] = uid
        token = users.current.set(uid)

        async def send_with_cookie(message):
            if new_guest and message["type"] == "http.response.start":
                visitor = Response()
                visitor.set_cookie(guest_cookie(port), new_guest, max_age=db.GUEST_TTL, httponly=True, samesite="lax", secure=_secure(scope), path="/")
                message = {**message, "headers": [*message.get("headers", []), *(h for h in visitor.raw_headers if h[0] == b"set-cookie")]}
            if fresh and message["type"] == "http.response.start":
                carrier = _cookies(Response(), _secure(scope), port, fresh, refresh=bool(not _cookie(headers, cookie_names(port)[1])))
                message = {**message, "headers": [*message.get("headers", []), *(h for h in carrier.raw_headers if h[0] == b"set-cookie")]}
            await send(message)

        try:
            await self.app(scope, receive, send_with_cookie)
        finally:
            users.current.reset(token)


# Where the pictures of Learn articles and saved posts come from. Problem texts, chats and feedback are written by models that also read
# other people's texts: a picture from anywhere else could tell its owner who opened it, or carry a piece of the chat in its address.
PICTURES = "'self' data: blob: https://raw.githubusercontent.com http://i.imgur.com https://assets.leetcode.com"  # http: allows https too, and some articles link that way


class SecurityHeaders:
    """Headers every response carries: no content sniffing, no framing by other sites, no referrer to other sites, and nothing from
    the app page, the sign-in pages or /auth/* is stored by the browser or a proxy."""
    FIXED = {b"x-content-type-options": b"nosniff", b"x-frame-options": b"SAMEORIGIN", b"referrer-policy": b"same-origin", b"permissions-policy": b"camera=(), geolocation=()",
             # the page itself needs inline scripts and styles (Gradio), so only what cannot break it is restricted: no plugins, no <base> hijack, forms and framing only by this site, pictures from few places
             b"content-security-policy": f"object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'; img-src {PICTURES}; media-src 'self' data: blob:".encode()}

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        # the app page too: after Log out, Back must ask the server instead of showing the old page
        private = scope.get("path", "") in ("/", "/login") or scope.get("path", "").startswith(("/auth/", "/problem/"))

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                have = {k.lower() for k, _ in headers}
                headers += [(k, v) for k, v in self.FIXED.items() if k not in have]
                if private and b"cache-control" not in have:
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


class _TooBig(Exception):
    pass


class BodyLimit:
    """Refuse oversized request bodies before anything reads them: sign-in and sign-up routes parse JSON for anyone who can reach
    them, so without a cap one huge POST could use all the memory. Uploads (the resume) get a larger allowance than everything else."""
    SMALL = int(float(os.getenv("MAX_BODY_MB", "2")) * 1024 * 1024)
    UPLOAD = int(float(os.getenv("MAX_UPLOAD_MB", "12")) * 1024 * 1024)

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        limit = self.UPLOAD if scope.get("path", "").endswith(("/upload", "/voice/transcribe")) else self.SMALL
        try:
            declared = int(dict(scope.get("headers", [])).get(b"content-length") or 0)
        except ValueError:
            declared = limit + 1
        started = False

        async def refuse():
            await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b'{"error": "That request is too large."}'})

        if declared > limit:
            return await refuse()
        seen = 0

        async def counted():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:  # a body that did not declare its size (chunked) is counted as it arrives
                    raise _TooBig
            return message

        async def watched(message):
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counted, watched)
        except _TooBig:
            if not started:
                await refuse()


middleware = [Middleware(GZipMiddleware, minimum_size=1000), Middleware(BodyLimit), Middleware(SecurityHeaders), Middleware(AuthGate)]


def hook_gradio() -> None:
    """Gradio runs events on its own task, after the request that started them: give each event the user of that request."""
    original = gr.Blocks.call_function
    if getattr(original, "_signed_in", False):
        return
    # Gradio downloads any URL a client puts in a file field, before the checks below run. It refuses internal addresses itself, but nothing here
    # needs the server to fetch what a visitor names, so it is off.
    def no_downloads(url, cache_dir):
        raise gr.Error("Files can only be uploaded, not linked.", duration=None)

    async def no_async_downloads(url, cache_dir):
        no_downloads(url, cache_dir)

    processing_utils.save_url_to_cache, processing_utils.async_ssrf_protected_download = no_downloads, no_async_downloads
    names = list(inspect.signature(original).parameters)

    async def call_function(self, *args, **kwargs):
        given = dict(zip(names, (self, *args)), **kwargs)
        req = given.get("requests")
        req = req[0] if isinstance(req, list) else req
        uid = getattr(getattr(getattr(req, "request", None), "state", None), "user", None)
        token = users.current.set(uid)
        try:
            if uid is None:  # no identity would mean the shared database: nothing runs like that
                raise gr.Error("Sign in to do that.", duration=None)
            if users.is_guest(uid):
                block = given.get("block_fn")
                block = self.fns[block] if isinstance(block, int) else block
                if not guest_may(block.fn):
                    raise gr.Error(f'Sign in to {locked(block.fn)}. <a href="/login">Sign in</a>', duration=None)
            return await original(self, *args, **kwargs)
        finally:
            users.current.reset(token)

    call_function._signed_in = True
    gr.Blocks.call_function = call_function
