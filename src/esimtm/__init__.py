"""esimtm: an eSim-aware toolchain manager.

Checks, installs, repairs, configures and updates the external tools that
eSim depends on (KiCad, eSim's ngspice build, GHDL, Verilator, Icarus, ...).
"""

import sys

if sys.version_info < (3, 11):  # noqa: UP036 - tomllib, enum.StrEnum, datetime.UTC
    raise SystemExit(
        "esimtm needs Python 3.11 or newer; this is Python "
        f"{sys.version_info[0]}.{sys.version_info[1]}. On Ubuntu 24.04 use the system python3."
    )

__version__ = "0.1.0"
