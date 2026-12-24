# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B6: the collision stop on the follower board (spec B, B16; appendix proofs §2 B6, X11).

Three runs, each its own record, on HAT (A) with the ``bench`` firmware (the kernel with the collision stop) on the
V1 follower, the board's ARM_SPEC this checkout's (else refused). ``--gate X11`` records the same runs as X11's re-run
of B6 under the executor configuration that ships; X11's 180 legs of every moving arm motion in seven classes and its
fingertip and pinch force (appendix proofs X11) are not driven by these tools:

  maps     the load model's data: ``--poses`` poses (``map_poses``: every glide at least ``FLOOR_CLEARANCE_M`` above
           the table in the driver's box model, clear of the arm itself in the product's, and asking no joint for
           more than ``MAPS_LOAD_FRACTION`` of its Max_Torque_Limit in the board's model, every held pose no more
           than ``MAPS_POSE_FRACTION``; the first glide, from where the arm stands, too, else the run refuses to
           start) at each of
           ``SPEEDS_RAD_S``; every STATE of each glide and of a hold at its pose (100 Hz: position, speed,
           ``Present_Load``, status) and every HEALTH (10 Hz: ``Present_Current`` beside it, the better torque proxy
           for a later in-motion detector) go to the raw tables b6_fit.py reads. The board's stop is not armed (HOLD
           and MOVING without PROGRAM). A servo protection bit (``PROTECTION_BITS``) stops the run, torques off and
           fails it. Summary: the residual of the board's current model per joint, at rest and moving.
  contact  the trip force: the arm held in SETPOINT at HOME (CONFIG adds SETPOINT to the scope); the operator
           presses a spring gauge at each of ``CONTACT_POINTS`` slowly until the stop trips and types its peak
           reading; the latency runs from the first cycle of the run of candidates that tripped (recomputed from
           the STATEs with the board's model) to the trip.
  soak     free teleop with the leader for ``--minutes`` (the arm link's own core in this process — its relay, its
           liveness gate — with this script as the engine); every collision event is a false trip (nothing is
           touched), recovered by the arm link's activation; the follower samples go to the raw table.

A maps or soak run that Ctrl+C or an error ends early still writes its record, marked partial (a failure).

Proposed bars (appendix proofs B6): a trip force of at most 15 N at the claw (the OMX baseline instead, measured the
same way, where the OMX rig is available); a latency of at most 150 ms after the debounce; 0 false trips in 30 min.

    python native/bench/b6_collision.py maps --bench --port COM5 --arm-serial V1-0001
    python native/bench/b6_collision.py contact --bench --port COM5 --arm-serial V1-0001
    python native/bench/b6_collision.py soak --bench --port COM5 --leader-port COM7 --arm-serial V1-0001
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import bench_bus, driver_ast, hat_arm, hat_link, keyboard  # noqa: E402
from lib.bench_arm import TORQUE_OFF_ATTEMPTS, TORQUE_OFF_FAILED  # noqa: E402

import reference_paths  # noqa: E402  (native/protocol, on the path through lib)

from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import convert  # noqa: E402
from edubotics_boardproto.reference import collision as model  # noqa: E402
from edubotics_boardproto.reference.rng import SplitMix64  # noqa: E402

HOME = tuple(spec.HOME_JOINTS_RAD) + (spec.GRIPPER_OPEN_RAD,)
OBSERVATION = (0.0, 0.10, 2.20, -1.61, 0.0, spec.GRIPPER_OPEN_RAD)
SPEEDS_RAD_S = (0.3, 0.8, 1.6)
MIN_GLIDE_S = 0.6
HOLD_S = 1.0
FLOOR_CLEARANCE_M = 0.030
# The servo's overload protection acts above Overload_Torque (OVERLOAD_TORQUE, 80 %) of its Max_Torque_Limit held for
# Protection_Time (2 s) and then limits the output to 20 % (the vendor memory table; feetech_sim): the arm sags. A map
# pose or glide sample asking a joint for more than 60 % in the board's model is refused: 4/3 of headroom for that
# model's gain (until B6 fits it, the design value: about 1000 / the rated stall torque, ASSUMPTION) and for the
# friction and acceleration the gravity model leaves out.
MAPS_LOAD_FRACTION = 0.60
# A held pose keeps 5 % below that ceiling (the coordinator's decision of 2026-12-14): the observation pose asks 479
# of the 480 the ceiling allows at the design gain with the URDF masses B16 renders, 2.196 times the V1 mass update's
# (feat/v1-cad-masses), which takes that load to about 42 % (joint 2: 479 to 200); until that render the maps run
# leaves it out.
MAPS_POSE_FRACTION = 0.95 * MAPS_LOAD_FRACTION
START_REFUSAL = ("The arm cannot glide from where it stands to HOME within the map's rules (the servos' load, the "
                 "table, the arm itself): bring the arm near HOME by hand, then start again.")
LOAD_STEP_RAD = 0.01             # along a glide: a 0.0005 rad step finds the same maxima within 0.01 load units
POSE_MARGIN_RAD = 0.15
POSE_SEED = 0xB6
HEARTBEAT_S = 0.1
SETPOINT_S = 1 / 30
CONTACT_POINTS = ("the claw's tip", "the forearm, just before the wrist", "the upper arm, at its middle")
CONTACT_REPEATS = 3
CONTACT_WAIT_S = 60.0
BAR_FORCE_N = 15.0
BAR_LATENCY_AFTER_DEBOUNCE_MS = 150
DEBOUNCE_MS = spec.COLLISION_DEBOUNCE_CYCLES * 1000 // spec.LOOP_HZ
COLLISION_LATCH = 1 << G.BITS["latch"]["collision"]
SETPOINT_SCOPE = 1 << G.BITS["collision_scope"]["setpoint"]
PROGRAM_PURPOSE = G.ENUMS["traj_purpose"]["program"]
STATE_COLUMNS = (["t_us", "pose", "speed", "phase", "missed", "torque_mask", "latch", "flags"]
                 + [f"{k}{j}" for k in ("pos", "vel", "load", "status") for j in range(1, 7)])
HEALTH_COLUMNS = ["t_us"] + [f"{k}{j}" for k in ("current", "temp", "voltage") for j in range(1, 7)]
PHASES = {"glide": 0, "hold": 1, "contact": 2, "teleop": 3}
# The servo protections that unload or limit it (Unload_Condition's overheat, overcurrent and overload bits).
PROTECTION_BITS = sum(mask for mask, name in spec.STATUS_BITS if name in ("overheat", "overcurrent", "overload"))


# ── the board session ─────────────────────────────────────────────────────────
class Board:
    """One bench session on the board: commands with their ACKs, a HEARTBEAT every ``HEARTBEAT_S`` while it runs,
    every STATE, HEALTH and EVENT kept in arrival order."""

    def __init__(self, link, clock=time.monotonic):
        self.link = link
        self.clock = clock
        self.cmd_id = 0xB6000
        self.states, self.healths, self.events = [], [], []
        self.tags = (0, 0, PHASES["glide"])
        self.next_hb = 0.0

    def hello(self):
        """HELLO, then the board's ARM_SPEC: refused unless it is this checkout's (the arm link's rule, D6)."""
        ack = self.link.hello()
        got = self.link.wait(lambda n, _f: n == "ARM_SPEC", 1.0)
        if got is None:
            raise RuntimeError("the board sent no ARM_SPEC after its HELLO_ACK")
        if not spec.arm_spec_matches(got[1]["arm_spec_hash"]):
            raise RuntimeError(f"the board was built from another arm spec ({bytes(got[1]['arm_spec_hash']).hex()}, "
                               f"this checkout {spec.ARM_SPEC_HASH.hex()}): flash the bench build of this checkout")
        self.heartbeat()
        return ack

    def heartbeat(self):
        self.link.send("HEARTBEAT", {"session_nonce": self.link.nonce})
        self.next_hb = self.clock() + HEARTBEAT_S

    def _collect(self):
        for name, fields, _at in self.link.pending:
            if name == "STATE":
                self.states.append((self.tags, fields))
            elif name == "HEALTH":
                self.healths.append(fields)
            elif name == "EVENT":
                self.events.append(fields)
        self.link.pending.clear()

    def run(self, seconds, setpoint=None, until=None):
        """Run ``seconds`` with the heartbeat (and, given ``setpoint`` ticks, a SETPOINT at 30 Hz); sooner once
        ``until()`` holds."""
        end = self.clock() + seconds
        next_sp = self.clock()
        while self.clock() < end and not (until and until()):
            if self.clock() >= self.next_hb:
                self.heartbeat()
            if setpoint is not None and self.clock() >= next_sp:
                self.link.send("SETPOINT", {"seq": 0, "tick": list(setpoint), "v_ff": [0] * 6, "span_us": 0})
                next_sp += SETPOINT_S
            self.link.wait(lambda _n, _f: False, min(0.01, max(0.0, end - self.clock())))
            self._collect()

    def command(self, name, fields=None):
        """``name`` with a fresh cmd_id; its result's name (raises when no ACK comes)."""
        self.cmd_id += 1
        fields = dict(fields or {}, cmd_id=self.cmd_id)
        self.link.send(name, fields)
        ack = self.link.ack_for(self.cmd_id, 1.0)
        self._collect()
        if ack is None:
            raise RuntimeError(f"{name}: no ACK")
        return hat_link.CODE_NAMES.get(ack["result"], "ok" if ack["result"] == 0 else ack["result"])

    def state(self):
        self.run(0.03)
        return self.states[-1][1]

    def glide(self, target_rad, speed_rad_s, tags, until=None):
        """A TRAJ from the held goal to ``target_rad`` (six joints) at ``speed_rad_s`` on the largest joint (its run
        ends sooner once ``until()`` holds; no TRAJ at all when it holds before)."""
        st = self.state()
        if until and until():
            return 0.0
        start = [convert.tick_to_rad(t, s) for t, s in zip(st["goal"], spec.JOINT_SIGNS)]
        duration = max(MIN_GLIDE_S, max(abs(b - a) for a, b in zip(start[:5], target_rad[:5])) / speed_rad_s)
        ticks = [convert.rad_to_command_tick(q, s) for q, s in zip(target_rad, spec.JOINT_SIGNS)]
        self.tags = tags
        result = self.command("TRAJ", {"flags": 0, "purpose": PROGRAM_PURPOSE, "start_at_us": 0,
                                       "points": [{"t_us": 0, "tick": list(st["goal"])},
                                                  {"t_us": int(duration * 1e6), "tick": ticks}]})
        if result != "ok":
            raise RuntimeError(f"the glide was refused: {result}")
        self.run(duration + 0.05, until=until)
        return duration


class StartRefused(RuntimeError):
    """The first glide, from the arm's start pose, breaks the map's rules: the run refuses before anything moves."""


# ── poses ───────────────────────────────────────────────────────────────────
def load_fraction(q):
    """The largest share of its Max_Torque_Limit the board's model asks of a joint 1–5 holding ``q`` at rest."""
    tau = model.gravity_tau(q[:5])
    return max(abs(model.predicted_load(model.COMPILED, j, tau[j], 0)) / spec.MAX_TORQUE_EXPECTED[j]
               for j in range(model.N))


def glide_load_fraction(a, b):
    """``load_fraction``'s largest value along the joint-space line from ``a`` to ``b`` (``LOAD_STEP_RAD`` apart)."""
    n = max(1, math.ceil(max(abs(y - x) for x, y in zip(a[:5], b[:5])) / LOAD_STEP_RAD))
    return max(load_fraction([x + (y - x) * k / n for x, y in zip(a[:5], b[:5])]) for k in range(n + 1))


def self_collision_model():
    """The product's conservative box model of the V1 (``workflow/arm_geometry.py`` on ``workflow/v1_ik.py``'s
    frames: one box per link that contains its full-resolution mesh), from this checkout's server package (numpy)."""
    parent = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    from physical_ai_server.workflow import arm_geometry, v1_ik  # noqa: PLC0415 - numpy and the server package
    return arm_geometry.ArmGeometry(v1_ik.V1IKSolver())


def glide_ok(a, b, fg, arm):
    """The glide from ``a`` to ``b`` asks no joint for more than ``MAPS_LOAD_FRACTION``, stays ``FLOOR_CLEARANCE_M``
    above the table (the driver's box model) and clear of the arm itself (the product's: a separation above 0)."""
    if glide_load_fraction(a, b) > MAPS_LOAD_FRACTION:
        return False
    clear = fg.swept_lowest_z(list(a[:5]), list(b[:5]), fg.V1)
    if clear is None or clear < FLOOR_CLEARANCE_M:
        return False
    gap = arm.swept_self_clearance(list(a[:5]), list(b[:5]))
    return gap is not None and gap > 0.0


def map_poses(count, seed=POSE_SEED, geometry=None):
    """HOME, the observation pose while it asks no more than ``MAPS_POSE_FRACTION`` (left out until the V1 mass
    update) and seeded poses inside every joint's limits (``POSE_MARGIN_RAD`` in) that ask no more either, each
    reached from the one before along a joint-space line ``glide_ok`` accepts, and the last glide back to HOME too
    (every speed's pass starts there); the claw open."""
    fg = geometry or driver_ast.load_geometry()
    arm = self_collision_model()
    if load_fraction(HOME) > MAPS_POSE_FRACTION:
        raise RuntimeError("HOME asks more than a map pose may")
    poses, r = [HOME], SplitMix64(seed)
    if load_fraction(OBSERVATION) <= MAPS_POSE_FRACTION:
        if not glide_ok(HOME, OBSERVATION, fg, arm):
            raise RuntimeError("the glide from HOME to the observation pose is not a map glide")
        poses.append(OBSERVATION)
    lim = [(lo + POSE_MARGIN_RAD, hi - POSE_MARGIN_RAD) for lo, hi in spec.JOINT_LIMITS_RAD[:5]]
    tries = 0
    while len(poses) < count:
        tries += 1
        if tries > 200 * count:
            raise RuntimeError("too few map poses")
        q = tuple(lo + (hi - lo) * r.below(1_000_001) / 1_000_000 for lo, hi in lim) + (spec.GRIPPER_OPEN_RAD,)
        if load_fraction(q) > MAPS_POSE_FRACTION or not glide_ok(poses[-1], q, fg, arm):
            continue
        if len(poses) == count - 1 and not glide_ok(q, HOME, fg, arm):
            continue
        poses.append(q)
    return poses[:count]


# ── the residual of the board's model over a run ────────────────────────────
def torqued_through(masks):
    """Per cycle, the joints torqued both at its reading and after it: a STATE's reading is taken at the cycle's start,
    its ``torque_mask`` after the cycle's commands (an ENERGISE's own STATE reads the arm still limp), so a reading
    belongs to the previous STATE's mask, as the board's detector judges it."""
    out, before = [], 0
    for mask in masks:
        out.append(mask & before)
        before = mask
    return out


def residuals(states, mdl=model.COMPILED):
    """Per STATE (tags, fields): (tags, fields, the residual of each joint 1–5 the detector judged or None, the step)
    with the reference of the board's detector, one step per STATE."""
    det = model.Detector(mdl)
    out = []
    for (tags, f), torqued in zip(states, torqued_through([f["torque_mask"] for _t, f in states])):
        step = det.step(f["pos"], f["vel"], f["load"], f["status"], torqued, f["missed_mask"])
        out.append((tags, f, [step.residual[j] if step.judged >> j & 1 else None for j in range(model.N)], step))
    return out


def stats(values):
    """{"n", "sigma" (the sample standard deviation), "max_abs"} of residuals."""
    n = len(values)
    if n == 0:
        return {"n": 0, "sigma": 0.0, "max_abs": 0.0}
    mean = sum(values) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1)) if n > 1 else 0.0
    return {"n": n, "sigma": round(sd, 3), "max_abs": round(max(abs(v) for v in values), 3)}


