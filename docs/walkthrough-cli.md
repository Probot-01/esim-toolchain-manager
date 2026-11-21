# Walkthrough: what happens when you run `esimtm status`

This traces one real run, `esimtm status` in the F3 container (eval fault
F3: `ghdl-mcode` installed, so `/usr/bin/ghdl` picks the mcode backend),
through the code. The output is in `docs/demo/F3.status.txt`.

## The path through the modules

```
cli.main(["status"])
 ├─ build_parser().parse_args          argparse; a bad argument exits 2
 ├─ Host.real()                        HostFS, Runner, os.environ, platform.detect(), isatty
 ├─ load_manifest()                    manifests/esim-2.6.toml, validated (manifest.py)
 ├─ take_snapshot(manifest, host)
 │   ├─ esim_locator.locate            /usr/bin/esim -> /home/esim/eSim, VERSION 2.6
 │   ├─ probes.probe_all               one Observation per tool, in install order
 │   └─ classifier.classify            one ToolState per tool
 ├─ render_status(...)                 the table, or snapshot_json(...) with --json
 ├─ _log_run(...)                      one line in ~/.esim-tm/actions.jsonl
 └─ return snap.exit_code              0 all OK, 1 problems
```

## Tracing the ghdl row

1. **Where is ghdl?** `probes.probe_ghdl` calls `_path_first(ctx, "ghdl")`.
   It walks `$PATH` like `which -a` and finds `/usr/bin/ghdl` and
   `/bin/ghdl`. `/bin` is a symlink to `/usr/bin`, so both have the real
   path `/usr/bin/ghdl`. `ctx.owner` runs `dpkg -S /usr/bin/ghdl`, which
   answers `ghdl-common`.
2. **What does it say?** The runner runs `/usr/bin/ghdl --version`, and the
   whole output is kept:
   ```
   GHDL 4.1.0 (Ubuntu 4.1.0+dfsg-0ubuntu2.1) [Dunoon edition]
    Compiled with GNAT Version: 13.3.0
    static elaboration, mcode JIT code generator
   ```
   The manifest's `backend_regex` is searched over all lines. It matches
   `mcode` on line 3, so `facts["backend"] = "mcode"`. eSim's doctor reads
   only line 1 and never sees this (gap G1).
3. **Can it compile?** `ghdl_smoke` writes a one-line entity to a temporary
   directory and runs `ghdl -a t.vhdl`, then `ghdl -e t`. mcode passes this;
   it only fails later, at `ghdl -e -Wl,...`.
4. **Which state?** `classifier.classify_tool`:
   - `parse_version` with `^GHDL (\d+\.\d+\.\d+)` gives `4.1.0`;
   - `_ghdl` sees backend `mcode`, not in `allowed_backends = ["llvm", "gcc"]`,
     so it gives WRONG_VARIANT with the reason "uses the mcode backend; NGHDL
     needs llvm or gcc";
   - the smoke passed, so it adds no BROKEN;
   - the version check: 4.1.0 ≥ min 4.1, and ≤ tested_max 5.0.1;
   - WRONG_VARIANT is the most serious state found, so it wins.
5. **Output.** `render_tools` has to fit the reason. With the long
   `~/nghdl-simulator/...` paths in a 100-column terminal, the REASON column
   would get under 40 columns, so each reason goes on the line under its row
   instead. Under 80 columns it becomes one block per tool.
6. **Exit code.** One tool is not healthy, so it exits 1. The log line
   records `"ghdl": "WRONG_VARIANT"` and `"exit_code": 1`.

`esimtm doctor` does all of that, then runs eSim's `ToolchainCheck` through
`doctor_adapter.run_doctor`. That says GHDL `[OK]`, so the AGREE column shows
`NO` for ghdl, and the next step is to install ghdl-llvm or ghdl-gcc and
purge ghdl-mcode.

## Five likely questions

1. **Why not just run `which ghdl` and `ghdl --version`?**
   Because that is not what eSim runs. For ngspice, eSim uses
   `$ESIM_NGSPICE`, then the NGHDL build named in `~/.nghdl/config.ini`, and
   only then PATH. For Icarus it uses `[COSIM]` paths, which are not on PATH
   at all. The probes copy eSim's resolution order from
   `src/maker/CosimConfig.py`, so the answer is about the binary eSim will
   really use.

2. **How do the tests run without installing all these tools?**
   Every command goes through `runner.py` and every file check through
   `hostfs.py`. The tests swap in `FakeRunner` and `FakeFS`, rebuilt from
   output captured in the real Docker images (`tests/corpus.py`). The CLI
   code is the same in tests and in real use; only the `Host` differs. The
   Docker tests (`make gate3`, `make demo`) then check the same code on the
   real machines.

3. **What if eSim's own doctor crashes or is missing?**
   `doctor_adapter.run_doctor` catches everything and returns
   `ADAPTER_UNAVAILABLE` with the reason. `doctor` prints "not available"
   and the rest of the output is unchanged. The doctor's verdict never
   changes esimtm's state; it is only shown next to it.

4. **Why is the JSON separate from the text, with a `schema_version`?**
   The text is for people and may change. The JSON is for scripts: a later
   GUI, CI, or the planner. `docs/json-schema.md` fixes its keys, and
   `schema_version` only goes up when a key is removed or changes meaning.
   Golden JSON files in `tests/golden/` catch accidental changes.

5. **What exactly goes into the log, and why not the environment?**
   The log keeps time, argv, a platform summary, the eSim location, each
   tool's state and the exit code: enough to see what changed between two
   runs. The environment can hold tokens and passwords, so it is never
   written. The file rotates at 1 MB and keeps 3 files, so it cannot grow
   without bound.
