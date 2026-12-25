"""Accounts: email + password (bcrypt), email OTP, a 10-minute JWT and a refresh token that is good for 1 day from sign-in.
The refresh token is never extended: once its day is up the person has to sign in again. Until then an expired JWT is simply re-issued.

Everything here lives in the shared database. Nothing in this module knows about HTTP; ui/account.py does the routes.
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from typing import Any, Callable, Dict, Optional

import bcrypt

from api import db, mailer, stores, users

ACCESS_TTL = int(os.getenv("ACCESS_TTL_SECONDS") or 600)  # seconds: the JWT (shortened only by the tests)
REFRESH_TTL = int(os.getenv("REFRESH_TTL_SECONDS") or 86400)  # seconds: the refresh token, counted from sign-in and never extended
OTP_TTL, OTP_TRIES, OTP_RESEND = 600, 5, 60
RENAME_DAYS = 30
EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}")
USERNAME = re.compile(r"[A-Za-z0-9]{3,20}")
_fails: Dict[str, list] = {}


class AuthError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _shared(sql: str, *args):
    return db.query(sql, *args, shared=True)


def _run(sql: str, *args) -> int:
    return db.execute(sql, *args, shared=True)


_secrets: Dict[Any, bytes] = {}


def secret() -> bytes:
    """JWT_SECRET from .env, otherwise one random key generated on first use and kept in the shared database.
    Read once per process. Two requests racing to create it keep the same key: the first insert wins and both read it back."""
    where = (os.getenv("JWT_SECRET"), db.home())
    if where not in _secrets:
        key = where[0] or db.get_setting("jwt.secret", "", shared=True)
        if not key:
            db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT DO NOTHING", "jwt.secret", secrets.token_hex(32), shared=True)
            key = db.get_setting("jwt.secret", "", shared=True)
        _secrets[where] = key.encode()
    return _secrets[where]


def instance() -> str:
    """Which installation signed a token: a short hash of where its data lives. Two copies of the app that share a JWT_SECRET (the same .env)
    still refuse each other's tokens, so a token from one can never log you in to another, or into someone else's data."""
    return hashlib.sha256(db.home().encode()).hexdigest()[:10]


def _token_hash(token: str) -> str:
    """How a refresh token is stored. Not keyed with the JWT secret: changing or regenerating that secret then only invalidates the
    10-minute JWTs, which the refresh token replaces, and nobody is signed out."""
    return hashlib.sha256((token or "").encode()).hexdigest()


def _hash(value: str) -> str:
    return hmac.new(secret(), value.encode(), hashlib.sha256).hexdigest()


# ---- JWT (HS256) ----
def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_jwt(user: Dict[str, Any], now: Optional[float] = None) -> str:
    now = int(now or time.time())
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps({"sub": str(user["id"]), "email": user["email"], "iat": now, "exp": now + ACCESS_TTL, "iss": instance(), "jti": secrets.token_hex(8)}, separators=(",", ":")).encode())
    sig = hmac.new(secret(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{_b64(sig)}"


def read_jwt(token: str) -> Dict[str, Any]:
    """The claims of a valid, unexpired token. Raises AuthError(401) otherwise."""
    try:
        head, body, sig = token.split(".")
        good = hmac.new(secret(), f"{head}.{body}".encode(), hashlib.sha256).digest()
        if json.loads(_unb64(head)).get("alg") != "HS256" or not hmac.compare_digest(good, _unb64(sig)):
            raise ValueError
        claims = json.loads(_unb64(body))
    except (ValueError, TypeError, KeyError):
        raise AuthError("Invalid token.", 401)
    if claims.get("iss") != instance():
        raise AuthError("Invalid token.", 401)
    if claims.get("exp", 0) <= time.time():
        raise AuthError("Token expired.", 401)
    return claims


# ---- passwords ----
def check_password_rules(password: str) -> None:
    if len(password) < 8:
        raise AuthError("Use at least 8 characters for the password.")
    if len(password.encode()) > 72:
        raise AuthError("The password is too long (72 bytes at most).")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


DUMMY = hash_password("x" * 12)  # compared against when the email is unknown, so timing doesn't reveal which emails exist


def normalize(email: str) -> str:
    email = (email or "").strip().lower()
    if not EMAIL.fullmatch(email) or len(email) > 254:
        raise AuthError("Enter a valid email address.")
    return email


def throttle(key: str, limit: int = 8, window: int = 600) -> None:
    """Too many failures for this key (email, or email + address) in the window: refuse for a while."""
    now = time.time()
    hits = [t for t in _fails.get(key, []) if now - t < window]
    if len(hits) >= limit:
        raise AuthError("Too many attempts. Wait a few minutes and try again.", 429)
    _fails[key] = hits


MAX_TRACKED = 20000  # distinct emails and addresses remembered at once


def failed(key: str) -> None:
    now = time.time()
    if len(_fails) >= MAX_TRACKED:  # a bot trying endless made-up emails must not grow this without limit
        for k in [k for k, v in _fails.items() if not v or now - v[-1] > 600]:
            del _fails[k]
        while len(_fails) >= MAX_TRACKED:
            del _fails[next(iter(_fails))]
    _fails.setdefault(key, []).append(now)


# ---- usernames ----
def check_username(name: str) -> str:
    name = (name or "").strip()
    if not USERNAME.fullmatch(name):
        raise AuthError("A username is 3 to 20 letters and digits, nothing else.")
    return name


def _held(name: str, user_id: int = 0) -> bool:
    """Someone else used to go by this name."""
    return bool(_shared("SELECT 1 FROM old_usernames WHERE lower(name) = lower(?) AND user_id != ?", name, user_id))


def claim_username(user_id: int, name: str) -> None:
    """Give this account the name, unless a confirmed one has it. An account that never confirmed its email does not hold on to one."""
    if _held(name, user_id):
        raise AuthError("That username is taken.", 409)
    try:
        _run("UPDATE users SET username = '' WHERE lower(username) = lower(?) AND verified = 0 AND id != ?", name, user_id)
        _run("UPDATE users SET username = ? WHERE id = ?", name, user_id)
    except db.IntegrityError:
        raise AuthError("That username is taken.", 409)


def set_username(user_id: int, name: str) -> str:
    """Chosen once, by an account made before usernames were (or one whose name someone else confirmed first)."""
    name = check_username(name)
    if (user_by_id(user_id) or {}).get("username"):
        raise AuthError("You already have a username.", 409)
    claim_username(user_id, name)
    return name


def rename_from(user_id: int) -> float:
    """When this account may change its username again (0 or a time already past: now). Choosing the first one does not count."""
    changed = _shared("SELECT username_changed FROM users WHERE id = ?", user_id)[0]["username_changed"]
    return changed + RENAME_DAYS * 86400 if changed else 0


def change_username(user_id: int, name: str) -> str:
    name = check_username(name)
    if name == (user_by_id(user_id) or {}).get("username"):
        return name
    wait = rename_from(user_id)
    if wait > time.time():
        raise AuthError(f"You can change your username once every {RENAME_DAYS} days. Next: {time.strftime('%d %b %Y', time.localtime(wait))}.", 429)
    with db.transaction(shared=True):  # the old name is held in the same step, so nobody can take it in between
        old = (user_by_id(user_id) or {}).get("username")
        claim_username(user_id, name)
        if old:
            db.upsert("old_usernames", "name", name=old, user_id=user_id, shared=True)
        _run("UPDATE users SET username_changed = ? WHERE id = ?", time.time(), user_id)
    return name


# ---- one-time codes ----
def send_otp(email: str, purpose: str, template: str) -> None:
    """Email a fresh 6-digit code. One per minute per address and purpose."""
    row = _shared("SELECT sent FROM otps WHERE email = ? AND purpose = ?", email, purpose)
    if row and time.time() - row[0]["sent"] < OTP_RESEND:
        raise AuthError(f"A code was just sent. Wait {int(OTP_RESEND - (time.time() - row[0]['sent']))} seconds to ask for another.", 429)
    code = f"{secrets.randbelow(10**6):06d}"
    db.upsert("otps", "email, purpose", email=email, purpose=purpose, hash=_hash(f"{email}|{purpose}|{code}"), expires=time.time() + OTP_TTL, tries=0, sent=time.time(), shared=True)
    try:
        mailer.send(email, template, code=code, minutes=OTP_TTL // 60)
    except OSError as e:  # smtplib's errors are OSErrors too
        mailer.log.error("Could not send the %s email: %s: %s", template, type(e).__name__, e)
        _run("DELETE FROM otps WHERE email = ? AND purpose = ?", email, purpose)
        raise AuthError("The email could not be sent. Try again in a moment.", 503)


def check_otp(email: str, purpose: str, code: str) -> None:
    """Use up the code. Raises AuthError when it is not the right one."""
    with db.transaction(shared=True):  # guesses sent at the same moment are counted one by one, and a code works once
        problem = _use_otp(email, purpose, code)
    if problem:  # raised out here, or the counted try would be rolled back
        raise problem


def _use_otp(email: str, purpose: str, code: str) -> Optional[AuthError]:
    row = _shared("SELECT * FROM otps WHERE email = ? AND purpose = ?", email, purpose)
    code = re.sub(r"\D", "", code or "")
    if not row or row[0]["expires"] < time.time():
        return AuthError("That code has expired. Ask for a new one.")
    if row[0]["tries"] >= OTP_TRIES:
        _run("DELETE FROM otps WHERE email = ? AND purpose = ?", email, purpose)
        return AuthError("Too many wrong codes. Ask for a new one.", 429)
    if not hmac.compare_digest(row[0]["hash"], _hash(f"{email}|{purpose}|{code}")):
        _run("UPDATE otps SET tries = tries + 1 WHERE email = ? AND purpose = ?", email, purpose)
        return AuthError("That code is not right.")
    _run("DELETE FROM otps WHERE email = ? AND purpose = ?", email, purpose)


# ---- sessions ----
def issue(user: Dict[str, Any]) -> Dict[str, Any]:
    """A new JWT and a new refresh token for this user (expired refresh tokens are cleaned up on the way)."""
    now = time.time()
    _run("DELETE FROM refresh_tokens WHERE expires < ?", now)
    refresh = secrets.token_urlsafe(48)
    _run("INSERT INTO refresh_tokens (hash, user_id, expires) VALUES (?,?,?)", _token_hash(refresh), user["id"], now + REFRESH_TTL)
    return {"access_token": make_jwt(user, now), "expires_in": ACCESS_TTL, "refresh_token": refresh, "refresh_expires_in": REFRESH_TTL, "email": user["email"]}


def refresh(token: str) -> Dict[str, Any]:
    """Trade a live refresh token for a new JWT. The refresh token itself is unchanged and keeps its original expiry.
    401 means it has expired (or was signed out): sign in again."""
    row = _shared("SELECT * FROM refresh_tokens WHERE hash IN (?, ?)", _token_hash(token), _hash(token or ""))  # the second: how earlier versions stored them
    now = time.time()
    if row and row[0]["expires"] <= now:
        _run("DELETE FROM refresh_tokens WHERE hash = ?", row[0]["hash"])
        row = []
    account = _shared("SELECT * FROM users WHERE id = ? AND verified = 1", row[0]["user_id"]) if row else []
    if not account:
        raise AuthError("Your session has ended. Sign in again.", 401)
    return {"access_token": make_jwt(account[0], now), "expires_in": ACCESS_TTL, "refresh_token": token,
            "refresh_expires_in": max(1, int(row[0]["expires"] - now)), "email": account[0]["email"]}


def logout(token: str) -> None:
    _run("DELETE FROM refresh_tokens WHERE hash IN (?, ?)", _token_hash(token), _hash(token or ""))


# ---- accounts ----
def register(email: str, password: str, username: str, where: str = "") -> Callable[[], None]:
    """Create the account (unverified). Returns what emails the code. An address that is already registered gets the same answer, and a notice."""
    email = normalize(email)
    check_password_rules(password)
    username = check_username(username)
    throttle("reg:" + email, limit=5)
    if where:  # one visitor must not be able to send codes to, or create accounts for, endless addresses
        throttle("reg-from:" + where, limit=int(os.getenv("REGISTER_PER_IP_HOUR", "10")), window=3600)
        failed("reg-from:" + where)
    failed("reg:" + email)
    # asked before looking at the email, so the answer says nothing about which addresses have accounts
    if _held(username) or _shared("SELECT 1 FROM users WHERE lower(username) = lower(?) AND verified = 1", username):
        raise AuthError("That username is taken.", 409)
    hashed = hash_password(password)  # also for an address that has an account: it takes a moment that would be missed
    row = _shared("SELECT * FROM users WHERE email = ?", email)
    if row and row[0]["verified"]:
        return lambda: _notice(email, "already_registered")
    if row:
        uid = row[0]["id"]
        _run("UPDATE users SET pw_hash = ? WHERE id = ?", hashed, uid)
    else:
        try:
            uid = _run("INSERT INTO users (email, pw_hash, verified, created) VALUES (?,?,0,?)", email, hashed, time.time())
        except db.IntegrityError:  # the form was sent twice, and the other one was first: it does the rest
            return lambda: None
    claim_username(uid, username)
    return lambda: _first_code(email)


def _first_code(email: str) -> None:
    try:
        send_otp(email, "verify", "verify")
    except AuthError as err:
        if err.status != 429:  # the code sent a moment ago still works
            raise


def _notice(email: str, template: str) -> None:
    """An email nobody waits for."""
    try:
        mailer.send(email, template)
    except OSError:
        pass


def verify(email: str, code: str) -> Dict[str, Any]:
    email = normalize(email)
    throttle("otp:" + email, limit=15)
    try:
        check_otp(email, "verify", code)
    except AuthError:
        failed("otp:" + email)
        raise
    user = _shared("SELECT * FROM users WHERE email = ?", email)
    if not user:
        raise AuthError("That code has expired. Ask for a new one.")
    first = not _shared("SELECT 1 FROM users WHERE verified = 1 AND email != ? LIMIT 1", admin_email())  # the .env admin is not anybody's first account
    _run("UPDATE users SET verified = 1 WHERE id = ?", user[0]["id"])
    start_space(user[0]["id"], inherit=first)
    mailer.later(_notice, email, "welcome")
    return issue(user[0])


def login(email: str, password: str, where: str = "") -> Dict[str, Any]:
    email = normalize(email)
    for key in ("login:" + email, f"login:{where}"):
        throttle(key, limit=8 if "@" in key else 30)
    row = _shared("SELECT * FROM users WHERE email = ?", email)
    good = bcrypt.checkpw((password or "").encode()[:72], (row[0]["pw_hash"] if row else DUMMY).encode())
    if not row or not good:
        failed("login:" + email)
        failed(f"login:{where}")
        raise AuthError("Email or password is not right.", 401)
    if not row[0]["verified"]:
        mailer.later(_new_code, email, "verify", False)
        raise AuthError("Confirm your email first: we sent you a code.", 403)
    return issue(row[0])


def resend(email: str) -> None:
    """A new confirmation code for an account that is still waiting for one. Says nothing about whether the account exists."""
    mailer.later(_new_code, normalize(email), "verify", False)


def forgot(email: str) -> None:
    """Email a reset code if the account exists. Says nothing either way."""
    email = normalize(email)
    throttle("forgot:" + email, limit=5)
    failed("forgot:" + email)
    mailer.later(_new_code, email, "reset", True)


def _new_code(email: str, purpose: str, verified: bool) -> None:
    """A code, if there is such an account."""
    if _shared("SELECT 1 FROM users WHERE email = ? AND verified = ?", email, int(verified)):
        try:
            send_otp(email, purpose, purpose)
        except AuthError:  # "wait a minute" or "not sent": nobody is there to be told
            pass


def reset(email: str, code: str, password: str) -> None:
    email = normalize(email)
    check_password_rules(password)
    throttle("otp:" + email, limit=15)
    try:
        check_otp(email, "reset", code)
    except AuthError:
        failed("otp:" + email)
        raise
    user = _shared("SELECT id FROM users WHERE email = ? AND verified = 1", email)
    if not user:
        raise AuthError("That code has expired. Ask for a new one.")
    hashed = hash_password(password)  # slow on purpose, so not inside the transaction
    with db.transaction(shared=True):
        _run("UPDATE users SET pw_hash = ? WHERE id = ?", hashed, user[0]["id"])
        _run("DELETE FROM refresh_tokens WHERE user_id = ?", user[0]["id"])  # every device signs in again
    mailer.later(_notice, email, "password_changed")


def start_space(user_id: int, inherit: bool = False) -> None:
    """Create the user's own database. The first account to be confirmed takes over the data that existed before accounts did."""
    if os.getenv("DB_PATH"):
        return
    own = [t for t in stores.tables() if t not in stores.SHARED_TABLES] if inherit else []
    before = {t: db.query(f"SELECT * FROM {t}" + (" WHERE key NOT IN ('jwt.secret', 'feed.updated', 'db.migrated')" if t == "settings" else ""), shared=True) for t in own}
    token = users.current.set(user_id)
    try:
        with db.transaction() as con:
            if con.execute("SELECT 1 FROM problems LIMIT 1").fetchone():  # not new
                return
            for table, rows in before.items():
                if rows:
                    con.executemany(f"INSERT INTO {table} ({', '.join(rows[0])}) VALUES ({', '.join('?' * len(rows[0]))})", [tuple(r.values()) for r in rows])
    finally:
        users.current.reset(token)