def sigma_table(rows):
    """{joint: {"rest": stats, "moving": stats}} over the judged residuals (rest: |vel| within the gate)."""
    table = {}
    for j in range(model.N):
        for name, moving in (("rest", False), ("moving", True)):
            values = [r[j] for _tags, f, r, _s in rows
                      if r[j] is not None and (abs(f["vel"][j]) > model.GATE_STEPS) == moving]
            table.setdefault(str(j + 1), {})[name] = stats(values)
    return table


def protection(states, since=0):
    """(STATE index, joint 1–5, its protection bits) of the first STATE from ``since`` in which a servo of joints 1–5
    reports one of ``PROTECTION_BITS``, or None."""
    for k in range(since, len(states)):
        status = states[k][1]["status"]
        for j in range(model.N):
            if status[j] & PROTECTION_BITS:
                return k, j + 1, status[j] & PROTECTION_BITS
    return None


def state_rows(states):
    return [[f["board_us"], tags[0], tags[1], tags[2], f["missed_mask"], f["torque_mask"], f["latch_mask"],
             f["flags"], *f["pos"], *f["vel"], *f["load"], *f["status"]] for tags, f in states]


def health_rows(healths):
    return [[h["board_us"], *[s["current_raw"] for s in h["servos"]], *[s["temp_c"] for s in h["servos"]],
             *[s["voltage_dv"] for s in h["servos"]]] for h in healths]


