from models import Delivery


class DeliveryStore:
    """Keeps deliveries in memory, in the order they were added."""

    def __init__(self):
        self._rows = {}

    def add(self, delivery: Delivery) -> Delivery:
        self._rows[delivery.event_id] = delivery
        return delivery

    def get(self, event_id: str) -> Delivery:
        return self._rows[event_id]

    def with_status(self, status: str) -> list:
        return [d for d in self._rows.values() if d.status == status]
