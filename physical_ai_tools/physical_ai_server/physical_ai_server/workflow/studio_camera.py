#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Roboter Studio's tower-camera consumer (spec 40 S1; decisions D4, D63).

The tower camera's own full-resolution picture arrives on ``STUDIO_TOPIC``
(the ingest node or the Pi's capture node publishes it, ``frame_id``
``'scene_studio'``). Only Roboter Studio reads it: the recorder, inference and
the pages keep the 640×480 outside stream exactly as before.

``StudioCamera`` owns its OWN node (``physical_ai_server_studio``) and a
SingleThreadedExecutor on its own daemon thread — never the main node, never
the recorder's sensor node — both made by the factories it is handed, so it
runs on fakes in the tests.

* The statement on ``scene_provenance.PROFILE_TOPIC`` and the camera state on
  ``STATE_TOPIC`` are subscribed for the camera's whole life (latched).
* THE CAMERA STATE FOLLOWS ITS OWNER (release 2.41.12): the state is latched,
  so after the arm container stopped its last ``streaming`` stood with nobody
  behind it. ``camera_state()`` reads ``closed`` while the studio picture has
  no publisher, after a publisher (re)appears until its owner states the
  camera again, and when no state came for ``STATE_STALE_S`` (a killed
  container's DDS participant lingers until its lease expires, so its
  publisher may still be counted); every change of what it reads is told at
  once to the listeners (``add_state_listener``), which the calibration
  service publishes. Both owners re-send their state at least every
  ``OWNER_STATE_RESEND_S``, which bounds how long a returning owner reads
  ``closed`` (pinned to both owners by test).
* The picture is subscribed only while it is wanted: between ``hold()`` and
  ``release()`` (a real program run, an arm check), and after a frame request
  until ``IDLE_RELEASE_S`` after the last one. The first request after a
  (re)subscription waits for its first frame (review M4); every message is
  decoded at most once, and only when asked for.

THE PROFILE IS THE STATEMENT (D63): ``profile()`` answers what the arm
container's latest statement says and ``None`` while there is none or it
cannot be read — silence is unknown, never ``legacy``, however long it lasts.
The camera state never changes it (a faulted or unplugged camera on a tower
rig leaves the tower standing); it only supplies the stamp's ``profile_id``
and ``platform`` through ``provider()``, the recorder's provider
(``scene_provenance``).
"""

import functools
import json
import threading
import time
import types

from physical_ai_server import ros_shutdown, scene_provenance

NODE_NAME = 'physical_ai_server_studio'
# The camera name Roboter Studio asks the node for; the ingest node stamps it
# as the studio picture's frame_id.
STUDIO_CAMERA = 'scene_studio'
# Equal to scene_split's (both twins; test_studio_camera.py): the server ships
# without scene_split, which needs numpy and cv2 at import.
STUDIO_TOPIC = '/studio/tower/compressed'
STATE_TOPIC = '/edubotics/scene_camera_state'
STATE_MAX_BYTES = 4096
PLATFORMS = scene_provenance.PLATFORMS
PROFILE_TOWER = 'tower_v1'
STATEMENT_VERSION = 1

IDLE_RELEASE_S = 10.0       # a requested picture is unsubscribed this long after the last request
# The camera's owner re-sends its state at least this often (camera_bridge.STATE_RESEND_S on Windows,
# scene_camera_node.STATE_RESEND_S on the Pi; test_studio_camera.py holds them equal).
OWNER_STATE_RESEND_S = 1.0
# No state for this long: its owner is gone and the state reads `closed`. By design the owners' gap is their
# re-send plus the timer that keeps the state alive while a read blocks (1.5 s); measured at the server it was
# 1.62 s under heavy load and 2.70 s at 0.25 CPU (2.41.12 verification); this is 2.2 times that worst case.
STATE_STALE_S = 6.0
FIRST_FRAME_WAIT_S = 2.0    # a request waits this long after a (re)subscription for its first frame
WAIT_POLL_S = 0.02
SPIN_TIMEOUT_S = 0.1

_UNKNOWN = {'profile': None, 'profile_id': None, 'platform': None}


def _ros_interfaces():
    """The message types, QoS profiles and shutdown exception, imported only
    when a camera starts (this module imports no ROS package at load)."""
    import rclpy
    from rclpy.executors import ExternalShutdownException
    from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
    from sensor_msgs.msg import CompressedImage
    from std_msgs.msg import String
    return types.SimpleNamespace(
        CompressedImage=CompressedImage, String=String,
        ExternalShutdownException=ExternalShutdownException,
        context_ok=rclpy.ok,
        # Only the newest picture matters; BEST_EFFORT also matches the
        # publishers' RELIABLE.
        image_qos=QoSProfile(depth=1, history=HistoryPolicy.KEEP_LAST,
                             reliability=ReliabilityPolicy.BEST_EFFORT),
        # The statement's and the camera state's publishers are latched.
        latched_qos=QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                               durability=DurabilityPolicy.TRANSIENT_LOCAL))


def _start_thread(target, name):
    thread = threading.Thread(target=target, name=name, daemon=True)
    thread.start()
    return thread


def _decode_jpeg(data):
    """BGR array of a JPEG, or None when it does not decode. An EXIF orientation
    tag is ignored (the camera's own JPEG passes through both capture owners
    unchanged): a tag never turns or mirrors the picture, as in the cloud
    decode and the recorder's cv_bridge."""
    import cv2
    import numpy as np
    buf = np.frombuffer(bytes(data), dtype=np.uint8)
    if buf.size == 0:
        return None
    return cv2.imdecode(buf, cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)


