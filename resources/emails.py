"""Email templates in the look of the app: the colours are those of ui/assets/tokens.css, and tests/test_auth.py checks that they still are.

Each entry is (subject, heading, paragraphs, note). A paragraph that is just {code} becomes the code panel, and a pair (title, text) becomes a
row. The note is the small print at the end. Placeholders are written {name} and are HTML-escaped when filled in. {app} is always available.

Mail clients are not browsers: tables and inline styles, because Outlook and Gmail drop much of the rest, and the bars of the logo are table
cells, because both drop SVG. No pictures, links or hidden preview text on purpose: spam filters count them against a new sender.
"""

import html

APP = "Probeora"

TEMPLATES = {
    # the six digits that confirm an email address when someone creates an account or signs in from a new place
    "verify": ("{code} is your {app} code", "Confirm your email", [
        "Enter this code to finish creating your account.", "{code}"],
        "Did not ask for it? You can ignore this email. Nobody can sign in without the code."),
    "login": ("{code} is your {app} sign-in code", "Sign in", [
        "Enter this code to sign in.", "{code}"],
        "If this was not you, someone knows your password. Reset it as soon as you can."),
    "reset": ("Reset your {app} password", "Reset your password", [
        "Enter this code to choose a new password.", "{code}"],
        "Did not ask for it? You can ignore this email. Your password has not changed."),
    "password_changed": ("Your {app} password was changed", "Your password was changed", [
        "The password for {email} was just changed, and you were signed out everywhere. Sign in again with the new one."],
        "If this was not you, reset your password right away."),
    "welcome": ("Welcome to {app}", "Your account is ready", [
        "Three good places to start:",
        ("Problems", "Pick something to solve, and run your code as you go."),
        ("Interview", "A timed session with an AI interviewer, graded at the end."),
        ("Plan", "Your study days, laid out up to the date you choose.")],
        "Your problems, attempts and plans are kept in your own space, under {email}."),
    "already_registered": ("Someone tried to create an account with your email", "You already have an account", [
        "Someone tried to sign up to {app} with {email}, which already has an account.",
        "If it was you, sign in instead, or reset your password if you forgot it."],
        "If it was not you, you can ignore this email. Nothing has changed."),
    # for anything else: pass heading and body
    "generic": ("{subject}", "{heading}", ["{body}"], ""),
}

FONT = "'IBM Plex Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
MONO = "'IBM Plex Mono',ui-monospace,'SF Mono',Menlo,Consolas,monospace"
TABLE = 'role="presentation" cellpadding="0" cellspacing="0" border="0"'
WAVE = (8, 14, 22, 12, 28, 18, 10, 24, 14, 20, 8, 12)  # heights, in px, of the voice in the masthead
# clients that know dark mode (Apple Mail among them) read this. The others show the light colours, or turn them around by themselves
DARK = {"frame": "background:#0b0c0d", "sheet": "background:#121415;border-color:#262b2c", "text": "color:#f1f4f4", "muted": "color:#a3acae",
        "code": "background:#15323a;color:#bfe4ee", "line": "border-color:#262b2c"}
STYLE = ("@media (prefers-color-scheme:dark){" + "".join(f".{name}{{{rules.replace(';', '!important;')}!important}}" for name, rules in DARK.items())
         + "}@media (max-width:480px){.frame{padding:0!important}.sheet{border-width:0!important}.sheet,.mast{border-radius:0!important}.pad{padding-left:20px!important;padding-right:20px!important}}")


def _bars(bars, gap: int) -> str:
    """Upright bars, given as (width, height, colour)."""
    return f'<table {TABLE} aria-hidden="true"><tr>' + "".join(
        f'<td valign="middle" style="padding-left:{gap if i else 0}px"><div style="width:{w}px;height:{h}px;border-radius:{w}px;background:{colour};font-size:0;line-height:0">&nbsp;</div></td>'
        for i, (w, h, colour) in enumerate(bars)) + "</tr></table>"


