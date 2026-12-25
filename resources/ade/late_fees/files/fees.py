from datetime import date

from library import Loan


def is_late(loan: Loan, today: date) -> bool:
    return (loan.returned or today) > loan.due


def late_fee(loan: Loan, today: date) -> int:
    """What the member owes for this loan as of today, in cents."""
    raise NotImplementedError("late fees are not built yet")
