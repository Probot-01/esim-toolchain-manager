# Functional and failure-mode checks (real CLI, fresh containers)

Written by `eval/audit/functional.py`. Each row is one fresh container.

| Scenario | What | Expected exit | Got | Result |
|---|---|---|---|---|
| status-healthy | status on a working eSim 2.6 | 0 | 0 | PASS |
| status-broken | status on fault F3 (mcode GHDL) | 1 | 1 | PASS |
| bad-profile | plan with an unknown profile | 2 | 2 | PASS |
| unknown-command | an unknown subcommand | 2 | 2 | PASS |
| missing-manifest | --manifest pointing nowhere | 2 | 2 | PASS |
| corrupt-manifest | --manifest with broken TOML | 2 | 2 | PASS |
| cycle-manifest | --manifest with a dependency cycle | 2 | 2 | PASS |
| unwritable-log | ESIMTM_HOME that cannot be written | 0 | 0 | PASS |
| corrupt-log | actions.jsonl with a garbage line | 0 | 0 | PASS |
| log-bad-tail | log --tail 0 | 2 | 2 | PASS |
| corrupt-nghdl-config | status with ~/.nghdl/config.ini made garbage | 0/1 | 1 | PASS |
| corrupt-nghdl-config-show | config show with ~/.nghdl/config.ini made garbage | 1 | 1 | PASS |
| missing-nghdl-config | status with ~/.nghdl/config.ini deleted | 1 | 1 | PASS |
| missing-nghdl-config-apply | config apply --yes with ~/.nghdl/config.ini deleted | 0/1 | 0 | PASS |
| no-tty-no-yes | install without a terminal and without --yes | 4 | 4 | PASS |
| root-refused | install as root | 4 | 4 | PASS |
| root-allowed-dry-run | install --allow-root --dry-run as root | 0 | 0 | PASS |
| repair-f3 | install repairs F3 | 0 | 0 | PASS |
| dpkg-lock-held | install while another process holds the dpkg lock | 3 | 3 | PASS |
| no-network-install | install with no network (needs a download) | 3 | 3 | PASS |
| no-network-check-updates | check-updates --refresh with no network | 0/1/3 | 0 | PASS |
| ctrl-c-rollback | Ctrl-C while install waits on apt, after a config edit (F8) | 0/1/3/130 | 0 | PASS |
| low-disk-delegate | eSim's installer refused when HOME has under 2 GB free | 3 | 3 | PASS |
| verify-healthy | verify on a working install | 0 | 0 | PASS |
| verify-broken | verify on F13 | 1 | 1 | PASS |
| deep-broken | status --deep on F11 (truncated ivlng) | 1 | 1 | PASS |
| arch-note | status reports the platform | 0 | 0 | PASS |
| json-all | --json output of every command against docs/json-schema.md | 0 | 0 | PASS |
