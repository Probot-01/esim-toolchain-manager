"""probes against the captured corpus (tests/corpus.py) and a few composed machines.

Corpus cases replay what each reference image really answered. The composed
cases (shadowing, env overrides, a bundled iverilog, a truncated ivlng) start
from a real capture and change one thing, which each test names.
"""

import pytest
from corpus import ENV, FIXTURES, HOME, world

from esimtm.esim_locator import locate
from esimtm.hostfs import FakeFS
from esimtm.manifest import load_manifest
from esimtm.probes import (
    Context,
    parse_dpkg_s,
    probe,
    probe_all,
)
from esimtm.runner import FakeRunner, Result, UnknownCommand, load_fixture

M = load_manifest()
NGHDL = f"{HOME}/nghdl-simulator"
APT_24 = "empty-24.04+apt-ngspice"


def observe(*dirs, env=ENV, fs=None, runner=None):
    wfs, wrun = world(*dirs)
    fs, runner = fs or wfs, runner or wrun
    loc = locate(fs, runner, env, M.esim.version)
    return probe_all(M, fs, runner, env, loc), fs, runner


def test_full_24_04_resolves_like_esim():
    obs, _, run = observe("full-24.04")
    ng = obs["ngspice-nghdl"]
    assert (ng.binary, ng.source) == (f"{NGHDL}/install_dir/bin/ngspice", "nghdl:NGHDL_HOME")
    assert ng.package is None and ng.facts["provenance"] == "nghdl"
    assert ng.facts["code_model_dir"] == f"{NGHDL}/install_dir/lib/ngspice"
    assert {"ghdl.cm", "ivlng.so", "ivlng.vpi"} <= set(ng.facts["code_models"])
    assert ng.facts["damaged"] == ()  # content not captured: unknown, not broken
    # /usr/bin/ngspice and /bin/ngspice are both the installer's symlink to the build
    assert [h.path for h in ng.path_hits] == ["/usr/bin/ngspice", "/bin/ngspice"]
    assert {h.realpath for h in ng.path_hits} == {ng.realpath}
    assert "ngspice-45" in ng.version_output

    iv = obs["iverilog"]
    assert (iv.binary, iv.source) == (f"{NGHDL}/iverilog/bin/iverilog", "cosim:IVERILOG")
    assert iv.path_hits == ()  # not on PATH on a working install (fixtures README, trap 4)
    assert iv.facts["vvp"].path == f"{NGHDL}/iverilog/bin/vvp"
    assert iv.facts["libdir"] == f"{NGHDL}/iverilog/lib" and iv.facts["libvvp"] is True
    assert iv.facts["vvp_version"].ok  # run with LD_LIBRARY_PATH, as eSim does
    assert "runtime version 14.0" in iv.facts["vvp_version"].output

    gh = obs["ghdl"]
    assert gh.binary == "/usr/bin/ghdl" and gh.package == "ghdl-common"
    assert gh.facts["backend"] == "gcc" and gh.facts["smoke"].ok

    gcc = obs["gcc"]
    assert gcc.realpath == "/usr/bin/x86_64-linux-gnu-gcc-13"
    assert gcc.package == "gcc-13-x86-64-linux-gnu"

    kc = obs["kicad"]
    assert kc.binary == "/usr/bin/kicad-cli" and kc.facts["version_source"] == "kicad-cli"
    assert kc.facts["gui"].path == "/usr/bin/kicad"

    py = obs["python-pyqt6"]
    assert py.binary == f"{HOME}/.esim/env/bin/python3"
    assert all(r.ok for r in py.facts["imports"].values())
    # the GUI imports, then the pip packages eSim imports (hdlparse: NgVeri, ModelGeneration.py:51)
    assert set(py.facts["imports"]) == {"PyQt6.QtWidgets", "PyQt6.QtSvg", "PyQt6.Qsci", "hdlparse"}
    assert ("dpkg", "-S", py.binary) not in run.calls  # a venv symlink's owner says nothing


