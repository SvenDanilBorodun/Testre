# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Python references of the firmware kernel's integer arithmetic (spec B, B08): the oracle the vector
families are written from and the C core is held to, bit for bit (stdlib only).

``executor`` (the waypoint ring and its interpolation), ``stop`` (PATH_DECEL), ``watchdog`` (the
read-fail latch), ``generator`` (SETPOINT's R0–R4 and the target generator) and ``tracker`` (the
tracker behind ``BP_TRACKER``, a port of the research's ``sim/tracker2.py``); ``rng`` is the generator
of the fuzz blocks both sides replay. Every C ``int64_t`` operation is written so that Python's
unbounded integers give the same value: every quotient C takes has a non-negative numerator there, or
goes through ``div_rha``, so Python's floor division is C's truncation. ``collision`` (B16) is the one
float model: the gravity torques and the residuals are held to the C core within a tolerance, its
decisions (candidates, trips) exactly.
"""
