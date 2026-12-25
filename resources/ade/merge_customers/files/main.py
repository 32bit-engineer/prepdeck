"""Press Run to check your work. These checks are a start, not the whole story: add your own."""
from directory import Directory
from merging import merge
from models import Customer, Order

results = []


def check(name, fn):
    try:
        fn()
        results.append(True)
        print(f"PASS  {name}")
    except Exception as e:
        results.append(False)
        print(f"FAIL  {name}: {type(e).__name__} {e}")


def shop():
    d = Directory()
    d.add(Customer("c1", "ann@work.example", full_name="Ann Lee"))
    d.add(Customer("c2", "ann@home.example", full_name="Ann", phone_number="555 01"))
    d.orders += [Order("o1", "c1", 1000), Order("o2", "c2", 2500)]
    return d


def ids_can_change():
    d = shop()
    d.change_id("c1", "c9")
    assert d.get("c1").full_name == "Ann Lee" and [o.id for o in d.orders_of("c9")] == ["o1"]


def two_become_one():
    d = shop()
    assert merge(d, "c1", "c2").id == "c1"
    assert len(d.customers) == 1, f"{len(d.customers)} records left"


def orders_survive():
    d = shop()
    merge(d, "c1", "c2")
    assert len(d.orders_of("c1")) == 2, f"{len(d.orders_of('c1'))} orders"


check("a customer can get a new id", ids_can_change)
check("two records become one", two_become_one)
check("the orders of both are kept", orders_survive)
print(f"{sum(results)}/{len(results)} tests passed")
