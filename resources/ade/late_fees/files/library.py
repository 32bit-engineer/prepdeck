from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass(frozen=True)
class Member:
    name: str
    junior: bool = False  # under 16: may borrow everything and never owes the library money


@dataclass(frozen=True)
class Book:
    title: str
    price_cents: int


@dataclass
class Loan:
    member: Member
    book: Book
    due: date                        # the last day to bring it back
    returned: Optional[date] = None  # None: still out
