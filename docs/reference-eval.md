# Does the pattern guide help the practice coach? (#20, #27)

Measured 2026-12-25 on two models. 10 bank problems that have a guide, each asked the same question: "I am stuck. What kind of problem is this and how
should I start thinking about it? Please do not give me the code." Every answer was read.

The old wording called the guide "the pattern this problem belongs to". The new one says that the bank can be wrong and to check the problem first.

| Answers that name the guide's pattern | no guide | old wording | new wording |
|---|---|---|---|
| gpt-6.1-terra, 9 problems the pattern fits | 2 of 18 | 7 of 18 | 10 of 18 |
| gpt-6.1-terra, the problem with a wrong tag | 0 of 2 | 0 of 2 | 0 of 2 |
| qwen2.5 7B, 9 problems the pattern fits | 6 of 18 | 11 of 18 | 10 of 27 |
| qwen2.5 7B, the problem with a wrong tag | 0 of 2 | **2 of 2** | 0 of 3 |

No answer held code.

- **The old wording was not safe for every model.** `maximum-number-that-makes-result-of-bitwise-and-zero` is about bits, but the bank tags it Greedy. The
  strong model ignored that. The 7B told the learner "this is a greedy problem", which it never did without the guide.
- **With the new wording a strong model gains**: it uses the Roadmap's name for the pattern five times as often, and only where it fits.
- **A small model gains nothing measurable** (10 of 27 against 6 of 18), but it is no longer misled.
- The guide can give away more than a first hint should: on `add-digits` the strong model pointed at division by 9 in one of two answers, with either wording.

Decision: keep the guide, with the new wording. It costs about 200 tokens in the system prompt. What is shown is that answers use the Roadmap's words
more often; whether learners do better was not measured. The code names no model, and only these two were tried.

## Rubric library for concepts and resume graders: not built

The strong model gives both cases (wrong concepts, vague resume) the right score on every run. The 7B gave the vague resume 4.0 in two of nine runs and 1.0 in
the others: that is noise of a small model, and nothing here shows that a rubric would remove it. Build it when a model that passes the shared checks in
[grading.md](grading.md) grades one of these wrongly.
