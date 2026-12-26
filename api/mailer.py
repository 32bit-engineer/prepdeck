"""Generic SMTP sender. Settings come from .env: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM, SMTP_SECURITY.

SMTP_SECURITY is starttls (default), ssl or none. Without SMTP_HOST nothing is sent: the message is printed to the server
console instead, so sign-up works on a laptop with no mail server. Use it with any template in resources/emails.py.
"""

import logging
import os
import smtplib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr

from resources.emails import render

log = logging.getLogger("mailer")
queue = ThreadPoolExecutor(1, "mail")


def later(fn, *args) -> None:
    """Send after the answer. An email takes seconds: nobody should wait for that, and the wait would tell a stranger that the address has an account."""
    def run():
        try:
            fn(*args)
        except Exception as e:
            log.error("An email could not be sent: %s: %s", type(e).__name__, e)
    queue.submit(run)


def configured() -> bool:
    return bool(os.getenv("SMTP_HOST"))


def send_raw(to: str, subject: str, text: str, html: str = "") -> bool:
    """Send one email. Returns False (and prints it) when SMTP is not configured; raises OSError if the server refuses."""
    if not configured():
        log.warning("SMTP_HOST is not set, so this email was not sent. To: %s\nSubject: %s\n\n%s", to, subject, text)
        return False
    msg = EmailMessage()
    msg["From"] = os.getenv("SMTP_FROM") or os.getenv("SMTP_USER") or "no-reply@localhost"
    msg["To"], msg["Subject"] = to, subject
    # spam filters mark down an email without these; the id carries the sender's domain, not this machine's name
    msg["Date"], msg["Message-ID"] = datetime.now(timezone.utc), make_msgid(domain=parseaddr(msg["From"])[1].rpartition("@")[2] or None)
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    host, port = os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT") or 587)
    mode = (os.getenv("SMTP_SECURITY") or ("ssl" if port == 465 else "starttls")).lower()
    with (smtplib.SMTP_SSL if mode == "ssl" else smtplib.SMTP)(host, port, timeout=15) as server:
        if mode == "starttls":
            server.starttls()
        if os.getenv("SMTP_USER"):
            try:
                server.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD", ""))
            except smtplib.SMTPException as e:  # after a refused password smtplib tries another method and some servers hang up, hiding the cause
                raise OSError("the SMTP server did not accept SMTP_USER / SMTP_PASSWORD (Gmail needs an App Password, not the account password)") from e
        server.send_message(msg)
    return True


def send(to: str, template: str, **values) -> bool:
    subject, text, html = render(template, email=to, **values)
    return send_raw(to, subject, text, html)
