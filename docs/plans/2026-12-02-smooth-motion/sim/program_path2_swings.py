"""M7 addendum: large swings WITH a lift toward the tower-side corner of the zone (the critic's 'j1 2.0-2.8 rad plus a
lift' shape), today's driver and the board executor, tempo 1 and 2, planner vc, nominal and heavy joints 2-3.
Same metrics as program_path2.py.  Usage: python -I program_path2_swings.py <out.json>"""
import json
import sys

import numpy as np

np.seterr(all='ignore')
sys.dont_write_bytecode = True
import os  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import program_path2 as P  # noqa: E402
import pipelines2 as P2  # noqa: E402
import run_compare as R  # noqa: E402
from physical_ai_server.workflow import scene_fixture as SF  # noqa: E402

LEGS = [('swing+lift az-85 r0.30 low -> az+80 r0.13 high', (0.30, -85.0, 0.075), (0.13, 80.0, 0.135)),
        ('swing+lift az-60 r0.34 low -> az+75 r0.15 high', (0.34, -60.0, 0.075), (0.15, 75.0, 0.135)),
        ('swing+drop az+80 r0.13 high -> az-85 r0.30 low', (0.13, 80.0, 0.135), (0.30, -85.0, 0.075)),
        ('OBS -> az+80 r0.13 high', None, (0.13, 80.0, 0.135))]


def main():
    g_unc, g_cal = P.guard(False), P.guard(True)
    rows = []
    for name, a, b in LEGS:
        q0 = P.OBS if a is None else P.hover(a[0], a[1], SF.MAT_THICKNESS_M + a[2])
        q1 = P.hover(b[0], b[1], SF.MAT_THICKNESS_M + b[2])
        if q0 is None or q1 is None:
            print('unreachable', name); continue
        for tempo in (1.0, 2.0):
            for executor in ('today', 'B-254'):
                for servo in ('nominal', 'heavy'):
                    skw = P2.servo_params(R.SERVOS['nominal'], servo == 'heavy')
                    r = P.leg_report(g_unc, q0, q1, P.GR['holding'], 2.5 / tempo, executor, 'vc', skw)
                    r['cal_min_margin_cmd_mm'] = round(float(P.margins(g_cal, P.FG.dense_samples('v1', q0, q1),
                                                                       P.GR['holding']).min()) * 1000, 2)
                    r['joint_delta_rad'] = [round(float(x), 2) for x in (q1 - q0)]
                    r.update({'leg': name, 'tempo': tempo, 'executor': executor, 'servo': servo})
                    rows.append(r)
                    print(json.dumps(r), flush=True)
    json.dump(rows, open(sys.argv[1], 'w'), indent=None)


if __name__ == '__main__':
    main()
