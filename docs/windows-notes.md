# eSim 2.6 on Windows: where everything is

Notes for esimtm's Windows support, read from eSim's own Windows packaging at
the pinned commit `d86c189`. Citations are file:line in that checkout.
Abbreviations: BW = `windows/build-windows.ps1`, IS = `windows/installer.iss`,
WB = `windows/windows_bootstrap.py`, EB = `windows/esim.bat`,
DM = `windows/deps-manifest.json`, CC = `src/maker/CosimConfig.py`,
TC = `src/maker/ToolchainCheck.py`.

## One bundled installer

eSim on Windows is a single Inno Setup installer that carries every tool.
Nothing is fetched at install time, and nothing is taken from the system
except an optional system-wide KiCad, used only as a fallback.

- Installed to `{sd}\FOSSEE\eSim`, normally `C:\FOSSEE\eSim` (IS:37), x64
  only (IS:44-45), and it **needs admin** (`PrivilegesRequired=admin`,
  IS:47). Only `tools\nghdl` and `library\modelParamXML` are made writable
  by users (IS:80-141, `Permissions: users-modify`).
- Two components (IS:74-77): `core` (the app, ngspice, Icarus) and the
  optional `hdl` component ("MSYS2 mingw gcc/make/verilator/GHDL", needed for
  NgVeri model builds and NGHDL VHDL co-simulation).
- The build (BW:20-41) downloads every dependency pinned by URL and SHA-256
  in DM and refuses a hash mismatch (DM `_comment`). Then it stages the tree
  that the installer copies.

## The install tree (`%ESIM_HOME%`, set by the launcher to its own folder, EB:10-12)

