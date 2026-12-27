#!/usr/bin/env python3
#
# Copyright 2025 ROBOTIS CO., LTD.
# Modifications copyright 2026 Sven Danil Borodun (EduBotics)
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Author: Dongyun Kim, Seongwoo Kim, Kiwoong Park

import importlib.util
import json
import math
import os
import time
from collections import deque
from functools import partial
from typing import Any, Dict, List, Optional, Set, Tuple

from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from physical_ai_interfaces.msg import TaskStatus
from physical_ai_interfaces.srv import GetImageTopicList
from physical_ai_server.communication.multi_subscriber import MultiSubscriber
from physical_ai_server.utils.parameter_utils import parse_topic_list_with_names
from rclpy.node import Node
from rclpy.qos import (
    HistoryPolicy,
    QoSProfile,
    ReliabilityPolicy
)
from sensor_msgs.msg import CompressedImage, JointState
from trajectory_msgs.msg import JointTrajectory


# Aufnahme 2.0 round 5: every recorder subscription (cameras, follower, leader)
# lives on the sensor-ingest node with this KEEP_LAST depth (BEST_EFFORT). Its
# SingleThreadedExecutor dispatches a message in ~0.18 ms, so the depth is
# cheap, and a burst after a process stall arrives COMPLETE — the capture
# timeline (the per-source gap rule, the leader's back-dating) relies on it.
SENSOR_QOS_DEPTH = 32

# The native app's arm bridge (spec C, C5-01; SPEC-B 8.7) stamps the arm's readings
# with when each was true, on this process's own monotonic clock. The robot config
# names those sources (engine_stamped_sources). A stamp may lie this much ahead of
# now, since two processes read one clock a moment apart; a later one is no time of
# a reading.
ENGINE_STAMP_FUTURE_TOL_S = 0.005
# Whether the arm follows a leader, by the arm bridge's word (latched JSON).
TELEOP_STATE_TOPIC = '/edubotics/teleop_state'


