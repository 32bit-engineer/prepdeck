import copy


def check(name, fn):
    try:
        fn()
        print(f"\n@@ PASS {name}", flush=True)
    except Exception:
        print(f"\n@@ FAIL {name}", flush=True)


from directory import Directory, UnknownCustomer
from merging import MergeError, merge
from models import Customer, Order


def shop():
    d = Directory()
    d.add(Customer("c1", "ann@work.example", full_name="Ann Lee", loyalty_points=30))
    d.add(Customer("c2", "ann@home.example", full_name="Ann", phone_number="555 01", loyalty_points=12))
    d.add(Customer("c3", "al@x.example", wants_mail=False, loyalty_points=5))
    d.orders += [Order("o1", "c1", 1000), Order("o2", "c2", 2500), Order("o3", "c3", 1), Order("o4", "c2", 2)]
    return d


def state(d):
    return copy.deepcopy((d.customers, d.orders, d.moved))


def one_left():
    d = shop()
    kept = merge(d, "c1", "c2")
    assert kept.id == "c1" and sorted(d.customers) == ["c1", "c3"] and d.get("c1") == kept


def orders():
    d = shop()
    merge(d, "c1", "c2")
    assert [o.id for o in d.orders_of("c1")] == ["o1", "o2", "o4"] and [o.id for o in d.orders_of("c3")] == ["o3"] and len(d.orders) == 4


def gaps():
    d = shop()
    merge(d, "c1", "c2")
    assert d.get("c1").phone_number == "555 01"


def own_data():
    d = shop()
    d.get("c1").phone_number = "555 99"
    merge(d, "c1", "c2")
    c = d.get("c1")
    assert (c.full_name, c.email, c.phone_number) == ("Ann Lee", "ann@work.example", "555 99")


def points():
    d = shop()
    merge(d, "c1", "c2")
    assert d.get("c1").loyalty_points == 42


def unsubscribed():
    d = shop()
    merge(d, "c1", "c3")
    assert d.get("c1").wants_mail is False
    d = shop()
    merge(d, "c3", "c1")
    assert d.get("c3").wants_mail is False
    d = shop()
    merge(d, "c1", "c2")
    assert d.get("c1").wants_mail is True


def old_id():
    d = shop()
    merge(d, "c1", "c2")
    assert d.get("c2").id == "c1" and len(d.orders_of("c2")) == 3


def three():
    d = shop()
    merge(d, "c1", "c2")
    merge(d, "c3", "c1")
    assert d.get("c2").id == "c3" and len(d.orders_of("c3")) == 4 and d.get("c3").loyalty_points == 47


def itself():
    d = shop()
    merge(d, "c1", "c2")
    before = state(d)
    for a, b in (("c1", "c1"), ("c1", "c2"), ("c2", "c1")):
        try:
            merge(d, a, b)
        except MergeError:
            assert state(d) == before
            continue
        raise AssertionError


def unknown():
    d = shop()
    before = state(d)
    for a, b in (("c1", "nobody"), ("nobody", "c1")):
        try:
            merge(d, a, b)
        except (UnknownCustomer, MergeError):
            assert state(d) == before
            continue
        raise AssertionError


for test in (one_left, orders, gaps, own_data, points, unsubscribed, old_id, three, itself, unknown):
    check(test.__name__, test)
