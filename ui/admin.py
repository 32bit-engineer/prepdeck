"""Admin tab: who uses the app, what each person has been doing, and moderation of community solutions.

Only for the accounts auth.is_admin() names; every handler asks again. It shows activity (what was practiced, verdicts, scores),
never what someone wrote: no chats, no code, no resume, no API keys."""

import html
import json
import time

import gradio as gr

from api import auth, db
from ui import community
from ui.history import verdict_html
from ui.profile import KINDS, LANGUAGES, _as, ago, status_badge
from utils.ui import FAILED, box

MAX_USERS = 500
SHOWN = 10  # rows of one person's activity before "Show more"
e = html.escape


def _numbers() -> dict:
    """What one person's own database adds up to."""
    a = db.query("""SELECT COUNT(CASE WHEN mode = 'interview' THEN 1 END) AS interviews, COUNT(CASE WHEN mode = 'practice' THEN 1 END) AS practice,
                    MAX(CASE WHEN last_active > started_at THEN last_active ELSE started_at END) AS last FROM attempts""")[0]
    s = db.query("""SELECT COUNT(*) AS n, MAX(s.created_at) AS last, COUNT(DISTINCT CASE WHEN s.verdict LIKE '%Accepted%' THEN a.problem_id END) AS solved
                    FROM submissions s JOIN attempts a ON a.id = s.attempt_id WHERE s.verdict != ''""")[0]
    other = db.query("SELECT MAX(at) AS last FROM activity")[0]["last"]
    return {"interviews": a["interviews"], "practice": a["practice"], "submissions": s["n"], "solved": s["solved"], "last": max(a["last"] or 0, s["last"] or 0, other or 0)}


def people(search: str = "") -> list:
    """shortcut: opens every listed account's database (at most MAX_USERS); with thousands of accounts keep these counts in the shared one."""
    if not auth.is_admin():
        return []
    like = (search or "").strip().lower()
    rows = db.query(f"""SELECT u.id, u.username, u.email, u.created, u.verified, (SELECT COUNT(*) FROM community_solutions c WHERE c.user_id = u.id) AS posts
                        FROM users u WHERE instr(lower(u.email), ?) > 0 OR instr(lower(u.username), ?) > 0 ORDER BY u.id DESC LIMIT {MAX_USERS}""", like, like, shared=True)
    blank = {"interviews": 0, "practice": 0, "submissions": 0, "solved": 0, "last": 0}
    return [{**r, **(_as(r["id"], _numbers) if r["verified"] else blank)} for r in rows]


def totals_html(rows: list) -> str:
    week = time.time() - 7 * 86400
    stats = (("Accounts", len(rows)), ("Active this week", sum(r["last"] > week for r in rows)), ("Interviews", sum(r["interviews"] for r in rows)),
             ("Submissions", sum(r["submissions"] for r in rows)), ("Community posts", sum(r["posts"] for r in rows)))
    return '<div class="admin-stats">' + "".join(f"<div><span>{k}</span><b>{v}</b></div>" for k, v in stats) + "</div>"


def table_html(heads: list, rows: list, nothing: str) -> str:
    """heads: (name, class); rows: (act, key, [cell html]). The first cell is a button, and a click anywhere in the row presses it."""
    if not rows:
        return f'<p class="muted">{nothing}</p>'
    top = "".join(f'<th scope="col" class="{c}">{h}</th>' for h, c in heads)
    body = "".join(f'<tr data-bridge="admin_bridge" data-act="{act}" data-key="{key}">' + "".join(f'<td class="{c}">{cell}</td>' for (_, c), cell in zip(heads, cells)) + "</tr>" for act, key, cells in rows)
    return f'<div class="card data"><table><thead><tr>{top}</tr></thead><tbody>{body}</tbody></table></div>'


def users_html(rows: list) -> str:
    heads = [("Person", ""), ("Joined", "wide"), ("Last active", ""), ("Solved", "num"), ("Interviews", "num wide"), ("Practice", "num wide"), ("Submissions", "num mid"), ("Posts", "num mid")]
    return table_html(heads, [("user", r["id"], [
        f'<button type="button">{e(r["username"] or "No username")}</button><small title="{e(r["email"])}">{e(r["email"])}{"" if r["verified"] else ", not confirmed"}</small>',
        ago(r["created"]), ago(r["last"]) if r["last"] else "never", r["solved"], r["interviews"], r["practice"], r["submissions"], r["posts"]]) for r in rows], "Nobody matches.")


