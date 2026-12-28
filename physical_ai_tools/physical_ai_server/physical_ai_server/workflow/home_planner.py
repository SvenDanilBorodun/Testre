#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Route the arm to the Grundstellung without pressing it into the table.

WHAT THIS FIXES. ``motion.home`` used to hand one straight joint-space line
straight to ``safe_move``. With no Sperrzone drawn — the normal case —
``safe_move`` is a pass-through, so nothing judged that line at all. Measured on
the collision meshes: from start poses the arm can physically be in, it drives a
link **up to 167.9 mm below the table** in roughly 1 in 100 cases (0.3 %–1.9 %
across seven samples). The failing family is sharp and repeatable — elbow
essentially straight (``j3 ∈ [−0.32, −0.01]``) with the shoulder rotated back
(``j2 ∈ [+0.76, +3.13]``), i.e. the arm doubled over backwards with the gripper
already near the table; swinging ``j2`` forward then drags the whole tool
through the table plane. That is also what a LIMP arm collapses into.

THE LADDER, and why it is this shape rather than a smarter one:

* **L0 direct.** Measured to answer 588/600 (98 %). Every leg-splitting
  heuristic tried was WORSE than direct — elbow-first 4/120 presses against
  direct's 0/120, wrist-neutral-first 23/120. So the design is "check the
  straight line, and only search when the check fails", never "reorder the
  joints by default". (The bench tool's elbow-first ``DRIVE_ORDER`` is right for
  its one-joint-at-a-time drive and wrong for a simultaneous glide.)
* **L1/L2 monotone escape.** No FIXED via rescues the failures — the best of
  five families managed 7/34, and a brute-force via over the whole ``(j2, j3,
  j5)`` lattice keeping the other joints reached only 18/34. The via has to be
  SEARCHED. A bounded greedy ascent on the model's floor clearance does it.
* **L3 refuse, naming the real reason.** A refusal here is a dead end for a
  student, so it must name the remedy that actually works — hand-guiding the arm
  up, which needs no calibration and exists on every rig.

MONOTONE ADMISSIBILITY on the FIRST leg is the load-bearing idea, and the two
legs are deliberately held to DIFFERENT bounds:

* the **lift leg** may sit as low as the arm ALREADY is
  (``min(start clearance, allowance)``) — the arm is standing there right now,
  and a guard must not forbid climbing out of a hole it did not dig;
* every **later leg** must clear the allowance outright.

Requiring the absolute allowance on leg 1 too rejects EVERY candidate whenever
the start is already below it — which is exactly this rung's population. That
was implemented first and measured: the rung fired ZERO times. The consequence,
stated plainly: this planner can never make the arm's situation worse than where
it already stands, but on a start that is already too low it also cannot make it
instantly good. It gets it out, then home.

Measured end to end over 600 attainable starts, every planned route then
verified on the meshes: rungs L0 588 / L1 4 / REFUSE 8; **0 routes press the
table** (baseline 8); planning cost 4.5 ms. Re-checked at the REAL 30 Hz
``build_segment`` waypoint density (90 waypoints, velocity floor and all):
487 accepted routes, 0 press, worst +5.33 mm.

