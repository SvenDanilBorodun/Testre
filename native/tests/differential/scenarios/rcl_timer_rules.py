# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""rcl_timer_rules (main file §15 IDEA-C1 step 3): the thin layer's timer against rcl's own, with injected time.

One sequence of clock steps and timer operations, nanosecond-exact on both sides: real rcl 9.2.7's timer driven
through a ROS clock whose time is overridden (set before the timer exists, so no clock-activation jump touches
it), and the runtime's ``TimerHandle`` driven by a clock it is handed. After every operation: ready, time until
the next call, time since the last call, cancelled. The steps land between grid points, exactly on one (a call
whose next grid point is the call's own instant), far past several, and call a timer that is not ready, reset
it, cancel it and call it cancelled. Compared: every value, exactly. This is the one scenario that is not
rclpy-only: each side drives its own timer handle.
"""

T0_NS = 1_000_000_000_000
PERIOD_NS = 20_000_000
# (operation, the clock's offset from T0 for "now")
STEPS = [
    ("now", 0), ("now", PERIOD_NS - 1), ("now", PERIOD_NS), ("call", None),
    ("now", 5 * PERIOD_NS + 3), ("call", None),
    ("now", 8 * PERIOD_NS), ("call", None), ("call", None),
    ("now", 8 * PERIOD_NS + 1), ("reset", None),
    ("now", 9 * PERIOD_NS + 1), ("call", None), ("now", 11 * PERIOD_NS + 1), ("call", None),
    ("now", 30 * PERIOD_NS - 7), ("call", None),
    ("cancel", None), ("now", 40 * PERIOD_NS), ("call", None), ("reset", None),
    ("now", 41 * PERIOD_NS + 2), ("call", None), ("now", 41 * PERIOD_NS + PERIOD_NS // 2), ("call", None),
]


def _reference_timer():
    """rcl's timer on a ROS clock whose time this scenario sets."""
    import rclpy
    from rclpy.clock import ClockType, ROSClock
    from rclpy.time import Time
    from rclpy.timer import Timer

    clock = ROSClock()
    clock._set_ros_time_is_active(True)

    def set_now(ns):
        clock.set_ros_time_override(Time(nanoseconds=ns, clock_type=ClockType.ROS_TIME))
    set_now(T0_NS)
    return Timer(None, None, PERIOD_NS, clock, context=rclpy.get_default_context()).handle, set_now


def _runtime_timer():
    """The runtime's timer handle on a clock this scenario sets."""
    import rclpy
    from edubotics_runtime.timer import TimerHandle

    now = {"ns": T0_NS}

    def set_now(ns):
        now["ns"] = ns
    handle = TimerHandle(None, rclpy.get_default_context().handle, PERIOD_NS, now_ns=lambda: now["ns"])
    return handle, set_now


def run(side):
    import rclpy

    rclpy.init()
    handle, set_now = _reference_timer() if side.name == "reference" else _runtime_timer()
    observed = []
    for operation, offset in STEPS:
        outcome = None
        with handle:
            try:
                if operation == "now":
                    set_now(T0_NS + offset)
                elif operation == "call":
                    handle.call_timer()
                elif operation == "reset":
                    handle.reset_timer()
                elif operation == "cancel":
                    handle.cancel_timer()
            except Exception as error:  # noqa: BLE001 - a cancelled timer's call raises, on both sides
                outcome = f"{type(error).__name__}: {str(error).split(', at ')[0]}"
            observed.append({"operation": operation, "offset_ns": offset, "raised": outcome,
                             "ready": handle.is_timer_ready(), "until_ns": handle.time_until_next_call(),
                             "since_ns": handle.time_since_last_call(), "canceled": handle.is_timer_canceled()})
    rclpy.try_shutdown()
    return {"steps": observed}