def posts_html(search: str = "") -> str:
    heads = [("Post", ""), ("By", ""), ("Problem", "mid"), ("Language", "wide"), ("Shared", "mid")]
    return table_html(heads, [("post", r["id"], [f'<button type="button">{e(r["title"])}</button><small>#{r["id"]}</small>', e(r["username"] or f'user {r["user_id"]}'), e(r["slug"]), e(LANGUAGES.get(r["lang"], r["lang"])), ago(r["created"])])
                              for r in community.admin_posts(search)], "No post matches.")


def _part(title: str, rows: list, nothing: str) -> str:
    items = [f"<li><div><b>{e(name)}</b><small>{line}</small></div>{right}</li>" for name, line, right in rows]
    more = f'<details class="more"><summary>{len(items) - SHOWN} more</summary><ul class="rows">{"".join(items[SHOWN:])}</ul></details>' if len(items) > SHOWN else ""
    return f'<section class="card"><h2>{title}</h2>' + (f'<ul class="rows">{"".join(items[:SHOWN])}</ul>{more}' if items else f'<p class="muted">{nothing}</p>') + "</section>"


def activity(user_id) -> str:
    """One person's recent sessions, submissions and posts."""
    uid = db.sane_id(user_id)
    user = auth.user_by_id(uid) if uid and auth.is_admin() else None
    if not user:
        return '<p class="muted">This account has not confirmed its e-mail yet, so there is nothing to see.</p>' if auth.is_admin() else ""

    def read():
        return (db.query("""SELECT p.title, p.type, p.difficulty, a.score, a.started_at, a.mode, a.status, (SELECT COUNT(*) FROM messages m WHERE m.attempt_id = a.id) AS chat
                            FROM attempts a JOIN problems p ON p.id = a.problem_id ORDER BY a.id DESC LIMIT 50"""),
                db.query("""SELECT p.title, s.verdict, s.created_at FROM submissions s JOIN attempts a ON a.id = s.attempt_id JOIN problems p ON p.id = a.problem_id
                            WHERE s.verdict != '' ORDER BY s.id DESC LIMIT 50"""))

    sessions, submissions = _as(uid, read)
    posts = db.query("SELECT id, slug, lang, title, created FROM community_solutions WHERE user_id = ? ORDER BY id DESC LIMIT 50", uid, shared=True)
    name = e(user["username"] or "No username")
    link = f'<a class="quiet" href="/?profile={name}#profile">Open the profile</a>' if user["username"] else ""
    return (f'<div class="page"><div class="card-top"><div><h2>{name}</h2><p class="muted">{e(user["email"])}</p></div>{link}</div>'
            + _part("Sessions", [(r["title"], f'{"Interview" if r["mode"] == "interview" else "Practice"}, {e(KINDS.get(r["type"], r["type"]))}, {e(r["difficulty"])}, {r["chat"]} messages',
                                  ("" if r["mode"] == "practice" else status_badge(r)) + f'<small>{ago(r["started_at"])}</small>') for r in sessions], "No sessions yet.")
            + _part("Submissions", [(r["title"], "", f'{verdict_html(r["verdict"])}<small>{ago(r["created_at"])}</small>') for r in submissions], "No submissions yet.")
            + _part("Shared solutions", [(p["title"], f'#{p["id"]}, {e(p["slug"])}, {e(LANGUAGES.get(p["lang"], p["lang"]))}', f'<small>{ago(p["created"])}</small>') for p in posts], "No posts yet.") + "</div>")


def refresh(search_users, search_posts):
    """The numbers, both tables, and the page itself, which stays hidden for everyone else."""
    rows = people(search_users)
    return totals_html(rows) if auth.is_admin() else '<p class="muted">This page is for the admin account.</p>', users_html(rows), posts_html(search_posts), box(auth.is_admin())


