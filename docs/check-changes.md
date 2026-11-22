# Changes to the use-emulating checks after `checks-frozen`

The git tag `checks-frozen` marks the check code (`src/esimtm/verify/`,
including `verify/data/`, and the probes and classifier it feeds) that Gate 7 measured (`eval/gate7/results.md`).
Every later change to that code is listed here, newest first, with the
reason and whether Gate 7 was rerun. A change that makes a fault's check
pass or fail differently must rerun Gate 7.

| Date | Commit | Change | Why | Gate 7 rerun |
|---|---|---|---|---|
| 2026-11-22 | 6e7fdea (`final`) | None to `verify/`, the probes or the classifier: tool states are unchanged. `status` and `doctor` now also read `~/.nghdl/config.ini` findings (`esimtm.config`, not frozen code): they block the nghdl and ngveri flows, set exit code 1, and are recorded for the evaluation as the flag `nghdl-config` (`eval/eval_case.py`) | the H4 mutation set showed `status` ignoring config problems that break eSim's NGHDL and NgVeri flows (`eval/results/mutations-before-fix.md`) | yes, on `final` after the change: see `eval/gate7/results.md` |
| 2026-11-22 | b246e7d (phase-9-updates), merged in `final` | `classifier.beyond_tested(tool, version)` extracted from `_version_verdicts`; the TOO_NEW test now calls it, and `esimtm update` uses it as its ceiling | refactor, no behaviour change: the same two comparisons (at or past `too_new_from`, else above `tested_max`), moved into a function so `update` cannot drift from TOO_NEW | yes, on `final`: unchanged, see `eval/gate7/results.md` |