@pytest.mark.parametrize("image", ["empty-24.04", "empty-26.04"])
def test_empty_images_have_nothing(image):
    obs, _, _ = observe(image)
    assert not any(o.present for o in obs.values())
    assert all(o.version is None for o in obs.values())
    assert obs["python-pyqt6"].facts["imports"] == {}
    assert obs["kicad"].facts["fallback"].rc == 1  # dpkg-query: no such package


def test_analog_24_04_ghdl_answers_but_cannot_compile():
    obs, _, _ = observe("analog-24.04")
    gh = obs["ghdl"]
    assert gh.facts["backend"] == "llvm"  # --version is fine...
    smoke = gh.facts["smoke"]
    assert smoke.argv == ("/usr/bin/ghdl", "-a", "t.vhdl") and not smoke.ok  # ...compiling is not
    assert "libLLVM-18.so.18.1" in smoke.stderr
    assert not obs["ngspice-nghdl"].present and not obs["iverilog"].present
    assert obs["verilator"].binary == "/usr/bin/verilator"


def test_smoke_can_be_skipped():
    fs, run = world("analog-24.04")
    ctx = Context(fs, run, ENV, smoke=False)
    assert probe(ctx, M.tools["ghdl"]).facts["smoke"] is None


def test_f3_mcode_backend_is_read_from_line_3():
    obs, _, _ = observe("full-24.04", "full-24.04+F3")
    gh = obs["ghdl"]
    assert gh.facts["backend"] == "mcode"
    assert gh.version_output.splitlines()[0].startswith("GHDL 4.1.0")  # line 1 never says it
    assert gh.facts["smoke"].ok  # mcode passes a plain -a/-e; only -e -Wl fails


@pytest.mark.parametrize(
    ("variant", "version", "ivlng"),
    [(APT_24, "ngspice-42", False), ("empty-26.04+apt-ngspice", "ngspice-45.2", True)],
)
def test_apt_ngspice_provenance(variant, version, ivlng):
    obs, _, _ = observe(variant.split("+")[0], variant)
    ng = obs["ngspice-nghdl"]
    assert (ng.binary, ng.source, ng.package) == ("/usr/bin/ngspice", "path", "ngspice")
    assert ng.facts["provenance"] == "apt" and ng.facts["nghdl_home"] is None
    assert ng.facts["code_model_dir"] is None  # /usr/lib/ngspice does not exist (CC:125-129)
    assert ("ivlng.so" in ng.facts["apt_code_models"]) is ivlng
    assert "ghdl.cm" not in ng.facts["apt_code_models"]
    assert version in ng.version_output


def test_apt_ngspice_shadows_the_nghdl_symlink():
    """Composed: full-24.04, then /usr/bin/ngspice replaced by apt's binary (the symlink
    from IN:356 is gone). dpkg -S answer from the empty-24.04+apt-ngspice capture."""
    fs, run = world("full-24.04")
    del fs.links["/usr/bin/ngspice"]
    fs.add("/usr/bin/ngspice")
    run.add(load_fixture(FIXTURES / APT_24 / "dpkg_-S_usr_bin_ngspice.json"))
    loc = locate(fs, run, ENV)
    ng = probe_all(M, fs, run, ENV, loc)["ngspice-nghdl"]
    assert ng.source == "nghdl:NGHDL_HOME" and ng.facts["provenance"] == "nghdl"
    first = ng.path_hits[0]
    assert (first.path, first.realpath, first.package) == (
        "/usr/bin/ngspice",
        "/usr/bin/ngspice",
        "ngspice",
    )
    assert first.realpath != ng.realpath


