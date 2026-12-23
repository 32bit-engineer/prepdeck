"""Interactive diagrams for the Roadmap. Each pattern has a small simulator: you change its inputs, it returns the frames to animate.

A simulator takes the raw text of its inputs and returns a list of steps, each {"note": str, "scene": [widget, ...]}.
The widgets are the ones documented in api/visuals.py. Nothing here runs user code: inputs are parsed as numbers or words,
checked against small limits, and only ever fed to the fixed algorithm of that pattern.
"""

import heapq
import math
import re
from collections import deque
from typing import Any, Callable, Dict, List, Tuple

from api import visuals

MAX_STEPS = 40


# ---------------------------------------------------------------- input parsing

def ints(text: str, name: str, lo: int = 1, hi: int = 10, low: int = -99, high: int = 99) -> List[int]:
    parts = re.split(r"[,\s]+", (text or "").strip())
    try:
        out = [int(p) for p in parts if p]
    except ValueError:
        raise ValueError(f"{name}: use whole numbers separated by spaces, for example 4 8 15.")
    if not lo <= len(out) <= hi:
        raise ValueError(f"{name}: enter one number." if hi == 1 else f"{name}: enter {hi} numbers." if lo == hi else f"{name}: enter {lo} to {hi} numbers.")
    if any(not low <= x <= high for x in out):
        raise ValueError(f"{name}: keep each number between {low} and {high}.")
    return out


def one(text: str, name: str, low: int = -99, high: int = 99) -> int:
    return ints(text, name, 1, 1, low, high)[0]


def word(text: str, name: str, hi: int = 8, pattern: str = r"[A-Za-z]") -> str:
    t = (text or "").strip()
    if not 1 <= len(t) <= hi or not all(re.fullmatch(pattern, c) for c in t):
        raise ValueError(f"{name}: use 1 to {hi} letters.")
    return t


def pairs(text: str, name: str, sep: str, hi: int = 9, weighted: bool = False) -> List[Tuple]:
    out = []
    for tok in [t for t in re.split(r"[,\s]+", (text or "").strip()) if t]:
        m = re.fullmatch(rf"([A-Za-z0-9])\s*{re.escape(sep)}\s*([A-Za-z0-9])(?::(\d{{1,2}}))?", tok)
        if not m or (weighted and not m.group(3)):
            raise ValueError(f"{name}: write each link like A{sep}B" + (":3" if weighted else "") + ", separated by spaces.")
        out.append((m.group(1), m.group(2), int(m.group(3) or 1)))
    if not 1 <= len(out) <= hi:
        raise ValueError(f"{name}: enter 1 to {hi} links.")
    return out


# ---------------------------------------------------------------- scene helpers

def arr(cells, label="", marks=None, pointers=None, window=None, index=True):
    w: Dict[str, Any] = {"type": "array", "cells": list(cells), "label": label, "marks": {str(k): v for k, v in (marks or {}).items()}, "pointers": pointers or {}}
    if window is not None:
        w["window"] = list(window)
    if not index:
        w["index"] = False
    return w


def vs(**items):
    return {"type": "vars", "items": items}


def pipe(items, label="", kind="stack", marks=None):
    return {"type": "stack", "items": list(items), "label": label, "kind": kind, "marks": {str(k): v for k, v in (marks or {}).items()}}


def step(note: str, *scene) -> Dict[str, Any]:
    return {"note": note, "scene": [w for w in scene if w]}


def circle(names: List[str]) -> Dict[str, Tuple[float, float]]:
    n = len(names)
    return {v: (round(0.5 + 0.42 * math.cos(2 * math.pi * i / n - math.pi / 2), 3), round(0.5 + 0.4 * math.sin(2 * math.pi * i / n - math.pi / 2), 3)) for i, v in enumerate(names)}


def layers(names: List[str], edges: List[Tuple[str, str]]) -> Dict[str, Tuple[float, float]]:
    """Left to right by longest path, spread evenly inside each column."""
    depth = {v: 0 for v in names}
    for _ in names:
        for a, b in edges:
            depth[b] = max(depth[b], depth[a] + 1)
    cols: Dict[int, List[str]] = {}
    for v in names:
        cols.setdefault(depth[v], []).append(v)
    top = max(cols) or 1
    return {v: (round(0.06 + 0.88 * d / top, 3), round((i + 1) / (len(c) + 1), 3)) for d, c in cols.items() for i, v in enumerate(c)}


def graph(names, edges, pos, marks=None, edge_marks=None, notes=None, directed=False, weights=None):
    return {"type": "graph", "nodes": [{"id": v, "x": pos[v][0], "y": pos[v][1], **({"note": str(notes[v])} if notes and v in notes else {})} for v in names],
            "edges": [[a, b] for a, b in edges], "directed": directed, "marks": marks or {}, "edgeMarks": edge_marks or {},
            **({"weights": weights} if weights else {})}


def tree(root, marks=None):
    return {"type": "tree", "root": root, "marks": marks or {}}


def level_tree(vals: List[str]):
    """Level-order list ('1 2 3 null 4') -> nested nodes with ids t0, t1, ..."""
    nodes = [None if v.lower() == "null" else {"id": f"t{i}", "v": v, "kids": []} for i, v in enumerate(vals)]
    kids = deque(n for n in nodes[1:])
    for n in nodes:
        if n is None:
            continue
        for _ in range(2):
            n["kids"].append(kids.popleft() if kids else None)
    return nodes[0] if nodes and nodes[0] else None


# ---------------------------------------------------------------- the simulators

