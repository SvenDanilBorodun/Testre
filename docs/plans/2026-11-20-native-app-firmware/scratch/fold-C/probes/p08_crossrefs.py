"""Cross-reference check over the seven SPEC-C files (read-only)."""
import re, pathlib
names = ['SPEC-C-native-app.md','SPEC-C-appendix-compat-runtime.md','SPEC-C-appendix-tower-kit.md',
         'SPEC-C-appendix-invariants.md','SPEC-C-appendix-system-api.md',
         'SPEC-C-appendix-wp-phase4-5.md','SPEC-C-appendix-wp-phase6-7.md']
T = {n: pathlib.Path(n).read_text(encoding='utf-8') for n in names}
main = T['SPEC-C-native-app.md']
allt = '\n'.join(T.values())

# packages
pk = set()
for n in ('SPEC-C-appendix-wp-phase4-5.md','SPEC-C-appendix-wp-phase6-7.md'):
    pk |= set(re.findall(r'^## (C[4-7]-\d\d?[A-Za-z0-9]*) ', T[n], flags=re.M))
ment = set(re.findall(r'\bC[4-7]-(?:0R|\d\d[a-c]?)\b', allt))
print('packages defined:', len(pk), '| mentioned but undefined:', sorted(ment - pk))

# probes
pdef = set(re.findall(r'^\| (P\d+)\b', main, flags=re.M))
pref = set(re.findall(r'\bP(\d+)\b', allt))
pref = {'P'+x for x in pref}
print('probes defined:', len(pdef), '| referenced but undefined:', sorted(pref - pdef, key=lambda s:int(s[1:])))

# gates
gt = re.search(r'### 4\.1.*?### 4\.2', main, flags=re.S).group(0)
gdef = set(re.findall(r'`([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)`', gt))
used = set()
for n in ('SPEC-C-appendix-wp-phase4-5.md','SPEC-C-appendix-wp-phase6-7.md'):
    for m in re.finditer(r'\*\*externalGates\*\*([^\n]*(?:\n  [^\n]*)*)', T[n]):
        used |= set(re.findall(r'`([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)`', m.group(1)))
idx = re.search(r'### 4\.2.*?## 5\.', main, flags=re.S).group(0)
used |= set(re.findall(r'`([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)`', idx))
print('gates defined:', len(gdef), '| used but undefined:', sorted(used - gdef))

# RC rows
rcdef = set(re.findall(r'^\| (RC-\d+) ', T['SPEC-C-appendix-system-api.md'], flags=re.M))
rcref = set(re.findall(r'\bRC-\d+\b', allt))
print('RC defined:', sorted(rcdef, key=lambda s:int(s[3:])), '| undefined refs:', sorted(rcref - rcdef))

# K, M rows
for pre in ('K','M'):
    de = set(re.findall(r'^\| (%s\d+)\b' % pre, main, flags=re.M))
    re_ = set(re.findall(r'\b(%s\d+)\b' % pre, main))
    print(pre, 'defined', len(de), '| undefined refs in main:', sorted(re_ - de, key=lambda s:int(s[1:])))

# Appendix section refs
a4 = set(re.findall(r'^##+ (B\d(?:\.\d)?)\b', T['SPEC-C-appendix-system-api.md'], flags=re.M))
a1 = set(re.findall(r'^##+ (A\d)\b', T['SPEC-C-appendix-compat-runtime.md'], flags=re.M))
a2 = set(re.findall(r'^\| (T\d+) ', T['SPEC-C-appendix-tower-kit.md'], flags=re.M))
a3 = set(re.findall(r'^##+ (C\d)\b', T['SPEC-C-appendix-invariants.md'], flags=re.M))
r4 = set(re.findall(r'Appendix 4,? (B\d(?:\.\d)?)', allt)); print('App4 sections', sorted(a4), '| undefined:', sorted(r4 - a4))
r1 = set(re.findall(r'Appendix 1,? (A\d)', allt)); print('App1 sections', sorted(a1), '| undefined:', sorted(r1 - a1))
r2 = set(re.findall(r'Appendix 2,? (T\d+)', allt)); print('App2 rows', len(a2), '| undefined:', sorted(r2 - a2))
# main § refs
secs = set(re.findall(r'^## (\d+)\.', main, flags=re.M)) | set(re.findall(r'^### (\d+\.\d+)', main, flags=re.M))
refs = set(re.findall(r'(?:main file(?:\'s)? |^|[\s(;,])§(\d+(?:\.\d+)?)(?![\d.]*\d? of|\.\d)', main))
print('main sections:', sorted(secs, key=lambda s:[int(x) for x in s.split(".")]))
bad = sorted(x for x in refs if x not in secs)
print('§ refs in main not a main heading (may be PLAN/spec-B refs):', bad)
# R rows of App1
rdef = set(re.findall(r'^\| (R\d+)\b', T['SPEC-C-appendix-compat-runtime.md'], flags=re.M))
print('App1 R rows:', sorted(rdef, key=lambda s:int(s[1:])))
# requirement rows R-n in main §3.2
rq = set(re.findall(r'^\| (R-\d+)\b', main, flags=re.M)); rr = set(re.findall(r'\bR-(\d+)\b', allt)); rr={'R-'+x for x in rr}
print('R-n defined:', len(rq), '| undefined refs:', sorted(rr - rq))
