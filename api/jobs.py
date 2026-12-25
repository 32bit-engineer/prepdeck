"""Grades that are still to be written. Each is a row in the shared database until its interview has its grade, so a restart, a crash or a model that is
busy delays a grade instead of losing it. The row holds no more than whose interview it is: what is graded is read from that person's own data.

`due` says when somebody may take the job: whoever writes the grade keeps moving it ahead, so it is only reached when they are gone, or to try again.
Nothing runs while there is no job: the thread that watches them ends with the last one."""

import logging
import threading
import time
from typing import Any, Callable, Dict, Optional, Set, Tuple

from api import db, users
from utils.errors import APIError

BEAT, LEASE = 10, 45  # seconds: how often a running job is moved ahead, and by how much
WAITS = (60, 300)  # seconds before the second and the third try. After that it waits for its owner to ask (again)
SPARE = 2  # grades taken over at the same time

_grade: Optional[Callable[[int], Any]] = None  # writes the grade of an attempt of whoever is signed in, or raises
_mine: Set[Tuple[str, int]] = set()  # what this process is writing
_late: Set[Tuple[str, int]] = set()  # and of those, what it took over
_lock, _bell = threading.Lock(), threading.Event()
_keeper: Optional[threading.Thread] = None


def _key(attempt_id) -> Tuple[str, int]:
    return str(users.current.get() or ""), int(attempt_id)


def _set(key: Tuple[str, int], what: str, *values) -> bool:
    with db.connect(shared=True) as con:
        return con.execute(f"UPDATE grading_jobs SET {what} WHERE owner = ? AND attempt_id = ?", (*values, *key)).rowcount > 0


# ---- for the interview page and History, about the interviews of whoever is signed in

def begin(attempt_id) -> None:
    """The caller writes this grade now, and says how it went with done() or failed()."""
    key = _key(attempt_id)
    db.upsert("grading_jobs", "owner, attempt_id", shared=True, owner=key[0], attempt_id=key[1], tries=1, due=time.time() + LEASE, failed=0, error="")
    _mine.add(key)
    _wake()


def book(attempt_id, when: float) -> None:
    """Have this graded at `when` if nobody has done so by then: the work is there, and its page may be gone. Until then it does not count as being graded."""
    key = _key(attempt_id)
    db.upsert("grading_jobs", "owner, attempt_id", shared=True, owner=key[0], attempt_id=key[1], tries=0, due=when, failed=0, error="")
    _wake()


def done(attempt_id) -> None:
    key = _key(attempt_id)
    _mine.discard(key)
    db.execute("DELETE FROM grading_jobs WHERE owner = ? AND attempt_id = ?", *key, shared=True)


def failed(attempt_id, error: Exception) -> bool:
    """Whether it is tried again by itself."""
    key = _key(attempt_id)
    row = mine().get(key[1])
    more = bool(row) and row["tries"] <= len(WAITS)
    _set(key, "due = ?, failed = ?, error = ?", time.time() + (WAITS[row["tries"] - 1] if more else 0), int(not more), str(error) if isinstance(error, APIError) else "Something went wrong while it was written.")
    _mine.discard(key)
    _wake()
    return more


def again(attempt_id) -> bool:
    """Try one that was given up once more."""
    found = _set(_key(attempt_id), "due = 0, tries = 0, failed = 0")
    _wake()
    return found


def mine() -> Dict[int, Dict[str, Any]]:
    """Without what is only booked."""
    return {r["attempt_id"]: r for r in db.query("SELECT * FROM grading_jobs WHERE owner = ? AND (tries > 0 OR due <= ?)", _key(0)[0], time.time(), shared=True)}


def being_graded(attempt_id) -> bool:
    return int(attempt_id) in grading_now()


def grading_now() -> Set[int]:
    return {i for i, r in mine().items() if not r["failed"]}


def forget() -> None:
    """Their interviews were deleted."""
    db.execute("DELETE FROM grading_jobs WHERE owner = ?", _key(0)[0], shared=True)


# ---- taking over what nobody writes any more

def start(grade: Callable[[int], Any]) -> None:
    """When the app starts: from now on it also writes the grades that were left behind."""
    global _grade
    _grade = grade
    _wake()


def _wake() -> None:
    global _keeper
    with _lock:
        _bell.set()
        if _grade and not _keeper:
            _keeper = threading.Thread(target=_keep, daemon=True, name="grading-jobs")
            _keeper.start()


def _keep() -> None:
    global _keeper
    while True:
        _bell.clear()
        try:
            left = _round()
        except db.Error as err:
            logging.warning(f"grading jobs: {err}")
            left = True
        if left:
            _bell.wait(BEAT)
            continue
        with _lock:
            if not _bell.is_set():  # else a job came in just now
                _keeper = None
                return


def _round() -> bool:
    """Keep what this process writes, and take over what is due. False when no job is left."""
    now = time.time()
    for key in list(_mine):
        _set(key, "due = ?", now + LEASE)
    rows = db.query("SELECT * FROM grading_jobs WHERE failed = 0 ORDER BY due", shared=True)
    for r in rows:
        key = r["owner"], r["attempt_id"]
        if key in _mine or r["due"] > now or len(_late) >= SPARE:
            continue
        if r["tries"] > len(WAITS):
            _set(key, "failed = 1, error = ?", "The app stopped while it was written.")
            continue
        with db.connect(shared=True) as con:  # another copy of the app may want it too: only one of them still finds this number of tries
            taken = con.execute("UPDATE grading_jobs SET due = ?, tries = tries + 1 WHERE id = ? AND tries = ? AND failed = 0", (now + LEASE, r["id"], r["tries"])).rowcount
        if taken:
            _mine.add(key)
            _late.add(key)
            threading.Thread(target=_take_over, args=(key,), daemon=True, name="grading").start()
    return bool(rows)


def _take_over(key: Tuple[str, int]) -> None:
    owner, attempt_id = key
    users.current.set(int(owner) if owner.isdigit() else owner or None)  # this thread's own: whose data and API key it works with
    try:
        try:
            _grade(attempt_id)
        except Exception as err:
            logging.log(logging.WARNING if isinstance(err, APIError) else logging.ERROR, "a grade that was left behind failed: %s", type(err).__name__, exc_info=not isinstance(err, APIError))
            failed(attempt_id, err)
        else:
            done(attempt_id)
    except db.Error as err:  # the row stays, and is due again soon
        logging.warning(f"grading jobs: {err}")
    finally:
        _mine.discard(key)
        _late.discard(key)
        _bell.set()  # there may be a next one
