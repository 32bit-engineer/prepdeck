from inbox import Inbox
from models import Agent, Ticket


def check(name, fn):
    try:
        fn()
        print(f"\n@@ PASS {name}", flush=True)
    except Exception:
        print(f"\n@@ FAIL {name}", flush=True)


NADIA = Agent("Nadia", "support")


def ids(typed, agent=NADIA):
    box = Inbox()
    box.add(Ticket(1, "José Pérez", "Refund for a broken lamp", "It arrived in two pieces.", 100))
    box.add(Ticket(2, "Kim Lee", "Where is my parcel?", "Invoice 88 says Monday. A refund would be fine too.", 300))
    box.add(Ticket(3, "Kim Lee", "Complaint", "About the parcel man.", 200, team="people", private=True))
    box.add(Ticket(4, "Ola Berg", "Invoice is late", "Please send it again.", 250, team="billing"))
    return [t.id for t in box.search(agent, typed)]


def subject():
    assert ids("lamp") == [1]


def anywhere():
    assert ids("Monday") == [2]
    assert ids("Berg") == [4]
    assert ids("Berg Invoice") == [4]


def any_order():
    assert ids("late Invoice") == [4]


def every_word():
    assert ids("Invoice parcel") == [2]
    assert ids("lamp zebra") == []


def case_and_accents():
    assert ids("LAMP") == [1] and ids("jose perez") == [1] and ids("PÉREZ") == [1]


def private():
    assert ids("Complaint") == [] and ids("parcel") == [2]
    assert ids("Complaint", Agent("Per", "people")) == [3]


def newest_first():
    assert ids("a") == [2, 4, 1]


def nothing_typed():
    assert ids("") == [2, 4, 1] and ids("   ") == [2, 4, 1]
    assert ids("  broken   lamp ") == [1]


for test in (subject, anywhere, any_order, every_word, case_and_accents, private, newest_first, nothing_typed):
    check(test.__name__, test)