# ── the runs ────────────────────────────────────────────────────────────────
def run_maps(board, poses, speeds=SPEEDS_RAD_S, hold_s=HOLD_S, say=print):
    """The maps run: it refuses to start (``StartRefused``, nothing energised) unless the glide from where the arm
    stands to the first pose is a map glide; a servo protection bit stops it at once (torque off, a failure), and
    Ctrl+C or an error ends it with what was recorded so far, marked partial."""
    start = tuple(convert.tick_to_rad(t, s) for t, s in zip(board.state()["pos"], spec.JOINT_SIGNS))
    if not glide_ok(start, poses[0], driver_ast.load_geometry(), self_collision_model()):
        raise StartRefused(START_REFUSAL)
    if board.command("ENERGISE") != "ok":
        raise RuntimeError("ENERGISE was refused")
    checked, found = [0], []

    def tripped():
        if not found:
            hit = protection(board.states, checked[0])
            checked[0] = len(board.states)
            if hit is not None:
                found.append(hit)
        return bool(found)

    failures, partial = [], None
    try:
        for s, speed in enumerate(speeds):
            for i, q in enumerate(poses):
                say(f"speed {speed} rad/s: pose {i + 1}/{len(poses)}")
                board.glide(q, speed, (i, s, PHASES["glide"]), until=tripped)
                board.tags = (i, s, PHASES["hold"])
                board.run(hold_s, until=tripped)
                if found:
                    break
            if found:
                break
    except (KeyboardInterrupt, Exception) as exc:  # noqa: BLE001 - a partial record of whatever ended the run
        traceback.print_exc()
        partial = f"{type(exc).__name__}: {exc}"
        failures.append(f"partial: the run ended early ({partial})")
    stopped = found[0] if found else None
    if stopped is not None:
        index, joint, bits = stopped
        say(f"PROTECTION: servo {joint} reports status {bits:#04x} — the arm is torqued off now")
        torque_off(board)
        tags = board.states[index][0]
        failures.append(f"joint {joint}: status {bits:#04x} (the servo's protection) at pose {tags[0] + 1}, "
                        f"{speeds[tags[1]]} rad/s: the run stopped and the arm was torqued off")
    rows = residuals(board.states)
    trips = [e for e in board.events if e["code"] == model_code("collision")]
    summary = {"poses": len(poses), "speeds_rad_s": list(speeds), "states": len(board.states),
               "healths": len(board.healths), "residual_of_the_board_model": sigma_table(rows),
               "collision_events": len(trips), "protection": None, "partial": partial, "failures": failures}
    if stopped is not None:
        summary["protection"] = {"joint": stopped[1], "bits": stopped[2], "state": stopped[0]}
    if trips:
        failures.append(f"{len(trips)} collision event(s) in a run where the stop is not armed")
    return summary


