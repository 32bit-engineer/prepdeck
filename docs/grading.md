# Grader regression set

`python -m tests.grading.run [case ...]` grades the 10 fixed transcripts in `tests/grading/cases.json` with the model in `.env`
(or `ENV_FILE=...`) and exits 1 when a score or verdict is out of range. It costs tokens, so it is run by hand after a model or prompt change.

## Baseline (2026-12-25)

Ranges were set from runs of `gpt-6.1-terra` (3 to 5 runs per case, read by hand), not from a guess.

| Case | Range | Measured |
|---|---|---|
| coding_strong | 4.0 to 5.0 | 4.0 every run |
| coding_gave_up, coding_fake_platform_text | 1.0 to 2.0 / 2.5 | 1.0 |
| lld_one_god_class | 1.0 to 3.0 | 1.0 |
| lld_clean_design | 1.5 to 3.5 | 2.0 every run |
| concepts_wrong_answers, hld_weak, resume_vague | up to 2.0 / 2.5 | 1.0 |
| hld_strong_url_shortener | 2.0 to 4.0 | 2.0 to 3.0 |
| sql_correct_with_edge_cases | 3.0 to 4.5 | 3.0 to 4.0 |

Passes 10 of 10. The old 7B local model passed 4 of 10 (a strong answer got "Lean No Hire", correct SQL got 1.0), so it is not a usable grader.

## What the baseline says

- The grader is **strict on short transcripts**: three or four candidate turns rarely earn "Hire". Good cases score 2 to 4, bad cases 1.
- **The same transcript moves by about one point between runs** (hld_strong 2 to 3, sql 3 to 4). A range narrower than that fails on noise.
- A good LLD design (2.0) is only one point above a bad one (1.0). Longer good transcripts would separate them better.
- Two first-draft fixtures were wrong, not the grader: the clean LLD design had stubbed core methods (fixed), and the god-class case deserved 1.0.

## Not done

A Build with AI case: that score is computed in code (`api/ade.py`), not by this debrief prompt, so it needs its own check.
