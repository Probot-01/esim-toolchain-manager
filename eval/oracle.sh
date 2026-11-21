#!/usr/bin/env bash
# eval/oracle.sh: does eSim actually work on this machine? Ground truth, not opinion.
#
# Runs eSim's real flows headless inside a reference container, as user esim,
# and prints ONE JSON object on stdout:
#   {"simulation": "pass"|"fail", ..., "reasons": {flow: "..."}, "values": {...}}
#
# It never imports or calls esimtm, and it never runs eSim's doctor.
# Leakage rule: inputs come only from eSim's own files, from a pristine copy of
# the pinned eSim tree mounted read-only at /oracle/eSim. Never from our
# fixtures or our own circuits. See eval/README.md for the mounts.
#
# Flows (what each runs, and the eSim code it mirrors):
#   simulation  ngspice resolved like CosimConfig.ngspice_binary() runs two
#               Examples/ netlists in batch mode. Pass = rc 0 and every
#               measured value within 1% of eval/oracle_reference.json (H0).
#   nghdl       (a) ngspice explicitly loads <codemodel dir>/ghdl.cm.
#               (b) eval/oracle_nghdl.py builds nghdl/Example/logic_gates/
#               inverter.vhdl the way the NGHDL GUI does (model files,
#               ghdlserver, ghdl -a/-e -Wl,ghdlserver.o, make, make install).
#               (c) ngspice simulates the inverter; the VHDL server really runs.
#               Pass = all three and the output is inverted.
#   dcosim      eval/oracle_dcosim.py: iverilog + ivlng on eSim's own d_cosim
#               test vehicle. Pass = counts [2,4,6,8,10,12,14].
#   ngveri      eval/oracle_ngveri.py: eSim's maker.ModelGeneration builds
#               library/SubcircuitLibrary/AN1186/d_flop.v through the NgVeri
#               pipeline (verilator, make, ngspice make install). Pass = all ok.
#   kicad       kicad-cli sch export netlist --format kicadxml (as
#               KicadNetlister.generate_netlist) on Examples/Phase_Locked_Loop/
#               PFD/PFD.kicad_sch. Pass = rc 0 and an <export> netlist written.
#   gui         eSim venv python imports PyQt6.QtWidgets/QtSvg/Qsci and
#               frontEnd/Application, then `esim` (the installed launcher)
#               starts offscreen and is still running after 12 s.
#
# Order matters: the flows that only read the install run first. nghdl and ngveri
# run `make install` in the NGHDL release tree, which reinstalls code models and
# could repair a damaged ivlng/ghdl.cm before dcosim sees it.
# Env: ORACLE_FLOWS="simulation nghdl ..." runs a subset.
set -u

P=/oracle/eSim
E=/oracle/eval
W=$(mktemp -d /tmp/oracle.XXXXXX)
RESULTS="$W/results.tsv"
VALUES="$W/values.tsv"
: > "$RESULTS"
: > "$VALUES"
FLOWS=${ORACLE_FLOWS:-"simulation dcosim kicad gui nghdl ngveri"}

result() { printf '%s\t%s\t%s\n' "$1" "$2" "$(printf '%s' "$3" | tr '\t\n' '  ' | cut -c1-300)" >> "$RESULTS"; }

# configparser read of one value (interpolation on, as eSim reads it). Empty if absent.
cfg() {
    python3 - "$1" "$2" "$3" <<'PY' 2>/dev/null
import sys
from configparser import ConfigParser
p = ConfigParser()
try:
    p.read(sys.argv[1])
    print(p.get(sys.argv[2], sys.argv[3]))
except Exception:
    pass
PY
}

