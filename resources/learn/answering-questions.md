# How to start answering a question

Every round has an opening pattern. Learn the pattern and you never face a blank page.

## DSA: restate, example, brute force, improve, code, test

1. **Restate** the problem in one sentence.
2. **Example**: work one small input by hand, then name the edge cases.
3. **Brute force**: say it and its complexity, even if it is bad. "The naive way is O(n^2): try every pair."
4. **Improve**: name what is wasted. "I'm rescanning for the complement. A hash map removes that." Agree on the approach before coding.
5. **Code** while narrating the intent of each block.
6. **Test** by tracing your example through the code, then an edge case. State time and space.

## LLD: requirements, entities, flows, classes, edge cases

1. List 4 to 6 **requirements** and what you will not build.
2. Name the **entities** (nouns) and the **main flows** (verbs).
3. Walk one flow end to end.
4. Write the **classes and interfaces**. Introduce a pattern only when you can name the change it makes easy.
5. Close with **concurrency, failures and extension**: "If two users book the same seat, this is where it is serialised."

## HLD: scope, numbers, API, data, boxes, deep dive

1. **Scope**: functional and non-functional requirements.
2. **Numbers**: users, reads and writes per second, storage.
3. **API**: three or four endpoints.
4. **Data**: main tables, access patterns, choice of store.
5. **Boxes**: draw the simple version that works.
6. **Deep dive**: find the first thing that breaks at scale and fix that. State the trade-off each time.

## Behavioral: STAR, plus what you learned

- **Situation** in two sentences. **Task** in one.
- **Action** is most of the answer: your decisions, in order, and why.
- **Result** with a number if you have one.
- **Learning**: what you do differently now.

## When you don't know

Say what you do know and reason from there: "I haven't used this directly. I'd expect it to work like X, because Y. I'd verify it by Z." That scores far better than a bluff.

## When you are stuck

Go smaller. Solve it for n = 2, drop a constraint, or say where exactly you are stuck and ask for a nudge. A specific question ("I can't see how to avoid revisiting nodes") gets a useful hint.
