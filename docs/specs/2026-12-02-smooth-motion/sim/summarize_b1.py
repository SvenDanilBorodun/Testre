"""Tables from b1_probe.py's output.  Usage: python -I summarize_b1.py <b1_probe2.json> > tables_b1.md"""
import json
import sys

d = json.load(open(sys.argv[1]))
print('# B1: the stream stops while the arm moves (b1_probe.py, revision 2)\n')
print('## (i) isolated: joint 2 near HOME, a target moving at v0 freezes\n')
print('Cell: overshoot past the last commanded position / swing-back / rest minus last commanded (mrad) / time to '
      'rest (ms).\n')
kinds = [('before', 254, 'rev-1 tracker, frozen target'), ('after-stop', 254, 'rev-2 BRAKE, stop limits'),
         ('after-normal', 254, 'rev-2 BRAKE, normal limits'), ('E0/direct', 254, 'no tracker, frozen goal, Acc 254'),
         ('E0/direct', 50, 'no tracker, frozen goal, Acc 50')]
for pl in ('vc', 'none'):
    print(f'**planner {pl}**\n')
    print('| v0 rad/s | ' + ' | '.join(k[2] for k in kinds) + ' |')
    print('|---|' + '---|' * len(kinds))
    for v in (0.5, 1.0, 2.0, 3.0, 4.0):
        cells = []
        for k, acc, _ in kinds:
            r = [x for x in d['isolated'] if x['planner'] == pl and x['v0'] == v and x['kind'] == k and x['acc'] == acc][0]
            cells.append(f"{r['past_last_cmd_mrad']:.0f} / {r['swing_back_mrad']:.1f} / "
                         f"{r['rest_vs_last_cmd_mrad']:+.0f} / {r['t_rest_ms']}")
        print(f'| {v} | ' + ' | '.join(cells) + ' |')
    print()
print('## (ii)-(iv) in context, worst joint per event, worst event\n')
print('Cell: swing-back max (mrad) / travel from the event to the rest point, max (mrad).  Teleop: a relay stall at '
      'the fastest moment of each of 6 SO-100 episodes.  Holds: every gap > 60 ms between executed rows under slow '
      'round trips (6 episodes + 12 ACT streams).  Link loss: nothing reaches the board from the fastest moment on.\n')


def agg(rows):
    if not rows:
        return '–'
    return f"{max(r['swing_back_mrad'] for r in rows):.1f} / {max(r['travel_mrad'] for r in rows):.0f}"


names = []
for k in d['teleop_stall']:
    n = k.split(' ', 2)[2]
    if n not in names:
        names.append(n)
print('| teleop pipe | 0.25 s stall vc | 0.25 s stall none | 1.2 s stall vc | 1.2 s stall none |')
print('|---|---|---|---|---|')
for n in names:
    print(f'| {n} | ' + ' | '.join(agg(d['teleop_stall'].get(f'{pl} {st}s {n}', []))
                                   for st in (0.25, 1.2) for pl in ('vc', 'none')) + ' |')
print()
inames = []
for k in d['holds']:
    n = k.split(' ', 1)[1]
    if n not in inames:
        inames.append(n)
print('| inference pipe | holds vc | holds none | link loss vc | link loss none |')
print('|---|---|---|---|---|')
for n in inames:
    print(f'| {n} | ' + ' | '.join([agg(d['holds'][f'{pl} {n}']) for pl in ('vc', 'none')] +
                                   [agg(d['link_loss'][f'{pl} {n}']) for pl in ('vc', 'none')]) + ' |')
