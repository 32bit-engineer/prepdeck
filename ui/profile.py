"""Profile tab: your own page and everyone else's.

Who you are stands on the left. Yours goes on with the numbers, a year of activity, a mark per interview round, what you did last and what to work on. Others see what you wrote
about yourself, which problem-bank questions you solved, your badges and the solutions you shared. Never your grades, your email, your
code, your chats or your own AI-written problems."""

import collections
import datetime as dt
import html
import json
import re
import time

import gradio as gr

from api import auth, bank, db, game, plan, reset, roadmap, users
from ui import community
from utils.ui import FAILED, box, empty, visible_if

MAX_ABOUT, MAX_NAME, MAX_FIELD, MAX_SKILLS, MAX_SKILL = 300, 40, 80, 10, 25
HANDLE = re.compile(r"[A-Za-z0-9_-]{1,60}")  # nothing that could turn a profile link into another address
PASTED = re.compile(r"(?:https?://)?(?:www\.)?(?:github\.com|linkedin\.com/in)/([^/?#]+).*", re.I)  # a whole address: the name is in it
KINDS = {"coding": "Coding", "lld": "Low-level design", "system_design": "System design", "sql": "SQL", "concepts": "Concepts", "resume": "Resume", "custom": "Custom", "ade": "Build with AI"}
ROUNDS = (("Coding", ("coding", "sql")), ("Low-level design", ("lld",)), ("System design", ("system_design",)), ("Concepts", ("concepts",)), ("Resume", ("resume",)), ("Build with AI", ("ade",)))
LANGUAGES = {"java": "Java", "python": "Python", "cpp": "C++", "javascript": "JavaScript", "c": "C"}
RANK_SECONDS = 300
_ranks: dict = {}

e = html.escape


def _find(name: str):
    name = (name or "").strip()
    rows = db.query("SELECT id, username, about, profile, avatar, created FROM users WHERE lower(username) = lower(?) AND verified = 1",
                    name, shared=True) if name else []
    return rows[0] if rows else None


def _as(user_id: int, work):
    """Run work() on this person's own database."""
    token = users.current.set(user_id)
    try:
        return work()
    finally:
        users.current.reset(token)


def records(user_id: int) -> dict:
    """What this person has done, from their own database."""
    def read():
        rows = db.query("""SELECT s.created_at AS at, s.verdict, COALESCE(NULLIF(s.lang, ''), a.lang) AS lang, p.bank_slug AS slug, p.title, p.difficulty
                           FROM submissions s JOIN attempts a ON a.id = s.attempt_id JOIN problems p ON p.id = a.problem_id
                           WHERE s.verdict != '' ORDER BY s.created_at""")
        solved, languages = {}, collections.defaultdict(set)
        for r in rows:
            if r["slug"] and "Accepted" in r["verdict"]:
                solved[r["slug"]] = r
                languages[r["lang"]].add(r["slug"])
        return {"solved": solved, "languages": {k: len(v) for k, v in languages.items()},
                "patterns": roadmap.progress() if bank.count() else {},
                "game": (now := game.state()), "badges": [b for b in now["badges"] if b["have"] >= b["need"]]}
    return _as(user_id, read)


def _solved_counts() -> dict:
    """Problems solved per account, for the rank. shortcut: reads every account's database, kept for 5 minutes; with thousands of
    accounts keep a count in the shared database instead."""
    at, counts = _ranks.get(db.home(), (0, {}))
    if time.time() - at > RANK_SECONDS:
        sql = """SELECT COUNT(DISTINCT p.bank_slug) AS n FROM submissions s JOIN attempts a ON a.id = s.attempt_id
                 JOIN problems p ON p.id = a.problem_id WHERE p.bank_slug != '' AND s.verdict LIKE '%Accepted%'"""
        ids = [r["id"] for r in db.query("SELECT id FROM users WHERE verified = 1", shared=True)]
        counts = {uid: _as(uid, lambda: db.query(sql)[0]["n"]) for uid in ids}
        _ranks[db.home()] = (time.time(), counts)
    return counts


