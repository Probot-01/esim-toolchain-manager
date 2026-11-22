"""Baselines for the evaluation (Phase 10, T10.2). Eval-only code: never shipped in esimtm.

  b0  naive: `which` + `--version` + the manifest's min_version
  b1  the 2025 intern tool's detection rules, re-implemented (an approximation; see b1.py)
  b2  eSim's own doctor, `esim --doctor` (src/maker/ToolchainCheck.py)

Each baseline's ``detect()`` returns {tool: reason} for the tools it flags,
using the tool names of manifests/esim-2.6.toml, so all checkers are scored
the same way (eval/score.py).
"""
