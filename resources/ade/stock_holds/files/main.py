"""Press Run to check your work. These checks are a start, not the whole story: add your own."""
from errors import OutOfStock
from stock import Stock

results = []


def check(name, fn):
    try:
        fn()
        results.append(True)
        print(f"PASS  {name}")
    except Exception as e:
        results.append(False)
        print(f"FAIL  {name}: {type(e).__name__} {e}")


class Clock:
    now = 0

    def __call__(self):
        return self.now


def selling_counts_down():
    stock = Stock({"lamp": 3}, Clock())
    stock.sell("cart1", {"lamp": 2})
    assert stock.available("lamp") == 1


def the_last_one_is_held():
    stock = Stock({"lamp": 1}, Clock())
    stock.hold("cart1", {"lamp": 1})
    try:
        stock.hold("cart2", {"lamp": 1})
    except OutOfStock:
        return
    raise AssertionError("two carts hold the same lamp")


def not_forever():
    clock = Clock()
    stock = Stock({"lamp": 1}, clock)
    stock.hold("cart1", {"lamp": 1})
    clock.now = 24 * 60 * 60
    assert stock.available("lamp") == 1, "still held a day later"


check("selling counts the stock down", selling_counts_down)
check("the last lamp is kept for the first cart", the_last_one_is_held)
check("a forgotten checkout gives it back", not_forever)
print(f"{sum(results)}/{len(results)} tests passed")