def test_nghdl_home_dropped_from_config_falls_back_to_path():
    """Composed (eval F8): NGHDL_HOME line removed, apt ngspice at /usr/bin/ngspice."""
    fs, run = world("full-24.04")
    cfg = f"{HOME}/.nghdl/config.ini"
    fs.add(cfg, "\n".join(ln for ln in fs.read_text(cfg).splitlines() if "NGHDL_HOME =" not in ln))
    del fs.links["/usr/bin/ngspice"]
    fs.add("/usr/bin/ngspice")
    for name in ("dpkg_-S_usr_bin_ngspice.json", "usr_bin_ngspice_--version.json"):
        run.add(load_fixture(FIXTURES / APT_24 / name))
    ng = probe_all(M, fs, run, ENV, locate(fs, run, ENV))["ngspice-nghdl"]
    assert ng.source == "path" and ng.facts["provenance"] == "apt"
    assert ng.facts["nghdl_home"] is None
    assert ng.facts["nghdl_build"] == NGHDL  # still on disk (doctor gap G6)


def test_esim_ngspice_env_override_wins():
    fs, run = world("full-24.04")
    fs.add("/opt/ng/bin/ngspice")
    fs.add("/opt/ng/lib/ngspice/analog.cm")
    run.add(Result(("dpkg", "-S", "/opt/ng/bin/ngspice"), 1, "", "no path found\n"))
    run.add(Result(("/opt/ng/bin/ngspice", "--version"), 0, "** ngspice-46 : x\n", ""))
    env = {**ENV, "ESIM_NGSPICE": "/opt/ng/bin/ngspice"}
    ng = probe_all(M, fs, run, env, locate(fs, run, env))["ngspice-nghdl"]
    assert (ng.binary, ng.source) == ("/opt/ng/bin/ngspice", "env:ESIM_NGSPICE")
    assert ng.facts["provenance"] == "other" and ng.facts["code_models"] == ("analog.cm",)


