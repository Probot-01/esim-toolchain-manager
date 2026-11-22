# The optional kicad-gui check on real machines (D23)

`eval/kicad_gui_real.sh` (raw output: `raw/kicad-gui-real.log`). One fresh
`esimtm/full-24.04:d86c189` container per case: apply the fault, run
`esimtm --json verify --gui` without Xvfb, install `xvfb`, `xauth` and
`x11-utils`, then run `esimtm --json status --deep --gui`.

| Case | Oracle (6 flows) | without Xvfb | kicad-gui | its message | user's `~/.config/kicad` |
|---|---|---|---|---|---|
| H0 healthy | all pass | skipped | **pass** (3.2 s) | eeschema 9.0.9 opened a schematic under Xvfb; 17 eSim symbol libraries resolve | unchanged |
| F7 KiCad 10 over 9 | all pass | skipped | **FAIL** (20.3 s) | KiCad 10.0.8 has no symbol library table (`~/.config/kicad/10.0`); eSim set one up for another KiCad series, so eeschema starts its first-run setup without eSim's libraries; no editor window for the schematic within 20 s (windows: KiCad Setup, eeschema, untitled [Unsaved] — Schematic Editor) | unchanged |
| F14 `${KICAD6_SYMBOL_DIR}` row | all pass | skipped | **FAIL** (3.2 s) | eSim symbol libraries KiCad cannot find: eSim_Analog: /usr/share/kicad/symbols/eSim_Analog.kicad_sym | unchanged |

F7 and F14 break none of the six flows the oracle runs, which is why they
were dropped from the fault set and count as "no fault" in the detection
scores. They do break the schematic editor, which is what this check looks
at; that is why it is opt-in and not part of `status --deep`.

What KiCad itself showed (`kicad_gui_screens/run.sh`, which opens the
symbol chooser with a key press and saves a screenshot):

- F14: "Library file '/usr/share/kicad/symbols/eSim_Analog.kicad_sym' not
  found" (`docs/demo/kicad-gui-F14-symbol-chooser.png`). This is the
  evidence that KiCad 9 resolves `${KICAD6_SYMBOL_DIR}` to the packaged
  symbol directory, the rule `verify.resolve_uri` follows.
- F7: KiCad 10's "Welcome to KiCad 10.0 ... configuration files are missing"
  setup, over an untitled editor (`docs/demo/kicad-gui-F7-kicad10-first-run.png`).
- H0: KiCad 9 also reports load errors on a healthy eSim install, for some
  of eSim's legacy `.lib` libraries (eSim_PSpice "not a valid symbol
  library", eval and marker "invalid pin offset";
  `docs/demo/kicad-gui-H0-symbol-chooser.png`). The check resolves files and
  does not parse libraries, so it does not report these; they are eSim 2.6's
  own, present on every install.

Found on the way: every `kicad-cli` run rewrites `kicad_common.json` in the
user's KiCad settings (its `working_dir`), so the first `status --deep`
created `~/.config/kicad/9.0/kicad_common.json`. Both KiCad checks now run
kicad-cli with a throwaway `KICAD_CONFIG_HOME`; the last column above is the
SHA-256 of every file there before and after the `--gui` run.
