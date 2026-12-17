"""Who is signed in for the code that is running right now (set per request by ui/account.py)."""

from contextvars import ContextVar

current: ContextVar = ContextVar("current_user", default=None)  # the user's id, or None outside a signed-in request
