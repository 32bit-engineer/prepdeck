from dispatcher import Dispatcher, NoAnswer
from models import DEAD, DELIVERED, FAILED, Delivery
from settings import RETRY_DELAYS
from store import DeliveryStore


def check(name, fn):
    try:
        fn()
        print(f"\n@@ PASS {name}", flush=True)
    except Exception:
        print(f"\n@@ FAIL {name}", flush=True)


class Customer:
    def __init__(self, *codes):
        self.codes, self.seen = list(codes), []

    def __call__(self, url, headers, payload):
        self.seen.append(headers.get("X-Event-Id"))
        code = self.codes.pop(0) if self.codes else 503
        if code is None:
            raise NoAnswer()
        return code


def setup(*codes):
    customer, store = Customer(*codes), DeliveryStore()
    store.add(Delivery("evt_1", "https://a.example", {"n": 1}))
    dispatcher = Dispatcher(store, customer)
    dispatcher.send_pending(0)
    return customer, store.get("evt_1"), dispatcher


def due_only():
    customer, row, dispatcher = setup(None, 200)
    dispatcher.run_due(RETRY_DELAYS[0] - 1)
    assert len(customer.seen) == 1
    dispatcher.run_due(RETRY_DELAYS[0])
    assert len(customer.seen) == 2 and row.status == DELIVERED


def backoff():
    customer, row, dispatcher = setup(503, 503, 503, 503)
    now, sent = 0, 1
    for delay in RETRY_DELAYS:
        dispatcher.run_due(now + delay - 1)
        assert len(customer.seen) == sent
        now, sent = now + delay, sent + 1
        dispatcher.run_due(now)
        assert len(customer.seen) == sent


def success_ends():
    customer, row, dispatcher = setup(500, 204)
    dispatcher.run_due(RETRY_DELAYS[0])
    dispatcher.run_due(10**9)
    assert row.status == DELIVERED and len(customer.seen) == 2


def gives_up():
    customer, row, dispatcher = setup()
    now = 0
    for delay in RETRY_DELAYS:
        now += delay
        assert row.status != DEAD
        dispatcher.run_due(now)
    dispatcher.run_due(10**9)
    assert row.status == DEAD and len(customer.seen) == len(RETRY_DELAYS) + 1


def permanent():
    for code in (400, 404, 410):
        customer, row, dispatcher = setup(code)
        dispatcher.run_due(10**9)
        assert len(customer.seen) == 1
    customer, row, dispatcher = setup(503, 200)
    dispatcher.run_due(10**9)
    assert row.status == DELIVERED


def throttled():
    customer, row, dispatcher = setup(429, 200)
    dispatcher.run_due(RETRY_DELAYS[0])
    assert row.status == DELIVERED


def same_event_id():
    customer, row, dispatcher = setup(503, 200)
    dispatcher.run_due(RETRY_DELAYS[0])
    assert customer.seen == ["evt_1", "evt_1"]


def one_bad_customer():
    calls = []

    def transport(url, headers, payload):
        calls.append(url)
        if len(calls) > 2 and "bad" in url:
            raise RuntimeError("certificate problem")
        return 503 if len(calls) <= 2 else 200

    store = DeliveryStore()
    store.add(Delivery("evt_1", "https://bad.example", {}))
    store.add(Delivery("evt_2", "https://good.example", {}))
    dispatcher = Dispatcher(store, transport)
    dispatcher.send_pending(0)
    try:
        dispatcher.run_due(RETRY_DELAYS[0])
    except RuntimeError:
        pass
    assert store.get("evt_2").status == DELIVERED


for test in (due_only, backoff, success_ends, gives_up, permanent, throttled, same_event_id, one_bad_customer):
    check(test.__name__, test)
