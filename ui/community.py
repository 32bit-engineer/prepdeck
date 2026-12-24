"""Solutions people share for a problem-bank question: the posts, their formatting and their pictures."""

import html
import io
import logging
import re
import secrets
import time

from markdown_it import MarkdownIt
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from api import auth, db, users
from ui.history import highlight, when
from ui.problem_tabs import _locked, _note

log = logging.getLogger(__name__)
MAX_TITLE, MAX_BODY = 120, 30_000
MAX_TRIES = 3  # code blocks tried against the tests before giving up
FENCE_NAMES = {"js": "javascript", "c++": "cpp", "py": "python"}
MAX_PIXELS, MAX_SIDE, MAX_IMAGES = 25_000_000, 1600, 100
IMAGE_PATH = "/community/image/"
OUR_IMAGE = re.compile(re.escape(IMAGE_PATH) + r"[0-9a-f]{32}")

# ---- formatting: what other people wrote is untrusted ----
MD = MarkdownIt("commonmark", {"html": False, "highlight": highlight}).enable("table")


def _link_open(tokens, idx, options, env):
    token = tokens[idx]
    href = token.attrGet("href") or ""
    if re.match(r"https?://", href, re.I):  # elsewhere only, in a new tab, telling that site nothing
        token.attrSet("target", "_blank")
        token.attrSet("rel", "noopener noreferrer nofollow ugc")
        token.attrSet("title", href)  # shows where it really goes
    else:  # a path on this app (or anything odd) stays text
        token.attrs.pop("href", None)
    return MD.renderer.renderToken(tokens, idx, options, env)


def _image(tokens, idx, options, env):
    token = tokens[idx]
    src, alt = token.attrGet("src") or "", html.escape(token.content)
    # only pictures uploaded here: one from another site would tell it who is reading
    return f'<img src="{src}" alt="{alt}" loading="lazy">' if OUR_IMAGE.fullmatch(src) else alt


MD.renderer.rules["link_open"] = _link_open
MD.renderer.rules["image"] = _image


def render(text: str) -> str:
    out = re.sub(r"<li>(\s*(?:<p>)?)\[([ xX])\] ", lambda m: f'<li class="task">{m[1]}<input type="checkbox" disabled{"" if m[2] == " " else " checked"}> ', MD.render(text or ""))
    return f'<div class="post">{out}</div>'


def code_blocks(text: str, lang: str) -> list:
    """The fenced blocks of a post that are written in this language (or do not say)."""
    found = []
    for token in MD.parse(text or ""):
        name = (token.info.split() or [""])[0].lower() if token.type == "fence" else None
        if name is not None and FENCE_NAMES.get(name, name) in ("", lang):
            found.append(token.content.rstrip())
    return found


def template(lang: str, code: str) -> str:
    """What a new post starts as."""
    return f"## Approach\n\n\n\n## Code\n\n```{lang}\n{(code or '').rstrip()}\n```\n"


def _body(row: dict, lang: str) -> str:
    """A post's text. Early posts kept the code apart from it."""
    if not row["code"] or row["code"] in code_blocks(row["notes"], lang):
        return row["notes"]
    return f'{row["notes"]}\n\n```{lang}\n{row["code"]}\n```\n'.lstrip()


# ---- pictures ----
def save_image(user_id: int, raw: bytes) -> str:
    """Keep an uploaded picture and return its address. It is decoded and written out again, so only a real picture is stored
    and what a camera adds to it (such as where it was taken) is dropped."""
    try:
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "GIF", "WEBP"]) as im:
            if im.width * im.height * getattr(im, "n_frames", 1) > MAX_PIXELS:
                raise ValueError("That picture is too big.")
            kind, out = im.format, io.BytesIO()
            if kind == "GIF":
                im.save(out, "GIF", save_all=True, comment=b"")
            else:
                still = ImageOps.exif_transpose(im)
                still.thumbnail((MAX_SIDE, MAX_SIDE))
                still.info.clear()
                still.save(out, kind)
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("Only PNG, JPEG, GIF and WebP pictures can be added.")
    _drop_unused(user_id, older_than=86400)  # uploads that never made it into a post
    if db.query("SELECT COUNT(*) AS n FROM community_images WHERE user_id = ?", user_id, shared=True)[0]["n"] >= MAX_IMAGES:
        raise ValueError(f"You have reached the limit of {MAX_IMAGES} pictures.")
    name = secrets.token_hex(16)
    db.execute("INSERT INTO community_images (id, user_id, created, mime, data) VALUES (?,?,?,?,?)", name, user_id, time.time(), f"image/{kind.lower()}", out.getvalue(), shared=True)
    return IMAGE_PATH + name


