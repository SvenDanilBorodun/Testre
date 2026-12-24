# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S13c: the host link's latency to the HAT (A) (spec B, B03; appendix proofs §2 S13c).

10 000 DIAG_ECHO round trips of 64 bytes, one at a time, from the write to the arrival of the
reply, on a ``diag`` (or ``bench``) firmware. Run it on the school PC and on the slowest laptop,
once under Windows' own usbser driver and, if Windows installed it, once under WCH's CH343SER
(``--driver`` says which; the script cannot tell). Proposed bar: p99 < 5 ms.

    python native/bench/s13c_echo_latency.py --port COM5 --driver usbser
"""

from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_bus, hat_link, keyboard  # noqa: E402

BAR_P99_MS = 5.0


def percentile(sorted_values, q):
    """Nearest-rank percentile of a sorted list (q in 0..100)."""
    if not sorted_values:
        return None
    rank = max(1, -(-len(sorted_values) * q // 100))
    return sorted_values[int(rank) - 1]


def round_trips(link, count, size, clock=time.perf_counter_ns):
    """[(i, rtt_ns or None)]: one DIAG_ECHO at a time; None when no reply came within 1 s."""
    out = []
    payload = bytes((i * 7) & 0xFF for i in range(size))
    for i in range(count):
        cmd_id = 0x5130000 + i
        start = clock()
        link.send("DIAG_ECHO", {"cmd_id": cmd_id, "data": payload})
        got = link.wait(lambda n, f, c=cmd_id: n == "DIAG_ECHO_REPLY" and f["cmd_id"] == c, 1.0)
        rtt = clock() - start if got and got[1]["data"] == payload else None
        out.append((i, rtt))
        link.ack_for(cmd_id, 1.0)
    return out


def summarise(results):
    rtts = sorted(r for _, r in results if r is not None)
    ms = [r / 1e6 for r in rtts]
    lost = sum(1 for _, r in results if r is None)
    p99 = percentile(ms, 99)
    return {
        "round_trips": len(results),
        "lost": lost,
        "p50_ms": percentile(ms, 50),
        "p95_ms": percentile(ms, 95),
        "p99_ms": p99,
        "max_ms": ms[-1] if ms else None,
        "verdict": "pass" if lost == 0 and p99 is not None and p99 < BAR_P99_MS else "fail",
    }


def announcement(_args):
    return announce.Announcement("Nothing moves: this computer and the board send each other 10 000 echoes.", None, announce.LIMP)


def run(link, args, started_at, ask=keyboard.ask, script=__file__):
    ack = link.hello()
    print(hat_link.describe_hello(ack))
    if ack["variant"] not in (2, 3):
        raise SystemExit("DIAG_ECHO needs the diag (or bench) firmware: flash build/diag first")
    hat_link.limp_first(lambda: hat_link.seen(link), ask, hands=False)
    results = round_trips(link, args.count, args.size)
    summary = summarise(results)
    print(f"{summary['round_trips']} round trips, {summary['lost']} lost: p50 {summary['p50_ms']:.3f} ms, "
          f"p95 {summary['p95_ms']:.3f} ms, p99 {summary['p99_ms']:.3f} ms, max {summary['max_ms']:.3f} ms "
          f"→ {summary['verdict']} (proposed bar p99 < {BAR_P99_MS} ms)")
    folder = hat_link.write_record(
        "S13c", script, started_at=started_at, rig=hat_link.rig_from(args, ack),
        firmware=hat_link.firmware_of(ack, args.image_sha256),
        parameters=dict(hat_link.image_words(ack), count=args.count, size=args.size, driver=args.driver, port=args.port),
        summary=summary, proposed_bar={"p99_ms_below": BAR_P99_MS, "lost": 0}, verdict=summary["verdict"],
        raw_tables={"echo": (["i", "rtt_us"], [[i, "" if r is None else round(r / 1000, 1)] for i, r in results])},
        notes=args.notes, records_dir=args.records_dir)
    print(f"record: {folder}")
    return summary


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", required=True, help="the HAT's ESP32 port (Windows: COMn)")
    ap.add_argument("--count", type=int, default=10_000)
    ap.add_argument("--size", type=int, default=64, choices=range(0, 65), metavar="0..64")
    ap.add_argument("--driver", choices=("usbser", "CH343SER", "unknown"), default="unknown",
                    help="the driver Windows bound to the port (Device Manager → the port → Driver)")
    hat_link.add_rig_arguments(ap)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    started_at = hat_link.utc_now()
    with hat_link.opened(hat_link.open_port(args.port)) as link:
        if link.probe() is None:
            raise SystemExit("no PROBE_ACK: is the diag firmware flashed and SW1 in the ESP32 position?")
        summary = run(link, args, started_at)
    return 1 if summary["verdict"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
