#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Telling the context's shutdown apart from a real executor failure.

On an environment stop rclpy's signal handler shuts the context down while an
executor spins, and the executor ends in one of two ways (rclpy Jazzy,
``executors.py``):

* the shutdown lands while ``wait_set.wait`` blocks: the wait returns, the
  executor sees ``not context.ok()`` and raises ``ExternalShutdownException``
  (which ``MultiThreadedExecutor`` catches itself, so ``spin()`` returns);
* the shutdown lands between ``spin()``'s ``context.ok()`` check and the next
  wait set: ``_rclpy.WaitSet(..., context.handle)`` raises
  ``RCLError: failed to initialize wait set: the given context is not valid``,
  which no executor catches. Once the context is down every later
  ``spin_once`` raises it too.

The second is a race, not a failure: release 2.41.2's opi smoke test hit it
(``record_fsm_smoke.py``'s SIGINT child exited 1 after a correct finalize), and
the node's ``main()`` then ended with a traceback and exit code 1, the sensor
supervisor logged a spurious „sensor executor failure" and the studio camera's
loop logged an error and retried until it was stopped. ``ended_by_shutdown``
is the one rule all of them use: exactly those two exception types, and only
while the context is no longer ok. Every other error still propagates.

Stdlib only at import; rclpy is imported only when the types are asked for, so
the modules that use this import no ROS package at load.
"""

from __future__ import annotations


def shutdown_error_types() -> tuple:
    """``(ExternalShutdownException, RCLError)`` of the running rclpy, ``()``
    where rclpy cannot be imported (nothing is then a shutdown)."""
    try:
        from rclpy.executors import ExternalShutdownException
        from rclpy.impl.implementation_singleton import rclpy_implementation
    except Exception:  # noqa: BLE001 — no rclpy: nothing is the shutdown
        return ()
    return (ExternalShutdownException, rclpy_implementation.RCLError)


def ended_by_shutdown(error: BaseException, context_ok, error_types=None) -> bool:
    """True when ``error`` out of an executor's ``spin``/``spin_once`` is the
    context having been shut down: it is one of ``error_types`` (default
    ``shutdown_error_types()``) AND ``context_ok()`` answers False. A
    ``context_ok`` that raises, an error of any other type, and either type
    while the context is still ok are failures (False)."""
    types_ = shutdown_error_types() if error_types is None else tuple(error_types)
    if not types_ or not isinstance(error, types_):
        return False
    try:
        return not context_ok()
    except Exception:  # noqa: BLE001 — an unreadable context proves nothing
        return False
