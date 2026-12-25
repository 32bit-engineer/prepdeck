class MailError(Exception):
    pass


class Mailer:
    """Stands in for the mail provider. The real one can raise MailError."""

    def __init__(self):
        self.sent = []

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))
