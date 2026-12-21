import re, sys, os
d = sys.argv[1]
main = open(os.path.join(d, 'SPEC-C-native-app.md'), encoding='utf-8').read()
idx = {}
for line in main.splitlines():
    m = re.match(r'^\| (C\d-[0-9A-Za-z]+) \| (.*?) \| (.*?) \| (.*?) \| (\w+) \| (.*?) \|$', line)
    if m:
        deps = [x.strip() for x in m.group(3).replace('—','').split(',') if x.strip()]
        idx[m.group(1)] = sorted(deps)
apx = {}
for f in ('SPEC-C-appendix-wp-phase4-5.md', 'SPEC-C-appendix-wp-phase6-7.md'):
    t = open(os.path.join(d, f), encoding='utf-8').read()
    for m in re.finditer(r'^## (C\d-[0-9A-Za-z]+) —.*?(?=^## |\Z)', t, re.S | re.M):
        wp = m.group(1); txt = m.group(0)
        dm = re.search(r'\*\*dependsOn\*\* (.*?) ·', txt, re.S)
        if not dm:
            apx[wp] = None; continue
        deps = [x.strip() for x in re.split(r'[,\s]+', dm.group(1).replace('—','')) if re.match(r'C\d-', x.strip())]
        apx[wp] = sorted(deps)
print('index', len(idx), 'appendix', len(apx))
for wp in sorted(set(idx) | set(apx)):
    if idx.get(wp) != apx.get(wp):
        print('DIFF', wp, 'index', idx.get(wp), 'appendix', apx.get(wp))
g = {k: set(v) for k, v in idx.items()}
for k, v in g.items():
    for x in v:
        if x not in g: print('unknown dep', k, x)
seen, stack = set(), []
def dfs(n):
    if n in stack: raise SystemExit('cycle %s' % stack)
    if n in seen: return
    stack.append(n)
    for x in g.get(n, ()): dfs(x)
    stack.pop(); seen.add(n)
for n in g: dfs(n)
anc = set()
def up(n):
    for x in g[n]:
        if x not in anc: anc.add(x); up(x)
up('C7-01')
print('acyclic; ancestors of C7-01:', len(anc))
print('not ancestors:', sorted(set(g) - anc - {'C7-01'}))