def load_image(name: str):
    rows = db.query("SELECT mime, data FROM community_images WHERE id = ?", name, shared=True)
    return (rows[0]["mime"], rows[0]["data"]) if rows else None


def _drop_unused(user_id: int, older_than: float = 0) -> None:
    db.execute("""DELETE FROM community_images WHERE user_id = ? AND created <= ?
                  AND NOT EXISTS (SELECT 1 FROM users WHERE users.avatar = community_images.id) AND NOT EXISTS
                  (SELECT 1 FROM community_solutions s WHERE instr(s.notes, community_images.id) > 0)""", user_id, time.time() - older_than, shared=True)


async def _upload(request: Request):
    if not request.headers.get("content-type", "").startswith("image/"):  # a form on another site cannot send this type
        return JSONResponse({"error": "Send a picture."}, status_code=415)
    try:
        return JSONResponse({"url": await run_in_threadpool(save_image, request.state.user, await request.body())})
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


def _picture(request: Request):
    found = load_image(request.path_params["name"])
    if not found:
        return Response(status_code=404)
    return Response(found[1], media_type=found[0], headers={"Cache-Control": "private, max-age=86400"})


routes = [Route("/community/image", _upload, methods=["POST"]), Route(IMAGE_PATH + "{name}", _picture)]


# ---- posts: one per user, question and language ----
def shared_slug(ctx) -> str:
    """The bank question this session is on, if its community solutions may be seen now: practice only. Your own AI-written
    problems exist for nobody else, so they have none."""
    return "" if _locked(ctx) else db.get_problem(ctx["problem_id"])["bank_slug"]


def mine(ctx, lang: str):
    """Your own post for this question and language, or None."""
    slug = shared_slug(ctx)
    rows = db.query("SELECT created, title, notes, code FROM community_solutions WHERE slug = ? AND lang = ? AND user_id = ?",
                    slug, lang, users.current.get() or 0, shared=True) if slug else []
    return {**rows[0], "body": _body(rows[0], lang)} if rows else None


def listing(ctx, lang: str) -> str:
    slug = shared_slug(ctx)
    if not slug:
        return ""
    rows = db.query("""SELECT s.id, s.user_id, s.created, s.title, s.notes, s.code, u.username FROM community_solutions s
                       LEFT JOIN users u ON u.id = s.user_id WHERE s.slug = ? AND s.lang = ? ORDER BY s.id DESC LIMIT 50""", slug, lang, shared=True)
    if not rows:
        return _note("Nobody has shared a solution in this language yet.")
    me = users.current.get() or 0

    def who(r):  # a username (letters and digits) or a number, never an email address
        name = html.escape(r["username"] or "")
        return f'<a href="/?profile={name}#profile" target="_blank">{name}</a>' if name else f'user {r["user_id"]}'

    return "".join(
        f'<details class="extra"><summary><span class="title-line"><b>{html.escape(r["title"])}</b><small>{who(r)}'
        f'{" (you)" if r["user_id"] == me else ""} · {when(r["created"])} · #{r["id"]}</small></span></summary><div>{render(_body(r, lang))}</div></details>'
        for r in rows
    )


def publish(ctx, lang: str, title: str, body: str, judge) -> str:
    """Share a post, or save changes to yours. One of its code blocks must pass every test. Returns what happened."""
    slug = shared_slug(ctx)
    if not slug or not judge:
        return "Only problem-bank questions open in practice can be shared."
    uid = users.current.get() or 0
    if not db.query("SELECT 1 FROM users WHERE id = ? AND username != ''", uid, shared=True):
        return "Choose a username first (reload the page)."
    title, body = (title or "").strip(), (body or "").strip()
    if not title:
        return "Give your post a title."
    if len(title) > MAX_TITLE or len(body) > MAX_BODY:
        return f"Too long: the title is limited to {MAX_TITLE} characters and the post to {MAX_BODY}."
    blocks = [b for b in code_blocks(body, lang) if b]
    if not blocks:
        return "Add your solution as a code block."
    old = mine(ctx, lang)
    code = old["code"] if old and old["code"] in blocks else ""  # already tested, and still in the post
    verdict = ""
    for block in [] if code else blocks[::-1][:MAX_TRIES]:  # the full solution usually comes last
        verdict = judge(block)[0]
        if verdict.startswith("Accepted"):
            code = block
            break
    if not code:
        return f"Not shared: one code block has to pass every test. The last one tried: {verdict or 'could not be tested'}."
    db.execute("""INSERT INTO community_solutions (slug, lang, user_id, created, title, notes, code) VALUES (?,?,?,?,?,?,?)
                  ON CONFLICT (slug, lang, user_id) DO UPDATE SET title = excluded.title, notes = excluded.notes, code = excluded.code""",
               slug, lang, uid, time.time(), title, body, code, shared=True)
    _drop_unused(uid, older_than=3600)  # pictures taken out of the post; a fresh upload may belong to another draft
    return "Saved your changes." if old else "Shared. Others can now see it."


