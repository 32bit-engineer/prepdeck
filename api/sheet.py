"""The plan as an Excel workbook: export it to keep, share or edit, and import one (the same sheet) to make it the plan.

Sheet "Plan" holds the settings (name, minutes a day, study days). Sheet "Sprints" has one row per task, grouped by sprint. A row says
what the task is with plain columns (Kind, Type, Pattern, Difficulty, Problem, Lesson, Quiz), so a sheet written by hand imports too.
Import takes the tasks in the order of the sheet and lays them out again from today; the Sprint, Date and Status columns are for reading,
because sprints are cut from the plan by study time and a new plan starts with nothing done."""

import datetime as dt
import io
import re
import zipfile
from typing import Any, Dict, List

import defusedxml  # noqa: F401  (openpyxl only guards against XML bombs when this is installed)
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from api import bank, learn, plan, sprints

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_BYTES = 2 * 1024 * 1024  # what the app accepts for any request body
MAX_UNPACKED = 20 * 1024 * 1024  # a small file can unpack to a huge one
HEAD = ["Sprint", "Date", "Kind", "Task", "Minutes", "Status", "Type", "Pattern", "Difficulty", "Problem", "Lesson", "Quiz"]
KINDS = {"practice": "Practice", "read": "Read", "quiz": "Quiz"}
TYPES = {"coding": "coding", "dsa": "coding", "lld": "lld", "hld": "system_design", "system design": "system_design", "system_design": "system_design"}
STATUS = {"todo": "To do", "done": "Done", "struggled": "Needs revision"}
NOTES = [
    "Edit the Sprints sheet, then import it from the Plan page to make it your plan.",
    "Tasks are taken in the order of the sheet. Sprint, Date and Status are for reading: the plan is laid out again from today, nothing done.",
    "Kind is Practice, Read or Quiz. Practice needs Type (coding, lld or hld), Pattern and Difficulty (Easy, Medium or Hard); Problem is an optional problem-bank slug.",
    "Read needs Lesson (a Learn topic key). Quiz needs Quiz (dsa, lld, hld, patterns or googliness). Minutes is optional.",
]


def build(p: Dict[str, Any], every: List[Dict[str, Any]]) -> bytes:
    book = Workbook()
    ws = book.active
    ws.title = "Plan"
    ws.append(["Name", p["goal"]])
    ws.append(["Minutes a day", p["minutes"]])
    ws.append(["Study days", ", ".join(plan.WEEKDAYS[i] for i in p["weekdays"])])
    ws.append(["Target date", p["target"]])
    ws.append([])
    for line in NOTES:
        ws.append([line])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 16, 40
    for row in ws.iter_rows(min_row=1, max_row=4, max_col=1):
        row[0].font = Font(bold=True)

    sh = book.create_sheet("Sprints")
    sh.append(HEAD)
    for c in sh[1]:
        c.font = Font(bold=True)
    for s in sprints.build(p, every):
        for t in s["tasks"]:
            d = t["data"]
            sh.append([s["n"], t["day"], KINDS[t["kind"]], t["title"], t["minutes"], STATUS[t["status"]], d.get("type", ""), d.get("topic", ""),
                       d.get("difficulty", ""), d.get("slug", ""), d.get("key", ""), d.get("category", "")])
    sh.freeze_panes = "A2"
    for col, width in zip("ABCDEFGHIJKL", (8, 12, 10, 52, 9, 15, 14, 24, 11, 30, 26, 12)):
        sh.column_dimensions[col].width = width
    for sheet in (ws, sh):  # a title that starts with = would be stored as a formula
        for row in sheet.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    c.data_type = "s"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _cell(v: Any) -> str:
    return "" if v is None else str(v).strip()


def read_tasks(rows: List[List[Any]]) -> List[Dict[str, Any]]:
    """The tasks in a Sprints sheet (first row is the header). Raises ValueError listing the rows that cannot be used."""
    if not rows:
        raise ValueError("The Sprints sheet is empty.")
    names = [_cell(h).lower() for h in rows[0]]
    if "kind" not in names:
        raise ValueError("The Sprints sheet needs a header row with a Kind column. Export a plan to see the layout.")
    col = lambda r, name: _cell(r[names.index(name.lower())]) if name.lower() in names and names.index(name.lower()) < len(r) else ""
    tasks, problems = [], []
    for n, r in enumerate(rows[1:], start=2):
        if not any(_cell(v) for v in r):
            continue
        try:
            tasks.append(_task(lambda name: col(r, name)))
        except ValueError as err:
            problems.append(f"row {n}: {err}")
    if problems:
        raise ValueError("Some rows cannot be used. " + "; ".join(problems[:5]) + (f"; and {len(problems) - 5} more" if len(problems) > 5 else ""))
    if not tasks:
        raise ValueError("The Sprints sheet has no tasks.")
    if len(tasks) > plan.MAX_TASKS:
        raise ValueError(f"A plan can have at most {plan.MAX_TASKS} tasks.")
    return tasks


