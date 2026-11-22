# Install runs (T6.3)

Each row is one fresh container (`eval/run_install.sh IMAGE PROFILE [FAULT]`):
install with `--yes`, then `status`, then the same install again. Repair runs
start from esimtm/full-24.04 with the eval fault applied, and end with the
oracle (`eval/oracle.sh`, eSim's real flows). Full output: `eval/install/<case>.log`.

| Case | What | Install exit | Install time | Profile tools after | Rerun | Each action logged once | Oracle after |
|---|---|---|---|---|---|---|---|
| empty-24.04-analog | Gate 6: analog from nothing | 0 | 4 min 30 s | all 2 OK | nothing to do | yes | - |
| empty-26.04-analog | analog from nothing, 26.04 | 0 | 5 min 14 s | all 2 OK | nothing to do | yes | - |
| empty-24.04-full | full from nothing | 0 | 6 min 24 s | all 8 OK | nothing to do | yes | - |
| empty-24.04-analog-oracle | analog from nothing, then the oracle's simulation and kicad flows | 0 | 5 min 12 s | all 2 OK | nothing to do | yes | simulation pass, kicad pass |
| empty-24.04-full-oracle | full from nothing, then every oracle flow and eSim's own doctor | 0 | 5 min 55 s | all 8 OK | nothing to do | yes | simulation pass, nghdl pass, dcosim pass, ngveri fail, kicad pass, gui fail; eSim doctor exit 0; NgVeri pipeline on ~/eSim exit 0 |
| empty-26.04-full-oracle | full from nothing on 26.04 (beyond eSim 2.6's tested releases), every oracle flow | 0 | 6 min 11 s | all 8 OK | nothing to do | yes | simulation pass, nghdl pass, dcosim pass, ngveri fail, kicad pass, gui fail; eSim doctor exit 0; NgVeri pipeline on ~/eSim exit 0 |
| F3-repair | mcode GHDL switched back | 0 | 0 min 9 s | all 8 OK | nothing to do | yes | simulation pass, dcosim pass, kicad pass, gui pass, nghdl pass, ngveri pass |
| F8-repair | lost NGHDL_HOME restored | 0 | 0 min 3 s | all 8 OK | nothing to do | yes | simulation pass, dcosim pass, kicad pass, gui pass, nghdl pass, ngveri pass |
| F13-repair | missing QtSvg reinstalled | 0 | 0 min 8 s | all 8 OK | nothing to do | yes | simulation pass, dcosim pass, kicad pass, gui pass, nghdl pass, ngveri pass |

## Actions and their times

- **empty-24.04-analog**: gcc 20 s, kicad 92 s, make 1 s, verilator 7 s, ghdl 16 s, iverilog,ngspice-nghdl 130 s
- **empty-26.04-analog**: gcc 72 s, kicad 78 s, make 1 s, verilator 9 s, ghdl 10 s, iverilog,ngspice-nghdl 139 s
- **empty-24.04-full**: gcc 48 s, kicad 129 s, make 1 s, python-pyqt6 45 s, verilator 5 s, ghdl 12 s, iverilog,ngspice-nghdl 138 s
- **empty-24.04-analog-oracle**: gcc 31 s, kicad 116 s, make 1 s, verilator 6 s, ghdl 22 s, iverilog,ngspice-nghdl 130 s
- **empty-24.04-full-oracle**: gcc 25 s, kicad 81 s, make 1 s, python-pyqt6 64 s, verilator 8 s, ghdl 19 s, iverilog,ngspice-nghdl 146 s
- **empty-26.04-full-oracle**: gcc 22 s, kicad 78 s, make 1 s, python-pyqt6 83 s, verilator 6 s, ghdl 12 s, iverilog,ngspice-nghdl 158 s
- **F3-repair**: ghdl 6 s
- **F8-repair**: ngspice-nghdl 1 s
- **F13-repair**: python-pyqt6 6 s
