from errors import OutOfStock
from settings import HOLD_SECONDS
from stock import Stock


def check(name, fn):
    try:
        fn()
        print(f"\n@@ PASS {name}", flush=True)
    except Exception:
        print(f"\n@@ FAIL {name}", flush=True)


class Clock:
    now = 1000

    def __call__(self):
        return self.now


def fresh(**counts):
    clock = Clock()
    return Stock(counts, clock), clock


def short(fn, *args):
    try:
        fn(*args)
    except OutOfStock:
        return
    raise AssertionError


def held():
    stock, _ = fresh(lamp=3)
    stock.hold("a", {"lamp": 2})
    assert stock.available("lamp") == 1
    short(stock.hold, "b", {"lamp": 2})
    stock.hold("b", {"lamp": 1})
    assert stock.available("lamp") == 0


def expires():
    stock, clock = fresh(lamp=1)
    stock.hold("a", {"lamp": 1})
    clock.now += HOLD_SECONDS - 1
    assert stock.available("lamp") == 0
    clock.now += 2
    assert stock.available("lamp") == 1
    stock.hold("b", {"lamp": 1})


def changed_cart():
    stock, _ = fresh(lamp=3, rug=1)
    stock.hold("a", {"lamp": 2, "rug": 1})
    stock.hold("a", {"lamp": 3})
    assert stock.available("lamp") == 0 and stock.available("rug") == 1


def failed_change():
    stock, _ = fresh(lamp=2)
    stock.hold("a", {"lamp": 1})
    short(stock.hold, "a", {"lamp": 3})
    assert stock.available("lamp") == 1


def all_or_nothing():
    stock, _ = fresh(lamp=2, rug=0)
    short(stock.hold, "a", {"lamp": 1, "rug": 1})
    assert stock.available("lamp") == 2


def release():
    stock, _ = fresh(lamp=1)
    stock.hold("a", {"lamp": 1})
    stock.release("a")
    stock.release("a")
    stock.release("nobody")
    assert stock.available("lamp") == 1


def sold():
    stock, clock = fresh(lamp=3)
    stock.hold("a", {"lamp": 2})
    stock.sell("a", {"lamp": 2})
    assert stock.available("lamp") == 1
    clock.now += HOLD_SECONDS * 2
    assert stock.available("lamp") == 1


def paid_twice():
    stock, _ = fresh(lamp=5)
    stock.hold("a", {"lamp": 1})
    stock.sell("a", {"lamp": 1})
    stock.sell("a", {"lamp": 1})
    assert stock.available("lamp") == 4
    stock, _ = fresh(lamp=1)
    stock.hold("a", {"lamp": 1})
    stock.sell("a", {"lamp": 1})
    stock.sell("a", {"lamp": 1})


def late_payment():
    stock, clock = fresh(lamp=1)
    stock.hold("a", {"lamp": 1})
    clock.now += HOLD_SECONDS * 3
    stock.sell("a", {"lamp": 1})
    assert stock.available("lamp") == 0


def not_theirs():
    stock, clock = fresh(lamp=1)
    stock.hold("a", {"lamp": 1})
    clock.now += HOLD_SECONDS * 3
    stock.hold("b", {"lamp": 1})
    short(stock.sell, "a", {"lamp": 1})
    stock.sell("b", {"lamp": 1})


for test in (held, expires, changed_cart, failed_change, all_or_nothing, release, sold, paid_twice, late_payment, not_theirs):
    check(test.__name__, test)
