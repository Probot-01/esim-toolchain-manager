# Decision log

ADR-style record of project decisions. Each entry: status, date, decision.
New decisions get the next number; superseded ones stay, marked as such.

## D1 — Target eSim 2.6

- Status: accepted, 2026-11-21
- Target eSim 2.6. eSim 2.5 installs are detected and reported as older.

## D2 — Python >= 3.11, stdlib-only core

- Status: accepted, 2026-11-21
- Require Python 3.11 or newer. The core has no runtime dependencies; dev tools
  (pytest, pytest-cov, ruff) are optional extras.

## D3 — WSL2 + Docker Desktop for development

- Status: accepted, 2026-11-21
- Develop on WSL2 with Docker Desktop for clean-distro testing. A VirtualBox VM
  is the fallback if Docker cannot cover a case.

## D4 — Division of work

- Status: superseded by D14, 2026-11-21
- Saad writes `versions`, `planner` and the CLI. The other modules are drafted
  separately, and Saad walks through each one at checkpoints.

## D5 — Supported platforms

- Status: accepted, 2026-11-21
- Install support on Ubuntu 24.04 and 26.04. Flatpak installs are detected
  read-only.
- Outcome (final audit, 2026-11-22): Windows is not detected; esimtm says it
  is not supported and exits 4 (D9). Install is also refused on non-x86_64
  machines, which the reference images do not cover.

## D6 — License

- Status: accepted, 2026-11-21
- GPL-3.0-or-later, matching eSim.

## D7 — Tool name

- Status: accepted, 2026-11-21
- The tool is called `esimtm`.

## D8 — Interface

- Status: accepted, 2026-11-21
- No GUI. A CLI with `--json` output for machine use.

## D9 — Windows detection

- Status: accepted, 2026-11-21
- Read-only Windows detection only if time allows.
- Outcome: not built as read-only detection; superseded by D21 (full Windows
  support on the `windows-support` branch).

## D10 — Upstream contribution

- Status: accepted, 2026-11-21
- No pull request to upstream eSim before the screening submission.

## D11 — Manifest defaults

