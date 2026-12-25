from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Customer:
    id: str
    owner_email: str
    monthly_limit: Optional[int]  # None: no limit on this plan
    billing_email: str = ""       # who handles invoices and limits; empty when nobody was named
