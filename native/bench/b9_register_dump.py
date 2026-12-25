# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B9: the facts — every servo's registers 0–86, the HAT's chip, the USB descriptors (spec B, B02;
appendix proofs §2, revision 7).

Read only: registers 0–86 (71–86 hold the factory block X1 depends on: ``Maximum_Velocity_Limit`` 84,
``Maximum_Acceleration`` 85, ``Acceleration_Multiplier`` 86) of

- ``--servos loose``: one loose servo alone on the plain adapter (a factory STS3215, then a factory STS3250);
- ``--servos arm``: the provisioned pilot V1, ids 1–6;

plus the USB descriptors (VID:PID, serial number, description) of every port the PC sees — plug in both of
the HAT's sockets and the adapter first — and, with ``--hat-port``, ``esptool chip-id`` and ``flash-id`` of the
HAT (esptool resets the ESP32 into its download mode and back; the HAT's ESP32 socket, SW1 in the ESP32
position, 12 V on or off). No bar: the dump feeds the bus simulator's defaults (F10's ``Protection_Current``,
the dead zones, the planner registers), the flash size, the chip revision, ``ARMLINK_USB_IDS`` and the per-model
firmware versions.

    python native/bench/b9_register_dump.py --bench --port COM7 --servos arm --arm-serial V1-0001 --hat-port COM5
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_bus, record  # noqa: E402

GATE = "B9"
FIRST, LAST = 0, 86
ARM_IDS = (1, 2, 3, 4, 5, 6)
SCAN_IDS = range(0, 253)
# The registers the summary names (the vendor's memory table; the raw dump keeps all 87).
NAMED = {0: "firmware_major", 1: "firmware_minor", 3: "model", 5: "id", 7: "return_delay", 9: "min_position_limit",
         11: "max_position_limit", 13: "max_temperature", 14: "max_voltage_limit", 15: "min_voltage_limit", 16: "max_torque_limit", 18: "phase", 19: "unload_condition",
         21: "p_coefficient", 22: "d_coefficient", 23: "i_coefficient", 24: "minimum_startup_force",
         26: "cw_dead_zone", 27: "ccw_dead_zone", 28: "protection_current", 30: "angular_resolution",
         31: "homing_offset", 33: "operating_mode", 34: "protective_torque", 35: "protection_time",
         36: "overload_torque", 37: "speed_loop_p", 38: "overcurrent_protection_time", 39: "speed_loop_i", 41: "acceleration", 48: "torque_limit",
         55: "lock", 62: "present_voltage", 84: "maximum_velocity_limit", 85: "maximum_acceleration", 86: "acceleration_multiplier"}
TWO_BYTE = {3, 9, 11, 16, 28, 31, 48}
ESPTOOL_COMMANDS = ("chip-id", "flash-id")


def servo_ids(bus, mode):
    if mode == "arm":
        return list(ARM_IDS)
    found = [sid for sid in SCAN_IDS if bus.ping(sid)]
    if len(found) != 1:
        raise SystemExit(f"--servos loose: ONE servo alone on the adapter; {len(found)} answered ({found[:8]})")
    return found


def named(values):
    out = {}
    for addr, name in NAMED.items():
        lo = values[addr]
        if addr in TWO_BYTE:
            hi = values[addr + 1]
            out[name] = None if lo is None or hi is None else lo | hi << 8
        else:
            out[name] = lo
    return out


def usb_ports():
    """Every serial port's USB descriptors, from pyserial (an empty list where pyserial is absent)."""
    try:
        from serial.tools import list_ports  # noqa: PLC0415 - the bench PC's one third-party dependency
    except ImportError:
        return []
    return [{"device": p.device, "vid": None if p.vid is None else f"{p.vid:04X}",
             "pid": None if p.pid is None else f"{p.pid:04X}", "serial_number": p.serial_number,
             "description": p.description, "manufacturer": p.manufacturer, "location": p.location,
             "hwid": p.hwid} for p in list_ports.comports()]


def esptool(port, command, runner=subprocess.run):
    """``python -m esptool --chip esp32 --port <port> <command>``: (exit code, its output)."""
    done = runner([sys.executable, "-m", "esptool", "--chip", "esp32", "--port", port, command],
                  capture_output=True, text=True, timeout=120)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def announcement(_args):
    return announce.Announcement("Nothing moves: it only reads.", None, announce.LIMP)


def run(bus, args, started_at, ports=usb_ports, runner=subprocess.run, script=__file__):
    ids = servo_ids(bus, args.servos)
    rows, servos = [], {}
    for sid in ids:
        values = bus.dump(sid, FIRST, LAST - FIRST + 1)
        rows += [[sid, addr, value] for addr, value in zip(range(FIRST, LAST + 1), values)]
        servos[str(sid)] = named(values)
        servos[str(sid)]["unread_registers"] = [a for a, v in zip(range(FIRST, LAST + 1), values) if v is None]
    port_rows = ports()
    esp = {}
    if args.hat_port:
        for command in ESPTOOL_COMMANDS:
            code, text = esptool(args.hat_port, command, runner)
            esp[command] = {"exit_code": code, "output": text}
    summary = {"servos": servos, "usb_ports": port_rows, "esptool": esp}
    tables = {"registers": (["sid", "addr", "value"], rows),
              "usb_ports": (["device", "vid", "pid", "serial_number", "description", "manufacturer", "location",
                             "hwid"], [[p[k] for k in ("device", "vid", "pid", "serial_number", "description",
                                                       "manufacturer", "location", "hwid")] for p in port_rows])}
    folder = record.write_record(
        GATE, script, started_at=started_at, rig=record.rig(args), firmware=None,
        parameters={"servos": args.servos, "ids": ids, "registers": [FIRST, LAST], "hat_port": args.hat_port,
                    "port": args.port},
        summary=summary, proposed_bar={}, verdict="no_bar", raw_tables=tables, notes=args.notes,
        records_dir=args.records_dir)
    print(f"{len(ids)} servo(s) dumped, {len(port_rows)} port(s) described\nrecord: {folder}", flush=True)
    return summary


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    bench_bus.add_port_arguments(ap)
    ap.add_argument("--servos", choices=("loose", "arm"), required=True)
    ap.add_argument("--hat-port", default=None, help="the HAT's ESP32 port: esptool chip-id and flash-id")
    record.add_rig_arguments(ap)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = record.utc_now()
    bus = bench_bus.open_servos(args.port, ARM_IDS) if args.servos == "arm" else bench_bus.open_servos(
        args.port, SCAN_IDS, loose=True, cable="the ONE loose servo's cable", switch="Does it hang on the HAT: does SW1 stand in the set-up position? ")
    try:
        run(bus, args, started_at)
    finally:
        bus.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