def sim_two_pointers(v):
    nums = sorted(ints(v["nums"], "Numbers", 2, 10)); target = one(v["target"], "Target", -198, 198)
    out = [step("The numbers are sorted. L starts at the smallest, R at the largest.", arr(nums, "nums", pointers={"L": 0, "R": len(nums) - 1}), vs(target=target))]
    l, r = 0, len(nums) - 1
    while l < r:
        s = nums[l] + nums[r]
        m = {l: "hl", r: "hl"}
        if s == target:
            out.append(step(f"{nums[l]} + {nums[r]} = {s}, which is the target. Found it.", arr(nums, "nums", {l: "ok", r: "ok"}, {"L": l, "R": r}), vs(sum=s, target=target)))
            return out
        if s < target:
            out.append(step(f"{nums[l]} + {nums[r]} = {s}, too small. Only a bigger left number can help, so L moves right.", arr(nums, "nums", {**m, l: "bad"}, {"L": l, "R": r}), vs(sum=s, target=target)))
            l += 1
        else:
            out.append(step(f"{nums[l]} + {nums[r]} = {s}, too big. Only a smaller right number can help, so R moves left.", arr(nums, "nums", {**m, r: "bad"}, {"L": l, "R": r}), vs(sum=s, target=target)))
            r -= 1
    out.append(step("The pointers met, so no two numbers add up to the target.", arr(nums, "nums", {i: "dim" for i in range(len(nums))}, {"L": min(l, len(nums) - 1), "R": max(r, 0)}), vs(target=target)))
    return out


def sim_prefix(v):
    nums = ints(v["nums"], "Numbers", 1, 9); k = one(v["k"], "Target sum k", -99, 99)
    seen: Dict[int, int] = {0: 1}; pre = count = 0
    out = [step("Idea: the sum of a slice is prefix[right] minus prefix[left]. Keep how often each prefix has appeared, so every earlier start is found in one lookup.", arr(nums, "nums"), vs(prefix=0, count=0, seen="{0:1}"))]
    for i, x in enumerate(nums):
        pre += x; need = pre - k; hit = seen.get(need, 0); count += hit
        note = f"Running total is {pre}. A slice ending here sums to {k} if an earlier total was {need}: seen {hit} time{'s' if hit != 1 else ''}, so add {hit}."
        out.append(step(note, arr(nums, "nums", {j: "ok" if j <= i else "dim" for j in range(len(nums))}, {"i": i}), vs(prefix=pre, looking_for=need, count=count, seen="{" + ", ".join(f"{a}:{b}" for a, b in seen.items()) + "}")))
        seen[pre] = seen.get(pre, 0) + 1
    out.append(step(f"{count} slice{'s' if count != 1 else ''} add up to {k}. One pass, so the cost grows with the length, not its square.", arr(nums, "nums"), vs(count=count)))
    return out


def sim_sliding_window(v):
    s = word(v["text"], "Text", 12, r"[A-Za-z0-9]"); left = best = 0; seen: Dict[str, int] = {}
    out = [step("Look for the longest stretch with no repeated character. The window is the stretch between L and R.", arr(list(s), "text", pointers={"L": 0}, window=[1, 0]), vs(best=0))]
    for r, ch in enumerate(s):
        if ch in seen and seen[ch] >= left:
            out.append(step(f"'{ch}' is already in the window (at {seen[ch]}), so the window is broken.", arr(list(s), "text", {r: "bad", seen[ch]: "bad"}, {"L": left, "R": r}, [left, r - 1]), vs(best=best)))
            left = seen[ch] + 1
            out.append(step(f"Move L past the old '{ch}', to {left}. The window is valid again.", arr(list(s), "text", {r: "hl"}, {"L": left, "R": r}, [left, r - 1]), vs(best=best)))
        seen[ch] = r
        best = max(best, r - left + 1)
        out.append(step(f"'{ch}' joins. The window is {s[left:r + 1]!r}, length {r - left + 1}. Best so far: {best}.", arr(list(s), "text", {i: "ok" for i in range(left, r + 1)} if r - left + 1 == best else {}, {"L": left, "R": r}, [left, r]), vs(best=best)))
    out.append(step(f"The longest stretch without repeats has length {best}. R only ever moved right and L never moved back, so it is one pass.", arr(list(s), "text"), vs(best=best)))
    return out


def sim_binary_search(v):
    nums = sorted(ints(v["nums"], "Numbers", 1, 12)); t = one(v["target"], "Target"); lo, hi = 0, len(nums) - 1
    def scene(lo, hi, mid=None, mark=None):
        m = {i: "dim" for i in range(len(nums)) if i < lo or i > hi}
        m.update(mark or {})
        return [arr(nums, "sorted numbers", m, {"lo": lo, "hi": hi, **({"mid": mid} if mid is not None else {})}, [lo, hi]), vs(target=t)]
    out = [step("The numbers are sorted. The answer, if there is one, lies between lo and hi: at first, everywhere.", *scene(lo, hi))]
    while lo <= hi:
        mid = (lo + hi) // 2
        if nums[mid] == t:
            out.append(step(f"Middle is {nums[mid]}, the target. Found at index {mid}.", *scene(lo, hi, mid, {mid: "ok"})))
            return out
        if nums[mid] < t:
            out.append(step(f"Middle is {nums[mid]}, smaller than {t}. Everything left of it is smaller still, so drop the left half.", *scene(lo, hi, mid, {mid: "bad"})))
            lo = mid + 1
        else:
            out.append(step(f"Middle is {nums[mid]}, bigger than {t}. Everything right of it is bigger still, so drop the right half.", *scene(lo, hi, mid, {mid: "bad"})))
            hi = mid - 1
    out.append(step(f"The range is empty, so {t} is not in the list. Each look halved the range: about log2(n) looks.", arr(nums, "sorted numbers", {i: "dim" for i in range(len(nums))}), vs(target=t)))
    return out