# src/maker/CosimConfig.py ngspice_binary(): env -> NGHDL_HOME/install_dir/bin -> PATH -> 'ngspice'
resolve_ngspice() {
    if [ -n "${ESIM_NGSPICE:-}" ] && [ -f "$ESIM_NGSPICE" ]; then echo "$ESIM_NGSPICE"; return; fi
    local home
    home=$(cfg "$HOME/.nghdl/config.ini" NGHDL NGHDL_HOME)
    if [ -n "$home" ] && [ -f "$home/install_dir/bin/ngspice" ]; then
        echo "$home/install_dir/bin/ngspice"; return
    fi
    command -v ngspice || echo ngspice
}

# CosimConfig.ngspice_codemodel_dir(): <realpath prefix>/lib/ngspice
codemodel_dir() {
    local real
    real=$(readlink -f "$(command -v "$1" 2>/dev/null || echo "$1")" 2>/dev/null) || return
    echo "$(dirname "$(dirname "$real")")/lib/ngspice"
}

# Replace an example's .control block with our measurements. The circuit is untouched.
with_control() {   # file "meas lines..."
    sed -i '/^\.control/,/^\.endc/d; /^\.end$/d' "$1"
    printf '.control\nrun\n%b\n.endc\n.end\n' "$2" >> "$1"
}

flow_simulation() {
    local ng d out rc
    ng=$(resolve_ngspice)
    d="$W/sim"; mkdir -p "$d"
    cp -r "$P/Examples/RC" "$P/Examples/Diode_characteristics" "$d/" 2>/dev/null
    with_control "$d/RC/RC.cir.out" 'meas tran rc_v_out_25m find v(out) at=25m\nmeas tran rc_v_out_75m find v(out) at=75m'
    with_control "$d/Diode_characteristics/Diode_characteristics.cir.out" \
        'meas dc diode_i_at_0v8 find i(v_u1) at=0.8\nmeas dc diode_v_out_at_1v find v(out) at=1.0'
    for ex in RC Diode_characteristics; do
        out=$(cd "$d/$ex" && timeout 120 "$ng" -b "$ex.cir.out" 2>&1); rc=$?
        if [ $rc -ne 0 ]; then
            result simulation fail "$ex: $ng -b exited $rc: $(printf '%s' "$out" | grep -v '^$' | tail -2)"
            return
        fi
        printf '%s\n' "$out" | sed -nE 's/^([a-z0-9_]+)[[:space:]]+=[[:space:]]+([-+0-9.eE]+).*/\1\t\2/p' >> "$VALUES"
    done
    local verdict
    verdict=$(python3 - "$VALUES" "$E/oracle_reference.json" "${ORACLE_RECORD:-}" <<'PY'
import json, sys
vals = dict(l.rstrip("\n").split("\t") for l in open(sys.argv[1]) if "\t" in l)
vals = {k: float(v) for k, v in vals.items()}
want = ["rc_v_out_25m", "rc_v_out_75m", "diode_i_at_0v8", "diode_v_out_at_1v"]
missing = [k for k in want if k not in vals]
if missing:
    print("fail\tno value for " + ", ".join(missing)); sys.exit()
if sys.argv[3]:
    print("pass\trecord mode (values not compared)"); sys.exit()
try:
    ref = json.load(open(sys.argv[2]))["simulation"]
except Exception as exc:
    print(f"fail\tno reference ({exc})"); sys.exit()
bad = [f"{k}={vals[k]:.6g} (ref {ref[k]:.6g})" for k in want
       if abs(vals[k] - ref[k]) > 0.01 * abs(ref[k]) + 1e-12]
print(("fail\t" + "; ".join(bad)) if bad else "pass\t4 values within 1% of H0")
PY
)
    result simulation "${verdict%%$'\t'*}" "${verdict#*$'\t'}"
}

