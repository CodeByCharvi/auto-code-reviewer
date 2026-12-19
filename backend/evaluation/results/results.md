# Measured precision on real repositories

**Method.** Scanned 9 public GitHub repos (6 popular Python libraries, 3 intentionally vulnerable apps; see `backend/repos.txt`),
took a random sample of 15 findings per repo (130 total, fixed seed), and labeled each one.
A finding counts as real (`y`) if it is a bug or security weakness in non-test code that a reviewer would act on;
style nits, test-only code, idioms like FastAPI `Depends()` in defaults, and `assert` used for type narrowing are false alarms (`n`).

**Caveats.** Precision only (false alarms), not recall. One labeler, with AI assistance, so labels are debatable.
The second table re-scores the same labeled sample after tightening the filter, so it is optimistic: the filter was designed after seeing these labels.
Median scan time over the 9 repos: 1.5s, max 9.9s.

## Before tuning
Overall precision: 18/130 = 14% (95% interval 9% to 21%), 9 repos

| tool | labeled | real | precision | 95% interval |
|---|---|---|---|---|
| bandit | 59 | 7 | 12% | 6% to 23% |
| ruff | 68 | 11 | 16% | 9% to 27% |
| secrets | 3 | 0 | 0% | 0% to 56% |

| severity | labeled | real | precision | 95% interval |
|---|---|---|---|---|
| high | 14 | 8 | 57% | 33% to 79% |
| low | 92 | 4 | 4% | 2% to 11% |
| medium | 24 | 6 | 25% | 12% to 45% |

Precision only: it counts false alarms, not missed issues.

Scan time over 9 repos: median 1.5s, max 9.9s

## After removing noisy rules (same sample)
Overall precision: 17/22 = 77% (95% interval 57% to 90%), 5 repos

| tool | labeled | real | precision | 95% interval |
|---|---|---|---|---|
| bandit | 9 | 6 | 67% | 35% to 88% |
| ruff | 13 | 11 | 85% | 58% to 96% |

| severity | labeled | real | precision | 95% interval |
|---|---|---|---|---|
| high | 8 | 8 | 100% | 68% to 100% |
| low | 7 | 3 | 43% | 16% to 75% |
| medium | 7 | 6 | 86% | 49% to 97% |

Precision only: it counts false alarms, not missed issues.

## What changed
Dropped style and idiom rules (E501, E402, E731, F403, F405, B008), `assert` and best-effort patterns (B101, B110, B603, B607),
import notices, and credential-style findings inside test files. Next step: re-run `evaluation.collect` with a new seed on new repos to test it fairly.
