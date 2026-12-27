# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B13: two hours with both arms on a slow Windows laptop, this window minimised (spec B, B17; appendix proofs §2).

WAITS FOR THE LEADER ARM. Ten minutes of teleoperation and ten minutes in which the follower only holds, in turn. The leader may lie
still; move it now and then in the teleoperation parts. Counted: gaps in the board's 100 messages a second (over 100 ms, over 250
ms), COM ports that went away and came back (what Windows' selective suspend of USB does shows as one), and what the board latched.
Bars: no port went away; at most one gap over 250 ms an hour. Windows' own setting for selective suspend is written down.

    python native/bench/b13_windows_soak.py --bench --arm-serial V1-0001 --pc-model "…"
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import bench_bus, hat_arm, hat_link, keyboard, pair, record  # noqa: E402

GATE = "B13"
HOURS = 2.0
PART_S = 600.0
WARNING_S = 10.0                     # from the beep to the arm's motion
LOOK_S = 5.0
STALL_MS, LONG_STALL_MS = 100.0, 250.0
BAR_LONG_AN_HOUR = 1.0
# Windows' power scheme: the USB settings' sub-group and „USB selective suspend setting".
SUSPEND = ["powercfg", "/query", "SCHEME_CURRENT", "2a737441-1930-4402-8d77-b2bebba308a3", "48e6b7a6-50f5-4782-a5d4-53bb8f07e226"]


def gaps(arrivals_ns):
    """The gaps (ms) between two messages that are longer than ``STALL_MS``, with when they began (s from the first)."""
    return [(round((a - arrivals_ns[0]) / 1e9, 3), round((b - a) / 1e6, 1)) for a, b in zip(arrivals_ns, arrivals_ns[1:])
            if b - a > STALL_MS * 1e6]


def judge(stalls, vanished, hours):
    """({numbers}, [failures])."""
    long = [ms for _t, ms in stalls if ms > LONG_STALL_MS]
    out = {"gaps_over_100_ms": len(stalls), "gaps_over_250_ms": len(long), "longest_gap_ms": max((ms for _t, ms in stalls), default=0.0),
           "ports_that_went_away": len(vanished)}
    failures = [f"a COM port went away {len(vanished)} time(s)"] if vanished else []
    if hours and len(long) > BAR_LONG_AN_HOUR * max(1.0, hours):
        failures.append(f"{len(long)} gaps over {LONG_STALL_MS:.0f} ms in {hours:.1f} h, {BAR_LONG_AN_HOUR:.0f} an hour is the most")
    return out, failures


def suspend_setting(runner=subprocess.run):
    if sys.platform != "win32":
        return "not Windows"
    try:
        return runner(SUSPEND, capture_output=True, text=True, timeout=20).stdout.strip()[-400:]
    except (OSError, subprocess.SubprocessError) as exc:
        return f"not read: {exc}"


def announcement(_args):
    return pair.announcement("It comes to where the leader stands and follows it for ten minutes, holds for ten, and so on for two hours. Before it moves "
                             f"again after a rest it beeps, and waits {WARNING_S:.0f} s.")


def run(link, args, started_at, ask=keyboard.ask, script=__file__):
    keyboard.go(ask, announcement(args).question())
    link.energise()
    begin = link.clock.now()
    stalls, vanished, latched, parts, ended = [], [], set(), [], None
    last_arrival = None
    seconds, teleop = args.hours * 3600.0, True
    try:
        while link.clock.now() - begin < seconds:
            name = "teleoperation" if teleop else "holding"
            if teleop:
                link.teleop()
            link.say(f"  {(link.clock.now() - begin) / 60:5.0f} min: {name} for {args.part_s / 60:.0f} min" +
                     ("; move the leader now and then" if teleop else ""))
            part_end = min(link.clock.now() + args.part_s, begin + seconds)
            links = len(link.link_states)
            # nobody is asked in the two hours: he hears it instead, at the end of a rest
            warning_at = part_end - WARNING_S if not teleop and part_end < begin + seconds else None
            while link.clock.now() < part_end:
                if warning_at is not None and link.clock.now() >= warning_at:
                    link.say(f"\a\aIN {WARNING_S:.0f} SECONDS THE ARM MOVES to where the leader stands: nobody beside it, the leader still")
                    warning_at = None
                link.wait(min(LOOK_S, part_end - link.clock.now(), max(0.05, (warning_at or part_end) - link.clock.now())))
                arrivals = ([last_arrival] if last_arrival else []) + [f.arrival_mono_ns for f in link.followers]
                if arrivals:
                    offset = link.clock.now() - begin - (arrivals[-1] - arrivals[0]) / 1e9
                    stalls += [(round(offset + t, 1), ms) for t, ms in gaps(arrivals)]
                    last_arrival = arrivals[-1]
                for f in link.followers:
                    latched |= set(hat_arm.latches(f.latch_mask))
                del link.followers[:-1], link.leaders[:-1], link.healths[:-1]
                if len(link.followers):
                    last_arrival = link.followers[-1].arrival_mono_ns
                vanished += [(round(at - begin, 1), *state) for at, *state in link.link_states[links:]
                             if state and ("absent" in state[:2] or "lost" in state[:2])]
                links = len(link.link_states)
                if teleop and link.still_on() is not None:
                    break
            parts.append({"part": name, "ended": link.still_on() if teleop else None})
            if teleop:
                link.teleop_off()
                latches = hat_arm.latches(link.followers[-1].latch_mask)
                if latches:
                    link.client.clear_latch(latches)          # one that stays is what the next ``teleop`` ends on
            teleop = not teleop
    except (KeyboardInterrupt, EOFError, pair.BenchStop) as exc:
        ended = exc
    hours = (link.clock.now() - begin) / 3600.0
    summary, failures = judge(stalls, vanished, hours)
    if isinstance(ended, pair.BenchStop):
        failures.append(str(ended))
    summary.update(hours=round(hours, 2), parts=parts, latched=sorted(latched), failures=failures, ended_by=None if ended is None else
                   type(ended).__name__, usb_selective_suspend=suspend_setting())
    verdict = "fail" if failures else "pass" if ended is None else "no_bar"
    folder = record.write_record(
        GATE, script, started_at=started_at, rig=record.rig(args, board="hat_a"), firmware=None,
        parameters={"hours": args.hours, "part_s": args.part_s, "port": args.port, **link.image}, summary=summary,
        proposed_bar={"ports_that_went_away": 0, "gaps_over_250_ms_an_hour": BAR_LONG_AN_HOUR}, verdict=verdict,
        raw_tables={"gaps": (["t_s", "gap_ms"], stalls), "links": (["t_s", "follower", "leader", "code"], [list(v)[:4] for v in vanished])},
        notes=args.notes, records_dir=args.records_dir)
    link.say(f"{GATE}: {summary['gaps_over_100_ms']} gaps over 100 ms, {summary['gaps_over_250_ms']} over 250, longest "
             f"{summary['longest_gap_ms']} ms, ports gone {summary['ports_that_went_away']}: {verdict}\nrecord: {folder}")
    if ended is not None:
        raise ended
    link.end(ask)
    return verdict


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    pair.add_arguments(ap)
    ap.add_argument("--hours", type=float, default=HOURS)
    ap.add_argument("--part-s", type=float, default=PART_S)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = hat_link.utc_now()
    record.preflight(GATE, __file__, started_at=started_at, rig=record.rig(args, board="hat_a"), parameters={}, notes=args.notes,
                     records_dir=args.records_dir)
    try:
        verdict = pair.session(args, lambda link: run(link, args, started_at), gate=GATE)
    except (pair.BenchStop, OSError) as exc:
        print(f"STOPPED: {exc}")
        return 2
    return 1 if verdict == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
