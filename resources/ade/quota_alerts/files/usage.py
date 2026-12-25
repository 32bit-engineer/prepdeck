from customers import Customer


class LimitReached(Exception):
    pass


class UsageMeter:
    """Counts API calls. month is a string such as "2025-03"."""

    def __init__(self, mailer):
        self.mailer = mailer
        self._used = {}

    def used(self, customer: Customer, month: str) -> int:
        return self._used.get((customer.id, month), 0)

    def record(self, customer: Customer, month: str, calls: int = 1) -> int:
        """Count calls and return the new total. Refused as a whole when they do not fit in the limit."""
        total = self.used(customer, month) + calls
        if customer.monthly_limit is not None and total > customer.monthly_limit:
            raise LimitReached(customer.id)
        self._used[(customer.id, month)] = total
        # TODO: warn them before they hit the limit
        return total