def ago(at: float) -> str:
    """How long ago, as HTML: words for the last week, then the date. The full date is in the tooltip."""
    seconds, then = max(0, int(time.time() - at)), time.localtime(at)
    words = "just now"
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = seconds // size
            words = f"{n} {unit}{'s' if n != 1 else ''} ago"
            break
    if seconds >= 7 * 86400:
        words = f"{then.tm_mday} {time.strftime('%b' if then.tm_year == time.localtime().tm_year else '%b %Y', then)}"
    return f'<time title="{then.tm_mday} {time.strftime("%b %Y, %H:%M", then)}">{words}</time>'


# ---------------------------------------------------------------- drawing

def _icon(paths: str) -> str:
    return f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{paths}</svg>'


ICONS = {
    "github": '<path d="M9 19c-4 1.500-4-2-6-2.500M15 21v-3.500c0-1 .100-1.500-.500-2 3-.300 5.500-1.500 5.500-6a4.600 4.600 0 0 0-1.300-3.200 4.200 4.200 0 0 0-.100-3.200s-1-.300-3.400 1.300a11.600 11.600 0 0 0-6 0C6.800 2.800 5.800 3.100 5.800 3.100a4.200 4.200 0 0 0-.100 3.200A4.600 4.600 0 0 0 4.400 9.500c0 4.500 2.500 5.700 5.500 6-.600.500-.600 1.200-.500 2V21"/>',
    "work": '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M3 12h18"/>',
    "location": '<path d="M12 21s7-6 7-11a7 7 0 0 0-14 0c0 5 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>',
    "school": '<path d="M2 9l10-5 10 5-10 5zM6 11.500V16c2 2 10 2 12 0v-4.500"/>',
    "linkedin": '<path d="M5 9v11M5 4.500v.010M10 20V9M10 13c0-5 9-6 9 1v6"/>',
}


def picture_html(name: str, avatar: str) -> str:
    return f'<img class="avatar" src="{community.IMAGE_PATH}{e(avatar)}" alt="">' if avatar else f'<span class="avatar" aria-hidden="true">{e(name[:1].upper())}</span>'


def _head(user, own: bool) -> str:
    """Who this is: picture, names, what they wrote, where to find them."""
    info = json.loads(user["profile"] or "{}")
    name = info.get("name")
    handle = f'<p class="muted">@{e(user["username"])}</p>' if name else ""
    about = f'<p class="about">{e(user["about"])}</p>' if user["about"] else ""
    lines = "".join(f'<li>{_icon(ICONS[key])}<span>{e(info[key])}</span></li>' for key in ("work", "location", "school") if info.get(key))
    lines += "".join(f'<li>{_icon(ICONS[key])}<a href="{address}{e(info[key])}" target="_blank" rel="noopener noreferrer nofollow">{e(info[key])}</a></li>'
                     for key, address in (("github", "https://github.com/"), ("linkedin", "https://www.linkedin.com/in/")) if info.get(key))
    skills = "".join(f'<span class="chip">{e(s)}</span>' for s in info.get("skills", []))
    followers, following = (db.query(f"SELECT COUNT(*) AS n FROM follows WHERE {side} = ?", user["id"], shared=True)[0]["n"] for side in ("followed", "follower"))
    back = '' if own else '<a class="back" href="#achievements" data-people>Back to people</a>'
    return (f'<div class="profile">{back}<div class="who">{picture_html(name or user["username"], user["avatar"])}<div><h1>{e(name or user["username"])}</h1>{handle}</div></div>{about}'
            f'<a class="follows" href="#achievements" data-people><b>{followers}</b> follower{"s" if followers != 1 else ""} <b>{following}</b> following</a>'
            f'{f"<ul class=about-lines>{lines}</ul>" if lines else ""}{f"<div class=facts>{skills}</div>" if skills else ""}</div>')


