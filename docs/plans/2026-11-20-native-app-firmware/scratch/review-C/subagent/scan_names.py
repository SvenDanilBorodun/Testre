import os, re, sys, collections
root = sys.argv[1]
lit = re.compile(r"""(['"`])(/[A-Za-z_][A-Za-z0-9_]*(?:/[A-Za-z0-9_]+)*)\1""")
typ = re.compile(r"""(['"`])([a-z_]+/(?:srv|msg)/[A-Za-z0-9_]+|[a-z_]+_msgs/[A-Za-z0-9_]+|std_srvs/[A-Za-z]+)\1""")
names = collections.defaultdict(list)
types = collections.defaultdict(list)
for dp, dn, fn in os.walk(root):
    if '__tests__' in dp: continue
    for f in fn:
        if not (f.endswith('.js') or f.endswith('.jsx')): continue
        if '.test.' in f: continue
        p = os.path.join(dp, f)
        for i, line in enumerate(open(p, encoding='utf-8'), 1):
            for m in lit.finditer(line):
                names[m.group(2)].append(f"{os.path.relpath(p, root)}:{i}")
            for m in typ.finditer(line):
                types[m.group(2)].append(f"{os.path.relpath(p, root)}:{i}")
for k in sorted(names):
    print("NAME", k, len(names[k]), names[k][:4])
for k in sorted(types):
    print("TYPE", k, len(types[k]), types[k][:3])
