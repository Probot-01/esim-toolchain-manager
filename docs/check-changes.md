# Changes to the use-emulating checks after `checks-frozen`

The git tag `checks-frozen` marks the check code (`src/esimtm/verify/`,
including `verify/data/`, and the probes and classifier it feeds) that Gate 7 measured (`eval/gate7/results.md`).
Every later change to that code is listed here, newest first, with the
reason and whether Gate 7 was rerun. A change that makes a fault's check
pass or fail differently must rerun Gate 7.

| Date | Commit | Change | Why | Gate 7 rerun |
|---|---|---|---|---|
| 2026-11-22 | b246e7d (phase-9-updates), merged in `final` | `classifier.beyond_tested(tool, version)` extracted from `_version_verdicts`; the TOO_NEW test now calls it, and `esimtm update` uses it as its ceiling | refactor, no behaviour change: the same two comparisons (at or past `too_new_from`, else above `tested_max`), moved into a function so `update` cannot drift from TOO_NEW | yes, on `final`: unchanged, see `eval/gate7/results.md` |
