#!/usr/bin/env python3
"""Feetech vendor-bench provisioning — calibrate once, forever.

Serves the V1 Roboter-Studio arm; ``--arm`` selects the arm spec and defaults
to ``v1``.

Run ONCE per arm on the assembly bench, with the arm jigged to the mechanical
reference pose (every joint at its designed zero — the V1 folded flat, joint2
and joint3 at their window ends — and the claw fully CLOSED):

    python3 tools/feetech_provision.py --arm v1 --port /dev/ttyACM0 \
        --serial V1-0001 --signs 1,1,1,1,1,1

What it does, in this order (order matters — limits are interpreted in the
offset-corrected frame, and the offset must be baked under the SAME
position-reporting semantics the runtime will use):

1. Normalize ``Response_Status_Level`` (addr 8) to 1 if a servo ships 0 — a
   level-0 servo answers READ/PING but never acks a WRITE, so every awaited
   write below would time out. This repair necessarily runs un-awaited
   (unlock + level write), then read-verifies.
2. Torque OFF (verified), then **write Lock = 0 EXPLICITLY** (addr 55; 0 =
   EEPROM writes persist, 1 = protected — the polarity is inverted from
   intuition, and torque-off does NOT implicitly unlock).
3. Clear ``Phase`` bit 4 (multi-turn feedback mode) and normalize
   ``Angular_Resolution`` (addr 30) to 1, both BEFORE the offset step —
   read-modify-write / read-compare-write, only-when-needed. These are the TWO
   registers the vendor documents as changing the tick↔angle map, and the jig
   read that bakes the offset must happen under the SAME map the runtime will
   use (audit M1, which applies verbatim to the resolution). The other
   Phase bits are motor-drive configuration that must never be touched.
4. Read the jigged Present_Position of every servo and write ``Homing_Offset``
   so the reference pose reads its DESIGNED tick value; re-read and hard-fail
   unless the jig now reads designed ±4 ticks.
5. Write the DESIGNED ``Min/Max_Position_Limit`` from the URDF (never swept
   ranges — "how far the human waved it" is too sloppy for a student-facing
   IK model), via the ONE shared window implementation in ``feetech_bus``
   (the driver's boot probe verifies the same windows — audit H1).
6. Write the safety EEPROM in the same pass: ``Max_Torque_Limit`` (the
   pinch floor — rig gate VR5), ``Protection_Current``,
   ``Overload_Torque``, **``Operating_Mode = 0``** (position — a wheel-mode
   servo would turn boot-home into a continuous-rotation runaway that
   position limits cannot stop, audit H2), ``Return_Delay_Time = 0``.
7. Re-lock (Lock = 1). Every write was read back right after it. Lock found at
   1 again means the supply was gone since the unlock and the later writes may
   live only in RAM, where no read can tell: the run stops and asks for a power
   cycle.
8. FINAL jig re-verify across EVERY servo (the arm stays jigged for the
   whole run): every servo must still read designed ±4 ticks — closes any
   post-offset semantic shift a per-servo gate can miss.
9. Read every provisioned register of every servo once more (a lost or garbled
   reply is asked again); a value that did not hold stops the run (the record's
   ``safety_readback``). Either way the arm stays in the jig for the next run.
10. Emit the per-arm record (``profile_id``, ``role`` and one entry per servo:
   {id, homing_offset, range_min, range_max, model, firmware} + arm serial +
   sha256 checksum) — **the record is the commit point**: all servos written →
   read back → THEN persisted. A half-written arm has no valid record and fails
   loudly.
   Stored locally (``<arm>_records/<serial>.json``) and, when SUPABASE_URL +
   SUPABASE_SERVICE_ROLE_KEY are exported, upserted into the
   ``edu6_arm_records`` table (migration 036) keyed by the arm serial
   (the vendor STICKER serial); a leader's file and row are ``<serial>-leader``.
   That table is SHARED by every Feetech arm — it was named before the V1
   existed, and renaming a fielded table is worse than a name that reads narrow
   — so ``profile_id`` and ``role`` are the only things in the artifact that say
   which arm a record describes.

NEVER write EEPROM unconditionally: every write path is read-compare-write.
EEPROM endurance is unverified — treat it as a five-figure budget.

The claw servo (the LAST id, 6) is jigged CLOSED (blades touching) = its
designed zero. Servo direction signs are the ``--signs`` option (rig gate VR3
fixes the convention; the same values ship as the driver's joint-signs env
knob).

``--role leader`` provisions the leader arm (ids 11–16, alone on its own
adapter and supply, jigged like the follower): the same steps with one value
changed, ``Max_Torque_Limit`` 0 — a sensor only. Refused before any write when
the follower is on the bus, a supply lies outside 5.0–8.4 V or a model is not
the leader's. Two subcommands work on ONE loose servo alone on the adapter:
``assign-id`` gives it its id (before assembly; a servo with
``Max_Torque_Limit`` 0 never a follower's) and a follower's its torque limit, ``limp-loose`` makes a new sample
torque-free. "Alone" is checked by id: two new servos with one id at the same
position answer alike and cannot be told apart (a servo has no serial number to
read), so connect one only.

``--transport board --authority-key PATH`` is for ONE servo swapped on an
assembled kit, whose glued SW1 leaves only the way through its board: the same
steps, the same bytes on the servo bus, all six servos in the jig, and only what
differs is written (``native/bench/KIT-ASSEMBLY.md``). Before them it reads where
the servos stand that were set up before, and asks when one is not at its zero:
an arm beside its jig would lose the good ones. The board opens for the
provisioning authority's signature alone and only while every servo is limp. The
key is a path that the host's ``openssl`` is given (it asks for the passphrase
on the terminal): this program never opens, prints or copies it, and refuses one
in a Git work tree and every CI run (owner Q-B3). However the tool ends, the
board restarts and probes its arm again; when nobody tells it that the tool is
gone, after ten minutes without a word.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]
                       / 'robotis_ai_setup' / 'docker' / 'open_manipulator'))
_NATIVE = Path(__file__).resolve().parents[1] / 'native'
sys.path.insert(0, str(_NATIVE / 'protocol'))

import arm_spec  # noqa: E402 — the leader's ids, models and supply range
import feetech_bus as fb  # noqa: E402


# ── arm spec (V1; `--arm` rebinds them in main) ──────────────────────────────
# Kept as plain module-level literals: the deps-free suite compares them against
# the driver node's own literals, and a table lookup would break that AST
# comparison for no gain.
SERVO_IDS = (1, 2, 3, 4, 5, 6)
CENTER_TICK = 2048
TICKS_PER_REV = 4096
RAD_PER_TICK = 2.0 * math.pi / TICKS_PER_REV

# Designed joint limits (URDF; the claw band mirrors the driver node). joint4
# (4th tuple) is ±110° = 1.9198 rad; joint1 and joint5 are ±90° — widen by
# INDEX, never by search-replace. What this tool writes into
# Min/Max_Position_Limit IS what the driver's boot probe verifies, so moving a
# value here means re-running `--arm v1` on every provisioned arm, or it will
# refuse to boot with „nicht provisioniert".
JOINT_LIMITS_RAD = (
    (-1.5708, 1.5708), (0.0, 3.1416), (0.0, 3.1416),
    (-1.9198, 1.9198), (-1.5708, 1.5708),
    (0.0, 1.5708),      # claw: 0 = blades closed
)

# Per-arm specs. Values MIRROR the driver node's literals
# (docker/open_manipulator/feetech_arm_node.py) — the boot probe verifies the
# EEPROM window this tool writes, so a divergence here makes every provisioned
# arm refuse to boot with „nicht provisioniert".
_ARM_SPECS = {
    'v1': {
        'servo_ids': (1, 2, 3, 4, 5, 6),
        'joint_limits_rad': JOINT_LIMITS_RAD,
        'records_dir': 'v1_records',
        'serial_example': 'V1-0001',
        # THE machine-readable family tag on the emitted record (with `role`,
        # which of the kit's two arms, the only tags): `persist` upserts the
        # whole record as a single jsonb blob into a table whose schema is
        # (arm_serial, record, timestamps), so nothing else in the artifact says
        # which arm it describes. It is deliberately NOT in `record_checksum`
        # (which hashes serial+signs+servos).
        'profile_id': 'v1_studio',
        # Product name for the German identity-gate refusal. Naming the wrong
        # product at the moment a foreign servo is found is worse than saying
        # nothing: the operator reaches for the wrong arm's checklist.
        'display_de': 'V1',
    },
}


def apply_arm_spec(arm: str) -> dict:
    """Rebind the module-level arm constants for ``arm`` and return its spec.

    A REBIND rather than threading the spec through every helper: `provision`
    and its callees read these as module globals, and the alternative is a
    dozen signature changes to a bench tool. Called ONCE from main(), before
    any bus I/O.
    """
    global SERVO_IDS, JOINT_LIMITS_RAD
    spec = _ARM_SPECS[arm]
    SERVO_IDS = spec['servo_ids']
    JOINT_LIMITS_RAD = spec['joint_limits_rad']
    return spec

# Safety EEPROM values (the claw pinch floor is pending rig gate VR5).
# These are compile-time constants ON PURPOSE — a safety floor must not be a
# casual command-line argument, so there is NO per-bench-run override flag.
# Change the value here and re-run the bench provisioning to move the floor.
ARM_MAX_TORQUE = 800        # arm joints must hold their own weight
GRIPPER_MAX_TORQUE = 150    # the claw's pinch floor (rig gate VR5)
LEADER_MAX_TORQUE = 0       # the leader is only a sensor: no output, ever
# Overcurrent trip (addr 28, ×6.5 mA). Bench decision 2026-07-24: keep the
# factory ~2 A (310) rather than the plan's 975 mA — the STS3250 shoulder/
# elbow (joints 2/3) draw more than 975 mA holding the arm's weight, so a
# lower trip nuisance-fires (servo cuts torque → arm sags). The real force
# safety is Max_Torque + the sustained-overload protection (addr 34/35
# untouched; Overload_Torque, addr 36, is written below). Finalize from live
# Present_Current on the rig.
PROTECTION_CURRENT = 310    # ×6.5 mA ≈ 2015 mA (rig-tune)
OVERLOAD_TORQUE = 80
RETURN_DELAY = 0
# The follower's servos by joint: a swapped one of another STS model is taken and
# said (the shoulder and the elbow carry the arm).
DESIGN_MODELS = (fb.STS3215_MODEL_NUMBER, fb.STS3250_MODEL_NUMBER,
                 fb.STS3250_MODEL_NUMBER, fb.STS3215_MODEL_NUMBER,
                 fb.STS3215_MODEL_NUMBER, fb.STS3215_MODEL_NUMBER)
# The leader build a record names (LEADER-DESIGN-O4.md).
LEADER_DESIGN = 'a'

# The jigged arm must READ its designed tick after the Homing_Offset write.
# A few ticks of encoder noise is fine; anything larger means the offset (or its
# sign) is wrong and the whole kinematic model would run skewed.
JIG_POSE_TOLERANCE_TICKS = 4

# No jig has this much play (5°): a servo that knows its zero and stands farther
# from it is not where it was set up.
OUT_OF_THE_JIG_TICKS = 57

# Every provisioned register, read once more after the re-lock: (record key,
# register, bytes, the value every servo holds; None: the servo's own).
_READBACK = (
    ('response_status_level', fb.REG_RESPONSE_STATUS_LEVEL, 1, 1),
    ('return_delay', fb.REG_RETURN_DELAY, 1, RETURN_DELAY),
    ('min_position_limit', fb.REG_MIN_POSITION_LIMIT, 2, None),
    ('max_position_limit', fb.REG_MAX_POSITION_LIMIT, 2, None),
    ('max_torque_limit', fb.REG_MAX_TORQUE_LIMIT, 2, None),
    ('phase', fb.REG_PHASE, 1, None),       # judged on bit 4 alone
    ('protection_current', fb.REG_PROTECTION_CURRENT, 2, PROTECTION_CURRENT),
    ('angular_resolution', fb.REG_ANGULAR_RESOLUTION, 1,
     fb.ANGULAR_RESOLUTION_SINGLE_TURN),
    ('homing_offset', fb.REG_HOMING_OFFSET, 2, None),
    ('operating_mode', fb.REG_OPERATING_MODE, 1, 0),
    ('overload_torque', fb.REG_OVERLOAD_TORQUE, 1, OVERLOAD_TORQUE),
    ('torque_enable', fb.REG_TORQUE_ENABLE, 1, 0),
    ('lock', fb.REG_LOCK, 1, 1),
)

# The ids a loose servo is looked for at: the factory's 1, the follower's 1–6
# and the leader's 11–16. Each silent one costs the port's 0.2 s: about 4 s.
LOOSE_SCAN_IDS = range(1, 21)

# A lost or garbled reply is one dropped USB frame: the READ is sent again.
READ_ATTEMPTS = 3
# An EEPROM commit can outlast the reply budget (the ID write): the new id is
# read this often, at 0.2 s each, before it counts as not taken.
ID_SETTLE_ATTEMPTS = 10
FACTORY_WINDOW = [0, TICKS_PER_REV - 1]    # Min/Max_Position_Limit of a new servo
# A 12 V supply reads 10 V or more, under load too.
SUPPLY_12V_DV = 100

_STAY_IN_JIG = ('Den Arm im Jig belassen und die Provisionierung erneut '
                'ausführen (außerhalb des Jigs würde ein falscher Offset '
                'gespeichert).')

# On a new kit the HAT is the adapter; the wrong one of its two sockets looks
# like servos that are dead.
_ON_THE_HAT = (' Beim Einrichten am HAT: Steckt das USB-Kabel in der '
               'Servo-Buchse (Aufdruck „Bus Servo“: die neben dem gelben '
               'Stecker), und steht der Schalter SW1 auf „USB“?')

# The board's refusals (its codes, appendix protocol §3.5) as the person at the
# bench reads them.
_UNDER_POWER = ('Der Arm steht noch unter Strom. Den Unterarm festhalten, die '
                '12 V ausschalten, den Arm in den Jig legen, die 12 V wieder '
                'einschalten und noch einmal starten.')
_OTHER_FIRMWARE = ('Die Firmware der Steuerplatine passt nicht zu diesem Stand '
                   'des Werkzeugs. Bitte zuerst die Firmware über die App '
                   'aktualisieren, dann noch einmal starten.')
_BOARD_SAYS_NO = {
    'no_board': 'Am Anschluss antwortet keine Steuerplatine. Das USB-Kabel '
                'gehört in die ESP32-Buchse (Aufdruck „ESP32-USB“: die äußere, '
                'weiter weg vom gelben Stecker), nicht in die Servo-Buchse '
                '(Aufdruck „Bus Servo“: die neben dem gelben Stecker).',
    'schema_mismatch': _OTHER_FIRMWARE,
    'arm_spec_missing': _OTHER_FIRMWARE,
    'app_too_old': _OTHER_FIRMWARE,
    'firmware_too_old': _OTHER_FIRMWARE,
    'not_limp': _UNDER_POWER,
    'bad_mode': 'Die Steuerplatine ist noch mit einem Update beschäftigt. Bitte '
                'einen Moment warten und noch einmal starten.',
    'not_probed': 'Die Steuerplatine sucht gerade noch nach den Servos. Bitte '
                  'einen Moment warten und noch einmal starten.',
    'read': 'Ein Servo antwortet nicht mehr: 12 V und Servokabel prüfen. '
            f'{_STAY_IN_JIG}',
    'bad_signature': 'Der Schlüssel ist nicht der, den die Firmware dieser '
                     'Steuerplatine kennt.',
    'challenge_expired': 'Bis zum Passwort verging mehr als eine Minute. Bitte '
                         'noch einmal starten.',
    'dfu_unconfirmed': 'Die Steuerplatine probiert gerade ein Update aus. '
                       'Bitte zuerst die App starten, bis sie den Arm findet.',
    'busy': 'Die Steuerplatine antwortet nicht mehr: Steckt das USB-Kabel noch '
            f'in der ESP32-Buchse? {_STAY_IN_JIG}',
    'not_unlocked': 'Die Steuerplatine hat zwischendurch neu gestartet. '
                    f'{_STAY_IN_JIG}',
}


def designed_zero_tick(_joint_index: int) -> int:
    """Every joint's jig pose reads CENTER_TICK after the offset write; the
    claw (the last index) is jigged CLOSED = its designed zero too."""
    return CENTER_TICK


def _follower_limit(sid: int) -> int:
    """``Max_Torque_Limit`` of the follower's servo ``sid``: the claw is the last."""
    return GRIPPER_MAX_TORQUE if sid == SERVO_IDS[-1] else ARM_MAX_TORQUE


