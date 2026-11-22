#!/usr/bin/env bash
# id: HO3
# desc: The user cannot write to the temporary directory, so compilers cannot write their temp files.
# source: https://github.com/FOSSEE/eSim/issues/261 ("Permission Denied while writing to a tmp
#         file in Windows 11": "cannot open '...\AppData\Local\Temp\ccVyZkFb.s' for writing:
#         Permission denied" in the Make Verilator step)
# emulated: yes. The Windows cause is not stated in the report; on Linux the same message
#         comes from gcc when /tmp is not writable, which is what this does.
set -eu
sudo chmod 0755 /tmp
if touch /tmp/esimtm-probe 2>/dev/null; then exit 1; fi
