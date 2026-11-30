"""Gravity torque duty of the V1 at HOME and over random poses (architect B probe).

Uses the driver's own pure model feetech_geometry.limp_gravity_torques (URDF masses).
Stall torques at 12 V are vendor figures (report 02 §3.5): STS3250 4.90 N m (j2, j3), STS3215 2.94 N m (j4).
"""
import random
import sys
sys.path.insert(0, sys.argv[1])
import feetech_geometry as fg

STALL = {2: 4.90, 3: 4.90, 4: 2.94}
HOME = (0.0, 0.64, 0.64, 0.0, 0.0)
OBS = (0.0, 0.10, 2.20, -1.61, 0.0)
for name, q in (('HOME', HOME), ('observe', OBS)):
    t = fg.limp_gravity_torques(q)
    print(name, 'tau2..4 N m =', [round(x, 3) for x in t],
          'duty =', [f'{abs(x)/STALL[j]*100:.0f}%' for j, x in zip((2, 3, 4), t)])

limits = ((-1.5708, 1.5708), (0.0, 3.1416), (0.0, 3.1416), (-1.9198, 1.9198), (-1.5708, 1.5708))
random.seed(7)
mx = {2: 0.0, 3: 0.0, 4: 0.0}
over50 = 0
n = 0
for _ in range(200000):
    q = [random.uniform(lo, hi) for lo, hi in limits]
    z = fg.lowest_z(q)
    if z is None or z < 0.0:
        continue  # keep above-table poses only
    t = fg.limp_gravity_torques(q)
    n += 1
    d2 = abs(t[0]) / STALL[2]
    over50 += d2 >= 0.5
    for j, x in zip((2, 3, 4), t):
        mx[j] = max(mx[j], abs(x) / STALL[j])
print('above-table samples', n, 'max duty', {j: f'{v*100:.0f}%' for j, v in mx.items()},
      'j2 >= 50 %:', f'{over50/n*100:.1f}%')
