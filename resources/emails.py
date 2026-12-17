"""Email templates: flat, one column, inline styles (mail clients ignore <style>). Add a template by adding an entry to TEMPLATES.

Each entry is (subject, heading, paragraphs). Placeholders are written {name} and are HTML-escaped when filled in.
A paragraph that is just {code} is shown as a large code block. {app} is always available.
"""

import html

APP = "Prepdeck"

TEMPLATES = {
    # the six digits that confirm an email address when someone creates an account or signs in from a new place
    "verify": ("{code} is your {app} code", "Confirm your email", [
        "Use this code to finish creating your account. It works for {minutes} minutes.", "{code}",
        "If you did not ask for it, you can ignore this email. Nobody can sign in without the code."]),
    "login": ("{code} is your {app} sign-in code", "Sign in", [
        "Use this code to sign in. It works for {minutes} minutes.", "{code}",
        "If this was not you, someone knows your password. Reset it as soon as you can."]),
    "reset": ("Reset your {app} password", "Reset your password", [
        "Use this code to choose a new password. It works for {minutes} minutes.", "{code}",
        "If you did not ask for this, ignore this email: your password has not changed."]),
    "password_changed": ("Your {app} password was changed", "Password changed", [
        "The password for {email} was just changed, and you were signed out everywhere.",
        "If this was not you, reset your password again right away."]),
    "welcome": ("Welcome to {app}", "Welcome", [
        "Your account for {email} is ready. Your problems, attempts and plans are kept in your own space.",
        "Start with Problems to pick something to solve, or open Interview for a timed session."]),
    "already_registered": ("Someone tried to create an account with your email", "You already have an account", [
        "Someone tried to sign up to {app} with {email}, which already has an account.",
        "If it was you, sign in instead, or reset your password if you forgot it. If not, you can ignore this."]),
    # for anything else: pass heading and body
    "generic": ("{subject}", "{heading}", ["{body}"]),
}


def render(name: str, **v) -> tuple:
    """Returns (subject, plain text, html)."""
    subject, heading, paragraphs = TEMPLATES[name]
    v = {"app": APP, "minutes": 10, **v}
    fill = lambda t: t.format_map({k: str(x) for k, x in v.items()})
    esc = lambda t: html.escape(fill(t))
    body = "".join(
        f'<p style="margin:0 0 16px;font-size:28px;letter-spacing:6px;font-weight:600;font-family:ui-monospace,Menlo,monospace">{esc(p)}</p>' if p == "{code}"
        else f'<p style="margin:0 0 16px;font-size:15px;line-height:1.6;color:#3f3f46">{esc(p)}</p>' for p in paragraphs
    )
    page = (f'<!doctype html><html><body style="margin:0;background:#f4f4f5;padding:24px;font-family:Inter,Helvetica,Arial,sans-serif">'
            f'<div style="max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #e4e4e7;border-radius:10px;padding:28px">'
            f'<p style="margin:0 0 20px;font-size:13px;font-weight:600;color:#71717a">{html.escape(APP)}</p>'
            f'<h1 style="margin:0 0 16px;font-size:20px;font-weight:600;color:#18181b">{esc(heading)}</h1>{body}</div></body></html>')
    text = f"{fill(heading)}\n\n" + "\n\n".join(fill(p) for p in paragraphs) + f"\n\n{APP}\n"
    return fill(subject), text, page
