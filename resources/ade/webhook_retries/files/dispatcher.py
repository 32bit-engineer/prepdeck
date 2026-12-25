from models import DELIVERED, FAILED, PENDING, Delivery


class NoAnswer(Exception):
    """The endpoint could not be reached, or took too long."""


class Dispatcher:
    """Sends deliveries. transport(url, headers, payload) returns an HTTP status code or raises NoAnswer."""

    def __init__(self, store, transport):
        self.store = store
        self.transport = transport

    def send(self, delivery: Delivery, now: float) -> None:
        delivery.attempts += 1
        try:
            delivery.last_code = self.transport(delivery.url, {"X-Event-Id": delivery.event_id}, delivery.payload)
        except NoAnswer:
            delivery.last_code = None
        ok = delivery.last_code is not None and 200 <= delivery.last_code < 300
        delivery.status = DELIVERED if ok else FAILED

    def send_pending(self, now: float) -> None:
        for delivery in self.store.with_status(PENDING):
            self.send(delivery, now)

    def run_due(self, now: float) -> int:
        """Called every few seconds by the scheduler. Returns how many deliveries were tried again."""
        # TODO: retries
        return 0
