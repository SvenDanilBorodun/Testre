"""Small tables from run_compare2.py outputs (the raw JSON stays in scratch: > 200 KB, regenerable).

Usage: python -I summarize2.py <dir with c2_<cond>_<planner>.json> <out.md> <out_summary.json>

Every cell: the median over the sources of one (condition, planner, kind, scenario, pipeline) for rms/p99/lag
metrics, the maximum for peak metrics; both planner models side by side as "vc / none"."""
import json
import os
import sys
from collections import defaultdict

import numpy as np

CONDS = ['base', 'windows', 'noise2', 'heavy', 'sorting']
PLANNERS = ['vc', 'none']
METRICS = {   # key: (label, how)
    'lag_ms': ('lag ms', 'med'), 'tool_err_rms_mm': ('tool rms mm', 'med'), 'err_rms_mrad': ('err rms mrad', 'med'),
    'inf_vs_tele_rms_mrad': ('train=run rms mrad', 'med'), 'inf_vs_tele_p99_mrad': ('train=run p99 mrad', 'med'),
    'j_lp_p99': ('jerk p99', 'med'), 'j_lp_peak': ('jerk peak', 'max'), 'a_lp_p99': ('acc p99', 'med'),
    'a_lp_peak': ('acc peak', 'max'), 'join_jerk_max': ('join jerk max', 'max'), 'join_acc_max': ('join acc max', 'max'),
    'ripple_rms': ('ripple mrad/s', 'med'), 'goal_err_max_ticks': ('goal-arm max ticks', 'max'),
    'brake_cycles': ('brake cycles', 'max'),
}
TABLES = [
    ('perfect', 'normal', ['lag_ms', 'tool_err_rms_mm', 'inf_vs_tele_rms_mrad', 'j_lp_p99', 'join_jerk_max',
                           'a_lp_peak', 'ripple_rms', 'brake_cycles']),
    ('act', 'normal', ['lag_ms', 'tool_err_rms_mm', 'j_lp_p99', 'join_jerk_max', 'join_acc_max', 'a_lp_peak',
                       'goal_err_max_ticks', 'brake_cycles']),
    ('act', 'far-start', ['a_lp_peak', 'j_lp_peak', 'goal_err_max_ticks', 'tool_err_rms_mm']),
    ('perfect', 'far-start', ['a_lp_peak', 'j_lp_peak', 'goal_err_max_ticks']),
    ('act', 'slow', ['lag_ms', 'tool_err_rms_mm', 'join_jerk_max', 'brake_cycles']),
    ('act', 'late+stall', ['lag_ms', 'tool_err_rms_mm', 'join_jerk_max', 'a_lp_peak', 'brake_cycles']),
    ('teleop', 'tele', ['lag_ms', 'tool_err_rms_mm', 'j_lp_p99', 'a_lp_peak', 'ripple_rms']),
]


def fmt(k, v):
    if v is None:
        return '–'
    if k == 'ripple_rms':
        v = v * 1000
    if k in ('lag_ms', 'brake_cycles') or abs(v) >= 100:
        return f'{v:.0f}'
    return f'{v:.1f}'


def cell(rows, k, how):
    xs = [r[k] for r in rows if r.get(k) is not None]
    if not xs:
        return None
    return float(np.median(xs)) if how == 'med' else float(np.max(xs))


def main():
    d, out_md, out_json = sys.argv[1:4]
    data = {}
    for c in CONDS:
        for p in PLANNERS:
            path = os.path.join(d, f'c2_{c}_{p}.json')
            if os.path.exists(path):
                data[(c, p)] = json.load(open(path))['rows']
    summ = {}
    lines = ['# Revision 2 comparison (run_compare2.py), every cell "planner vc / planner none"', '',
             'Medians over sources (6 SO-100 episodes: pick-place, or sorting for the condition "sorting"; 12 ACT chunk streams',
             'for "act", identical inputs in base, noise2 and sorting), maxima for peaks; TELEOP rule extrap 30 ms, EMA 0.25.',
             'Units: rad/s^2 and rad/s^3 for acc and jerk.', '']
    for kind, scn, keys in TABLES:
        for c in CONDS:
            if (c, 'vc') not in data:
                continue
            groups = {}
            for p in PLANNERS:
                for r in data.get((c, p), []):
                    if r['kind'] == kind and r['scenario'] == scn:
                        groups.setdefault(r['pipe'], {}).setdefault(p, []).append(r)
            if not groups:
                continue
            lines.append(f'\n**{kind} / {scn} / condition {c}**\n')
            lines.append('| pipe | ' + ' | '.join(METRICS[k][0] for k in keys) + ' |')
            lines.append('|---|' + '---|' * len(keys))
            for pipe, byp in groups.items():
                vals = []
                for k in keys:
                    pair = []
                    for p in PLANNERS:
                        v = cell(byp.get(p, []), k, METRICS[k][1])
                        summ.setdefault(f'{kind}/{scn}/{c}/{pipe}/{p}', {})[k] = v
                        pair.append(fmt(k, v))
                    vals.append(' / '.join(pair))
                lines.append(f'| {pipe} | ' + ' | '.join(vals) + ' |')
    open(out_md, 'w').write('\n'.join(lines) + '\n')
    json.dump(summ, open(out_json, 'w'), indent=None)


if __name__ == '__main__':
    main()
