"""Probe (M18): SETPOINT mode across Cloud-Inferenz's legitimate action gaps (up to 15 s).

A cycle-level reference model of appendix protocol §5 (modes, stream/link watchdogs, HOLD) in two
rule sets:
  OLD  = the appendix as written before M18: in TELEOP/SETPOINT the stream watchdog is fed by
         SETPOINT frames only; nothing says when the stream clock starts on MODE entry
         (modelled as "last SETPOINT ever received").
  ANY  = in SETPOINT the watchdog is fed by ANY valid session frame (setpoints included);
  HB   = the rule settled for M18: in SETPOINT the watchdog is fed by HEARTBEAT frames only (the
         link watchdog, which the engine sends only while its executor runs AND its sensor loop is
         fresh, main spec §8.5); TELEOP keeps the setpoint-only stream rule;
         MODE entry into TELEOP/SETPOINT starts that mode's clock at the applying cycle and keeps
         the held goal (nothing new is written before the first setpoint); MODE HOLD from
         TELEOP/SETPOINT = HOLD_COMMANDED without a latch.
Frames arrive at given board times; the board cycle is 10 ms. Output: latches, goal changes,
mode refusals. Pure model; no hardware claim.
"""

CYCLE = 0.010
T = 1.0  # T_STREAM = T_LINK


def run(rules, frames, t_end, start_mode='SETPOINT', start_goal=100):
    """frames: list of (t, kind, value) kind in HB, SP, MODE, CLEAR. Returns a log."""
    mode, latch, goal = start_mode, set(), start_goal
    last_rx = last_sp = mode_start = 0.0
    log, goal_changes, refusals = [], [], []
    frames = sorted(frames)
    i, t = 0, 0.0
    while t <= t_end + 1e-9:
        while i < len(frames) and frames[i][0] <= t + 1e-12:
            ft, kind, val = frames[i]
            i += 1
            if rules != 'HB' or kind == 'HB':
                last_rx = ft
            if kind == 'SP':
                last_sp = ft
                if mode in ('SETPOINT', 'TELEOP'):
                    if goal != val:
                        goal_changes.append((round(t, 2), goal, val))
                    goal = val
                else:
                    refusals.append((round(t, 2), 'setpoint_refused(bad_mode)'))
            elif kind == 'MODE':
                if val == 'HOLD':
                    mode = 'HOLD'          # HOLD_COMMANDED: goal kept, no latch
                elif latch:
                    refusals.append((round(t, 2), f'MODE {val} refused: latched {sorted(latch)}'))
                else:
                    mode = val
                    mode_start = t
                    if rules != 'OLD':
                        last_sp = max(last_sp, t)   # the mode's clock starts at the applying cycle
            elif kind == 'CLEAR':
                latch.discard(val)
        # watchdogs
        if mode == 'TELEOP' and t - max(last_sp, mode_start if rules != 'OLD' else 0) >= T:
            mode = 'HOLD'; latch.add('TELEOP_LOST'); log.append((round(t, 2), 'TELEOP_LOST'))
        if mode == 'SETPOINT':
            fed = last_rx if rules != 'OLD' else last_sp
            if rules != 'OLD':
                fed = max(fed, mode_start)
            if t - fed >= T:
                mode = 'HOLD'; latch.add('SETPOINT_LOST'); log.append((round(t, 2), 'SETPOINT_LOST'))
        t = round(t + CYCLE, 6)
    return {'latch_events': log, 'goal_changes': goal_changes, 'refusals': refusals,
            'final': (mode, sorted(latch), goal)}


def hb(t0, t1, period=0.05):
    n = int(round((t1 - t0) / period))
    return [(round(t0 + k * period, 6), 'HB', None) for k in range(n + 1)]


def sp(t0, t1, period=1 / 30, v0=100):
    n = int(round((t1 - t0) / period))
    return [(round(t0 + k * period, 6), 'SP', v0 + k) for k in range(n + 1)]


actions = sp(0.0, 2.0)                    # 2 s of actions (60 setpoints), last at 2.0 s
last_goal = actions[-1][2]
resume = sp(12.0, 12.5, v0=500)           # the next chunk after a 10 s gap
scenarios = {
    'gap 10 s, heartbeats flow, engine stays in SETPOINT':
        (actions + hb(0, 13) + resume, 13),
    "C's dance: MODE HOLD at +0.5 s idle, MODE SETPOINT 30 ms before the next setpoint":
        (actions + hb(0, 13) + [(2.5, 'MODE', 'HOLD'), (11.97, 'MODE', 'SETPOINT')] + resume, 13),
    "C's dance, the engine's MODE HOLD late (+1.1 s idle)":
        (actions + hb(0, 13) + [(3.1, 'MODE', 'HOLD'), (11.97, 'MODE', 'SETPOINT')] + resume, 13),
    'engine dead after the actions (no heartbeats, no setpoints)':
        (actions + hb(0, 2.0), 4),
    'sensor loop dead at 2.0 s (heartbeats stop), the executor plays 1.67 s of queued actions':
        (sp(0.0, 3.67) + hb(0, 2.0), 6),
}
for name, (frames, t_end) in scenarios.items():
    print('==', name)
    for rules in ('OLD', 'ANY', 'HB'):
        r = run(rules, frames, t_end)
        jumps_at_reentry = [g for g in r['goal_changes'] if 11.9 <= g[0] <= 12.0 and g[2] != 500]
        print(f"  {rules}: latches={r['latch_events']} refusals={r['refusals'][:2]}"
              f"{'…' if len(r['refusals']) > 2 else ''} final={r['final']}"
              f" goal_changes_after_2s={[g for g in r['goal_changes'] if g[0] > 2.0][:2]}"
              f" goal_held_through_gap={all(not (2.0 < g[0] < 12.0) for g in r['goal_changes'])}")

print('== TELEOP keeps the setpoint-only stream rule (heartbeats alone do not feed it)')
r = run('HB', sp(0, 1.0) + hb(0, 5), 5, start_mode='TELEOP')
print('  HB:', r['latch_events'], r['final'])
