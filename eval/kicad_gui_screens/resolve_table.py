import glob, os, re, sys
t = sorted(glob.glob(os.path.expanduser("~/.config/kicad/*/sym-lib-table")))
print("tables:", t)
if not t:
    sys.exit()
text = open(t[-1]).read()
rows = re.findall(r'\(lib \(name "([^"]*)"\)\(type "([^"]*)"\)\(uri "([^"]*)"\)', text)
var = {"KICAD6_SYMBOL_DIR": "/usr/share/kicad/symbols", "KICAD9_SYMBOL_DIR": "/usr/share/kicad/symbols"}
missing, kinds = [], {}
for name, typ, uri in rows:
    p = re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m.group(1), var.get(m.group(1), m.group(0))), uri)
    kinds[typ] = kinds.get(typ, 0) + 1
    if not os.path.exists(p):
        missing.append((name, typ, p))
print("rows", len(rows), kinds)
print("missing", len(missing))
for m in missing[:30]:
    print("  ", m)
print("esim rows:", [(n, u) for n, ty, u in rows if n.startswith("eSim") or "esim" in u.lower()][:40])
