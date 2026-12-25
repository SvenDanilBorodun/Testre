# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B3 (= spike S13b): does opening the COM port reset the HAT's ESP32? (spec B, B03; appendix
proofs §2 B3).

1 000 open/close cycles with DTR and RTS deasserted BEFORE open (the arm link's way), then 1 000
with pyserial's defaults. Each cycle: open, PROBE, HELLO, read the board's random ``boot_id`` and
``uptime_ms``, close. A reset is a changed ``boot_id`` (and ``uptime_ms`` going back) — never
``boot_count`` or ``reset_reason``: an EN-pin reset reads power-on on the ESP32 and RTC_NOINIT
survives software restarts only (FX-A6). Also counted: cycles in which the board answered nothing
until one EN pulse (the ROM download mode a DTR/RTS sequence can enter), and cycles it never
answered. Run it on the owner's Windows PC as a standard user, on any firmware (diag is fine).

The ``boot_id`` is the board's own word, so at the end one EN pulse is given on purpose: it must show in it.

Proposed bar: deasserted 0 resets; defaults: the count is recorded (expected above 0: any foreign
program can reset the board; adopt-and-hold makes that harmless).

    python native/bench/b3_port_open_reset.py --port COM5
"""

from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_bus, hat_link, keyboard  # noqa: E402

PHASES = (("deasserted", True), ("pyserial_defaults", False))
PROBE_WINDOW_S = 1.2   # three PROBEs: a board that just reset needs ROM + bootloader + its ≈ 0.2 s probe
AFTER_PULSE_S = 1.5


MUTE = ("The board does not answer, not after a restart either: NOBODY KNOWS WHETHER THE ARM STANDS. If it stands, it can fall at any moment: a hand under its forearm, "
        "the 12 V off, lay it down.\nIs the USB cable in the HAT's ESP32 socket? Does SW1 stand in the ESP32 position (only beside a limp arm)? Put right what is not. If all of "
        "it is right: Ctrl+C, the 12 V off, call the build session. Type again and Enter to look once more: ")
SLEPT = ("The board answered only after a restart by this program: it was in its download mode. That counts as a failed cycle, because the opening may have done it. Did it "
         "sleep before (a flash that was broken off)? Then run this once more.")


def heard(ser, link, clock=time.monotonic_ns):
    """PROBE (an EN pulse only when nothing answers) and HELLO on an open port: a dict of what happened."""
    row = {"t_mono_ns": clock(), "answered": False, "en_pulse": False, "boot_id": None, "uptime_ms": None}
    if link.probe(attempts=3, spread=PROBE_WINDOW_S) is None:
        row["en_pulse"] = True
        hat_link.en_pulse(ser)
        link.drain()
        if link.probe(attempts=3, spread=AFTER_PULSE_S) is None:
            return row
    ack = link.hello()
    return dict(row, answered=True, boot_id=ack["boot_id"], uptime_ms=ack["uptime_ms"])


def one_cycle(opener, deasserted, clock=time.monotonic_ns):
    """Open, ``heard``, close."""
    ser = opener(deasserted)
    try:
        return heard(ser, hat_link.HatLink(ser), clock)
    finally:
        ser.close()


def first_cycle(opener, ask):
    """The first of the cycles with the lines deasserted, once the board answers; and before the port closes again the question whether the arm stands: the
    cycles send the board no heartbeat. The port is opened for each look: a cable that was out and is in again has ended the one that was open."""
    ser = opener(True)                 # a wrong port ends the program here
    while True:
        if ser is not None:
            with hat_link.opened(ser) as link:
                row = heard(ser, link)
                if row["answered"]:
                    if row["en_pulse"]:
                        print(SLEPT)
                    hat_link.limp_first(lambda: hat_link.seen(link), ask, hands=False)
                    return row
        keyboard.go(ask, MUTE)
        try:
            ser = opener(True)
        except OSError as exc:         # its cable is still out
            print(exc)
            ser = None


def count(rows, last=None):
    """Resets in one phase: boot_id changed since the previous answer (``last``: the previous phase's
    final one), not caused by our own pulse. Returns (summary, the last answered row)."""
    resets = uptime_back = download_mode = silent = 0
    for row in rows:
        if not row["answered"]:
            silent += 1
            continue
        if row["en_pulse"]:
            download_mode += 1
        elif last is not None and row["boot_id"] != last["boot_id"]:
            resets += 1
        if last is not None and row["uptime_ms"] < last["uptime_ms"] and not row["en_pulse"]:
            uptime_back += 1
        row["reset"] = last is not None and row["boot_id"] != last["boot_id"] and not row["en_pulse"]
        last = row
    return {"cycles": len(rows), "resets": resets, "uptime_back": uptime_back,
            "download_mode_entries": download_mode, "never_answered": silent}, last


def clean(phase):
    """No reset in a phase, by either signal, and an answer every time."""
    return not any(phase[key] for key in ("resets", "uptime_back", "download_mode_entries", "never_answered"))


def an_ordered_reset_shows(opener, last):
    """The detector's own proof: an EN pulse, and another ``boot_id`` than before."""
    ser = opener(True)
    try:
        hat_link.en_pulse(ser)
    finally:
        ser.close()
    after = one_cycle(opener, True)
    return after["answered"] and last is not None and after["boot_id"] != last["boot_id"]


def announcement(_args):
    return announce.Announcement("Nothing moves: the port is opened and closed 2 000 times.", None, announce.LIMP)


def run(opener, args, started_at, ask=keyboard.ask, script=__file__):
    before = [first_cycle(opener, ask)]
    phases = {}
    rows_out = []
    ack = ended = None
    last = None
    for phase, deasserted in PHASES:
        print(f"{phase}: {args.cycles} open/close cycles …", flush=True)
        rows, before = before, []
        try:
            while len(rows) < args.cycles and ended is None:
                rows.append(one_cycle(opener, deasserted))
        except KeyboardInterrupt as exc:      # the cycles so far are kept
            ended = exc
        phases[phase], last = count(rows, last)
        print(f"  {phases[phase]}", flush=True)
        rows_out += [[phase, i, r["t_mono_ns"], int(r["answered"]), int(r["en_pulse"]),
                      "" if r["boot_id"] is None else f"{r['boot_id']:08x}",
                      "" if r["uptime_ms"] is None else r["uptime_ms"], int(r.get("reset", False))]
                     for i, r in enumerate(rows)]
    shows = phases["ordered_reset_shows"] = an_ordered_reset_shows(opener, last)
    if not shows:
        print("an ordered reset did not change the boot_id: nothing above can be believed")
    left = [phase for phase, _ in PHASES if phases[phase]["cycles"] != args.cycles]
    whole = not left
    if ended is not None:
        phases.update(ended_by="Ctrl+C", not_run={phase: f"{phases[phase]['cycles']} of {args.cycles} cycles" for phase in left})
    verdict = "fail" if not shows or not clean(phases["deasserted"]) else "pass" if whole else "no_bar"
    print(f"verdict by script: {verdict} (bar: 0 resets with DTR/RTS deasserted; defaults recorded: "
          f"{phases['pyserial_defaults']['resets']} resets)")
    with hat_link.opened(opener(True)) as link:
        if link.probe(attempts=3, spread=PROBE_WINDOW_S) is not None:
            ack = link.hello()
    folder = hat_link.write_record(
        "B3", script, started_at=started_at, rig=hat_link.rig_from(args, ack),
        firmware=hat_link.firmware_of(ack, args.image_sha256) if ack else None,
        parameters=dict(hat_link.image_words(ack) if ack else {}, cycles=args.cycles, port=args.port, standard_user=args.standard_user),
        summary=phases, proposed_bar={"deasserted_resets": 0, "pyserial_defaults": "recorded"}, verdict=verdict,
        raw_tables={"cycles": (["phase", "i", "t_mono_ns", "answered", "en_pulse", "boot_id", "uptime_ms", "reset"],
                               rows_out)},
        notes=args.notes, records_dir=args.records_dir)
    print(f"record: {folder}")
    if ended is not None:
        raise ended
    return verdict


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", required=True, help="the HAT's ESP32 port (Windows: COMn)")
    ap.add_argument("--cycles", type=int, default=1000)
    ap.add_argument("--standard-user", choices=("yes", "no"), default="yes",
                    help="run as a standard (non-admin) Windows user, as the bar asks")
    hat_link.add_rig_arguments(ap)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    started_at = hat_link.utc_now()
    verdict = run(lambda deasserted: hat_link.open_port(args.port, deasserted=deasserted), args, started_at)
    return 1 if verdict == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