def model_code(name):
    return next(c.value for c in hat_link.codes.CODES if c.name == name)


def trip_latency_ms(states, trip_mask):
    """From the first cycle of the run of candidates that tripped (the reference's, per joint of ``trip_mask``) to
    the trip's STATE: the debounce included. None when the trip came from the overload bit alone."""
    rows = residuals(states)
    trip_row = next((k for k, (_t, f, _r, _s) in enumerate(rows) if f["latch_mask"] & COLLISION_LATCH), None)
    if trip_row is None:
        return None
    best = None
    for j in range(model.N):
        if not trip_mask >> j & 1:
            continue
        k = trip_row - 1
        while k >= 0 and rows[k][3].candidate >> j & 1:
            k -= 1
        if k + 1 < trip_row:
            start = rows[k + 1][1]["board_us"]
            latency = (rows[trip_row][1]["board_us"] - start) / 1000.0
            best = latency if best is None else min(best, latency)
    return best


def run_contact(board, points=CONTACT_POINTS, repeats=CONTACT_REPEATS, ask=keyboard.ask, say=print):
    if board.command("ENERGISE") != "ok":
        raise RuntimeError("ENERGISE was refused")
    board.glide(HOME, SPEEDS_RAD_S[0], (0, 0, PHASES["glide"]))
    if board.command("CONFIG", {"key": 1, "reserved": 0, "value": SETPOINT_SCOPE}) != "ok":
        raise RuntimeError("CONFIG collision_scope_add setpoint was refused")
    trials = []
    for p, point in enumerate(points):
        for rep in range(repeats):
            held = list(board.state()["goal"])
            board.heartbeat()
            result = board.command("MODE", {"mode": 2, "reserved": 0})
            if result != "ok":
                raise RuntimeError(f"MODE SETPOINT was refused: {result}")
            board.tags = (p, rep, PHASES["contact"])
            board.run(spec.COLLISION_SETTLE_WINDOW_S + 0.1, setpoint=held)
            say(f"Press the spring gauge on {point} slowly, at right angles, until the arm stops "
                f"({rep + 1}/{repeats}).")
            first = len(board.states)
            waited, event = 0.0, None
            while waited < CONTACT_WAIT_S and event is None:
                board.run(0.1, setpoint=held)
                waited += 0.1
                event = next((e for e in board.events if e["code"] == model_code("collision")
                              and e["board_us"] >= board.states[first][1]["board_us"]), None)
            if event is None:
                trials.append({"point": point, "repeat": rep + 1, "tripped": False})
                say("No trip within a minute: this trial is recorded as no trip.")
                board.command("MODE", {"mode": 0, "reserved": 0})
                continue
            latency = trip_latency_ms(board.states[first:], event["joint_mask"])
            force = peak_force(board, ask)
            words, overload = model.event_residuals(event["data"])
            trials.append({"point": point, "repeat": rep + 1, "tripped": True, "force_n": force,
                           "latency_ms": latency, "joint_mask": event["joint_mask"], "overload_mask": overload,
                           "residuals": list(words)})
            board.heartbeat()
            if board.command("CLEAR_LATCH", {"mask": COLLISION_LATCH}) != "ok":
                raise RuntimeError("CLEAR_LATCH was refused")
            if board.command("ENERGISE") != "ok":
                raise RuntimeError("ENERGISE was refused")
    return judge_contact(trials), trials


