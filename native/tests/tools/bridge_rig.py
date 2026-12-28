# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm bridge on the real runtime, with a stand-in for the server node and any arm link (spec C, C4-09).

The stand-in has what the bridge reads and calls of the real node: ``test_arm_bridge_rail.py`` holds those names to the node
file. Its cloud tick, like the real one, is a timer of the node's default group."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import product_path  # noqa: E402,F401  (the roots)
os.environ.setdefault("EDUBOTICS_ROBOT_TYPE", "v1_studio")
from edubotics_robot import bootstrap  # noqa: E402

bootstrap.install()
from rclpy.context import Context  # noqa: E402
from rclpy.executors import MultiThreadedExecutor, SingleThreadedExecutor  # noqa: E402
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy  # noqa: E402
from builtin_interfaces.msg import Duration  # noqa: E402
from sensor_msgs.msg import JointState  # noqa: E402
from std_msgs.msg import String  # noqa: E402
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint  # noqa: E402
import rclpy  # noqa: E402
from edubotics_robot.arm_bridge import home  # noqa: E402
from edubotics_robot.arm_bridge.bridge import ArmBridge  # noqa: E402
from edubotics_runtime.node import Node  # noqa: E402

NAMES = ["joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint"]
HOME = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]
WITHIN_S = 15.0
LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)


def hurries(monkeypatch, times: float = 8.0) -> None:
    """For a test that is about something else than the time: nobody travels on the fake link, so the way home of three seconds
    takes a fraction of it, and its check comes as much sooner. What is sent, and when it is to be there, stays."""
    import fake_link

    monkeypatch.setattr(fake_link, "HURRY", fake_link.HURRY * times)
    monkeypatch.setattr(home, "CHECKED_AFTER_S", home.CHECKED_AFTER_S / times)


def message(points, names=NAMES) -> JointTrajectory:
    """``points``: ``[(seconds or (sec, nanosec), positions), …]``."""
    made = []
    for at, positions in points:
        sec, nanosec = at if isinstance(at, tuple) else divmod(round(at * 1e9), 1_000_000_000)
        made.append(JointTrajectoryPoint(positions=list(positions), time_from_start=Duration(sec=sec, nanosec=nanosec)))
    return JointTrajectory(joint_names=list(names), points=made)


class Communicator:
    def __init__(self) -> None:
        self.said: list = []

    def publish_status(self, status) -> None:
        self.said.append((time.monotonic(), status.phase, status.error))


class Server(Node):
    """What the bridge knows of ``PhysicalAIServer``."""

    def __init__(self, context) -> None:
        super().__init__("physical_ai_server", context=context)
        self._sensor_alive_mono = None
        self.on_inference = False
        self._cloud_run = None
        self.communicator = Communicator()
        self.ends: list = []
        self.rail = self.create_publisher(JointTrajectory, "/leader/joint_trajectory", QoSProfile(depth=10))
        self.sees = True                         # its sensor loop turns
        threading.Thread(target=self._turns, daemon=True).start()

    def _turns(self) -> None:
        while self.context.ok():
            if self.sees:
                self._sensor_alive_mono = time.monotonic()
            time.sleep(0.02)

    def start_a_run(self) -> None:
        self.on_inference = True
        self._cloud_run = object()

    def _end(self, reason_de="", end_reason="robot_stop", publish=True) -> bool:
        run, self._cloud_run = self._cloud_run, None
        if run is None:
            return False
        self.rail.publish(message([(0, [0.0, 0.9, 0.9, 0.0, 0.0, 0.3])]))      # the tick before had one more row
        self.on_inference = False
        self.ends.append((time.monotonic(), threading.current_thread().name, reason_de, end_reason))
        if publish:
            from physical_ai_interfaces.msg import TaskStatus

            self.communicator.publish_status(TaskStatus(phase=TaskStatus.READY, error=reason_de))
        return True

    _end_inference = _end


class Control:
    """The station's end, as far as the bridge speaks to it."""

    def __init__(self) -> None:
        self.rows: list = []

    def send(self, event: str, **fields) -> None:
        assert event == "arm_state"
        self.rows.append(fields)


