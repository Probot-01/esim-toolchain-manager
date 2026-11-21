# Walkthrough: `src/esimtm/versions.py`

The rules are in `docs/versions-guide.md`. This document follows the code
through three examples, then lists questions you are likely to be asked,
with short answers.

## What the module does, in one paragraph

esimtm has to answer two kinds of question. "Is this tool new enough?"
uses the version a tool prints in its banner (`ngspice-45`, `Verilator
5.020`). `parse_version` pulls that out, and `compare` orders two of them.
"Is this package newer?" uses Debian package versions
(`4.1.0+dfsg-0ubuntu2.1`). `debian_compare` orders those exactly as
`dpkg --compare-versions` does. The two comparisons disagree on purpose in
one place: `9.0.9~ubuntu24.04.1` is *older* than `9.0.9` to dpkg, but the
*same* to `compare`. dpkg orders packages; `compare` orders what a person
would call "the version".

## The pieces

| Function | Job |
|---|---|
| `parse_version(text, regex)` | Search the whole output with the manifest's regex (multi-line mode) and return group 1 as a `Version`, or `UNKNOWN`. Never raises. |
| `_compare_key(v)` | Turn a banner version into `(release numbers, pre-release rank)`. |
| `compare(a, b)` | Pad both release tuples to the same length with zeros, then compare the keys. |
| `_split_debian(v)` | Step 1: `[epoch:]upstream[-revision]` into three parts. |
| `_take(text, digits)` | Cut the leading run of digits (or of non-digits) off a string. |
| `_char_order(c)` | dpkg's character weights: `~` < end of string < letters < everything else. |
| `_compare_text(a, b)` | Compare two non-digit runs character by character. |
| `_compare_part(a, b)` | Alternate non-digit runs and digit runs, left to right. |
| `debian_compare(a, b)` | Epoch, then upstream, then revision. The first difference decides. |

## Example 1: `compare("45.2", "46")` gives -1

This is "is ngspice 45.2 at or past `too_new_from = 46`?"

1. `_compare_key("45.2")`:
   - No `~ubuntu`/`~deb` tag to drop, and no `+`.
   - `_RELEASE` matches `45.2`, so the numbers are `(45, 2)`.
   - Nothing is left after the numbers, so it is a final release: rank `_FINAL = (3, 0)`.
   - The key is `((45, 2), (3, 0))`.
2. `_compare_key("46")` gives `((46,), (3, 0))`.
3. `compare` pads the shorter tuple with zeros: `(46,)` becomes `(46, 0)`.
4. Python compares the tuples left to right. `45 < 46`, so the answer is
   `-1`: 45.2 is older. The classifier therefore does not report TOO_NEW.

Comparing as integers matters. As strings, `"5.020" < "5.028"` happens to
work, but `"9.0.6" < "10.0.0"` is false as a string (`"9" > "1"`) and true as
numbers.

## Example 2: `debian_compare("1:9.0.6-1", "9.0.5")` gives 1

1. **Split** (`_split_debian`):
   - `"1:9.0.6-1"` has a `:`, so the epoch is `1` and the rest is `9.0.6-1`.
     The text after the **last** `-` is the revision `1`; before it is the
     upstream `9.0.6`. The result is `(1, "9.0.6", "1")`.
   - `"9.0.5"` has no `:`, so the epoch is `0`. It has no `-` either, so the
     revision is `"0"`. The result is `(0, "9.0.5", "0")`.
2. **Epochs**: `1 > 0`, so the answer is `1`, and nothing else is looked at.

The epoch exists so a package can restart its numbering (for example, after
upstream changes its scheme) and still sort newer. `2:0.1` is newer than
`1:9.9` for the same reason. If the epochs had been equal, step 3 would
compare `9.0.6` with `9.0.5` the same way Example 3 compares upstreams:
`9 = 9`, `.` = `.`, `0 = 0`, `.` = `.`, `6 > 5`.

## Example 3: `9.0~rc1` against `9.0`

**With `compare`, the answer is -1** (a release candidate is older than the release):

