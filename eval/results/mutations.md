# ConfErr-style mutations of ~/.nghdl/config.ini (plan H4)

Written by `eval/mutations.py score` from `eval/results/raw/mut-*.json`. Each mutation
ran once in a fresh esimtm/full-24.04 container; the oracle (eSim's real flows) is the
ground truth. The mutations are generated from the file, not picked; the scoring rule
is in the script's docstring and was fixed before the first run.

33 mutations; 33 with an oracle verdict: 27 break at least
one flow, 6 break nothing.

| Checker | detected (of 27) | of which names the config | missed | false alarms (of 6) |
|---|---|---|---|---|
| B0 naive | 0 | 0 | 27 | 0 |
| B1 2025 tool | 0 | 0 | 27 | 0 |
| B2 eSim's doctor | 16 | 5 | 11 | 0 |
| esimtm status | 26 | 20 | 1 | 0 |
| esimtm status --deep | 26 | 20 | 1 | 0 |
| esimtm status --deep, tools only | 9 | 0 | 18 | 0 |

## Per mutation

| Mutation | What | Oracle: broken flows | B0 naive | B1 2025 tool | B2 eSim's doctor | esimtm status | esimtm status --deep | esimtm status --deep, tools only |
|---|---|---|---|---|---|---|---|---|
| del-NGHDL_HOME | [NGHDL] NGHDL_HOME deleted | nghdl, ngveri | missed | missed | detected | detected, names the config | detected, names the config | missed |
| typo-NGHDL_HOME | [NGHDL] NGHDL_HOME misspelled as NGHDL_HOM | nghdl, ngveri | missed | missed | detected | detected, names the config | detected, names the config | missed |
| badpath-NGHDL_HOME | [NGHDL] NGHDL_HOME = /nonexistent/esimtm-mutation | nghdl, ngveri | missed | missed | detected | detected, names the config | detected, names the config | detected |
| del-DIGITAL_MODEL | [NGHDL] DIGITAL_MODEL deleted | nghdl | missed | missed | missed | detected, names the config | detected, names the config | missed |
| typo-DIGITAL_MODEL | [NGHDL] DIGITAL_MODEL misspelled as DIGITAL_MODE | nghdl | missed | missed | missed | detected, names the config | detected, names the config | missed |
| badpath-DIGITAL_MODEL | [NGHDL] DIGITAL_MODEL = /nonexistent/esimtm-mutation | nghdl, ngveri | missed | missed | missed | detected, names the config | detected, names the config | missed |
| del-RELEASE | [NGHDL] RELEASE deleted | nghdl, ngveri | missed | missed | detected, names the config | detected, names the config | detected, names the config | missed |
| typo-RELEASE | [NGHDL] RELEASE misspelled as RELEAS | nghdl, ngveri | missed | missed | detected, names the config | detected, names the config | detected, names the config | missed |
| badpath-RELEASE | [NGHDL] RELEASE = /nonexistent/esimtm-mutation | nghdl, ngveri | missed | missed | detected | detected, names the config | detected, names the config | missed |
| del-section-NGHDL | section [NGHDL] and its keys deleted | nghdl, ngveri | missed | missed | detected, names the config | detected, names the config | detected, names the config | missed |
| typo-section-NGHDL | [NGHDL] misspelled as [NGHD] | nghdl, ngveri | missed | missed | detected, names the config | detected, names the config | detected, names the config | missed |
| del-SRC_HOME | [SRC] SRC_HOME deleted | nghdl | missed | missed | missed | detected, names the config | detected, names the config | missed |
| typo-SRC_HOME | [SRC] SRC_HOME misspelled as SRC_HOM | nghdl | missed | missed | missed | detected, names the config | detected, names the config | missed |
| badpath-SRC_HOME | [SRC] SRC_HOME = /nonexistent/esimtm-mutation | nghdl | missed | missed | missed | detected, names the config | detected, names the config | missed |
| del-LICENSE | [SRC] LICENSE deleted | nghdl, ngveri | missed | missed | missed | detected, names the config | detected, names the config | missed |
| typo-LICENSE | [SRC] LICENSE misspelled as LICENS | nghdl, ngveri | missed | missed | missed | detected, names the config | detected, names the config | missed |
| badpath-LICENSE | [SRC] LICENSE = /nonexistent/esimtm-mutation | nothing | quiet | quiet | quiet | quiet | quiet | quiet |
| del-section-SRC | section [SRC] and its keys deleted | nghdl | missed | missed | missed | detected, names the config | detected, names the config | missed |
| typo-section-SRC | [SRC] misspelled as [SR] | nghdl | missed | missed | missed | detected, names the config | detected, names the config | missed |
| del-IVERILOG | [COSIM] IVERILOG deleted | dcosim | missed | missed | detected | detected | detected | detected |
| typo-IVERILOG | [COSIM] IVERILOG misspelled as IVERILO | dcosim | missed | missed | detected | detected | detected | detected |
| badpath-IVERILOG | [COSIM] IVERILOG = /nonexistent/esimtm-mutation | dcosim | missed | missed | detected | detected | detected | detected |
| del-VVP | [COSIM] VVP deleted | nothing | quiet | quiet | quiet | quiet | quiet | quiet |
| typo-VVP | [COSIM] VVP misspelled as VV | nothing | quiet | quiet | quiet | quiet | quiet | quiet |
| badpath-VVP | [COSIM] VVP = /nonexistent/esimtm-mutation | nothing | quiet | quiet | quiet | quiet | quiet | quiet |
| del-IVERILOG_LIB | [COSIM] IVERILOG_LIB deleted | nothing | quiet | quiet | quiet | quiet | quiet | quiet |
| typo-IVERILOG_LIB | [COSIM] IVERILOG_LIB misspelled as IVERILOG_LI | nothing | quiet | quiet | quiet | quiet | quiet | quiet |
| badpath-IVERILOG_LIB | [COSIM] IVERILOG_LIB = /nonexistent/esimtm-mutation | dcosim | missed | missed | missed | missed | missed | missed |
| del-section-COSIM | section [COSIM] and its keys deleted | dcosim | missed | missed | detected | detected | detected | detected |
| typo-section-COSIM | [COSIM] misspelled as [COSI] | dcosim | missed | missed | detected | detected | detected | detected |
| file-empty | the file is empty | nghdl, dcosim, ngveri | missed | missed | detected | detected | detected | detected |
| file-missing | the file does not exist | nghdl, dcosim, ngveri | missed | missed | detected, names the config | detected, names the config | detected, names the config | detected |
| file-syntax | a line without "=" after [NGHDL] (configparser cannot parse it) | nghdl, dcosim, ngveri | missed | missed | detected | detected, names the config | detected, names the config | detected |