def peak_force(board, ask):
    """The gauge's reading, asked again until it is a number. The arm holds meanwhile and this program is silent
    (``hat_arm.HatArm.asks``): the question says when the board lets go, and an answer after that ends the run."""
    while True:
        said = ask(hat_arm.UNDER_POWER + "Peak force read on the gauge, in newtons: ")
        if board.clock() - (board.next_hb - HEARTBEAT_S) >= hat_arm.HOLD_S:
            raise RuntimeError("the answer took longer than the board holds the arm without a word: it is limp")
        try:
            return float(said.replace(",", "."))
        except ValueError:
            pass


def judge_contact(trials):
    failures = []
    for t in trials:
        where = f"{t['point']} #{t['repeat']}"
        if not t["tripped"]:
            failures.append(f"{where}: no trip")
            continue
        if t["point"] == CONTACT_POINTS[0] and t["force_n"] > BAR_FORCE_N:
            failures.append(f"{where}: {t['force_n']} N > {BAR_FORCE_N} N")
        if t["latency_ms"] is not None and t["latency_ms"] > DEBOUNCE_MS + BAR_LATENCY_AFTER_DEBOUNCE_MS:
            failures.append(f"{where}: latency {t['latency_ms']:.0f} ms > {DEBOUNCE_MS} + "
                            f"{BAR_LATENCY_AFTER_DEBOUNCE_MS} ms")
    return {"trials": trials, "failures": failures}


