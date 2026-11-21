# Writing `esimtm.versions`: a guide

`src/esimtm/versions.py` is yours to write (decision D4). The interface is
already there with docstrings and `NotImplementedError` bodies, so other
modules can import it. `tests/test_versions.py` is the specification. It is
marked xfail for the whole module, so the suite stays green until you're
done.

```sh
.venv/bin/pytest tests/test_versions.py -rxX     # XFAIL = not yet, XPASS = working
```

When everything shows XPASS, delete the `pytestmark = pytest.mark.xfail(...)`
line at the top of the test file. From then on, a regression fails the build.
Then switch `manifest.py`'s temporary numeric compare over to `compare()`
(look for `_numeric_key` there).

The plan's target is 95%+ branch coverage of this module:

```sh
.venv/bin/pytest tests/test_versions.py --cov=esimtm.versions --cov-branch --cov-report=term-missing
```

## What is already defined (keep it)

- `Version(text)`: a frozen dataclass. `text` is exactly what the regex
  captured. Equality is by `text`, which is what the tests compare.
- `UNKNOWN`: the single "present, but its version could not be read"
  value. It is falsy (`if v:` means "known") and its repr is `UNKNOWN`. It
  is different from "tool missing". Missing is decided by the runner's
  rc 127, not here.

## `parse_version(text, regex) -> Version | UNKNOWN`

The manifest gives each tool a regex whose group 1 is the version. The text
is the tool's stdout and stderr joined: `vvp -V` prints only on stderr.

1. `None` or empty text: `UNKNOWN`.
2. Search the **whole** text with the regex in multi-line mode (so `^`
   matches at each line start, as the manifest header says). Don't look only
   at the first line. That's exactly the eSim doctor bug G1
   (`docs/doctor-gaps.md`).
3. No match, or an empty group 1: `UNKNOWN`.
4. Otherwise: `Version(group 1)`.

It must never raise for any text: garbage, 10,000 characters, replacement
characters from badly encoded output.

## `compare(a, b) -> -1 | 0 | 1`: versions as tools print them

This is for banners (`ngspice-45.2`, `Verilator 5.020`), not for package
versions. The rules:

| Rule | Examples (all in the tests) |
|---|---|
| Split into dotted numeric components, compared **as integers** | 5.020 < 5.028, 9.0.6 < 10.0.0, 1.10 > 1.9 |
| Missing trailing components count as 0 | 9.0 == 9.0.0, 45 == 45.0 |
| `+...` is build metadata: ignored | 4.1.0+dfsg == 4.1.0 |
| `~ubuntu...` is a packaging tag: ignored | 9.0.9~ubuntu24.04.1 == 9.0.9 |
| A pre-release sorts **before** its release | 9.0~rc1 < 9.0, 9.0-rc1 < 9.0, 9.0rc1 < 9.0, 5.0-beta < 5.0 |
| Pre-releases order among themselves | 9.0~rc1 < 9.0~rc2 < 9.0 |

The suite also checks antisymmetry: `compare(b, a) == -compare(a, b)` for
every row.

Things to decide (and say in a docstring): what counts as a pre-release tag
(the tests use `rc`, `alpha`, `beta`, with or without `~`/`-`), and how
`alpha < beta < rc` should order if you support all three.

## `debian_compare(a, b) -> -1 | 0 | 1`: exactly like dpkg

This one has a precise spec:
[Debian Policy §5.6.12 "Version"](https://www.debian.org/doc/debian-policy/ch-controlfields.html#version).
The algorithm in plain steps:

1. **Split** each version into `epoch`, `upstream` and `revision`:
   `[epoch:]upstream[-revision]`. The epoch is everything before the first
   `:`, if there is one. The revision is everything after the **last** `-`,
   if there is one. A missing epoch means `0`, a missing revision means
   `"0"` (that's why `1.0 == 1.0-0` and `0:1.0 == 1.0`).
2. **Compare epochs** as integers (`2:0.1 > 1:9.9`). If they differ, stop.
3. **Compare upstreams** with the string algorithm below. If they differ,
   stop.
4. **Compare revisions** with the same string algorithm.

The string algorithm compares two strings left to right, alternating between
two kinds of chunk:

- a **non-digit chunk** (the longest run of non-digits, possibly empty),
  compared character by character with a special order:
  `~` comes before *everything*, even the end of the string. Then the end of
  the string. Then letters (in ASCII order). Then every other character
  (`+`, `.`, `-` …) in ASCII order. So `1.0~ < 1.0` and `1.0a < 1.0+`.
- then a **digit chunk** (the longest run of digits), compared as a
  **number**. An empty digit chunk counts as 0, and leading zeros don't
  matter (`007 == 7`, `1.01 == 1.1`).

Repeat until both strings are used up. The first chunk that differs decides.

## Edge cases the tests pin down

- `1.0~~ < 1.0~ < 1.0`: each extra `~` sorts earlier.
- `9.0.9~ubuntu24.04.1 < 9.0.9` for **dpkg**, but `== 9.0.9` for
  `compare()`. The two functions disagree here on purpose: dpkg orders
  packages, `compare()` orders what a user would call "the version".
- Ubuntu rebuild suffixes: `12.0-2build2 < 12.0-3`, `1.0-1 < 1.0-1ubuntu1`.
- Real package versions from our fixtures appear in the table too, e.g.
  `42+ds-3build1 < 45.2+ds-1`, `4.1.0+dfsg-0ubuntu2.1 > 4.1.0+dfsg-0ubuntu2`.
- All 19 `DEBIAN` rows in the test file were checked against real dpkg
  1.22.6 in `esimtm/empty-24.04:d86c189` on 2026-11-21.

## The differential test

`test_debian_compare_agrees_with_real_dpkg` checks your function against
`tests/data/dpkg_pairs.json`: 5,000 seeded random pairs plus near-neighbours
(an added `~`, an `0:` epoch, leading zeros, one digit bumped). Their
expected answers came from real `dpkg --compare-versions` (dpkg 1.22.6ubuntu6.6):
2,291 less-than, 488 equal, 2,221 greater-than. It must agree on 100%. When it
fails, it prints the first five disagreements, and each is a one-line repro.

To regenerate (needs Docker and the images):

```sh
python3 eval/dpkg_differential.py            # --count, --seed to change the mix
```

## Where it plugs in

`manifest.py` uses a small internal numeric compare for its `min <= max`
check until this module lands. After that it should call `compare()`.
Probes (Phase 3) call `parse_version` with each tool's
`version_regex`, then `compare` against `min_version` / `tested_max` /
`too_new_from`. Package-level checks use `debian_compare`.
