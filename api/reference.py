"""What our own pattern guides say, given to the practice coach as reference for the problem in front of it.
It is a lookup, not a search: the problem's bank tags name its pattern, and the guide for that pattern is a few hundred characters. All the guides and Learn pages
together are about 40 KB, so there is nothing to rank and no model to ask; retrieval by meaning would add a call and a way to be wrong, and no accuracy.

The rule that matters is in allowed(): what may reach a prompt depends on the mode, and the code in this file reads only resources/pattern_guide.json.
It never opens a solution, an editorial or a stored answer, so no matter what the lookup is given, none can come out. In a graded interview nothing comes out at all:
a pattern's name and its signs are a hint, and the interviewer must not give one."""
import json
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

GUIDE = Path(__file__).resolve().parent.parent / "resources" / "pattern_guide.json"
# the guide to use, most specific first, and the bank tags that point to it
BY_TAG = [
    ("Sliding Window", {"Sliding Window"}), ("Two Pointers", {"Two Pointers"}), ("Monotonic Stack / Queue", {"Monotonic Stack", "Monotonic Queue"}),
    ("Union-Find", {"Union Find"}), ("Tries", {"Trie"}), ("Topological Sort", {"Topological Sort"}), ("Shortest Paths (Dijkstra/0-1 BFS)", {"Shortest Path"}),
    ("Heaps / Top-K", {"Heap (Priority Queue)"}), ("Backtracking", {"Backtracking"}), ("Binary Search (incl. on answer)", {"Binary Search"}),
    ("Linked Lists", {"Linked List"}), ("Binary Search Trees", {"Binary Search Tree"}), ("Trees (DFS/BFS)", {"Tree", "Binary Tree"}),
    ("Graphs (BFS/DFS)", {"Graph", "Breadth-First Search", "Depth-First Search"}), ("DP on Strings", {"Dynamic Programming", "String"}),
    ("2D DP / Knapsack", {"Dynamic Programming", "Matrix"}), ("1D Dynamic Programming", {"Dynamic Programming"}), ("Matrix / Grid", {"Matrix"}),
    ("Prefix Sums / Hashing", {"Prefix Sum"}), ("Greedy", {"Greedy"}), ("Bit Manipulation", {"Bit Manipulation"}), ("Math & Number Theory", {"Math", "Number Theory"}),
]
NOTE = "\n\n[REFERENCE: "
END = "[/REFERENCE]"


@lru_cache(maxsize=1)
def _guides() -> dict:
    return json.loads(GUIDE.read_text())


def allowed(mode: str, limited: bool = False) -> bool:
    """Only the practice coach gets reference. A graded interview and the limited assistants of a timed round never do."""
    return mode == "practice" and not limited


def pattern_for(tags: List[str]) -> Optional[str]:
    """The guide for a problem with these bank tags: the first entry whose tags are all there (so DP on a string beats plain DP)."""
    have = set(tags)
    for name, needs in BY_TAG:
        if needs <= have and name in _guides():
            return name
    return None


def note(mode: str, tags: List[str], limited: bool = False) -> str:
    """The reference block for the coach's system prompt, or "". It holds the guide's idea, its signs and its one-line reminder, and never its worked examples."""
    name = pattern_for(tags) if allowed(mode, limited) else None
    if not name:
        return ""
    g = _guides()[name]
    return (NOTE + f"our own guide to {name}, the pattern our problem bank files this problem under. The bank can be wrong, or name only one of several ways. Check it against the problem first: "
            "if it does not fit, ignore this block and do not mention the pattern. If it fits, use its words, so your explanations match what the learner reads in Roadmap. It is background, not a "
            "solution: do not copy it out, and everything above about never giving the full solution still holds.\n"
            f"What it is: {g['what']}\nHow to spot it: " + " ".join(g["signs"]) + f"\nRemember: {g['remember']}\n" + END)
