# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm spec of the native kit: the V1 follower and its leader, as data.

``render.py`` turns this module into ``native/firmware/core/generated/bp_arm_spec.h`` (the
firmware's integer constants) and ``edubotics_boardproto/arm_spec_gen.py`` (the app's copy;
this module itself is not shipped). Nothing reads it at run time.

Every value that today's V1 driver, its bus module or the provisioning tool also states is
held equal to them by ``test_native_arm_spec_lockstep.py`` (the files are named in
``reference_paths.py``); a value here moves only together with them. The deliberate
differences are listed there: ``LOOP_HZ`` (100 Hz on the board, 50 Hz in the driver) and
the env knobs of the driver, which are compiled constants here (spec B D-B9, D-B10: no
per-rig override and no wire switch disables a guard).

Stdlib only; plain literals wherever the value is a literal in the reference. The one exception is the
collision stop's gravity model (B16): its chain and link masses are read from the driver geometry's
source (``_reference_literals``), so the firmware's port and the driver compute from one set of numbers.
"""

from __future__ import annotations

import ast
import importlib.util
import math
import os


def _reference_literals(rel_path, names):
    """The module-level literals ``names`` of a reference file (``reference_paths``), read from its source with
    ``ast.literal_eval``: the file is never imported or run."""
    here = os.path.dirname(os.path.abspath(__file__))
    found_spec = importlib.util.spec_from_file_location("_arm_spec_reference_paths",
                                                        os.path.join(here, "reference_paths.py"))
    paths = importlib.util.module_from_spec(found_spec)
    found_spec.loader.exec_module(paths)
    with open(paths.abspath(getattr(paths, rel_path)), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in names:
                found[node.targets[0].id] = ast.literal_eval(node.value)
    missing = sorted(set(names) - set(found))
    if missing:
        raise LookupError(f"{rel_path} no longer states {missing}")
    return found


ARM_PROFILE = "v1_studio"

# ── the follower: ids, names, limits (the driver's literals) ────────────────
SERVO_IDS = (1, 2, 3, 4, 5, 6)
JOINT_NAMES = ("joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint")
# URDF limits; the claw (RL_joint) is 0 = closed … 1.5708 = the full band. The EEPROM
# windows below are derived from them and are the provisioning fingerprint.
JOINT_LIMITS_RAD = (
    (-1.5708, 1.5708), (0.0, 3.1416), (0.0, 3.1416),
    (-1.9198, 1.9198), (-1.5708, 1.5708),
    (0.0, 1.5708),
)
HOME_JOINTS_RAD = (0.0, 0.64, 0.64, 0.0, 0.0)
GRIPPER_OPEN_RAD = 0.90
# The design's direction signs (all +1 until rig gate VR3 says otherwise). No per-rig
# override exists in the native stack (D-B9): another convention is a new arm spec plus
# re-provisioning. Equal to the driver's _DEFAULT_SIGNS.
JOINT_SIGNS = (1, 1, 1, 1, 1, 1)

TICKS_PER_REV = 4096
CENTER_TICK = 2048
RAD_PER_TICK = 2.0 * math.pi / TICKS_PER_REV

# The board's loop rate. The ONE deliberate difference from the driver (50 Hz there: a
# usbipd/WSL artefact; D-B5).
LOOP_HZ = 100

# ── the goal write (the driver's literals) ──────────────────────────────────
WRITE_ACCELERATION = 50
GOAL_SPEED_CAP_STEPS = 2840
SEED_SPEED_STEPS = 200

# ── guard constants: the driver's defaults, compiled in (D-B10) ─────────────
BOOT_POSITION_TOLERANCE_TICKS = 400       # _DEFAULT_BOOT_POSITION_TOLERANCE_TICKS
EDGE_REFUSE_MARGIN_TICKS = 40             # _DEFAULT_EDGE_REFUSE_MARGIN_TICKS
TORQUE_ABORT_ERROR_TICKS = 2048           # _DEFAULT_TORQUE_ABORT_ERROR_TICKS (TICKS_PER_REV // 2)
GOAL_EDGE_MARGIN_TICKS = 128              # _DEFAULT_GOAL_EDGE_MARGIN_TICKS
GOAL_EDGE_MARGIN_MAX_TICKS = 130          # _GOAL_EDGE_MARGIN_MAX_TICKS
POST_ENERGISE_READ_ATTEMPTS = 2
READ_FAIL_STOP_S = 1.0
BOOT_TORQUE_ON_ATTEMPTS = 3
BOOT_TORQUE_ON_RETRY_S = 1.0
PHYSICAL_TORQUE_REFUSALS = ("edge", "wrongway")

# ── servo models ────────────────────────────────────────────────────────────
# The V1 mixes models by design (STS3215 on ids 1/4/5/6, STS3250 on the shoulder and
# elbow 2/3); every identity check accepts the SET, never a per-id model.
STS3215_MODEL_NUMBER = 777
STS3250_MODEL_NUMBER = 2825
STS_ACCEPTED_MODELS = (STS3215_MODEL_NUMBER, STS3250_MODEL_NUMBER)

# ── the safety EEPROM a provisioned follower carries (the tool's literals) ──
ARM_MAX_TORQUE = 800            # ids 1–5
GRIPPER_MAX_TORQUE = 150        # the claw, the last id
PROTECTION_CURRENT = 310
OVERLOAD_TORQUE = 80
RETURN_DELAY = 0
# The tool normalises register 8 to 1 before its first awaited write (a 0 makes every
# awaited WRITE time out); a provisioned servo therefore reads 1.
RESPONSE_STATUS_LEVEL = 1
ANGULAR_RESOLUTION_SINGLE_TURN = 1

# ── the O4 leader (owner Q-B2 = (a): structurally limp; LEADER-DESIGN-O4) ───
LEADER_SERVO_IDS = (11, 12, 13, 14, 15, 16)
# ST3215-C001 on every joint (owner, 2026-12-12); its model number 777 is PLAUSIBLE until the sample ping.
LEADER_ACCEPTED_MODELS = (STS3215_MODEL_NUMBER,)
LEADER_JOINT_LIMITS_RAD = JOINT_LIMITS_RAD            # zeroed on the follower's jig pose: the follower's windows
LEADER_MAX_TORQUE = 0                                 # a compile-time literal, never an option (D-B20)
# Present_Voltage (0.1 V) a leader servo may read: its own 6 V supply, never the follower's 12 V (design §9.2; a
# proposal, C001 is rated 6–7.4 V).
LEADER_VOLTAGE_RANGE_DV = (50, 84)

# ── the servo register map the firmware reads or writes (STS, little-endian) ─
# name: (address, size in bytes); the addresses are held equal to the bus module's REG_*.
STS_REGISTERS = {
    "FIRMWARE_MAJOR": (0, 2),            # major at 0, minor at 1
    "MODEL_NUMBER": (3, 2),
    "ID": (5, 1),
    "BAUD_RATE": (6, 1),
    "RETURN_DELAY": (7, 1),
    "RESPONSE_STATUS_LEVEL": (8, 1),
    "MIN_POSITION_LIMIT": (9, 2),
    "MAX_POSITION_LIMIT": (11, 2),
    "MAX_TORQUE_LIMIT": (16, 2),
    "PHASE": (18, 1),
    "PROTECTION_CURRENT": (28, 2),
    "ANGULAR_RESOLUTION": (30, 1),
    "HOMING_OFFSET": (31, 2),
    "OPERATING_MODE": (33, 1),
    "OVERLOAD_TORQUE": (36, 1),
    "TORQUE_ENABLE": (40, 1),
    "ACCELERATION": (41, 1),
    "GOAL_POSITION": (42, 2),
    "GOAL_TIME": (44, 2),
    "GOAL_SPEED": (46, 2),
    "TORQUE_LIMIT": (48, 2),
    "LOCK": (55, 1),
    "PRESENT_POSITION": (56, 2),
    "PRESENT_SPEED": (58, 2),
    "PRESENT_LOAD": (60, 2),
    "PRESENT_VOLTAGE": (62, 1),
    "PRESENT_TEMPERATURE": (63, 1),
    "STATUS": (65, 1),
    "PRESENT_CURRENT": (69, 2),
}

# Sign-magnitude sign bits (not two's complement).
SIGN_BIT_POSITION = 15          # positions, speeds
SIGN_BIT_HOMING_OFFSET = 11
SIGN_BIT_LOAD = 10
CURRENT_UNREAD = -32768          # DIAG_CURRENTS: the read of all six lost this servo; no current reads so (15 bits)

# ── register 40 (Torque_Enable) is a command, not a boolean ─────────────────
# An allowlist of the two values the stack has semantics for, in EVERY build variant
# (owner R5 dropped the bench damping value). 128 re-datums the joint where it stands.
SAFE_TORQUE_ENABLE_VALUES = (0, 1)

# ── the status byte of every reply (the bus module's ERROR_BITS_DE order) ───
# 0x10 is deliberately unnamed (the vendor tables disagree); every bit outside these
# masks is reported by value.
STATUS_BITS = (
    (0x01, "voltage"),
    (0x02, "angle_sensor"),
    (0x04, "overheat"),
    (0x08, "overcurrent"),
    (0x20, "overload"),
)

# ── the boot fingerprint (appendix protocol §6.1 G1/G2, §6.2) ───────────────
# A window read back within ±1 tick of the designed one is accepted (the driver's rule).
FP_WINDOW_TOLERANCE_TICKS = 1
PHASE_MULTITURN_BIT = 4
# Register 7 is checked only once B9 has read it on both models (the vendor table calls
# it reserved; FX-C9). Until then the check, its read included, is compiled out.
RETURN_DELAY_CHECKED = False
# The whole Phase byte per model, once B9 recorded the provisioned value (FX-C9). Empty =
# only the bit-4 rule (G2) runs.
PHASE_EXPECTED = {}

# The registers of one servo the fingerprint judges, in the driver's read order (ping,
# model, then mode, phase, the two limits, present, firmware, resolution inside one try),
# followed by the extended set of §6.2. (slot name, register address, size); size 0 = the
# ping. A boot snapshot carries one value per slot, -1 for "no reply".
FINGERPRINT_SLOTS = (
    ("ping", 0, 0),
    ("model", 3, 2),
    ("mode", 33, 1),
    ("phase", 18, 1),
    ("min_limit", 9, 2),
    ("max_limit", 11, 2),
    ("present", 56, 2),
    ("firmware", 0, 2),
    ("angular_resolution", 30, 1),
    ("max_torque", 16, 2),
    ("protection_current", 28, 2),
    ("overload_torque", 36, 1),
    ("return_delay", 7, 1),
    ("response_level", 8, 1),
)

# ── the provisioning passthrough (appendix protocol §3.5, FX-C17) ───────────
# Exactly the register bytes tools/feetech_provision.provision writes; register 40 only
# with the value 0. B10's passthrough enforces it.
PASSTHROUGH_WRITE_REGISTERS = (7, 8, 9, 10, 11, 12, 16, 17, 18, 28, 29, 30, 31, 32, 33, 36, 40, 55)
PASSTHROUGH_REG40_VALUES = (0,)

# ── the kernel (spec B, B08; appendix protocol §5): compiled constants, no wire switch (D-B10) ──
# The per-mode Acceleration of the goal block (§5.2's table): 50 in every mode until X1 and X8
# (owner MD3/MD5). Changing a cell is a Rule §2 change (ask-first). ENERGISE's seed keeps
# WRITE_ACCELERATION with SEED_SPEED_STEPS.
ACCELERATION_MOVING = 50
ACCELERATION_TELEOP = 50
ACCELERATION_SETPOINT = 50
# PATH_DECEL (§5.4, FX-C4): A_STOP = MOVING's Acceleration × 100 steps/s² per LSB; T_stop is
# capped at 2 s.
A_STOP_TICKS_S2 = 5000
T_STOP_CAP_US = 2_000_000
EXECUTOR_QUEUE_POINTS = 512
# The heartbeat (link) watchdog and the TELEOP stream watchdog (§5.5): 1.0 s, a CONFIG may only
# lower them, to no less than 200 ms. The ranges are in ms, as CONFIG carries them.
T_LINK_US = 1_000_000
T_STREAM_US = 1_000_000
LINK_TIMEOUT_MS_RANGE = (200, 1000)
TELEOP_TIMEOUT_MS_RANGE = (200, 1000)
# The idle torque-off (owner R5 as reworded by D1): 300 s after the later of the last HEARTBEAT of any
# session and the last successful ENERGISE, while torqued. A servo that still reads torqued after the
# torque-off and its one repeat is asked again once per T_IDLE_RETRY_US while that reference stands (Q1).
T_IDLE_TORQUE_OFF_US = 300_000_000
T_IDLE_RETRY_US = 1_000_000
# A servo that does not answer jumps to whatever goal stands when it does again. So while the arm moves no goal goes further
# than this from the last one it has heard; the next one would, and the motion is over (§5.5, D-20261225-a-silent-servo-ends-the-motion).
# 8.8 degrees, 5.8 cm at full reach. Slower motions end by READ_FAIL_STOP_S.
SILENT_GOAL_TICKS = 100
# The BOOT key (owner R4): 3 consecutive low readings = pressed, 3 high = released.
STOP_KEY_DEBOUNCE_CYCLES = 3
# The boot probe is re-run every second while its verdict is not ok (§5.1).
PROBE_RETRY_US = 1_000_000
# A refused SETPOINT raises its event at most once per second (§3.4).
SETPOINT_REFUSED_EVENT_US = 1_000_000
# A servo's status bits raise an event at most once per 5 s (the driver's rate).
STATUS_BITS_EVENT_US = 5_000_000
# health_warn (main spec §8.4) — PROPOSED thresholds, the owner approves them at RG-H1/B2:
# 60 °C; 1.5 A for 10 s (Present_Current counts 6.5 mA, so 231 raw); 10.8 V. One event per
# servo and kind per 5 s.
HEALTH_WARN_TEMP_C = 60
HEALTH_WARN_CURRENT_RAW = 231
HEALTH_WARN_CURRENT_US = 10_000_000
HEALTH_WARN_VOLTAGE_DV = 108
HEALTH_WARN_EVENT_US = 5_000_000

# ── the target generator and SETPOINT's acceptance (§5.4; owner MD1/MD2) ────
# The grace G after a row's span and the TELEOP hold H_TELE; a span is 0 (a rest frame) or
# 5–100 ms.
GENERATOR_GRACE_US = 10_000
H_TELE_US = 30_000
SPAN_MIN_US = 5_000
SPAN_MAX_US = 100_000
# R1's per-joint speed limit V_j (ticks/s): the teleoperated leader's p99.9 over three SO-100
# datasets × 1.25, capped at GOAL_SPEED_CAP_STEPS (owner MD8; research
# sim/out/envelope_per_joint.json; X3 re-derives it from the first V1 recordings). The claw's is
# the cap itself (revision 8).
SETPOINT_V_TICKS_S = (1698, 2260, 1673, 1105, 1028, 2840)

# ── the tracker (§5.4 „Tracker"; owner MD6/MD8; compiled only with BP_TRACKER, off in every
# shipped build until X1's rule switches it on) ─────────────────────────────
# Exact Q8 integers per 10 ms cycle (research sim/tracker2.py: max(1, round(x · h^k · 256))):
# V (Q8 ticks/cycle), A (Q8 ticks/cycle²), J (Q8 ticks/cycle³). Physical values, ticks/s^k:
# V (1698, 2260, 1673, 1105, 1028, 2840); A (8437.5, 23750, 13242.1875, 15781.25, 18554.6875,
# 15000); J (343750, 792968.75, 441406.25, 699218.75, 1027343.75, 600000); the stop limits
# A_s 25400 ticks/s² (39.0 rad/s²) and J_s 2·10⁶ ticks/s³ (3068 rad/s³) for every joint.
TRACKER_VQ = (4347, 5786, 4283, 2829, 2632, 7270)
TRACKER_AQ = (216, 608, 339, 404, 475, 384)
TRACKER_JQ = (88, 203, 113, 179, 263, 154)
TRACKER_STOP_AQ = 650
TRACKER_STOP_JQ = 512
TRACKER_NV = 2                   # T_V = 20 ms
TRACKER_NLIN = 8                 # T_LIN = 80 ms
TRACKER_Q = 256                  # Q8 fixed point
# CONFIG key 4 TRACKER_SCALE_PCT (the teachers' tighten-only limit): 20…100, default 100.
TRACKER_SCALE_PCT_RANGE = (20, 100)

# ── the collision stop (B16; appendix protocol §7.4; owner O10, N7, M5 = (a)) ────
# The gravity model is today's driver geometry's ``limp_gravity_torques``: its chain (``_V1_J*``, the joint axes,
# the axis it takes each joint's torque about), its link masses and g, read from its source (never copied), so the
# firmware's float32 port (core/gravity.c) and the driver compute from one set of numbers and a change there moves
# ARM_SPEC_HASH. Joint origins (m) and fixed rpy (rad) per joint 1–5; masses as (frame 1–5, kg, CoM in that frame).
_geometry = _reference_literals("DRIVER_GEOMETRY", (
    "_V1_J1_XYZ", "_V1_J2_XYZ", "_V1_J3_XYZ", "_V1_J4_XYZ", "_V1_J5_XYZ",
    "_V1_J1_RPY", "_V1_J2_RPY", "_V1_J3_RPY", "_V1_J4_RPY", "_V1_J5_RPY",
    "_V1_AXES", "_TOWER_DROOP_AXIS_LOCAL", "V1_LINK_MASSES", "TOWER_GRAVITY_M_S2"))
GRAVITY_JOINT_XYZ = tuple(_geometry[f"_V1_J{j}_XYZ"] for j in range(1, 6))
GRAVITY_JOINT_RPY = tuple(_geometry[f"_V1_J{j}_RPY"] for j in range(1, 6))
GRAVITY_JOINT_AXES = _geometry["_V1_AXES"]
GRAVITY_TORQUE_AXIS = _geometry["_TOWER_DROOP_AXIS_LOCAL"]
GRAVITY_LINK_MASSES = _geometry["V1_LINK_MASSES"]
GRAVITY_M_S2 = _geometry["TOWER_GRAVITY_M_S2"]
del _geometry
# The detector judges joints 1–5 (the claw, the last servo, is excluded). The compiled scope is the modes it is
# armed in; CONFIG key 1 may add 'setpoint' and 'program' (MOVING/STOPPING), never remove (§3.2). Owner N7: it
# becomes ('teleop', 'program') in the first build after X11 shows 0 false trips on all 180 legs and the owner
# signed the stop; SETPOINT stays off.
COLLISION_JOINTS = 5
COLLISION_SCOPE_COMPILED = ("teleop",)
# Equal to today's OMX teleop e-stop (spec B §7.4): the low-speed gate (collision_detector.DEFAULT_VELOCITY_GATE,
# kept until B6 says otherwise), the debounce (its DEFAULT_DEBOUNCE_MS 150 at LOOP_HZ), the settle window after
# ENERGISE, a mode entry and CLEAR_LATCH (collision_monitor.COLLISION_SETTLE_WINDOW_S) and the time between the two
# holds after a trip (its RELAX_RESEND_EVERY_S). The monitor holds three times, because its message could be lost; the
# board's cannot. The second one lets go of what the thing it met still gives back; a third would only add what the
# weight model gets wrong once more (coordinator 2026-12-25).
COLLISION_VELOCITY_GATE_RAD_S = 0.05
COLLISION_DEBOUNCE_CYCLES = 15
COLLISION_SETTLE_WINDOW_S = 0.5
COLLISION_RELAX_RESEND_EVERY_S = 0.35
COLLISION_RELAX_SENDS = 2
# A missed reply (owner decision 2026-12-14, Rule §2 sign-off of the design): a joint that answered keeps its count
# and is judged with the other joints' last positions while each is at most COLLISION_STALE_CYCLES cycles old and its
# joint was last read within the gate (coordinator 2026-12-14); a joint not judged in a cycle (its own reply missed,
# or a position its gravity torque needs failing that) holds its count, and more than COLLISION_STALE_CYCLES such
# cycles in a row restart it. A position that old of a joint last read within the gate is 0.96 ticks behind at
# constant speed plus what the joint accelerated meanwhile: 3.2 ticks at Acceleration 50, 12.4 at 254, 18.6 at the
# simulated motor's 60 rad/s²; a·τ of joints 2–4 then moves by at most 2.1, 6.7, 25.9 and 38.8 load units with every
# joint that old at once (test_native_collision.py::Dropout), far below θ ≥ 100.
COLLISION_STALE_CYCLES = 3
# A motion's end (owner decision 2026-12-14; TELEOP's by the coordinator's, the same day): after every scope that
# judges motion (TELEOP; SETPOINT and PROGRAM once added) the stop keeps judging HOLD after the last point (the
# servos lag their last goal) until every torqued arm joint has read |vel| within the gate for
# COLLISION_TAIL_REST_S (twice the debounce, so a contact whose candidates start as the arm stops completes its
# count), at most COLLISION_TAIL_MAX_S after the last point (at least twice the slowest stop the simulator shows,
# 0.61 s: joint 2 commanded across its window at the goal-speed cap; ASSUMPTION until X1 measures the servos).
COLLISION_TAIL_REST_S = 0.3
COLLISION_TAIL_MAX_S = 1.25
# The heaviest object a school lifts, in grams (the owner signs it at sitting 7; D-20261225-b16-payload). The model knows the
# arm and not what its claw carries, so whatever is lifted reads as a push: θ holds what this weight asks of each joint
# where the servos hold it, and on top of that the room an empty arm needs (native/bench/lib/payload.py computes it,
# b6_fit.py writes it). More weight, more force before a contact stops the arm: with 200 g 3.2 N at HOME and 10.6 at the
# most of the 15 that are allowed, and the servos hold it over the whole reach; with 300 g 4.2 and 13.1, and stretched out
# beyond 44 cm they give way (design values).
COLLISION_PAYLOAD_G = 200
# The residual model per joint 1–5, in load units (±1000 = full PWM): pred = a·τ + b·sign(ω)·[|ω| > ω0] + c·ω + d
# with τ the gravity torque (N·m) and ω the speed (rad/s), both in the servo's own direction; a trip candidate is
# |load − pred| ≥ θ at |ω| ≤ the gate. COLLISION_FIT_RECORD names the B6 records b6_fit.py fitted them from (their ids, comma-separated: the renderer takes
# nothing else, and no design values beside them), and with it the stop is armed in its whole scope. None: no bench has run, the stop is armed only where CONFIG key 1 asks for it
# (a sound arm of the weight calculation, which is half the URDF's masses above, tripped itself at rest in 28 % of the
# poses), no production image builds, and these are design values (ASSUMPTION): a = the simulator's load per N·m (≈ 1000 / the
# vendor's stall torque, STS3215 on joints 1, 4, 5 and STS3250 on 2, 3), b = c = d = 0, θ = 300 (the OMX's
# calibration floor, 0.30 of full scale), ω0 = the gate. B6 replaces them before the stop is signed off.
COLLISION_FIT_RECORD = None
COLLISION_A = (340.0, 204.0, 204.0, 340.0, 340.0)
COLLISION_B = (0.0, 0.0, 0.0, 0.0, 0.0)
COLLISION_C = (0.0, 0.0, 0.0, 0.0, 0.0)
COLLISION_D = (0.0, 0.0, 0.0, 0.0, 0.0)
COLLISION_THETA = (300.0, 300.0, 300.0, 300.0, 300.0)
COLLISION_OMEGA0_RAD_S = (0.05, 0.05, 0.05, 0.05, 0.05)
# A servo without an integral term stands off its goal by what it carries: goal − reading = k · load, ticks for each load
# unit, k with the servo's own sign (none for joints 1 and 5, which carry nothing). A hold at the measured position (the
# stop's, STOP „hold measured") holds at the reading plus k times the load the model expects there at rest, so the arm
# neither presses on nor sinks (coordinator 2026-12-25; collision.h, bp_collision_hold). Without a B6 record it holds
# the bare reading: the model above expects twice the arm's weight and would lift it. Design values (ASSUMPTION), the
# tower guard's (feetech_geometry.TOWER_DROOP_DESIGN_ENV_V1_RAD over its torques and COLLISION_A); B6's load maps
# measure them, and b6_fit.py writes them with the model.
HANG_TICKS_PER_LOAD = (0.0, -0.068, -0.082, -0.164, 0.0)


# ── derived values ──────────────────────────────────────────────────────────
def position_limit_window(lo_rad, hi_rad, sign):
    """Designed limit pair → the EEPROM ``Min/Max_Position_Limit`` window around the designed
    zero, sign-aware and clamped to [0, 4095]: the bus module's formula, held equal to it on
    every limit/sign pair by the lockstep test."""
    a = CENTER_TICK + int(round(lo_rad * sign / RAD_PER_TICK))
    b = CENTER_TICK + int(round(hi_rad * sign / RAD_PER_TICK))
    lo, hi = (a, b) if a <= b else (b, a)
    return max(0, lo), min(TICKS_PER_REV - 1, hi)


def rpy_matrix(r, p, y):
    """Rz·Ry·Rx of a fixed joint rotation: the driver geometry's ``_rpy_matrix``, operation for operation, so
    ``GRAVITY_FIXED_ROT`` equals its ``_V1_FIXED`` rotations bit for bit (the lockstep test)."""
    cr, sr = math.cos(r), math.sin(r)
    cp, sp = math.cos(p), math.sin(p)
    cy, sy = math.cos(y), math.sin(y)
    return (
        (cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr),
        (sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr),
        (-sp, cp * sr, cp * cr),
    )


def max_torque_expected(index):
    """``Max_Torque_Limit`` of the follower servo at joint ``index``: the claw (the last id)
    carries the pinch floor, every other joint the arm value (the tool's rule)."""
    return GRIPPER_MAX_TORQUE if index == len(SERVO_IDS) - 1 else ARM_MAX_TORQUE


WINDOWS = tuple(position_limit_window(*JOINT_LIMITS_RAD[i], JOINT_SIGNS[i]) for i in range(len(SERVO_IDS)))
LEADER_WINDOWS = tuple(position_limit_window(*LEADER_JOINT_LIMITS_RAD[i], JOINT_SIGNS[i])
                       for i in range(len(LEADER_SERVO_IDS)))
MAX_TORQUE_EXPECTED = tuple(max_torque_expected(i) for i in range(len(SERVO_IDS)))
# W_j of appendix protocol §5.4: the EEPROM window ∩ the per-cycle command band
# [GOAL_EDGE_MARGIN_TICKS, 4095 − GOAL_EDGE_MARGIN_TICKS]. Every SETPOINT target and every goal the
# generator (and the tracker) writes stays inside it.
SETPOINT_WINDOWS = tuple((max(lo, GOAL_EDGE_MARGIN_TICKS), min(hi, TICKS_PER_REV - 1 - GOAL_EDGE_MARGIN_TICKS))
                         for lo, hi in WINDOWS)
# The gravity model's fixed joint rotations (float64; the firmware takes them as float32 literals).
GRAVITY_FIXED_ROT = tuple(rpy_matrix(*rpy) for rpy in GRAVITY_JOINT_RPY)