def _remove(post: dict) -> None:
    """Delete a post (id, user_id, notes) and its pictures, unless another post shows them."""
    db.execute("DELETE FROM community_solutions WHERE id = ?", post["id"], shared=True)
    for name in re.findall(re.escape(IMAGE_PATH) + r"([0-9a-f]{32})", post["notes"]):
        db.execute("""DELETE FROM community_images WHERE id = ? AND user_id = ? AND NOT EXISTS
                      (SELECT 1 FROM community_solutions WHERE instr(notes, ?) > 0)""", name, post["user_id"], name, shared=True)


def delete(ctx, lang: str) -> str:
    slug = shared_slug(ctx)
    rows = db.query("SELECT id, user_id, notes FROM community_solutions WHERE slug = ? AND lang = ? AND user_id = ?",
                    slug, lang, users.current.get() or 0, shared=True) if slug else []
    if not rows:
        return ""
    _remove(rows[0])
    return "Your post is deleted."


# ---- moderation (ui/admin.py): every function checks who is asking ----
ADMIN_PAGE = 200


def admin_posts(search: str) -> list:
    """Shared posts, newest first. A number (or #number) finds that post; other text matches title, username or problem."""
    if not auth.is_admin():
        return []
    search = (search or "").strip()
    number = db.sane_id(search.lstrip("#"))
    where, args = "", []
    if number:
        where, args = "WHERE s.id = ?", [number]
    elif search:
        where = "WHERE instr(lower(s.title), ?) > 0 OR instr(lower(COALESCE(u.username, '')), ?) > 0 OR instr(s.slug, ?) > 0"
        args = [search.lower()] * 3
    return db.query(f"SELECT s.*, u.username FROM community_solutions s LEFT JOIN users u ON u.id = s.user_id {where} ORDER BY s.id DESC LIMIT {ADMIN_PAGE}", *args, shared=True)


def admin_post(number):
    """One post as (title, text), or None."""
    rows = db.query("SELECT * FROM community_solutions WHERE id = ?", db.sane_id(number) or 0, shared=True) if auth.is_admin() else []
    return (rows[0]["title"], _body(rows[0], rows[0]["lang"])) if rows else None


def admin_edit(number, title: str, body: str) -> str:
    """Change someone's post. Unlike the author's own edits its code is not run again, so an admin can also take code out."""
    if not auth.is_admin():
        return "Only an admin can do that."
    rows = db.query("SELECT lang, user_id, code FROM community_solutions WHERE id = ?", db.sane_id(number) or 0, shared=True)
    title, body = (title or "").strip(), (body or "").strip()
    if not rows:
        return "That post no longer exists."
    if not title or len(title) > MAX_TITLE or len(body) > MAX_BODY:
        return f"The title needs 1 to {MAX_TITLE} characters, and the post at most {MAX_BODY}."
    blocks = [b for b in code_blocks(body, rows[0]["lang"]) if b]
    code = rows[0]["code"] if rows[0]["code"] in blocks else blocks[-1] if blocks else ""
    db.execute("UPDATE community_solutions SET title = ?, notes = ?, code = ? WHERE id = ?", title, body, code, db.sane_id(number), shared=True)
    log.info("admin %s edited post %s of user %s", users.current.get(), number, rows[0]["user_id"])
    return f"Post #{number} saved."


def admin_delete(number) -> str:
    if not auth.is_admin():
        return "Only an admin can do that."
    rows = db.query("SELECT id, user_id, notes FROM community_solutions WHERE id = ?", db.sane_id(number) or 0, shared=True)
    if not rows:
        return "That post no longer exists."
    _remove(rows[0])
    log.info("admin %s deleted post %s of user %s", users.current.get(), number, rows[0]["user_id"])
    return f"Post #{number} deleted."