MASTHEAD = (f'<table {TABLE} width="100%"><tr><td>{_bars(((4, 10, "#6cbcd1"), (4, 22, "#6cbcd1"), (4, 14, "#f1f4f4")), 3)}</td>'
            f'<td width="100%" style="padding-left:10px;font:600 17px/28px {FONT};letter-spacing:-0.01em;color:#f1f4f4">{html.escape(APP)}</td>'
            f'<td>{_bars([(3, h, "#24505c") for h in WAVE], 4)}</td></tr></table>')


def render(name: str, **v) -> tuple:
    """Returns (subject, plain text, html)."""
    subject, heading, paragraphs, note = TEMPLATES[name]
    v = {"app": APP, "minutes": 10, **v}
    fill = lambda t: t.format_map({k: str(x) for k, x in v.items()})
    esc = lambda t: html.escape(fill(t))
    works = "Works for {minutes} minutes"

    def part(p) -> str:
        if p == "{code}":  # one piece of text, so that a double click or a long press takes the whole code
            return (f'<table {TABLE} width="100%" style="margin:24px 0 0"><tr><td class="code" align="center" style="padding:24px 12px 20px;border-radius:8px;background:#e4f0f3;color:#0e4554">'
                    f'<div style="padding-left:8px;font:600 36px/44px {MONO};letter-spacing:8px">{esc(p)}</div>'
                    f'<div style="padding-top:6px;font:400 13px/20px {FONT}">{esc(works)}</div></td></tr></table>')
        if isinstance(p, tuple):
            return (f'<table {TABLE} width="100%" style="margin:16px 0 0"><tr><td class="line" style="padding-top:16px;border-top:1px solid #e4e9ea">'
                    f'<div class="text" style="font:600 15px/22px {FONT};color:#14191b">{esc(p[0])}</div>'
                    f'<div class="muted" style="font:400 15px/22px {FONT};color:#59646a">{esc(p[1])}</div></td></tr></table>')
        return f'<p class="text" style="margin:12px 0 0;font:400 15px/24px {FONT};color:#14191b;word-break:break-word">{esc(p)}</p>'

    small = (f'<tr><td class="pad line" style="padding:16px 32px 20px;border-top:1px solid #e4e9ea"><p class="muted" style="margin:0;font:400 13px/20px {FONT};color:#59646a;word-break:break-word">{esc(note)}</p></td></tr>'
             if note else "")
    page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark">'
            f'<title>{esc(subject)}</title><style>{STYLE}</style></head><body class="frame" style="margin:0;padding:0;background:#f3f6f7">'
            f'<table {TABLE} width="100%"><tr><td class="frame" align="center" style="padding:32px 16px;background:#f3f6f7">'
            f'<table {TABLE} class="sheet" width="480" style="width:100%;max-width:480px;border:1px solid #e4e9ea;border-radius:16px;border-collapse:separate;overflow:hidden;background:#ffffff;text-align:left">'
            f'<tr><td class="pad mast" bgcolor="#0b0c0d" style="padding:20px 32px;background:#0b0c0d;border-radius:15px 15px 0 0">{MASTHEAD}</td></tr>'
            f'<tr><td class="pad" style="padding:32px"><h1 class="text" style="margin:0;font:600 24px/32px {FONT};letter-spacing:-0.01em;color:#14191b">{esc(heading)}</h1>{"".join(map(part, paragraphs))}</td></tr>'
            f'{small}</table></td></tr></table></body></html>')
    lines = [fill(heading)]
    for p in paragraphs:
        lines.append(f"{fill(p[0])}: {fill(p[1])}" if isinstance(p, tuple) else f"{fill(p)}\n{fill(works)}" if p == "{code}" else fill(p))
    text = "\n\n".join([*lines, *([fill(note)] if note else []), APP]) + "\n"
    return fill(subject), text, page
