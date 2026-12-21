"""One table across the servo-model variants: the decisive metrics of the main pipelines.
Usage: python -I cross_variant.py out/compare_*.json"""
import json
import sys
from collections import defaultdict

import numpy as np

PIPES = ['C: direct 30Hz, Acc50 (spec C/Q10)', 'LR: direct 30Hz, Acc254/max speed', 'lin100, Acc254',
         'E2: 30Hz rows + board interp + tracker, Acc254', 'E2: 30Hz rows + board interp + tracker, Acc150']
TELE = ['T-C: relay 100Hz direct, Acc50 (spec B TELEOP)', 'T-LR: relay 100Hz direct, Acc254',
        'T-E: relay 100Hz + board tracker (vff diff), Acc254', 'T-E: relay 100Hz + board tracker (vff diff), Acc150']
SHORT = {p: s for p, s in zip(PIPES + TELE, ['C', 'LR', 'lin254', 'E2-254', 'E2-150', 'T-C', 'T-LR', 'T-E254',
                                               'T-E150'])}


def cell(rows, kind, scn, pipe, k, how):
    xs = [r[k] for r in rows if r.get('kind') == kind and r.get('scenario') == scn and r.get('pipe') == pipe
          and k in r and r[k] is not None]
    if not xs:
        return '–'
    v = np.median(xs) if how == 'med' else np.max(xs)
    if k == 'ripple_rms':
        return f'{v * 1000:.1f}'
    return f'{v:.0f}' if abs(v) >= 100 or k == 'lag_ms' else f'{v:.1f}'


def main():
    reps = [(p.split('compare_')[-1][:-5], json.load(open(p))['rows']) for p in sys.argv[1:]]
    specs = [('perfect', 'normal', 'lag_ms', 'med', 'lag ms (perfect, normal)'),
             ('perfect', 'normal', 'tool_err_rms_mm', 'med', 'tool rms mm (perfect, normal)'),
             ('perfect', 'normal', 'inf_vs_tele_rms_mrad', 'med', 'inference vs teleop rms mrad'),
             ('act', 'normal', 'j_lp_p99', 'med', 'jerk p99 rad/s3 (ACT, normal)'),
             ('act', 'normal', 'join_acc_max', 'max', 'join acc max rad/s2 (ACT, normal)'),
             ('act', 'far-start', 'a_lp_peak', 'max', 'acc peak rad/s2 (ACT, far start)'),
             ('act', 'far-start', 'j_lp_peak', 'max', 'jerk peak rad/s3 (ACT, far start)'),
             ('act', 'normal', 'ripple_rms', 'med', 'ripple mrad/s (ACT, normal)')]
    for kind, scn, k, how, title in specs:
        print(f'\n**{title}**\n')
        print('| variant | ' + ' | '.join(SHORT[p] for p in PIPES) + ' |')
        print('|---|' + '---|' * len(PIPES))
        for name, rows in reps:
            print(f'| {name} | ' + ' | '.join(cell(rows, kind, scn, p, k, how) for p in PIPES) + ' |')
    for k, title in (('lag_ms', 'teleop lag ms'), ('tool_err_rms_mm', 'teleop tool rms mm'),
                     ('ripple_rms', 'teleop ripple mrad/s')):
        print(f'\n**{title}**\n')
        print('| variant | ' + ' | '.join(SHORT[p] for p in TELE) + ' |')
        print('|---|' + '---|' * len(TELE))
        for name, rows in reps:
            print(f'| {name} | ' + ' | '.join(cell(rows, 'teleop', 'tele', p, k, 'med') for p in TELE) + ' |')


if __name__ == '__main__':
    main()
