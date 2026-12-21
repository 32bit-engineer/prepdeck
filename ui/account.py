"""Sign-in for the whole site: the /login page, the /auth/* API, and a gate in front of everything else.

The JWT and the refresh token travel as HttpOnly cookies (so the pages just work) and are also returned in the JSON, and a
"Authorization: Bearer <jwt>" header is accepted too. The gate puts the user's id in request.state.user and in api.users.current;
for Gradio events, which run later on another task, hook_gradio() copies it from the request that started the event.
"""

import functools
import inspect
import json
import os
import re
import secrets
import sqlite3
from pathlib import Path
from urllib.parse import quote

import gradio as gr
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from api import auth, db, users

ASSETS = Path(__file__).parent / "assets"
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
    "ui.coding": "<lambda> start_context start_timer open_workspace generate_problem start_attempt language_ui restore_chat autosave "
                 "exit_practice list_button problem_extras reset_solutions reset_post show_solutions starter_of switch_language "
                 "remember_tests result_html show_result leave_if_solved prefill load_retry open_stored add_typed_message send_and_record "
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
    "ui.saved": "refresh act",
    "ui.models": "load",
    "ui.roadmap": "html_page",
    "api.audio": "read_last_message",
    "utils.ui": "f",
}
# the pages and files a visitor's browser needs; uploads, Gradio's file and proxy routes and the other APIs are not here
GUEST_GET = re.compile(r"/(|config|info|theme\.css|manifest\.json|game/state|lists|queue/data|(assets|static|svelte|heartbeat|problem|roadmap/sim|community/image)/.*)")
GUEST_POST = {"/queue/join", "/run/predict", "/reset"}  # all of them end in hook_gradio, which checks the event


def guest_may(fn) -> bool:
    while isinstance(fn, functools.partial):
        fn = fn.func
    fn = inspect.unwrap(fn)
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
        try:
            return await fn(request)
        except auth.AuthError as e:
            response = JSONResponse({"error": str(e), "needs_code": e.status == 403}, status_code=e.status)
            return _cookies(response, _secure(request), _port(request)) if e.status == 401 and request.url.path == "/auth/refresh" else response
    return handler


def _where(request: Request) -> str:
    """The visitor's address. Behind our own reverse proxy (TRUSTED_PROXY=1) that is the last X-Forwarded-For entry, the one the proxy
    added itself; without it every visitor would share the proxy's address and one bot could lock everyone out of signing in."""
    if os.getenv("TRUSTED_PROXY") == "1":
        last = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if last:
            return last
    return request.client.host if request.client else ""


def _signed_in(request: Request, tokens: dict) -> JSONResponse:
    response = _cookies(JSONResponse(tokens), _secure(request), _port(request), tokens)
    response.delete_cookie(guest_cookie(_port(request)), path="/")  # or an expired session would carry on quietly as a visitor
    return response


async def register(request):
    data = await _body(request)
    auth.register(str(data.get("email", "")), str(data.get("password", "")), str(data.get("username") or ""), _where(request))
    return JSONResponse({"ok": True})


async def verify(request):
    data = await _body(request)
    return _signed_in(request, auth.verify(str(data.get("email", "")), str(data.get("code", ""))))


async def login(request):
    data = await _body(request)
    return _signed_in(request, auth.login(str(data.get("email", "")), str(data.get("password", "")), _where(request)))


async def refresh(request):
    data = {}
    try:
        data = await _body(request)
    except auth.AuthError:
        pass  # the browser sends no body: its refresh token is in the cookie
    token = data.get("refresh_token") or _cookie(_headers(request.scope), cookie_names(_port(request))[1]) or _cookie(_headers(request.scope), LEGACY[1])
    return _signed_in(request, auth.refresh(str(token)))


async def logout(request):
    cookies = _headers(request.scope)
    auth.logout(_cookie(cookies, cookie_names(_port(request))[1]))
    response = _cookies(JSONResponse({"ok": True}), _secure(request), _port(request))
    for old in LEGACY:
        response.delete_cookie(old, path="/")
    return response


async def resend(request):
    auth.resend(str((await _body(request)).get("email", "")))
    return JSONResponse({"ok": True})


async def forgot(request):
    auth.forgot(str((await _body(request)).get("email", "")))
    return JSONResponse({"ok": True})


async def reset(request):
    data = await _body(request)
    auth.reset(str(data.get("email", "")), str(data.get("code", "")), str(data.get("password", "")))
    return JSONResponse({"ok": True})


