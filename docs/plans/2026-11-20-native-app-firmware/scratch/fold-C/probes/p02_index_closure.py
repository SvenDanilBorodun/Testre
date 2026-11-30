"""Fold-C probe P-F2 (F-4): the dependency closure of the work-package index.

Reads the index table of SPEC-C-native-app.md §4.2 (rows `| C<phase>-<id> | title | dependsOn | gates | risk | proof |`),
computes the ancestors of C7-01 and checks the rule of F-4:
  every package is an ancestor of C7-01 (or C7-01 itself), or is on the stated exclusion list below.
Also checks: every dependsOn id exists; the graph has no cycle; the appendices declare the same
dependsOn per package as the index (text match on the '- **dependsOn**' line).
Exit code 0 = the rule holds.  Usage: python3 p02_index_closure.py [--exclusions-from-spec]
"""
import pathlib, re, sys

PLAN = pathlib.Path(__file__).resolve().parents[3]
MAIN = PLAN / 'SPEC-C-native-app.md'
APPX = [PLAN / 'SPEC-C-appendix-wp-phase4-5.md', PLAN / 'SPEC-C-appendix-wp-phase6-7.md']
ID = re.compile(r'C[4-7]-(?:0R|\d\d[a-z]?)')

def index():
    rows = {}
    for line in MAIN.read_text(encoding='utf-8').splitlines():
        m = re.match(r'\|\s*(C[4-7]-(?:0R|\d\d[a-z]?))\s*\|([^|]*)\|([^|]*)\|', line)
        if m and m.group(1) not in rows:
            rows[m.group(1)] = (m.group(2).strip(), sorted(set(ID.findall(m.group(3)))))
    return rows

def exclusions():
    """The stated exclusion list: the line in §4.2 that starts with '**Not ancestors of C7-01, by rule:**'."""
    text = MAIN.read_text(encoding='utf-8')
    m = re.search(r'\*\*Not ancestors of C7-01, by rule:\*\*((?:.+\n)+?)\n', text)
    return sorted(set(ID.findall(m.group(1)))) if m else None

def appendix_deps():
    out = {}
    for f in APPX:
        text = f.read_text(encoding='utf-8')
        heads = list(re.finditer(r'^## (C[4-7]-(?:0R|\d\d[a-z]?)) ', text, flags=re.M))
        for i, h in enumerate(heads):
            body = text[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
            m = re.search(r'^- \*\*dependsOn\*\*(.*?)(?:·\s*\*\*externalGates\*\*|\n- \*\*|\Z)', body, flags=re.M | re.S)
            if m:
                out[h.group(1)] = sorted(set(ID.findall(m.group(1))))
    return out

rows = index()
deps = {k: v[1] for k, v in rows.items()}
bad = [(k, d) for k, ds in deps.items() for d in ds if d not in deps]
def anc(n, seen=None):
    seen = set() if seen is None else seen
    for d in deps[n]:
        if d not in seen:
            seen.add(d); anc(d, seen)
    return seen
cyc = [k for k in deps if k in anc(k)]
a = anc('C7-01')
outside = sorted(k for k in deps if k != 'C7-01' and k not in a)
ex = exclusions()
print('packages in the index:', len(deps))
print('unknown dependsOn ids:', bad)
print('cycles:', cyc)
print('ancestors of C7-01 (%d):' % len(a), ' '.join(sorted(a)))
print('NOT ancestors of C7-01 (%d):' % len(outside), ' '.join(outside))
print('stated exclusion list:', ex)
ad = appendix_deps()
mism = sorted((k, deps[k], ad.get(k)) for k in deps if ad.get(k) != deps[k])
extra = sorted(k for k in ad if k not in deps and ad[k])
print('appendix packages with dependsOn that are not in the index:', extra)
print('index vs appendix dependsOn mismatches:', mism)
ok = not bad and not cyc and ex is not None and outside == ex and not mism
print('F-4 RULE HOLDS' if ok else 'F-4 RULE VIOLATED')
sys.exit(0 if ok else 1)
