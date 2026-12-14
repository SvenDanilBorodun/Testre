# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""untimed_wakes: an executor waiting with no running timer and no timeout is woken from another thread.

``SingleThreadedExecutor.spin_once()`` with no timeout, so only an entity can end its wait, while a plain thread
(a) resets the node's cancelled 50 ms timer (rcl: ``rcl_timer_reset`` triggers the timer's guard condition, which
the wait set holds), and (b) on another node, creates a subscription, a publisher and publishes once (rclpy: each
``create_*`` wakes the node's executor, which then waits on the new subscription too). Compared: whether each wait
ended, and what the new subscription received.
"""

import threading
import time

# How long the thread waits for the executor before it acts, and for the wait to end afterwards (a woken wait ends
# within one 50 ms timer period; 5 s covers an emulated reference on a loaded runner).
SETTLE_S = 0.3
WAIT_S = 5.0


def _waiting(executor):
    """Start ``executor.spin_once()`` (no timeout) on a thread; answer the event set when it returns."""
    ended = threading.Event()

    def spin():
        try:
            executor.spin_once()
        finally:
            ended.set()
    threading.Thread(target=spin, daemon=True).start()
    time.sleep(SETTLE_S)
    return ended


def run(side):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String

    rclpy.init()
    observed = {}
    node = rclpy.create_node("untimed_wakes_reset")
    fired = []
    timer = node.create_timer(0.05, lambda: fired.append(time.monotonic()))
    timer.cancel()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    ended = _waiting(executor)
    observed["a waiting executor saw the timer fire"] = bool(fired)
    timer.reset()
    observed["reset of a cancelled timer ends the wait"] = ended.wait(WAIT_S)
    observed["the reset timer fired"] = bool(fired)

    other = rclpy.create_node("untimed_wakes_subscribe")
    received = []
    other_executor = SingleThreadedExecutor()
    other_executor.add_node(other)
    ended = _waiting(other_executor)
    other.create_subscription(String, "/untimed_wakes", lambda message: received.append(message.data), 10)
    publisher = other.create_publisher(String, "/untimed_wakes", 10)
    deadline = time.monotonic() + WAIT_S
    while publisher.get_subscription_count() < 1 and time.monotonic() < deadline:
        time.sleep(0.01)
    publisher.publish(String(data="late subscription"))
    observed["a subscription created while waiting ends the wait"] = ended.wait(WAIT_S)
    observed["it received"] = list(received)
    rclpy.try_shutdown()
    return observed
