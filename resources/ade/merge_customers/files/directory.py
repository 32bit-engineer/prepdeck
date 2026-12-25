from typing import Dict, List

from models import Customer, Order


class UnknownCustomer(Exception):
    pass


class Directory:
    def __init__(self):
        self.customers: Dict[str, Customer] = {}
        self.orders: List[Order] = []
        self.moved: Dict[str, str] = {}  # old id -> new id. Links in mails we sent years ago still carry the old one.

    def add(self, customer: Customer) -> None:
        self.customers[customer.id] = customer

    def get(self, customer_id: str) -> Customer:
        """The customer with this id, or with this as an old id."""
        while customer_id in self.moved:
            customer_id = self.moved[customer_id]
        if customer_id not in self.customers:
            raise UnknownCustomer(customer_id)
        return self.customers[customer_id]

    def orders_of(self, customer_id: str) -> List[Order]:
        found = self.get(customer_id).id
        return [o for o in self.orders if o.customer_id == found]

    def change_id(self, old: str, new: str) -> None:
        customer = self.get(old)
        for order in self.orders_of(old):
            order.customer_id = new
        del self.customers[customer.id]
        self.moved[customer.id] = new
        customer.id = new
        self.add(customer)
