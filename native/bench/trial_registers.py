# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Sets a servo register for a trial, and puts it back whatever happened (spec B, B17: X1 and X2; ``lib/trial.py``).

    python native/bench/trial_registers.py set p16 --bench --port COM6 --arm-serial V1-0001
    python native/bench/trial_registers.py restore --bench --port COM6 --arm-serial V1-0001
    python native/bench/trial_registers.py check --bench --port COM6 --arm-serial V1-0001

It talks to the servos themselves: the HAT's servo socket with SW1 in the set-up position (or the plain adapter), the arm limp
and lying. ``set`` reads every register of the six servos, writes all of it to the disk, and only then writes the trial value,
with the servos' write lock on (``Lock`` 1): the vendor's table says such a value is gone with the next power cycle. The 12 V must
stay on until the trial's run is over. From ``set`` on no other bench program starts (``bench_bus.require_bench``) until
``restore`` has closed the trial. ``restore`` writes the old values back so that they last, asks for one power cycle, reads all six
servos again and closes the trial only when every register is what it was. ``check`` reads and changes nothing.

``set`` that is interrupted half-way leaves a trial that ``restore`` closes: the note was on the disk first. A servo that does not
answer stops both: nothing is closed on a guess.
"""

from __future__ import annotations

import argparse
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b9_register_dump as b9  # noqa: E402
from lib import announce, bench_bus, keyboard, record, records, trial  # noqa: E402

GATE = "TRIAL"
IDS = (1, 2, 3, 4, 5, 6)
LAST = 86
# What changes by itself or by the board's writes, and is no setting of the arm: 40 to 70, and what the vendor leaves undefined.
LIVE = frozenset(range(40, 80))
TIMEOUT_S = 0.2                      # a servo answers a lasting write only once it is stored (the provisioning tool's timeout)
ACCELERATION, MARK = 41, 77          # a value in the servos' RAM: a power cycle forgets it, and only a power cycle
ASKED_FOR_POWER = 3
POWER_CYCLE = ("Now the proof that the old values last: switch the 12 V off, wait 5 seconds, switch it on again (leave SW1 and the USB "
               "cables alone), then press Enter ")


class Stop(RuntimeError):
    """The sentence the operator reads."""


def dump(bus):
    """{sid: the registers 0 to 86} of all six servos; ``Stop`` when one register of one of them was not read."""
    out = {}
    for sid in IDS:
        values = bus.dump(sid, 0, LAST + 1)
        if None in values:
            raise Stop(f"servo {sid} does not answer (register {values.index(None)}): is SW1 in the set-up position, the 12 V on, and "
                       "is this the HAT's servo socket?")
        out[sid] = values
    return out


def settings(values):
    return {a: v for a, v in enumerate(values) if a not in LIVE}


def limp_or_stop(registers):
    stiff = [sid for sid in IDS if registers[sid][40] != 0]
    if stiff:
        raise Stop(f"servo(s) {stiff} are under power: let the arm go limp and lay it down first")


def write_one(bus, sid, register, value, lasting=False):
    """One EEPROM byte: with the write lock on (gone at the next power cycle) or, ``lasting``, off for that one write. Read back."""
    fb = bus.fb
    bus.write(sid, fb.REG_LOCK, b"\x00" if lasting else b"\x01")
    try:
        bus.write(sid, register, bytes([value]))
    finally:
        bus.write(sid, fb.REG_LOCK, b"\x01")
    got = bus.dump(sid, register, 1)[0]
    if got != value:
        raise Stop(f"servo {sid} does not take register {register}: {value} was written, it reads {got}")


def differences(now, old):
    """[(sid, register, the old value, the value now)] of the settings."""
    out = []
    for sid in IDS:
        was = settings(old[str(sid)])
        out += [(sid, a, was[a], v) for a, v in settings(now[sid]).items() if was[a] != v]
    return out


def stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def the_arms_own_or_stop(now, args, register, value):
    """What ``set`` calls the old values is written back for good, so it has to be the arm's own: no servo carries the trial value
    already (a trial of another records folder), and every setting is what this arm's own dump says."""
    carry = [sid for sid in IDS if now[sid][register] == value]
    if carry:
        raise Stop(f"servo(s) {carry} read register {register} = {value} already, so nobody knows here what they had before. Switch the 12 V off, "
                   "wait 5 seconds, switch it on again: a value that was only tried is gone then. Start this again; if it says so once more, "
                   "tell the build session")
    doc = records.newest(records.load(args.records_dir), b9.GATE, args.arm_serial, servos="arm")
    if doc is None:
        raise Stop(f"no register dump of {args.arm_serial} since its last change: nobody could tell its old values from a trial's. First: "
                   f"python native/bench/b9_register_dump.py --servos arm --bench --port {args.port} --arm-serial {args.arm_serial}")
    settled = {name for addr, name in b9.NAMED.items() if addr not in LIVE}
    other = [f"servo {sid} {name}: {found}, the dump has {was}" for sid in IDS for name, found in b9.named(now[sid]).items()
             if name in settled and (was := doc["summary"]["servos"].get(str(sid), {}).get(name, found)) != found]
    if other:
        raise Stop(f"this arm is not what its dump {doc['record_id']} says: {'; '.join(other[:4])}. Is it another arm, or was a servo changed? "
                   "Then: python native/bench/sitting.py changed, and the dump again")


