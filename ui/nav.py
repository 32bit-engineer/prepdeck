"""Getting around: the sidebar, the bar at the bottom of a phone, and the drawer behind its Menu button. Every page is a real link; ui/assets/routing.js opens the page behind each one."""
import gradio as gr

GROUPS = (
    ("", ("Dashboard",)),
    ("Practice", ("Interview", "Problems", "Quiz")),
    ("Study", ("Plan", "Learn", "Saved")),
    ("Track", ("Progress", "History", "Achievements")),
    ("Account", ("Profile", "Models")),  # billing or a team page is one more name here and one more page in app.py
)
ADMIN = "Admin"  # shown by auth.js when the server says this account is the admin; the page itself checks again
TABBAR = (("Dashboard", "Home"), ("Problems", "Problems"), ("Interview", "Interview"), ("Learn", "Learn"))
SUN = '<svg class="sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>'
MOON = '<svg class="moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>'
OUT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/></svg>'
CLOSE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>'


FIND = ('<button type="button" class="find" aria-haspopup="dialog" aria-keyshortcuts="Meta+K Control+K"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>'
        '<span>Search problems, topics and pages</span><kbd aria-hidden="true"></kbd></button>')  # ui/assets/palette.js


def link(page: str, label: str = "", extra: str = "") -> str:
    slug = page.lower()
    return f'<a href="#{slug}" data-page="{slug}" title="{page}"{extra}><i aria-hidden="true"></i><span>{label or page}</span></a>'


def groups_html() -> str:
    return "".join(
        f'<div class="side-group">{f"<h2>{title}</h2>" if title else ""}{"".join(map(link, pages))}{link(ADMIN, extra=" hidden") if title == "Account" else ""}</div>'
        for title, pages in GROUPS)


def you_html() -> str:
    """Level card (filled by game.js) and the account row (filled by auth.js)."""
    return ('<div class="game-hud-slot"></div><div class="acct"><a class="acct-name" href="#profile" title="Your profile"><i aria-hidden="true"></i><span></span></a><a class="acct-in" href="/login">Sign in</a>'
            f'<button type="button" class="icon-btn theme-toggle" aria-label="Switch theme">{SUN}{MOON}</button>'
            f'<button type="button" class="icon-btn acct-out" title="Log out" aria-label="Log out">{OUT}</button></div>')


def nav_html() -> str:
    return (f'<a class="skip" href="#main_tabs">Skip to content</a>'
            '<nav class="side" aria-label="Pages"><a class="brand" href="#dashboard" aria-label="Prepdeck, go to the dashboard"><b aria-hidden="true"><i></i><i></i><i></i></b><span>Prepdeck</span></a>'
            f'<div class="side-pages">{groups_html()}</div>{you_html()}</nav>'
            f'<header class="top"><p class="crumb"><span></span><b></b></p>{FIND}<a class="top-new" href="#interview">New interview</a></header>'
            f'<nav class="tabbar" aria-label="Main">{"".join(link(page, label) for page, label in TABBAR)}<button type="button" class="nav-menu" aria-haspopup="dialog"><i aria-hidden="true"></i><span>Menu</span></button></nav>'
            f'<dialog class="drawer" aria-label="Menu"><div class="drawer-head"><span>Menu</span><button type="button" class="icon-btn drawer-close" aria-label="Close menu">{CLOSE}</button></div>{FIND}{groups_html()}{you_html()}</dialog>')


def sidebar() -> None:
    gr.HTML(nav_html(), elem_id="side_nav", padding=False)