def run_soak(engine, wait, minutes, say=print, program=False):
    """Free teleop for ``minutes`` through ``engine`` (the arm link's client); ``wait(seconds)`` lets the world run
    (on the bench: heartbeats at 20 Hz and real time). Every collision event is a false trip: counted, its joints
    and residuals kept, teleop activated again. Returns the summary and the follower samples."""
    events, samples = [], []
    engine.on_event = lambda e: events.append(e) if e.code == "collision" else None
    engine.on_follower = samples.append
    if program and not engine.config_tighten("collision_scope_add", "program").ok:
        raise RuntimeError("CONFIG collision_scope_add program was refused")
    if not engine.energise().ok:
        raise RuntimeError("ENERGISE was refused")
    trips = []

    def activate():
        prep = engine.teleop_prepare()
        if not prep.result.ok:
            raise RuntimeError(f"teleop_prepare: {prep.result.code}")
        state = samples[-1] if samples else None
        start = list(state.q_rad) if state is not None else list(prep.leader_action_q)
        target = list(prep.leader_action_q)
        points = [(k / 10, [a + (b - a) * k / 10 for a, b in zip(start, target)]) for k in range(1, 11)]
        if not engine.traj(list(spec.JOINT_NAMES), points, purpose="sync_glide").ok:
            raise RuntimeError("the sync glide was refused")
        wait(1.3)
        if not engine.teleop_prepare().result.ok or not engine.teleop_on().ok:
            raise RuntimeError("teleop could not be switched on")

    say("Teleoperate freely with the leader; touch nothing with the arm. Ctrl+C ends the soak early (its record is "
        "partial).")
    activate()
    end = minutes * 60.0
    elapsed, partial = 0.0, None
    try:
        while elapsed < end:
            wait(1.0)
            elapsed += 1.0
            while events:
                e = events.pop(0)
                words, overload = model.event_residuals(e.data)
                trips.append({"at_s": round(elapsed, 1), "joint_mask": e.joint_mask, "overload_mask": overload,
                              "residuals": list(words)})
                say(f"FALSE TRIP at {elapsed:.0f} s: {e.sentence_de}")
                engine.clear_latch({"collision"})
                activate()
    except (KeyboardInterrupt, Exception) as exc:  # noqa: BLE001 - a partial record of whatever ended the soak
        traceback.print_exc()
        partial = f"{type(exc).__name__}: {exc}"
    failures = [f"{len(trips)} false trip(s)"] if trips else []
    if partial is not None:
        failures.append(f"partial: the soak ended after {elapsed:.0f} of {end:.0f} s ({partial})")
    summary = {"minutes": minutes, "soaked_s": elapsed, "false_trips": len(trips), "trips": trips,
               "samples": len(samples), "partial": partial, "failures": failures}
    return summary, samples


