"""Who is signed in for the code that is running right now (set per request by ui/account.py)."""

from contextvars import ContextVar

current: ContextVar = ContextVar("current_user", default=None)  # the user's id, or None outside a signed-in request

# A visitor who is not signed in is "guest-<32 hex>": their own throwaway database, no AI, no code execution (ui/account.py).
GUEST = "guest-"


def is_guest(uid=None) -> bool:
    uid = uid if uid is not None else current.get()
    return isinstance(uid, str) and uid.startswith(GUEST)