def get_admin_ui() -> None:
    with gr.Tab("Admin") as tab:
        with gr.Column(elem_id="admin_page"):
            gr.HTML('<div class="page-head"><h1>Admin</h1><p>Who is here, what they are working on, and what they share.</p></div>')
            totals = gr.HTML(FAILED)
            with gr.Column(elem_classes=["off"]) as body:
                with gr.Tabs(elem_id="admin_tabs", overflow_behavior="wrap"):
                    with gr.Tab("Users"):
                        with gr.Column() as user_list:
                            find_user = gr.Textbox(label="Find someone", placeholder="Username or email", max_lines=1, elem_id="admin_find_user")
                            user_table = gr.HTML(elem_id="admin_users")
                        with gr.Column(elem_classes=["off"]) as user_view:
                            user_back = gr.Button("Back to users", size="sm", elem_classes=["quiet", "back-btn"], scale=0, min_width=140)
                            detail = gr.HTML(elem_id="admin_detail")
                    with gr.Tab("Shared solutions"):
                        with gr.Column() as post_list:
                            find_post = gr.Textbox(label="Find a post", placeholder="Number, title, username or problem", max_lines=1, elem_id="admin_find_post")
                            post_table = gr.HTML(elem_id="admin_posts")
                        with gr.Column(elem_classes=["off"], elem_id="admin_editor") as editor:
                            number = gr.State(None)
                            about = gr.HTML()
                            title = gr.Textbox(label="Title", max_lines=1, max_length=community.MAX_TITLE, elem_id="admin_title")
                            text = gr.Textbox(label="Post (Markdown)", lines=12, max_lines=24, max_length=community.MAX_BODY, elem_id="admin_text")
                            with gr.Row(elem_classes=["button-row"]):
                                save_btn = gr.Button("Save changes", size="sm", variant="primary", scale=0, min_width=140, elem_id="admin_save")
                                close_btn = gr.Button("Close", size="sm", scale=0, min_width=90)
                                delete_btn = gr.Button("Delete post", size="sm", variant="stop", scale=0, min_width=130, elem_id="admin_delete")
                            with gr.Column(elem_classes=["off"], elem_id="admin_confirm") as confirm:
                                gr.Markdown("Delete this post for everyone? This cannot be undone.")
                                with gr.Row(elem_classes=["button-row"]):
                                    yes_btn = gr.Button("Delete for good", size="sm", variant="stop", elem_classes=["confirm"], scale=0, min_width=150)
                                    no_btn = gr.Button("Cancel", size="sm", scale=0, min_width=90)
                            with gr.Column(elem_classes=["off"]) as leave:
                                gr.Markdown("You have changes that are not saved.")
                                with gr.Row(elem_classes=["button-row"]):
                                    drop_btn = gr.Button("Leave without saving", size="sm", variant="stop", scale=0, min_width=180)
                                    stay_btn = gr.Button("Keep editing", size="sm", scale=0, min_width=120)
            bridge = gr.Textbox(show_label=False, container=False, elem_id="admin_bridge", elem_classes=["offscreen"])
            go = gr.Button(elem_id="admin_bridge_go", elem_classes=["offscreen"])

        def pick(message):
            """A row was clicked: that person's activity, or that post in the editor, in place of the list."""
            m = json.loads(message)
            if m["act"] == "user":
                return (activity(m["key"]), box(), box(True), *[gr.update()] * 8)
            found, row = community.admin_post(m["key"]), community.admin_posts(f'#{m["key"]}')
            if not found or not row:
                gr.Warning("That post no longer exists.", duration=8)
                return [gr.update()] * 11
            by = e(row[0]["username"] or f'user {row[0]["user_id"]}')
            return (*[gr.update()] * 3, row[0]["id"], f'<div class="page"><h2>Post #{row[0]["id"]} by {by}</h2><p class="muted">Their name stays on it.</p></div>', *found, box(), box(True), box(), box())

        def save(n, new_title, new_text, search):
            message = community.admin_edit(n, new_title, new_text)
            (gr.Info if "saved" in message else gr.Warning)(html.escape(message), duration=4 if "saved" in message else 8)
            return posts_html(search)

        def remove(n, search, find):
            gr.Info(html.escape(community.admin_delete(n)), duration=4)
            return posts_html(search), totals_html(people(find)), box(True), box()

        def close(n, now_title, now_text):
            changed = (now_title, now_text) != community.admin_post(n)
            return box(changed), box(changed), box(not changed)

        tab.select(refresh, inputs=[find_user, find_post], outputs=[totals, user_table, post_table, body])
        find_user.change(lambda s: users_html(people(s)), inputs=[find_user], outputs=[user_table], show_progress="hidden", trigger_mode="always_last")
        find_post.change(posts_html, inputs=[find_post], outputs=[post_table], show_progress="hidden", trigger_mode="always_last")
        go.click(pick, inputs=[bridge], outputs=[detail, user_list, user_view, number, about, title, text, post_list, editor, confirm, leave])
        user_back.click(lambda: (box(True), box()), outputs=[user_list, user_view], queue=False)
        save_btn.click(save, inputs=[number, title, text, find_post], outputs=[post_table])
        delete_btn.click(lambda: (box(True), box()), outputs=[confirm, leave], queue=False)
        no_btn.click(lambda: box(), outputs=[confirm], queue=False)
        yes_btn.click(remove, inputs=[number, find_post, find_user], outputs=[post_table, totals, post_list, editor])
        close_btn.click(close, inputs=[number, title, text], outputs=[leave, editor, post_list])
        drop_btn.click(lambda: (box(), box(True)), outputs=[editor, post_list], queue=False)
        stay_btn.click(lambda: box(), outputs=[leave], queue=False)
