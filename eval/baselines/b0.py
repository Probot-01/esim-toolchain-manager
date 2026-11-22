"""B0, the naive checker: `which` + `--version` + the manifest's minimum version.

For each manifest tool: find its first binary with shutil.which (on PATH
only), run the manifest's version command, read the version with the manifest regex, and
compare it with min_version (per Ubuntu release where the manifest has a
table). Flagged: not found, version unreadable, or below the minimum.

It uses the manifest and esimtm.versions, so it differs from esimtm only in
what it does not do: no eSim resolution order, no provenance, no backend, no
use-emulating check.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Mapping

from esimtm.manifest import NO_VERSION, Manifest
from esimtm.versions import compare, parse_version


def detect(manifest: Manifest, release: str | None) -> dict[str, str]:
    flagged = {}
    for name, tool in manifest.tools.items():
        binary = shutil.which(tool.binaries[0])
        if not binary:
            flagged[name] = f"{tool.binaries[0]} not on PATH"
            continue
        runner = shutil.which(tool.version_cmd[0]) or binary  # kicad: kicad-cli version
        try:
            proc = subprocess.run(
                [runner, *tool.version_cmd[1:]], capture_output=True, text=True,
                errors="replace", timeout=20,
            )  # fmt: skip
            out = proc.stdout + proc.stderr
        except (OSError, subprocess.SubprocessError) as exc:
            flagged[name] = f"{binary} --version failed: {exc}"
            continue
        version = parse_version(out, tool.version_regex)
        if not version:
            flagged[name] = f"{binary}: version not readable"
            continue
        minimum = tool.min_version
        if isinstance(minimum, Mapping):
            minimum = minimum.get(release)
        if isinstance(minimum, str) and minimum != NO_VERSION:
            if compare(str(version), minimum) < 0:
                flagged[name] = f"{name} {version} is below the minimum {minimum}"
    return flagged
