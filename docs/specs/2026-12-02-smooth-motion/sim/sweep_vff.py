"""Teleop through the tracker: how the relay's velocity feed-forward matters (exact, estimated, none).
Usage: python -I sweep_vff.py <so100 parquet> <out.json>"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402
import pipelines as P  # noqa: E402
import run_compare as R  # noqa: E402
import world as W  # noqa: E402


def main():
    eps = W.so100_episodes(sys.argv[1], eps=[0, 1, 2, 3, 4, 5])
    res = {}
    for vff in ('frame', 'diff', 'none'):
        rows = []
        for i, ep in enumerate(eps):
            src = P.Leader(ep['action'])
            pp = P.Pipe('T', 'relay', 'track', 254, 2840, lim=R.LIM, vff=vff)
            out = P.run(pp, src, P.Scenario('tele'), 'tele', 31 + i, servo_kw=R.SERVOS['nominal'])
            rows.append(M.summarize(out, lambda ts, f=src.f, te=src.t_end: f(np.minimum(ts, te)), 0.2, src.t_end,
                                    tool=False))
        res[vff] = {k: float(np.median([r[k] for r in rows])) for k in
                    ('err_rms_mrad', 'lag_ms', 'j_lp_p99', 'ripple_rms', 'a_lp_p99')}
        print(vff, res[vff], flush=True)
    json.dump(res, open(sys.argv[2], 'w'), indent=1)


if __name__ == '__main__':
    main()