| What | Where | Source (DM entry) | Notes |
|---|---|---|---|
| Python | `python\python.exe` | `python` 3.12.10 (nuget) | private CPython; pip installs `requirements-windows.txt` (BW:229-246); checked with `import PyQt6.QtWidgets, PyQt6.Qsci` (BW:246) |
| eSim's ngspice | `tools\nghdl\install_dir\bin\ngspice.exe` | built from `nghdl\nghdl-simulator-source.tar.xz` in MSYS2 (BW:28-33) | the custom build with d_cosim, ivlng and ghdl.cm; in `core` (IS:143-150) |
| official ngspice | `tools\ngspice\bin\ngspice.exe` | `ngspice` 45.2 (`ngspice-45.2_64.7z`) | the plain-simulation fallback (BW:291-303). With `-SkipSimBuild` it is shimmed into `tools\nghdl\install_dir` and has **no ivlng/ghdl.cm** (BW:304-312) |
| KiCad | `tools\kicad\bin\` (`eeschema.exe`, `kicad-cli.exe`) | `kicad_installer` 9.0.3, extracted and pruned (BW:37-40) | a system KiCad under `%ProgramFiles%\KiCad\*` is the fallback; the bundled one wins (EB:28-31) |
| Icarus | `library\bin\iverilog\bin\iverilog.exe`, `vvp.exe` | built from `iverilog_source` with `--enable-libvvp` (BW:32-34) | fallback `iverilog` (Bleyer v12) has **no libvvp**: Verifier only, no d_cosim (DM `iverilog.notes`) |
| MSYS2 | `tools\msys64` (`mingw64\bin\gcc.exe`, `mingw32-make.exe`, `verilator_bin.exe`, `ghdl.exe`) | `msys2` 20250622 + pacman | optional `hdl` component only (IS:213-218) |
| NGHDL trees | `tools\nghdl\src`, `tools\nghdl\release` | as above | `hdl` component (IS:216-218) |

## Configuration (written by the bootstrap at every launch)

`windows_bootstrap.py` runs inside the GUI on each start (EB:33-38) and writes:

- `%USERPROFILE%\.esim\config.ini` (`~` = `os.path.expanduser("~")`, `paths.py:28-30`):
  `eSim_HOME` = the install root, plus `LICENSE`, `KicadLib`, `IMAGES`,
  `VERSION` and `MODELICA_MAP_JSON` as `%(eSim_HOME)s/...`. These are the same
  keys as on Ubuntu (WB:60-75).
- `%USERPROFILE%\.nghdl\config.ini` (WB:99-160): `[NGHDL] NGHDL_HOME =
  <root>\tools\nghdl`, `DIGITAL_MODEL`, `RELEASE`; `[SRC] SRC_HOME =
  <root>\nghdl`, `LICENSE`; `[COMPILER] MSYS_HOME = <root>\tools\msys64`, a
  Windows-only key; `[COSIM] IVERILOG`, `VVP`, `IVERILOG_LIB` (the directory
  that holds libvvp, `bin\` or `lib\`). The paths are absolute, and a section is
  written only for the pieces actually installed (WB:113-115).
- The KiCad sym-lib-table in `%APPDATA%\kicad\<ver>\` (WB:246, WB:363-389).

## Environment set by the launcher (EB)

- `ESIM_HOME`: the install root (EB:10-12).
- `PATH`: `tools\ngspice\bin` first, then, if the custom build exists,
  `tools\nghdl\install_dir\bin` and `...\lib\ngspice`, whose `ivlng.dll` d_cosim
  loads through a PATH search (EB:16-25).
- `SPICE_LIB_DIR`: `tools\nghdl\install_dir\share\ngspice` (EB:25).
- `ESIM_ENV_READY=1` (EB:38). `esim.bat --doctor` runs eSim's doctor with the
  private Python (EB:41-42).

## How eSim resolves tools on Windows (same code as Linux, with Windows branches)

- `_WIN = os.name == 'nt'`, `_EXE = '.exe'` (CC:32-33).
- ngspice: `$ESIM_NGSPICE`, then `<NGHDL_HOME>\install_dir\bin\ngspice.exe`,
  then PATH (CC:89-99).
- Icarus: env, `[COSIM]`, then bundled `library\bin\iverilog\bin`, then PATH, then
  `C:\Program Files\iverilog\bin`, `C:\Program Files (x86)\iverilog\bin` and
  `C:\iverilog\bin` (CC:220-258). libvvp lives in `bin\` on Windows (CC:329).
- The loader path variable is `PATH` on Windows (CC:376).
- Build tools for the doctor: `<MSYS_HOME>\mingw64\bin\<name>.exe` first
  (TC:118-150). Verilator may be `verilator_bin.exe` (TC:249-253). MSYS2 bash
  and mintty are Windows-only checks (TC:342-366).

## What this means for esimtm

- **Flows that need the `hdl` component** (NgVeri builds, NGHDL) are *not
  available*, not broken, on a `core`-only install. The same holds for d_cosim
  and NGHDL with the official-ngspice fallback, which has no ivlng or ghdl.cm.
  esimtm reports those flows as not available, with the reason.
- **Writing into `C:\FOSSEE\eSim` needs admin** except in `tools\nghdl` and
  `library\modelParamXML`. esimtm refuses, with exit 4, when it would need
  admin and does not have it.
- **Repairs use eSim's own pins.** A missing or damaged piece is downloaded
  from DM's URL, its SHA-256 is checked against DM, and it is staged where the
  build stages it. esimtm does not compile the custom ngspice or Icarus: that
  is a roughly one-hour MSYS2 build (BW:168). Without that build, d_cosim and
  NGHDL stay unavailable, exactly as with eSim's own `-SkipSimBuild`.
- eSim's Windows build does not use `winget`: KiCad comes from the pinned
  official installer, extracted rather than run (DM `kicad_installer`).
  esimtm does the same.

## CI history on `windows-support`

Each red run was read from its log (pasted by the repository owner) and fixed:

| Fixed in | What was red | Cause and fix |
|---|---|---|
| 7b8834e | no jobs started | `runner.temp` is not allowed in a job-level `env`; set through `GITHUB_ENV` instead |
| 150e691 | Ubuntu 3.11, windows-unit 3.11 | Python 3.11 refuses a `mappingproxy` dataclass default; `default_factory` |
| c771943 | windows-integration | downloads.kicad.org answers 403 to `Python-urllib`; an honest User-Agent, retries on 5xx, SHA-checked mirrors |
| 6e06afc | windows-unit | a test wrote to `/dev/null`, which does not exist on Windows; `tmp_path` |
| 6f5bd2b | windows-integration | the official ngspice was marked BROKEN by the code-model check (its archive has an ivlng file but no ghdl.cm); applicability is now decided by provenance |

At 6f5bd2b every job was green.
