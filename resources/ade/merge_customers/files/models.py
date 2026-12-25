from dataclasses import dataclass


@dataclass
class Customer:
    id: str
    email: str
    full_name: str = ""
    phone_number: str = ""
    loyalty_points: int = 0  # worth money at the checkout
    wants_mail: bool = True  # False once they unsubscribed. We paid a fine for writing to one of these.


@dataclass
class Order:
    id: str
    customer_id: str
    total_cents: int