1. `_compare_key("9.0~rc1")`:
   - `_PACKAGING` only drops `~ubuntu`, `~deb` and `~bpo`, so `~rc1` stays.
   - The numbers are `(9, 0)`, and the text left over is `~rc1`.
   - `_PRE` matches it: the separator `~`, the tag `rc`, the number `1`. Its
     rank is `(_PRE_RANK["rc"], 1) = (2, 1)`.
   - The key is `((9, 0), (2, 1))`.
2. `_compare_key("9.0")` gives `((9, 0), (3, 0))`.
3. The numbers are equal, so the ranks decide: `(2, 1) < (3, 0)`, and the answer is `-1`.
   The same happens for `9.0-rc1`, `9.0rc1` and `5.0-beta`. Pre-releases
   order among themselves: alpha `(0, n)` < beta `(1, n)` < rc `(2, n)`.

**With `debian_compare`, the answer is also -1**, for a different reason: the `~` rule.

1. Split: both have epoch 0 and revision `"0"`. The upstreams are `9.0~rc1` and `9.0`.
2. `_compare_part("9.0~rc1", "9.0")` takes runs in turn:

| Turn | Run from a | Run from b | Comparison | Result |
|---|---|---|---|---|
| non-digit | `""` | `""` | equal | go on |
| digit | `9` | `9` | 9 = 9 | go on |
| non-digit | `.` | `.` | same weight | go on |
| digit | `0` | `0` | 0 = 0 | go on |
| non-digit | `~rc` | `""` | first char: `~` weighs -1, the end of b weighs 0 | **-1** |

   `~` is the only character that sorts *before* the end of a string. That
   is why Debian uses it for pre-releases: `1.0~rc1` is older than `1.0`,
   while `1.0a` and `1.0+x` are newer.

## Five questions you are likely to be asked

1. **Why are there two compare functions?**
   They answer different questions. `debian_compare` must match dpkg
   exactly, because apt decides upgrades with dpkg's rules. `compare` reads
   tool banners, where `~ubuntu24.04.1` and `+dfsg` are packaging details,
   not newer or older software. With dpkg's rules, `9.0.9~ubuntu24.04.1`
   would be "below 9.0.9", which is wrong for "is KiCad 9.0.9 installed?".

2. **How do you know `debian_compare` is correct?**
   Two ways. There are 19 hand-picked cases, including epochs, `~~`, `+`,
   leading zeros and Ubuntu rebuild suffixes, each checked against real
   dpkg. And `tests/data/dpkg_pairs.json` holds 5,000 seeded random pairs,
   with near-neighbours such as an added `~`, a `0:` epoch or one digit
   bumped. Their answers came from running `dpkg --compare-versions` inside
   the Ubuntu 24.04 image (`eval/dpkg_differential.py`). The function agrees
   on all 5,000.

3. **Why does `parse_version` search the whole output, not the first line?**
   Because eSim's own doctor reads only the first line, and that is a real
   bug (G1 in `docs/doctor-gaps.md`). GHDL prints its backend
   (`mcode JIT code generator`) on line 3, so the doctor never sees an
   mcode GHDL. With `re.MULTILINE`, a regex starting with `^` still matches
   at the start of any line.

4. **What is `UNKNOWN`, and why not just return `None`?**
   It means "the tool ran, but its version could not be read". That is a
   different state (UNKNOWN_VERSION) from "the tool is missing", which the
   runner reports as rc 127. It is a single falsy object, so `if version:`
   reads naturally. It also can't be confused with a missing value
   somewhere else.

5. **What does `compare` do with text it does not understand, like `14.0 (devel)`?**
   It reads the leading dotted numbers (`14.0`), recognises `alpha`, `beta`,
   `pre` and `rc` as pre-release tags, and ignores anything else after the
   numbers. So `14.0 (devel)` equals `14.0`. That was a deliberate choice: a
   label like `(devel)` cannot be ordered meaningfully, and treating it as
   "older" or "newer" would invent information. Text with no numbers at all
   reads as `0`.

## Running it

```sh
.venv/bin/pytest tests/test_versions.py --cov=esimtm.versions --cov-branch --cov-report=term-missing
```

The `manifest.py` limits check (`min_version <= tested_max < too_new_from`)
and the classifier both use `compare`. In the manifest, `45.x` means "the
whole 45 series".
