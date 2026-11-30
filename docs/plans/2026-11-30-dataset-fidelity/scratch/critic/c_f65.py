"""Critic probe: the REAL Communicator._pick_synced_camera_msgs (extracted by AST from the repo
file, executed unmodified) under (A) the architect's trial with its base phase really randomised,
(B) a time-continuous run: two free-running cameras, ticks at 30 Hz, rings fed in arrival order."""
import ast, math, random, statistics as st
from collections import deque
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

SRC = ('/Users/svenborodun/Desktop/eduboticscode/Testre/physical_ai_tools/physical_ai_server/'
       'physical_ai_server/communication/communicator.py')
tree = ast.parse(open(SRC).read())
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Communicator')
keep = [n for n in cls.body if (isinstance(n, ast.FunctionDef) and n.name == '_pick_synced_camera_msgs')
        or (isinstance(n, ast.Assign) and any(getattr(t, 'id', '').startswith('_CAMERA_SYNC') for t in n.targets))]
mod = ast.Module(body=[ast.ClassDef(name='C', bases=[], keywords=[], body=keep, decorator_list=[], type_params=[])],
                 type_ignores=[])
ast.fix_missing_locations(mod)
ns = {'Dict': Dict, 'Any': Any, 'List': List, 'Optional': Optional, 'Tuple': Tuple}
exec(compile(mod, 'communicator_extract', 'exec'), ns)
C = ns['C']
print('extracted:', [getattr(n, 'name', None) or n.targets[0].id for n in keep], C._CAMERA_SYNC_SLOP_NS, C._CAMERA_SYNC_HISTORY)
T = 1 / 30


def trial(rng, off, sd, q, random_base):
    c = C()
    c.camera_topic_msgs, c._camera_recent_msgs = {}, {}
    base = 1_760_000_000.0 + (rng.random() if random_base else 0.0)
    for n, ph in (('gripper', 0.0), ('scene', off)):
        ring = deque(maxlen=8)
        for k in range(8):
            s = base + ph + k * T + rng.gauss(0, sd)
            if q:
                s = (s // q) * q
            ring.append((int(s * 1e9), SimpleNamespace(k=k)))
        c._camera_recent_msgs[n] = ring
        c.camera_topic_msgs[n] = ring[-1][1]
    got = c._pick_synced_camera_msgs()
    return max(7 - got[n].k for n in ('gripper', 'scene'))


print('\n(A) the architect\'s trial; base phase fixed (as run: `rng.random() * 0`) vs really random')
for off, sd, q in ((0.0135, 0.002, 0), (0.0165, 0.002, 0), (0.007, 0.0005, 0.015625),
                   (0.012, 0.0005, 0.015625), (0.007, 0.0005, 0.001)):
    for rb in (False, True):
        rng = random.Random(3)
        ages = [trial(rng, off, sd, q, rb) for _ in range(4000)]
        print(f'  offset {1000*off:5.1f} ms jitter {1000*sd:3.1f} q {1000*q:6.3f} base {"random" if rb else "fixed ":6s}:'
              f' not newest {100*sum(a > 0 for a in ages)/len(ages):5.1f} %  mean walk-back {st.mean(ages)*33.3:6.1f} ms max {max(ages)*33.3:4.0f} ms')

print('\n(A2) the offset averaged over a uniform phase (two free-running cameras), base random')
for sd, q in ((0.002, 0), (0.0005, 0.015625), (0.0005, 0.001), (0.0005, 0.0005)):
    rng = random.Random(5)
    ages = [trial(rng, rng.random() * T, sd, q, True) for _ in range(8000)]
    print(f'  jitter {1000*sd:3.1f} q {1000*q:6.3f}: not newest {100*sum(a > 0 for a in ages)/len(ages):5.1f} %'
          f'  mean walk-back {st.mean(ages)*33.3:6.1f} ms max {max(ages)*33.3:4.0f} ms')


def continuous(seed, q, sd, dur=60.0, hz=(30.0, 29.97), pipe=0.060, xport=0.012):
    rng = random.Random(seed)
    ev = []
    for n, h in zip(('gripper', 'scene'), hz):
        h *= 1 + rng.uniform(-0.002, 0.002)
        t = rng.random() / h
        i = 0
        while t < dur:
            a = t + pipe + abs(rng.gauss(0, 0.0015))
            s = 1_760_000_000.0 + a + rng.gauss(0, sd)
            if q:
                s = math.floor(s / q) * q
            r = a + xport + rng.expovariate(1 / 0.003)
            ev.append((r, n, int(s * 1e9), i))
            t += 1 / h
            i += 1
    ev.sort()
    c = C()
    c.camera_topic_msgs = {'gripper': None, 'scene': None}
    c._camera_recent_msgs = {}
    ei = 0
    tick = 1.0 + rng.random() * T
    walked, n, back = 0, 0, []
    while tick < dur:
        while ei < len(ev) and ev[ei][0] <= tick:
            r, name, s_ns, i = ev[ei]
            ei += 1
            msg = SimpleNamespace(i=i, r=r)
            c.camera_topic_msgs[name] = msg
            c._camera_recent_msgs.setdefault(name, deque(maxlen=8)).append((s_ns, msg))
        if all(v is not None for v in c.camera_topic_msgs.values()):
            got = c._pick_synced_camera_msgs()
            n += 1
            b = max(c.camera_topic_msgs[k].i - got[k].i for k in got)
            if b > 0:
                walked += 1
            back.append(b)
        tick += T + abs(rng.gauss(0, 0.002))
    return walked / n, st.mean(back) * 33.3, max(back) * 33.3


print('\n(B) time-continuous, 2 cams 30/29.97 Hz (+-0.2 %), 60 s x 12 seeds, ticks 30 Hz')
for sd, q, label in ((0.0, 0, 'exact stamps'), (0.0, 0.001, 'stamps q 1 ms'), (0.0, 0.015625, 'stamps q 15.625 ms'),
                     (0.002, 0, 'stamp noise 2 ms')):
    rs = [continuous(100 + s, q, sd) for s in range(12)]
    print(f'  {label:20s}: not newest {100*st.mean(r[0] for r in rs):5.1f} % (seed min {100*min(r[0] for r in rs):4.1f} max {100*max(r[0] for r in rs):4.1f})'
          f'  mean walk-back {st.mean(r[1] for r in rs):5.1f} ms  max {max(r[2] for r in rs):4.0f} ms')