def _task(get) -> Dict[str, Any]:
    kind = get("Kind").lower()
    if kind == "read":
        key = get("Lesson")
        if not learn.title_of(key):
            raise ValueError(f"there is no Learn topic '{key[:40]}'")
        t = plan.read(key)
    elif kind == "quiz":
        category = get("Quiz").lower()
        if category not in plan.QUIZZES:
            raise ValueError("Quiz must be one of " + ", ".join(plan.QUIZZES))
        t = plan.quiz(category)
    elif kind == "practice":
        type_, topic, level = TYPES.get(get("Type").lower()), plan._text(get("Pattern"), 80), get("Difficulty").capitalize()
        if not type_ or not topic or level not in plan.EASIER:
            raise ValueError("Practice needs Type (coding, lld or hld), Pattern and Difficulty (Easy, Medium or Hard)")
        slug = get("Problem")
        if slug and type_ != "coding":
            raise ValueError("Problem is only for coding tasks")
        if slug:
            found = bank.get(slug)
            if not found:
                raise ValueError(f"there is no problem '{slug[:40]}' in the problem bank")
            t = plan.bank_task(found, topic)
        else:
            t = plan.practice(type_, topic, level)
    else:
        raise ValueError("Kind must be Practice, Read or Quiz")
    minutes = get("Minutes")
    if minutes:
        if not re.fullmatch(r"\d{1,3}(\.0)?", minutes) or not 5 <= int(float(minutes)) <= 480:
            raise ValueError("Minutes must be a whole number from 5 to 480")
        t["minutes"] = int(float(minutes))
    return t


def parse(data: bytes, today: dt.date) -> Dict[str, Any]:
    """Workbook bytes -> {brief, outline, queue, dates, target}. Raises ValueError with something to show the user."""
    if len(data) > MAX_BYTES:
        raise ValueError("That file is too large to be a plan.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ValueError("That file is too large to be a plan.")
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, OSError):
        raise ValueError("That is not an Excel (.xlsx) file.")
    if "Sprints" not in book.sheetnames:
        raise ValueError("The workbook has no Sprints sheet. Export a plan to see the layout.")
    info = {}
    if "Plan" in book.sheetnames:
        for r in book["Plan"].iter_rows(min_row=1, max_row=4, max_col=2, values_only=True):
            info[_cell(r[0]).lower()] = _cell(r[1])
    queue = read_tasks([list(r) for r in book["Sprints"].iter_rows(values_only=True)])
    book.close()
    days = [d for d in re.split(r"[,\s]+", info.get("study days", "")) if d.capitalize() in plan.WEEKDAYS] or plan.WEEKDAYS[:6]
    days = [d.capitalize() for d in days]
    minutes = int(info["minutes a day"]) if re.fullmatch(r"\d{2,3}", info.get("minutes a day", "")) else 90
    week = [plan.WEEKDAYS.index(d) for d in plan.WEEKDAYS if d in days]
    dates = plan.layout([t["minutes"] for t in queue], today, week, max(15, min(720, minutes)))
    name = plan._text(info.get("name"), 80) or "Imported plan"
    brief = plan.check_brief({"name": name, "role": name, "levels": dict.fromkeys(plan.AREAS, "some"), "days": (dates[-1] - today).days + 1,
                              "minutes": minutes, "weekdays": days}, today)
    for t in queue:
        t["data"]["phase"] = 0
    outline = {"summary": "Imported from an Excel sheet.", "phases": [{"title": name, "goal": "The tasks of the sheet, in its order.", "items": []}]}
    return {"brief": brief, "outline": outline, "queue": queue, "dates": dates, "target": dates[-1]}


def export_route(request) -> Response:
    p = plan.current()
    if not p:
        return JSONResponse({"error": "There is no plan to export."}, 404)
    return Response(build(p, plan.tasks()), media_type=XLSX, headers={"Content-Disposition": 'attachment; filename="prepdeck-plan.xlsx"', "Cache-Control": "no-store"})


async def import_route(request) -> JSONResponse:
    # The sheet is the request body. A content type other than the usual form ones means another website cannot send this without a preflight.
    if request.headers.get("content-type", "").split(";")[0] != XLSX:
        return JSONResponse({"error": "Expected an Excel (.xlsx) file."}, 415)
    try:
        made = parse(await request.body(), dt.date.today())
    except ValueError as err:
        return JSONResponse({"error": str(err)}, 400)
    await run_in_threadpool(plan.install, made["brief"], made["outline"], made["queue"], made["dates"], made["target"])
    return JSONResponse({"tasks": len(made["queue"])})


routes = [Route("/plan/export.xlsx", export_route, methods=["GET"]), Route("/plan/import", import_route, methods=["POST"])]