Rule §2 note: this is a Roboter-Studio *workflow-level* guard, the same class as
``WORKSPACE_FLOOR_MARGIN_M`` and ``path_guard``'s Sperrzone reroute. It runs only
on the workflow runtime, never reshapes a recorded or replayed action, and is
inert on every arm without a box table (see ``arm_geometry.resolve_geometry``).
"""

from __future__ import annotations

import logging
import os
from typing import Optional

import numpy as np

from physical_ai_server.workflow.handlers.motion import WorkflowError as _WorkflowError


class FloorRefusal(_WorkflowError):
    """The planners' FLOOR refusal („… durch die Tischebene …"), and only it.

    A subclass, so every existing ``except WorkflowError`` is unchanged. It
    exists for ``motion._pose_route`` (a Position's joint-space ladder), which
    tries the next rung ONLY when a rung is refused by the floor: a Sperrzone
    refusal or a limit must reach the student verbatim, never be turned into
    the floor sentence by a broader ``except`` (spec D1, r4-M2)."""


class TowerRefusal(_WorkflowError):
    """The camera tower's refusal of the manual home glide (spec 40 S6.2, WP-12):
    every rung the floor and the Sperrzonen allowed was refused by the tower
    guard, which ``plan_home_route`` / ``plan_floor_checked_home_route`` take as a
    rung condition when given one (``tower=``). ``reason`` is the guard's:
    ``'too_close'`` (:data:`TOWER_HOME_REFUSED_DE`), ``'unjudgeable'`` or
    ``'droop'`` (the guard's own sentence)."""

    def __init__(self, text, reason):
        super().__init__(text)
        self.reason = reason


# The glide's own sentence (52 §5.3 (b): the home-glide prompt's hint says the same).
TOWER_HOME_REFUSED_DE = ('Von hier würde die Fahrt in die Grundstellung dem Kameraturm zu nahe kommen. Bring '
                         'den Arm erst mit „Steuern" nach vorne – dann geht die Grundstellung.')


def tower_home_refusal(verdict, guard, stands, n) -> TowerRefusal:
    """Why the way home is not taken, by hand and as a block: it has no target that somebody could choose otherwise."""
    from physical_ai_server.workflow.handlers import motion as _m
    reason = getattr(verdict, 'reason', 'unjudgeable')
    if reason == 'too_close' and not _m.arm_stands_too_near(verdict, guard, stands, n):
        return TowerRefusal(TOWER_HOME_REFUSED_DE, reason)
    return TowerRefusal(str(_m.tower_refusal(verdict, guard, stands, n)), reason)


class _TowerRung:
    """The tower guard as a rung condition: ``ok(legs)`` judges every leg of a
    rung, and the first refusal it meets is what the planner says when no rung
    is left. Without a guard every rung passes."""

    def __init__(self, guard, n):
        self.guard = guard
        self.n = n
        self.verdict = None
        self.stands = None

    def ok(self, legs) -> bool:
        if self.guard is None:
            return True
        from physical_ai_server.workflow.handlers import motion as _m
        self.stands = legs[0][0]                 # every rung begins where the arm stands
        for leg in legs:
            verdict = _m.tower_leg_verdict(self.guard, leg[0], leg[1], self.n)
            if verdict is not None:
                if self.verdict is None:
                    self.verdict = verdict
                return False
        return True

    def stuck(self, q_start) -> bool:
        """True when the guard refuses the start itself (a leg of no length:
        its one coarse sample, the start, is below the allowance). Every rung
        then starts with that sample at the same claw value (the claw is
        carried), so none can pass and the search is skipped."""
        return self.guard is not None and not self.ok([(list(q_start), list(q_start))])

    def refusal(self) -> TowerRefusal:
        return tower_home_refusal(self.verdict, self.guard, self.stands, self.n)


_logger = logging.getLogger(__name__)


def _env_float(name: str, default: float, minimum: float = 0.0) -> float:
    """Read a metre-valued knob, degrading loudly to ``default``.

    Empty/whitespace counts as UNSET, silently: compose forwards optional knobs
    as ``${VAR:-}`` so every un-tuned rig delivers ``''`` — the
    ``EDUBOTICS_GRASP_HELD_MAX_RAD`` scar. A malformed or negative value is
    operator error and warns once in German.
    """
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        _logger.warning(
            '[WARNUNG] %s=%r ist keine Zahl — der Standardwert %s wird '
            'verwendet.', name, raw, default)
        return default
    if not np.isfinite(value) or value < minimum:
        _logger.warning(
            '[WARNUNG] %s=%r muss >= %s sein (0 schaltet die Prüfung ab) — der '
            'Standardwert %s wird verwendet.', name, raw, minimum, default)
        return default
    return value


# How far BELOW the calibrated table the MODEL may read before a route is
# rejected. NOT ``WORKSPACE_FLOOR_MARGIN_M`` (0.01) and must not be conflated
# with it: that one is a margin on a CARTESIAN fingertip target, this one is an
# allowance for the box model's own conservatism on WHOLE-LINK geometry.
#
# Derived, not guessed. The box model is sound but conservative by a median
# 0.0 mm / mean 10.1 mm / p95 45.9 mm. Measured over 800 attainable starts:
#   threshold   flagged        real mesh presses caught
#   0 mm        51 (6.4 %)     12/12
#   20 mm       16 (2.0 %)     12/12     <- the knee
#   50 mm       11 (1.4 %)     11/12     <- starts MISSING real presses
# 20 mm catches every real press with four false positives in eight hundred.
#
# ``EDUBOTICS_HOME_FLOOR_TOL_M=0`` DISABLES the floor rung entirely — the
# one-variable rollback. (0 is the disable value because the check becomes
# "never below the table at all", which no real route satisfies... so it is
# special-cased explicitly below rather than left to arithmetic.)
FLOOR_TOL_M = _env_float('EDUBOTICS_HOME_FLOOR_TOL_M', 0.020)

# Self-collision is WARN-ONLY, never gates a rung, and ships DISABLED (0.0).
#
# WHY THE DEFAULT IS 0. ``swept_self_clearance`` is a separating-axis LOWER
# BOUND, not a distance: a non-positive result means "could not certify
# separation", NOT "the parts touch". Shipping 0.010 compared a real threshold
# against a pessimistic quantity, and the pessimism is larger than the whole
# range the quantity occupies on this motion:
#
#   * at HOME the bound reads 12.30 mm against a MEASURED 31.4 mm mesh gap
#     (CLAUDE.md's own figure) — 19.1 mm of pessimism at the one pose where
#     both numbers exist;
#   * 12.30 mm is also the bound's MAXIMUM over 351 home glides from
#     solver-reachable start poses (the HOME endpoint dominates every swept
#     minimum), so the pessimism EXCEEDS the entire positive range;
#   * consequently no positive threshold separates model error from real
#     proximity. Measured fire rates over those 351 glides:
#         10 mm 40.5 %   5 mm 28.8 %   2 mm 25.1 %   0 mm 23.9 %
#     against 0/200 real mesh self-collisions on home glides, and a directed
#     21,175-config search in which every one of the 7,410 candidates whose
#     bound reached 0 still had a real gap (tightest +0.062 mm).
#
# So the shipped 10 mm fired on two of every five „Grundstellung" presses and
# had never once corresponded to contact — the same warning-fatigue defect
# ``_APPROACH_WARN_FRAC`` was derived to fix (685/685 → 66/685). It also cost
# 96 % of the planner: 375.5 ms → 14.6 ms mean per home block with it off.
#
# The knob and the code path are KEPT so a properly calibrated self-collision
# model can switch it on with one variable; re-deriving the threshold against
# real mesh distances is the prerequisite, not picking a smaller number.
# Promoting it to a REFUSAL remains a Rule §2 change needing sign-off.
SELFCOLL_WARN_M = _env_float('EDUBOTICS_HOME_SELFCOLL_WARN_M', 0.0)

# Via-search shape. Plain constants, NOT env vars: a knob nobody will turn
# should not become a name that needs a compose forward (the
# ``WAIT_UNTIL_MAX_SECONDS`` precedent). Tests monkeypatch them.
#
# The lattice varies the three joints that move the arm IN ITS OWN PLANE
# (shoulder, elbow, wrist pitch) and KEEPS the student's base yaw and both
# rolls. Measured basis: a brute-force via over exactly this family rescues
# ~53 % of the failing starts, while no FIXED via family managed better than
# 7/34 — the via has to be searched, but it does not have to be searched in six
# dimensions.
_VIA_LATTICE_J2 = 13
_VIA_LATTICE_J3 = 13
_VIA_LATTICE_J5 = 7
# How many lattice points get the (expensive) two swept leg checks.
#
# Measured trade, 600 attainable starts: uncapped rescues 6 of the 12 failing
# starts but costs 6.4 s mean / 11.2 s max — unacceptable latency for a block a
# student pressed. Capped at 24 it rescues 4 and costs 207 ms mean / 284 ms max.
# The safety outcome is IDENTICAL either way (0 table presses on every planned
# route, worst +0.98 mm); the only difference is whether the other 2 starts get
# a route or a refusal-with-a-remedy. 25x the latency for two rescues out of 600
# is the wrong trade for a student-facing block.
_VIA_TEST_BUDGET = 24
# Duration for a via leg. Shorter than a full home move because it is a small,
# deliberate lift; ``build_segment``'s velocity floor extends it whenever the
# joint delta needs it, so this can never make a move too fast.
_ESCAPE_DURATION_S = 1.5

_FLOOR_REFUSAL_DE = (
    'Der Arm steht so, dass der Weg in die Grundstellung durch die Tischebene '
    'führen würde. Bitte den Arm mit der Handführung ein Stück anheben und es '
    'dann erneut versuchen.'
)


def _floor_fn(ctx):
    """``(x, y) -> table height``, from the run's table when it has one.

    Falls back to ``0.0`` rather than to "unknown", and that is deliberate: on
    this arm z = 0 is not a guess, it is where ``base_link`` is bolted (its mesh
    spans z ∈ [0.0000, 0.0625] m). So the floor guard works on an UNCALIBRATED
    rig too — unlike the Cartesian floor, which has nothing to compare against
    until the run has a table height.
    """
    from physical_ai_server.workflow.handlers import motion as _m

    def _at(x: float, y: float) -> float:
        value = _m._floor_z_at(ctx, x, y)
        return 0.0 if value is None else float(value)

    return _at


def _floor_ok(geom, q_from, q_to, floor_fn, allowance: float) -> bool:
    """True when the straight line ``q_from → q_to`` clears the floor allowance.
    Geometry the model cannot judge (``None``) is NOT-OK: an unknown is never
    silently an approval on a safety check."""
    clearance = geom.swept_floor_clearance(q_from, q_to, floor_fn)
    return clearance is not None and clearance >= allowance


def _zone_ok(ctx, q_from, q_to) -> bool:
    """True when the straight line sweeps no Sperrzone (or there are none)."""
    from physical_ai_server.workflow import path_guard as _pg
    zones = getattr(ctx, 'zones', None)
    if not zones:
        return True
    return not _pg.segment_blocked(ctx.ik, q_from, q_to, zones)


def _leg_ok(geom, ctx, q_from, q_to, floor_fn, allowance: float) -> bool:
    """True when the straight line ``q_from → q_to`` clears the floor allowance
    AND no Sperrzone.

    Kept as one predicate for the VIA SEARCH, which needs "is this leg usable"
    and does not care why. ``plan_home_route`` asks the two halves separately —
    see the L0/L0b split there for why conflating them was a defect."""
    return (_floor_ok(geom, q_from, q_to, floor_fn, allowance)
            and _zone_ok(ctx, q_from, q_to))


def _via_candidates(ctx, q_start, home_arm, geom, floor_fn,
                    allowance: float) -> list:
    """Lattice via-points that CLEAR the floor on their own, ordered by how
    likely they are to work.

    Varies (j2, j3, j5) — the joints that move the arm in its own plane — and
    keeps the student's j1/j4/j6.

    ORDERING is a hybrid, and deliberately so. Half the budget goes to vias
    NEAREST HOME (a short, safe second leg) and half to the HIGHEST vias (a big
    lift is what the doubled-over family actually needs). Measured: neither
    ordering alone beats the other, and neither reaches the uncapped rescue
    count — which is why the budget, not the ordering, is the documented trade.
    """
    n = ctx.ik.num_joints()
    limits = ctx.ik.joint_limits
    base = [float(v) for v in list(q_start)[:n]]
    grid = []
    for j2 in np.linspace(limits[1][0], limits[1][1], _VIA_LATTICE_J2):
        for j3 in np.linspace(limits[2][0], limits[2][1], _VIA_LATTICE_J3):
            for j5 in np.linspace(limits[4][0], limits[4][1], _VIA_LATTICE_J5):
                via = list(base)
                via[1], via[2], via[4] = float(j2), float(j3), float(j5)
                clearance = geom.floor_clearance(via, floor_fn)
                if clearance is None or clearance < allowance:
                    continue
                span = max(abs(via[i] - home_arm[i]) for i in range(n))
                grid.append((span, clearance, via))
    half = _VIA_TEST_BUDGET // 2
    nearest = sorted(grid, key=lambda t: t[0])[:half]
    highest = sorted(grid, key=lambda t: -t[1])[:_VIA_TEST_BUDGET - half]
    out: list = []
    seen: set = set()
    for _span, _clear, via in nearest + highest:
        key = tuple(round(v, 6) for v in via)
        if key in seen:
            continue
        seen.add(key)
        out.append(via)
    return out


def _warn_self_collision(ctx, geom, legs, log=None) -> None:
    """Emit ONE German [WARNUNG] if the route brings two non-adjacent links
    close. WARN-ONLY BY DESIGN — it never changes the route and never blocks a
    rung. Promoting it to a refusal is a Rule §2 change (see the module note).

    ``log`` is the caller's sink (None → ``ctx.log``); a Position's quiet route
    planning passes its own, so a „Grundstellung" sentence never describes a
    Position route."""
    if SELFCOLL_WARN_M <= 0.0:
        return
    if log is None:
        log = getattr(ctx, 'log', None)
    if not callable(log):
        return
    worst = None
    for q_from, q_to, _dur in legs:
        value = geom.swept_self_clearance(q_from, q_to)
        if value is None:
            continue
        if worst is None or value < worst:
            worst = value
    if worst is not None and worst < SELFCOLL_WARN_M:
        log('[WARNUNG] Auf dem Weg in die Grundstellung kommen sich zwei Teile '
            f'des Arms sehr nahe (etwa {worst * 1000:.0f} mm). Die Fahrt wird '
            'trotzdem ausgeführt — bitte den Arm dabei beobachten.')


def plan_home_route(ctx, q_start, q_home_full, duration_s: float, log=None, tower=None) -> list:
    """Legs ``[(q_from, q_to, duration), …]`` that reach the Grundstellung
    without driving a link through the table, or raise ``WorkflowError``
    (:class:`FloorRefusal` for the floor refusal).

    ``log`` is where the route's notes go; ``None`` (every existing caller) is
    ``ctx.log``. ``motion._pose_route`` plans a Position's rungs QUIETLY with a
    collecting sink — the notes describe the Grundstellung, and a reversed rung
    would describe the reversed direction — and says its own one line instead.

    Backward-safe: an arm with no box table (every OMX profile, every
    profile-less ctx, every test double) gets exactly ``[(q_start, q_home_full,
    duration_s)]`` — one leg, byte-identical to today. So does any rig with
    ``EDUBOTICS_HOME_FLOOR_TOL_M=0``.

    ``tower`` (the manual glide's tower guard, spec 40 WP-12) is a rung
    condition: a rung is taken only when the guard passes every leg of it too,
    and when it refused every rung the floor and the Sperrzonen allowed the
    planner raises :class:`TowerRefusal`. ``None``: no condition, today's ladder.
    """
    from physical_ai_server.workflow import arm_geometry as _ag
    from physical_ai_server.workflow.handlers import motion as _m

    direct = [(list(q_start), list(q_home_full), duration_s)]
    rung = _TowerRung(tower, _m._n(ctx))
    if rung.stuck(q_start):
        raise rung.refusal()
    geom = _ag.resolve_geometry(ctx)
    if geom is None or FLOOR_TOL_M <= 0.0:
        if not rung.ok(direct):
            raise rung.refusal()
        return direct

    floor_fn = _floor_fn(ctx)
    allowance = -FLOOR_TOL_M

    # L0 — direct. The 98 % case, and the one the measurements say to keep.
    floor_direct = _floor_ok(geom, q_start, q_home_full, floor_fn, allowance)
    zone_direct = _zone_ok(ctx, q_start, q_home_full)
    if floor_direct and zone_direct and rung.ok(direct):
        _warn_self_collision(ctx, geom, direct, log=log)
        return direct

    # L0b — the direct line is fine over the TABLE and blocked only by a
    # SPERRZONE. That is path_guard's job, not this module's, and handing it
    # over is what makes the Sperrzone reroute reachable from „Heimposition" at
    # all.
    #
    # ``_leg_ok`` returned a single bool for two different causes, and rung L3
    # then raised only ``_FLOOR_REFUSAL_DE`` — so a zone-blocked home refused
    # with „Der Arm steht so, dass der Weg in die Grundstellung durch die
    # Tischebene führen würde. Bitte den Arm mit der Handführung ein Stück
    # anheben…", about a table that was never in the way, and told the student
    # to hand-guide the arm, which cannot fix a keep-out box. And because
    # ``plan_home_route`` hands ``safe_move`` PRE-CERTIFIED legs, path_guard's
    # lift-and-travel / base-swing ladder was unreachable from home on every
    # profile with box geometry. Measured 2026-09-07 over path-only blocking
    # zones (zone on the line, neither endpoint statically inside): a
    # substantial per-arm population of zone-blocked homes that path_guard could
    # route and the old code refused, on every box-geometry arm; zero on
    # omx_full, which is unaffected either way (``resolve_geometry`` → None
    # short-circuits above), and none in the other direction. The absolute
    # counts depend on the zone-SAMPLING DISTRIBUTION (position, size, height);
    # re-derive them with your own distribution, stated, or cite only the
    # shape.
    #
    # The floor guard is NOT weakened: every leg path_guard returns is re-checked
    # against the SAME floor allowance, and a route that fails it falls through
    # to the existing via search exactly as before.
    if floor_direct and not zone_direct:
        from physical_ai_server.workflow import path_guard as _pg
        zones = getattr(ctx, 'zones', None)
        try:
            legs = _pg.plan_safe_route(ctx, q_start, q_home_full, zones,
                                       duration_s)
        except _m.WorkflowError as zone_refusal:
            # path_guard's own German message names the Sperrzone (and its
            # inflated size). Re-raise it rather than the floor message: the
            # table is provably not the obstacle here.
            raise zone_refusal
        if all(_floor_ok(geom, a, b, floor_fn, allowance) for a, b, _d in legs) and rung.ok(legs):
            _warn_self_collision(ctx, geom, legs, log=log)
            sink = log if log is not None else getattr(ctx, 'log', None)
            if callable(sink):
                sink('[WARNUNG] Sperrzone auf dem Weg in die Grundstellung — '
                    'der Arm fährt eine Ausweichroute.')
            return legs
        # The reroute would press the table: fall through to the via search,
        # which judges BOTH causes together.

    # L1 — lift over a searched via, then direct from there.
    n = ctx.ik.num_joints()
    gripper = (float(q_start[n]) if len(q_start) > n
               else float(q_home_full[n]))
    home_arm = [float(v) for v in list(q_home_full)[:n]]
    start_clearance = geom.floor_clearance(list(q_start)[:n], floor_fn)
    # MONOTONE admissibility for the FIRST leg: the arm may always move AWAY
    # from trouble, never deeper into it. Requiring the absolute allowance here
    # instead rejects every candidate whenever the start is ALREADY below it —
    # which is exactly this rung's population, and it was measured firing zero
    # times in that form.
    escape_allowance = allowance
    if start_clearance is not None:
        escape_allowance = min(start_clearance, allowance) - 1e-9
    for via_arm in _via_candidates(ctx, q_start, home_arm, geom, floor_fn,
                                   allowance):
        via = list(via_arm) + [gripper]
        if not _leg_ok(geom, ctx, q_start, via, floor_fn, escape_allowance):
            continue
        if not _leg_ok(geom, ctx, via, q_home_full, floor_fn, allowance):
            continue
        legs = [(list(q_start), via, _ESCAPE_DURATION_S),
                (via, list(q_home_full), duration_s)]
        if not rung.ok(legs):
            continue
        _warn_self_collision(ctx, geom, legs, log=log)
        sink = log if log is not None else getattr(ctx, 'log', None)
        if callable(sink):
            sink('[WARNUNG] Der direkte Weg in die Grundstellung würde durch die '
                 'Tischebene führen — der Arm wird zuerst angehoben.')
        return legs

    # L3 — refuse, naming the remedy that actually works. When the DIRECT line
    # was fine over the table and only a Sperrzone blocked it, the floor remedy
    # (hand-guide the arm up) is the wrong advice — say what is actually in the
    # way. path_guard owns that wording, including the inflated-size sentence.
    # A rung the floor and the zones allowed but the tower refused: the tower.
    if rung.verdict is not None:
        raise rung.refusal()
    if floor_direct and not zone_direct:
        from physical_ai_server.workflow import path_guard as _pg
        raise _m.WorkflowError(_pg._refusal_message(
            getattr(ctx, 'zones', None), _pg.ZONE_MARGIN_M, _pg.LINK_RADIUS_M))
    raise FloorRefusal(_FLOOR_REFUSAL_DE)


# ── Floor-checked home route: the manual glide AND the Blockly `home` block ──
#
# plan_home_route above is inert on every arm without a link-box table — both
# OMX profiles got one direct joint-space leg, judged by nothing. The manual
# glide (/workshop/jog mode 'home') starts from wherever a student LEFT the arm by
# hand, and a program's `home` starts from wherever the previous block left it
# (a grasp or a drop at the table) — both are exactly the starts where that line
# can press a link through the table. Owner-approved 2026-09-13 for both. Measured 2026-09-13 on the real OMX solver over uniformly sampled
# joint poses whose TCP rests 0–60 mm above the table: the direct line to HOME
# drives the TCP more than 1 mm below the table from 4,193 of 20,069 starts,
# worst 87.6 mm; a straight-up lift first rescues 2,733 of those.
#
# So the manual glide adds a POINT-MODEL floor rung on arms that have no box
# table but do expose ``link_points`` (the OMX solver, which already samples its
# link centrelines for the Sperrzone guard). Centreline points are NOT
# conservative the way the boxes are — the real link surface is ~a link radius
# further out — so there is NO allowance below the table here (the boxes get
# FLOOR_TOL_M because they over-cover). A route may never take a moving point
# deeper than the table, nor deeper than it already is (a tap pose starts with
# the finger samples at the table).
#
# The ladder mirrors plan_home_route: direct → a small joint-space lift via →
# German refusal naming the hand-guide remedy. Box-table arms and
# EDUBOTICS_HOME_FLOOR_TOL_M=0 (the rollback) go through plan_home_route
# unchanged. Rule §2 class: a Roboter-Studio workflow-level REFUSAL on one
# student-requested motion; it never reshapes a recorded or inference action.

_POINT_LINE_SAMPLES = 31
_POINT_LIFT_DURATION_S = 1.5
# Joint-space via search (joints 2/3/4 only; see the LIFT rung).
_POINT_VIA_MAX_STEP_RAD = 0.6
_POINT_VIA_STEPS_RAD = (-0.6, -0.4, -0.2, 0.0, 0.2, 0.4, 0.6)
_POINT_VIA_MIN_GAIN_M = 0.02
_POINT_VIA_TEST_BUDGET = 24


def _base_plane_floor(_x: float, _y: float) -> float:
    return 0.0


def _moving_point_start(ik, samples_per_link: int = 5) -> Optional[int]:
    """Index of the first link sample whose HEIGHT depends on the joints.

    The leading samples are the base column up to the shoulder, whose z no joint
    changes (joint1 only yaws them); judging them against the table would refuse
    every route, since the base is bolted to it. Derived from the solver itself
    so a different chain cannot silently shift the cut. ``samples_per_link`` is
    the sampling of the list the index is for (the solvers' default, 5, for the
    ladder; 1 for :func:`pose_floor_clearance`)."""
    try:
        n = int(ik.num_joints())
        a = ik.link_points([0.0] * n, samples_per_link=samples_per_link)
        b = ik.link_points([0.0] + [0.7 * (-1) ** i for i in range(n - 1)],
                           samples_per_link=samples_per_link)
    except Exception:  # noqa: BLE001 — unjudgeable geometry is handled by the caller
        return None
    if not a or not b:
        return None
    k = 0
    while k < min(len(a), len(b)) and abs(float(a[k][2]) - float(b[k][2])) < 1e-9:
        k += 1
    return k if k < min(len(a), len(b)) else None


def _point_clearance(ik, q_arm, floor_fn, start_idx) -> Optional[float]:
    try:
        pts = ik.link_points(list(q_arm))
    except Exception:  # noqa: BLE001
        return None
    if not pts or len(pts) <= start_idx:
        return None
    return min(float(p[2]) - float(floor_fn(float(p[0]), float(p[1])))
               for p in pts[start_idx:])


def _point_line_ok(ik, a_arm, b_arm, floor_fn, start_idx, allowance) -> bool:
    """True when every sample of the straight joint line keeps every moving
    point at or above ``allowance``. Unjudgeable geometry is NOT-OK."""
    a = np.asarray(a_arm, dtype=float)
    b = np.asarray(b_arm, dtype=float)
    for s in np.linspace(0.0, 1.0, _POINT_LINE_SAMPLES):
        c = _point_clearance(ik, (a + (b - a) * s).tolist(), floor_fn, start_idx)
        if c is None or c < allowance:
            return False
    return True


def _table_surface_fn(ctx):
    """``(x, y) -> the table SURFACE height under that point``, for judging
    where the arm's OWN parts are (``pose_floor_clearance``).

    The run's table height (``motion._floor_z_at``, the plane-aware refusal
    helper — never the ``GRASP_Z_FROM_PLANE`` knob) minus the solver's
    ``tool_tip_below_ee_m``: ``z_table`` is the END-EFFECTOR frame's height
    with the fingertips on the table (a real run carries the fixture
    contract's ``MAT_THICKNESS_M + FINGERTIP_BELOW_EE_M``, the simulator its
    solver's own fingertip offset), so this answers the mat's surface. With no
    table height, the base plane z = 0. On a Feetech arm, whose EE frame IS
    the fingertip (0), this is exactly :func:`_floor_fn`."""
    from physical_ai_server.workflow.handlers import motion as _m

    tip = float(getattr(getattr(ctx, 'ik', None), 'tool_tip_below_ee_m', 0.0) or 0.0)

    def _at(x: float, y: float) -> float:
        value = _m._floor_z_at(ctx, x, y)
        return 0.0 if value is None else float(value) - tip

    return _at


def pose_floor_clearance(ctx, q_full) -> Optional[float]:
    """How far the LOWEST judged point of the arm at the ONE pose ``q_full``
    (arm joints, then optionally the gripper value) sits above this rig's table
    surface (:func:`_table_surface_fn`); negative = below it. ``None`` when the
    pose cannot be judged — never an approval.

    The POINT model, on every arm (owner decision, fix round 2): the arm's
    joint points — ``ik.link_points`` at ONE sample per link, from
    :func:`_moving_point_start`; against the (planar) table a straight link's
    lowest point is one of its two ends, so samples between them add nothing —
    and its FINGERTIP. The solver's own last point is the CLOSED fingertip
    (``fk`` plus ``tool_tip_below_ee_m`` along the tool's world approach axis,
    checked here, else ``None``); it is replaced by the tip at the claw opening
    in ``q_full[n]``, set back along that axis by ``motion.tool_tip_rise_m``
    (0 on the OMX; on the V1 an open claw's tips ride up, slightly down near
    0.1 rad). Never the box model: it reads a tilted V1 claw tens of
    millimetres below where its meshes are. Not judged: the link and housing
    surfaces around the centreline (the OMX gripper housing included) and the
    claw's outer blade edges. Used by ``motion._move_to_position`` to refuse a
    Position taught below the table before any route is planned."""
    from physical_ai_server.workflow.handlers import motion as _m

    ik = getattr(ctx, 'ik', None)
    if ik is None:
        return None
    try:
        n = int(ik.num_joints())
        q = [float(v) for v in q_full]
        arm = q[:n]
        if len(arm) != n or not all(np.isfinite(v) for v in q):
            return None
        start = _moving_point_start(ik, samples_per_link=1)
        pts = [np.asarray(p, dtype=float) for p in ik.link_points(arm, samples_per_link=1)]
        rot, tcp = ik.fk(arm)
        axis = np.asarray(rot, dtype=float) @ np.asarray(ik.approach_axis_local, dtype=float)
        axis = axis / np.linalg.norm(axis)
        closed_tip = (np.asarray(tcp, dtype=float)
                      + float(getattr(ik, 'tool_tip_below_ee_m', 0.0) or 0.0) * axis)
        if (start is None or len(pts) <= start + 1
                or not np.linalg.norm(pts[-1] - closed_tip) < 1e-6):
            return None
        tip = closed_tip - _m.tool_tip_rise_m(ik, q, n) * axis
        surface = _table_surface_fn(ctx)
        value = min(float(p[2]) - surface(float(p[0]), float(p[1]))
                    for p in pts[start:-1] + [tip])
    except Exception:  # noqa: BLE001 — an unjudgeable pose is refused by the caller
        return None
    if not np.isfinite(value):
        return None
    return float(value)


def plan_floor_checked_home_route(ctx, q_start, q_home_full, duration_s: float,
                                  log=None, tower=None) -> list:
    """Legs to HOME for the manual glide and the `home` block, or raise
    ``WorkflowError`` (German).

    Box-table arms (V1), a disabled floor rung, or a solver without
    ``link_points`` → exactly :func:`plan_home_route`. Otherwise (the OMX) the
    point-model ladder described above. ``tower``: the rung condition of
    :func:`plan_home_route`, on this ladder too."""
    from physical_ai_server.workflow import arm_geometry as _ag

    ik = getattr(ctx, 'ik', None)
    if (_ag.resolve_geometry(ctx) is not None or FLOOR_TOL_M <= 0.0 or ik is None
            or not callable(getattr(ik, 'link_points', None))):
        # ``log`` and ``tower`` are forwarded ONLY when given: a test stubs
        # plan_home_route with a four-positional lambda (r5-m2), and every
        # existing caller passes neither.
        extra = {}
        if log is not None:
            extra['log'] = log
        if tower is not None:
            extra['tower'] = tower
        return plan_home_route(ctx, q_start, q_home_full, duration_s, **extra)

    start_idx = _moving_point_start(ik)
    if start_idx is None:
        raise FloorRefusal(_FLOOR_REFUSAL_DE)
    n = int(ik.num_joints())
    rung = _TowerRung(tower, n)
    if rung.stuck(q_start):
        raise rung.refusal()
    # The point model is judged against z = 0 — the surface the base is bolted to —
    # NOT the run's z_table. On these solvers z_table is the END-EFFECTOR FRAME's
    # height when the FINGERS touch the table (the grasp descends that frame, see
    # CLAUDE.md "DUAL Z-KEY CONVENTION"), i.e. ~the finger length ABOVE the real
    # surface, while link_points already samples the fingers themselves. Judging
    # the fingers and the elbow against that height made a calibrated rig lift or
    # refuse for a table that was ~40 mm lower (the touch-off's measurement then).
    # (The box model keeps z_table: there the TCP IS the fingertip.)
    floor_fn = _base_plane_floor
    q_start = [float(v) for v in q_start]
    q_home_full = [float(v) for v in q_home_full]
    start_arm, home_arm = q_start[:n], q_home_full[:n]
    gripper = q_start[n] if len(q_start) > n else q_home_full[n]

    start_clear = _point_clearance(ik, start_arm, floor_fn, start_idx)
    if start_clear is None:
        raise FloorRefusal(_FLOOR_REFUSAL_DE)
    # Never below the table, and never deeper than the arm already is.
    allowance = min(0.0, start_clear) - 1e-9

    if (_point_line_ok(ik, start_arm, home_arm, floor_fn, start_idx, allowance)
            and rung.ok([(list(q_start), list(q_home_full), duration_s)])):
        return [(list(q_start), list(q_home_full), duration_s)]

    # LIFT rung — a small JOINT-SPACE via, never a Cartesian re-solve. The first
    # version solved the strict-vertical IK 2–6 cm above the TCP; from any start
    # whose tool is not already vertical that picks another branch (measured:
    # 1,279 of 5,981 "lifts" moved a joint ≥ 0.9π further than the direct line,
    # joint1 −0.99 → +2.27, and near ±π an extra full base turn), labelled „der Arm
    # wird zuerst angehoben". So: joint1 and the roll joint stay put; the pitch
    # joints (2, 3, 4) step by at most _POINT_VIA_MAX_STEP_RAD each; a via must
    # gain clearance; candidates are tried in order of LEAST joint travel within
    # _POINT_VIA_TEST_BUDGET. Measured cost of never swapping branch: more
    # refusals from arbitrary hand-left poses (final verifier B: 35 of 150 against
    # 12 for the branch-swapping re-solve); a branch-CONSISTENT re-solve was tried
    # as a fallback and rescued none of them (2,010 qualifying vias, 0 passing the
    # floor lines), so it is not here. Table-tap and grasp/drop starts: 0 refusals.
    candidates = []
    for d2 in _POINT_VIA_STEPS_RAD:
        for d3 in _POINT_VIA_STEPS_RAD:
            for d4 in _POINT_VIA_STEPS_RAD:
                if d2 == d3 == d4 == 0.0:
                    continue
                via_arm = list(start_arm)
                for idx, d in ((1, d2), (2, d3), (3, d4)):
                    via_arm[idx] = start_arm[idx] + d
                if not all(lo <= via_arm[i] <= hi
                           for i, (lo, hi) in enumerate(ik.joint_limits)):
                    continue
                via_clear = _point_clearance(ik, via_arm, floor_fn, start_idx)
                if via_clear is None:
                    continue
                if via_clear < max(0.0, start_clear) + _POINT_VIA_MIN_GAIN_M:
                    continue
                travel = max(abs(d2), abs(d3), abs(d4))
                candidates.append((travel, -via_clear, via_arm, via_clear))
    candidates.sort(key=lambda c: (c[0], c[1]))
    for _travel, _neg, via_arm, via_clear in candidates[:_POINT_VIA_TEST_BUDGET]:
        if not _point_line_ok(ik, start_arm, via_arm, floor_fn, start_idx, allowance):
            continue
        if not _point_line_ok(ik, via_arm, home_arm, floor_fn, start_idx,
                              min(0.0, via_clear) - 1e-9):
            continue
        via = via_arm + [gripper]
        legs = [(list(q_start), via, _POINT_LIFT_DURATION_S),
                (via, list(q_home_full), duration_s)]
        if not rung.ok(legs):
            continue
        sink = log if log is not None else getattr(ctx, 'log', None)
        if callable(sink):
            sink('[WARNUNG] Der direkte Weg in die Grundstellung würde durch die '
                 'Tischebene führen — der Arm wird zuerst angehoben.')
        return legs
    if rung.verdict is not None:
        raise rung.refusal()
    raise FloorRefusal(_FLOOR_REFUSAL_DE)