def test_truncated_ivlng_is_reported_damaged():
    """Composed (eval F11): ivlng.so cut in half. The content is synthetic: a minimal ELF
    header whose section table ends at byte 5000, in a 2500-byte file."""
    from test_hostfs import elf64

    fs, run = world("full-24.04")
    whole = elf64(shoff=4360, shnum=10, shentsize=64)
    fs.add(f"{NGHDL}/install_dir/lib/ngspice/ivlng.so", whole[: len(whole) // 2])
    fs.add(f"{NGHDL}/install_dir/lib/ngspice/ghdl.cm", whole)
    ng = probe_all(M, fs, run, ENV, locate(fs, run, ENV))["ngspice-nghdl"]
    assert ng.facts["damaged"] == ("ivlng.so",)


def test_bundled_iverilog_and_apt_iverilog_without_libvvp():
    """Composed: no [COSIM] entries, eSim's bundled library/bin/iverilog used (CC:220-224);
    then (eval F5) [COSIM] pointing at apt's /usr/bin/iverilog, whose prefix lib has no libvvp."""
    fs, run = world("full-24.04")
    cfg = f"{HOME}/.nghdl/config.ini"
    base = "\n".join(
        ln for ln in fs.read_text(cfg).splitlines() if not ln.startswith(("IVERILOG", "VVP"))
    )
    bundle = f"{HOME}/eSim/library/bin/iverilog"
    fs.add(cfg, base)
    fs.add(f"{bundle}/bin/iverilog")
    fs.add(f"{bundle}/bin/vvp")
    fs.add(f"{bundle}/lib/libvvp.so.1")
    for argv in (("dpkg", "-S", f"{bundle}/bin/iverilog"), ("dpkg", "-S", f"{bundle}/bin/vvp")):
        run.add(Result(argv, 1, "", "no path found\n"))
    run.add(Result((f"{bundle}/bin/iverilog", "-V"), 0, "Icarus Verilog version 12.0\n", ""))
    run.add(
        Result(("env", f"LD_LIBRARY_PATH={bundle}/lib", f"{bundle}/bin/vvp", "-V"), 0, "", "x\n")
    )
    iv = probe_all(M, fs, run, ENV, locate(fs, run, ENV))["iverilog"]
    assert iv.source == "bundled" and iv.facts["vvp"].source == "next-to-iverilog"
    assert iv.facts["libdir"] == f"{bundle}/lib" and iv.facts["libvvp"]

    fs.add(cfg, base + "\nIVERILOG = /usr/bin/iverilog\n")
    fs.add("/usr/bin/iverilog")
    fs.add("/usr/bin/vvp")
    fs.add("/usr/lib/x86_64-linux-gnu/libfoo.so")
    for tool in ("iverilog", "vvp"):
        run.add(Result(("dpkg", "-S", f"/usr/bin/{tool}"), 0, f"iverilog: /usr/bin/{tool}\n", ""))
    run.add(Result(("/usr/bin/iverilog", "-V"), 0, "Icarus Verilog version 12.0\n", ""))
    run.add(Result(("env", "LD_LIBRARY_PATH=/usr/lib", "/usr/bin/vvp", "-V"), 0, "", "rt\n"))
    del fs.files[f"{bundle}/bin/vvp"]
    ctx = Context(fs, run, ENV, locate(fs, run, ENV))
    iv = probe(ctx, M.tools["iverilog"])
    assert (iv.binary, iv.source, iv.package) == ("/usr/bin/iverilog", "cosim:IVERILOG", "iverilog")
    assert iv.facts["libdir"] == "/usr/lib" and iv.facts["libvvp"] is False


def test_verilator_4_ahead_on_path_is_listed_first():
    """Composed (eval F6): an unowned /usr/local/bin/verilator in front of the apt one."""
    fs, run = world("full-24.04")
    fs.add("/usr/local/bin/verilator")
    run.add(Result(("dpkg", "-S", "/usr/local/bin/verilator"), 1, "", "no path found\n"))
    run.add(Result(("/usr/local/bin/verilator", "--version"), 0, "Verilator 4.038 2020\n", ""))
    v = probe(Context(fs, run, ENV), M.tools["verilator"])
    assert v.binary == "/usr/local/bin/verilator" and v.package is None
    assert [(h.path, h.package) for h in v.path_hits][:2] == [
        ("/usr/local/bin/verilator", None),
        ("/usr/bin/verilator", "verilator"),
    ]


def test_kicad_falls_back_to_dpkg_when_kicad_cli_is_missing():
    fs, run = world("full-24.04")
    del fs.files["/usr/bin/kicad-cli"]
    kc = probe(Context(fs, run, ENV), M.tools["kicad"])
    assert kc.binary == "/usr/bin/kicad" and kc.version is None
    assert kc.facts["version_source"] == "dpkg"
    assert "9.0.9" in kc.facts["fallback"].stdout


def test_python_without_location_uses_default_venv():
    fs, run = world("full-24.04", "full-24.04+F13")
    py = probe(Context(fs, run, ENV), M.tools["python-pyqt6"])
    assert py.binary == f"{HOME}/.esim/env/bin/python3"
    assert not py.facts["imports"]["PyQt6.QtSvg"].ok


def test_unknown_commands_fail_loudly():
    fs = FakeFS(files={"/usr/bin/make": None})
    with pytest.raises(UnknownCommand):
        probe(Context(fs, FakeRunner(), ENV), M.tools["make"])


def test_parse_dpkg_s():
    def r(rc, out):
        return Result(("dpkg", "-S", "/x"), rc, out, "")

    assert parse_dpkg_s(r(0, "ghdl-common: /usr/bin/ghdl\n")) == "ghdl-common"
    assert parse_dpkg_s(r(0, "diversion by x from: /a\nfoo, bar: /a\n")) == "foo, bar"
    assert parse_dpkg_s(r(1, "")) is None and parse_dpkg_s(r(0, "garbage\n")) is None


def test_context_defaults():
    ctx = Context(FakeFS(), FakeRunner(), {})
    assert ctx.home == "/root" and "/usr/bin" in ctx.path_dirs
    assert ctx.owner(None) is None and ctx.nghdl("NGHDL", "NGHDL_HOME") is None


def test_probe_all_runs_on_this_host_without_crashing():
    obs = probe_all(M, env={"HOME": "/nonexistent-esimtm", "PATH": ""}, smoke=False)
    assert set(obs) == set(M.tools)