- Status: accepted, 2026-11-21 (Saad accepted the proposed defaults)
- Resolves every open question in `manifests/esim-2.6.toml`:
  1. Identify eSim's ngspice by provenance (under `NGHDL_HOME/install_dir`,
     with ghdl.cm + ivlng in its code-model dir), never by version string.
  2. ngspice: min 44 (eSim's figure), tested max 45.x, 46+ is TOO_NEW (warning).
  3. apt ngspice was measured: 24.04 (42) ships neither ivlng nor ghdl.cm;
     26.04 (45.2) ships ivlng but not ghdl.cm. Both put code models in
     `/usr/lib/x86_64-linux-gnu/ngspice` (fixtures `empty-2{4,6}.04+apt-ngspice/`).
  4. KiCad version: `kicad-cli version` first, dpkg-query as fallback.
  5. KiCad 10+: TOO_NEW warning only (eval F7 passes every oracle flow).
  6. Verilator: min 5 (eSim), tested max 5.032.
  7. GHDL: min 4.1, tested max 5.0.1; the gcc backend depends on gcc.
  8. Icarus: the requirement is the libvvp capability next to the iverilog
     that `[COSIM]` resolves; no minimum version; tested max 14.0.
  9. make, gcc: presence only.
  10. Python: no version check; eSim's venv must import PyQt6.QtWidgets,
      QtSvg and Qsci.
  11. Ubuntu 23.04 and 25.04 are detect-only (D5), so no package data is kept
      for them.
  12. Each tool's `limit_sources` says whether each limit comes from eSim
      (`esim`) or from us (`esimtm-choice`).

## D12 — Commit attribution

- Status: accepted, 2026-11-21
- Commit messages carry no co-author or session trailers. Commits use Saad's
  own git identity.

## D13 — Observation layer: states and their order

- Status: accepted, 2026-11-21 (proposed in Phase 3, confirmed at its checkpoint).
- One state per tool, most serious first: BROKEN > WRONG_VARIANT > SHADOWED >
  MISSING > UNKNOWN_VERSION > OUTDATED > TOO_NEW > OK. The winner is reported;
  the others are kept in `also`. TOO_NEW is a warning (D11).
- Consequence of the order: a Verilator 4 that shadows the apt Verilator 5
  (eval F6) is SHADOWED, with OUTDATED in `also`; a lone Verilator 4 is
  OUTDATED. An mcode GHDL shadowing the apt one (F2) is WRONG_VARIANT with
  SHADOWED in `also`.
- SHADOWED means: the binary eSim would run came from PATH, is not owned by
  any package, and a later PATH hit is. For ngspice it also means
  `/usr/bin/ngspice` is not eSim's build while eSim itself uses its build.
- eSim's doctor is a second opinion only. Its findings are recorded next to
  each state (`doctor_ok`) and never change it.
- A truncated code model is detected cheaply: the ELF section table must fit
  in the file (`hostfs.elf_intact`). Anything subtler is left to the Phase 5
  smoke tests.
- Versions are read and compared only through `classifier.parse_version` and
  `classifier.compare_versions`, which call `esimtm.versions` (D14).

## D14 — Division of work (replaces D4)

- Status: accepted, 2026-11-21
- Modules are implemented first and walked through by the author at each
  checkpoint. This now covers `versions`, the planner and the CLI too.
- `versions` is the first under this rule. Its developer guide is
  `dev-notes/guides/versions.md`.

## D15 — Install profiles

- Status: accepted, 2026-11-21
- eSim’s installer has no profiles: install-eSim.sh runs every step for every
  user. esimtm groups the tools by the eSim flows that need them, using the
  flow tags of eSim’s own doctor (ToolchainCheck.py:41-49):
  - **analog**: kicad, ngspice-nghdl (draw a schematic, export the netlist,
    simulate).
  - **digital**: analog plus ghdl, verilator, iverilog, make, gcc (NGHDL,
    NgVeri, the Verifier and d_cosim).
  - **full**: digital plus python-pyqt6 (eSim’s venv with PyQt6, for the GUI).
- A profile names the tools that must end up OK. A tool’s dependencies are
  added to a plan only when that tool needs an action.
- Consequence: eSim ships its ngspice only through nghdl/install-nghdl.sh,
  and that script also installs Verilator, GHDL and Icarus. So `install
  --profile analog` on an empty machine brings in the digital tools too. On
  a machine where ngspice is fine, analog ignores them (eval F3 breaks only
  the nghdl flow, not simulation).
- The lists live in `manifests/esim-2.6.toml` under `[profiles]`, with the
  citations.

## D16 — What `config apply` may change

- Status: proposed, 2026-11-22 (Phase 8)
- `config apply` writes only `~/.nghdl/config.ini`, and only what eSim's
  installer would have written for parts that are on disk: `NGHDL_HOME`
  when it is missing or names no build, `DIGITAL_MODEL` and `RELEASE` when
  missing, and `[COSIM]` pointed at eSim's own Icarus build when eSim's
  iverilog has no libvvp or a `[COSIM]` path is gone. A value the user set
  that still works is never replaced.
- `~/.esim/config.ini` is only checked: eSim runs from the launcher's tree,
  so a stale `eSim_HOME` breaks no flow (eval F9). It changes only with an
  explicit `--set eSim.eSim_HOME=TREE`.
- Every write is preceded by a snapshot of both files and followed by a new
  probe; a tool that was healthy and is not any more makes esimtm restore
  the snapshot (exit 3).
- Files esimtm may not write are reported with the `chown` that fixes them;
  esimtm never uses sudo for config files, and refuses to run as root
  without `--allow-root`.
- Walkthrough: `dev-notes/guides/config.md`.

## D17 — Update ceiling

- Status: proposed, 2026-11-22 (Phase 9). D16 is the config decision.
- `update` installs a version only if `classifier.beyond_tested` says it is
  within the manifest's tested maximum, the same test as the TOO_NEW state.
  The ceiling is applied per version: when apt's candidate is past it but a
  newer tested version exists, that one is pinned (`pkg=version`).
- Only apt-managed tools are updated. ngspice and Icarus, built by eSim's
  nghdl installer, are reported as not-managed.
- `--only-upgrade` with exact pins; never a downgrade. When a tool is not
  healthy afterwards, the downgrade command is printed, not run.
- `--allow-untested` lifts the ceiling for one run.
- Walkthrough: `dev-notes/guides/updates.md`.

## eSim reference

Pinned upstream checkout used as the reference for paths, versions and
install scripts. It lives outside this repo at `~/refs/eSim` (WSL).

| Field | Value |
|---|---|
| Repository | https://github.com/FOSSEE/eSim |
| Commit | `d86c1891b4e1aced7ce84b910d6fba17025bd87c` |
| Commit date | 2026-10-14T14:18:36+05:30 |
| Commit subject | Add release notes for version 2.6 |
| `VERSION` | `2.6` |
| Pinned on | 2026-11-21 (this was also `master` HEAD on that date) |

To recreate:

```sh
mkdir -p ~/refs && git clone https://github.com/FOSSEE/eSim.git ~/refs/eSim
git -C ~/refs/eSim checkout d86c1891b4e1aced7ce84b910d6fba17025bd87c
```

## D18 — Config problems that block a flow are problems

- Status: accepted, 2026-11-22 (final audit)
- `status` and `doctor` report a `~/.nghdl/config.ini` problem that stops
  eSim's NGHDL or NgVeri (a key they read with no fallback, or a build
  directory that does not exist) as blocking those flows, with exit code 1.
  Before, only `config show` reported it. Which keys count comes from eSim's
  source, cited in `esimtm.config`; a missing LICENSE file does not count,
  because eSim treats it as non-fatal.