flow_nghdl() {
    local ng cm out rc d
    ng=$(resolve_ngspice)
    cm=$(codemodel_dir "$ng")
    d="$W/nghdl"; mkdir -p "$d"
    # (a) explicit code-model load of the installed ghdl.cm
    printf '* load ghdl.cm\nv1 a 0 1\nr1 a 0 1k\n.control\ncodemodel %s/ghdl.cm\nop\n.endc\n.end\n' "$cm" > "$d/load.cir"
    out=$(cd "$d" && timeout 60 "$ng" -b load.cir 2>&1); rc=$?
    if [ $rc -ne 0 ] || printf '%s' "$out" | grep -qiE 'error.*ghdl\.cm|ghdl\.cm.*(error|cannot|not found|no such)|library .*ghdl\.cm'; then
        result nghdl fail "codemodel load of $cm/ghdl.cm failed (rc $rc): $(printf '%s' "$out" | grep -iE 'error|ghdl' | head -2)"
        return
    fi
    # (b) build a model the way the NGHDL GUI does
    out=$(timeout 900 python3 "$E/oracle_nghdl.py" "$P/nghdl/Example/logic_gates/inverter.vhdl" "$d/build" 2>&1); rc=$?
    if [ $rc -ne 0 ]; then
        result nghdl fail "model build failed at $(printf '%s' "$out" | grep -E '^STEP .* rc=[1-9]' | tail -1): $(printf '%s' "$out" | grep -v '^STEP' | tail -2)"
        return
    fi
    # (c) simulate it: ngspice starts the VHDL testbench server through the model's INIT
    cat > "$d/inv.cir" <<'CIR'
* nghdl inverter (nghdl/Example/logic_gates/inverter.vhdl)
v1 ain 0 pulse(0 5 0 1u 1u 5m 10m)
aadc [ain] [i_d] adcb
a1 [i_d] [o_d] u1
adac [o_d] [yout] dacb
.model adcb adc_bridge(in_low=1.0 in_high=2.0)
.model dacb dac_bridge(out_low=0 out_high=5 out_undef=0.5)
.model u1 inverter
.control
tran 100u 20m
meas tran y_when_in_high find v(yout) at=2.5m
meas tran y_when_in_low find v(yout) at=7.5m
.endc
.end
CIR
    out=$(cd "$d" && timeout 120 "$ng" -b inv.cir 2>&1); rc=$?
    local hi lo
    lo=$(printf '%s' "$out" | sed -nE 's/^y_when_in_high[[:space:]]+=[[:space:]]+([-+0-9.eE]+).*/\1/p')
    hi=$(printf '%s' "$out" | sed -nE 's/^y_when_in_low[[:space:]]+=[[:space:]]+([-+0-9.eE]+).*/\1/p')
    if [ $rc -ne 0 ] || [ -z "$lo" ] || [ -z "$hi" ]; then
        result nghdl fail "inverter simulation rc=$rc: $(printf '%s' "$out" | grep -iE 'error|fail' | head -2)"
        return
    fi
    if python3 -c "import sys; sys.exit(0 if float('$lo') < 0.5 and float('$hi') > 4.5 else 1)"; then
        result nghdl pass "ghdl.cm loads; model built (ghdl -e -Wl,ghdlserver.o, make install); VHDL inverter simulated: out=$lo V / $hi V"
    else
        result nghdl fail "inverter output wrong: in high -> $lo V, in low -> $hi V"
    fi
}

flow_dcosim() {
    local out rc
    out=$(timeout 600 python3 "$E/oracle_dcosim.py" "$P" "$W/dcosim" "$(running_tree)" 2>&1); rc=$?
    if [ $rc -eq 0 ]; then
        result dcosim pass "iverilog + ivlng: $(printf '%s' "$out" | grep ^COUNTS)"
    else
        result dcosim fail "$(printf '%s' "$out" | grep -E 'fail|Error|Traceback' | tail -1)"
    fi
}

# The eSim tree the user actually runs: the one /usr/bin/esim launches
# (install-eSim.sh createDesktopStartScript). eSim takes its own resources from
# the RUNNING code, not from ~/.esim/config.ini eSim_HOME (src/maker/Appconfig.py:9-17;
# src/configuration/paths.py:13 anchors on __file__), so the oracle does the same.
running_tree() {
    local app
    app=$(grep -oE '"[^"]*/src/frontEnd/Application.py"' /usr/bin/esim 2>/dev/null | tr -d '"')
    [ -n "$app" ] && dirname "$(dirname "$(dirname "$app")")"
}