def sim_monotonic(v):
    temps = ints(v["temps"], "Temperatures", 2, 10, 1, 99); ans = [0] * len(temps); stack: List[int] = []
    def scene(i, marks=None):
        return [arr(temps, "temperature", {**{j: "dim" for j in range(i + 1, len(temps))}, **(marks or {})}, {"i": i}), pipe([f"{temps[j]}@{j}" for j in stack], "stack of waiting days"), arr(ans, "days to wait", index=False)]
    out = [step("For each day, how many days until a warmer one? Days still waiting sit on a stack, coolest on top.", arr(temps, "temperature"), pipe([], "stack of waiting days"), arr(ans, "days to wait", index=False))]
    for i, t in enumerate(temps):
        while stack and temps[stack[-1]] < t:
            j = stack.pop(); ans[j] = i - j
            out.append(step(f"Day {i} ({t}) is warmer than day {j} ({temps[j]}), so day {j} waits {i - j} day{'s' if i - j != 1 else ''} and leaves the stack.", *scene(i, {i: "ok", j: "hl"})))
        stack.append(i)
        out.append(step(f"Day {i} ({t}) has to wait, so it goes on the stack.", *scene(i, {i: "hl"})))
    out.append(step("Days left on the stack never meet a warmer day, so they stay 0. Each day was pushed and popped once: one pass.", arr(temps, "temperature"), pipe([f"{temps[j]}@{j}" for j in stack], "stack of waiting days"), arr(ans, "days to wait", index=False)))
    return out


def _heap_tree(h: List[int], marks=None):
    nodes = [{"id": f"h{i}", "v": str(x), "kids": []} for i, x in enumerate(h)]
    for i, n in enumerate(nodes):
        for c in (2 * i + 1, 2 * i + 2):
            n["kids"].append(nodes[c] if c < len(nodes) else None)
    return tree(nodes[0] if nodes else None, marks)


def sim_heap(v):
    nums = ints(v["nums"], "Numbers", 2, 10); k = one(v["k"], "k", 1, 9)
    if k > len(nums):
        raise ValueError("k: choose a k no bigger than the number of numbers.")
    h: List[int] = []; out = [step(f"Keep a small heap of the {k} largest numbers so far. The smallest of them is always on top, ready to be kicked out.", arr(nums, "stream"), vs(k=k))]
    for i, x in enumerate(nums):
        if len(h) < k:
            heapq.heappush(h, x)
            out.append(step(f"{x} arrives and there is room, so it goes in.", arr(nums, "stream", {i: "hl"}), _heap_tree(h, {"h0": "hl"}), vs(heap=sorted(h))))
        elif x > h[0]:
            gone = heapq.heapreplace(h, x)
            out.append(step(f"{x} beats the smallest kept number ({gone}), so {gone} leaves and {x} takes its place.", arr(nums, "stream", {i: "ok"}, ), _heap_tree(h, {"h0": "ok"}), vs(heap=sorted(h))))
        else:
            out.append(step(f"{x} is not bigger than the smallest kept number ({h[0]}), so it is ignored.", arr(nums, "stream", {i: "dim"}), _heap_tree(h), vs(heap=sorted(h))))
    out.append(step(f"The top of the heap, {h[0]}, is number {k} from the top (the kth largest). The heap never held more than {k} numbers.", arr(nums, "stream"), _heap_tree(h, {"h0": "ok"}), vs(kth_largest=h[0])))
    return out


def sim_intervals(v):
    items = []
    for tok in [t for t in re.split(r"[,\s]+", v["items"].strip()) if t]:
        m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", tok)
        if not m or int(m.group(1)) > int(m.group(2)):
            raise ValueError("Intervals: write them like 1-3 2-6 8-10, start first, separated by spaces.")
        items.append([int(m.group(1)), int(m.group(2))])
    if not 2 <= len(items) <= 8:
        raise ValueError("Intervals: enter 2 to 8.")
    items.sort(); top = max(b for _, b in items) + 1
    out = [step("Sort by start. Then each interval either overlaps the last merged one or starts a new one.", {"type": "intervals", "items": items, "max": top})]
    merged = [items[0][:]]
    out.append(step(f"Start with {items[0]} as the first merged interval.", {"type": "intervals", "items": merged, "max": top, "marks": {"0": "hl"}}))
    for a, b in items[1:]:
        last = merged[-1]
        if a <= last[1]:
            was = last[:]; last[1] = max(last[1], b)
            out.append(step(f"[{a}, {b}] starts at {a}, before {was[1]}, so it overlaps and the interval stretches to {last}.", {"type": "intervals", "items": merged, "max": top, "marks": {str(len(merged) - 1): "ok"}}))
        else:
            merged.append([a, b])
            out.append(step(f"[{a}, {b}] starts after {last[1]}, a gap, so it begins a new interval.", {"type": "intervals", "items": merged, "max": top, "marks": {str(len(merged) - 1): "hl"}}))
    out.append(step(f"Result: {merged}. Sorting costs the most, so it is O(n log n).", {"type": "intervals", "items": merged, "max": top, "marks": {str(i): "ok" for i in range(len(merged))}}))
    return out


def sim_greedy(v):
    nums = ints(v["nums"], "Jumps", 1, 10, 0, 9); far = 0
    out = [step("Each number is the longest jump from that spot. Keep only the furthest spot you can reach so far.", arr(nums, "max jump"), vs(furthest=0))]
    for i, x in enumerate(nums):
        if i > far:
            out.append(step(f"Spot {i} is beyond the furthest reach ({far}). Stuck: the end cannot be reached.", arr(nums, "max jump", {j: "ok" if j <= far else "bad" for j in range(len(nums))}, {"i": i}), vs(furthest=far)))
            return out
        far = max(far, i + x)
        out.append(step(f"At {i} you can jump {x}, to {i + x}. Furthest reach is now {far}.", arr(nums, "max jump", {j: "ok" if j <= far else "dim" for j in range(len(nums))}, {"i": i}), vs(furthest=far)))
        if far >= len(nums) - 1:
            out.append(step(f"The reach covers the last spot ({len(nums) - 1}). It can be done, and one best choice per spot was enough.", arr(nums, "max jump", {j: "ok" for j in range(len(nums))}, {"i": i}), vs(furthest=far)))
            return out
    return out


