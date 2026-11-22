"""manifest.py: the real manifest loads; each broken one fails with the right tool and key."""

from pathlib import Path

import pytest

from esimtm.manifest import DEFAULT_MANIFEST, ManifestError, load_manifest, loads

DATA = Path(__file__).resolve().parent / "data" / "manifests"


def test_real_manifest_loads():
    m = load_manifest(DEFAULT_MANIFEST)
    assert m.esim.version == "2.6"
    assert m.esim.ubuntu_supported == ("24.04", "26.04")
    assert m.esim.ubuntu_detect_only == ("23.04", "25.04")
    assert set(m.tools) == {
        "ngspice-nghdl",
        "kicad",
        "verilator",
        "ghdl",
        "iverilog",
        "make",
        "gcc",
        "python-pyqt6",
    }
    ng = m.tools["ngspice-nghdl"]
    assert ng.min_version == "44" and ng.tested_max == "45.x" and ng.too_new_from == "46"
    assert ng.get("apt_ships_ivlng")["26.04"] is True
    assert m.tools["kicad"].min_version["25.04"] == "8"
    assert m.tools["make"].check == "presence"
    assert m.tools["verilator"].check == "version"  # the default


def test_install_order_puts_dependencies_first():
    m = load_manifest()
    order = m.install_order
    assert set(order) == set(m.tools)
    for name, tool in m.tools.items():
        for dep in tool.depends_on:
            assert order.index(dep) < order.index(name), (dep, name)
    assert order.index("gcc") < order.index("ghdl")  # via backend_depends


def test_manifest_is_read_only():
    m = load_manifest()
    with pytest.raises(TypeError):
        m.tools["make"] = None
    with pytest.raises(TypeError):
        m.tools["kicad"].raw["min_version"]["24.04"] = "1"
    with pytest.raises(AttributeError):
        m.tools["kicad"].tested_max = "11"


def test_valid_minimal_loads():
    m = load_manifest(DATA / "valid-minimal.toml")
    assert m.install_order == ("a", "b")
    assert m.tools["b"].min_version == {"24.04": "5", "26.04": "6"}


# (file, expected tool or None, expected key or None, words in the message)
BROKEN = [
    ("broken-missing-key", "a", "version_regex", "required key missing"),
    ("broken-bad-regex", "a", "version_regex", "does not compile"),
    ("broken-regex-no-group", "b", "version_regex", "group 1"),
    ("broken-min-above-max", "a", "min_version", "above tested_max"),
    ("broken-min-above-max-per-release", "b", "min_version[26.04]", "above tested_max"),
    ("broken-too-new-not-above-max", "a", "too_new_from", "above tested_max"),
    ("broken-unknown-dependency", "b", "depends_on", "unknown tool 'zz'"),
    ("broken-dependency-cycle", "a", "depends_on", "cycle"),
    ("broken-missing-limit-sources", "b", "limit_sources", "required key missing"),
    ("broken-bad-limit-source", "a", "limit_sources.tested_max", "'guess'"),
    ("broken-bad-backend", "b", "install_backend", "'snap'"),
    ("broken-wrong-type", "a", "binaries", "must be a list"),
    ("broken-no-schema", None, None, "'schema' missing"),
    ("broken-esim-key", None, None, "esim.commit missing"),
    ("broken-not-toml", None, None, "not valid TOML"),
    ("broken-profile-unknown-tool", None, None, "unknown tool(s) ['nope']"),
]


@pytest.mark.parametrize(("name", "tool", "key", "words"), BROKEN)
def test_each_broken_manifest_is_rejected(name, tool, key, words):
    with pytest.raises(ManifestError) as exc:
        load_manifest(DATA / f"{name}.toml")
    err = exc.value
    assert (err.tool, err.key) == (tool, key), str(err)
    assert words in str(err)
    if tool:
        assert str(err).startswith(f"tools.{tool}.{key}:")


def test_every_broken_file_is_covered():
    on_disk = {p.stem for p in DATA.glob("broken-*.toml")}
    assert on_disk == {name for name, *_ in BROKEN}


def test_missing_file_is_a_manifest_error(tmp_path):
    with pytest.raises(ManifestError, match="cannot read"):
        load_manifest(tmp_path / "nope.toml")


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("schema = 1\nesim = {}\ntools = {}\n", "schema 1 not supported"),
        ("schema = 0\nesim = 3\ntools = {}\n", "[esim] must be a table"),
        (
            'schema = 0\ntools = {}\n[esim]\nversion="2.6"\ncommit="x"\nubuntu_supported=[]\n',
            "[tools] must be a non-empty table",
        ),
    ],
)
def test_top_level_shape(text, words):
    with pytest.raises(ManifestError, match=__import__("re").escape(words)):
        loads(text)


def test_none_min_and_numeric_wildcards_are_accepted():
    base = (DATA / "valid-minimal.toml").read_text()
    text = base.replace('min_version = "1.0"', 'min_version = "none"', 1)
    assert loads(text).tools["a"].min_version == "none"
    text = base.replace('tested_max = "2.x"', 'tested_max = "14.0 (devel)"', 1)
    text = text.replace('too_new_from = "3"', 'too_new_from = "15"', 1)
    assert loads(text).tools["a"].tested_max == "14.0 (devel)"


def test_series_wildcard_bounds():
    base = (DATA / "valid-minimal.toml").read_text()
    ok = base.replace('min_version = "1.0"', 'min_version = "2.5"', 1)
    assert loads(ok).tools["a"].min_version == "2.5"  # inside the 2.x series
    bad = base.replace('too_new_from = "3"', 'too_new_from = "2.9"', 1)
    with pytest.raises(ManifestError, match="must be above tested_max"):
        loads(bad)


def test_profiles():
    m = load_manifest()
    assert m.profiles["analog"] == ("kicad", "ngspice-nghdl")
    assert set(m.profiles["full"]) == set(m.tools)
    assert set(m.profiles["analog"]) < set(m.profiles["digital"]) < set(m.profiles["full"])
    assert load_manifest(DATA / "valid-minimal.toml").profiles == {}


@pytest.mark.parametrize(
    ("extra", "words"),
    [("profiles = 3\n", "[profiles] must be a table"), ("[profiles]\nx = []\n", "non-empty list")],
)
def test_bad_profiles(extra, words):
    base = (DATA / "valid-minimal.toml").read_text()
    text = base.replace("schema = 0\n", "schema = 0\n" + extra, 1)
    with pytest.raises(ManifestError, match=__import__("re").escape(words)):
        loads(text)


def test_every_tool_names_existing_use_emulating_checks():
    from esimtm import verify

    names = {name for name, _, _ in verify.CHECKS}
    m = load_manifest()
    for tool in m.tools.values():
        listed = tool.get("verify_checks")
        assert listed, f"{tool.name} lists no checks"
        assert set(listed) <= names, (tool.name, listed)
    covered = {c for t in m.tools.values() for c in t.get("verify_checks")}
    assert covered == names  # every check belongs to some tool
