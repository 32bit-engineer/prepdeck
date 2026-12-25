"""Press Run to check your work. These checks are a start, not the whole story: add your own."""
from customers import Customer
from mailer import Mailer
from usage import LimitReached, UsageMeter

results = []


def check(name, fn):
    try:
        fn()
        results.append(True)
        print(f"PASS  {name}")
    except Exception as e:
        results.append(False)
        print(f"FAIL  {name}: {type(e).__name__} {e}")


ACME = Customer("acme", "owner@acme.example", 100)


def calls_are_counted():
    meter = UsageMeter(Mailer())
    meter.record(ACME, "2025-03", 3)
    assert meter.record(ACME, "2025-03") == 4


def limit_is_enforced():
    meter = UsageMeter(Mailer())
    meter.record(ACME, "2025-03", 100)
    try:
        meter.record(ACME, "2025-03")
    except LimitReached:
        return
    raise AssertionError("the call was not refused")


def customer_is_warned():
    mailer = Mailer()
    UsageMeter(mailer).record(ACME, "2025-03", 99)
    assert len(mailer.sent) == 1, f"{len(mailer.sent)} mails sent"


check("calls are counted", calls_are_counted)
check("the limit is enforced", limit_is_enforced)
check("a customer close to the limit gets a mail", customer_is_warned)
print(f"{sum(results)}/{len(results)} tests passed")