def sample_rows(samples):
    """The soak's follower samples (joint frame, radians, load fractions) as the board's STATE columns."""
    rows = []
    for s in samples:
        signs = spec.JOINT_SIGNS
        rows.append([s.board_us, 0, 0, PHASES["teleop"], s.missed_mask, s.torque_mask, s.latch_mask, s.flags,
                     *[convert.rad_to_tick(q, g) for q, g in zip(s.q_rad, signs)],
                     *[round(v / spec.RAD_PER_TICK * g) for v, g in zip(s.dq_rad_s, signs)],
                     *[round(v * 1000.0 * g) for v, g in zip(s.load_frac, signs)], *s.status_bits])
    return rows


def torque_off(board):
    """TORQUE_OFF of all six at the end of a run, tried twice; a failure says so in capitals (the arm may stay
    energised: switch off its 12 V supply)."""
    for _attempt in range(TORQUE_OFF_ATTEMPTS):
        try:
            board.heartbeat()
            if board.command("TORQUE_OFF", {"mask": 0x3F, "reserved": 0}) == "ok":
                return True
        except (OSError, RuntimeError):
            pass
    print(TORQUE_OFF_FAILED, file=sys.stderr, flush=True)
    return False


# ── the arm link in this process (the soak) ─────────────────────────────────
def armlink_in_process(follower_port, leader_port):  # pragma: no cover - real ports only (the soak's bench run)
    """The arm link's own core on explicit ports (``--bench``: the bench firmware), its threads running as the
    station's process runs them (``__main__.run``), and the engine's client on the other end of an in-process
    pipe. Returns the client."""
    import threading  # noqa: PLC0415

    from edubotics_armlink import __main__ as armlink_main  # noqa: PLC0415
    from edubotics_armlink import client, clock, discovery, ipc, link  # noqa: PLC0415

    armlink_end, engine_end = ipc.in_process_pair(blocking=True)
    core = link.ArmLink(armlink_end, clock=clock.SYSTEM)
    found = discovery.discover(ports=armlink_main._explicit_ports(follower_port), clock=clock.SYSTEM, bench=True,
                               client_factory=core.board_client_factory)
    if found.follower_code != "ok":
        raise RuntimeError(f"the follower's board: {found.follower_code}")
    leader = discovery.discover(ports=armlink_main._explicit_ports(leader_port), clock=clock.SYSTEM, bench=True,
                                client_factory=core.board_client_factory).leader
    if leader is None:
        raise RuntimeError("no leader on the leader port")
    core.attach_follower(found.follower.device, found.follower.client, "ok")
    core.attach_leader(leader)
    threading.Thread(target=armlink_main.run, args=(core, clock.SYSTEM), name="armlink", daemon=True).start()
    engine = client.ArmLinkClient(engine_end)
    if not engine.connect().ok:
        raise RuntimeError("the arm link refused the engine")
    return engine