def limits_to_ticks(joint_index: int, signs) -> tuple[int, int]:
    """Designed URDF limits → tick window around the designed zero, sign-aware
    (a −1 sign swaps and mirrors the window). Delegates to the ONE shared
    implementation in ``feetech_bus`` — the driver node's boot probe verifies
    the exact same windows against the plugged arm (audit H1 no-drift)."""
    lo_rad, hi_rad = JOINT_LIMITS_RAD[joint_index]
    return fb.position_limit_window(lo_rad, hi_rad, signs[joint_index])


def record_checksum(entries: list[dict], serial: str, signs) -> str:
    # `signs` participate in the checksum: the same servo EEPROM under a
    # different direction convention is a DIFFERENT calibration, so the record
    # digest must change with it (pre-ship — no backward-compat concern).
    payload = json.dumps(
        {'serial': serial, 'signs': list(signs), 'servos': entries},
        sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _write_verify_u8(bus, sid, addr, value, label):
    current = bus.read(sid, addr, 1)[1][0]
    if current == value:
        return False
    bus.write(sid, addr, bytes([value]))
    back = bus.read(sid, addr, 1)[1][0]
    if back != value:
        raise SystemExit(
            f'[FEHLER] Servo {sid}: {label} stimmt nach dem Schreiben nicht '
            f'überein ({back} != {value}) — EEPROM-Schreibzugriff prüfen.')
    return True


def _write_verify_u16(bus, sid, addr, value, label):
    current = bus.read_u16(sid, addr)
    if current == value:
        return False
    bus.write(sid, addr, fb.le16(value))
    back = bus.read_u16(sid, addr)
    if back != value:
        raise SystemExit(
            f'[FEHLER] Servo {sid}: {label} stimmt nach dem Schreiben nicht '
            f'überein ({back} != {value}) — EEPROM-Schreibzugriff prüfen.')
    return True


def _volts(decivolts):
    """Tenths of a volt as German text, ``12,0``."""
    return f'{decivolts / 10:.1f}'.replace('.', ',')


def _check_leader_voltage(bus, sid):
    """Refuses a supply outside the leader's (register 62): its servos are
    7.4 V parts, and a follower on the plain adapter takes 12 V on the same
    barrel plug."""
    supply = bus.read(sid, fb.REG_PRESENT_VOLTAGE, 1)[1][0]
    lo, hi = arm_spec.LEADER_VOLTAGE_RANGE_DV
    if lo <= supply <= hi:
        return
    if supply >= SUPPLY_12V_DV:
        cause = ('Wahrscheinlich steckt das 12-V-Netzteil des Follower-Arms am '
                 'Leader-Arm — bitte nur das Netzteil des Leader-Arms '
                 'anschließen.')
    elif supply > hi:
        cause = 'Bitte nur das Netzteil des Leader-Arms anschließen.'
    else:
        cause = 'Bitte das Netzteil des Leader-Arms prüfen.'
    raise SystemExit(
        f'[FEHLER] Servo {sid}: Versorgung {_volts(supply)} V, der Leader-Arm '
        f'braucht {_volts(lo)} bis {_volts(hi)} V. {cause}')


def _retry(read):
    """``read()``, asked again on a lost or garbled reply, READ_ATTEMPTS times
    in all."""
    for attempt in range(1, READ_ATTEMPTS + 1):
        try:
            return read()
        except fb.FeetechBusError:
            if attempt == READ_ATTEMPTS:
                raise


def _position_window(bus, sid):
    return [bus.read_u16(sid, fb.REG_MIN_POSITION_LIMIT),
            bus.read_u16(sid, fb.REG_MAX_POSITION_LIMIT)]


def _supply_was_gone(sid):
    """Lock back at 1 by itself: a supply dip that lost no packet."""
    return (f'[FEHLER] Servo {sid}: Lock stand schon wieder auf 1 — die '
            'Versorgung war kurz weg, Werte stehen vielleicht nur im '
            'Arbeitsspeicher. Bitte das Netzteil aus- und wieder einschalten: '
            'sonst meldet der nächste Lauf [OK], obwohl Werte fehlen.')


def _what_else(sid, through_board):
    """What is asked of a follower's servo that says nothing, besides its power."""
    if sid == SERVO_IDS[0]:
        return '' if through_board else _ON_THE_HAT
    return (f' Ist es ein neuer Servo? Er hat ab Werk die ID 1 und braucht '
            f'zuerst die ID {sid} (assign-id, allein am Adapter).')


def _read_back(bus, sid, own):
    """One servo's provisioned registers as they read now; SystemExit at the
    first that does not hold. ``own`` are its per-servo values."""
    row = {'id': sid}
    for key, addr, size, value in _READBACK:
        try:
            got = (_retry(lambda: bus.read_u16(sid, addr)) if size == 2
                   else _retry(lambda: bus.read(sid, addr, 1))[1][0])
        except fb.FeetechBusError as exc:
            raise SystemExit(
                f'[FEHLER] Abschluss-Kontrolle: Servo {sid} antwortet nicht '
                f'({exc}). Stecker und Netzteil prüfen. {_STAY_IN_JIG}') from exc
        if key == 'homing_offset':
            got = fb.decode_sign_magnitude(got, 11)
        row[key] = got
        if key == 'phase':
            holds, value = not got & (1 << 4), 'Bit 4 = 0'
        else:
            value = own.get(key, value)
            holds = got == value
        if not holds:
            raise SystemExit(
                f'[FEHLER] Abschluss-Kontrolle: Servo {sid}, {key} liest {got} '
                f'statt {value} — der Wert wurde nicht gehalten. {_STAY_IN_JIG}')
    return row


def provision(bus, serial: str, signs, spec: dict,
              dry_run: bool = False, role: str = 'follower',
              through_board: bool = False) -> dict:
    """Provision one jigged arm and return its record.

    ``role`` 'leader' provisions the leader arm (ids 11–16) limp, and refuses
    it before any write; 'follower' (the default) is the follower (ids 1–6).
    ``through_board``: ``bus`` leads through a finished kit's board; it changes
    what a silent servo is asked about, and no packet.

    ``spec`` is REQUIRED and is the arm's row from :data:`_ARM_SPECS`. It is
    threaded in rather than read off the module globals for one reason: the
    record's ``profile_id`` and the identity-gate wording are the two things a
    per-arm rebind kept missing, and a caller that forgets an argument fails at
    once, where a caller that forgets a rebind silently stamps the wrong arm.
    ``SERVO_IDS`` / ``JOINT_LIMITS_RAD`` stay module-level (the deps-free suite
    ast-compares them against the driver node's literals), so the two halves
    must AGREE — asserted below rather than assumed.
    """
    if tuple(spec['servo_ids']) != tuple(SERVO_IDS):
        # Half-migration guard: `apply_arm_spec` rebinds the globals every
        # helper reads, `spec` carries what lands in the record. If they ever
        # disagree the arm gets one family's EEPROM window under the other
        # family's tag — a record that verifies against nothing.
        raise SystemExit(
            '[FEHLER] Interner Fehler: Arm-Spezifikation und geladene '
            'Servo-Liste passen nicht zusammen — apply_arm_spec() wurde nicht '
            'für denselben Arm aufgerufen.')
    if tuple(spec['joint_limits_rad']) != tuple(JOINT_LIMITS_RAD):
        # The OTHER half of the same guard, and the half that was missing until
        # 2026-09-10 while this function's docstring already promised it. It is
        # the limits — not the servo ids — that `limits_to_ticks` turns into the
        # Min/Max_Position_Limit window the driver's boot probe verifies as a
        # provisioning fingerprint, so this is the mismatch that actually
        # bricks an arm: it would be written one window and checked against
        # another, and the servo-id check above cannot see that at all (two
        # specs with the same ids would still agree on them).
        raise SystemExit(
            '[FEHLER] Interner Fehler: Arm-Spezifikation und geladene '
            'Gelenkgrenzen passen nicht zusammen — apply_arm_spec() wurde '
            'nicht für denselben Arm aufgerufen.')
    display = spec['display_de']
    leader = role == 'leader'
    ids = arm_spec.LEADER_SERVO_IDS if leader else SERVO_IDS
    accepted = (arm_spec.LEADER_ACCEPTED_MODELS if leader
                else fb.STS_ACCEPTED_MODELS)
    if leader:
        # Register 16 = 0 must never reach the follower: it would fall.
        answering = [sid for sid in SERVO_IDS if bus.ping(sid)]
        if answering:
            raise SystemExit(
                f'[FEHLER] Auf dem Bus antworten die IDs {answering} des '
                'Follower-Arms. Der Leader-Arm wird allein an seinem eigenen '
                'Adapter provisioniert — bitte den Follower-Arm abziehen. Hat '
                'ein neuer Leader-Servo noch keine ID von 11 bis 16 (ab Werk: '
                '1), zuerst assign-id ausführen.')
    # 0. identity gate. The arm MIXES STS3215 with STS3250 on the high-load
    # shoulder + elbow BY DESIGN — accept the STS-series set and record each
    # servo's ACTUAL model (never hardcode 777). The leader is one variant on
    # every joint, on a 6 V supply: anything else is refused here, before any
    # write.
    models: dict[int, int] = {}
    for sid in ids:
        if not bus.ping(sid):
            supply = 'Netzteil des Leader-Arms' if leader else '12-V-Netzteil'
            raise SystemExit(f'[FEHLER] Servo {sid} antwortet nicht — {supply}'
                             ' / Verkabelung prüfen.'
                             + ('' if leader else
                                _what_else(sid, through_board)))
        model = bus.read_u16(sid, fb.REG_MODEL_NUMBER)
        if model not in accepted:
            names = ', '.join(
                f'{fb.STS_MODEL_NAMES[m]} ({m})' for m in sorted(accepted))
            wrong = ('dieser Servo gehört nicht in den Leader-Arm' if leader
                     else f'dieser Arm ist kein {display}')
            raise SystemExit(f'[FEHLER] Servo {sid}: Modell {model}, erwartet '
                             f'{names} — {wrong}.')
        models[sid] = model
        if leader:
            _check_leader_voltage(bus, sid)
        elif model != DESIGN_MODELS[sid - 1]:
            print(f'[WARNUNG] Servo {sid} ist ein {fb.STS_MODEL_NAMES[model]}, '
                  'dieses Gelenk hat sonst einen '
                  f'{fb.STS_MODEL_NAMES[DESIGN_MODELS[sid - 1]]}. Ist es der '
                  'richtige Servo?')
    summary = ', '.join(f'{sid}:{fb.STS_MODEL_NAMES[models[sid]]}'
                        for sid in ids)
    print(f'[OK] Alle {len(ids)} Servos gefunden ({summary}).')
    if dry_run:
        print('[DRY-RUN] Keine EEPROM-Schreibzugriffe.')

    entries = []
    own_values = {}
    for i, sid in enumerate(ids):
        # 1. Response_Status_Level normalize — MUST precede the first awaited
        # write: a level-0 servo never acks a WRITE, so the verified torque-off
        # below would time out before we could repair the level. The repair
        # pair (unlock + level) therefore runs un-awaited, then read-verifies.
        level = bus.read(sid, fb.REG_RESPONSE_STATUS_LEVEL, 1)[1][0]
        repaired = level != 1 and not dry_run
        if repaired:
            bus.write(sid, fb.REG_LOCK, b'\x00', await_status=False)
            bus.write(sid, fb.REG_RESPONSE_STATUS_LEVEL, b'\x01',
                      await_status=False)
            back = bus.read(sid, fb.REG_RESPONSE_STATUS_LEVEL, 1)[1][0]
            if back != 1:
                raise SystemExit(
                    f'[FEHLER] Servo {sid}: Response-Status-Level lässt sich '
                    f'nicht auf 1 setzen (liest {back}) — Servo prüfen.')
            print(f'[OK] Servo {sid}: Response-Status-Level auf 1 normalisiert.')

        # 2. torque off (verified — audit L5) + EXPLICIT unlock
        if not dry_run:
            _write_verify_u8(bus, sid, fb.REG_TORQUE_ENABLE, 0, 'Torque=0')
            if _write_verify_u8(bus, sid, fb.REG_LOCK, 0, 'Lock=0') and repaired:
                # The repair's own unlock did not hold: its level may be RAM only.
                raise SystemExit(f'{_supply_was_gone(sid)} {_STAY_IN_JIG}')

            # 3. Phase bit 4 BEFORE the offset step (audit M1): the jig read
            # that bakes the offset must happen under the SAME position-
            # reporting semantics the runtime will use. Read-modify-write and
            # ONLY when set — the other Phase bits are motor-drive
            # configuration (a blind write could invert a coil phase).
            phase = bus.read(sid, fb.REG_PHASE, 1)[1][0]
            if phase & (1 << 4):
                _write_verify_u8(bus, sid, fb.REG_PHASE, phase & ~(1 << 4),
                                 'Phase-Bit4')

            # Angular_Resolution (addr 30) is the OTHER register the vendor
            # documents as rescaling the tick↔angle map (factory 1, range 1..3;
            # „对传感器最小分辨角度（度/步）的放大系数"). It sits here, next to the
            # Phase bit-4 clear and BEFORE the offset, for exactly the audit-M1
            # reason: the jig read that bakes Homing_Offset must run under the
            # same map the runtime uses. read-compare-write, so a factory-default
            # servo costs no EEPROM cycle. The driver's boot probe reports a
            # deviation (as a WARNING — see FeetechArmNode.probe_bus for why it is
            # not a refusal); this is the write that makes the arm match.
            _write_verify_u8(bus, sid, fb.REG_ANGULAR_RESOLUTION,
                             fb.ANGULAR_RESOLUTION_SINGLE_TURN,
                             'Winkelauflösung')

        # 4. homing offset: jigged position must READ the designed zero.
        present = bus.read_u16(sid, fb.REG_PRESENT_POSITION)
        present = fb.decode_sign_magnitude(present, 15)
        current_off = fb.decode_sign_magnitude(
            bus.read_u16(sid, fb.REG_HOMING_OFFSET), 11)
        # Present = Actual − Homing_Offset  ⇒  Actual = Present + Offset. The
        # encoder is single-turn absolute (mod 4096), so this reconstruction
        # MUST wrap: a jig pose whose raw tick sits near the 0/4095 boundary
        # (bench-observed on J5, raw 23 with a +85 legacy offset) makes the
        # naive sum exceed 4095 → a phantom > ±2047 offset that false-aborts.
        # mod-4096 recovers the true raw; new_off = raw − designed is then in
        # [−2048, 2047] and only raw == 0 (offset −2048) genuinely overflows.
        actual = (present + current_off) % TICKS_PER_REV
        new_off = actual - designed_zero_tick(i)
        if abs(new_off) >= (1 << 11):
            raise SystemExit(
                f'[FEHLER] Servo {sid}: Homing-Offset {new_off} außerhalb des '
                'sign-magnitude-11-Bit-Bereichs — das Gelenk steht genau auf '
                'der Encoder-Grenze (Rohwert 0); bitte minimal verdrehen und '
                'erneut provisionieren.')
        if not dry_run and new_off != current_off:
            bus.write(sid, fb.REG_HOMING_OFFSET,
                      fb.le16(fb.encode_sign_magnitude(new_off, 11)))
            back = fb.decode_sign_magnitude(
                bus.read_u16(sid, fb.REG_HOMING_OFFSET), 11)
            if back != new_off:
                raise SystemExit(
                    f'[FEHLER] Servo {sid}: Homing-Offset stimmt nach dem '
                    f'Schreiben nicht überein ({back} != {new_off}).')

        # Postcondition: on the STILL-JIGGED arm, Present_Position must now READ
        # the designed tick (Present = Actual − Homing_Offset). The offset
        # REGISTER read-back above can verify correct while a sign/decode slip
        # still leaves the produced position DOUBLED — this re-read is the only
        # check that closes that silent 2×-offset-skew hole.
        if not dry_run:
            present_after = fb.decode_sign_magnitude(
                bus.read_u16(sid, fb.REG_PRESENT_POSITION), 15)
            designed = designed_zero_tick(i)
            if abs(present_after - designed) > JIG_POSE_TOLERANCE_TICKS:
                raise SystemExit(
                    f'[FEHLER] Servo {sid}: Jig-Position liest nach dem '
                    f'Offset-Schreiben {present_after} statt {designed} '
                    f'(Abweichung {present_after - designed} Ticks) — '
                    'Homing-Offset/Vorzeichen prüfen und erneut '
                    'provisionieren.')

        # 5. designed position limits (AFTER the offset — corrected frame).
        lo, hi = limits_to_ticks(i, signs)
        if not dry_run:
            _write_verify_u16(bus, sid, fb.REG_MIN_POSITION_LIMIT, lo, 'Min_Position')
            _write_verify_u16(bus, sid, fb.REG_MAX_POSITION_LIMIT, hi, 'Max_Position')

        # 6. safety EEPROM
        max_torque = LEADER_MAX_TORQUE if leader else _follower_limit(sid)
        own_values[sid] = {
            'homing_offset': new_off, 'min_position_limit': lo,
            'max_position_limit': hi, 'max_torque_limit': max_torque}
        if not dry_run:
            _write_verify_u16(bus, sid, fb.REG_MAX_TORQUE_LIMIT, max_torque,
                              'Max_Torque')
            _write_verify_u16(bus, sid, fb.REG_PROTECTION_CURRENT,
                              PROTECTION_CURRENT, 'Protection_Current')
            _write_verify_u8(bus, sid, fb.REG_OVERLOAD_TORQUE, OVERLOAD_TORQUE,
                             'Overload_Torque')
            # Position mode, asserted — a wheel-mode servo passes every other
            # check and turns the boot-home into a continuous-rotation runaway
            # that EEPROM position limits cannot stop (audit H2).
            _write_verify_u8(bus, sid, fb.REG_OPERATING_MODE, 0,
                             'Mode=Position')
            _write_verify_u8(bus, sid, fb.REG_RETURN_DELAY, RETURN_DELAY,
                             'Return_Delay')
            # 7. re-lock; found locked already, the writes since the unlock
            # may be RAM only, where the read-back cannot tell.
            if not _write_verify_u8(bus, sid, fb.REG_LOCK, 1, 'Lock=1'):
                raise SystemExit(f'{_supply_was_gone(sid)} {_STAY_IN_JIG}')

        firmware = bus.read(sid, fb.REG_FIRMWARE_MAJOR, 2)[1]
        entries.append({
            'id': sid,
            'homing_offset': new_off,
            'range_min': lo,
            'range_max': hi,
            'max_torque': max_torque,
            'model_number': models[sid],
            'model_name': fb.STS_MODEL_NAMES[models[sid]],
            # ONE shared formatter with the driver's boot fingerprint, so a
            # stored record and a bench log are string-comparable.
            'firmware': fb.format_firmware(firmware[0], firmware[1]),
            # Recorded so an arm's map scaling is auditable from the record
            # alone — an arm provisioned before this field existed is exactly
            # why the driver's boot check WARNS instead of refusing.
            'angular_resolution': bus.read(
                sid, fb.REG_ANGULAR_RESOLUTION, 1)[1][0],
        })
        print(f'[OK] Servo {sid}: offset={new_off} limits=[{lo},{hi}] '
              f'torque={max_torque}')

    # 8. FINAL jig re-verify (audit M1): after EVERY write of the run —
    # including the Phase-bit-4 clears — the still-jigged arm must read the
    # designed pose on EVERY servo of this arm. A per-servo gate cannot catch a semantic
    # shift caused by a later write; this one can. The arm must stay jigged
    # until the tool prints its closing [OK].
    if not dry_run:
        for i, sid in enumerate(ids):
            present = fb.decode_sign_magnitude(
                bus.read_u16(sid, fb.REG_PRESENT_POSITION), 15)
            designed = designed_zero_tick(i)
            if abs(present - designed) > JIG_POSE_TOLERANCE_TICKS:
                raise SystemExit(
                    f'[FEHLER] Jig-Endkontrolle: Servo {sid} liest {present} '
                    f'statt {designed} (Abweichung {present - designed} '
                    'Ticks) — den Arm im Jig belassen und die '
                    'Provisionierung erneut ausführen.')
        print(f'[OK] Jig-Endkontrolle: alle {len(ids)} Servos lesen '
              'die Soll-Position.')

    # 9. every provisioned register once more, after the re-lock
    readback = None
    if not dry_run:
        readback = [_read_back(bus, sid, own_values[sid]) for sid in ids]
        print(f'[OK] Abschluss-Kontrolle: alle {len(ids)} Servos halten die '
              'geschriebenen Werte.')

    record = {
        'arm_serial': serial,
        # From the SPEC, never a literal: with `role`, the only fields in the
        # whole artifact — local json and the shared `edu6_arm_records` table
        # alike — that say which arm the record describes. Neither is in the
        # checksum.
        'profile_id': spec['profile_id'],
        'role': role,
        'signs': list(signs),
        'servos': entries,
        'checksum': record_checksum(entries, serial, signs),
        'provisioned_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }
    if leader:
        record['leader_design'] = LEADER_DESIGN
    if readback is not None:
        record['safety_readback'] = readback
    return record


@contextlib.contextmanager
def _servo_keeps_answering(sid):
    """A servo that stops answering ends the command in German, not in a
    traceback."""
    try:
        yield
    except fb.FeetechBusError as exc:
        raise SystemExit(
            f'[FEHLER] Servo {sid} antwortet nicht mehr ({exc}). Bitte das '
            'Netzteil aus- und wieder einschalten, den Stecker prüfen und den '
            'Befehl erneut ausführen (antwortet dann eine andere ID, ist sie '
            'schon gespeichert).') from exc


def _one_loose_servo(bus, sid):
    """Refuses unless the servo at ``sid`` is alone on the adapter. Two servos
    with one id answer a PING alike; their positions differ, so the READ
    garbles."""
    answering = [i for i in LOOSE_SCAN_IDS if bus.ping(i)]
    if answering != [sid]:
        found = (f'Geantwortet haben die IDs {answering}.' if answering else
                 'Kein Servo antwortet: Versorgung und Kabel prüfen (zwei Servos '
                 f'mit derselben ID stören sich auch).{_ON_THE_HAT}')
        raise SystemExit(
            f'[FEHLER] Am Adapter darf nur EIN Servo hängen, mit der ID {sid}. '
            f'{found}')
    try:
        bus.read(sid, fb.REG_PRESENT_POSITION, 8)
    except fb.FeetechBusError as exc:
        raise SystemExit(
            f'[FEHLER] Die Antwort der ID {sid} ist gestört ({exc}). Stecker '
            'prüfen und erneut versuchen; bleibt es so, hängen wohl zwei Servos '
            'mit derselben ID am Adapter.') from exc


def _describe(bus, sid):
    """Prints a loose servo's facts (the sample comparison); returns its
    model."""
    model = bus.read_u16(sid, fb.REG_MODEL_NUMBER)
    firmware = bus.read(sid, fb.REG_FIRMWARE_MAJOR, 2)[1]
    supply = bus.read(sid, fb.REG_PRESENT_VOLTAGE, 1)[1][0]
    most, least = bus.read(sid, fb.REG_MAX_VOLTAGE, 2)[1]   # 14 max, 15 min
    print(f'[INFO] Servo {sid}: '
          f'{fb.STS_MODEL_NAMES.get(model, "unbekanntes Modell")} ({model}), '
          f'Firmware {fb.format_firmware(*firmware)}, Versorgung '
          f'{_volts(supply)} V, Spannungsgrenzen {_volts(least)}–'
          f'{_volts(most)} V.')
    print('[INFO] Nur ein Servo am Adapter: das Werkzeug kann zwei neue Servos '
          'mit derselben ID nicht unterscheiden.')
    return model


def _acknowledge_writes(bus, sid):
    """``provision``'s step 1 for one servo: a level-0 servo acknowledges no
    WRITE. True when the level had to be repaired."""
    if _retry(lambda: bus.read(sid, fb.REG_RESPONSE_STATUS_LEVEL, 1))[1][0] == 1:
        return False
    bus.write(sid, fb.REG_LOCK, b'\x00', await_status=False)
    bus.write(sid, fb.REG_RESPONSE_STATUS_LEVEL, b'\x01', await_status=False)
    if _retry(lambda: bus.read(sid, fb.REG_RESPONSE_STATUS_LEVEL, 1))[1][0] != 1:
        raise SystemExit(
            f'[FEHLER] Servo {sid}: Response-Status-Level lässt sich nicht auf '
            '1 setzen — Servo prüfen.')
    return True


def _unlock(bus, sid, repaired):
    """Lock = 0 before an EEPROM write; a level repair's unlock must have
    held."""
    if _write_verify_u8(bus, sid, fb.REG_LOCK, 0, 'Lock=0') and repaired:
        raise SystemExit(f'{_supply_was_gone(sid)} Danach den Befehl erneut '
                         'ausführen.')


def _reads_as(bus, sid):
    """Whether a servo reads ``sid`` as its id, asked while a slow commit may
    still answer late."""
    for _ in range(ID_SETTLE_ATTEMPTS):
        try:
            if bus.read(sid, fb.REG_ID, 1)[1][0] == sid:
                return True
        except fb.FeetechBusError:
            pass
    return False


def _quiet_line(bus):
    """Waits out one reply timeout with nothing arriving, so a late
    acknowledgement is not read as the next servo's reply (the driver's bus has
    no drain of its own)."""
    for _ in range(ID_SETTLE_ATTEMPTS):
        if not bus._ser.read(64):
            return


def assign_id(bus, old: int, new: int) -> None:
    """Give the one loose servo at ``old`` the id ``new`` (before assembly)."""
    with _servo_keeps_answering(old):
        _one_loose_servo(bus, old)
        model = _describe(bus, old)
        leader = new in arm_spec.LEADER_SERVO_IDS    # it becomes a leader servo
        if model not in (arm_spec.LEADER_ACCEPTED_MODELS if leader
                         else fb.STS_ACCEPTED_MODELS):
            raise SystemExit(f'[FEHLER] Servo {old}: Modell {model} passt nicht '
                             f'zur ID {new} — es wird nichts geschrieben.')
        # A leader's windows are the follower's, so the boot probe would pass
        # it, and that joint would have no torque. With the factory window
        # (limp-loose on a follower spare) the probe refuses the arm until
        # provision has written the follower's limit.
        if (new in SERVO_IDS and bus.read_u16(old, fb.REG_MAX_TORQUE_LIMIT) == 0
                and _position_window(bus, old) != FACTORY_WINDOW):
            raise SystemExit(
                f'[FEHLER] Servo {old}: Max_Torque_Limit (Register 16) ist 0, er '
                'ist ein Leader-Servo. Im Follower-Arm hätte sein Gelenk kein '
                'Drehmoment — es wird nichts geschrieben.')
        if leader:
            _check_leader_voltage(bus, old)
        _unlock(bus, old, _acknowledge_writes(bus, old))
        if new in SERVO_IDS:
            # A servo takes its limit into RAM at power-on, and this one is
            # unplugged next, to go into the arm: there a new claw never presses
            # with the factory's. The id comes last: a run that breaks off is
            # begun again at the old one.
            _write_verify_u16(bus, old, fb.REG_MAX_TORQUE_LIMIT,
                              _follower_limit(new), 'Max_Torque')
        try:
            bus.write(old, fb.REG_ID, bytes([new]))
        except fb.FeetechBusError:
            pass    # which id the acknowledgement carries is unverified
        taken = _reads_as(bus, new)
        _quiet_line(bus)
        # The old id still answering: a second servo shared it and kept it.
        if not (taken and not bus.ping(old)):
            raise SystemExit(
                f'[FEHLER] Der Servo hat die ID {new} nicht angenommen — bitte '
                'das Netzteil aus- und wieder einschalten und erneut versuchen.')
        if not _write_verify_u8(bus, new, fb.REG_LOCK, 1, 'Lock=1'):
            raise SystemExit(
                f'{_supply_was_gone(new)} Danach den Befehl erneut ausführen; '
                f'antwortet dann die ID {new}, ist sie gespeichert.')
    print(f'[OK] Der Servo mit der ID {old} hat jetzt die ID {new}.')


def limp_loose(bus, sid: int) -> None:
    """A new, loose sample servo as the leader's sensor: ``Max_Torque_Limit`` 0
    and nothing else — no window, no offset, no record."""
    with _servo_keeps_answering(sid):
        _one_loose_servo(bus, sid)
        model = _describe(bus, sid)
        if model not in arm_spec.LEADER_ACCEPTED_MODELS:
            raise SystemExit(f'[FEHLER] Servo {sid}: Modell {model} ist kein '
                             'Leader-Servo.')
        _check_leader_voltage(bus, sid)
        window = _position_window(bus, sid)
        if window != FACTORY_WINDOW:
            # A provisioned follower spare with 0 here would be limp in the arm.
            raise SystemExit(
                f'[FEHLER] Servo {sid}: Positionsgrenzen {window} — er ist schon '
                'provisioniert. limp-loose ist nur für einen neuen, losen Servo.')
        repaired = _acknowledge_writes(bus, sid)
        _write_verify_u8(bus, sid, fb.REG_TORQUE_ENABLE, 0, 'Torque=0')
        _unlock(bus, sid, repaired)
        _write_verify_u16(bus, sid, fb.REG_MAX_TORQUE_LIMIT, LEADER_MAX_TORQUE,
                          'Max_Torque')
        if not _write_verify_u8(bus, sid, fb.REG_LOCK, 1, 'Lock=1'):
            raise SystemExit(f'{_supply_was_gone(sid)} Danach den Befehl erneut '
                             'ausführen.')
    print(f'[OK] Servo {sid} ist drehmomentlos (Max_Torque 0). Das ist kein '
          'Leader-Arm, es wurde kein Datensatz angelegt. Bitte das Netzteil '
          'einmal aus- und wieder einschalten.')


def persist(record: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    # The leader is a second arm of the kit: its own local file and database
    # row, so it never overwrites the follower's record under that serial.
    name = record['arm_serial'] + ('-leader' if record.get('role') == 'leader'
                                   else '')
    path = out_dir / f'{name}.json'
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + '\n',
                    encoding='utf-8')
    print(f'[OK] Lokale Kalibrierdatei: {path}')
    url = os.environ.get('SUPABASE_URL', '').strip()
    key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY', '').strip()
    if url and key:
        try:
            from supabase import create_client
            sb = create_client(url, key)
            sb.table('edu6_arm_records').upsert({
                'arm_serial': name,
                'record': record,
            }).execute()
            # The TABLE is shared by every Feetech arm (migration 036 named
            # it before the V1 existed); the record's profile_id is what
            # separates them. Say "Arm-Datenbank" so a V1 operator is not told
            # their arm went into some other arm's artifact.
            print('[OK] Supabase-Arm-Datenbank (edu6_arm_records) '
                  'aktualisiert.')
        except Exception as e:  # noqa: BLE001 — the local file is the commit
            print(f'[WARNUNG] Supabase-Upload fehlgeschlagen (lokale Datei '
                  f'bleibt gültig): {e}')
    else:
        print('[INFO] SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY nicht gesetzt — '
              'nur lokale Datei geschrieben.')
    return path


def _refuse_the_key(path: str) -> None:
    """The authority's key stays on its medium (owner Q-B3): refused in a CI run
    and in any Git work tree, links followed. No sentence names the path."""
    if os.environ.get('CI') or os.environ.get('GITHUB_ACTIONS'):
        raise SystemExit('[FEHLER] Ein CI-Lauf provisioniert nie und bekommt '
                         'keinen Schlüssel.')
    key = os.path.realpath(path)
    if not os.path.isfile(key):
        raise SystemExit('[FEHLER] Der Schlüssel ist nicht da: Ist sein Medium '
                         'eingesteckt und entsperrt?')
    if any(os.path.exists(folder / '.git') for folder in Path(key).parents):
        raise SystemExit('[FEHLER] Der Schlüssel liegt in einem '
                         'Git-Arbeitsverzeichnis. Er gehört auf sein Medium und '
                         'nirgendwo sonst hin.')


def _signed_by_openssl(key: str, message: bytes) -> bytes:
    """The DER signature of ``message``. openssl alone gets the key's path; it asks
    for the passphrase on the terminal itself, and what it writes to stderr names
    the path, so it is not shown."""
    with tempfile.TemporaryDirectory() as folder:
        challenge = os.path.join(folder, 'challenge')
        with open(challenge, 'wb') as fh:
            fh.write(message)
        try:
            done = subprocess.run(  # noqa: S603
                ['openssl', 'dgst', '-sha256', '-sign', key, challenge],  # noqa: S607
                capture_output=True)
        except OSError:
            raise SystemExit('[FEHLER] openssl wurde nicht gefunden: Es muss im '
                             'PATH dieses Fensters stehen.') from None
    if done.returncode != 0:
        raise SystemExit('[FEHLER] openssl hat nicht unterschrieben: Stimmt das '
                         'Passwort, und ist das Medium noch da?')
    return done.stdout


def _ask_about_the_jig(bus, signs) -> None:
    """A swap stores the zeros of all six servos anew. One that has this joint's
    window was set up before and knows its zero: beside it, either the arm is not
    in its jig, or the joint was mounted anew. Only the person at the bench can
    tell, and nothing is written yet. (Over the adapter nobody asks: its packets
    are fixed, and the servos of a new kit have no zero to lose.)"""
    beside = []
    for i, sid in enumerate(SERVO_IDS):
        try:
            if tuple(_position_window(bus, sid)) != limits_to_ticks(i, signs):
                continue
            tick = fb.decode_sign_magnitude(
                bus.read_u16(sid, fb.REG_PRESENT_POSITION), 15)
        except fb.FeetechBusError:
            continue                # provision names a servo that says nothing
        ticks = abs(tick - designed_zero_tick(i))
        if ticks > OUT_OF_THE_JIG_TICKS:
            beside.append(f'Servo {sid} um {round(ticks * 360 / TICKS_PER_REV)}°')
    if not beside:
        return
    print(f'[WARNUNG] Schon eingerichtet und neben der Nullstellung: '
          f'{", ".join(beside)}. Liegt der ganze Arm richtig im Jig? Noch ist '
          'nichts geschrieben.')
    # A word, not an Enter: one may be left over from the passphrase.
    if input('Enter: nichts tun. Nur wenn das Gelenk neu montiert wurde und der '
             'Arm im Jig liegt, „weiter“ tippen: ').strip().lower() != 'weiter':
        raise SystemExit('[FEHLER] Es wurde nichts geschrieben. Den ganzen Arm '
                         'richtig in den Jig legen und noch einmal starten.')


@contextlib.contextmanager
def _through_the_board(port: str, key: str):
    """The servo bus of an assembled kit, unlocked. Afterwards the board restarts
    by itself, and the port is free."""
    sys.path.insert(0, str(_NATIVE / 'armlink'))
    from edubotics_armlink import board_client, transport
    from edubotics_boardproto import _generated as proto
    from edubotics_boardproto import passthrough_client

    link = transport.open_serial(port)
    client = board_client.BoardClient(
        link, clock=link.clock, host_kind=proto.HOST_KIND_PROVISIONING)
    try:
        answer = client.connect()
        if answer.code != 'ok':
            raise passthrough_client.PassthroughError('HELLO', answer.code)
        if answer.hello_ack['kernel_state'] == proto.KERNEL_STATE_BUS_SILENT:
            raise SystemExit('[FEHLER] Kein Servo antwortet der Steuerplatine: '
                             'Sind die 12 V an, und steckt das Servokabel des '
                             'Arms?')
        print('[INFO] Der ganze Arm muss jetzt im Jig liegen, mit geschlossenem '
              'Greifer: Seine Stellung wird gespeichert. openssl fragt gleich '
              'nach dem Passwort des Schlüssels, dafür ist eine Minute Zeit.',
              flush=True)
        bus = passthrough_client.BoardPassthroughBus(
            client, lambda message: _signed_by_openssl(key, message),
            bus_error=fb.FeetechBusError, sleep=link.clock.sleep)
        try:
            bus.unlock()
        except ValueError as exc:   # the signature of another kind of key
            raise SystemExit('[FEHLER] Mit diesem Schlüssel geht es nicht: Es '
                             'muss ein P-256-Schlüssel sein '
                             '(native/KEYS.md).') from exc
        try:
            yield bus
        finally:
            try:
                bus.close()
            except passthrough_client.PassthroughError:
                print('[WARNUNG] Die Steuerplatine hat das Ende nicht '
                      'bestätigt. Ein neuer Lauf darf sofort beginnen, sonst '
                      'kommt sie nach zehn Minuten von selbst zurück.')
    except passthrough_client.PassthroughError as exc:
        said = _BOARD_SAYS_NO.get(
            exc.code, f'Die Steuerplatine lehnt ab ({exc}).')
        raise SystemExit(f'[FEHLER] {said}') from exc
    finally:
        with contextlib.suppress(OSError):      # a cable that is out
            client.close()


@contextlib.contextmanager
def _over_the_adapter(port: str):
    # EEPROM writes (Homing_Offset, limits, torque caps…) trigger real EEPROM
    # programming (~tens of ms) once Lock=0, far longer than the driver's 20 ms
    # RAM-reply budget — bench-observed 2026-07-24. A generous reply timeout is
    # a MAX wait, not a fixed delay: fast reads/RAM writes still return the
    # instant the reply lands, so this only affects the slow EEPROM commits.
    bus = fb.FeetechBus(port, timeout_s=0.2)
    try:
        yield bus
    finally:
        bus.close()


@contextlib.contextmanager
def _ends_in_a_sentence(port: str, then: str = _STAY_IN_JIG):
    """Whatever breaks the run off, the person at the bench reads what to do."""
    try:
        yield
    except fb.FeetechBusError as exc:
        raise SystemExit(f'[FEHLER] Ein Servo antwortet nicht mehr ({exc}). '
                         f'Stecker und Netzteil prüfen. {then}') from exc
    except OSError as exc:
        raise SystemExit(f'[FEHLER] Der Anschluss {port} geht nicht ({exc}). '
                         'Steckt das USB-Kabel, stimmt der Name, und ist die '
                         f'App geschlossen? {then}') from exc
    except (KeyboardInterrupt, EOFError):
        raise SystemExit(f'[FEHLER] Abgebrochen. {then}') from None


def _loose_id(text: str) -> int:
    value = int(text)
    if value not in LOOSE_SCAN_IDS:
        raise argparse.ArgumentTypeError(
            f'{LOOSE_SCAN_IDS[0]} … {LOOSE_SCAN_IDS[-1]}')
    return value


def _loose_main(command: str, argv) -> int:
    """``assign-id`` and ``limp-loose``: one loose servo, their own options."""
    ap = argparse.ArgumentParser(
        prog=f'feetech_provision.py {command}',
        description='ONE loose servo alone on the adapter.')
    ap.add_argument('--port', required=True)
    if command == 'assign-id':
        ap.add_argument('--from', dest='old', type=_loose_id, required=True,
                        help='the id the servo has now (a new one: 1)')
        ap.add_argument('--to', dest='new', type=_loose_id, required=True,
                        help='its new id (the leader: 11-16)')
    else:
        ap.add_argument('--id', type=_loose_id, required=True,
                        help='the id the servo has now (a new one: 1)')
    args = ap.parse_args(argv)
    if command == 'assign-id' and args.old == args.new:
        ap.error('--from und --to sind gleich')
    again = ('Den Befehl erneut ausführen (antwortet dann eine andere ID, ist '
             'sie schon gespeichert).')
    with _ends_in_a_sentence(args.port, again), \
            _over_the_adapter(args.port) as bus:
        if command == 'assign-id':
            assign_id(bus, args.old, args.new)
        else:
            limp_loose(bus, args.id)
    return 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] in (['assign-id'], ['limp-loose']):
        return _loose_main(argv[0], argv[1:])
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        epilog='One loose servo: "assign-id --port P --from N --to M" and '
               '"limp-loose --port P --id N" (each takes --help).')
    ap.add_argument('--arm', default='v1', choices=sorted(_ARM_SPECS),
                    help='which Feetech arm is on the bench (default: v1)')
    ap.add_argument('--role', default='follower',
                    choices=('follower', 'leader'),
                    help='follower (ids 1-6, default) or the leader arm (ids '
                         '11-16, torque-free, on its own adapter)')
    ap.add_argument('--transport', default='adapter',
                    choices=('adapter', 'board'),
                    help='adapter (default: a plain bus adapter, or the HAT\'s '
                         'servo socket with SW1 at USB) or board (one servo '
                         'swapped on an assembled kit, through its HAT)')
    ap.add_argument('--authority-key', default=None, metavar='PATH',
                    help='with --transport board: the provisioning '
                         'authority\'s key on its medium; openssl alone reads it')
    ap.add_argument('--port', required=True)
    ap.add_argument('--serial', required=True,
                    help='vendor sticker serial, e.g. V1-0001')
    ap.add_argument('--signs', default=None,
                    help='comma-separated ±1 joint direction signs, one per '
                         'servo (default: all +1)')
    ap.add_argument('--out', default=None,
                    help='record directory (default: <arm>_records beside this '
                         'script)')
    ap.add_argument('--dry-run', action='store_true',
                    help='read + report only; no EEPROM writes')
    args = ap.parse_args(argv)
    board = args.transport == 'board'
    if board and args.role == 'leader':
        ap.error('Der Leader-Arm hat keine Steuerplatine: ohne --transport '
                 'board, allein an seinem eigenen Adapter')
    if board and not args.authority_key:
        ap.error('--transport board braucht --authority-key')
    if args.authority_key and not board:
        ap.error('--authority-key gibt es nur mit --transport board')

    spec = apply_arm_spec(args.arm)
    n_servos = len(SERVO_IDS)
    out_dir = args.out or str(Path(__file__).parent / spec['records_dir'])

    raw_signs = args.signs if args.signs is not None else ','.join(['1'] * n_servos)
    try:
        signs = tuple(int(v) for v in raw_signs.split(','))
    except ValueError:
        signs = ()
    if len(signs) != n_servos or any(v not in (-1, 1) for v in signs):
        print(f'[FEHLER] --signs braucht {n_servos} Werte aus '
              '{1,-1}.', file=sys.stderr)
        return 2

    if board:
        _refuse_the_key(args.authority_key)
        way = _through_the_board(args.port, args.authority_key)
    else:
        way = _over_the_adapter(args.port)
    with _ends_in_a_sentence(args.port), way as bus:
        if board and not args.dry_run:
            _ask_about_the_jig(bus, signs)
        record = provision(bus, args.serial.strip(), signs, spec,
                           dry_run=args.dry_run, role=args.role,
                           through_board=board)
    if args.dry_run:
        print(json.dumps(record, indent=2, sort_keys=True))
        return 0
    persist(record, Path(out_dir))
    if args.role == 'leader':
        # Torque_Limit (register 48) copies register 16 only at power-on.
        print('[OK] Leader-Arm provisioniert. Bitte das Netzteil des Leader-'
              'Arms einmal aus- und wieder einschalten, damit die '
              'Drehmomentgrenze 0 auch im Arbeitsspeicher gilt.')
    else:
        print('[OK] Provisionierung abgeschlossen — Arm ist dauerhaft '
              'kalibriert.')
    if board:
        # As the leader's: a servo takes its limit into RAM at power-on, and a
        # new claw has the factory's until then.
        print('[OK] Die Steuerplatine startet neu. Bitte die 12 V einmal aus- '
              'und wieder einschalten, damit die Drehmomentgrenze des neuen '
              'Servos auch im Arbeitsspeicher gilt.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
