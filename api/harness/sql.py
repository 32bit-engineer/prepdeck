"""Runs a candidate's SQL on a problem's sample tables, in memory. job.json: [setups, queries], each the same SQL written for different databases;
the first that works counts. Prints one line of JSON: {"setup": error}, {"error": error}, {} when nothing returned rows, or the last result as
{"columns", "rows", "count", "more"}."""
import json
import sqlite3
from datetime import datetime

SHOWN, COUNTED, CELL = 15, 1000, 100


def trunc(unit, day):
    """Postgres's DATE_TRUNC, for the units a reporting query uses."""
    keep = {"year": 4, "month": 7, "day": 10}[unit.lower()]
    return day and day[:keep] + "-01-01"[keep - 4:] if keep < 10 else day and day[:10]


# what MySQL and Postgres have and SQLite does not. A date is text here: 2024-01-31 10:00:00
FUNCTIONS = {name: (1, lambda day, at=at, to=to: day and int(day[at:to] or 0)) for name, at, to in
             (("YEAR", 0, 4), ("MONTH", 5, 7), ("DAY", 8, 10), ("HOUR", 11, 13), ("MINUTE", 14, 16))}
FUNCTIONS |= {"LEFT": (2, lambda s, n: s and str(s)[:max(n, 0)]), "RIGHT": (2, lambda s, n: s and (str(s)[-n:] if n > 0 else "")),
              "NOW": (0, lambda: str(datetime.now())[:19]), "DATE_TRUNC": (2, trunc)}


def run(setup, query):
    con = sqlite3.connect(":memory:")
    for name, (args, function) in FUNCTIONS.items():
        con.create_function(name, args, function)
    try:
        con.executescript(setup)
    except (sqlite3.Error, sqlite3.Warning) as e:
        return {"setup": str(e)}
    result, statement = {}, ""
    try:
        for piece in query.split(";"):
            statement += piece + ";"
            if not sqlite3.complete_statement(statement):  # the ; was inside a string or a comment
                continue
            cur = con.execute(statement)
            statement = ""
            if cur.description:
                rows = cur.fetchmany(COUNTED + 1)
                shown = [[v if isinstance(v, (int, float, type(None))) else str(v)[:CELL] for v in r] for r in rows[:SHOWN]]
                result = {"columns": [c[0] for c in cur.description], "rows": shown, "count": min(len(rows), COUNTED), "more": len(rows) > COUNTED}
        if statement.strip("; \n\t"):
            con.execute(statement)  # never completed: let SQLite say what is wrong with it
    except (sqlite3.Error, sqlite3.Warning) as e:
        return {"error": str(e)}
    return result


setups, queries = json.load(open("job.json"))
first = None
for setup in setups:
    for query in queries:
        got = run(setup, query)
        if "setup" in got:
            break
        if first is None or "setup" in first:
            first = got
        if "error" not in got:
            first = got
            break
    first = first or got
    if "setup" not in first:
        break
print(json.dumps(first))