def sim_linked(v):
    vals = ints(v["values"], "Values", 2, 8); c = one(v["loop"], "Loop back to index (-1 for none)", -1, 7)
    if c >= len(vals):
        raise ValueError("Loop back to index: pick an index inside the list, or -1 for no loop.")
    nxt = lambda i: None if i is None else (i + 1 if i + 1 < len(vals) else (c if c >= 0 else None))
    cyc = {"cycle": c} if c >= 0 else {}
    def scene(s, f, mark=None):
        return [{"type": "linked", "values": vals, "pointers": {k: x for k, x in (("slow", s), ("fast", f)) if x is not None}, "marks": {str(k): m for k, m in (mark or {}).items()}, **cyc}]
    out = [step("Slow moves one step, fast moves two. If the list loops, fast must lap slow and they meet; if not, fast falls off the end.", *scene(0, 0))]
    s = f = 0
    for _ in range(30):
        s = nxt(s); f = nxt(nxt(f))
        if f is None:
            out.append(step("Fast reached the end (null). There is no loop.", *scene(s, vals and len(vals) - 1)))
            return out
        if s == f:
            out.append(step(f"Slow and fast stand on the same node (index {s}). There is a loop.", *scene(s, f, {s: "ok"})))
            return out
        out.append(step(f"Slow is on index {s}, fast on index {f}.", *scene(s, f)))
        if len(out) >= MAX_STEPS:
            break
    return out


def sim_tree(v):
    vals = re.split(r"[,\s]+", v["tree"].strip())
    if not 1 <= len(vals) <= 15 or vals[0].lower() == "null" or not all(re.fullmatch(r"\d{1,2}|null", x, re.I) for x in vals):
        raise ValueError("Tree: list up to 15 values level by level, with null for a missing child, for example 1 2 3 4 5 null 7.")
    root = level_tree(vals)
    if root is None:
        raise ValueError("Tree: the first value is the root and cannot be null.")
    done: List[str] = []; q = deque([root]); result: List[List[str]] = []
    out = [step("Walk the tree level by level with a queue: take a node, record it, then queue its children.", tree(root), pipe([root["v"]], "queue", "queue"))]
    while q:
        size = len(q); level = []
        for _ in range(size):
            n = q.popleft(); level.append(n["v"]); done.append(n["id"])
            q.extend(k for k in n["kids"] if k)
            out.append(step(f"Visit {n['v']}. Its children join the back of the queue.", tree(root, {**{d: "ok" for d in done}, n["id"]: "hl"}), pipe([x["v"] for x in q], "queue", "queue"), vs(this_level=level, levels=result)))
        result.append(level)
        out.append(step(f"Level done: {level}. Whatever is in the queue now is exactly the next level.", tree(root, {d: "ok" for d in done}), pipe([x["v"] for x in q], "queue", "queue"), vs(levels=result)))
    return out[:MAX_STEPS]


def sim_bst(v):
    vals = ints(v["values"], "Insert", 2, 8, 1, 99); t = one(v["target"], "Search for", 1, 99)
    root: Dict[str, Any] = {}
    def insert(n, x):
        if not n:
            return {"id": f"n{x}", "v": str(x), "kids": [None, None]}
        side = 0 if x < int(n["v"]) else 1
        n["kids"][side] = insert(n["kids"][side], x)
        return n
    out = []; seen = set()
    for x in vals:
        if x in seen:
            continue
        seen.add(x); root = insert(root, x) if root else {"id": f"n{x}", "v": str(x), "kids": [None, None]}
        out.append(step(f"Insert {x}: go left at every bigger node, right at every smaller one, and stop at the first empty spot." if len(out) else f"{x} is the first value, so it becomes the root.", tree(root, {f"n{x}": "hl"})))
    path, n = [], root
    while n:
        path.append(n["id"]); x = int(n["v"])
        if x == t:
            out.append(step(f"{x} is the target. Found, after looking at {len(path)} node{'s' if len(path) > 1 else ''}.", tree(root, {**{p: "a" for p in path}, n["id"]: "ok"})))
            return out
        out.append(step(f"{t} is {'smaller' if t < x else 'bigger'} than {x}, so every value in the {'right' if t > x else 'left'} subtree is wrong too: go {'left' if t < x else 'right'}.", tree(root, {**{p: "a" for p in path}, n["id"]: "hl"})))
        n = n["kids"][0 if t < x else 1]
    out.append(step(f"Ran off the tree. {t} is not in it. Each step discarded a whole side, so a balanced tree needs about log2(n) steps.", tree(root, {p: "dim" for p in path})))
    return out


def sim_trie(v):
    words = [w.lower() for w in re.split(r"[,\s]+", v["words"].strip()) if w]; prefix = word(v["prefix"], "Prefix", 5).lower()
    if not 1 <= len(words) <= 3 or any(not re.fullmatch(r"[a-z]{1,5}", w) for w in words):
        raise ValueError("Words: give 1 to 3 words of up to 5 letters, separated by spaces.")
    root = {"id": "root", "v": "*", "kids": []}; out = [step("A trie stores words letter by letter. Words that start the same share the same path.", tree(root))]
    def child(n, ch):
        return next((k for k in n["kids"] if k["v"] == ch), None)
    for w in words:
        n = root; made = []
        for i, ch in enumerate(w):
            k = child(n, ch)
            new = k is None
            if new:
                k = {"id": n["id"] + ch, "v": ch, "kids": [], "edge": ch}; n["kids"].append(k)
            made.append(k["id"]); n = k
            out.append(step(f"Insert '{w}': letter '{ch}' " + ("has no branch yet, so make one." if new else "already has a branch here, so reuse it."), tree(root, {m: "a" for m in made[:-1]} | {k["id"]: "ok" if new else "hl"})))
    n, path = root, []
    for ch in prefix:
        n = child(n, ch) if n else None
        if not n:
            out.append(step(f"No branch for '{ch}'. No stored word starts with '{prefix}'.", tree(root, {p: "a" for p in path})))
            return out
        path.append(n["id"])
        out.append(step(f"Follow '{ch}'.", tree(root, {p: "a" for p in path})))
    out.append(step(f"The whole prefix '{prefix}' was found, so some stored word starts with it. The cost depends on the prefix length only, not on how many words are stored.", tree(root, {p: "ok" for p in path})))
    return out[:MAX_STEPS]


