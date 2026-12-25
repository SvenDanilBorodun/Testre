# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B1: the bus cycle on the HAT (A) (spec B, B03; appendix proofs §2 B1).

The ``diag`` firmware measures each DIAG_BUS_TIMING shape on the V1 follower's bus, 10 000
cycles at 100 Hz, twice: with the arm limp and resting, then while the operator moves it by hand
(the script asks). The firmware never energises the arm; its one write is shapes 4 and 5's
1-byte SYNC_WRITE of each servo's own Acceleration (register 41). An optional logic-analyser
capture of 50 cycles (t_turn per servo, the edge rise) goes into the record's notes.

Proposed bars: shape 4 p99 ≤ 3.0 ms, shape 5 p99 ≤ 4.0 ms, corrupt replies < 10⁻⁴ of the replies,
missed replies 0 with every servo powered (desk arithmetic 1.58 .. 2.60 ms, main spec §12 P6). Every one of these times is the
board's own word, so each run's length is held against this computer's clock: a board whose second is not a second, or that
skipped cycles, is not judged by its times. Ctrl+C keeps the runs that were finished.

    python native/bench/b1_bus_timing.py --port COM5 --arm-serial V1-0001
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_bus, hat_link, keyboard  # noqa: E402

SHAPES = {1: "SR(56,6) ids 1-6", 2: "SR(56,15) ids 1-6", 3: "READ(62,9)+READ(40,1) one servo",
          4: "SR(56,6) + SW(41, 1 B)", 5: "SR(56,15) + SW(41, 1 B)"}
REPLIES_PER_CYCLE = {1: 6, 2: 6, 3: 2, 4: 6, 5: 6}
BAR_P99_US = {4: 3000, 5: 4000}
BAR_CORRUPT_FRACTION = 1e-4
CLOCK_PPM = 2_000                  # as hat_arm.CLOCK_PPM: the board's crystal is good for 50
LINK_S = 0.1                       # the ACK's and the result's way to this computer
HIST_BIN_US = 250  # DIAG_RESULT.hist: 32 bins of 250 µs, the last open-ended (firmware core diag.h)
CONDITIONS = ("limp", "moved_by_hand")


def measure(link, shape, cycles, period_us, cmd_id):
    """One DIAG_BUS_TIMING run: the DIAG_RESULT fields and ``took_s``, how long it took by this computer (raises when the
    board refuses or goes quiet)."""
    link.send("DIAG_BUS_TIMING", {"cmd_id": cmd_id, "shape": shape, "cycles": cycles, "period_us": period_us})
    ack = link.ack_for(cmd_id, 2.0)
    begin = link.clock()
    if ack is None or ack["result"] != 0:
        name = "no ACK" if ack is None else hat_link.CODE_NAMES.get(ack["result"], ack["result"])
        raise RuntimeError(f"shape {shape}: refused ({name})")
    budget = cycles * period_us / 1e6 * 1.5 + 10
    got = link.wait(lambda n, f: n == "DIAG_RESULT" and f["cmd_id"] == cmd_id, budget)
    if got is None:
        raise RuntimeError(f"shape {shape}: no DIAG_RESULT within {budget:.0f} s")
    return dict(got[1], took_s=round(got[2] - begin, 3))


def clock_failure(res, period_us):
    """Why the board's own times of a run cannot be believed, or None: its length by this computer's clock."""
    right = (res["n"] - 1) * period_us / 1e6
    if abs(res["took_s"] - right) <= LINK_S + right * CLOCK_PPM / 1e6:
        return None
    return (f"{res['n']} cycles took {res['took_s']:.2f} s by this computer, {right:.2f} by the board: its clock is wrong or it "
            "skipped cycles, and its times mean nothing")


def judge(condition_results, cycles=None, period_us=10_000):
    """{condition: {shape: the run}} → (summary, verdict) against the proposed bars; ``cycles``: how many were asked
    for."""
    summary = {}
    failures = []
    for condition, by_shape in condition_results.items():
        rows = {}
        for shape, res in sorted(by_shape.items()):
            replies = res["n"] * REPLIES_PER_CYCLE[shape]
            corrupt_fraction = res["corrupt"] / replies if replies else None
            rows[str(shape)] = {
                "shape": SHAPES[shape], "n": res["n"], "p50_us": res["p50_us"], "p99_us": res["p99_us"],
                "max_us": res["max_us"], "missed": res["missed"], "corrupt": res["corrupt"],
                "corrupt_fraction": corrupt_fraction,
                "t_first_byte_median_us": list(res["t_first_byte_median_us"]), "took_s": res["took_s"],
            }
            if res["n"] == 0:
                failures.append(f"{condition} shape {shape}: nothing measured")
            elif cycles is not None and res["n"] != cycles:
                failures.append(f"{condition} shape {shape}: {res['n']} of {cycles} cycles")
            elif clock_failure(res, period_us):
                failures.append(f"{condition} shape {shape}: {clock_failure(res, period_us)}")
            if res["missed"]:
                failures.append(f"{condition} shape {shape}: {res['missed']} missed replies")
            if corrupt_fraction is not None and corrupt_fraction >= BAR_CORRUPT_FRACTION:
                failures.append(f"{condition} shape {shape}: corrupt fraction {corrupt_fraction:.2e}")
            if shape in BAR_P99_US and res["p99_us"] > BAR_P99_US[shape]:
                failures.append(f"{condition} shape {shape}: p99 {res['p99_us']} µs > {BAR_P99_US[shape]} µs")
        summary[condition] = rows
    summary["failures"] = failures
    return summary, ("pass" if not failures else "fail")


