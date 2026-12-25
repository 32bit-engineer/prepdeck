from dataclasses import dataclass
from typing import Optional

PENDING = "pending"      # not sent yet
DELIVERED = "delivered"  # the customer answered 2xx
FAILED = "failed"        # the last try did not work
DEAD = "dead"            # we will not try again


@dataclass
class Delivery:
    event_id: str
    url: str
    payload: dict
    status: str = PENDING
    attempts: int = 0
    last_code: Optional[int] = None  # HTTP status of the last try, None when nobody answered
    next_try_at: Optional[float] = None