def _gnames(edges):
    return sorted({x for a, b, _ in edges for x in (a, b)})


def sim_graph(v):
    edges = pairs(v["edges"], "Links", "-"); start = word(v["start"], "Start", 1, r"[A-Za-z0-9]"); goal = word(v["goal"], "Goal", 1, r"[A-Za-z0-9]")
    names = _gnames(edges)
    if len(names) > 8 or start not in names or goal not in names:
        raise ValueError("Start and Goal must appear in the links, and there can be at most 8 nodes.")
    adj = {n: [] for n in names}
    for a, b, _ in edges:
        adj[a].append(b); adj[b].append(a)
    pos = circle(names); es = [(a, b) for a, b, _ in edges]; dist = {start: 0}; q = deque([start]); seen = {start}
    key = lambda a, b: a + "-" + b
    out = [step(f"Breadth-first search from {start}: visit everything one step away, then two steps away, and so on.", graph(names, es, pos, {start: "hl"}, notes={start: 0}), pipe([start], "queue", "queue"))]
    while q:
        u = q.popleft()
        for w in sorted(adj[u]):
            if w not in seen:
                seen.add(w); dist[w] = dist[u] + 1; q.append(w)
                em = {key(a, b): "hl" for a, b in es if {a, b} == {u, w}}
                out.append(step(f"From {u}, {w} is new: it is {dist[w]} step{'s' if dist[w] > 1 else ''} from {start}. Queue it.", graph(names, es, pos, {**{x: "ok" for x in seen}, u: "hl", w: "a"}, em, dist), pipe(list(q), "queue", "queue")))
                if w == goal:
                    out.append(step(f"{goal} is {dist[goal]} step{'s' if dist[goal] > 1 else ''} from {start}. BFS reaches nodes in order of distance, so no shorter route exists.", graph(names, es, pos, {**{x: "ok" for x in seen}, goal: "hl"}, notes=dist), pipe(list(q), "queue", "queue")))
                    return out[:MAX_STEPS]
    out.append(step(f"{goal} is not reachable from {start}.", graph(names, es, pos, {x: "ok" for x in seen}, notes=dist)))
    return out[:MAX_STEPS]


def sim_topo(v):
    edges = pairs(v["edges"], "Prerequisites", ">"); names = _gnames(edges)
    if len(names) > 7:
        raise ValueError("Prerequisites: at most 7 different names.")
    es = [(a, b) for a, b, _ in edges]; pos = layers(names, es); indeg = {n: 0 for n in names}; adj = {n: [] for n in names}
    for a, b in es:
        indeg[b] += 1; adj[a].append(b)
    q = deque(n for n in names if indeg[n] == 0); order: List[str] = []
    scene = lambda marks=None: [graph(names, es, pos, marks, notes={n: f"in={indeg[n]}" for n in names}, directed=True), pipe(list(q), "ready (nothing left before them)", "queue"), vs(order=" ".join(order) or "-")]
    out = [step("A > B means A must come before B. 'in' counts what still has to happen before each item. Items with 0 are ready.", *scene({n: "hl" for n in q}))]
    while q:
        u = q.popleft(); order.append(u)
        out.append(step(f"Do {u} now. Everything waiting only on it moves closer to ready.", *scene({u: "ok"})))
        for w in adj[u]:
            indeg[w] -= 1
            if indeg[w] == 0:
                q.append(w)
        out.append(step(f"{u} is done: its followers lose one prerequisite" + (f", and {', '.join(x for x in adj[u] if indeg[x] == 0)} become ready." if any(indeg[x] == 0 for x in adj[u]) else "."), *scene({x: "ok" for x in order} | {x: "hl" for x in q})))
    out.append(step("A valid order: " + " then ".join(order) + "." if len(order) == len(names) else f"Only {len(order)} of {len(names)} could be ordered. The rest wait on each other in a cycle, so no valid order exists.", *scene({x: "ok" for x in order})))
    return out[:MAX_STEPS]


def sim_union(v):
    n = one(v["n"], "Items", 2, 8); es = [(int(a), int(b)) for a, b, _ in pairs(v["links"], "Links", "-", 9)]
    if any(a >= n or b >= n for a, b in es):
        raise ValueError(f"Links: use item numbers from 0 to {n - 1}.")
    parent = list(range(n)); comps = n
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    names = [str(i) for i in range(n)]; pos = circle(names); drawn: List[Tuple[str, str]] = []
    colour = lambda: {str(i): ("a" if find(i) % 2 else "b") if find(i) != i or any(find(j) == i and j != i for j in range(n)) else "dim" for i in range(n)}
    scene = lambda hl=None: [graph(names, drawn, pos, {**colour(), **(hl or {})}), arr(parent, "parent of each item"), vs(groups=comps)]
    out = [step("Every item starts in a group of its own: it is its own parent.", graph(names, [], pos), arr(parent, "parent of each item"), vs(groups=comps))]
    for a, b in es:
        ra, rb = find(a), find(b)
        if ra == rb:
            out.append(step(f"{a} and {b} already share the leader {ra}, so this link joins nothing new.", *scene({str(a): "bad", str(b): "bad"})))
        else:
            parent[rb] = ra; comps -= 1; drawn.append((str(a), str(b)))
            out.append(step(f"{a} (leader {ra}) and {b} (leader {rb}) were apart. Make {ra} the parent of {rb}: two groups become one.", *scene({str(a): "hl", str(b): "hl"})))
    out.append(step(f"{comps} group{'s' if comps != 1 else ''} remain. Asking 'are these connected?' only needs to compare two leaders.", *scene()))
    return out[:MAX_STEPS]