async def me(request):
    headers = _headers(request.scope)
    uid = _identify(headers, _port(request))
    user = auth.user_by_id(uid) if uid else None
    if not user:
        return JSONResponse({"error": "Not signed in."}, status_code=401)
    token = headers.get("authorization", "")[7:] or _cookie(headers, cookie_names(_port(request))[0])
    return JSONResponse({"email": user["email"], "username": user["username"], "exp": auth.read_jwt(token)["exp"]})


async def username(request):
    uid = _identify(_headers(request.scope), _port(request))  # /auth/* is outside the gate
    if not uid or not auth.user_by_id(uid):
        raise auth.AuthError("Not signed in.", 401)
    data = await _body(request)  # JSON only, so another site's form cannot post here
    return JSONResponse({"username": auth.set_username(uid, str(data.get("username") or ""))})


async def login_page(request):
    if _identify(_headers(request.scope), _port(request)):
        return RedirectResponse("/")
    return HTMLResponse((ASSETS / "login.html").read_text(), headers={"Cache-Control": "no-store"})


routes = [Route("/login", login_page)] + [Route(f"/auth/{name}", _endpoint(fn), methods=["POST"]) for name, fn in
          (("register", register), ("resend", resend), ("verify", verify), ("login", login), ("refresh", refresh), ("logout", logout), ("forgot", forgot), ("reset", reset), ("username", username))] + [Route("/auth/me", _endpoint(me))]


class AuthGate:
    """Everything except the login page and /auth/* needs a valid JWT. Pages send you to /login, other requests get a 401."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        # /startup-events is how Gradio's own launch() starts its event queue: it calls it before anyone can be signed in
        if scope["type"] != "http" or path in ("/login", "/favicon.ico", "/startup-events") or path.startswith("/auth/"):
            return await self.app(scope, receive, send)
        headers, port = _headers(scope), _port(scope)
        uid, fresh = _identify(headers, port), None
        refresh_token = _cookie(headers, cookie_names(port)[1]) or _cookie(headers, LEGACY[1])  # the old shared name, once, for people already signed in
        if uid is None and refresh_token:
            # the JWT lapsed but the one-day refresh token is still good: re-issue the JWT here, on whatever request this is
            # (a page load, the event stream, an upload), and only force a sign-in once the refresh token has expired too
            try:
                fresh = auth.refresh(refresh_token)
                uid = int(auth.read_jwt(fresh["access_token"])["sub"])
            except (auth.AuthError, ValueError):
                fresh = None
            except sqlite3.Error:  # the database is busy or briefly unavailable: that is not a sign-out, so do not send anyone to /login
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
            response = RedirectResponse("/login?next=" + quote(path, safe="/")) if page else JSONResponse({"detail": "Not signed in."}, status_code=401)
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


class SecurityHeaders:
    """Headers every response carries: no content sniffing, no framing by other sites, no referrer to other sites, and nothing from
    the sign-in pages or /auth/* is stored by the browser or a proxy."""
    FIXED = {b"x-content-type-options": b"nosniff", b"x-frame-options": b"SAMEORIGIN", b"referrer-policy": b"same-origin", b"permissions-policy": b"camera=(), geolocation=()",
             # the page itself needs inline scripts and styles (Gradio), so only what cannot break it is restricted: no plugins, no <base> hijack, forms and framing only by this site
             b"content-security-policy": b"object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"}

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        private = scope.get("path", "") == "/login" or scope.get("path", "").startswith("/auth/")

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
        limit = self.UPLOAD if scope.get("path", "").endswith("/upload") else self.SMALL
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


middleware = [Middleware(BodyLimit), Middleware(SecurityHeaders), Middleware(AuthGate)]


def hook_gradio() -> None:
    """Gradio runs events on its own task, after the request that started them: give each event the user of that request."""
    original = gr.Blocks.call_function
    if getattr(original, "_signed_in", False):
        return
    names = list(inspect.signature(original).parameters)

    async def call_function(self, *args, **kwargs):
        given = dict(zip(names, (self, *args)), **kwargs)
        req = given.get("requests")
        req = req[0] if isinstance(req, list) else req
        uid = getattr(getattr(getattr(req, "request", None), "state", None), "user", None)
        token = users.current.set(uid)
        try:
            if uid is None:  # no identity would mean the shared database: nothing runs like that
                raise gr.Error("Sign in to do that.")
            if users.is_guest(uid):
                block = given.get("block_fn")
                block = self.fns[block] if isinstance(block, int) else block
                if not guest_may(block.fn):
                    raise gr.Error("Sign in to do that. Browsing is open to everyone; running and submitting code, sharing and AI features need an account.")
            return await original(self, *args, **kwargs)
        finally:
            users.current.reset(token)

    call_function._signed_in = True
    gr.Blocks.call_function = call_function