def _json_object(data):
    """The JSON object a std_msgs/String carries, or None (too large, not
    JSON, not an object)."""
    if not isinstance(data, str) or len(data.encode('utf-8', 'surrogatepass')) > STATE_MAX_BYTES:
        return None
    try:
        obj = json.loads(data)
    except (ValueError, RecursionError):
        return None
    return obj if type(obj) is dict else None


def _statement_profile(data):
    """The profile a statement names, or None for anything else."""
    obj = _json_object(data)
    if obj is None:
        return None
    version, profile = obj.get('v'), obj.get('profile')
    if type(version) is not int or version != STATEMENT_VERSION:
        return None
    return profile if type(profile) is str and profile in scene_provenance.PROFILES else None


def _tower_ids(state):
    """The stamp's ``(profile_id, platform)`` from a tower camera state, each
    None where the field is unusable (the other one still counts)."""
    profile_id, platform = state.get('profile_id'), state.get('platform')
    if not (type(profile_id) is str and len(profile_id) == 12
            and all(c in '0123456789abcdef' for c in profile_id)):
        profile_id = None
    if not (type(platform) is str and platform in PLATFORMS):
        platform = None
    return profile_id, platform


class StudioCamera:
    """The tower camera as Roboter Studio sees it. Thread-safe; never raises
    out of a request, a hold or a callback."""

    def __init__(self, node_factory, executor_factory, clock=time.monotonic, sleep=time.sleep):
        self._node_factory = node_factory
        self._executor_factory = executor_factory
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._decode_lock = threading.Lock()
        self._ros = None
        self._node = None
        self._executor = None
        self._stopping = False
        # The picture subscription and what it delivered.
        self._image_sub = None
        self._image_gen = 0
        self._subscribed_at = None
        self._last_request = None
        self._holds = 0
        self._msg = None
        self._msg_seq = 0
        self._msg_arrival = None
        self._decoded = (None, None)        # (message seq, frame)
        # The statement and the camera state.
        self._profile = None
        self._state = None
        self._tower = (None, None)          # (profile_id, platform) of the latest tower state
        # Who stands behind the camera state (_watch_owner): the studio picture's
        # publisher count at the spin loop's last look (None: not looked yet, or
        # the node cannot count), the state messages so far and their number
        # when a publisher (re)appeared; what camera_state() read when the
        # listeners were last told.
        self._publishers = None
        self._state_seq = 0
        self._state_seq_at_owner = 0
        self._state_at = None
        self._listeners = []
        self._told = None
        self._listener_logged = False

    # ── life cycle ───────────────────────────────────────────────────────────

    def start(self):
        """Make the node and executor, subscribe the statement and the camera
        state, start the spin thread. Raises on failure (the caller logs it);
        the camera then stays inert: no picture, profile unknown."""
        ros = _ros_interfaces()
        node = self._node_factory(NODE_NAME, use_global_arguments=False)
        try:
            executor = self._executor_factory()
            executor.add_node(node)
            node.create_subscription(ros.String, scene_provenance.PROFILE_TOPIC,
                                     self._on_statement, ros.latched_qos)
            node.create_subscription(ros.String, STATE_TOPIC, self._on_state, ros.latched_qos)
        except Exception:
            try:
                node.destroy_node()
            except Exception:  # noqa: BLE001 — the original failure is the one to report
                pass
            raise
        with self._lock:
            self._ros, self._node, self._executor = ros, node, executor
        _start_thread(self._spin_loop, 'studio-exec')

    def shutdown(self):
        """Stop the spin loop, shut the executor down, destroy the node.
        Idempotent; never raises."""
        with self._lock:
            self._stopping = True
            node, executor = self._node, self._executor
            self._node = self._executor = None
            self._image_sub = None
            self._msg = None
            self._decoded = (None, None)
        if executor is not None:
            try:
                executor.shutdown()
            except Exception:  # noqa: BLE001 — shutdown must never raise
                pass
        if node is not None:
            try:
                node.destroy_node()
            except Exception:  # noqa: BLE001
                pass

    def _spin_loop(self):
        executor = self._executor
        logged = False
        while not self._stopping:
            try:
                executor.spin_once(timeout_sec=SPIN_TIMEOUT_S)
            except self._ros.ExternalShutdownException:
                return
            except Exception as e:  # noqa: BLE001 — logged once, then retried
                # Once the context is down every spin_once raises RCLError
                # („context is not valid"): the environment stop, never an
                # error to log and retry (ros_shutdown).
                if self._stopping or ros_shutdown.ended_by_shutdown(
                        e, getattr(self._ros, 'context_ok', lambda: True)):
                    return
                if not logged:
                    logged = True
                    self._log_error(f'studio camera executor failed: {e!r}')
                self._sleep(SPIN_TIMEOUT_S)
                continue
            self._release_if_idle()
            self._watch_owner()

    def _log_error(self, text):
        node = self._node
        if node is not None:
            try:
                node.get_logger().error(text)
            except Exception:  # noqa: BLE001
                pass

    # ── the picture ──────────────────────────────────────────────────────────

    def hold(self):
        """Keep the picture subscribed until the matching ``release()``."""
        with self._lock:
            if self._node is None:
                return
            self._holds += 1
            self._ensure_subscribed_locked()

    def release(self):
        """End one ``hold()``; the picture then follows the idle rule, counted
        from now."""
        with self._lock:
            if self._holds > 0:
                self._holds -= 1
                if self._holds == 0:
                    self._last_request = self._clock()

    def latest_frame(self, max_age_s, wait_s=FIRST_FRAME_WAIT_S):
        """``(bgr, age_s)`` of the newest picture, or None (no camera, no
        frame within the first-frame wait, older than ``max_age_s``, not
        decodable). The frame is shared: never write into it."""
        with self._lock:
            if self._node is None or not self._ensure_subscribed_locked():
                return None
            self._last_request = self._clock()
            deadline = self._subscribed_at + wait_s
        while True:
            with self._lock:
                if self._image_sub is None:
                    return None
                if self._msg is not None:
                    msg, seq, arrival = self._msg, self._msg_seq, self._msg_arrival
                    break
                self._last_request = self._clock()
            remaining = deadline - self._clock()
            if remaining <= 0:
                return None
            self._sleep(min(WAIT_POLL_S, remaining))
        age = self._clock() - arrival
        if age > max_age_s:
            return None
        frame = self._decode(seq, msg)
        return None if frame is None else (frame, age)

    def frame_age(self):
        """Seconds since the newest picture arrived, or None."""
        with self._lock:
            if self._msg is None:
                return None
            return self._clock() - self._msg_arrival

    def _decode(self, seq, msg):
        with self._decode_lock:
            cached_seq, frame = self._decoded
            if cached_seq == seq:
                return frame
            try:
                frame = _decode_jpeg(msg.data)
            except Exception:  # noqa: BLE001 — a frame that does not decode is no frame
                frame = None
            if frame is not None:
                frame.flags.writeable = False
            self._decoded = (seq, frame)
            return frame

    def _ensure_subscribed_locked(self):
        """True when the picture is subscribed (now or already)."""
        if self._image_sub is not None:
            return True
        self._image_gen += 1
        try:
            self._image_sub = self._node.create_subscription(
                self._ros.CompressedImage, STUDIO_TOPIC,
                functools.partial(self._on_image, self._image_gen), self._ros.image_qos)
        except Exception as e:  # noqa: BLE001 — no picture, never a raise
            self._log_error(f'studio picture not subscribed: {e!r}')
            return False
        self._subscribed_at = self._last_request = self._clock()
        self._msg = None
        return True

    def _release_if_idle(self):
        """Unsubscribe the picture once nobody holds it and the last request
        is ``IDLE_RELEASE_S`` old (run by the spin thread between spins)."""
        with self._lock:
            sub, node = self._image_sub, self._node
            if sub is None or self._holds > 0:
                return
            if self._clock() - self._last_request < IDLE_RELEASE_S:
                return
            self._image_sub = None
            self._msg = None
            self._decoded = (None, None)    # a full-size frame is not kept for nobody
        try:
            node.destroy_subscription(sub)
        except Exception as e:  # noqa: BLE001
            self._log_error(f'studio picture not unsubscribed: {e!r}')

    def _on_image(self, gen, msg):
        with self._lock:
            if gen != self._image_gen or self._image_sub is None:
                return      # a late message of an ended subscription
            self._msg = msg
            self._msg_seq += 1
            self._msg_arrival = self._clock()

    # ── the statement and the camera state ──────────────────────────────────

    def _on_statement(self, msg):
        profile = _statement_profile(getattr(msg, 'data', None))
        with self._lock:
            self._profile = profile

    def _on_state(self, msg):
        state = _json_object(getattr(msg, 'data', None))
        if state is None:
            return
        with self._lock:
            self._state = state
            self._state_seq += 1
            self._state_at = self._clock()
            if state.get('profile') == PROFILE_TOWER:
                self._tower = _tower_ids(state)

    def _owned_locked(self):
        """True when the latest state has its owner behind it: it came within
        ``STATE_STALE_S``, and the picture has a publisher that stated the
        camera since it (re)appeared (or the publishers were never counted).
        A returning owner reads ``closed`` until its next state message, which
        both owners send at least every ``OWNER_STATE_RESEND_S``: the latched
        state can arrive before discovery shows the studio publisher, and the
        bound holds only while that cadence does."""
        if self._state_at is None or self._clock() - self._state_at > STATE_STALE_S:
            return False
        if self._publishers is None:
            return True
        return self._publishers > 0 and self._state_seq > self._state_seq_at_owner

    def _watch_owner(self):
        """Count the studio picture's publishers, then tell the listeners when
        what ``camera_state()`` reads has changed (run by the spin thread
        between spins; a listener never stops the loop)."""
        count_publishers = getattr(self._node, 'count_publishers', None)
        count = None
        if callable(count_publishers):
            try:
                count = int(count_publishers(STUDIO_TOPIC))
            except Exception:  # noqa: BLE001 — an unreadable graph changes nothing
                count = None
        with self._lock:
            if count is not None:
                if count > 0 and self._publishers == 0:
                    # A new owner: the latched state it inherited is the old one's.
                    self._state_seq_at_owner = self._state_seq
                self._publishers = count
            reads = None
            if self._state is not None:
                reads = self._state.get('state') if self._owned_locked() else 'closed'
            listeners = list(self._listeners) if reads != self._told else []
            self._told = reads
        for listener in listeners:
            try:
                listener()
            except Exception as e:  # noqa: BLE001 — logged once, never into the spin loop
                if not self._listener_logged:
                    self._listener_logged = True
                    self._log_error(f'studio camera state listener failed: {e!r}')

    def add_state_listener(self, listener):
        """Call ``listener()`` (on the spin thread) whenever what
        ``camera_state()`` reads changes."""
        with self._lock:
            self._listeners.append(listener)

    def profile(self):
        """``'tower_v1'`` or ``'legacy'`` as the arm container states it;
        None while there is no statement or the latest cannot be read."""
        with self._lock:
            return self._profile

    def provider(self):
        """The recorder's scene-camera provider (``scene_provenance``)."""
        with self._lock:
            profile, (profile_id, platform) = self._profile, self._tower
        if profile is None:
            return dict(_UNKNOWN)
        if profile != PROFILE_TOWER:
            return {'profile': profile, 'profile_id': None, 'platform': None}
        return {'profile': profile, 'profile_id': profile_id, 'platform': platform}

    def camera_state(self):
        """A copy of the latest camera state, or None; its ``state`` reads
        ``closed`` while no owner stands behind it (``_owned_locked``)."""
        with self._lock:
            if self._state is None:
                return None
            state = dict(self._state)
            if not self._owned_locked():
                state['state'] = 'closed'
            return state