- Why: the ConfErr-style mutation set (plan H4, `eval/mutations.py`) showed
  `status` detecting 9 of 27 config faults that break a flow, against 16 for
  eSim's doctor (`eval/results/mutations-before-fix.md`).
- Tool states are unchanged: no change to the frozen checks, probes or
  classifier (`docs/check-changes.md`).

## D19 — A new eSim venv gets eSim's pip pins

- Status: accepted, 2026-11-22 (final audit)
- When install creates `~/.esim/env`, it also pip-installs the manifest's
  `pip_pins` (eSim's `PIP_PINS`, IE:87-93), each on its own; a failure only
  warns, as in eSim's installer.
- Why: without them a full install from nothing left NgVeri unable to import
  hdlparse, while esimtm and eSim's doctor both reported all OK.
- Revised later the same day: an existing venv is checked too. The venv
  probe imports the pip packages eSim imports (`pip_import_checks`:
  hdlparse), and a repair pip-installs the missing pin. This is a change to
  the frozen checks after the held-out run. It is logged in
  `docs/check-changes.md`, Gate 7 was rerun, and the held-out result from
  before the change is kept in `eval/results/before-check-change/`.
- `install` also writes `~/.esim/config.ini` itself (shown in the plan,
  snapshot first), with the same changes as `config apply`.

## D20 — Flow readiness per component

- Status: accepted, 2026-11-22 (final audit)
- A `[flows]` entry is a tool or `tool:component`. The components are
  ngspice's binary, ghdl.cm and ivlng; iverilog's binary and libvvp; and the
  venv's PyQt6 imports and pip packages. A flow is blocked only by a problem
  in a component it uses; a problem that cannot be placed blocks every flow
  that needs the tool. Each mapping cites eSim's source (manifest and
  `esimtm/flows.py`); NgVeri needs no ngspice, because it builds in RELEASE.
- Why: per tool, esimtm called 24 working flows not ready on the
  development set (all from F1, F8, F11 and F12). Per component it calls none,
  and still catches all 51 broken flows. Because the change was made knowing
  those 24 cases, the after count is reported as such.

## D21 — Ubuntu and Windows

- Status: accepted, 2026-11-22 (Saad: "keep ubuntu + windows"; no macOS)
- Windows 10/11 x64 is an install target. esimtm follows eSim's own Windows
  layout (`docs/windows-notes.md`): it checks the bundled tree, stages
  missing pieces from eSim's pinned `deps-manifest.json` with SHA-256
  verification, and manages user-level `ESIM_*` overrides in the registry
  with snapshots. It does not compile eSim's custom ngspice or the libvvp
  Icarus, and it does not install MSYS2: those come from eSim's own
  installer, and the flows they serve are reported as not available without
  them.
- Real Windows installs are tested only on throwaway GitHub Actions
  runners; nothing is installed on the developer's own Windows machine.

## D22 — Unowned shadowing files: suggest by default, quarantine on request

- Status: accepted, 2026-11-23
- Default unchanged (D13): a file no package owns is never deleted. F2's
  `/usr/local/bin/ghdl` and F6's `/usr/local/bin/verilator` stay manual steps.
- With `install --quarantine-unowned`, such a file is *moved* to
  `~/.esim-tm/quarantine/<UTC time>/` with `quarantine.json` (path, mode,
  owner, size, SHA-256, why), and `esimtm quarantine restore` puts it back
  byte-identical. A file is a candidate only if it is the PATH binary eSim
  would run for a managed tool, dpkg owns neither it nor its real path
  (checked again right before the move), and a package-owned copy comes
  later on PATH. A symlink is moved as a link, never followed. Every refusal
  leaves the file where it was.
- Why opt-in: moving a file the user put there is their call; the plan shows
  the move and its restore command before anything happens.
- Verified in real containers: with the flag F2 and F6 are repaired (install
  exit 0, the oracle passes every flow); after restore the fault is back.

## D23 — An optional KiCad GUI check

- Status: accepted, 2026-11-23
- `status --deep --gui` / `verify --gui` add `kicad-gui`: eeschema opens a
  schematic under Xvfb, as eSim opens one (`eeschema <file>`,
  `src/projManagement/Kicad.py:92`), with a throwaway copy of the user's KiCad
  settings, and the `eSim_*` rows of the symbol library table must resolve
  for the KiCad series that runs. Linux only; skipped when `xvfb-run` or
  `xwininfo` is missing.
- Why optional: it needs Xvfb, takes 3-20 s, and it looks at what only the
  schematic editor uses, which none of the evaluation's flows exercise. In
  the default checks it would turn F7 and F14, which break no tested flow,
  into false alarms by the evaluation's rules.
- What it cannot see: the text of KiCad's dialogs. On a healthy eSim install
  KiCad 9 reports some of eSim's legacy `.lib` libraries (eSim_PSpice, eval,
  marker) as unloadable when the
  symbol chooser opens (`docs/demo/kicad-gui-H0-symbol-chooser.png`); the check
  only resolves files and does not parse libraries, so it neither reports nor
  hides that.