def _load_capture_timeline():
    """capture_timeline (stdlib only): by package name in the image, by path
    when a deps-free test loader gave the package no __path__."""
    try:
        from physical_ai_server.communication import capture_timeline
        return capture_timeline
    except ImportError:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'capture_timeline.py')
        spec = importlib.util.spec_from_file_location('_edubotics_capture_timeline', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


_capture_timeline = _load_capture_timeline()
SourceHistory = _capture_timeline.SourceHistory
LateClockMap = _capture_timeline.LateClockMap
CAMERA_HISTORY_LEN = _capture_timeline.CAMERA_HISTORY_LEN
JOINT_HISTORY_LEN = _capture_timeline.JOINT_HISTORY_LEN


def _stamp_seconds(msg) -> float:
    """A message's header stamp in seconds; 0.0 when it has none (the
    capture timeline then places the sample at its arrival)."""
    try:
        stamp = msg.header.stamp
        seconds = int(stamp.sec) + int(stamp.nanosec) * 1e-9
    except Exception:  # noqa: BLE001 — no header / a malformed one: no stamp
        return 0.0
    return seconds if math.isfinite(seconds) else 0.0


def _entries(params, name) -> List[str]:
    """What a list parameter says; a config that does not name it gives ['']."""
    return [str(entry).strip() for entry in params.get(name) or [] if str(entry).strip()]


class Communicator:

    # What the robot config may name (spec C, C5-01); without it, today's product.
    leader_action_topic = ''            # where the leader's own readings come, beside the command rail
    engine_stamped = frozenset()        # the source kinds whose stamps are the readings' own times

    # Define data source categories
    SOURCE_CAMERA = 'camera'
    SOURCE_FOLLOWER = 'follower'
    SOURCE_LEADER = 'leader'

    # Define operation modes
    MODE_COLLECTION = 'collection'  # Full data collection mode (images, follower, leader)
    MODE_INFERENCE = 'inference'    # Inference mode (images, follower only)

    # Canonical OMX-F follower joint order (matches omx_f_config.yaml joint_order.follower,
    # collision_monitor.LEADER_JOINTS, and the IKSolver's joint expectations). The
    # /joint_states broadcaster commonly publishes joints NAME-SORTED — i.e.
    # [gripper_joint_1, joint1, joint2, joint3, joint4, joint5] — so a position vector read
    # in MESSAGE order is scrambled relative to what FK / the workflow start-pose seed expect.
    # get_latest_follower_joints() reorders by name into this canonical order.
    FOLLOWER_JOINT_ORDER = ('joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1')

    PUB_QOS_SIZE = 100

    def __init__(
        self,
        node: Node,
        operation_mode: str,
        params: Dict[str, Any],
        follower_joint_order: Optional[tuple] = None,
        sensor_node: Optional[Node] = None,
    ):
        self.node = node
        # The node the recorder's camera/follower/leader subscriptions are
        # created on: the sensor-ingest node when the server has one (round 5),
        # else the main node. Everything else (publishers, services) stays on
        # the main node.
        self.sensor_node = sensor_node if sensor_node is not None else node
        self.operation_mode = operation_mode
        self.params = params
        # ArmProfile seam (§16.4 2d): the canonical follower joint order becomes
        # an INSTANCE attribute (shadowing the OMX class default) so a profile
        # with different joint names/count reorders /joint_states correctly.
        # get_latest_follower_joints() returns EXACTLY len(order) values by
        # construction — the §16.4 width rail at this choke point.
        if follower_joint_order:
            names = tuple(str(n) for n in follower_joint_order if str(n).strip())
            if names:
                self.FOLLOWER_JOINT_ORDER = names

        # Parse topic lists for more convenient access
        self.camera_topics = parse_topic_list_with_names(self.params['camera_topic_list'])
        self.joint_topics = parse_topic_list_with_names(self.params['joint_topic_list'])

        self.leader_action_topic = next(iter(_entries(params, 'leader_action_topic')), '')
        self.engine_stamped = frozenset(_entries(params, 'engine_stamped_sources'))
        self._untrusted_stamps: Dict[str, int] = {}
        self._teleop_state: Optional[Dict[str, Any]] = None
        self._teleop_subscription = None

        # Determine which sources to enable based on operation mode
        self.enabled_sources = self._get_enabled_sources_for_mode(self.operation_mode)

        # Initialize MultiSubscriber with enabled sources, on the sensor node.
        self.multi_subscriber = MultiSubscriber(self.sensor_node, self.enabled_sources)

        # Initialize joint publishers
        self.joint_publishers = {}

        # Log topic information
        node.get_logger().info(f'Parsed camera topics: {self.camera_topics}')
        node.get_logger().info(f'Parsed joint topics: {self.joint_topics}')

        self.camera_topic_msgs = {}
        # Audit F17/F18: per-camera wall-clock arrival deque (length 30
        # → ~1 s window at 30 Hz) for liveness + observed-Hz queries.
        # Header.stamp is also tracked so a driver re-emitting the same
        # buffer with incrementing stamps doesn't defeat the
        # stale-camera halt (which uses byte hashes).
        self._camera_msg_arrival: Dict[str, deque] = {}
        self._camera_msg_stamp_ns: Dict[str, int] = {}
        self.follower_topic_msgs = {}
        self.leader_topic_msgs = {}
        # Wall-clock (monotonic) arrival time of the most recent follower
        # JointState, for the follower-joint staleness gate — the arm-side
        # analogue of _camera_msg_arrival. 0.0 = none arrived yet. Roboter Studio
        # jog / replay refuse when this readback is stale (a frozen joint stream)
        # so a driven move never seeds from a stale pose.
        self._follower_last_arrival_mono: float = 0.0

        # Aufnahme 2.0 — per-source arrival counters for /edubotics/signal_status
        # (the node's 1 Hz tick turns them into rates and ages). One entry per
        # subscription init_subscribers() actually creates, in registration order:
        # 'camera:<name>', 'follower:<name>', 'leader:<name>'. Never reset by
        # clear_latest_data() — the rate is measured across the whole boot.
        self._source_counts: Dict[str, int] = {}
        self._source_last_mono: Dict[str, Optional[float]] = {}
        # Cloud-Inferenz (owner decision 2026-12-13): the arrival of each
        # source's last NEW message — a header stamp other than the previous
        # message's, or any message of a stamp-less source — and that previous
        # stamp. usb_cam 0.8.1 re-sends its last frame under its old stamp after
        # an interrupted or empty read: an arrival, never a new message.
        self._source_new_mono: Dict[str, Optional[float]] = {}
        self._source_last_stamp: Dict[str, float] = {}
        self._source_meta: Dict[str, Tuple[str, str, str]] = {}
        # Round 5 (spec §2.3): the timestamped history of every registered
        # source, PRE-created at registration (never lazily inside a callback,
        # which would race the recorder's snapshot). Cameras keep
        # CAMERA_HISTORY_LEN frames, follower and leader JOINT_HISTORY_LEN.
        # The record tick's slot sampler decides every dataset frame from these.
        self._histories: Dict[str, Any] = {}

        # Audit fix 7 — a raise partway through the init_* registration
        # sequence used to LEAK the already-registered ROS entities:
        # physical_ai_server binds self.communicator only AFTER this ctor
        # returns, so the degraded-boot teardown's `if self.communicator is
        # not None: cleanup()` no-ops on a ctor raise. Clean up the partially
        # built self here (best-effort — the ORIGINAL exception must
        # propagate, so the degraded-boot path in _init_robot_profile still
        # sees the real failure), then re-raise. All the containers cleanup()
        # touches (camera_topic_msgs, joint_publishers, …) are assigned above
        # this point, so cleanup() on a partial self is safe; its sub-helpers
        # are hasattr/getattr-guarded for anything init_* didn't reach.
        try:
            self.init_subscribers()
            self.init_publishers()
            self.init_services()
        except Exception:
            try:
                self.cleanup()
            except Exception:
                # Never mask the original registration failure with a
                # cleanup failure.
                pass
            raise

    def _get_enabled_sources_for_mode(self, mode: str) -> Set[str]:
        enabled_sources = set()

        # Camera and follower are always needed
        enabled_sources.add(self.SOURCE_CAMERA)
        enabled_sources.add(self.SOURCE_FOLLOWER)

        # Leader is only needed in collection mode
        if mode == self.MODE_COLLECTION:
            enabled_sources.add(self.SOURCE_LEADER)

        self.node.get_logger().info(f'Enabled sources for {mode} mode: {enabled_sources}')
        return enabled_sources

    def init_subscribers(self):
        # Round 5: cameras AND joints use SENSOR_QOS_DEPTH (32), BEST_EFFORT,
        # KEEP_LAST, on the sensor-ingest node. The old depth=1 joint
        # subscriptions ("latest only") lost every sample but the newest after a
        # stall; the capture timeline needs the burst complete (the follower's
        # own-timeline gap rule, the leader's back-dating inside a burst).
        camera_qos = QoSProfile(
            depth=SENSOR_QOS_DEPTH,
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
        )
        joint_qos = QoSProfile(
            depth=SENSOR_QOS_DEPTH,
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
        )
        # A backlog of readings with their own times is worth keeping whole: as
        # many as the ring behind it holds.
        stamped_qos = QoSProfile(
            depth=JOINT_HISTORY_LEN,
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
        )
        # Initialize camera subscribers if defined
        for name, topic in self.camera_topics.items():
            self.multi_subscriber.add_subscriber(
                category=self.SOURCE_CAMERA,
                name=name,
                topic=topic,
                msg_type=CompressedImage,
                callback=partial(self._camera_callback, name),
                qos_profile=camera_qos,
            )
            self.camera_topic_msgs[name] = None
            if self.multi_subscriber.is_source_enabled(self.SOURCE_CAMERA):
                self._register_source(self.SOURCE_CAMERA, name, topic)
            self.node.get_logger().info(f'Camera subscriber: {name} -> {topic}')

        # Initialize joint subscribers with appropriate message types and callbacks
        for name, topic in self.joint_topics.items():
            # Determine category and message type based on name patterns
            if 'follower' in name.lower():
                if 'mobile' in name.lower():
                    msg_type = Odometry
                else:
                    msg_type = JointState
                category = self.SOURCE_FOLLOWER
                callback = partial(self._follower_callback, name)
                self.follower_topic_msgs[name] = None
            elif 'leader' in name.lower():
                if 'mobile' in name.lower():
                    msg_type = Twist
                else:
                    msg_type = JointTrajectory
                category = self.SOURCE_LEADER
                topic = self.leader_action_topic or topic
                callback = partial(self._leader_callback, name)
                self.leader_topic_msgs[name] = None
            else:
                # Log an error message if the topic name does not include 'follower' or 'leader'
                self.node.get_logger().error(
                    '[Error] Please include follower or leader in the topic name.'
                )
                continue  # Move to the next topic

            self.multi_subscriber.add_subscriber(
                category=category,
                name=name,
                topic=topic,
                msg_type=msg_type,
                callback=callback,
                qos_profile=stamped_qos if category in self.engine_stamped else joint_qos,
            )
            if self.multi_subscriber.is_source_enabled(category):
                self._register_source(category, name, topic)
            self.node.get_logger().info(
                f'Joint subscriber: {name} -> {topic} ({msg_type.__name__})')
        if self.leader_action_topic:
            self._listen_for_teleop()

    def _listen_for_teleop(self) -> None:
        from rclpy.qos import DurabilityPolicy
        from std_msgs.msg import String

        self._teleop_subscription = self.sensor_node.create_subscription(
            String, TELEOP_STATE_TOPIC, self._teleop_state_callback,
            QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                       durability=DurabilityPolicy.TRANSIENT_LOCAL))

    def _teleop_state_callback(self, msg) -> None:
        try:
            said = json.loads(msg.data)
        except ValueError:
            said = None
        if isinstance(said, dict):
            self._teleop_state = said
        else:
            self.node.get_logger().warning('a statement about the teleoperation could not be read')

    def teleop_state(self) -> Optional[Dict[str, Any]]:
        """What the arm bridge said last: ``teleop`` (the arm follows the leader),
        ``leader`` (``ok``, ``absent``, ``lost``). None: nothing yet, or a robot whose
        config names no leader_action_topic."""
        return self._teleop_state

    def nobody_leads(self) -> str:
        """Why nothing can be recorded (owner R6): ``teleop_off``, or ``leader_missing``
        while no leader works at this robot. '' when the arm follows one, and for a
        robot whose leader is judged by its data alone (the OMX)."""
        said = self._teleop_state or {}
        if not self.leader_action_topic or said.get('teleop') is True:
            return ''
        return 'teleop_off' if said.get('leader', 'ok') == 'ok' else 'leader_missing'

    def init_publishers(self):
        self.node.get_logger().info('Initializing joint publishers...')
        for name, topic_name in self.joint_topics.items():
            if 'leader' in name.lower():
                if 'mobile' in name.lower():
                    self.joint_publishers[name] = self.node.create_publisher(
                        Twist,
                        topic_name,
                        self.PUB_QOS_SIZE
                    )
                else:
                    self.joint_publishers[name] = self.node.create_publisher(
                        JointTrajectory,
                        topic_name,
                        self.PUB_QOS_SIZE
                    )
        self.node.get_logger().info('Initializing joint publishers... done')

        self.status_publisher = self.node.create_publisher(
            TaskStatus,
            '/task/status',
            self.PUB_QOS_SIZE
        )

        # The 1 Hz liveness heartbeat publisher lives on the node
        # (physical_ai_server._init_ros_publisher), decoupled from the
        # data-pipeline bring-up so liveness is reported even when boot-init
        # degrades (communicator=None).

    def init_services(self):
        self.image_topic_list_service = self.node.create_service(
            GetImageTopicList,
            '/image/get_available_list',
            self.get_image_topic_list_callback
        )

    def _register_source(self, kind: str, name: str, topic: str) -> None:
        # A camera is reported by its stream, not its transport.
        if kind == self.SOURCE_CAMERA and topic.endswith('/compressed'):
            topic = topic[:-len('/compressed')]
        source_id = f'{kind}:{name}'
        self._source_counts[source_id] = 0
        self._source_last_mono[source_id] = None
        self._source_new_mono[source_id] = None
        self._source_meta[source_id] = (kind, name, topic)
        histories = getattr(self, '_histories', None)
        if histories is not None and source_id not in histories:
            histories[source_id] = SourceHistory(
                CAMERA_HISTORY_LEN if kind == self.SOURCE_CAMERA else JOINT_HISTORY_LEN)
            if kind == self.SOURCE_CAMERA and self.SOURCE_LEADER in self.engine_stamped:
                histories[source_id]._clock = LateClockMap()     # its recorder waits (patience.py)

    def _note_arrival(self, source_id: str, stamp_s: float = 0.0) -> None:
        # Guarded: tests (and helpers) build a Communicator via __new__ without
        # the counters; a callback there must keep doing its real job.
        counts = getattr(self, '_source_counts', None)
        if counts is None or source_id not in counts:
            return
        counts[source_id] += 1
        now = time.monotonic()
        self._source_last_mono[source_id] = now
        # _stamp_seconds' float resolves 0.24 µs at today's epoch: two frames always differ.
        if not stamp_s or stamp_s != self._source_last_stamp.get(source_id):
            self._source_new_mono[source_id] = now
        self._source_last_stamp[source_id] = stamp_s

    def source_counters(self) -> List[Dict[str, Any]]:
        """Arrival counters for /edubotics/signal_status, registration order.

        Each entry: {'id', 'kind', 'name', 'topic', 'count', 'last_mono',
        'new_mono'} (last_mono is time.monotonic() of the last message,
        new_mono of the last NEW message, see _note_arrival; None until one
        arrived). Returns fresh dicts; the caller may keep or mutate them.
        """
        counts = getattr(self, '_source_counts', None) or {}
        out = []
        for source_id, count in list(counts.items()):
            kind, name, topic = self._source_meta[source_id]
            out.append({
                'id': source_id,
                'kind': kind,
                'name': name,
                'topic': topic,
                'count': int(count),
                'last_mono': self._source_last_mono.get(source_id),
                'new_mono': self._source_new_mono.get(source_id),
            })
        return out

    # ── Sensor callbacks (round 5, F3) ───────────────────────────────────────
    # They run on the sensor-ingest executor's thread. Each public callback is a
    # thin guard around its body: a callback NEVER raises into that executor (a
    # raise there counts as an executor failure, and repeated ones end the
    # process for a respawn). A failure is counted and logged — the first five,
    # then every 100th.

    _SENSOR_CB_LOG_FIRST = 5
    _SENSOR_CB_LOG_EVERY = 100

    def _sensor_callback_failed(self, which: str, error: Exception) -> None:
        count = getattr(self, '_sensor_cb_errors', 0) + 1
        self._sensor_cb_errors = count
        if count <= self._SENSOR_CB_LOG_FIRST or count % self._SENSOR_CB_LOG_EVERY == 0:
            try:
                self.node.get_logger().error(
                    f'{which} failed ({count} sensor callback failures): {error!r}')
            except Exception:  # noqa: BLE001 — a log failure must not raise either
                pass

    def _camera_callback(self, name: str, msg: CompressedImage) -> None:
        try:
            self._camera_callback_body(name, msg)
        except Exception as e:  # noqa: BLE001 — never raise into the sensor executor
            self._sensor_callback_failed('_camera_callback', e)

    def _append_history(self, source_id: str, arrival: float, stamp_s: float, msg) -> None:
        histories = getattr(self, '_histories', None)
        history = histories.get(source_id) if histories else None
        if history is not None:
            history.append(arrival, stamp_s, msg)

    def _append_arm(self, kind: str, name: str, arrival: float, stamp_s: float, msg) -> None:
        """An engine-stamped reading is placed at its own time, which a history takes
        for its arrival (a stamp of 0 leaves the time to the arrival); one whose stamp
        cannot be a reading's time goes today's way, by its receipt, and is counted."""
        source_id = f'{kind}:{name}'
        if kind in self.engine_stamped:
            if 0.0 < stamp_s <= arrival + ENGINE_STAMP_FUTURE_TOL_S:
                arrival = stamp_s
            else:
                self._untrusted_stamps[source_id] = self._untrusted_stamps.get(source_id, 0) + 1
            stamp_s = 0.0
        self._append_history(source_id, arrival, stamp_s, msg)

    def untrusted_stamps(self) -> Dict[str, int]:
        """Per source, how many of its stamps could not be a reading's time so far."""
        return dict(getattr(self, '_untrusted_stamps', None) or {})

    def _camera_callback_body(self, name: str, msg: CompressedImage) -> None:
        # Round 5: the arrival time FIRST, then the timestamped history, then
        # the existing work (latest cache, counters).
        arrival = time.monotonic()
        stamp_s = _stamp_seconds(msg)
        self._append_history(f'{self.SOURCE_CAMERA}:{name}', arrival, stamp_s, msg)
        self._note_arrival(f'{self.SOURCE_CAMERA}:{name}', stamp_s)
        self.camera_topic_msgs[name] = msg
        # Audit F18: track receive monotonic time + header stamp so
        # workflow / recording can detect a stale or low-fps stream
        # even when the driver re-emits identical buffers.
        now = time.monotonic()
        dq = self._camera_msg_arrival.get(name)
        if dq is None:
            dq = deque(maxlen=64)
            self._camera_msg_arrival[name] = dq
        dq.append(now)
        try:
            stamp = msg.header.stamp
            stamp_ns = int(stamp.sec) * 1_000_000_000 + int(stamp.nanosec)
            self._camera_msg_stamp_ns[name] = stamp_ns
        except Exception:
            self._camera_msg_stamp_ns[name] = 0

    def get_camera_msg_age_s(self, name: str) -> Optional[float]:
        """Seconds since the last CompressedImage arrived for ``name``.
        Returns None when no message has arrived yet.
        Used by Roboter Studio / inference to reject stale-frame bursts.
        """
        dq = self._camera_msg_arrival.get(name)
        if not dq:
            return None
        return time.monotonic() - dq[-1]

    def get_camera_observed_hz(self, name: str, window_s: float = 1.0) -> Optional[float]:
        """Audit F17: observed Hz over the last ``window_s`` seconds.
        Returns None when fewer than 2 messages in the window.
        Used at recording start to warn the operator when the camera
        is running slower than ``task_info.fps`` (which causes the
        cached CompressedImage to repeat → trained model learns from
        strobing data).
        """
        dq = self._camera_msg_arrival.get(name)
        if not dq or len(dq) < 2:
            return None
        now = time.monotonic()
        cutoff = now - max(0.1, window_s)
        in_window = [t for t in dq if t >= cutoff]
        if len(in_window) < 2:
            return None
        span = in_window[-1] - in_window[0]
        if span <= 0:
            return None
        return (len(in_window) - 1) / span

    def _follower_callback(self, name: str, msg: JointState) -> None:
        try:
            self._follower_callback_body(name, msg)
        except Exception as e:  # noqa: BLE001 — never raise into the sensor executor
            self._sensor_callback_failed('_follower_callback', e)

    def _follower_callback_body(self, name: str, msg: JointState) -> None:
        arrival = time.monotonic()
        stamp_s = _stamp_seconds(msg)
        self._append_arm(self.SOURCE_FOLLOWER, name, arrival, stamp_s, msg)
        self._note_arrival(f'{self.SOURCE_FOLLOWER}:{name}', stamp_s)
        self.follower_topic_msgs[name] = msg
        self._follower_last_arrival_mono = time.monotonic()

    def get_follower_joints_age_s(self) -> Optional[float]:
        """Seconds since the last follower JointState arrived, or None when none
        has arrived yet. Used by Roboter Studio jog / replay to refuse a driven
        move against a STALE (frozen) joint stream — a fresh readback is required
        so the move never seeds from an old pose. Mirrors get_camera_msg_age_s."""
        if self._follower_last_arrival_mono <= 0.0:
            return None
        return time.monotonic() - self._follower_last_arrival_mono

    def _leader_callback(self, name: str, msg: JointTrajectory) -> None:
        try:
            self._leader_callback_body(name, msg)
        except Exception as e:  # noqa: BLE001 — never raise into the sensor executor
            self._sensor_callback_failed('_leader_callback', e)

    def _leader_callback_body(self, name: str, msg: JointTrajectory) -> None:
        # The leader broadcaster's JointTrajectory carries stamp 0 by design:
        # its time is its arrival (back-dated by the sampler inside a burst).
        arrival = time.monotonic()
        stamp_s = _stamp_seconds(msg) if self.SOURCE_LEADER in self.engine_stamped else 0.0
        self._append_arm(self.SOURCE_LEADER, name, arrival, stamp_s, msg)
        self._note_arrival(f'{self.SOURCE_LEADER}:{name}')
        self.leader_topic_msgs[name] = msg

    def get_latest_bgr_frame(self, camera: str):
        """Decode the most recent CompressedImage for the named camera into
        a BGR ndarray. Returns None when no frame has arrived yet, when the
        camera is not subscribed, or when the JPEG payload fails to decode.
        Used by the Roboter Studio calibration manager and color-profile
        capture path. Importing OpenCV/numpy is deferred so the import-time
        cost only lands when the calibration wizard is opened."""
        msg = self.camera_topic_msgs.get(camera)
        if msg is None:
            return None
        try:
            import cv2
            import numpy as np
            buf = np.frombuffer(msg.data, dtype=np.uint8)
            if buf.size == 0:
                return None
            # An EXIF orientation tag is ignored, as by the recorder's cv_bridge and the cloud decode.
            frame = cv2.imdecode(buf, cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
            return frame
        except Exception as e:
            self.node.get_logger().warning(
                f'get_latest_bgr_frame({camera}) decode failed: {e}'
            )
            return None

    def get_latest_follower_joints(self) -> Optional[List[float]]:
        """Return the most recent follower-arm joint vector in the CANONICAL
        order (joint1..joint5 + gripper_joint_1) or None when no joint state
        has arrived. Used by the Roboter-Studio workflow start-pose seed and
        the touch-off / hand-eye FK (gripper-in-base pose).

        The /joint_states broadcaster commonly publishes joints NAME-SORTED
        ([gripper_joint_1, joint1..joint5]), NOT in the canonical arm order, so
        reading msg.position in MESSAGE order scrambles the vector — a scrambled
        seed makes the first workflow move lurch, and scrambled FK yields the
        wrong z_table at touch-off. Reorder by msg.name (the same name-keyed
        pattern the recording path and the collision monitor use) so the caller
        always gets canonical order regardless of publish order.

        Fails LOUD on a partial message (a canonical joint missing from
        msg.name): returns None rather than silently zero-filling a missing
        joint, which would otherwise feed a bogus value into FK / the seed.
        """
        # The follower topic in omx_f_config.yaml is keyed simply 'follower'
        # but other configs may name it 'follower_arm'. Pick the first non-
        # mobile (JointState) follower message available.
        for name, msg in self.follower_topic_msgs.items():
            if msg is None:
                continue
            if 'mobile' in name.lower():
                continue
            names = list(getattr(msg, 'name', []) or [])
            positions = list(getattr(msg, 'position', []) or [])
            if not names or not positions or len(names) != len(positions):
                continue
            name_to_pos = dict(zip(names, positions))
            # Require every canonical joint to be present — a partial message
            # (e.g. mid-startup before the gripper joint is published) must not
            # be silently zero-filled into a bogus pose.
            if not all(j in name_to_pos for j in self.FOLLOWER_JOINT_ORDER):
                continue
            return [float(name_to_pos[j]) for j in self.FOLLOWER_JOINT_ORDER]
        return None

    # ``get_current_gripper_pose`` lives on the Node-level wrapper
    # ``physical_ai_server._get_current_gripper_pose`` because the FK
    # path needs the URDF and IK solver, which the Communicator does
    # not own. Communicator only exposes the raw joint-state read
    # (``get_latest_follower_joints``) that the wrapper composes with
    # ``IKSolver.fk()``.

    def get_latest_data(self) -> Optional[Tuple[Dict, Dict, Dict]]:
        # Each camera's newest delivered frame, the newest follower and leader
        # message (release 2.41.6, owner decision D5 reversing C3): LeRobot's
        # observation rule, which the recorder's grid rule applies at its slot
        # instants (capture_timeline.observation_at). One shallow snapshot per
        # dict FIRST: the sensor thread assigns into the live dicts, and
        # clear_latest_data() sets their values to None, between a caller's
        # None-check and its use, so the observation is one decision.
        cams = dict(self.camera_topic_msgs)
        followers = dict(self.follower_topic_msgs)
        leaders = dict(self.leader_topic_msgs)

        if any(msg is None for msg in cams.values()):
            return None, None, None

        if any(msg is None for msg in followers.values()):
            return cams, None, None

        if self.operation_mode == self.MODE_COLLECTION:
            if any(msg is None for msg in leaders.values()):
                return cams, followers, None
            return cams, followers, leaders
        elif self.operation_mode == self.MODE_INFERENCE:
            return cams, followers, None
        else:
            raise NotImplementedError(
                f'Operation mode {self.operation_mode} is not supported')

    def history_snapshots(self):
        """``(cams, follower, leader)`` snapshots of the timestamped histories
        for the record tick's slot sampler (round 5): ``cams`` maps each camera
        name to its ``[(seq, arrival, t, msg), …]``; ``follower`` and ``leader``
        are the first registered follower's / leader's lists. ``leader`` is None
        when no leader source is registered (a session that reads none)."""
        histories = getattr(self, '_histories', None) or {}
        cams = {}
        for name in self.camera_topic_msgs:
            history = histories.get(f'{self.SOURCE_CAMERA}:{name}')
            if history is not None:
                cams[name] = history.snapshot()
        follower_name, leader_name = self.history_source_names()
        follower = histories[f'{self.SOURCE_FOLLOWER}:{follower_name}'].snapshot() \
            if follower_name is not None else []
        leader = histories[f'{self.SOURCE_LEADER}:{leader_name}'].snapshot() \
            if leader_name is not None else None
        return cams, follower, leader

    def history_source_names(self):
        """Names of the follower and leader whose histories history_snapshots()
        returns (registration order); None when there is none."""
        histories = getattr(self, '_histories', None) or {}
        follower = next((sid.split(':', 1)[1] for sid in histories
                         if sid.startswith(f'{self.SOURCE_FOLLOWER}:')), None)
        leader = next((sid.split(':', 1)[1] for sid in histories
                       if sid.startswith(f'{self.SOURCE_LEADER}:')), None)
        return follower, leader

    def clear_latest_data(self):
        for key in self.camera_topic_msgs.keys():
            self.camera_topic_msgs[key] = None
        for key in self.follower_topic_msgs.keys():
            self.follower_topic_msgs[key] = None
        # Drop the follower arrival stamp too so a resumed session's first tick
        # reports the readback as "not yet arrived" (None age) rather than a huge
        # stale age carried over from before the multi-second recovery motion.
        self._follower_last_arrival_mono = 0.0
        for key in self.leader_topic_msgs.keys():
            self.leader_topic_msgs[key] = None
        # Round 5: and the timestamped histories (a resumed session never
        # samples a frame captured before the recovery motion).
        for history in (getattr(self, '_histories', None) or {}).values():
            history.clear()
        self.node.get_logger().info('Cleared latest data from communicator')

    def publish_action(self, joint_msg_datas: Dict[str, Any]):
        for name, joint_msg in joint_msg_datas.items():
            self.joint_publishers[name].publish(joint_msg)

    def publish_status(self, status: TaskStatus):
        # Stamp robot IDENTITY onto every status that doesn't already carry it.
        # Several callers build a bare TaskStatus() (the idle identity tick, the
        # stale-recording-session notice, the record/inference error branches)
        # which would otherwise publish empty identity and be read as "robot
        # deselected". The node's robot_type / robot_profile / capabilities_json
        # are boot-set from EDUBOTICS_ROBOT_TYPE (physical_ai_server.
        # _init_robot_profile) and self-heal on respawn, so the idle tick (D8)
        # re-delivers them to any (re)connecting client within ~2-3 s — there is
        # no separate identity service. They stay empty ONLY on the degraded-boot
        # path (communicator rebuilt but profile-init failed), which is correct.
        if not getattr(status, 'robot_type', ''):
            status.robot_type = getattr(self.node, 'robot_type', '') or ''
        # robot_profile / capabilities_json are the NEW TaskStatus string fields.
        # hasattr-guarded (mirror collision_monitor's joint_dist_to_home pattern):
        # a container running pre-rebuild COMPILED interfaces lacks the fields, and
        # a bare setattr would raise on every status publish (__slots__).
        if hasattr(status, 'robot_profile') and not getattr(status, 'robot_profile', ''):
            status.robot_profile = getattr(self.node, 'robot_profile', '') or ''
        if hasattr(status, 'capabilities_json') and not getattr(status, 'capabilities_json', ''):
            status.capabilities_json = getattr(self.node, 'capabilities_json', '') or ''
        self.status_publisher.publish(status)
        # D8 belt: record the last /task/status publish so the idle identity tick
        # only fires after 3 s of genuine silence (never stomping a live tick).
        self.node._last_task_status_mono = time.monotonic()

    def get_image_topic_list_callback(self, request, response):
        camera_topic_list = []
        for topic_name in self.camera_topics.values():
            topic = topic_name
            if topic.endswith('/compressed'):
                topic = topic[:-11]
            camera_topic_list.append(topic)

        if len(camera_topic_list) == 0:
            self.node.get_logger().error('No image topics found')
            response.image_topic_list = []
            response.success = False
            response.message = 'Please check image topics in your robot configuration.'
            return response

        response.image_topic_list = camera_topic_list
        response.success = True
        response.message = 'Image topic list retrieved successfully'
        return response

    def get_publisher_msg_types(self):
        msg_types = {}
        for publisher_name, publisher in self.joint_publishers.items():
            msg_types[publisher_name] = publisher.msg_type
        return msg_types

    def _destroy_service_if_exists(self, service_attr_name: str):
        if hasattr(self, service_attr_name):
            service = getattr(self, service_attr_name)
            if service is not None:
                self.node.destroy_service(service)
                setattr(self, service_attr_name, None)

    def _destroy_publisher_if_exists(self, publisher_attr_name: str):
        if hasattr(self, publisher_attr_name):
            publisher = getattr(self, publisher_attr_name)
            if publisher is not None:
                self.node.destroy_publisher(publisher)
                setattr(self, publisher_attr_name, None)

    def cleanup(self):
        self.node.get_logger().info('Cleaning up Communicator resources...')

        self._cleanup_publishers()
        self._cleanup_subscribers()
        self._cleanup_services()

        # Clear message containers
        self.camera_topic_msgs.clear()
        self.follower_topic_msgs.clear()
        self.leader_topic_msgs.clear()

        self.node.get_logger().info('Communicator cleanup completed')

    def _cleanup_publishers(self):
        publisher_names = [
            'status_publisher'
        ]
        for publisher_name in publisher_names:
            self._destroy_publisher_if_exists(publisher_name)

        # Clean up joint publishers
        for _, publisher in self.joint_publishers.items():
            self.node.destroy_publisher(publisher)
        self.joint_publishers.clear()

    def _cleanup_subscribers(self):
        # Clean up multi subscriber
        if hasattr(self, 'multi_subscriber') and self.multi_subscriber is not None:
            self.multi_subscriber.cleanup()
            self.multi_subscriber = None
        subscription = getattr(self, '_teleop_subscription', None)
        if subscription is not None:
            self.sensor_node.destroy_subscription(subscription)
            self._teleop_subscription = None

    def _cleanup_services(self):
        service_names = [
            'image_topic_list_service',
        ]
        for service_name in service_names:
            self._destroy_service_if_exists(service_name)
