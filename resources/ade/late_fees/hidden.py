from datetime import date


def check(name, fn):
    try:
        fn()
        print(f"\n@@ PASS {name}", flush=True)
    except Exception:
        print(f"\n@@ FAIL {name}", flush=True)


from fees import late_fee
from library import Book, Loan, Member

NOVEL = Book("A novel", 1500)
MONDAY, MUCH_LATER = date(2025, 3, 3), date(2026, 3, 3)


def fee(returned=None, today=MUCH_LATER, due=MONDAY, book=NOVEL, junior=False):
    return late_fee(Loan(Member("Ann", junior), book, due, returned), today)


def on_time():
    assert fee(returned=MONDAY) == 0
    assert fee(returned=date(2025, 2, 20)) == 0
    assert fee(today=date(2025, 3, 1)) == 0


def free_days():
    assert fee(returned=date(2025, 3, 5)) == 0
    assert fee(returned=date(2025, 3, 6)) == 25


def per_day():
    assert fee(returned=date(2025, 3, 8)) - fee(returned=date(2025, 3, 7)) == 25
    assert fee(returned=date(2025, 3, 8)) - fee(returned=date(2025, 3, 6)) == 50


def still_out():
    assert 0 < fee(today=date(2025, 3, 7)) < fee(today=date(2025, 3, 8))
    assert fee(today=date(2025, 3, 8)) == fee(returned=date(2025, 3, 8))


def stops():
    assert fee(returned=date(2025, 3, 7), today=date(2025, 3, 8)) == fee(returned=date(2025, 3, 7)) > 0


def closed_days():
    assert fee(returned=date(2025, 3, 10)) - fee(returned=date(2025, 3, 8)) == 25
    assert fee(returned=date(2025, 3, 9)) == fee(returned=date(2025, 3, 8)) > 0


def junior():
    assert fee(returned=date(2025, 3, 20), junior=True) == 0
    assert fee(returned=date(2025, 3, 8)) > 0


def book_price():
    assert fee() == 1500
    assert fee(book=Book("Leaflet", 60), returned=date(2025, 3, 8)) == 60


for test in (on_time, free_days, per_day, still_out, stops, closed_days, junior, book_price):
    check(test.__name__, test)
