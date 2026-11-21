# esimtm: design document (draft v1)

esimtm is an eSim-aware toolchain manager for eSim's external tools on
Ubuntu, written for FOSSEE eSim Task 5. This draft describes the code as it
stands at the end of Phase 4 (branch `phase-4-cli`). Anything not yet
implemented is marked **planned**.

## 1. Problem and goals

eSim depends on tools it does not ship in one package: KiCad, its own
ngspice build, GHDL, Verilator, Icarus Verilog, make, gcc and a PyQt6
environment. A broken toolchain usually shows up late and indirectly, for
example as a VHDL co-simulation that fails at a link step. Task 5 asks for a
tool that manages these dependencies.

| Task 5 capability | Status in this draft |
|---|---|
| Check dependencies and versions | **Done.** `esimtm status` and `esimtm doctor` classify every tool against a version manifest, using eSim's own lookup rules. |
| A UI with a log | **Done** as a CLI. Text and `--json` output; every command is recorded in a JSON Lines action log (`esimtm log`). |
| Install | **Planned** (Phases 5 and 6): a planner that orders actions by dependency, plus apt and "delegate to eSim's installer" executors. |
| Update | **Planned**: the same planner, driven by OUTDATED states. |
| Configure paths | **Partly done.** esimtm reads `~/.esim/config.ini` and `~/.nghdl/config.ini` exactly as eSim does and reports wrong paths. Writing fixes is **planned**. |

The task asks for at least install and version check. Version checking is
met now; install is the next milestone (Gate 6 in the plan).

Goals beyond the task wording:
1. Agree with eSim. A tool is judged by the path eSim would actually use,
   not by whatever is first on PATH.
2. Do better than eSim's own doctor (`esim --doctor`) on real faults, and
   show the evidence.
3. Run on a fresh Ubuntu. Python stdlib only, so there is nothing to
   `pip install` (Ubuntu 24.04+ blocks system pip, PEP 668).

## 2. Why eSim's toolchain is hard to check

- **ngspice must be eSim's own build.** eSim builds `nghdl-simulator`
  (ngspice 45.2 with XSPICE and an NGHDL delta) and ships the `ghdl.cm` and
  `ivlng` code models with it. Ubuntu's `ngspice` package has no `ghdl.cm`
  on any release, and no `ivlng` on 24.04. The build reports itself as plain
  `ngspice-45`, and 26.04's apt ngspice is also 45.x, so the version string
  cannot tell them apart. esimtm decides by provenance (where the binary
  lives and which code models sit next to it).
- **Icarus Verilog must be built from source with `--enable-libvvp`.**
  d_cosim loads `libvvp` at run time. apt's iverilog does not ship it. On a
  working install iverilog is not on PATH at all; eSim finds it through
  `[COSIM]` in `~/.nghdl/config.ini`.
- **The GHDL backend matters more than its version.** NGHDL links with
  `ghdl -e -Wl,...`, which the mcode backend rejects. The backend is printed
  on line 3 of `ghdl --version`. On 24.04, `ghdl-llvm` answers `--version`
  but cannot compile (`libLLVM-18.so.18.1` is missing). eSim's installer
  falls back to `ghdl-gcc` for this reason.
- **Verilator must be 5.x.** NgVeri's flags need it; 22.04's Verilator 4 is
  why eSim refuses 22.04.
- **KiCad 8 or 9**, depending on the Ubuntu release (eSim's
  `KICAD_MIN_MAJOR`). KiCad 10 still exports netlists in our tests, so it is
  only a warning (TOO_NEW).
- **eSim runs from the tree its launcher points at**, not from `eSim_HOME`
  in `~/.esim/config.ini` (`src/maker/Appconfig.py:9-17`).

## 3. Architecture

```mermaid
flowchart TD
    CLI["cli.py<br/>status / doctor / log, --json"] --> SNAP[take_snapshot]
    SNAP --> LOC["esim_locator.py<br/>where is eSim?"]
    SNAP --> PRB["probes.py<br/>observe each tool"]
    SNAP --> DOC["doctor_adapter.py<br/>eSim's own ToolchainCheck"]
    SNAP --> CLS["classifier.py<br/>one state per tool"]
    CLI --> LOG["log.py<br/>actions.jsonl"]
    CLI --> PLAT["platform.py<br/>OS, WSL, root, dpkg lock"]
    PRB --> RUN["runner.py<br/>the only place commands run"]
    PRB --> FS["hostfs.py<br/>read-only filesystem"]
    LOC --> RUN
    LOC --> FS
    CLS --> VER["versions.py<br/>parse and compare"]
    CLS --> MAN["manifest.py<br/>manifests/esim-2.6.toml"]
    PRB --> MAN
```

Every external command goes through `runner.py`, and a test fails if
`subprocess` appears anywhere else. Every file question goes through
`hostfs.py`. So the whole pipeline runs unchanged against a recorded
machine (`FakeRunner` + `FakeFS`) or the real one.

### Modules