def sim_dijkstra(v):
    edges = pairs(v["edges"], "Roads", "-", 10, True); names = _gnames(edges); start = word(v["start"], "Start", 1, r"[A-Za-z0-9]")
    if len(names) > 7 or start not in names:
        raise ValueError("Start must appear in the roads, and there can be at most 7 places.")
    adj = {n: [] for n in names}
    for a, b, w in edges:
        adj[a].append((b, w)); adj[b].append((a, w))
    es = [(a, b) for a, b, _ in edges]; pos = circle(names); wt = {f"{a}-{b}": w for a, b, w in edges}
    dist = {start: 0}; heap = [(0, start)]; done: set = set()
    scene = lambda marks=None: [graph(names, es, pos, marks, notes={n: dist.get(n, "inf") for n in names}, weights=wt), pipe([f"{d}:{n}" for d, n in sorted(heap)], "to visit (cheapest first)", "queue")]
    out = [step(f"Dijkstra from {start}: always settle the cheapest place not yet settled. Numbers under nodes are the best known cost.", *scene({start: "hl"}))]
    while heap and len(out) < MAX_STEPS:
        d, u = heapq.heappop(heap)
        if u in done:
            continue
        done.add(u)
        out.append(step(f"Settle {u} at cost {d}. No cheaper route can exist, since every other place costs at least this much.", *scene({**{x: "ok" for x in done}, u: "hl"})))
        for w, c in adj[u]:
            if w not in done and d + c < dist.get(w, 10 ** 9):
                dist[w] = d + c; heapq.heappush(heap, (d + c, w))
                out.append(step(f"Going through {u} reaches {w} for {d} + {c} = {d + c}, the best so far.", *scene({**{x: "ok" for x in done}, u: "hl", w: "a"})))
    out.append(step("Done: " + ", ".join(f"{n} {dist.get(n, 'unreachable')}" for n in names) + ". Costs must not be negative, or settled places could still get cheaper.", *scene({x: "ok" for x in done})))
    return out[:MAX_STEPS]


def sim_backtrack(v):
    items = ints(v["items"], "Items", 1, 3, 1, 9); root = {"id": "r", "v": "[]", "kids": []}; out = []
    def node(path):
        return "r" + "".join("1" if p else "0" for p in path)
    state: Dict[str, Any] = {"path": [], "res": []}
    nodes = {"r": root}
    out.append(step("For every item choose: take it, or skip it. After the last item, the choices made form one answer.", tree(root, {"r": "hl"}), vs(path=[], answers=[])))
    def go(i, taken, flags):
        parent = nodes[node(flags)]
        if i == len(items):
            state["res"].append(list(taken))
            out.append(step(f"All items decided: {taken} is one answer. Step back and try the other choice.", tree(root, {node(flags): "ok"}), vs(path=taken, answers=state["res"])))
            return
        for take in (True, False):
            f = flags + [take]; t = taken + [items[i]] if take else list(taken)
            n = {"id": node(f), "v": str(t).replace(" ", ""), "edge": ("take " if take else "skip ") + str(items[i]), "kids": []}
            parent["kids"].append(n); nodes[n["id"]] = n
            out.append(step(f"Item {items[i]}: {'take' if take else 'skip'} it. The path so far is {t}.", tree(root, {n["id"]: "hl"}), vs(path=t, answers=state["res"])))
            go(i + 1, t, f)
    go(0, [], [])
    out.append(step(f"{len(state['res'])} answers in all: every subset, since each item doubled the choices (2 to the power {len(items)}).", tree(root), vs(answers=state["res"])))
    return out[:MAX_STEPS]


def sim_dp1(v):
    nums = ints(v["nums"], "House values", 1, 8, 0, 99); dp: List[Any] = ["" for _ in nums]
    out = [step("Rob houses for the most money, but never two neighbours. dp[i] is the best total using houses 0 to i.", arr(nums, "house values"), arr(dp, "dp (best total)"))]
    for i, x in enumerate(nums):
        skip = dp[i - 1] if i >= 1 else 0; take = x + (dp[i - 2] if i >= 2 else 0); dp[i] = max(skip, take)
        out.append(step(f"House {i}: skip it and keep {skip}, or rob it for {x} + {dp[i - 2] if i >= 2 else 0} = {take}. Best is {dp[i]}.", arr(nums, "house values", {i: "hl"}), arr(dp, "dp (best total)", {i: "ok", **({i - 1: "a"} if i >= 1 else {}), **({i - 2: "b"} if i >= 2 else {})}), vs(skip=skip, take=take)))
    out.append(step(f"The answer is the last cell: {dp[-1]}. Each cell used only the two before it, so the work is linear.", arr(nums, "house values"), arr(dp, "dp (best total)", {len(nums) - 1: "ok"})))
    return out