def user_by_id(user_id) -> Optional[Dict[str, Any]]:
    rows = _shared("SELECT id, email, username FROM users WHERE id = ? AND verified = 1", user_id)
    return rows[0] if rows else None


# ---- the admin ----
def admin_email() -> str:
    return os.getenv("ADMIN_EMAIL", "").strip().lower()


def is_admin(user_id=None) -> bool:
    """The account in ADMIN_EMAIL, and any others named in ADMIN_EMAILS. Asked again on every admin action, not only when the page is drawn."""
    admins = {e.strip().lower() for e in [admin_email(), *os.getenv("ADMIN_EMAILS", "").split(",")] if e.strip()}
    uid = user_id if user_id is not None else users.current.get()
    user = user_by_id(uid) if admins and uid and not users.is_guest(uid) else None
    return bool(user) and user["email"] in admins


def ensure_admin() -> None:
    """A wrong admin setting is logged, not fatal: the site must still start."""
    try:
        _ensure_admin()
    except AuthError as e:
        logging.error("No admin account was set up. Fix ADMIN_EMAIL / ADMIN_PASSWORD in .env: %s", e)


def _ensure_admin() -> None:
    """At startup: create the account in ADMIN_EMAIL / ADMIN_PASSWORD, or bring its password in line with .env.
    A changed password signs out every device that used the old one."""
    email, password = admin_email(), os.getenv("ADMIN_PASSWORD", "")
    if not email or not password:
        return
    email = normalize(email)
    if len(password) < 12:
        raise AuthError("ADMIN_PASSWORD needs at least 12 characters: this account can see every user.")
    check_password_rules(password)
    row = _shared("SELECT id, pw_hash, verified, username FROM users WHERE email = ?", email)
    if not row:
        uid = _run("INSERT INTO users (email, pw_hash, verified, created) VALUES (?,?,1,?)", email, hash_password(password), time.time())
        start_space(uid)
    else:
        uid = row[0]["id"]
        if not row[0]["verified"] or not bcrypt.checkpw(password.encode(), row[0]["pw_hash"].encode()):
            _run("UPDATE users SET pw_hash = ?, verified = 1 WHERE id = ?", hash_password(password), uid)
            _run("DELETE FROM refresh_tokens WHERE user_id = ?", uid)
            start_space(uid)
    if not (row and row[0]["username"]):
        try:
            claim_username(uid, check_username(os.getenv("ADMIN_USERNAME", "") or "admin"))
        except AuthError:
            pass  # taken: the page asks for another one after sign-in