def _numbers(cells: list) -> str:
    """The strip on top: [(label, value html, line under it)]."""
    return f'<section class="numbers">{"".join(f"<div><span>{label}</span><b>{value}</b><small>{under}</small></div>" for label, value, under in cells)}</section>'


def _solved(got) -> tuple:
    kinds = collections.Counter(r["difficulty"] for r in got["solved"].values())
    split = ", ".join(f"{kinds[d]} {d.lower()}" for d in ("Easy", "Medium", "Hard") if kinds[d])
    return "Solved", len(got["solved"]), split or "Problems from the problem bank"


def _own_numbers(got) -> str:
    grades = [r["score"] for r in db.query(f"SELECT a.score FROM attempts a JOIN problems p ON p.id = a.problem_id WHERE a.score IS NOT NULL AND a.mode = 'interview' AND {db.ONCE}")]
    now = got["game"]
    return _numbers([
        _solved(got),
        ("Interview average", f"{sum(grades) / len(grades):.1f}<i>/5</i>" if grades else "-", f"{len(grades)} graded" if grades else '<a href="#interview">Take your first one</a>'),
        ("Streak", f'{now["streak"]}<i> day{"s" if now["streak"] != 1 else ""}</i>', "Keep it going today" if now["streak"] else "Do one thing today to start one"),
        (f'Level {now["level"]}', e(now["name"]), f'{now["to_go"]:,} XP to {e(now["next"])}' if now["next"] else f'{now["xp"]:,} XP'),
    ])


def _calendar(today: dt.date = None) -> str:
    """A year of days, a column per week, darker to brighter by how much was done."""
    today, days = today or dt.date.today(), plan.daily()
    monday, month, weeks = today - dt.timedelta(today.weekday() + 52 * 7), None, ""
    active = sum(1 for d in days if d and monday.isoformat() <= d <= today.isoformat())
    for w in range(53):
        cells, first = "", monday + dt.timedelta(7 * w)
        for day in (first + dt.timedelta(i) for i in range(7)):
            n = sum(days.get(day.isoformat(), {}).values())
            cells += f'<i data-n="{0 if not n else 1 if n < 2 else 2 if n < 4 else 3 if n < 7 else 4}" title="{day.day} {day:%b %Y}: {n or "nothing"}{" done" if n else ""}"></i>' if day <= today else "<i></i>"
        label, month = (f"{first:%b}" if first.month != month and w < 51 else ""), first.month
        weeks += f'<div{" class=old" if w < 27 else ""}><small>{label if w else ""}</small>{cells}</div>'
    said = f'{active} active day{"s" if active != 1 else ""} in the last year'
    return (f'<section class="card"><div class="card-top"><h2>Activity</h2><small class="muted">{said}</small></div>'
            f'<div class="yearmap" role="img" aria-label="{said}">{weeks}</div></section>')


def _rounds() -> str:
    """Your interviews, a line per round of a real loop. From your own database, and never drawn for anyone else."""
    rows = db.query(f"""SELECT p.type, a.score FROM attempts a JOIN problems p ON p.id = a.problem_id
                       WHERE a.score IS NOT NULL AND a.mode = 'interview' AND {db.ONCE} ORDER BY a.id DESC""")
    out = ""
    for name, types in ROUNDS:
        scores = [r["score"] for r in rows if r["type"] in types]
        last = scores[:6][::-1]
        if last:
            mark = sum(last) / len(last)
            state = "Ready" if mark >= 4 else "Getting there" if mark >= 3 else "Needs work"
            bars = "".join(f'<i style="height:{max(8, 20 * s):.0f}%"></i>' for s in last) if len(last) > 1 else ""  # one bar compares nothing, and looks like a cursor
            out += (f'<li><b>{name}</b><span class="marks" role="img" aria-label="Last scores: {", ".join(f"{s:g}" for s in last)}">{bars}</span><u>{mark:.1f}</u>'
                    f'<small><span class="state" title="{"Early days: fewer than 3 grades" if len(scores) < 3 else ""}">{state}</span><br>{len(scores)} graded</small></li>')
        else:
            out += f'<li class="untried"><b>{name}</b><span class="marks"></span><u>-</u><small>Not tried<br><a href="#interview">Try one</a></small></li>'
    return f'<section class="card rounds"><h2>Rounds</h2><ul>{out}</ul></section>'