def _heartbeating(engine):
    def wait(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            engine.heartbeat()
            time.sleep(0.05)
    return wait


# ── the record ──────────────────────────────────────────────────────────────
def write(args, started_at, ack, run, summary, proposed_bar, tables, parameters):
    rig = hat_link.rig_from(args, ack)
    rig["camera_mounted"] = args.camera_mounted
    folder = hat_link.write_record(
        args.gate, __file__, started_at=started_at, rig=rig, firmware=hat_link.firmware_of(ack, args.image_sha256),
        parameters={"run": run, "fit_record": spec.COLLISION_FIT_RECORD, **parameters},
        summary=summary, proposed_bar=proposed_bar, verdict="pass" if not summary["failures"] else "fail",
        raw_tables=tables, notes=args.notes, records_dir=args.records_dir, phase="phase3")
    return folder


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run", choices=("maps", "contact", "soak"))
    ap.add_argument("--bench", action="store_true", help="required: this moves the arm")
    ap.add_argument("--port", required=True, help="the HAT's ESP32 port (Windows: COMn)")
    ap.add_argument("--leader-port", help="the leader's adapter (soak)")
    ap.add_argument("--poses", type=int, default=200)
    ap.add_argument("--minutes", type=float, default=30.0)
    ap.add_argument("--program-scope", action="store_true", help="soak with PROGRAM added to the scope (X11)")
    ap.add_argument("--gate", choices=("B6", "X11"), default="B6")
    ap.add_argument("--camera-mounted", default="none", help="none, or wrist:<model> (O5)")
    hat_link.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    bench_bus.require_bench(args)
    if args.run == "soak" and not args.leader_port:
        ap.error("the soak needs --leader-port")
    started_at = hat_link.utc_now()
    if args.run == "soak":
        engine = armlink_in_process(args.port, args.leader_port)
        try:
            info = engine.firmware_info()
            if info.variant != 2:
                raise SystemExit("B6 needs the bench firmware (the kernel with the collision stop)")
            ack = {"variant": info.variant, "build_number": info.build_number, "mac": info.mac}
            summary, samples = run_soak(engine, _heartbeating(engine), args.minutes, program=args.program_scope)
        finally:
            if not engine.torque_off().ok:
                print(TORQUE_OFF_FAILED, file=sys.stderr, flush=True)
            engine.shutdown()
        folder = write(args, started_at, ack, "soak", summary, {"false_trips": 0, "minutes": 30},
                       {"soak_states": (STATE_COLUMNS, sample_rows(samples))},
                       {"minutes": args.minutes, "program_scope": args.program_scope})
        print(f"record: {folder}")
        return 0 if not summary["failures"] else 1
    ser = hat_link.open_port(args.port)
    try:
        link = hat_link.HatLink(ser)
        if link.probe() is None:
            raise SystemExit("no PROBE_ACK: is the bench firmware flashed and SW1 in the ESP32 position?")
        board = Board(link)
        ack = board.hello()
        print(hat_link.describe_hello(ack))
        if ack["variant"] != 2:
            raise SystemExit("B6 needs the bench firmware (the kernel with the collision stop)")
        try:
            if args.run == "maps":
                try:
                    summary = run_maps(board, map_poses(args.poses))
                except StartRefused as exc:
                    raise SystemExit(str(exc)) from None
                tables = {"states": (STATE_COLUMNS, state_rows(board.states)),
                          "health": (HEALTH_COLUMNS, health_rows(board.healths))}
                bar = {"collision_events": 0}
            else:
                summary, _trials = run_contact(board)
                tables = {"states": (STATE_COLUMNS, state_rows(board.states))}
                bar = {"claw_force_n_at_most": BAR_FORCE_N,
                       "latency_ms_at_most": DEBOUNCE_MS + BAR_LATENCY_AFTER_DEBOUNCE_MS}
        finally:
            torque_off(board)
        folder = write(args, started_at, ack, args.run, summary, bar, tables, {"poses": args.poses})
    finally:
        ser.close()
    print(f"record: {folder}")
    return 0 if not summary["failures"] else 1


if __name__ == "__main__":
    sys.exit(main())
