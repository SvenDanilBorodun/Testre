"""The motion envelope of real teleoperated demonstrations (SO-100, STS3215, 30 fps), per joint: what the
executor's limits must pass unshaped so that teleop and inference keep their natural motion.

Leader readings are turned into a continuous path by a smoothing spline (its weight chosen by generalised
cross-validation per series), then differentiated.  Usage: python -I demo_envelope.py <parquet>...
"""
import json
import sys

import numpy as np
import pyarrow.parquet as pq
from scipy.interpolate import make_smoothing_spline

TICK = 2 * np.pi / 4096.0


def main():
    rows = {}
    for path in sys.argv[1:]:
        t = pq.read_table(path).to_pydict()
        a = np.deg2rad(np.array(t['action'])[:, :5])
        ep = np.array(t['episode_index'])
        V, A, J = [], [], []
        for e in np.unique(ep):
            q = a[ep == e]
            if len(q) < 30:
                continue
            ts = np.arange(len(q)) / 30.0
            for jn in range(5):
                sp = make_smoothing_spline(ts, q[:, jn])          # lam by GCV
                tt = np.arange(0, ts[-1], 0.002)
                V.append((jn, sp.derivative(1)(tt)))
                A.append((jn, sp.derivative(2)(tt)))
                J.append((jn, sp.derivative(3)(tt)))
        out = {}
        for name, arr in (('v', V), ('a', A), ('j', J)):
            per = []
            for jn in range(5):
                x = np.abs(np.concatenate([b for j2, b in arr if j2 == jn]))
                per.append({q: float(np.percentile(x, q)) for q in (50, 95, 99, 99.9, 100)})
            out[name] = per
        rows[path.split('/')[-2]] = out
    print(json.dumps(rows, indent=1))


if __name__ == '__main__':
    main()
