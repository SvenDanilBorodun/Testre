# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""SPIKE, never merged. What the class of a pupil's program costs and gains, beside a lesson that fills the PC (run 52288257864 had one short
window for each case, always in the same order, and no clock at the page's class).

Eight rounds, everything in shuffled order: programs without an end, and nobody's, beside three 30 Hz clocks that run at the same time, each in a
process of its own, at the class of the robot's programs (HIGH), of the page (ABOVE_NORMAL) and of an ordinary one (NORMAL); and one start of
each language in each of the three ways.

**What decides, written before the run** (the product's way: the compiler and the broker ordinary, a pupil's own program below): on every machine
the page's clock under 50 ms at p99 over all eight windows and the ordinary one under 100 in every single window; „Stopp" within 1 s every
time; and a Java start nearer to „normal throughout" than to „below normal throughout" by the median. Else below normal throughout stays."""

from __future__ import annotations

import json
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROUNDS, WINDOW_S, SEED = 8, 15.0, 20261228
CLOCKS = {"HIGH": "the robot's", "ABOVE_NORMAL": "the page's", "NORMAL": "an ordinary"}
KINDS = {"prints short lines": "print('da')\nn = 0\nwhile True:\n    n += 1\n    print(n)\n",
         "prints long lines": "print('da')\nwhile True:\n    print('x' * 200)\n",
         "counts": "print('da')\nwhile True:\n    pass\n"}


def beats() -> None:
    """A clock: for each line on stdin so many seconds of beats, each with its time since the first and how late it came, in ms."""
    from edubotics_proc import win_timing

    win_timing.apply()
    for line in sys.stdin:
        found, began = [], time.perf_counter()
        at = began
        for _ in range(int(float(line) * 30)):
            at += 1 / 30
            time.sleep(max(0.0, at - time.perf_counter()))
            found.append((round(at - began, 3), round((time.perf_counter() - at) * 1000, 2)))
        print(json.dumps(found), flush=True)


def p99(late) -> float:
    late = sorted(late)
    return late[int(len(late) * 0.99)]


def main() -> int:
    import psutil

    import full_pc
    import sandbox_rig
    import spike_starts
    from sandbox_rig import product
    from edubotics_proc import spawn

    say = spike_starts.say
    below, product_s, normal = "below normal throughout", "as the product has it", "normal throughout"
    ways = {below: {"class": spawn.BELOW_NORMAL, "broker": spawn.BELOW_NORMAL}, product_s: {}, normal: {"class": spawn.NORMAL}}
    psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    say(f"{psutil.cpu_count()} processors, {psutil.virtual_memory().total / 1e9:.0f} GB, Python {sys.version.split()[0]}; seed {SEED}")
    runtime = sandbox_rig.granted_runtime()
    cells = [("nobody", "")] + [(way, kind) for way in (below, product_s) for kind in KINDS]
    cells += [(way, language) for way in ways for language in ("python", "java")]
    clocks = {place: full_pc.starts(str(Path(__file__).resolve()), "--clock", place=place, talks=True) for place in CLOCKS}
    found = {cell: {place: [] for place in CLOCKS} for cell in cells}
    stops, red, order = {way: [] for way in ways}, [], random.Random(SEED)
    beside = full_pc.Beside(Path(tempfile.mkdtemp()))

    def window(cell) -> None:
        for clock in clocks.values():
            clock.stdin.write(f"{WINDOW_S}\n")
            clock.stdin.flush()
        said = []
        for place, clock in clocks.items():
            late = [ms for _, ms in json.loads(clock.stdout.readline())]
            found[cell][place].append(late)
            said.append(f"{place} {p99(late):6.1f}, worst {max(late):6.1f}")
        say(f"  {cell[0]:25} {cell[1]:20} p99 in ms: " + "; ".join(said))

    def stopp(broker, program, way: str) -> None:
        began = time.monotonic()
        conn = product.code_transport.connect(broker.address, 60.0)
        connected = time.monotonic()
        product.supervisor.write_frame(conn, {"ev": "kill", "run_id": program.run_id}, sandbox_rig.BYTES)
        assert product.supervisor.read_frame(conn, sandbox_rig.BYTES, timeout_s=60.0)["ev"] == "killed"
        ended = time.monotonic()
        conn.close()
        stops[way].append(ended - began)
        time.sleep(0.2)
        marks = [f"{name} at {at - began:.3f} {more.get('now', '')}{more.get('s', '') and format(more['s'], '.3f')}" for at, name, more in list(broker.marks) if at >= began - 0.05]
        if ended - began > 0.3:
            say(f"    !! „Stopp“ after {ended - began:.2f} s: connected {connected - began:.3f}; {marks}")
            say("       " + "\n       ".join(beside.during(began, ended)))
        else:
            say(f"    „Stopp“ after {ended - began:.3f} s; {[each for each in marks if each.startswith('class')]}")

    try:
        beside.turns("lesson")
        time.sleep(10.0)
        beside.marks()
        for number in range(ROUNDS):
            order.shuffle(cells)
            say(f"\n== round {number + 1} of {ROUNDS}")
            for cell in cells:
                way, kind = cell
                try:
                    if way == "nobody":
                        window(cell)
                        continue
                    with spike_starts.Broker(runtime, ways[way]) as broker:
                        if kind in ("python", "java"):
                            spike_starts.one(broker, kind, f"{kind}, {way}")
                            continue
                        program = broker.start("python", {"main.py": KINDS[kind]})
                        program.line("da")
                        window(cell)
                        stopp(broker, program, way)
                        program.close()
                        broker.until("_remove", program.started_at)
                except Exception:   # noqa: BLE001 - the next one is measured all the same
                    red.append(cell)
                    say(traceback.format_exc())
        say("\n" + "\n  ".join(beside.worked()))
    finally:
        beside.close()
        for clock in clocks.values():
            clock.stdin.close()
            clock.wait(30)

    say("\n== p99 in ms: of all windows together (beats), the median and the worst of the single windows; the worst beat")
    page, ordinary = {}, {}
    for cell in sorted(cells):
        for place, whose in CLOCKS.items():
            windows = found[cell][place]
            if not windows:
                continue
            single, every = [p99(late) for late in windows], [ms for late in windows for ms in late]
            say(f"  {cell[0]:25} {cell[1]:20} {whose:12} {p99(every):7.1f} ({len(every)} beats in {len(windows)} windows)  {statistics.median(single):7.1f} {max(single):7.1f}  {max(every):7.1f}")
            if place != "HIGH":
                (page if place == "ABOVE_NORMAL" else ordinary)[cell] = p99(every) if place == "ABOVE_NORMAL" else max(single)
    say("\n== a start: seconds from the press to the pupil's first line, the median, the worst, each")
    took_s = {}
    for label, took in sorted(spike_starts.TOOK.items()):
        lines = [seen for seen, _ in took]
        took_s[label] = statistics.median(lines)
        say(f"  {label:40} {statistics.median(lines):6.2f} {max(lines):6.2f}   " + " ".join(f"{each:.2f}" for each in lines))
    for way, took in stops.items():
        if took:
            say(f"  „Stopp“, {way:20} median {statistics.median(took):.3f} s, worst {max(took):.3f} s, of {len(took)}; over 1 s: {sum(each > 1.0 for each in took)}")
    mine = [cell for cell in cells if cell[0] == product_s and cell[1] in KINDS]
    java = [took_s.get(f"java, {way}", float("nan")) for way in (below, product_s, normal)]
    holds = {"the page's clock": all(page.get(cell, 1e9) < 50 for cell in mine), "the ordinary clock": all(ordinary.get(cell, 1e9) < 100 for cell in mine),
             "Stopp": bool(stops[product_s]) and max(stops[product_s]) < 1.0, "Java's start": abs(java[1] - java[2]) < abs(java[1] - java[0])}
    say(f"\nBY THE RULE, on this machine: {holds}; the page's {[page.get(cell) for cell in mine]}, the ordinary at worst {[ordinary.get(cell) for cell in mine]}, Java below / product / normal {java}")
    say(f"red: {red}" if red else "every window was measured")
    return 1 if red else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--clock"]:
        import full_pc  # noqa: F401 - it puts the engine on the path
        import sandbox_rig  # noqa: F401
        beats()
    else:
        sys.exit(main())