| Module | Status | Responsibility |
|---|---|---|
| `runner.py` | done | Run an argv (never a shell) with `LC_ALL=C` and a timeout; fold start failures into rc 127/126/124. `FakeRunner` replays fixtures and fails loudly on an unknown command. |
| `hostfs.py` | done | Read-only filesystem: `HostFS` (real) and `FakeFS` (in memory, with symlinks). Cheap ELF integrity check for code models. |
| `platform.py` | done | os-release, WSL, root and `SUDO_USER`, dpkg lock, architecture; support level per release (install, detect-only, unsupported). |
| `manifest.py` | done | Load and validate the TOML manifest; fail at load time naming the tool and key; compute the install order (Kahn's algorithm). |
| `versions.py` | done | `parse_version` (manifest regex over the whole output), `compare` (tool versions), `debian_compare` (dpkg's algorithm). |
| `esim_locator.py` | done | Find native, Flatpak, snap or AppImage eSim; launcher tree vs config tree; stale or mismatched config. |
| `probes.py` | done | Resolve each binary in eSim's order, list PATH hits with dpkg owners, run version commands, gather tool facts. |
| `doctor_adapter.py` | done | Import and run eSim's `ToolchainCheck` from the found tree, isolated; read saved doctor reports. |
| `classifier.py` | done | Combine manifest and observations into one state per tool, with reason and evidence. |
| `log.py` | done | JSON Lines action log, rotation at 1 MB. |
| `cli.py` | done | `status`, `doctor`, `log`, `--json`, `--manifest`; exit codes. |
| `planner.py` | **planned** (Phase 5) | Actions for every tool that is not OK, dependency-ordered, `--dry-run`. |
| executors (apt, delegate) | **planned** (Phase 6) | apt installs; running eSim's own `install-nghdl.sh` for ngspice and Icarus. |
| smoke tests (`status --deep`) | **planned** (Phase 7) | Use the tools the way eSim does (an ngspice batch run, a GHDL elaboration...). |

## 4. Data flow for `esimtm status`

1. `cli.main` parses arguments and loads the manifest. An invalid manifest
   exits with code 2 and names the tool and key.
2. `esim_locator.locate` reads `/usr/bin/esim` and `~/.esim/config.ini`,
   checks each tree for `src/frontEnd/Application.py`, and reads `VERSION`.
   It also asks `flatpak info org.fossee.eSim`.
3. `probes.probe_all` visits the tools in install order. For each one it:
   - resolves the binary in eSim's order, e.g. for ngspice `$ESIM_NGSPICE`,
     then `<NGHDL_HOME>/install_dir/bin/ngspice`, then PATH (CosimConfig.py:88-99);
   - lists every PATH hit with `realpath` and `dpkg -S` owner;
   - runs the manifest's version command and keeps the whole output;
   - gathers facts: the GHDL backend and a compile smoke, ngspice provenance
     and code models, libvvp, and the venv's PyQt6 imports.
4. `classifier.classify` turns each observation into a state, through the
   manifest's limits and `versions`.
5. `cli` renders a table (or JSON) and writes one log record. It exits 0 if
   every tool is OK or TOO_NEW, else 1.

`esimtm doctor` additionally runs eSim's `ToolchainCheck.run_checks()`
through the adapter, records its verdict next to each tool, marks
disagreements, and prints a next step per problem.

## 5. The manifest

`manifests/esim-2.6.toml` describes what eSim 2.6 needs, tool by tool. Each
value carries a comment citing the eSim source line or fixture it comes
from. Per tool:

| Key | Meaning |
|---|---|
| `binaries`, `version_cmd`, `version_regex` | what to run, and the regex whose group 1 is the version |
| `min_version` | string, or a table per Ubuntu release (KiCad); `"none"` for no minimum |
| `tested_max`, `too_new_from` | the newest tested; at or past `too_new_from` is TOO_NEW (`45.x` = the whole 45 series) |
| `check` | `version` (default), `presence` (make, gcc) or `venv-imports` (PyQt6) |
| `install_backend` | `apt`, `delegate` (eSim's installer) or `manual` |
| `depends_on`, `backend_depends` | install-order edges, checked for unknown names and cycles |
| `limit_sources` | for each limit, `esim` (eSim states it) or `esimtm-choice` (we chose it, decision D11) |
| tool-specific keys | e.g. `backend_regex` and `allowed_backends` (ghdl), `provenance_code_models` (ngspice), `requirement = "libvvp"` (iverilog) |

The loader rejects a bad manifest at load time (15 broken examples in
`tests/data/manifests/`, one per rule).

## 6. State model

Each tool gets exactly one state, most serious first:

| State | Meaning | Example |
|---|---|---|
| BROKEN | present, but does not work | ghdl-llvm cannot load libLLVM; a truncated `ivlng.so`; the venv cannot import QtSvg |
| WRONG_VARIANT | present, but the wrong kind | mcode GHDL; apt ngspice instead of eSim's build; iverilog without libvvp |
| SHADOWED | the right tool is installed, but another copy runs first | an unowned `/usr/local/bin/verilator` ahead of the apt one |
| MISSING | not found where eSim looks | |
| UNKNOWN_VERSION | runs, but its version cannot be read | |
| OUTDATED | below `min_version` | Verilator 4 |
| TOO_NEW | past `tested_max` (a warning) | KiCad 10 |
| OK | | |

When several states apply, the most serious wins and the others are kept in
`also`. So F6 (Verilator 4 shadowing 5) reports SHADOWED, with OUTDATED in
`also` (decision D13). Every state carries a reason and evidence: path,
real path, version and dpkg package.

## 7. Reusing eSim's own doctor, and where it falls short

eSim 2.6 ships a doctor, `src/maker/ToolchainCheck.py`. esimtm does not
replace it. It runs it (`doctor_adapter.py`) and shows its verdict next to
ours. It does not copy it, because Phase 1 measured where it is wrong.

**Ground truth (Phase 1).** An oracle (`eval/oracle.sh`) runs eSim's real
flows headless: simulation, NGHDL VHDL co-simulation, d_cosim, NgVeri, the
KiCad netlist export and the GUI start. It ran on 17 cases (2 healthy, 15
faults), 3 times each, every case in a fresh `esimtm/full-24.04` container,
with no flaky results (`eval/oracle_truth.md`). 12 faults break at least one
flow.

**eSim's doctor on those 12** (`docs/doctor-gaps.md`): it caught 5, gave a
misleading cause for 1, and missed 6. It raised no false alarms on the 5
harmless cases.

| Gap | What the doctor does | Fault | esimtm |
|---|---|---|---|
| G1 | reads only line 1 of `ghdl --version`, so it never sees mcode | F2, F3 | WRONG_VARIANT |
| G2 | does not notice a `/usr/local` GHDL shadowing the apt one | F2 | SHADOWED (in `also`) |
| G3 | never asks GHDL to compile | F4 | BROKEN (compile smoke) |
| G4 | prints versions but never compares them | F6, F8 | OUTDATED (Verilator 4, ngspice 42) |
| G5 | checks a code model's name, not its content | F11 | BROKEN (ELF check) |
| G6 | blames a lost `NGHDL_HOME` on a missing build and says reinstall | F8 | names the config line; no rebuild |
| G7 | has no GUI toolkit check | F13 | BROKEN (venv imports) |

**Gate 3** ran the real esimtm in fresh containers: 4 images (empty-24.04,
empty-26.04, analog-24.04, full-24.04) and 7 faults (F2, F3, F4, F6, F8,
F11, F13). All 88 tool states matched a table written before the run
(`eval/gate3/results.md`). On the 7 faults the doctor said OK for 6 of
them; esimtm flagged the right tool in all 7.

## 8. Testing strategy

- **Recorded machines.** `tools/capture_fixtures.py` records command output
  from the reference images. That includes the exact commands the probes
  run, by absolute path. `tests/corpus.py` rebuilds a FakeFS and FakeRunner
  from a directory of captures. Unit tests then run the real pipeline
  against real tool output, offline and in seconds.
- **Specification tests.** `tests/test_versions.py` (88 cases);
  `debian_compare` must agree with real `dpkg --compare-versions` on 5,000
  seeded random pairs (`eval/dpkg_differential.py`, generated inside Ubuntu
  24.04).
- **Truth tables.** One machine per classifier state, and one test per
  doctor gap (G1-G7), compared with the saved real doctor reports.
- **Golden output.** CLI text and JSON for 5 recorded machines
  (`tests/golden/`).
- **Docker gates.** Tests marked `docker` run the real code in fresh
  containers: the doctor adapter in full-24.04, Gate 3 (`make gate3`), and
  the CLI demo (`make demo`, outputs in `docs/demo/`).
- **Coverage.** 99% branch coverage of `src/esimtm` (`make cov`).

Images: `docker/*.Dockerfile`, pinned to eSim commit
`d86c1891b4e1aced7ce84b910d6fba17025bd87c` (2.6).

## 9. Limitations

- Nothing is installed or changed yet. install, update and path fixes are
  planned.
- Smoke tests are limited to a GHDL compile. ngspice, d_cosim and NgVeri are
  judged statically, so a subtly corrupt binary that still answers
  `--version` would be missed (Phase 7).
- The truncation check catches a cut-short code model, not a corrupted one
  of full length.
- One eval fault is emulated: F6's Verilator 4 is a shim that prints a real
  4.038 banner. F2 uses Ubuntu's mcode binary, not an old source build.
- Only Ubuntu 24.04 and 26.04 are install targets. 23.04 and 25.04 are
  detect-only, and anything else is read-only.
- Inside Docker on a WSL2 host, the WSL kernel is visible, so containers
  report "WSL".

## 10. Next phases

5. Planner: `esimtm plan [--profile analog|digital|full]` with `--dry-run`.
6. Executors and `esimtm install`; Gate 6 is a one-command install of the
   analog profile in a fresh container, idempotent on rerun.
7. Use-emulating smoke tests behind `status --deep`.
8-11. Further evaluation on the fault matrix, documentation, the optional
   video, submission.

Decisions are recorded in `docs/decisions.md` (D1-D14).
