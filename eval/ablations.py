"""esimtm with one part switched off, for the evaluation only (Phase 10, T10.2).

Nothing here is in the shipped CLI: each ablation is a context manager that
patches esimtm's modules for the duration of one run and puts them back.

  no_gap_rules    the classifier rules written for eSim doctor gaps G1-G7:
                  G1 GHDL backend and G3 compile smoke (classifier._ghdl),
                  G2 shadowing (_shadow_verdict, and ngspice's symlink
                  check), G4 version comparison (_version_verdicts),
                  G5 damaged code models, G6 the "restore NGHDL_HOME" cause in
                  the ngspice reason, G7 the venv imports (_python)
  no_provenance   which package owns a binary (probes.Context.owner -> None)
                  and whether ngspice is eSim's build (ngspice_provenance ->
                  always "nghdl")

"Without the use-emulating checks" is plain `esimtm status`; "without the
doctor adapter" runs the snapshot without eSim's doctor (it never changes a
state; the evaluation checks that the states really are identical).
"""

from __future__ import annotations

from contextlib import contextmanager

from esimtm import classifier, probes
from esimtm.classifier import State, Verdict


@contextmanager
def patched(module, **attrs):
    saved = {name: getattr(module, name) for name in attrs}
    try:
        for name, value in attrs.items():
            setattr(module, name, value)
        yield
    finally:
        for name, value in saved.items():
            setattr(module, name, value)


@contextmanager
def no_gap_rules():
    original = classifier._ngspice

    def ngspice(tool, obs, version):
        out = []
        for v in original(tool, obs, version):
            if v.state is State.SHADOWED or "damaged" in v.reason:  # G2 symlink, G5
                continue
            out.append(Verdict(v.state, v.reason.split(". eSim's build is still at")[0]))  # G6
        return out

    with patched(
        classifier,
        _ghdl=lambda tool, obs: [],  # G1, G3
        _shadow_verdict=lambda obs: None,  # G2
        _version_verdicts=lambda tool, version, release: [],  # G4
        _python=lambda tool, obs: [],  # G7
        _ngspice=ngspice,
    ):
        yield


@contextmanager
def no_provenance():
    with patched(probes, ngspice_provenance=lambda *a, **k: "nghdl"):
        with patched(probes.Context, owner=lambda self, realpath: None):
            yield
