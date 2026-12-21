"""The small revision-2 tables from their probes' JSON (all in sim/out/).

Usage: python -I tables2.py      (run from sim/; writes out/tables_{tele_rule,stop2,program_path2,noise_rest,
                                  residual}.md)
"""
import json
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'out')


def load(name):
    return json.load(open(os.path.join(OUT, name)))


def write(name, lines):
    open(os.path.join(OUT, name), 'w').write('\n'.join(lines) + '\n')


def tele_rule():
    d = load('tele_probe2.json')
    L = ['# The TELEOP stale rule (tele_probe2.py)', '',
         '| cond | planner | pipe | lag ms | tool rms mm | jerk p99 | ripple mrad/s | cycles in BRAKE % | acc peak | '
         'stall 0.25 s swing-back / travel mrad | stall 1.2 s swing-back / travel mrad |',
         '|---|---|---|---|---|---|---|---|---|---|---|']
    for r in d:
        def st(k):
            return (f"{r[k + '_swing_max_mrad']:.1f} / {r[k + '_travel_max_mrad']:.0f}"
                    if k + '_swing_max_mrad' in r else '–')
        L.append(f"| {r['cond']} | {r['planner']} | {r['pipe']} | {r['lag_ms']:.0f} | {r['tool_err_rms_mm']:.1f} | "
                 f"{r['j_lp_p99']:.0f} | {r['ripple_rms'] * 1000:.1f} | {r['brake_frac'] * 100:.1f} | "
                 f"{r['a_lp_peak']:.1f} | {st('stall0.25')} | {st('stall1.2')} |")
    write('tables_tele_rule.md', L)


def stop2():
    d = load('stop_tests2.json')
    mechs = [('frozen goal', 254), ('frozen goal', 50), ('tracker brake (stop limits)', 254),
             ('tracker brake (normal limits)', 254), ('PATH_DECEL A_STOP 5000', 254), ('PATH_DECEL A_STOP 25400', 254)]
    L = ['# Stops by mechanism, joint 2 from HOME at v0, both planner models (stop_tests2.py)', '',
         'Cell: distance (mrad) / time to rest (ms) / peak deceleration (rad/s^2) / peak jerk (rad/s^3); '
         '"back" = swing-back > 2 mrad.']
    for pl in ('vc', 'none'):
        L += ['', f'**planner {pl}**', '', '| v0 rad/s | ' + ' | '.join(f'{m}, Acc {a}' for m, a in mechs) + ' |',
              '|---|' + '---|' * len(mechs)]
        for v0 in (1.0, 2.0, 3.0, 4.0):
            cells = []
            for m, a in mechs:
                r = [x for x in d if x['planner'] == pl and x['v0'] == v0 and x['mech'] == m and x['acc'] == a][0]
                cells.append(f"{r['dist_mrad']:.0f} / {r['t_rest_ms']} / {r['peak_decel']:.0f} / {r['peak_jerk']}"
                             + (f" (back {r['swing_back_mrad']:.0f})" if r['swing_back_mrad'] > 2 else ''))
            L.append(f'| {v0} | ' + ' | '.join(cells) + ' |')
    write('tables_stop2.md', L)


