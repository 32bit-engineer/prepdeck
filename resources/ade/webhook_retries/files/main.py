"""Press Run to check your work. These checks are a start, not the whole story: add your own."""
from dispatcher import Dispatcher
from models import DELIVERED, FAILED, Delivery
from settings import RETRY_DELAYS
from store import DeliveryStore

results = []


def check(name, fn):
    try:
        fn()
        results.append(True)
        print(f"PASS  {name}")
    except Exception as e:
        results.append(False)
        print(f"FAIL  {name}: {type(e).__name__} {e}")


def setup(*codes):
    answers, store = list(codes), DeliveryStore()
    store.add(Delivery("evt_1", "https://shop.example/hook", {"order": 7}))
    return store, Dispatcher(store, lambda url, headers, payload: answers.pop(0))


def first_send_works():
    store, dispatcher = setup(200)
    dispatcher.send_pending(now=0)
    assert store.get("evt_1").status == DELIVERED


def failure_is_recorded():
    store, dispatcher = setup(503)
    dispatcher.send_pending(now=0)
    assert store.get("evt_1").status == FAILED


def failure_is_retried():
    store, dispatcher = setup(503, 200)
    dispatcher.send_pending(now=0)
    dispatcher.run_due(now=RETRY_DELAYS[0])
    assert store.get("evt_1").status == DELIVERED, "still " + store.get("evt_1").status


check("a webhook is delivered", first_send_works)
check("a failure is recorded", failure_is_recorded)
check("a failed webhook is retried", failure_is_retried)
print(f"{sum(results)}/{len(results)} tests passed")