def sim_knapsack(v):
    w = ints(v["weights"], "Weights", 1, 4, 1, 9); val = ints(v["values"], "Values", 1, 4, 0, 99); cap = one(v["capacity"], "Capacity", 1, 9)
    if len(w) != len(val):
        raise ValueError("Weights and values need the same count.")
    n = len(w); dp = [[0] * (cap + 1) for _ in range(n + 1)]
    cells = lambda upto: [[dp[i][c] if i <= upto else "" for c in range(cap + 1)] for i in range(n + 1)]
    head = {"rows": ["none"] + [f"w{w[i]} v{val[i]}" for i in range(n)], "cols": list(range(cap + 1))}
    grid = lambda upto, marks=None: {"type": "grid", "cells": cells(upto), "headers": head, "label": "best value by item (row) and capacity (column)", "marks": marks or {}}
    out = [step("Row i, column c: the best value using the first i items with room c. With no items the value is 0.", grid(0))]
    for i in range(1, n + 1):
        for c in range(cap + 1):
            dp[i][c] = dp[i - 1][c]
            if w[i - 1] <= c:
                dp[i][c] = max(dp[i][c], dp[i - 1][c - w[i - 1]] + val[i - 1])
        out.append(step(f"Item {i} (weight {w[i - 1]}, value {val[i - 1]}): each cell is the better of skipping it (cell above) or taking it (value {val[i - 1]} plus the cell above, {w[i - 1]} columns left).", grid(i, {f"{i},{c}": "hl" for c in range(cap + 1)})))
    out.append(step(f"The answer is the bottom right cell: {dp[n][cap]}. The table has items x capacity cells, so that is the cost.", grid(n, {f"{n},{cap}": "ok"})))
    return out


def sim_edit(v):
    a = word(v["a"], "From", 6).lower(); b = word(v["b"], "To", 6).lower(); m, n = len(a), len(b)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j
    shown = lambda upto: [[dp[i][j] if i <= upto else "" for j in range(n + 1)] for i in range(m + 1)]
    head = {"rows": ["-"] + list(a), "cols": ["-"] + list(b)}
    grid = lambda upto, marks=None: {"type": "grid", "cells": shown(upto), "headers": head, "label": f"edits to turn the first i letters of '{a}' into the first j of '{b}'", "marks": marks or {}}
    out = [step(f"The first row and column are easy: turning '' into a word costs one insertion per letter, and the reverse one deletion each.", grid(0))]
    full = [row[:] for row in dp]
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            full[i][j] = full[i - 1][j - 1] if a[i - 1] == b[j - 1] else 1 + min(full[i - 1][j], full[i][j - 1], full[i - 1][j - 1])
        dp[i] = full[i]
        out.append(step(f"Row '{a[i - 1]}': where the letters match, copy the diagonal; otherwise take 1 + the smallest of left, above, diagonal (insert, delete, replace).", grid(i, {f"{i},{j}": "hl" for j in range(1, n + 1)})))
    out.append(step(f"'{a}' becomes '{b}' in {dp[m][n]} edit{'s' if dp[m][n] != 1 else ''}: the bottom right cell. Cost is the table size, m x n.", grid(m, {f"{m},{n}": "ok"})))
    return out


def sim_grid(v):
    rows = [r for r in re.split(r"[,\s]+", v["grid"].strip()) if r]
    if not 1 <= len(rows) <= 5 or len({len(r) for r in rows}) != 1 or not 1 <= len(rows[0]) <= 6 or any(set(r) - {"0", "1"} for r in rows):
        raise ValueError("Grid: up to 5 rows of up to 6 cells, each 0 (water) or 1 (land), rows separated by spaces, for example 1100 1001 0011.")
    h, w = len(rows), len(rows[0]); seen: set = set(); islands = 0; groups: List[set] = []
    scene = lambda marks=None: [{"type": "grid", "cells": [list(r) for r in rows], "label": "1 is land, 0 is water", "marks": marks or {}}, vs(islands=islands)]
    colours = ["ok", "a", "b", "hl"]
    paint = lambda: {f"{r},{c}": colours[i % 4] for i, g in enumerate(groups) for r, c in g}
    out = [step("Count the islands: groups of land cells joined up, down, left or right. Scan every cell; when unseen land turns up, flood the whole island.", *scene())]
    for r in range(h):
        for c in range(w):
            if rows[r][c] == "1" and (r, c) not in seen:
                islands += 1; island = set(); stack = [(r, c)]
                while stack:
                    y, x = stack.pop()
                    if (y, x) in island or not (0 <= y < h and 0 <= x < w) or rows[y][x] != "1":
                        continue
                    island.add((y, x)); stack += [(y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)]
                out.append(step(f"Unseen land at row {r}, column {c}: a new island (number {islands}).", *scene({**paint(), f"{r},{c}": "hl"})))
                seen |= island; groups.append(island)
                out.append(step(f"Flood from there: all {len(island)} connected land cell{'s' if len(island) != 1 else ''} are marked, so they will not be counted again.", *scene(paint())))
    out.append(step(f"{islands} island{'s' if islands != 1 else ''}. Every cell was visited at most once.", *scene(paint())))
    return out[:MAX_STEPS]


def sim_bits(v):
    n = one(v["n"], "Number", 1, 255); width = max(8, n.bit_length()); count = 0
    bits = lambda x: list(format(x, f"0{width}b"))
    out = [step("n & (n - 1) switches off the lowest 1 bit. Count how many times you can do that before n is 0.", arr(bits(n), f"n = {n}", index=False), vs(count=0))]
    while n:
        below = n - 1; low = (n & -n).bit_length() - 1
        out.append(step(f"n - 1 flips the lowest 1 (and the zeros after it). Compare n = {n} with n - 1 = {below}.", arr(bits(n), f"n = {n}", {width - 1 - low: "hl"}, index=False), arr(bits(below), f"n - 1 = {below}", {i: "a" for i in range(width - 1 - low, width)}, index=False), vs(count=count)))
        n &= below; count += 1
        out.append(step(f"AND them: that lowest 1 is gone. n is now {n}, and count is {count}.", arr(bits(n), f"n = {n}", index=False), vs(count=count)))
    out.append(step(f"n reached 0, so the number had {count} one-bit{'s' if count != 1 else ''}. The loop runs once per 1 bit, not once per bit.", arr(bits(0), "n = 0", index=False), vs(count=count)))
    return out[:MAX_STEPS]