def set_trial(bus, args, say=print):
    register, value, why = trial.TRIALS[args.what]
    now = dump(bus)
    limp_or_stop(now)
    the_arms_own_or_stop(now, args, register, value)
    note = {"schema": trial.SCHEMA, "trial": args.what, "register": register, "value": value, "why": why, "opened_at": stamp(),
            "arm_serial": args.arm_serial, "old": {str(sid): now[sid] for sid in IDS}, "written": []}
    trial.write(note, records_dir=args.records_dir)
    say(f"The old values are on the disk. Register {register} was {sorted({now[sid][register] for sid in IDS})}.")
    for sid in IDS:
        write_one(bus, sid, register, value)
    note["written"] = list(IDS)
    trial.write(note, records_dir=args.records_dir)
    say(f"All six servos carry register {register} = {value}. LEAVE THE 12 V ON. Move SW1 back to the ESP32 position (only beside a "
        f"limp arm), run the trial's program with --trial {args.what}, then: {trial.RESTORE}")


def restore(bus, args, ask=keyboard.ask, say=print):
    """Puts the open trial's old values back, lasting, and closes it once a power cycle has shown them again."""
    note = trial.note(args.records_dir)
    if note is None:
        say("No trial is open: nothing to put back.")
        return
    if note["arm_serial"] != args.arm_serial:
        raise Stop(f"the open trial belongs to the arm {note['arm_serial']}, you named {args.arm_serial}: put that arm on, or name it")
    found = dump(bus)
    limp_or_stop(found)
    for sid, register, old, value in differences(found, note["old"]):
        if register != note["register"]:
            raise Stop(f"servo {sid} reads register {register} = {value}, before the trial it was {old}: this program changed only "
                       f"register {note['register']}. Is this another arm? Tell the build session")
    if "found_at_restore" not in note:      # on the disk before the first write: whether the run counts, whatever happens to the 12 V now
        note.update(restore_began_at=stamp(), found_at_restore={str(sid): found[sid][note["register"]] for sid in IDS})
        trial.write(note, records_dir=args.records_dir)
    for sid in IDS:
        write_one(bus, sid, note["register"], note["old"][str(sid)][note["register"]], lasting=True)
    say("The old values are back in all six servos.")
    for _ in range(ASKED_FOR_POWER):
        for sid in IDS:
            bus.write(sid, ACCELERATION, bytes([MARK]))
        ask(POWER_CYCLE)
        now = dump(bus)
        if all(now[sid][ACCELERATION] != MARK for sid in IDS):
            break
        say("The servos did not lose their power: the 12 V was not off, or not long enough.")
    else:
        raise Stop("without a power cycle nobody knows that the old values last: the trial stays open")
    wrong = differences(now, note["old"])
    if wrong:
        raise Stop("after the power cycle these registers are not what they were: "
                   + ", ".join(f"servo {sid} register {a}: {now} instead of {old}" for sid, a, old, now in wrong)
                   + ". The trial stays open; run restore once more, and tell the build session if it says so again")
    note.update(closed_at=stamp())
    path = trial.close(note, f"{note['trial']}-{re.sub('[^0-9]', '', note['opened_at'])}.json", args.records_dir)
    say(f"The trial is closed: every register is what it was. Its note: {path}")
    if set(note["found_at_restore"].values()) != {note["value"]}:
        say(f"BUT THE TRIAL VALUE WAS GONE before this ({note['found_at_restore']}): the 12 V was off in between, so a run made with "
            f"--trial {note['trial']} counts for nothing. Set it again and run it again, with the 12 V on all the time")


def check(bus, args, say=print):
    """Reads the servos and says what they carry."""
    note = trial.note(args.records_dir)
    now = dump(bus)
    if note is None:
        say("No trial is open. " + "; ".join(f"register {r}: {[now[sid][r] for sid in IDS]}" for r, _v, _w in trial.TRIALS.values()))
        return
    register = note["register"]
    say(f"Open trial {note['trial']} (since {note['opened_at']}): register {register} reads {[now[sid][register] for sid in IDS]}, the "
        f"trial value is {note['value']}, before it was {[note['old'][str(sid)][register] for sid in IDS]}")
    if any(now[sid][register] != note["value"] for sid in IDS):
        say("NOT all six carry the trial value (a power cycle?): run restore, then set again")


def announcement(_args):
    return announce.Announcement("Nothing moves: one register of the six servos is written, and only when all of them say that their torque is off.", None, announce.LIMP)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="do", required=True)
    for name in ("set", "restore", "check"):
        one = sub.add_parser(name)
        if name == "set":
            one.add_argument("what", choices=sorted(trial.TRIALS))
        bench_bus.add_port_arguments(one)
        record.add_rig_arguments(one)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None, open_bus=None, ask=keyboard.ask):
    args = parse_args(argv)
    if not args.bench:
        raise SystemExit(bench_bus.BENCH_FLAG_REFUSAL)
    try:
        return does(args, open_bus, ask)
    except (KeyboardInterrupt, EOFError):
        print(trial.still_open(args.records_dir))
        raise


def does(args, open_bus, ask):
    if args.do == "set":
        trial.check(None, args.records_dir)          # one trial at a time
    bus = (open_bus or (lambda: bench_bus.open_servos(args.port, IDS, timeout_s=TIMEOUT_S, eeprom_ids=IDS)))()
    try:
        if args.do == "set":
            set_trial(bus, args)
        elif args.do == "restore":
            restore(bus, args, ask)
        else:
            check(bus, args)
    except (Stop, OSError, ValueError, bus.fb.FeetechBusError) as exc:
        print(f"STOPPED: {exc}")
        still = args.do != "check" and _open(args)
        if still:
            print(f"The trial is still open. When the cause is gone: {trial.RESTORE}")
        return 2
    finally:
        bus.close()
    return 0


def _open(args):
    try:
        return trial.note(args.records_dir) is not None
    except (OSError, ValueError):
        return True


__all__ = ["set_trial", "restore", "check", "main"]

if __name__ == "__main__":
    sys.exit(main())
