"""Review-B: independent re-derivation of P8/P9 (wrong-way vectors + mutant), the edge rule, the clamp,
and the input-domain question (out-of-register present ticks)."""
import os, subprocess, sys, tempfile
from drv_load import NS
ww, edge, r2c, r2t = NS['wrong_way_joints'], NS['edge_parked_joints'], NS['rad_to_command_tick'], NS['rad_to_tick']
print('defaults: edge', NS['EDGE_REFUSE_MARGIN_TICKS'], 'abort', NS['TORQUE_ABORT_ERROR_TICKS'], 'goal margin',
      NS['GOAL_EDGE_MARGIN_TICKS'], 'ceiling', NS['_GOAL_EDGE_MARGIN_MAX_TICKS'], 'band', NS['BOOT_POSITION_TOLERANCE_TICKS'])
# edge boundaries
m = 40
ref = [t for t in range(4096) if edge({1: t}, margin=m)]
print('edge margin 40 refuses ticks <=', max(t for t in ref if t < 2048), 'and >=', min(t for t in ref if t > 2048), 'count', len(ref))
print('edge out-of-register: -1 ->', bool(edge({1: -1}, margin=40)), ' 4096 ->', bool(edge({1: 4096}, margin=40)), ' -32767 ->', bool(edge({1: -32767}, margin=40)))
# wrong-way full error domain
TH = (0, 1, 401, 2047, 2048, 2049, 3000, 4094, 4095)
def py(err, th):
    # realise an error with in-register goal/present where possible
    if err >= 0: g, p = err, 0
    else: g, p = 0, -err
    return bool(ww({1: g}, {1: p}, threshold=th))
cases = [(th, e, py(e, th)) for th in TH for e in range(-4095, 4096)]
print('wrong-way full-domain cases', len(cases))
C = r'''
#include <stdio.h>
static int ww(int g,int p,int th){ if(th<=0) return 0; int e=g-p; int n=e<0?-e:e; int w=4096-n;
#ifdef MUT_GE
 return n>=th && w<n;
#else
 return n>th && w<n;
#endif
}
int main(void){ int th,e,v; long bad=0,n=0; while(scanf("%d %d %d",&th,&e,&v)==3){ n++; int g=e>=0?e:0,p=e>=0?0:-e; bad += ww(g,p,th)!=v; } printf("%ld cases, %ld mismatches\n",n,bad); return 0; }
'''
d = tempfile.mkdtemp(prefix='revB_')
open(os.path.join(d, 'w.c'), 'w').write(C)
inp = '\n'.join(f'{th} {e} {int(v)}' for th, e, v in cases).encode()
for flags, label in (([], 'faithful port'), (['-DMUT_GE'], 'mutant naive>=th')):
    exe = os.path.join(d, 'w' + ('m' if flags else ''))
    subprocess.run(['cc', '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', *flags, os.path.join(d, 'w.c'), '-o', exe], check=True)
    print(label, '->', subprocess.run([exe], input=inp, capture_output=True).stdout.decode().strip())
# 1/16 grid as in P8: does the mutant survive?
grid = sorted(set(list(range(0, 4096, 16)) + [0, 1, 2, 2046, 2047, 2048, 2049, 4093, 4094, 4095]))
surv = sum(1 for th in (2048, 401, 0) for g in grid for p in grid
           if (abs(g-p) >= th and 4096-abs(g-p) < abs(g-p) and th > 0) != bool(ww({1: g}, {1: p}, threshold=th)))
print('1/16 grid, thresholds (2048,401,0): mutant mismatches =', surv, '(0 = missed)')
# at the SHIPPED threshold the >= mutant is equivalent:
print('mutant differs at th=2048 anywhere in the full error domain:',
      any((abs(e) >= 2048 and 4096-abs(e) < abs(e)) != (abs(e) > 2048 and 4096-abs(e) < abs(e)) for e in range(-4095, 4096)))
# out-of-register present (decoded sign-magnitude can be negative or > 4095): the driver's stance
print('wrong_way with present=-5, goal=2048, th=2048 ->', bool(ww({1: 2048}, {1: -5})), '(naive 2053, wrapped 2043)')
print('wrong_way with present=5000, goal=100 ->', bool(ww({1: 100}, {1: 5000})), ' present=-3000, goal=4000 ->', bool(ww({1: 4000}, {1: -3000})), '(naive 7000, wrapped -2904)')
# command clamp
for mm in (0, 1, 127, 128, 129, 130):
    lo = min(r2c((t-2048)*NS['RAD_PER_TICK'], 1, margin=mm) for t in range(4096)); hi = max(r2c((t-2048)*NS['RAD_PER_TICK'], 1, margin=mm) for t in range(4096))
    print('clamp margin', mm, '->', lo, hi)
# joint windows and limit ticks
import feetech_bus as fb
for i, (lo, hi) in enumerate(NS['JOINT_LIMITS_RAD']):
    print('joint', i+1, 'window', fb.position_limit_window(lo, hi, 1), 'rad_to_tick(lo,hi)=', r2t(lo, 1), r2t(hi, 1), ' cmd', r2c(lo, 1), r2c(hi, 1))
# rounding mode of rad_to_tick (Python round = half-to-even)
import math
RPT = NS['RAD_PER_TICK']
print('round(0.5)=', round(0.5), 'round(1.5)=', round(1.5), 'round(2.5)=', round(2.5), '-> banker rounding in rad_to_tick; exact .5 tick radians are measure-zero for float inputs')
print('q3 analytic bound 2.938642 rad -> tick', r2t(2.938642, 1), 'distance to 4095:', 4095 - r2t(2.938642, 1))
print('0.30 rad in ticks:', 0.30 / RPT, ' 300 ticks in rad:', 300 * RPT, ' 2840 steps/s in rad/s:', 2840 * RPT, ' accel 50 -> ticks/s2', 50*100, ' v^2/2a =', 2840**2 / (2*5000), ' T_stop =', 2840/5000)