def sim_sieve(v):
    n = one(v["n"], "Up to", 10, 60); prime = [True] * (n + 1); out = []; show = list(range(2, n + 1)); cols = 10
    rows = lambda: [[x if True else "" for x in show[i:i + cols]] for i in range(0, len(show), cols)]
    def grid(marks):
        return {"type": "grid", "cells": rows(), "label": f"numbers 2 to {n}", "marks": {f"{(x - 2) // cols},{(x - 2) % cols}": m for x, m in marks.items()}}
    marks: Dict[int, str] = {}
    out.append(step("Find all primes up to n. Pick the next unmarked number: it is prime. Cross out its multiples.", grid(marks)))
    p = 2
    while p * p <= n:
        if prime[p]:
            multiples = list(range(p * p, n + 1, p))
            for m in multiples:
                prime[m] = False
            for m in multiples:
                marks[m] = "bad"
            marks[p] = "ok"
            out.append(step(f"{p} is prime. Cross out its multiples from {p * p} on ({', '.join(map(str, multiples[:5]))}{', ...' if len(multiples) > 5 else ''}); the smaller ones were already crossed out by smaller primes.", grid(dict(marks))))
        p += 1
    for x in range(2, n + 1):
        if prime[x]:
            marks[x] = "ok"
    out.append(step(f"Nothing left to cross out once p * p passes {n}. The uncrossed numbers are the primes: {', '.join(str(x) for x in range(2, n + 1) if prime[x])}.", grid(marks)))
    return out


# name -> (inputs [(key, label, default)], function)
SIMS: Dict[str, Tuple[str, List[Tuple[str, str, str]], Callable]] = {
    "two-pointers": ("Find two numbers that add up to the target", [("nums", "Numbers", "1 3 4 6 8 11"), ("target", "Target", "10")], sim_two_pointers),
    "prefix-sums-hashing": ("Count slices that add up to k", [("nums", "Numbers", "1 2 1 3 2"), ("k", "k", "3")], sim_prefix),
    "sliding-window": ("Longest stretch without a repeated character", [("text", "Text", "pwwkew")], sim_sliding_window),
    "binary-search": ("Find a number in a sorted list", [("nums", "Numbers", "1 3 5 7 9 11 13"), ("target", "Target", "9")], sim_binary_search),
    "monotonic-stack-queue": ("Days until a warmer day", [("temps", "Temperatures", "73 74 75 71 69 72 76 73")], sim_monotonic),
    "heaps-top-k": ("The kth largest number", [("nums", "Numbers", "5 3 8 1 9 2"), ("k", "k", "3")], sim_heap),
    "intervals": ("Merge overlapping intervals", [("items", "Intervals", "1-3 2-6 8-10 9-12")], sim_intervals),
    "greedy": ("Can you jump to the last spot?", [("nums", "Max jump from each spot", "2 3 1 1 4")], sim_greedy),
    "linked-lists": ("Does the list loop back on itself?", [("values", "Values", "3 2 0 4 5"), ("loop", "Last node links back to index (-1 for none)", "1")], sim_linked),
    "trees": ("Visit a tree level by level", [("tree", "Tree, level by level (null for a gap)", "1 2 3 4 5 null 7")], sim_tree),
    "binary-search-trees": ("Build a search tree, then look a value up", [("values", "Insert", "5 3 8 1 4 7 9"), ("target", "Search for", "4")], sim_bst),
    "tries": ("Store words, then check a prefix", [("words", "Words", "cat car dog"), ("prefix", "Prefix", "ca")], sim_trie),
    "graphs": ("Fewest steps between two nodes", [("edges", "Links", "A-B B-C A-D D-E C-F E-F"), ("start", "Start", "A"), ("goal", "Goal", "F")], sim_graph),
    "topological-sort": ("Order tasks that depend on each other", [("edges", "Before > after", "A>C B>C C>D C>E A>D")], sim_topo),
    "union-find": ("Which items are connected?", [("n", "Items (0 to n-1)", "6"), ("links", "Links", "0-1 1-2 3-4 2-0 4-5")], sim_union),
    "shortest-paths": ("Cheapest route from one place", [("edges", "Roads (A-B:cost)", "A-B:4 A-C:2 B-C:1 B-D:5 C-E:8 D-F:3 E-F:2"), ("start", "Start", "A")], sim_dijkstra),
    "backtracking": ("Every subset of some items", [("items", "Items (up to 3)", "1 2 3")], sim_backtrack),
    "1d-dynamic-programming": ("Most money without robbing neighbours", [("nums", "House values", "2 7 9 3 1")], sim_dp1),
    "2d-dp-knapsack": ("Best value that fits in the bag", [("weights", "Weights", "1 3 4"), ("values", "Values", "15 20 30"), ("capacity", "Capacity", "4")], sim_knapsack),
    "dp-on-strings": ("Fewest edits to turn one word into another", [("a", "From", "cat"), ("b", "To", "cart")], sim_edit),
    "matrix-grid": ("Count islands in a grid", [("grid", "Rows (1 land, 0 water)", "1101 1100 0011")], sim_grid),
    "bit-manipulation": ("Count the 1 bits of a number", [("n", "Number", "44")], sim_bits),
    "math-number-theory": ("Find every prime up to n", [("n", "Up to", "30")], sim_sieve),
}


def spec(slug: str) -> Dict[str, Any]:
    title, fields, _ = SIMS[slug]
    return {"title": title, "inputs": [{"key": k, "label": l, "default": d} for k, l, d in fields]}


def run(slug: str, values: Dict[str, str]) -> Dict[str, Any]:
    """The frames for a pattern with the given inputs (missing ones use the defaults). Raises ValueError with a friendly message."""
    title, fields, fn = SIMS[slug]
    given = {k: str(values.get(k, d))[:120] for k, _, d in fields}
    steps = fn(given)[:MAX_STEPS]
    for s in steps:
        for w in s["scene"]:
            bad = visuals.widget_problems(w)
            if bad:
                raise ValueError("That input draws something this diagram can't show. " + bad[0])
    return {"title": title, "values": given, "steps": steps}