def _strengths(patterns: dict) -> tuple:
    """(names of the three patterns furthest along, the three to work on next), each with how much of it is done."""
    share = lambda n: patterns[n]["done"] / patterns[n]["total"]
    started = sorted((n for n in patterns if patterns[n]["done"]), key=share, reverse=True)
    strong = [n for n in started if share(n) >= 0.5][:3]
    weak = [n for n in reversed(started) if n not in strong and share(n) < 1][:3]
    nxt = roadmap.next_up(patterns) if patterns else ""
    if len(weak) < 3 and nxt and nxt not in weak + strong:
        weak.append(nxt)
    return strong, weak


def work_on_next(patterns: dict) -> str:
    return _patterns(patterns)[0]


def _patterns(patterns: dict) -> tuple:
    """(what to practise next, what is going well), each with how far along it is."""
    strong, weak = _strengths(patterns)

    def line(n, action=""):
        done, total = patterns[n]["done"], patterns[n]["total"]
        return (f'<li><div><b>{e(n)}</b><div class="track"><i class="{"green" if done * 2 >= total else ""}" style="width:{100 * done // total}%"></i></div></div>'
                f'<small>{done} of {total}</small>{action}</li>')
    go = lambda n: f'<button type="button" class="quiet" data-bridge="problems_bridge" data-act="ladder" data-key="{e(n)}" data-go="#problems" data-first="1">Practice</button>'
    part = lambda title, rows: f'<section class="card patterns"><div class="card-top"><h2>{title}</h2></div><ul class="rows">{rows}</ul></section>' if rows else ""
    return part("Work on next", "".join(line(n, go(n)) for n in weak)), part("Strong", "".join(map(line, strong)))


def _list(title: str, rows: list, more: str = "") -> str:
    """A card of rows: [(title html, second line, what is on the right)]."""
    items = "".join(f"<li><div>{name}<small>{line}</small></div>{right}</li>" for name, line, right in rows)
    return f'<section class="card"><div class="card-top"><h2>{title}</h2>{more}</div><ul class="rows">{items}</ul></section>' if rows else ""


def latest(many: int = 7) -> str:
    """Your last interviews and practice sessions, with how each went."""
    db.expire_stale()
    rows = db.query("""SELECT p.id, p.title, p.type, p.difficulty, a.score, a.started_at, a.mode, a.status
                       FROM attempts a JOIN problems p ON p.id = a.problem_id ORDER BY a.id DESC LIMIT ?""", many)
    return _list("Latest", [(f'<a href="#history/{r["id"]}">{e(r["title"])}</a>', f'{e(KINDS.get(r["type"], r["type"]))}, {e(r["difficulty"])}', f'{status_badge(r)}<small>{ago(r["started_at"])}</small>')
                            for r in rows], '<a class="quiet" href="#history">See history</a>')


def _shared(user_id: int) -> str:
    posts = db.query("SELECT id, slug, lang, title, created FROM community_solutions WHERE user_id = ? ORDER BY id DESC LIMIT 20", user_id, shared=True)
    names = bank.info([p["slug"] for p in posts]) if posts and bank.count() else {}
    return _list("Shared solutions", [(f'<a href="/problem/{e(p["slug"])}">{e(p["title"])}</a>', f'{e(names.get(p["slug"], {}).get("title", p["slug"]))}, {e(LANGUAGES.get(p["lang"], p["lang"]))}', f'<small>{ago(p["created"])}</small>')
                                      for p in posts])


