"""Run today's driver guards on joints whose EEPROM window is wider than 2048 ticks,
with goals far from present (legal commands), and evaluate spec B's proposed
continuous runaway (appendix §7.1) and tracking (§7.2) predicates on them."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'robotis_ai_setup', 'tests'))
import test_feetech_bus as t
ns = t._load_node_functions()
fb = t.fb
lims = ns['JOINT_LIMITS_RAD']; signs = ns['JOINT_SIGNS']; ids = ns['SERVO_IDS']
wins = [fb.position_limit_window(lo, hi, s) for (lo, hi), s in zip(lims, signs)]
print('windows', wins, 'spans', [hi - lo for lo, hi in wins])
ww = ns['wrong_way_joints']
def track_err(goal, present):  # spec B appendix §7.2 e'
    return ((goal - present + 2048) % 4096) - 2048
cases = 0; runaway_false = []; track_sign_flip = []
for j, (lo, hi) in enumerate(wins):
    sid = ids[j]
    for present in range(lo, hi + 1, 4):
        for goal in range(lo, hi + 1, 4):
            cases += 1
            if ww({sid: goal}, {sid: present}, threshold=2048):
                runaway_false.append((sid, goal, present))
            e = track_err(goal, present)
            naive = goal - present
            if naive != 0 and (e > 0) != (naive > 0):
                track_sign_flip.append((sid, goal, present, naive, e))
print('cases', cases)
from collections import Counter
print('runaway predicate TRUE on legal in-window (goal, present) pairs, per servo:', Counter(s for s, *_ in runaway_false))
print('  example:', runaway_false[:3])
print('tracking e\' sign opposite to the servo loop\'s naive direction, per servo:', Counter(s for s, *_ in track_sign_flip))
print('  example:', track_sign_flip[:3])
# one concrete legal move: joint 4 from -1.9198 to +1.9198 rad
rtc = ns['rad_to_command_tick']
g = rtc(1.9198, 1); p = rtc(-1.9198, 1)
print('j4 full sweep goal', g, 'present', p, 'naive', g - p, 'wrong_way', ww({4: g}, {4: p}, threshold=2048), "e'", track_err(g, p))
# j1/j5 full sweep
g = rtc(1.5708, 1); p = rtc(-1.5708, 1)
print('j1 full sweep goal', g, 'present', p, 'naive', g - p, 'wrong_way', ww({1: g}, {1: p}, threshold=2048), "e'", track_err(g, p))
