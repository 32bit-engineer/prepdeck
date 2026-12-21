"""Profile tab: your own page and everyone else's.

Others see what you wrote about yourself, how active you are, which problem-bank questions you solved and your badges. Never your
email, your code, your chats or your own AI-written problems. Your lists, posts and submissions are on your own page only."""

import collections
import datetime as dt
import html
import json
import re
import time

import gradio as gr

from api import auth, bank, db, game, plan, users
from ui import community
from ui.history import TYPE_LABELS, verdict_html, when
from ui.plan import heatmap

MAX_ABOUT, MAX_FIELD, MAX_SKILLS, MAX_SKILL = 300, 80, 10, 25
HANDLE = re.compile(r"[A-Za-z0-9_-]{1,60}")  # nothing that could turn a profile link into another address
LEVELS = ("Easy", "Medium", "Hard")
LANGUAGES = {"java": "Java", "python": "Python", "cpp": "C++", "javascript": "JavaScript", "c": "C"}
RANK_SECONDS = 300
_ranks: dict = {}

e = html.escape


def _find(name: str):
    name = (name or "").strip()
    rows = db.query("SELECT id, username, about, profile, avatar, created FROM users WHERE username = ? COLLATE NOCASE AND verified = 1",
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
        solved, tried, languages = {}, set(), collections.defaultdict(set)
        for r in rows:
            if not r["slug"]:
                continue
            tried.add(r["slug"])
            if "Accepted" in r["verdict"]:
                solved[r["slug"]] = r
                languages[r["lang"]].add(r["slug"])
        return {"solved": solved, "attempting": len(tried - set(solved)), "days": plan.daily(),
                "languages": {k: len(v) for k, v in languages.items()},
                "badges": [b for b in game.state()["badges"] if b["have"] >= b["need"]]}
    return _as(user_id, read)


def _solved_counts() -> dict:
    """Problems solved per account, for the rank. shortcut: reads every account's database, kept for 5 minutes; with thousands of
    accounts keep a count in the shared database instead."""
    at, counts = _ranks.get(str(db.DATA), (0, {}))
    if time.time() - at > RANK_SECONDS:
        sql = """SELECT COUNT(DISTINCT p.bank_slug) AS n FROM submissions s JOIN attempts a ON a.id = s.attempt_id
                 JOIN problems p ON p.id = a.problem_id WHERE p.bank_slug != '' AND s.verdict LIKE '%Accepted%'"""
        ids = [r["id"] for r in db.query("SELECT id FROM users WHERE verified = 1", shared=True)]
        counts = {uid: _as(uid, lambda: db.query(sql)[0]["n"]) for uid in ids}
        _ranks[str(db.DATA)] = (time.time(), counts)
    return counts


def ago(at: float) -> str:
    seconds = max(0, int(time.time() - at))
    for size, unit in ((86400 * 365, "year"), (86400 * 30, "month"), (86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'s' if n != 1 else ''} ago"
    return "just now"


# ---------------------------------------------------------------- drawing

def _icon(paths: str) -> str:
    return f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{paths}</svg>'


ICONS = {
    "work": '<path d="M4 8h16v12H4zM9 8V5h6v3"/>',
    "location": '<path d="M12 21s7-6 7-11.500a7 7 0 0 0-14 0C5 15 12 21 12 21z"/><circle cx="12" cy="9.500" r="2.500"/>',
    "school": '<path d="M2 9l10-5 10 5-10 5zM6 11.500V17c3 2.500 9 2.500 12 0v-5.500"/>',
    "github": '<path d="M9 19c-4 1.500-4-2-6-2.500M15 21v-3.500c0-1 .100-1.500-.500-2 3-.300 5.500-1.500 5.500-6a4.600 4.600 0 0 0-1.300-3.200 4.200 4.200 0 0 0-.100-3.200s-1-.300-3.400 1.300a11.600 11.600 0 0 0-6 0C6.800 2.800 5.800 3.100 5.800 3.100a4.200 4.200 0 0 0-.100 3.200A4.600 4.600 0 0 0 4.400 9.500c0 4.500 2.500 5.700 5.500 6-.600.500-.600 1.200-.500 2V21"/>',
    "linkedin": '<path d="M5 9v11M5 4.500v.010M10 20V9M10 13c0-5 9-6 9 1v6"/>',
}


def _head(user, rank: int, people: int) -> str:
    info = json.loads(user["profile"] or "{}")
    name = info.get("name") or user["username"]
    picture = (f'<img class="avatar" src="{community.IMAGE_PATH}{e(user["avatar"])}" alt="">' if user["avatar"]
               else f'<div class="avatar" aria-hidden="true">{e(name[:1])}</div>')
    followers, following = (db.query(f"SELECT COUNT(*) AS n FROM follows WHERE {side} = ?", user["id"], shared=True)[0]["n"] for side in ("followed", "follower"))
    return (f'<div class="profile"><div class="who">{picture}<div><h2>{e(name)}</h2><div class="muted">{e(user["username"])}</div>'
            f'<p class="rank">Rank <b>{rank}</b> <span class="muted">of {people}</span></p></div></div>'
            f'<div class="follow"><span><b>{following}</b> Following</span><span><b>{followers}</b> Followers</span></div></div>')


def _details(user, got) -> str:
    info = json.loads(user["profile"] or "{}")
    facts = ""
    for key, address in (("work", ""), ("location", ""), ("school", ""), ("github", "https://github.com/"), ("linkedin", "https://www.linkedin.com/in/")):
        value = info.get(key)
        if value:
            text = f'<a href="{address}{e(value)}" target="_blank" rel="noopener noreferrer nofollow">{e(value)}</a>' if address else e(value)
            facts += f'<li title="{key.title()}">{_icon(ICONS[key])}<span>{text}</span></li>'
    skills = "".join(f'<span class="chip">{e(s)}</span>' for s in info.get("skills", []))
    about = f'<p class="about">{e(user["about"])}</p>' if user["about"] else ""

    week = (dt.date.today() - dt.timedelta(6)).isoformat()
    views = db.query("SELECT COUNT(*) AS n, COALESCE(SUM(day >= ?), 0) AS week FROM profile_views WHERE user_id = ?", week, user["id"], shared=True)[0]
    posts = db.query("SELECT COUNT(*) AS n, COALESCE(SUM(created >= ?), 0) AS week FROM community_solutions WHERE user_id = ?",
                     time.time() - 7 * 86400, user["id"], shared=True)[0]
    stats = "".join(f'<div class="stat"><div>{label} <b>{c["n"]}</b></div><span>Last week {c["week"]}</span></div>'
                    for label, c in (("Views", views), ("Solutions", posts)))
    languages = "".join(f'<div class="stat"><span class="chip">{e(LANGUAGES.get(k, k))}</span><span><b>{n}</b> solved</span></div>'
                        for k, n in sorted(got["languages"].items(), key=lambda kv: -kv[1]))
    joined = time.strftime("%B %Y", time.localtime(user["created"]))
    return (f'<div class="profile">{about}<ul class="facts">{facts}</ul><div class="chips">{skills}</div><p class="muted">Joined {joined}</p>'
            f'<section><h3>Community stats</h3>{stats}</section>'
            f'<section><h3>Languages</h3>{languages or "<p class=muted>Nothing solved yet.</p>"}</section></div>')


def _solved_card(got) -> str:
    totals = bank.totals()
    done = collections.Counter(s["difficulty"] for s in got["solved"].values())
    whole = sum(totals.get(k, 0) for k in LEVELS)
    arcs, start = "", 0.0
    for level in LEVELS:  # three quarters of a circle, shared out by how many questions each level has
        share = 75 * (totals.get(level, 0) / whole if whole else 1 / 3)
        length = max(share - 2, 0.1)
        ring = f'<circle class="{level.lower()}{{}}" cx="18" cy="18" r="15.5" pathLength="100" stroke-dasharray="{{:.2f}} 100" stroke-dashoffset="{-start:.2f}"/>'
        arcs += ring.format(" dim", length)
        if done[level]:
            arcs += ring.format("", max(length * min(done[level] / max(totals.get(level, 0), done[level]), 1), 0.1))
        start += share
    boxes = "".join(f'<div class="{k.lower()}">{k}<b>{done[k]}/{totals.get(k, 0)}</b></div>' for k in LEVELS)
    total = len(got["solved"])
    return (f'<div class="card solved-card"><div class="ring3"><svg viewBox="0 0 36 36" aria-hidden="true">{arcs}</svg>'
            f'<div><span><b>{total}</b>/{whole}</span><span>Solved</span><span class="muted">{got["attempting"]} attempting</span></div></div>'
            f'<div class="levels">{boxes}</div></div>')


def _badge_card(got) -> str:
    # badges come in from easiest to hardest, so the last few are the ones worth showing
    shown = "".join(f'<span class="medal got" title="{e(b["name"])}: {e(b["how"])}"><span class="medal-icon {b["icon"]}"></span></span>' for b in got["badges"][-5:])
    names = ", ".join(e(b["name"]) for b in got["badges"]) or "None yet. Solve a problem to get the first."
    return f'<div class="card"><div class="muted">Badges</div><h2>{len(got["badges"])}</h2><div class="medals3">{shown}</div><p class="muted">{names}</p></div>'


def _switch(name: str, panes: list) -> str:
    """Tabs made of radio buttons: [(label, html)], the first one showing."""
    heads = "".join(f'<input type="radio" name="{name}" id="{name}{i}"{" checked" if not i else ""}><label for="{name}{i}">{e(label)}</label>'
                    for i, (label, _) in enumerate(panes))
    return f'<div class="switch">{heads}{"".join(f"<div class=pane>{body}</div>" for _, body in panes)}</div>'


def _rows(items: list, empty: str) -> str:
    return f'<ul class="rows">{"".join(f"<li>{left}<span class=muted>{right}</span></li>" for left, right in items)}</ul>' if items else f'<p class="muted">{e(empty)}</p>'


def status_badge(r) -> str:
    if r["score"] is not None:
        tone = "green" if r["score"] >= 4 else "amber" if r["score"] >= 3 else "red"
        return f'<span class="badge {tone}">{r["score"]:g}/5</span>'
    if r["mode"] == "practice":
        return '<span class="badge">Practice</span>'
    return {"expired": '<span class="badge amber">Closed</span>', "active": '<span class="badge amber">In progress</span>'}.get(r["status"], '<span class="badge">Not graded</span>')


def _attempts() -> str:
    """Your last interviews and practice sessions, with how each went."""
    db.expire_stale()
    rows = db.query("""SELECT p.title, p.type, p.difficulty, a.score, a.started_at, a.mode, a.status
                       FROM attempts a JOIN problems p ON p.id = a.problem_id ORDER BY a.id DESC LIMIT 10""")
    return _rows([(f'<b>{e(r["title"])}</b>', f'{e(r["difficulty"])} · {e(TYPE_LABELS.get(r["type"], r["type"]))} · {status_badge(r)} · {ago(r["started_at"])}')
                  for r in rows], "No interviews yet. Start one from the Interview page.")


def _tabs(user_id: int, got, own: bool) -> str:
    recent = sorted(got["solved"].values(), key=lambda s: -s["at"])[:15]
    panes = [("Recent solved", _rows([(f'<b>{e(s["title"])}</b>', f'{e(s["difficulty"])} · {ago(s["at"])}') for s in recent], "Nothing solved from the problem bank yet."))]
    if own:  # these read your own database
        panes.append(("Recent activity", _attempts()))
        lists = db.query("SELECT l.name, COUNT(i.ref) AS n FROM lists l LEFT JOIN list_items i ON i.list_id = l.id GROUP BY l.id ORDER BY l.name")
        panes.append(("Lists", _rows([(f'<b>{e(r["name"])}</b>', f'{r["n"]} problem{"s" if r["n"] != 1 else ""}') for r in lists], "No lists yet.")))
        posts = db.query("SELECT id, slug, lang, title, created FROM community_solutions WHERE user_id = ? ORDER BY id DESC", user_id, shared=True)
        names = bank.info([p["slug"] for p in posts]) if posts and bank.count() else {}
        panes.append(("My solutions", _rows([(f'<b>{e(p["title"])}</b>', f'#{p["id"]} · {e(names.get(p["slug"], {}).get("title", p["slug"]))} · {e(p["lang"])} · {when(p["created"])}')
                                             for p in posts], "You have not shared a solution yet.")))
        subs = db.query("""SELECT p.title, s.verdict, s.created_at FROM submissions s JOIN attempts a ON a.id = s.attempt_id
                           JOIN problems p ON p.id = a.problem_id WHERE s.verdict != '' ORDER BY s.id DESC LIMIT 50""")
        panes.append(("All submissions", _rows([(f'<b>{e(r["title"])}</b>', f'{verdict_html(r["verdict"])} · {ago(r["created_at"])}') for r in subs], "No submissions yet.")))
    return f'<div class="card">{_switch(f"list{user_id}", panes)}</div>'


def render(name: str) -> tuple:
    """(name, picture and follows; the details under them; everything on the right) for one person."""
    user = _find(name)
    if not user:
        return '<p class="muted">No one has that username.</p>', "", ""
    got = records(user["id"])
    counts = _solved_counts()
    rank = 1 + sum(n > len(got["solved"]) for uid, n in counts.items() if uid != user["id"])
    own = user["id"] == users.current.get()
    main = (f'<div class="profile"><div class="top">{_solved_card(got)}{_badge_card(got)}</div>'
            f'<div class="page">{heatmap(got["days"], dt.date.today(), "Your year" if own else "Activity")}</div>{_tabs(user["id"], got, own)}</div>')
    return _head(user, rank, max(len(counts), rank)), _details(user, got), main


def page(name: str) -> str:
    return "".join(render(name))


# ---------------------------------------------------------------- actions

def viewed(name: str) -> None:
    user, me = _find(name), users.current.get()
    if user and me and user["id"] != me:
        db.execute("INSERT OR IGNORE INTO profile_views VALUES (?,?,?)", user["id"], me, dt.date.today().isoformat(), shared=True)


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
    db.execute("INSERT OR IGNORE INTO follows VALUES (?,?)", me, user["id"], shared=True)
    return True


def save(username: str, about: str, name: str = "", work: str = "", location: str = "", school: str = "",
         github: str = "", linkedin: str = "", skills: str = "") -> str:
    uid = users.current.get()
    about = (about or "").strip()
    info = {k: (v or "").strip() for k, v in (("name", name), ("work", work), ("location", location), ("school", school), ("github", github), ("linkedin", linkedin))}
    info["skills"] = list(dict.fromkeys(s.strip() for s in (skills or "").split(",") if s.strip()))
    if len(about) > MAX_ABOUT or any(len(info[k]) > MAX_FIELD for k in ("name", "work", "location", "school")):
        return f"Too long: About me is limited to {MAX_ABOUT} characters, the other fields to {MAX_FIELD}."
    if any(info[k] and not HANDLE.fullmatch(info[k]) for k in ("github", "linkedin")):
        return "For GitHub and LinkedIn give only your user name there: letters, digits, - and _."
    if len(info["skills"]) > MAX_SKILLS or any(len(s) > MAX_SKILL for s in info["skills"]):
        return f"Up to {MAX_SKILLS} skills of {MAX_SKILL} characters each."
    try:
        auth.change_username(uid, username)
    except auth.AuthError as err:
        return str(err)
    db.execute("UPDATE users SET about = ?, profile = ? WHERE id = ?", about, json.dumps(info), uid, shared=True)
    return "Saved."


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
                  (SELECT 1 FROM community_solutions WHERE instr(notes, ?))""", old, uid, old, shared=True)
    return "Picture saved." if name else "Picture removed."


# ---------------------------------------------------------------- the tab

FIELDS = ("name", "work", "location", "school", "github", "linkedin")


def _mine() -> dict:
    rows = db.query("SELECT username, about, profile FROM users WHERE id = ?", users.current.get() or 0, shared=True)
    row = rows[0] if rows else {"username": "", "about": "", "profile": ""}
    info = json.loads(row["profile"] or "{}")
    return {"username": row["username"], "about": row["about"], **{k: info.get(k, "") for k in FIELDS}, "skills": ", ".join(info.get("skills", []))}


def show(name: str):
    """Everything on the tab for one person (no name is yourself), in the order of `outputs` below."""
    me = _mine()
    names = [r["username"] for r in db.query("SELECT username FROM users WHERE verified = 1 AND username != '' ORDER BY username COLLATE NOCASE", shared=True)]
    found = _find(name or me["username"])
    who = found["username"] if found else None
    own = bool(who) and who == me["username"]
    viewed(who or "")
    wait = auth.rename_from(users.current.get()) if own else 0
    note = f"A username can be changed once every {auth.RENAME_DAYS} days." + (
        f" You can change yours again on {time.strftime('%d %b %Y', time.localtime(wait))}." if wait > time.time() else "")
    head, details, main = render(who or name or me["username"])
    return (gr.update(choices=names, value=who), who or "", head, details, gr.update(value=main, visible=True), gr.update(visible=False),
            gr.update(visible=own), gr.update(visible=bool(who) and not own, value="Unfollow" if follows(who or "") else "Follow"),
            gr.update(visible=bool(who)), note, me["username"], me["about"], *[me[k] for k in FIELDS], me["skills"])


def get_profile_ui() -> None:
    with gr.Tab("Profile") as tab:
        with gr.Column(elem_id="profile_page"):
            with gr.Row():
                people = gr.Dropdown([], value=None, label="Find a user", filterable=True, scale=1)
                mine_btn = gr.Button("My profile", size="sm", scale=0, min_width=120)
            with gr.Row(elem_id="profile_cols"):
                with gr.Column(scale=1, min_width=280):
                    head = gr.HTML()
                    with gr.Row():
                        edit_btn = gr.Button("Edit profile", size="sm", variant="primary", visible=False)
                        follow_btn = gr.Button("Follow", size="sm", variant="primary", visible=False)
                        share_btn = gr.Button("Share profile", size="sm", visible=False)
                    details = gr.HTML()
                with gr.Column(scale=3, min_width=320):
                    main = gr.HTML()
                    with gr.Column(visible=False) as form:
                        with gr.Row():
                            upload = gr.UploadButton("Change picture", file_types=["image"], size="sm", scale=0, min_width=150)
                            no_picture = gr.Button("Remove picture", size="sm", scale=0, min_width=150)
                        name_box = gr.Textbox(label="Username (letters and digits)", max_lines=1, max_length=20)
                        note = gr.Markdown()
                        display = gr.Textbox(label="Name", max_lines=1, max_length=MAX_FIELD)
                        about_box = gr.Textbox(label="About me", lines=3, max_length=MAX_ABOUT)
                        with gr.Row():
                            work = gr.Textbox(label="Work", placeholder="Company | role", max_lines=1, max_length=MAX_FIELD)
                            location = gr.Textbox(label="Location", max_lines=1, max_length=MAX_FIELD)
                            school = gr.Textbox(label="School", max_lines=1, max_length=MAX_FIELD)
                        with gr.Row():
                            github = gr.Textbox(label="GitHub user name", max_lines=1, max_length=60)
                            linkedin = gr.Textbox(label="LinkedIn user name", max_lines=1, max_length=60)
                        skills = gr.Textbox(label="Skills, separated by commas", max_lines=1)
                        with gr.Row():
                            save_btn = gr.Button("Save", size="sm", variant="primary", scale=0, min_width=100)
                            cancel_btn = gr.Button("Back to profile", size="sm", scale=0, min_width=140)
                        status = gr.Markdown()
            with gr.Accordion("Admin: shared solutions", open=False, visible=False) as admin:
                search = gr.Textbox(label="Find by post number, title, username or problem", max_lines=1)
                posts = gr.HTML()
                doomed = gr.Textbox(label="Post numbers to delete, separated by commas", max_lines=1)
                delete_btn = gr.Button("Delete posts", size="sm", variant="stop", scale=0, min_width=130, elem_id="admin_delete")
                result = gr.Markdown()
            shown = gr.Textbox("", show_label=False, container=False, elem_classes=["offscreen"])  # whose page this is
            asked = gr.Textbox("", show_label=False, container=False, elem_classes=["offscreen"])  # /?profile=name, from a post or a shared link

        outputs = [people, shown, head, details, main, form, edit_btn, follow_btn, share_btn, note,
                   name_box, about_box, display, work, location, school, github, linkedin, skills]

        def admin_panel(text):
            return gr.update(visible=community.is_admin()), community.admin_list(text)

        def admin_remove(ids, text):
            return community.admin_delete(ids), community.admin_list(text), ""

        def toggle_follow(name):
            following = follow(name)
            return gr.update(value="Unfollow" if following else "Follow"), render(name)[0]

        def picture(path):
            message = set_picture(path)
            return message, render(_mine()["username"])[0]

        tab.select(admin_panel, inputs=[search], outputs=[admin, posts])
        search.input(community.admin_list, inputs=[search], outputs=[posts], show_progress="hidden", trigger_mode="always_last")
        delete_btn.click(admin_remove, inputs=[doomed, search], outputs=[result, posts, doomed])
        tab.select(show, inputs=[asked], outputs=outputs, js="(v) => new URLSearchParams(location.search).get('profile') || ''")
        people.input(show, inputs=[people], outputs=outputs)
        mine_btn.click(lambda: show(""), outputs=outputs)
        edit_btn.click(lambda: (gr.update(visible=False), gr.update(visible=True), ""), outputs=[main, form, status], queue=False)
        cancel_btn.click(lambda: show(""), outputs=outputs)
        follow_btn.click(toggle_follow, inputs=[shown], outputs=[follow_btn, head])
        share_btn.click(lambda name: gr.Info("Link copied."), inputs=[shown],
                        js="(n) => { navigator.clipboard?.writeText(location.origin + '/?profile=' + encodeURIComponent(n) + '#profile'); return n; }")
        upload.upload(picture, inputs=[upload], outputs=[status, head])
        no_picture.click(lambda: picture(None), outputs=[status, head])
        boxes = [name_box, about_box, display, work, location, school, github, linkedin, skills]
        # the form stays open so a refusal can be read and fixed
        save_btn.click(save, inputs=boxes, outputs=[status]).then(lambda: render(_mine()["username"])[:2], outputs=[head, details]).then(
            fn=None, js="() => window.refreshAccount?.()")
