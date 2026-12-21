"""Markdown tables from run_compare.py outputs.  Usage: python -I summarize.py <compare.json> [...] > tables.md

Aggregation over the sources of one (kind, scenario, pipeline) cell: medians for rms/p99/lag metrics, the maximum
for peak metrics (a peak is a worst case)."""
import json
import sys
from collections import defaultdict

import numpy as np

COLS = [('err_rms_mrad', 'err rms mrad', 'med'), ('tool_err_rms_mm', 'tool rms mm', 'med'),
        ('tool_err_p99_mm', 'tool p99 mm', 'med'), ('lag_ms', 'lag ms', 'med'),
        ('err_lagcomp_rms_mrad', 'shape err mrad', 'med'),
        ('a_lp_p99', 'acc p99', 'med'), ('a_lp_peak', 'acc peak', 'max'), ('j_lp_p99', 'jerk p99', 'med'),
        ('j_lp_peak', 'jerk peak', 'max'), ('ripple_rms', 'ripple mrad/s', 'med'),
        ('join_acc_max', 'join acc max', 'max'), ('join_jerk_max', 'join jerk max', 'max'),
        ('goal_v_peak', 'goal step rad/s', 'max'), ('goal_err_max_ticks', 'goal-arm max ticks', 'max'),
        ('inf_vs_tele_rms_mrad', 'inf-vs-tele rms mrad', 'med'), ('inf_vs_tele_p99_mrad', 'inf-vs-tele p99', 'med')]


def fmt(k, v):
    if v is None:
        return '–'
    if k == 'ripple_rms':
        return f'{v * 1000:.1f}'
    if k in ('lag_ms',):
        return f'{v:.0f}'
    if abs(v) >= 100:
        return f'{v:.0f}'
    return f'{v:.1f}'


def table(rows, title):
    cells = defaultdict(list)
    order = []
    for r in rows:
        if 'error' in r:
            continue
        key = r['pipe']
        if key not in order:
            order.append(key)
        cells[key].append(r)
    used = [c for c in COLS if any(c[0] in r for rs in cells.values() for r in rs)]
    out = [f'\n**{title}** (n = {len(next(iter(cells.values()))) if cells else 0} sources per row)\n',
           '| pipeline | ' + ' | '.join(c[1] for c in used) + ' |',
           '|---|' + '---|' * len(used)]
    for key in order:
        vals = []
        for k, _, how in used:
            xs = [r[k] for r in cells[key] if k in r and r[k] is not None]
            v = None if not xs else (float(np.median(xs)) if how == 'med' else float(np.max(xs)))
            vals.append(fmt(k, v))
        out.append(f'| {key} | ' + ' | '.join(vals) + ' |')
    return '\n'.join(out)


def main():
    for path in sys.argv[1:]:
        rep = json.load(open(path))
        a = rep['args']
        print(f"\n### {path.split('/')[-1]} — servo `{a['servo']}`, planner `{a['planner']}`, seed {a['seed']}\n")
        groups = defaultdict(list)
        for r in rep['rows']:
            groups[(r['kind'], r['scenario'])].append(r)
        for (kind, scn) in sorted(groups):
            print(table(groups[(kind, scn)], f'{kind} / {scn}'))
        holds = defaultdict(list)
        for r in rep['rows']:
            if r.get('counters'):
                holds[(r['kind'], r['scenario'])].append(r['counters'].get('holds', 0))
        print('\nholds per run (median, max): ' + '; '.join(f'{k[0]}/{k[1]}: {np.median(v):.0f}, {max(v)}'
                                                          for k, v in sorted(holds.items())))


if __name__ == '__main__':
    main()
