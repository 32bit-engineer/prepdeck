from customers import Customer
from mailer import MailError, Mailer
from usage import UsageMeter


def check(name, fn):
    try:
        fn()
        print(f"\n@@ PASS {name}", flush=True)
    except Exception:
        print(f"\n@@ FAIL {name}", flush=True)


ACME = Customer("acme", "owner@acme.example", 100)
M = "2025-03"


def fresh():
    mailer = Mailer()
    return mailer, UsageMeter(mailer)


def at_threshold():
    mailer, meter = fresh()
    meter.record(ACME, M, 79)
    assert not mailer.sent
    meter.record(ACME, M)
    assert len(mailer.sent) == 1


def once():
    mailer, meter = fresh()
    meter.record(ACME, M, 80)
    for _ in range(10):
        meter.record(ACME, M)
    assert len(mailer.sent) == 1


def both_levels():
    mailer, meter = fresh()
    meter.record(ACME, M, 80)
    meter.record(ACME, M, 15)
    meter.record(ACME, M, 5)
    assert len(mailer.sent) == 2


def jump():
    mailer, meter = fresh()
    meter.record(ACME, M, 97)
    meter.record(ACME, M)
    assert len(mailer.sent) == 1


def new_month():
    mailer, meter = fresh()
    meter.record(ACME, M, 85)
    meter.record(ACME, "2025-04", 85)
    assert len(mailer.sent) == 2


def unlimited():
    mailer, meter = fresh()
    assert meter.record(Customer("big", "o@big.example", None), M, 10**6) == 10**6
    assert not mailer.sent
    meter.record(ACME, M, 80)
    assert len(mailer.sent) == 1


def billing_contact():
    mailer, meter = fresh()
    meter.record(Customer("b", "owner@b.example", 100, "bills@b.example"), M, 80)
    meter.record(ACME, M, 80)
    assert [m[0] for m in mailer.sent] == ["bills@b.example", "owner@acme.example"]


def mail_down():
    class Flaky(Mailer):
        down = True

        def send(self, to, subject, body):
            if self.down:
                raise MailError("try later")
            super().send(to, subject, body)

    mailer = Flaky()
    meter = UsageMeter(mailer)
    assert meter.record(ACME, M, 80) == 80 and meter.used(ACME, M) == 80
    mailer.down = False
    meter.record(ACME, M)
    assert len(mailer.sent) == 1


for test in (at_threshold, once, both_levels, jump, new_month, unlimited, billing_contact, mail_down):
    check(test.__name__, test)
