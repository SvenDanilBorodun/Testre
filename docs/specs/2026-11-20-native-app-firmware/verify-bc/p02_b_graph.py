import re, sys
t = open(sys.argv[1], encoding='utf-8').read()
body = {}
for m in re.finditer(r'^#### (B\d\da?) —.*?(?=^#### |\Z)', t, re.S | re.M):
    wp = m.group(1); txt = m.group(0)
    d = re.search(r'\*\*dependsOn\*\* \[([^\]]*)\]', txt)
    body[wp] = sorted(x.strip() for x in d.group(1).split(',') if x.strip()) if d else None
edge_line = re.search(r'Edge list \(authoritative\): (.*?)\. Roots', t, re.S).group(1)
edges = {}
for part in edge_line.split(';'):
    a, b = part.strip().split('←')
    edges[a.strip()] = sorted(x.strip() for x in b.split(','))
print('WPs in body:', len(body), sorted(body))
for wp in sorted(body):
    e = edges.get(wp, [])
    if (body[wp] or []) != e:
        print('MISMATCH', wp, 'body', body[wp], 'edges', e)
# cycle check
import itertools
g = {k: set(v or []) for k, v in body.items()}
seen, stack = set(), set()
def dfs(n):
    if n in stack: raise SystemExit('cycle at %s' % n)
    if n in seen: return
    stack.add(n)
    for x in g.get(n, ()): dfs(x)
    stack.discard(n); seen.add(n)
for n in g: dfs(n)
print('acyclic; roots', sorted(k for k, v in g.items() if not v))