def announcement(_args):
    return announce.Announcement("Nothing moves by itself: the board only reads. In the second half your hands move the arm.", None, announce.LIMP)


def run(link, args, started_at, ask=keyboard.ask, script=__file__):
    ack = link.hello()
    print(hat_link.describe_hello(ack))
    if ack["variant"] not in (2, 3):
        raise SystemExit("DIAG_BUS_TIMING needs the diag (or bench) firmware: flash build/diag first")
    ack = hat_link.powered(ack, link.hello, ask)
    if ack["probe_code"] != hat_link.codes.PROBE_OK:
        print("WARNING: the board's probe is not ok — B1's bars assume every servo powered and provisioned")
    hat_link.limp_first(lambda: hat_link.seen(link), ask, hands=False)
    results, ended = {}, None
    try:
        measure_all(link, args, ask, results)
    except (KeyboardInterrupt, EOFError, OSError, RuntimeError) as exc:
        ended = exc
    summary, verdict = judge(results, args.cycles, args.period_us)
    missing = [f"{c} shape {s}" for c in CONDITIONS for s in args.shapes if s not in results.get(c, {})]
    if ended is not None:
        summary.update(ended_by=f"{type(ended).__name__} {ended}".strip(), not_run={left: "the program was ended before it" for left in missing})
        if isinstance(ended, (OSError, RuntimeError)):
            summary["failures"].append(str(ended))
        verdict = "fail" if summary["failures"] else "no_bar"
    print(f"verdict by script: {verdict}" + "".join(f"\n  - {f}" for f in summary["failures"]))
    header = ["condition", "shape", "n", "p50_us", "p99_us", "max_us", "missed", "corrupt", "took_s"] + \
        [f"hist_{k * HIST_BIN_US}us" for k in range(32)] + [f"t_first_byte_median_us_id{i}" for i in range(1, 7)]
    rows = [[c, s, r["n"], r["p50_us"], r["p99_us"], r["max_us"], r["missed"], r["corrupt"], r["took_s"], *r["hist"],
             *r["t_first_byte_median_us"]] for c, by in results.items() for s, r in sorted(by.items())]
    folder = hat_link.write_record(
        "B1", script, started_at=started_at, rig=hat_link.rig_from(args, ack),
        firmware=hat_link.firmware_of(ack, args.image_sha256),
        parameters={"cycles": args.cycles, "period_us": args.period_us, "shapes": args.shapes,
                    "conditions": list(CONDITIONS), "hist_bin_us": HIST_BIN_US, "port": args.port, **hat_link.image_words(ack)},
        summary=summary, proposed_bar={"shape4_p99_us": 3000, "shape5_p99_us": 4000,
                                       "corrupt_fraction_below": BAR_CORRUPT_FRACTION, "missed": 0, "clock_ppm": CLOCK_PPM},
        verdict=verdict, raw_tables={"bus_timing": (header, rows)}, notes=args.notes, records_dir=args.records_dir)
    print(f"record: {folder}")
    if ended is not None:
        raise ended
    return verdict


def measure_all(link, args, ask, results):
    """Every shape in both conditions, into ``results`` as they come."""
    cmd_id = 0xB1000
    for condition in CONDITIONS:
        if condition == "moved_by_hand":
            hat_link.limp_first(lambda: hat_link.seen(link), ask)
            ask("Next: move the arm by hand, slowly and through its range, for the whole run. "
                "Press Enter to start (Ctrl+C to stop) ")
        results[condition] = {}
        for shape in args.shapes:
            cmd_id += 1
            print(f"{condition}: shape {shape} ({SHAPES[shape]}), {args.cycles} cycles …", flush=True)
            res = measure(link, shape, args.cycles, args.period_us, cmd_id)
            results[condition][shape] = res
            print(f"  p50 {res['p50_us']} µs, p99 {res['p99_us']} µs, max {res['max_us']} µs, "
                  f"missed {res['missed']}, corrupt {res['corrupt']}, "
                  f"t_first_byte {list(res['t_first_byte_median_us'])}")


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", required=True, help="the HAT's ESP32 port (Windows: COMn)")
    ap.add_argument("--cycles", type=int, default=10_000)
    ap.add_argument("--period-us", type=int, default=10_000)
    ap.add_argument("--shapes", type=lambda s: [int(x) for x in s.split(",")], default=[1, 2, 3, 4, 5])
    hat_link.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    if not set(args.shapes) <= set(SHAPES):
        ap.error("shapes are 1..5")
    return args


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    started_at = hat_link.utc_now()
    try:
        with hat_link.opened(hat_link.open_port(args.port)) as link:
            if link.probe() is None:
                raise SystemExit("no PROBE_ACK: is the diag firmware flashed and SW1 in the ESP32 position?")
            verdict = run(link, args, started_at)
    except RuntimeError as exc:
        print(f"stopped: {exc}")
        return 2
    return 1 if verdict == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
