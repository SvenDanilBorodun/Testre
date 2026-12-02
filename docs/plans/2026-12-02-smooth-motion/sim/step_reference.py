"""The tracker (integer) against the time-optimal jerk-limited reference (Ruckig) on steps, a ramp and a sine,
same limits (V 2840 ticks/s, A 20000 ticks/s^2, J 1e6 ticks/s^3).  Usage: python -I step_reference.py <out.json>"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tracker as T  # noqa: E402

TK = 2 * np.pi / 4096


def main():
    L = T.Limits(V=2840, A=20000, J=1.0e6)
    res = {}
    for name in ('step 0.5 rad', 'step 2 rad', 'ramp 1 rad/s', 'sine 0.3 rad 1 Hz'):
        r = T.TrackerRuckig(1, [2048.0], L)
        i = T.TrackerI(1, [2048], L)
        P, Pi, R = [], [], []
        for k in range(300):
            t = k * 0.01
            if name == 'step 0.5 rad':
                pt, vt = 2048 + 326, 0.0
            elif name == 'step 2 rad':
                pt, vt = 2048 + 1304, 0.0
            elif name == 'ramp 1 rad/s':
                pt, vt = 2048 + t / TK, 1 / TK
            else:
                pt, vt = 2048 + 0.3 / TK * np.sin(2 * np.pi * t), 0.3 / TK * 2 * np.pi * np.cos(2 * np.pi * t)
            R.append(pt)
            P.append(r.step([pt], [vt])[0])
            Pi.append(i.step_q([int(round(pt * 256))], [int(round(vt * 0.01 * 256))])[0])
        P, Pi, R = np.array(P, float), np.array(Pi, float), np.array(R)
        row = {}
        for lab, X in (('ruckig', P), ('tracker', Pi)):
            d = {'err_rms_after_1s_ticks': float(np.sqrt(np.mean((R - X)[100:] ** 2))),
                 'overshoot_ticks': float(max(0.0, (X - R).max())) if name.startswith('step') else None}
            if name.startswith('step'):
                D = abs(R[-1] - 2048)
                d['t90_ms'] = int(np.argmax(np.abs(X - 2048) >= 0.9 * D) * 10)
            row[lab] = d
        row['ruckig_errors'] = getattr(r, 'errors', 0)
        res[name] = row
        print(name, json.dumps(row))
    json.dump(res, open(sys.argv[1], 'w'), indent=1)


if __name__ == '__main__':
    main()