def program_path2():
    d = load('program_path2.json')
    legs = []
    for r in d:
        if r['leg'] not in legs:
            legs.append(r['leg'])
    L = ['# Program legs vs the camera tower (program_path2.py), V1, tower at the contract place', '',
         'Cell: worst over tempo 0.5/1/2 of  d_min (mm, executed minus commanded smallest margin; < 0 = closer to '
         'the tower at the binding point) / sweep (mm, executed swept boxes outside the commanded ones) / fingertip '
         'deviation from the commanded path (mm).', '',
         '| leg | commanded margin uncal / cal mm | duration s (tempo 0.5 / 1 / 2) | '
         + ' | '.join(f'{e} {p}' for e in ('today', 'B-50', 'B-254') for p in ('vc', 'none')) + ' |',
         '|---|---|---|' + '---|' * 6]
    for leg in legs:
        rs = [r for r in d if r['leg'] == leg and r['servo'] == 'nominal']
        ts = ' / '.join(f"{[r for r in rs if r['tempo'] == t][0]['T_s']:.2f}" for t in (0.5, 1.0, 2.0))
        cells = []
        for e in ('today', 'B-50', 'B-254'):
            for p in ('vc', 'none'):
                x = [r for r in rs if r['executor'] == e and r['planner'] == p]
                cells.append(f"{min(r['d_min_mm'] for r in x):+.1f} / {max(r['sweep_dev_mm'] for r in x):.1f} / "
                             f"{max(r['max_tip_dev_mm'] for r in x):.1f}")
        L.append(f"| {leg} | {rs[0]['min_margin_cmd_mm']:.1f} / {rs[0]['cal_min_margin_cmd_mm']:.1f} | {ts} | "
                 + ' | '.join(cells) + ' |')
    L += ['', 'Tempo 2, planner vc, d_min / sweep, nominal and heavy joints 2-3:', '',
          '| leg | nominal today | nominal B-254 | heavy today | heavy B-50 | heavy B-254 |', '|---|---|---|---|---|---|']
    for leg in legs:
        def g(e, sv):
            x = [r for r in d if r['leg'] == leg and r['executor'] == e and r['planner'] == 'vc' and r['servo'] == sv
                 and r['tempo'] == 2.0][0]
            return f"{x['d_min_mm']:+.1f} / {x['sweep_dev_mm']:.1f}"
        L.append(f"| {leg} | {g('today', 'nominal')} | {g('B-254', 'nominal')} | {g('today', 'heavy')} | "
                 f"{g('B-50', 'heavy')} | {g('B-254', 'heavy')} |")
    L.append('')
    for e in ('today', 'B-50', 'B-254'):
        for t in (0.5, 1.0, 2.0):
            x = [r for r in d if r['executor'] == e and r['planner'] == 'vc' and r['servo'] == 'nominal'
                 and r['tempo'] == t]
            L.append(f"- {e}, vc, nominal, tempo {t}: worst sweep {max(r['sweep_dev_mm'] for r in x):.1f} mm, "
                     f"worst d_min {min(r['d_min_mm'] for r in x):+.2f} mm, worst fingertip "
                     f"{max(r['max_tip_dev_mm'] for r in x):.1f} mm")
    write('tables_program_path2.md', L)


def noise_rest():
    d = load('noise_rest.json')
    L = ['# Leader noise at rest (noise_rest.py)', '',
         '| leader noise sigma | planner | pipe | goal jitter at rest, ticks rms | goal changes /s | arm jitter at '
         'rest, ticks rms | teleop lag ms | tool rms mm | jerk p99 |', '|---|---|---|---|---|---|---|---|---|']
    for r in d:
        L.append(f"| {r['sigma']} | {r['planner']} | {r['pipe']} | {r['goal_jitter_rms_ticks']:.2f} | "
                 f"{r['goal_changes_per_s']:.0f} | {r['arm_jitter_rms_ticks']:.2f} | {r['lag_ms']:.0f} | "
                 f"{r['tool_err_rms_mm']:.1f} | {r['j_lp_p99']:.0f} |")
    write('tables_noise_rest.md', L)


def residual():
    d = load('residual_probe.json')
    L = ['# What the collision residual would see: max |acceleration| (rad/s^2, motion band) while |omega| <= 0.05 '
         'rad/s (residual_probe.py)', '', 'Cell: vc / none (12 ACT streams, 6 teleop episodes; worst over runs).', '',
         '| case | pipe | armed acc max | share of armed samples above 5 rad/s^2 |', '|---|---|---|---|']
    cases = []
    for r in d:
        if (r['case'], r['pipe']) not in cases:
            cases.append((r['case'], r['pipe']))
    for c, p in cases:
        v = [x for x in d if x['case'] == c and x['pipe'] == p and x['planner'] == 'vc'][0]
        n = [x for x in d if x['case'] == c and x['pipe'] == p and x['planner'] == 'none'][0]
        L.append(f"| {c} | {p} | {v['armed_acc_max']} / {n['armed_acc_max']} | "
                 f"{v['armed_share_above_5'] * 100:.2f} % / {n['armed_share_above_5'] * 100:.2f} % |")
    write('tables_residual.md', L)


if __name__ == '__main__':
    tele_rule()
    stop2()
    program_path2()
    noise_rest()
    residual()
