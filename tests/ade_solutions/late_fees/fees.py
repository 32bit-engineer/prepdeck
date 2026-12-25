from datetime import date, timedelta

from library import Loan
from settings import CLOSED_WEEKDAYS, FEE_PER_DAY, FREE_DAYS


def is_late(loan: Loan, today: date) -> bool:
    return (loan.returned or today) > loan.due


def late_fee(loan: Loan, today: date) -> int:
    if loan.member.junior:
        return 0
    end = loan.returned or today
    days = [loan.due + timedelta(days=n) for n in range(1, (end - loan.due).days + 1)]
    late = sum(1 for day in days if day.weekday() not in CLOSED_WEEKDAYS)
    return min(max(late - FREE_DAYS, 0) * FEE_PER_DAY, loan.book.price_cents)