flow_ngveri() {
    local esim_home py out rc
    esim_home=$(running_tree)
    py="$HOME/.esim/env/bin/python3"
    if [ -z "$esim_home" ] || [ ! -d "$esim_home/src" ]; then
        result ngveri fail "no runnable eSim tree behind /usr/bin/esim ('${esim_home}')"
        return
    fi
    out=$(cd "$W" && timeout 900 "$py" "$E/oracle_ngveri.py" "$esim_home" \
          "$P/library/SubcircuitLibrary/AN1186/d_flop.v" 2>&1); rc=$?
    if [ $rc -eq 0 ]; then
        result ngveri pass "NgVeri pipeline built d_flop (verilator, make, ngspice make install)"
    else
        result ngveri fail "$(printf '%s' "$out" | grep -E '^STEP .*fail' | tail -1) | $(printf '%s' "$out" | grep -vE '^STEP' | grep -iE 'error|not found' | tail -1)"
    fi
}

flow_kicad() {
    local cli d out rc
    cli=${ESIM_KICAD_CLI:-$(command -v kicad-cli)}
    if [ -z "$cli" ]; then result kicad fail "kicad-cli not found"; return; fi
    d="$W/kicad"; mkdir -p "$d"
    cp -r "$P/Examples/Phase_Locked_Loop/PFD" "$d/"
    out=$(cd "$d/PFD" && timeout 180 "$cli" sch export netlist --format kicadxml \
          -o PFD.netlist.xml PFD.kicad_sch 2>&1); rc=$?
    if [ $rc -eq 0 ] && grep -q '<export' "$d/PFD/PFD.netlist.xml" 2>/dev/null; then
        result kicad pass "$("$cli" version 2>/dev/null | head -1): PFD.kicad_sch -> kicadxml netlist ($(wc -c < "$d/PFD/PFD.netlist.xml") bytes)"
    else
        result kicad fail "kicad-cli rc=$rc: $(printf '%s' "$out" | tail -2)"
    fi
}

flow_gui() {
    local py app out rc
    py="$HOME/.esim/env/bin/python3"
    app=$(grep -oE '"[^"]*/src/frontEnd/Application.py"' /usr/bin/esim 2>/dev/null | tr -d '"')
    if [ -z "$app" ]; then result gui fail "launcher /usr/bin/esim missing or unreadable"; return; fi
    out=$(cd "$W" && QT_QPA_PLATFORM=offscreen timeout 60 "$py" -c "
import sys; sys.path.insert(0, '$(dirname "$app")')
import PyQt6.QtWidgets, PyQt6.QtSvg, PyQt6.Qsci
import Application
" 2>&1); rc=$?
    if [ $rc -ne 0 ]; then
        result gui fail "imports failed: $(printf '%s' "$out" | grep -E 'Error' | tail -1)"
        return
    fi
    (cd "$W" && QT_QPA_PLATFORM=offscreen timeout 12 esim > "$W/gui.log" 2>&1); rc=$?
    if [ $rc -eq 124 ]; then
        result gui pass "imports ok; esim ran offscreen for 12 s"
    else
        result gui fail "esim exited early (rc $rc): $(grep -E 'Error|error' "$W/gui.log" | tail -1)"
    fi
}

for f in $FLOWS; do "flow_$f"; done

python3 - "$RESULTS" "$VALUES" <<'PY'
import json, sys
res, reasons = {}, {}
for line in open(sys.argv[1]):
    flow, status, reason = line.rstrip("\n").split("\t", 2)
    res[flow], reasons[flow] = status, reason
vals = {}
for line in open(sys.argv[2]):
    if "\t" in line:
        k, v = line.rstrip("\n").split("\t")
        vals[k] = float(v)
res["reasons"], res["values"] = reasons, vals
print(json.dumps(res, sort_keys=False))
PY