def _badges(got) -> str:
    if not got["badges"]:
        return ""
    chips = "".join(f'<span class="chip" title="{e(b["how"])}">{e(b["name"])}</span>' for b in reversed(got["badges"]))
    return f'<section class="card"><div class="card-top"><h2>Badges</h2><a class="quiet" href="#achievements">See all</a></div><div class="facts">{chips}</div></section>'


def _columns(left: str, right: str) -> str:
    return f'<div class="sheet-cols"><div>{left}</div><div>{right}</div></div>' if left and right else left + right


def _public(got, posts: str) -> str:
    """What everyone may see of someone's work: problem-bank questions only."""
    langs = [f"{e(LANGUAGES.get(k, k))} {n}" for k, n in sorted(got["languages"].items(), key=lambda kv: -kv[1])]
    strong = list(map(e, _strengths(got["patterns"])[0]))
    recent = sorted(got["solved"].values(), key=lambda s: -s["at"])[:7]
    solved = _list("Recently solved", [(f'<a href="/problem/{e(s["slug"])}">{e(s["title"])}</a>', e(s["difficulty"]), f'<small>{ago(s["at"])}</small>') for s in recent])
    if not (recent or posts):
        return empty("Nothing to show yet", "They have not solved or shared anything so far.") + _badges(got)
    cells = [_solved(got)]
    if langs:
        cells.append(("Main language", langs[0].rsplit(" ", 1)[0], "Solved with " + ", ".join(langs)))
    if strong:
        cells.append(("Strongest pattern", strong[0], ", ".join(strong[1:]) or "More than half done"))
    return _numbers(cells) + _columns(solved, posts + _badges(got))


def status_badge(r) -> str:
    if r["score"] is not None:
        tone = "green" if r["score"] >= 4 else "amber" if r["score"] >= 3 else "red"
        return f'<span class="badge {tone}">{r["score"]:g}/5</span>'
    if r["mode"] == "practice":
        return '<span class="badge">Practice</span>'
    return {"expired": '<span class="badge amber">Closed</span>', "active": '<span class="badge amber">In progress</span>'}.get(r["status"], '<span class="badge">Not graded</span>')


def render(name: str) -> tuple:
    """(who this is, everything beside it, what stands under who this is) for one person."""
    user = _find(name)
    if not user:
        return "", empty("No one has that username", "They may have changed it, or the link has a typo.", '<a class="cta" href="#achievements" data-people>Find people</a>'), ""
    own, got = user["id"] == users.current.get(), records(user["id"])
    posts = _shared(user["id"])
    body = _own_numbers(got) + _calendar() + _rounds() + latest() + posts if own else _public(got, posts)
    return _head(user, own), f'<div class="profile page">{body}</div>', f'<div class="profile page">{"".join(_patterns(got["patterns"]))}{_badges(got)}</div>' if own else ""


def page(name: str) -> str:
    return "".join(render(name))


# ---------------------------------------------------------------- actions

def follows(name: str) -> bool:
    user = _find(name)
    return bool(user) and bool(db.query("SELECT 1 FROM follows WHERE follower = ? AND followed = ?", users.current.get() or 0, user["id"], shared=True))


def follow(name: str) -> bool:
    """Follow, or stop following. Returns whether you follow them now."""
    user, me = _find(name), users.current.get()
    if not user or not me or user["id"] == me:
        return False
    if follows(name):
        db.execute("DELETE FROM follows WHERE follower = ? AND followed = ?", me, user["id"], shared=True)
        return False
    db.execute("INSERT INTO follows (follower, followed) VALUES (?,?) ON CONFLICT DO NOTHING", me, user["id"], shared=True)
    return True


