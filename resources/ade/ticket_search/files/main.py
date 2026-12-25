"""Press Run to check your work. These checks are a start, not the whole story: add your own."""
from inbox import Inbox
from models import Agent, Ticket

results = []


def check(name, fn):
    try:
        fn()
        results.append(True)
        print(f"PASS  {name}")
    except Exception as e:
        results.append(False)
        print(f"FAIL  {name}: {type(e).__name__} {e}")


NADIA = Agent("Nadia", "support")


def inbox():
    box = Inbox()
    box.add(Ticket(1, "Lee", "Refund for a broken lamp", "It arrived in two pieces.", 100))
    box.add(Ticket(2, "Kim", "Where is my parcel?", "It should have been here on Monday.", 200))
    return box


def ids(typed):
    return [t.id for t in inbox().search(NADIA, typed)]


def list_is_newest_first():
    assert [t.id for t in inbox().list_for(NADIA)] == [2, 1]


def a_word_is_found():
    assert ids("Refund") == [1], ids("Refund")


def the_start_of_a_word_is_enough():
    assert ids("parc") == [2], ids("parc")


check("the inbox lists the newest ticket first", list_is_newest_first)
check("a word from the subject finds the ticket", a_word_is_found)
check("the start of a word is enough", the_start_of_a_word_is_enough)
print(f"{sum(results)}/{len(results)} tests passed")