class Rig:
    """``with Rig(link) as rig``: the bridge is connected, its node made before the server's, and eight workers run."""

    def __init__(self, link, *, node_after_s: float = 0.0, spins: bool = True, asked_for: bool = True, server=Server) -> None:
        """``asked_for``: „Umgebung starten“ brought the tier up, and not the end of the one before. ``server``: which stand-in
        for the node (``moving_node.MovingServer``: one that moves the arm)."""
        self.asked_for, self._make_server = asked_for, server
        self.link, self.control = link, Control()
        self._node_after_s, self._spins = node_after_s, spins
        self.context = Context()
        self.states: list = []
        self.joints: list = []
        self.statements: list = []
        self.server = None
        self.broke: list = []                    # what a callback raised: it ends the node's executor

    def __enter__(self) -> "Rig":
        self.bridge = ArmBridge(self.link, self.control, self.asked_for, self.context)
        self.bridge.connect()
        rclpy.init(context=self.context)
        self.bridge.create_node()
        self._listen()
        time.sleep(self._node_after_s)
        self.node_at = time.monotonic()
        self.server = self._make_server(self.context)
        self._workers = MultiThreadedExecutor(num_threads=8, context=self.context)
        self._workers.add_node(self.server)
        self._spinning = threading.Thread(target=self._spin, args=(self._workers,), daemon=True, name="spin")
        if self._spins:
            self._spinning.start()
        return self

    def _listen(self) -> None:
        page = Node("a_page", context=self.context)
        page.create_subscription(String, "/edubotics/activation_state", lambda said: self.states.append(json.loads(said.data)),
                                 LATCHED)
        page.create_subscription(String, "/edubotics/scene_camera_profile", lambda said: self.statements.append(said.data),
                                 LATCHED)
        page.create_subscription(JointState, "/joint_states", lambda said: self.joints.append((time.monotonic(), said)),
                                 QoSProfile(depth=1000))
        self.page = page
        self._pages = SingleThreadedExecutor(context=self.context)
        self._pages.add_node(page)
        threading.Thread(target=self._spin, args=(self._pages,), daemon=True, name="page").start()

    def _spin(self, executor) -> None:
        try:
            executor.spin()
        except Exception as error:   # noqa: BLE001 - the context went down, as at every stop; else the node had ended here
            if self.context.ok():
                self.broke.append(error)

    def __exit__(self, *exc) -> None:
        self.context.try_shutdown()
        self.bridge.rows.over = True
        if exc[0] is None and self.broke:
            raise self.broke[0]
        if self._spins:
            self._spinning.join(WITHIN_S)
        self._workers._executor.shutdown(wait=False)     # rclpy's executor leaves its pool to the end of the process
        for thread in threading.enumerate():             # what moves the arm brakes first; a link that is gone answers it no more
            if thread.name == "rail-close":
                thread.join(WITHIN_S)
        close = getattr(self.link, "close", None)
        if close is not None:
            close()

    # ── what happens ───────────────────────────────────────────────────────
    def until(self, there, within_s: float = WITHIN_S):
        end = time.monotonic() + within_s
        while not (found := there()):
            assert time.monotonic() < end, (self.states[-3:], getattr(self.link, "calls", [])[-5:], self.control.rows[-2:])
            time.sleep(0.005)
        return found

    def state(self, wanted: str, within_s: float = WITHIN_S) -> dict:
        return self.until(lambda: self.states and self.states[-1]["state"] == wanted and self.states[-1], within_s)

    def row(self, **wanted) -> dict:
        return self.until(lambda: self.control.rows and wanted.items() <= self.control.rows[-1].items() and self.control.rows[-1])

    def asked(self, *leaving_out) -> list:
        return self.link.asked("connect", *leaving_out)

    def call(self, kind, name: str, /, within_s: float = WITHIN_S, **request):
        """A service call from a node of its own, as rosbridge makes it."""
        client = self.page.create_client(kind, name)
        try:
            future = client.call_async(kind.Request(**request))
            self.until(future.done, within_s)
            return future.result()
        finally:
            self.page.destroy_client(client)

    def activate(self):
        from std_srvs.srv import Trigger

        return self.call(Trigger, "/edubotics/activate")

    def ready(self) -> "Rig":
        """The arm is under power and stands, the start's own try is over, and the student has not pressed anything."""
        self.until(lambda: ("energise", ()) in self.asked() and not self.bridge.power._asking.locked())
        self.until(lambda: self.bridge.readings.newest and self.bridge.readings.newest.state == "hold")
        return self

    def free(self) -> "Rig":
        """``ready``, and the rail is open as an activation leaves it, without the way home and its seconds: for a test that is about
        what comes after the press."""
        self.ready()
        self.opens()
        return self

    def opens(self) -> None:
        """The rail and the card as after an activation, whose way home is newer than whatever had shut the rail."""
        from edubotics_robot.arm_bridge import driver

        self.bridge.rail.open(self.bridge.rail.claim(None))
        self.bridge.rail.release()
        self.bridge.activation._set(driver.agent.STATE_ACTIVE, driver.agent.MSG_ACTIVE)

    def notices(self) -> list:
        return [error for _, _, error in self.server.communicator.said]