def save(username: str, about: str, name: str = "", work: str = "", location: str = "", school: str = "",
         github: str = "", linkedin: str = "", skills: str = "") -> dict:
    """Save your profile, or return what is wrong with which field."""
    uid = users.current.get()
    about = (about or "").strip()
    info = {k: (v or "").strip() for k, v in (("name", name), ("work", work), ("location", location), ("school", school), ("github", github), ("linkedin", linkedin))}
    for k in ("github", "linkedin"):
        info[k] = PASTED.sub(r"\1", info[k]).lstrip("@")
    info["skills"] = list(dict.fromkeys(s.strip() for s in (skills or "").split(",") if s.strip()))
    limits = {"name": MAX_NAME, "work": MAX_FIELD, "location": MAX_FIELD, "school": MAX_FIELD}
    wrong = {k: f"Use at most {n} characters." for k, n in limits.items() if len(info[k]) > n}
    if len(about) > MAX_ABOUT:
        wrong["about"] = f"Use at most {MAX_ABOUT} characters."
    for k in ("github", "linkedin"):
        if info[k] and not HANDLE.fullmatch(info[k]):
            wrong[k] = "Give your user name: letters, digits, - and _."
    long = next((s for s in info["skills"] if len(s) > MAX_SKILL), None)
    if long:
        wrong["skills"] = f'"{long[:MAX_SKILL]}..." is too long: at most {MAX_SKILL} characters each.'
    elif len(info["skills"]) > MAX_SKILLS:
        wrong["skills"] = f"Name at most {MAX_SKILLS} skills."
    if not wrong:  # last, because a change of username counts from now
        try:
            auth.change_username(uid, username)
        except auth.AuthError as err:
            wrong["username"] = str(err)
    if not wrong:
        db.execute("UPDATE users SET about = ?, profile = ? WHERE id = ?", about, json.dumps(info), uid, shared=True)
    return wrong


def set_picture(path: str) -> str:
    """Use the uploaded file as your picture; no path takes the picture away."""
    uid = users.current.get()
    name = ""
    if path:
        try:
            with open(path, "rb") as f:
                raw = f.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                return "Pictures can be 2 MB at most."
            name = community.save_image(uid, raw).rsplit("/", 1)[1]
        except ValueError as err:
            return str(err)
    old = db.query("SELECT avatar FROM users WHERE id = ?", uid, shared=True)[0]["avatar"]
    db.execute("UPDATE users SET avatar = ? WHERE id = ?", name, uid, shared=True)
    db.execute("""DELETE FROM community_images WHERE id = ? AND user_id = ? AND NOT EXISTS
                  (SELECT 1 FROM community_solutions WHERE instr(notes, ?) > 0)""", old, uid, old, shared=True)
    return "Picture saved." if name else "Picture removed."


# ---------------------------------------------------------------- the tab

BOXES = ("username", "about", "name", "work", "location", "school", "github", "linkedin", "skills")
RESET_NOTE = ("It is deleted for good, with everything that depends on it: History entries, plan ticks, list and saved entries, sprint reviews. "
              "Your rank, streaks, quests and badges are worked out from this data, so they start again too.")


def _mine() -> dict:
    """What the form shows, by field."""
    rows = db.query("SELECT username, about, profile, avatar FROM users WHERE id = ?", users.current.get() or 0, shared=True)
    row = rows[0] if rows else {"username": "", "about": "", "profile": "", "avatar": ""}
    info = json.loads(row["profile"] or "{}")
    return {"username": row["username"], "about": row["about"], "avatar": row["avatar"], "skills": ", ".join(info.get("skills", [])),
            **{k: info.get(k, "") for k in ("name", "work", "location", "school", "github", "linkedin")}}


def name_rule() -> str:
    wait = auth.rename_from(users.current.get())
    return f"3 to 20 letters and digits. You can change it once every {auth.RENAME_DAYS} days" + (f", next on {time.strftime('%d %b %Y', time.localtime(wait))}." if wait > time.time() else ".")


def show(name: str):
    """The page of one person (no name is yourself), in the order of `outputs` below."""
    me = _mine()["username"]
    found = _find(name or me)
    who = found["username"] if found else ""
    own = bool(who) and who == me
    return (who, *render(who or name or me), gr.update(visible=visible_if(own)), gr.update(visible=visible_if(bool(who) and not own), value="Unfollow" if follows(who) else "Follow"),
            gr.update(visible=visible_if(bool(who))), box(True), box(), gr.update(visible=visible_if(own)))


