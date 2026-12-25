# Does the pattern guide help the practice coach? (#20, #27)

Measured 2026-12-25 with `gpt-6.1-terra`. 10 bank problems with a guide (Sliding Window, Binary Search, Two Pointers, Greedy, Linked Lists, Tries, Math), each asked the same stuck-learner question ("what kind of problem is this and how should I start, no code") twice with the guide and twice without: 40 answers, read by hand.

| | without guide | with guide |
|---|---|---|
| names the pattern | 3 of 20 | 5 of 20 |
| code block (a leak) | 0 | 0 |
| mean length | 42 words | 41 words |

What the answers show:
- With the guide the coach names the pattern the Roadmap uses, and it does so on both runs (a "sliding window" problem: 2 of 2 with, 0 of 2 without). Without it, the same problem gets differently worded descriptions each run.
- It does not force a pattern: on a Tries problem both variants talked about edits, and neither said "trie".
- No answer gave code or the full approach. The guard (practice only, never graded interviews or limited assistants) held.
- The effect is **modest**. The coach already names obvious patterns without help (binary search on a sorted array).

Decision: keep the guide. It is cheap (about 250 tokens a message), leaks nothing, and makes explanations match the Roadmap. Do not claim more than "more consistent wording".

## Rubric library for concepts and resume graders: not built

The grader set already scores those two cases correctly (wrong concepts 1.0, vague resume 1.0, on a stronger model and mostly on the 7B), so there is no measured failure a rubric would fix. Build it when a concepts or resume case grades wrongly.
