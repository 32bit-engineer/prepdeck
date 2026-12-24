"""User-defined problem lists. A problem is referenced as 'bank:<slug>' (problem bank) or 'problem:<id>' (generated)."""

import html
import time
from typing import Any, Dict, List

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import Route

from api import bank, db


def canonical(ref: str) -> str:
    """One reference per problem: an opened bank problem has a history id too, and must not be listed twice."""
    kind, _, key = str(ref).partition(":")
    if kind == "bank" and bank.get(key):
        return f"bank:{key}"
    if kind == "problem" and key.isascii() and key.isdigit():
        p = db.get_problem(int(key))
        if p:
            return f"bank:{p['bank_slug']}" if p["bank_slug"] else f"problem:{p['id']}"
    raise ValueError("That problem no longer exists.")


def overview(ref: str = "") -> List[Dict[str, Any]]:
    rows = db.query(
        """SELECT l.id, l.name, COUNT(i.ref) AS count, COALESCE(MAX(CASE WHEN i.ref = ? THEN 1 END), 0) AS has
           FROM lists l LEFT JOIN list_items i ON i.list_id = l.id GROUP BY l.id, l.name, l.created ORDER BY l.created, l.id""", ref)
    return [{**r, "has": bool(r["has"])} for r in rows]


def create(name: str) -> int:
    name = " ".join(str(name or "").split())[:60]
    if not name:
        raise ValueError("Give the list a name.")
    try:
        return db.execute("INSERT INTO lists (name, created) VALUES (?,?)", name, time.time())
    except db.IntegrityError:
        raise ValueError(f'You already have a list called "{name}".')


def delete(list_id: int) -> None:
    with db.connect() as con:
        con.execute("DELETE FROM list_items WHERE list_id = ?", (list_id,))
        con.execute("DELETE FROM lists WHERE id = ?", (list_id,))


def put(list_id: int, ref: str, on: bool) -> None:
    if on:
        ref = canonical(ref)
        with db.transaction() as con:
            if not con.execute("SELECT 1 FROM lists WHERE id = ?", (list_id,)).fetchone():
                raise ValueError("That list no longer exists.")
            con.execute("INSERT INTO list_items (list_id, ref, added) VALUES (?,?,?) ON CONFLICT DO NOTHING", (list_id, ref, time.time()))
    elif not db.query("SELECT 1 FROM lists WHERE id = ?", list_id):
        raise ValueError("That list no longer exists.")
    else:
        db.execute("DELETE FROM list_items WHERE list_id = ? AND ref = ?", list_id, ref)


def items(list_id: int) -> List[Dict[str, Any]]:
    """The problems in a list, newest first. Ones that no longer exist are left out. Looked up in bulk: one query per source, not per row."""
    rows = [(r["ref"], *r["ref"].partition(":")[::2]) for r in db.query("SELECT ref FROM list_items WHERE list_id = ? ORDER BY added DESC, ref DESC", list_id)]
    slugs = [key for ref, kind, key in rows if kind == "bank"]
    ids = [n for ref, kind, key in rows if kind != "bank" and (n := db.sane_id(key))]
    in_bank = bank.info(slugs) if slugs else {}
    solved_slugs = bank.solved() if slugs else {}
    mine, accepted = {}, set()
    if ids:
        marks = ",".join("?" * len(ids))
        mine = {p["id"]: p for p in db.query(f"SELECT id, title, difficulty FROM problems WHERE id IN ({marks})", *ids)}
        accepted = {r["problem_id"] for r in db.query(
            f"""SELECT DISTINCT a.problem_id FROM submissions s JOIN attempts a ON a.id = s.attempt_id
                WHERE a.problem_id IN ({marks}) AND s.verdict LIKE '%Accepted%'""", *ids)}
    out = []
    for ref, kind, key in rows:
        if kind == "bank":
            if key in in_bank:
                p = in_bank[key]
                out.append({"ref": ref, "title": p["title"], "difficulty": p["difficulty"], "solved": key in solved_slugs, "act": "solve", "key": key})
        elif (n := db.sane_id(key)) in mine:
            p = mine[n]
            out.append({"ref": ref, "title": p["title"], "difficulty": p["difficulty"], "solved": p["id"] in accepted, "act": "retry", "key": key})
    return out


def button_html(ref: str, title: str) -> str:
    return f'<button type="button" class="add-list" data-list="{html.escape(ref)}" data-title="{html.escape(title)}">Add to list</button>'


def read(request) -> JSONResponse:
    try:
        return JSONResponse(overview(canonical(request.query_params.get("ref", ""))))
    except ValueError as err:
        return JSONResponse({"error": str(err)}, 400)


async def write(request) -> JSONResponse:
    # JSON only: another website can't send this content type here without a preflight
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        return JSONResponse({"error": "Expected JSON."}, 415)
    try:
        return await run_in_threadpool(_write, await request.json())
    except (KeyError, TypeError, OverflowError):
        return JSONResponse({"error": "That request was incomplete."}, 400)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, 400)


def _write(body) -> JSONResponse:
    ref = canonical(body["ref"])
    if body.get("name") is not None:
        with db.transaction():
            put(create(body["name"]), ref, True)
    else:
        put(int(body["list_id"]), ref, bool(body["on"]))
    return JSONResponse(overview(ref))


routes = [Route("/lists", read, methods=["GET"]), Route("/lists", write, methods=["POST"])]