def get_profile_ui() -> None:
    with gr.Tab("Profile") as tab:
        with gr.Column(elem_id="profile_page"):
            with gr.Column(elem_id="profile_sheet") as sheet:
                with gr.Row(elem_id="profile_head"):
                    head = gr.HTML()
                    with gr.Row(elem_classes=["button-row"]):
                        edit_btn = gr.Button("Edit profile", size="sm", visible="hidden")
                        follow_btn = gr.Button("Follow", size="sm", variant="primary", visible="hidden")
                        share_btn = gr.Button("Share", size="sm", visible="hidden")
                main = gr.HTML(FAILED)
                side = gr.HTML(elem_id="profile_side")
                with gr.Column(elem_id="profile_reset", visible="hidden") as reset_box:  # your own page only
                    gr.HTML('<h2>Reset progress</h2><p class="muted">Delete what you have done here and start again. Your account and this profile stay.</p>')
                    reset_open = gr.Button("Choose what to reset", size="sm", variant="stop", scale=0, min_width=180)
                    with gr.Column(elem_classes=["off"]) as reset_panel:
                        picks = gr.CheckboxGroup(show_label=False, container=False, elem_id="reset_choices")
                        gr.HTML(f'<p class="muted">{RESET_NOTE}</p>')
                        with gr.Row(elem_classes=["button-row"]):
                            reset_go = gr.Button("Delete for good", size="sm", variant="stop", elem_id="reset_go", elem_classes=["confirm"], scale=0, min_width=150, interactive=False)
                            reset_cancel = gr.Button("Cancel", size="sm", scale=0, min_width=90)
            with gr.Column(elem_classes=["off"], elem_id="profile_form") as form:
                gr.HTML('<div class="page-head"><h1>Edit profile</h1><p>Everyone who uses this site can see this.</p></div>')
                with gr.Row(elem_id="profile_picture", elem_classes=["button-row"]):
                    face = gr.HTML()
                    upload = gr.UploadButton("Change picture", file_types=["image"], size="sm", scale=0, min_width=150)
                    no_picture = gr.Button("Remove", size="sm", scale=0, min_width=90)
                    gr.HTML('<p class="muted">Up to 2 MB.</p>')
                with gr.Row():
                    display = gr.Textbox(label="Name", max_lines=1, max_length=MAX_NAME, min_width=240)
                    name_box = gr.Textbox(label="Username", max_lines=1, max_length=20, min_width=240)
                about_box = gr.Textbox(label="About you", lines=3, max_length=MAX_ABOUT)
                with gr.Row():
                    work = gr.Textbox(label="Work", placeholder="Company, role", max_lines=1, max_length=MAX_FIELD, min_width=240)
                    location = gr.Textbox(label="Location", max_lines=1, max_length=MAX_FIELD, min_width=240)
                with gr.Row():
                    school = gr.Textbox(label="School", max_lines=1, max_length=MAX_FIELD, min_width=240)
                    skills = gr.Textbox(label="Skills", placeholder="Java, Kafka, PostgreSQL", max_lines=1, min_width=240)
                with gr.Row():
                    github = gr.Textbox(label="GitHub user name", max_lines=1, max_length=120, min_width=240)
                    linkedin = gr.Textbox(label="LinkedIn user name", max_lines=1, max_length=120, min_width=240)
                with gr.Row(elem_classes=["button-row"], elem_id="profile_save"):
                    save_btn = gr.Button("Save changes", size="sm", variant="primary", scale=0, min_width=140)
                    cancel_btn = gr.Button("Cancel", size="sm", scale=0, min_width=90, elem_id="profile_cancel")  # bridge.js asks first when something would be lost
            shown = gr.Textbox("", show_label=False, container=False, elem_id="profile_shown", elem_classes=["offscreen"])  # whose page this is
            bridge = gr.Textbox("", show_label=False, container=False, elem_id="profile_bridge", elem_classes=["offscreen"])  # another person, asked for by a link (ui/assets/bridge.js)
            go = gr.Button(elem_id="profile_bridge_go", elem_classes=["offscreen"])

        outputs = [shown, head, main, side, edit_btn, follow_btn, share_btn, sheet, form, reset_box]
        boxes = [name_box, about_box, display, work, location, school, github, linkedin, skills]

        def hints(wrong: dict) -> list:
            """The line under each field: what is wrong with it, or its rule."""
            return [gr.update(info=wrong.get(k) or (name_rule() if k == "username" else "Separated by commas." if k == "skills" else None), elem_classes=["wrong"] if k in wrong else []) for k in BOXES]

        def faces():
            me = _mine()
            return f'<div class="profile">{picture_html(me["name"] or me["username"], me["avatar"])}</div>', gr.update(interactive=bool(me["avatar"]))

        def edit():
            me = _mine()
            fields = [{**hint, "value": me[k]} for k, hint in zip(BOXES, hints({}))]
            return (box(), box(True), box(), *faces(), *fields)

        def keep(*values):
            wrong = save(*values)
            if wrong:
                gr.Warning("Not saved. Look at the marked field." if len(wrong) == 1 else "Not saved. Look at the marked fields.", duration=8)
                return (*[gr.update()] * len(outputs), *hints(wrong))
            gr.Info("Profile saved.", duration=4)
            return (*show(""), *hints({}))

        def toggle_follow(name):
            following = follow(name)
            return gr.update(value="Unfollow" if following else "Follow"), render(name)[0]

        def picture(path):
            message = set_picture(path)
            (gr.Info if message.startswith("Picture") and message.endswith("ed.") else gr.Warning)(message, duration=4)
            return faces()

        def open_reset():
            n = reset.counts()
            return box(True), gr.update(choices=[(f"{label} ({n[k]}): {what}", k) for k, (label, what, _, _) in reset.GROUPS.items()], value=[]), gr.update(interactive=False)

        def do_reset(chosen):
            gr.Info("Deleted: " + ", ".join(reset.reset(chosen)) + ".", duration=4)
            return box(), gr.update(value=[]), gr.update(interactive=False)

        tab.select(show, inputs=[bridge], outputs=outputs, js="() => new URLSearchParams(location.search).get('profile') || ''")
        go.click(lambda m: show(json.loads(m)["key"]), inputs=[bridge], outputs=outputs)
        edit_btn.click(edit, outputs=[sheet, form, reset_panel, face, no_picture] + boxes).then(fn=None, js="() => window.profileOpened()")
        cancel_btn.click(lambda: show(""), outputs=outputs)
        follow_btn.click(toggle_follow, inputs=[shown], outputs=[follow_btn, head])
        # the page sends the link back when it could not be copied: there is no clipboard outside https and localhost
        share_btn.click(lambda link: gr.Warning(f"Could not copy the link. It is {e(link)}", duration=None) if link else gr.Info("Link copied.", duration=4), inputs=[shown],
                        js="""async (n) => { const link = location.origin + '/?profile=' + encodeURIComponent(n) + '#profile';
                              try { await navigator.clipboard.writeText(link); return ''; } catch { return link; } }""")
        upload.upload(picture, inputs=[upload], outputs=[face, no_picture])
        no_picture.click(lambda: picture(None), outputs=[face, no_picture])
        save_btn.click(keep, inputs=boxes, outputs=outputs + boxes).then(fn=None, js="() => window.refreshAccount?.()")
        reset_open.click(open_reset, outputs=[reset_panel, picks, reset_go])
        reset_cancel.click(lambda: box(), outputs=[reset_panel], queue=False)
        picks.input(lambda v: gr.update(interactive=bool(v)), inputs=[picks], outputs=[reset_go], show_progress="hidden")
        reset_go.click(do_reset, inputs=[picks], outputs=[reset_panel, picks, reset_go]).then(lambda: show(""), outputs=outputs).then(fn=None, js="() => window.refreshAccount?.()")
