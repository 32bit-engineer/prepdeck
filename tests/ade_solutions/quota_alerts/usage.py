from customers import Customer
from mailer import MailError
from settings import WARN_LEVELS


class LimitReached(Exception):
    pass


class UsageMeter:
    def __init__(self, mailer):
        self.mailer = mailer
        self._used = {}
        self._warned = {}

    def used(self, customer: Customer, month: str) -> int:
        return self._used.get((customer.id, month), 0)

    def record(self, customer: Customer, month: str, calls: int = 1) -> int:
        total = self.used(customer, month) + calls
        if customer.monthly_limit is not None and total > customer.monthly_limit:
            raise LimitReached(customer.id)
        self._used[(customer.id, month)] = total
        self._warn(customer, month, total)
        return total

    def _warn(self, customer: Customer, month: str, total: int) -> None:
        if not customer.monthly_limit:
            return
        level = max((w for w in WARN_LEVELS if total * 100 >= w * customer.monthly_limit), default=0)
        if level <= self._warned.get((customer.id, month), 0):
            return
        try:
            self.mailer.send(customer.billing_email or customer.owner_email, f"{level}% of your API calls used", f"{total} of {customer.monthly_limit} calls in {month}.")
        except MailError:
            return
        self._warned[(customer.id, month)] = level
