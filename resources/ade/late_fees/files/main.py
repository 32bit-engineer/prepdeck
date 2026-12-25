"""Press Run to check your work. These checks are a start, not the whole story: add your own."""
from datetime import date

from fees import is_late, late_fee
from library import Book, Loan, Member

results = []


def check(name, fn):
    try:
        fn()
        results.append(True)
        print(f"PASS  {name}")
    except Exception as e:
        results.append(False)
        print(f"FAIL  {name}: {type(e).__name__} {e}")


ANN = Member("Ann")
NOVEL = Book("A novel", 1500)
MONDAY = date(2025, 3, 3)


def late_loans_are_known():
    assert is_late(Loan(ANN, NOVEL, MONDAY), date(2025, 3, 4))
    assert not is_late(Loan(ANN, NOVEL, MONDAY, returned=MONDAY), date(2025, 3, 20))


def on_time_is_free():
    assert late_fee(Loan(ANN, NOVEL, MONDAY, returned=MONDAY), date(2025, 3, 20)) == 0


def late_costs_money():
    fee = late_fee(Loan(ANN, NOVEL, MONDAY, returned=date(2025, 3, 8)), date(2025, 3, 20))
    assert fee > 0, f"the fee is {fee}"


check("the library knows which loans are late", late_loans_are_known)
check("a book that is back on time costs nothing", on_time_is_free)
check("a book that is late costs something", late_costs_money)
print(f"{sum(results)}/{len(results)} tests passed")
