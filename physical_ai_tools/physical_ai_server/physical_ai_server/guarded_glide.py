#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The way to where the leader stands, for the native app's arm bridge (spec C, C5-02).

The node has what a safe way needs: the arm model, the table under the arm, the camera tower's guard and the ladder over
them. The bridge moves the arm, as it does on the way home, for during an activation nothing of the node's reaches it. So this
plans and moves nothing, and no service offers it: the bridge runs in the node's process and calls it.

The ladder is the manual home glide's (``_plan_manual_home_legs``) with another end, and so is the speed: a hand is near the
arm in both. ``test_guarded_glide.py`` holds the two to the same points."""

from __future__ import annotations

PEAK_RAD_S = 1.0                 # physical_ai_server.py's _MANUAL_HOME_PEAK_RAD_S and
MIN_DURATION_S = 3.0             # _MANUAL_HOME_MIN_DURATION_S (held equal by the test)


class GuardedGlideMixin:
    def plan_guarded_glide(self, start, target) -> list:
        """``[(seconds, positions), …]`` from ``start`` to ``target``, both the arm's joints and then the claw, each leg from rest
        to rest. Raises the planner's own refusals: ``home_planner.FloorRefusal``, ``home_planner.TowerRefusal`` or another
        ``motion.WorkflowError``. Their sentences speak of the way home; whoever asks knows where this one leads."""
        from physical_ai_server.workflow.trajectory_builder import (
            _QUINTIC_PEAK_VELOCITY_FACTOR, JOINT_VELOCITY_LIMIT_RAD_S, build_segment)

        limit = float(getattr(getattr(self, '_arm_profile', None), 'velocity_limit_rad_s', None) or JOINT_VELOCITY_LIMIT_RAD_S)
        points, begins = [], 0.0
        for before, after, wanted_s in self._plan_manual_home_legs(list(start), quiet=True, target=list(target)):
            furthest = max(abs(float(b) - float(a)) for a, b in zip(before, after))
            duration = max(float(wanted_s), MIN_DURATION_S, furthest * _QUINTIC_PEAK_VELOCITY_FACTOR / PEAK_RAD_S)
            leg = build_segment(before, after, duration, velocity_limit=limit)
            points += [(begins + at, list(positions)) for positions, at in leg]
            begins = points[-1][0]
        return points
