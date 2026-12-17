# What a LeetCode-style Python environment has ready: typing names, the usual modules, and the ListNode / TreeNode classes.
# Run before the candidate's code, which may define its own versions of the classes.
from typing import *
import collections, heapq, bisect, math, itertools, functools, re, string, sys, random
from collections import defaultdict, deque, Counter, OrderedDict
from heapq import heappush, heappop, heapify, heappushpop, heapreplace, nlargest, nsmallest
from bisect import bisect_left, bisect_right, insort
from functools import lru_cache, cache, reduce
from itertools import accumulate, combinations, permutations, product, chain, zip_longest, groupby


class ListNode:
    def __init__(self, val=0, next=None):
        self.val = val
        self.next = next

    def __eq__(self, other):
        a, b = self, other
        while isinstance(a, ListNode) and isinstance(b, ListNode):
            if a.val != b.val:
                return False
            a, b = a.next, b.next
        return a is None and b is None

    def __repr__(self):
        out, n = [], self
        while n is not None and len(out) < 1000:
            out.append(n.val)
            n = n.next
        return repr(out)


class TreeNode:
    def __init__(self, val=0, left=None, right=None):
        self.val = val
        self.left = left
        self.right = right

    def __eq__(self, other):
        return isinstance(other, TreeNode) and self.val == other.val and self.left == other.left and self.right == other.right

    def __repr__(self):
        out, q = [], [self]
        while q and len(out) < 1000:
            n = q.pop(0)
            out.append(None if n is None else n.val)
            if n is not None:
                q += [n.left, n.right]
        while out and out[-1] is None:
            out.pop()
        return repr(out)
