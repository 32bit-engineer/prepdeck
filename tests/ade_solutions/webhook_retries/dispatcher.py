from models import DEAD, DELIVERED, FAILED, PENDING, Delivery
from settings import RETRY_DELAYS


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
        except Exception:
            delivery.last_code = None
        code = delivery.last_code
        delivery.next_try_at = None
        if code is not None and 200 <= code < 300:
            delivery.status = DELIVERED
        elif (code is None or code == 429 or code >= 500) and delivery.attempts <= len(RETRY_DELAYS):
            delivery.status = FAILED
            delivery.next_try_at = now + RETRY_DELAYS[delivery.attempts - 1]
        else:
            delivery.status = DEAD

    def send_pending(self, now: float) -> None:
        for delivery in self.store.with_status(PENDING):
            self.send(delivery, now)

    def run_due(self, now: float) -> int:
        due = [d for d in self.store.with_status(FAILED) if d.next_try_at is not None and d.next_try_at <= now]
        for delivery in due:
            self.send(delivery, now)
        return len(due)
