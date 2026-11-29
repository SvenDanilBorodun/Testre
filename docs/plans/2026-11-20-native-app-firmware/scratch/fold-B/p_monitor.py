"""fold-B probe (spec B rev 4, FX-B5/FX-A3): the bus-cycle monitor rule against flash timings, as a model.

Rule (rev 4): the bus task increments `bus_progress` after every completed bus transaction (and once per
cycle); any task that writes flash increments `flash_epoch` before and after the operation (odd = in
progress). The monitor (link task) samples every 50 ms. It restarts the chip only when, outside PASSTHROUGH
and UPDATE, `bus_progress` has not moved for >= 200 ms AND `flash_epoch` was even and unchanged over that
whole span. While flash is busy, both cores stall (classic ESP32: cache disabled), the monitor included, so
it simply resumes afterwards and sees a moved epoch.

Scenarios (times in ms; flash timings W25Q32FV max: 4 KB erase 400 ms):"""


def simulate(events, until, mode='RUN'):
    """events: list of (t_start, t_end, kind) with kind 'flash' (both cores stalled) or 'hang' (bus task stuck)
    or 'tx' (bus transactions every `period` ms). Returns the first reset time or None."""
    progress_times = []
    flash = []
    hangs = []
    for e in events:
        if e[2] == 'tx':
            t0, t1, _, period = e
            t = t0
            while t < t1:
                progress_times.append(t)
                t += period
        elif e[2] == 'flash':
            flash.append((e[0], e[1]))
        elif e[2] == 'hang':
            hangs.append((e[0], e[1]))

    def stalled(t):
        return any(a <= t < b for a, b in flash)

    def hung(t):
        return any(a <= t < b for a, b in hangs)

    # progress only happens while neither flash-stalled nor hung
    progress_times = sorted(p for p in progress_times if not stalled(p) and not hung(p))
    epoch_changes = sorted([a for a, _ in flash] + [b for _, b in flash])
    last_progress = 0.0
    last_epoch_change = -1e9
    t = 0.0
    while t <= until:
        if not stalled(t) and mode == 'RUN':        # the monitor itself cannot run while flash is busy
            while progress_times and progress_times[0] <= t:
                last_progress = progress_times.pop(0)
            while epoch_changes and epoch_changes[0] <= t:
                last_epoch_change = epoch_changes.pop(0)
            span_start = t - 200
            if last_progress <= span_start and last_epoch_change <= span_start:
                return t
        t += 50
    return None


cases = {
    'healthy 100 Hz loop, 5 s': [(0, 5000, 'tx', 10)],
    'boot probe, silent bus: 16 pings x 12 ms each, then re-probe every 1 s': [
        (0, 5000, 'tx', 12)],
    'NVS commit in idle HOLD: one 400 ms sector erase at t=1000': [(0, 5000, 'tx', 10), (1000, 1400, 'flash')],
    'DFU: 64 sector erases of 400 ms, 512 programs of 3 ms, 5 ms apart': [(0, 40000, 'tx', 10)] +
        [(1000 + i * 500, 1400 + i * 500, 'flash') for i in range(64)],
    'bus task hung (no flash) at t=1000': [(0, 5000, 'tx', 10), (1000, 5000, 'hang')],
    'bus task hung right after a flash op': [(0, 5000, 'tx', 10), (1000, 1400, 'flash'), (1400, 5000, 'hang')],
}
for name, ev in cases.items():
    until = max(e[1] for e in ev)
    r = simulate(ev, until)
    print(f'{name:75s} -> reset at {r} ms' if r is not None else f'{name:75s} -> no reset')
print('TWDT (1 s, bus task) vs the longest single flash operation (400 ms sector erase; NVS and sequential OTA '
      'never erase a 64 KB block): margin 600 ms')
