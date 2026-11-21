# Fixture corpus

Command output captured from the reference images in `docker/` (eSim pinned
at `d86c189`), captured 2026-11-21. One JSON file per command:

```json
{"argv": ["ghdl", "--version"], "rc": 0, "stdout": "...", "stderr": "..."}
```

Regenerate everything with `python3 tools/capture_fixtures.py` (needs the
images; see `docker/README.md`). Commands run as user `esim` with `LC_ALL=C`,
through `bash -c 'exec "$@"'`. A missing binary therefore gives `rc` 127 and
`bash: line 1: exec: NAME: not found` on stderr. `argv` is the command itself,
without that wrapper. File names replace `/home/esim` with `HOME`.

| Image | Files | What it is |
|---|---|---|
| `empty-24.04/` | 41 | fresh 24.04 |
| `empty-26.04/` | 41 | fresh 26.04 |
| `analog-24.04/` | 41 | KiCad 9 (PPA), Verilator, ghdl-llvm, make, gcc. No eSim |
| `full-24.04/` | 52 | eSim 2.6 installed by its own installer; doctor: all checks pass |

The common set, for every image: `ngspice --version`, `ngspice -v`,
`kicad-cli version`, `verilator --version`, `ghdl --version`, `iverilog -V`,
`vvp -V`, `make --version`, `gcc --version`, `python3 --version`,
`cat /etc/os-release`, `dpkg-query -W` and `apt-cache policy` for each of
kicad ngspice verilator ghdl ghdl-llvm ghdl-mcode iverilog make gcc
python3-pyqt6, `which -a` for each of ngspice kicad kicad-cli verilator ghdl
iverilog vvp make gcc, and a GHDL compile smoke test
(`ghdl-compile-smoke.json`, the same as nghdl's `ghdl_smoke()`).

`full-24.04/` also has: `~/.nghdl/config.ini`, `~/.esim/config.ini`, the
NGHDL ngspice `--version`, a listing of its code-model dir, the NGHDL
`iverilog -V`, the NGHDL `vvp -V` (both without and with `LD_LIBRARY_PATH`),
its lib dir listing, `readlink -f /usr/bin/ngspice`, and the eSim venv's
`python3 --version` and `pip list --format=json`.

### Phase 3 extras (`--extras`)

`python3 tools/capture_fixtures.py --extras IMAGE` adds the exact commands
esimtm's probes run, with the same absolute paths, discovered inside the
container: `which -a` for every tool, `readlink -f` on every hit, `dpkg -S`
on every real path, each tool's version command by absolute path, the GHDL
compile smoke as two steps (`<ghdl> -a t.vhdl`, `<ghdl> -e t`, run in a
directory holding `t.vhdl`), `vvp -V` with `LD_LIBRARY_PATH` as eSim sets it,
the eSim venv's three PyQt6 imports, `cat /usr/bin/esim`, `VERSION`, both
config files, `flatpak info org.fossee.eSim`, the kicad
`dpkg-query -f=${Version}` fallback, and listings of the code-model, libvvp
and `src/frontEnd` dirs. Captured 2026-11-21 for the four images and the
variants below, plus `full-24.04+F13` (eval fault F13, QtSvg removed).
These only add files; every earlier fixture came out byte-identical.
`tests/corpus.py` rebuilds a fake machine (filesystem and command answers)
from a directory of them.

## Things these fixtures show (traps for esimtm)

1. **`ghdl --version` working does not mean GHDL works.** In analog-24.04
   (ghdl-llvm only), `--version` reports llvm fine, but the compile smoke
   test fails with rc 3: `ghdl1-llvm: ... libLLVM-18.so.18.1: cannot open
   shared object file`. eSim's installer hit the same thing in full-24.04
   and added ghdl-gcc.
2. **Installed packages don't tell you the GHDL backend.** full-24.04 has
   ghdl-llvm *and* ghdl-gcc installed, and the wrapper picks gcc. The
   backend line is `GCC 13.3.0 code generator` (upper case) in full and
   `llvm 18.1.8 code generator` in analog.
3. **`dpkg-query -W ghdl` returns rc 0 with an empty version** in analog and
   full. `ghdl` is not installed; it only has a dpkg record. rc 0 is not
   proof a package is installed. Check that the version field is non-empty,
   or use `${db:Status-Status}`. That prints `not-installed` for `ghdl` and
   `installed` for ghdl-gcc/ghdl-llvm in full-24.04. In the empty images the
   same query gives rc 1.
4. **On a working install, iverilog/vvp are not on PATH.** `which -a iverilog`
   gives rc 1 in full-24.04. eSim finds them through `~/.nghdl/config.ini`
   `[COSIM]`.
5. **The NGHDL `vvp -V` fails without `LD_LIBRARY_PATH`** (`libvvp.so.1`
   not found, rc 127, the same code as "command not found"). With
   `LD_LIBRARY_PATH=<prefix>/lib` it works.
6. **`vvp -V` prints its version on stderr**, with stdout empty. Every
   other version command here prints to stdout.
7. **The NGHDL ngspice reports `ngspice-45`**, although its source is
   ngspice-45.2. apt's candidate is `42+ds-3build1` on 24.04 and
   `45.2+ds-1` on 26.04. `/usr/bin/ngspice` is a symlink into
   `~/nghdl-simulator/install_dir/bin/`. `which -a ngspice` also lists
   `/bin/ngspice`, because of usrmerge.
8. **The source-built Icarus reports `14.0 (devel) (de415b2)`**, not 12.x.
   apt's iverilog is 12.0.
9. **The empty images have no `python3`** (rc 127). Minimal Ubuntu
   containers can't run esimtm until Python is installed. A desktop Ubuntu
   ships it.
10. `kicad-cli version` prints only `9.0.9`, with no "KiCad" prefix.

## Spot-checked by hand (2026-11-21)

I read each of these five and compared it with a source captured separately
(eSim's doctor report in `eval/full-24.04-doctor.txt`, a separate
`docker run`, docs/environment.md, or the installer source). All five
matched:

- `full-24.04/HOME_nghdl-simulator_install_dir_bin_ngspice_--version.json`:
  the banner line `** ngspice-45 : Circuit level simulation program`, rc 0.
- `analog-24.04/ghdl_--version.json`: `GHDL 4.1.0 (Ubuntu
  4.1.0+dfsg-0ubuntu2.1) [Dunoon edition]`, llvm 18.1.8 backend.
- `full-24.04/ghdl_--version.json`: the same version, GCC 13.3.0 backend.
- `empty-26.04/apt-cache_policy_kicad.json`: Installed (none), Candidate
  `9.0.8+dfsg-1` from resolute/universe. Matches docs/environment.md.
- `full-24.04/cat_HOME_.nghdl_config.ini.json`: `[NGHDL]` NGHDL_HOME
  `/home/esim/nghdl-simulator`, plus `[COSIM]` IVERILOG/VVP/IVERILOG_LIB.
  Matches `nghdl/install-nghdl.sh` createConfigFile().

## Variants

`tools/capture_fixtures.py VARIANT` also captures a few one-off states: a base
image plus one setup step. They answer specific manifest questions (D11).

| Directory | Base + setup | Shows |
|---|---|---|
| `empty-24.04+apt-ngspice/` | empty-24.04 + `apt-get install ngspice` | apt ngspice 42: no ivlng, no ghdl.cm; code models in `/usr/lib/x86_64-linux-gnu/ngspice` |
| `empty-26.04+apt-ngspice/` | empty-26.04 + `apt-get install ngspice` | apt ngspice 45.2: ivlng.so/.vpi but no ghdl.cm; same directory |
| `full-24.04+F3/` | full-24.04 + eval fault F3 (ghdl-mcode) | the real mcode `ghdl --version`: backend on line 3; the compile smoke still passes |
