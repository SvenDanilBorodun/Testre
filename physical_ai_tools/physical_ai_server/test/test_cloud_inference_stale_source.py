# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Cloud-Inferenz stops driving from a stale camera or arm (owner decision 2026-12-13, Rule §2).

The whole chain on injected time: the REAL Communicator (loaded by
``test_communicator_source_counters``'s stub loader) receives every message through its real
subscription callbacks, and the REAL cloud tick (exec'd from the node's AST by
``test_cloud_inference_node``) reads its arrival bookkeeping. The cloud answers every observation
after ``RTT_S``. A discrete-event ``Rig`` delivers each camera at 30 Hz and the follower at 100 Hz
and fires the 'inference' timer at the fps, with the disturbances of ``Rig``'s docstring: a source
falls silent, re-sends its last frame under its old stamp (usb_cam 0.8.1's interrupted read), keeps
its picture under fresh stamps, or comes back from a restart with stamps that step back; the timer's
default group is busy (no tick, the sensor thread keeps delivering); the whole process stalls
(nothing runs; afterwards the last ``SENSOR_QOS_DEPTH`` messages of each source arrive in one burst,
optionally only after the first two ticks have run).
"""

from __future__ import annotations

import heapq
import math
import threading
import time
import types

import cv2
import numpy as np
import pytest

import test_cloud_inference_node as base
import test_communicator_source_counters as tcs

CLOCK = base.CLOCK
FPS = 30.0
CAM_HZ = 30.0
FOLLOWER_HZ = 100.0
RTT_S = 0.1
EPOCH = 1_700_000_000.0
DEPTH = tcs.COMM.SENSOR_QOS_DEPTH          # the subscriptions' KEEP_LAST depth
CAMS = ('gripper', 'scene')
SENTENCE = {                                # what the page shows (end_text_de), verbatim
    'gripper': 'Cloud-Inferenz beendet: Die Greifer-Kamera sendet keine Bilder mehr. '
               'Prüfe das Kabel der Kamera und starte die Inferenz neu.',
    'scene': 'Cloud-Inferenz beendet: Die Szenen-Kamera sendet keine Bilder mehr. '
             'Prüfe das Kabel der Kamera und starte die Inferenz neu.',
    'follower': 'Cloud-Inferenz beendet: Der Follower-Arm sendet keine Daten mehr. '
                'Prüfe Kabel und Stromversorgung des Follower-Arms und starte die Inferenz neu.',
}


def _jpegs(n=8):
    out = []
    for k in range(n):
        img = (np.random.default_rng(100 + k).random((480, 640, 3)) * 255).astype(np.uint8)
        ok, enc = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        assert ok
        out.append(enc.tobytes())
    return out


JPEGS = _jpegs()


def _header(stamp_s):
    sec = math.floor(stamp_s)
    nsec = min(999_999_999, int(round((stamp_s - sec) * 1e9)))
    return types.SimpleNamespace(stamp=types.SimpleNamespace(sec=int(sec), nanosec=nsec))


class CamMsg:
    def __init__(self, data, stamp_s):
        self.data = data
        self.header = _header(stamp_s)
        self.format = 'jpeg'


class FollowerMsg:
    def __init__(self, positions, stamp_s):
        self.positions = list(positions)
        self.header = _header(stamp_s)


class TimedLog(base.Log):
    """The node's logger, with each line's time (what a ROS log line is stamped with)."""

    def __init__(self):
        super().__init__()
        self.times = []

    def _add(self, level, m):
        self.times.append(CLOCK.t)
        super()._add(level, m)


def _real_communicator(cams):
    params = {'camera_topic_list': [f'{c}:/{c}/image_raw/compressed' for c in cams],
              'joint_topic_list': ['follower:/joint_states', 'leader:/leader/joint_trajectory'],
              'rosbag_extra_topic_list': []}
    comm = tcs.COMM.Communicator(node=tcs._Node(), operation_mode='collection', params=params)
    comm.actions, comm.statuses = [], []
    comm.publish_action = lambda joint_msg_datas: comm.actions.append((CLOCK.t, joint_msg_datas))
    comm.publish_status = lambda status: comm.statuses.append(status)
    comm.get_publisher_msg_types = lambda: {'leader': 'JointTrajectory'}
    return comm


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    CLOCK.t = 1000.0
    base.FakeCloudClient.instances = []
    base.FakeCloudClient.raise_on_init = None
    base.FakeDataManager.instances = []
    contract = types.SimpleNamespace(**{k: getattr(base.cloud_contract, k) for k in dir(base.cloud_contract)
                                        if not k.startswith('__')})
    contract.ACTIVE_MARKER_PATH = str(tmp_path / 'edubotics-cloud-inference.active')
    monkeypatch.setitem(base.NS, 'cloud_contract', contract)
    # The real Communicator and the exec'd node read ONE clock.
    monkeypatch.setattr(tcs.COMM, 'time', types.SimpleNamespace(
        monotonic=CLOCK.monotonic, time=CLOCK.monotonic, perf_counter=CLOCK.monotonic))
    yield


class Rig:
    """A robot on injected time: the real Communicator, the real cloud tick, a cloud answering
    every observation after ``RTT_S``.

    ``silent[source] = (t0, t1)`` mutes a source ('gripper', 'scene', ..., 'follower') in [t0, t1);
    ``resend[source] = (t0, t1)`` makes it re-send its last message under its old stamp there;
    ``frozen_picture[cam] = (t0, t1)`` gives a camera new stamps but the same JPEG bytes;
    ``stamp_offset[source] = (t0, s)`` shifts its stamps by ``s`` from t0 on (a restarted publisher);
    ``block(t0, t1)``: no tick runs (the default group is busy), the sensor thread delivers on;
    ``block(t0, t1, stall=True)``: nothing runs at all; every message sent meanwhile waits in DDS
    and the last DEPTH of each source arrive in one burst when the process runs again — before the
    first tick, or with ``race=True`` only after the first two ticks (rcl fires a timer that missed
    periods once, late, and then at its next grid point, here 0.6 ms later).

    A grid tick inside a block is dropped; the block's end fires one late tick, as rcl does."""

    def __init__(self, cams=CAMS, policy_cams=CAMS, limits=None):
        self.node = base.Node(cams=cams)
        self.node.log = TimedLog()
        self.comm = _real_communicator(cams)
        self.node.communicator = self.comm
        self.cams = cams
        self.policy = dict(base.POLICY, expected_cameras=list(policy_cams),
                           image_shapes={c: [3, 480, 640] for c in policy_cams})
        self.limits = dict(base.LIMITS, **(limits or {}))
        self.silent, self.resend, self.frozen_picture, self.stamp_offset = {}, {}, {}, {}
        self.blocks = []                    # (t0, t1, stall, burst_at)
        self.offer_times = []
        self.answered = set()
        self.ended_at = None
        self.tick_times = []
        self.handed = {}                    # source -> the times its callback ran
        self._last = {}                     # source -> its last delivered message
        self._n = {}                        # source -> messages made
        self._pending = []                  # a stall's (source, msg), in sending order
        self._events = []
        self._seq = 0

    # ── wiring ──
    def start(self):
        r = base.start(self.node, info=base.task(fps=FPS))
        assert r.success, r.message
        self.client = base.client()
        self.client.ready = (self.policy, self.limits)
        t = CLOCK.t
        for k, name in enumerate(self.cams):
            self._push(t + 0.001 + k * 0.004, 'deliver', name)
        self._push(t + 0.0005, 'deliver', 'follower')
        self._push(t + 1.0 / FPS, 'grid', None)
        return self

    def block(self, t0, t1, stall=False, race=False):
        burst_at = t1 + (0.002 if race else 0.0)
        self.blocks.append((t0, t1, stall, burst_at))
        self._push(t1 + 0.0004, 'once', None)
        if race:
            self._push(t1 + 0.0010, 'once', None)
        if stall:
            self._push(burst_at, 'burst', None)

    def _push(self, t, kind, source):
        self._seq += 1
        heapq.heappush(self._events, (t, self._seq, kind, source))

    @staticmethod
    def _within(window, t):
        return window is not None and window[0] <= t < window[1]

    def _blocked(self, t):
        return any(t0 <= t < t1 for t0, t1, _, _ in self.blocks)

    def _queued(self, t):
        return any(stall and t0 <= t < burst_at for t0, _, stall, burst_at in self.blocks)

    def _make(self, source, t):
        n = self._n.get(source, 0)
        self._n[source] = n + 1
        t0, offset = self.stamp_offset.get(source, (math.inf, 0.0))
        stamp = EPOCH + t + (offset if t >= t0 else 0.0)
        if source == 'follower':
            return FollowerMsg([0.1 * i for i in range(6)], stamp)
        data = JPEGS[0] if self._within(self.frozen_picture.get(source), t) else JPEGS[n % len(JPEGS)]
        return CamMsg(data, stamp)

    def _hand(self, source, msg):
        """The subscription callback, as the sensor thread runs it."""
        self._last[source] = msg
        self.handed.setdefault(source, []).append(CLOCK.t)
        if source == 'follower':
            self.comm._follower_callback('follower', msg)
        else:
            self.comm._camera_callback(source, msg)

    def _deliver(self, source, t):
        if self._within(self.silent.get(source), t):
            return
        if self._within(self.resend.get(source), t) and source in self._last:
            msg = self._last[source]                           # the old frame under its old stamp
        else:
            msg = self._make(source, t)
        if self._queued(t):
            self._pending.append((source, msg))                # waits in DDS, nobody runs
            return
        self._hand(source, msg)

    def _burst(self):
        by_source = {}
        for source, msg in self._pending:
            by_source.setdefault(source, []).append(msg)
        self._pending = []
        for source, msgs in by_source.items():
            for msg in msgs[-DEPTH:]:                           # KEEP_LAST depth
                self._hand(source, msg)

    def _tick(self):
        c = self.client
        for (_, seq, obs_e), sent in zip(c.offers, self.offer_times):
            if seq not in self.answered and CLOCK.t - sent >= RTT_S - 1e-9:
                self.answered.add(seq)
                c.chunks.append((seq, obs_e, base.chunk(obs_e, n=self.limits['actions_per_chunk'])))
        before = len(c.offers)
        self.tick_times.append(CLOCK.t)
        self.node._cloud_inference_tick()
        self.offer_times.extend([CLOCK.t] * (len(c.offers) - before))
        if self.node._cloud_run is None:
            self.ended_at = CLOCK.t

    def run_until(self, t_end):
        while self._events and self._events[0][0] <= t_end and self.ended_at is None:
            t, _, kind, source = heapq.heappop(self._events)
            CLOCK.t = t
            if kind == 'deliver':
                self._deliver(source, t)
                period = 1.0 / (FOLLOWER_HZ if source == 'follower' else CAM_HZ)
                self._push(t + period, 'deliver', source)
            elif kind == 'burst':
                self._burst()
            elif kind == 'once':
                self._tick()
            else:                                               # 'grid'
                self._push(t + 1.0 / FPS, 'grid', None)
                if not self._blocked(t):
                    self._tick()
        if self.ended_at is None:
            CLOCK.t = t_end
        return self

    def _counter(self, source, key):
        sid = 'follower:follower' if source == 'follower' else f'camera:{source}'
        return {c['id']: c for c in self.comm.source_counters()}[sid][key]

    def last_arrival(self, source):
        return self._counter(source, 'last_mono')

    def last_new_arrival(self, source):
        return self._counter(source, 'new_mono')

    def first_arrival_after(self, source, t):
        return min(x for x in self.handed[source] if x >= t)

    def offers_in(self, t0, t1):
        return [t for t in self.offer_times if t0 < t <= t1]

    def actions_in(self, t0, t1):
        return [t for t, _ in self.comm.actions if t0 < t <= t1]

    def log(self, needle):
        return [m for _, m in self.node.log.lines if needle in m]

    def log_time(self, needle):
        """When the first log line holding ``needle`` was written (the ROS log stamp)."""
        return next(t for t, (_, m) in zip(self.node.log.times, self.node.log.lines) if needle in m)


def _running(**kw):
    CLOCK.t = 1000.0
    rig = Rig(**kw).start()
    rig.run_until(CLOCK.t + 1.0)                    # loading → ready → steady state
    assert rig.node._cloud_run is not None and rig.node._cloud_run.schedule.last_adopt is not None
    assert len(rig.offer_times) >= 4
    return rig


def _still_running(rig, t0, t1):
    """No end, and the robot kept observing and acting in every second of [t0, t1]."""
    assert rig.ended_at is None and rig.node._cloud_run is not None
    t = t0
    while t + 1.0 <= t1 + 1e-9:
        assert len(rig.offers_in(t, t + 1.0)) >= 4, (t - t0, rig.offer_times[-5:])
        assert len(rig.actions_in(t, t + 1.0)) >= 25, t - t0
        t += 1.0


# ── a source that stops: no new observation after 0.5 s, the end after 2 s ──

@pytest.mark.parametrize('source', ['gripper', 'scene', 'follower'])
def test_a_stopped_source_gets_no_new_observation_and_ends_the_run(source):
    rig = _running()
    t_stop = CLOCK.t
    rig.silent[source] = (t_stop, math.inf)            # the USB cable is pulled
    rig.run_until(t_stop + 3.0)
    last = rig.last_arrival(source)
    period = 1.0 / (FOLLOWER_HZ if source == 'follower' else CAM_HZ)
    assert last is not None and t_stop - period - 1e-6 <= last <= t_stop
    # 1. no observation from data older than 0.5 s
    assert rig.offers_in(last + 0.5, t_stop + 3.0) == []
    # 2. silent 2 s: the run ends like „Stoppen“, within one tick of the 2 s
    assert rig.ended_at is not None
    assert 2.0 <= rig.ended_at - last <= 2.0 + 1.0 / FPS + 1e-6
    assert base.end_status(rig.node) == SENTENCE[source]
    assert base._state(rig.node)['end_text_de'] == SENTENCE[source]
    assert rig.client.closed[0][0] == 'robot_error'
    # the arm holds its last pose: nothing published or offered in the ending tick or after it
    assert [t for t, _ in rig.comm.actions if t >= rig.ended_at] == []
    assert [t for t in rig.offer_times if t >= rig.ended_at] == []
    kind = 'follower' if source == 'follower' else 'camera'
    assert rig.log(f"Cloud inference ended: {kind} '{source}' sent no new message for 2 s")
    assert rig.log(f"Cloud inference: no new observation, {kind} '{source}' sent no new message for 0.5 s")
    assert rig.log('Cloud inference ended (robot_error)')
    # on injected time the two log lines are exactly 45 ticks (1.5 s) apart, both counted from the
    # same last message (the rig's bar, rows C1/C2, is 1.45-1.60 s: tick quantisation and jitter)
    apart = rig.log_time('Cloud inference ended:') - rig.log_time('no new observation')
    assert abs(apart - 1.5) <= 1e-6, apart


def test_a_camera_that_stopped_while_the_gpu_loaded_ends_the_run_2_s_after_ready():
    """A source counts from the run's START: a camera that delivered after the start and fell
    silent before the cloud answered ready has stopped; the 2 s are counted from the first tick
    that judges (ready), since nothing before it was watched on time."""
    CLOCK.t = 1000.0
    rig = Rig().start()
    rig.client.ready = None                          # the GPU is still loading
    rig.silent['gripper'] = (CLOCK.t + 0.5, math.inf)
    rig.run_until(CLOCK.t + 3.0)
    assert rig.ended_at is None
    last = rig.last_new_arrival('gripper')
    assert rig.node._cloud_run.started < last < CLOCK.t - 2.0
    rig.client.ready = (rig.policy, rig.limits)
    t_set = CLOCK.t
    rig.run_until(CLOCK.t + 3.0)
    t_ready = min(t for t in rig.tick_times if t > t_set)
    assert rig.ended_at is not None
    assert 2.0 <= rig.ended_at - t_ready <= 2.0 + 1.0 / FPS + 1e-6
    assert base.end_status(rig.node) == SENTENCE['gripper']
    assert rig.offer_times == []                     # never observed from the old picture


def test_a_camera_silent_0_4_s_changes_nothing():
    healthy = _running()
    t_s = CLOCK.t
    healthy.run_until(t_s + 3.0)
    quiet = _running()
    assert CLOCK.t == t_s
    quiet.silent['gripper'] = (t_s, t_s + 0.4)
    quiet.run_until(t_s + 3.0)
    assert quiet.offer_times == healthy.offer_times
    assert [t for t, _ in quiet.comm.actions] == [t for t, _ in healthy.comm.actions]
    assert quiet.ended_at is None and not quiet.log('no new observation')


@pytest.mark.parametrize('silence_s', [0.6, 1.5])
def test_a_camera_back_before_2_s_resumes_the_observations(silence_s):
    rig = _running()
    t_s = CLOCK.t
    rig.silent['gripper'] = (t_s, t_s + silence_s)
    rig.run_until(t_s + silence_s + 3.0)
    last = max(x for x in rig.handed['gripper'] if x < t_s)
    back = rig.first_arrival_after('gripper', t_s + silence_s)
    assert rig.offers_in(last + 0.5, back) == []                         # none from the old picture
    assert rig.actions_in(last + 0.5, back)                               # what was adopted drains
    assert rig.offers_in(back, back + 1.0 / FPS + 1e-9)                   # the next tick observes
    _still_running(rig, back + 0.5, back + 2.5)
    assert len(rig.log('no new observation')) == 1 and len(rig.log('observations resume')) == 1


def test_what_was_adopted_drains_then_the_arm_holds():
    """A server's ready.limits may tighten the blind cap (here 20 actions): the queue empties
    before the 2 s end, and the arm then holds (nothing is published) until the camera is back."""
    rig = _running(limits={'actions_per_chunk': 20})
    t_s = CLOCK.t
    rig.silent['gripper'] = (t_s, t_s + 1.9)
    rig.run_until(t_s + 5.0)
    last = max(x for x in rig.handed['gripper'] if x < t_s)
    back = rig.first_arrival_after('gripper', t_s + 1.9)
    assert back - last < 2.0
    last_offer = max(rig.offers_in(0, last + 0.5))
    adopted = last_offer + RTT_S
    drained = rig.actions_in(adopted - 1e-6, back)
    assert 0 < len(drained) <= 20                                         # the blind cap
    assert back - max(drained) >= 0.25                                    # then the hold
    _still_running(rig, back + 0.5, back + 2.5)


def test_an_unused_camera_that_stops_changes_nothing():
    rig = _running(cams=('gripper', 'scene', 'wrist'), policy_cams=('gripper', 'scene'))
    t_s = CLOCK.t
    rig.silent['wrist'] = (t_s, math.inf)
    rig.run_until(t_s + 6.0)
    _still_running(rig, t_s, t_s + 6.0)
    assert not rig.log('no new observation')


@pytest.mark.parametrize('source', ['gripper', 'follower'])
def test_a_source_resending_its_last_message_under_the_old_stamp_has_stopped(source):
    """usb_cam 0.8.1 re-sends its last frame under its old stamp after an interrupted or empty
    read: messages keep arriving, none is new (owner decision item 3)."""
    rig = _running()
    t_s = CLOCK.t
    rig.resend[source] = (t_s, math.inf)
    rig.run_until(t_s + 3.0)
    new = max(x for x in rig.handed[source] if x < t_s)              # the last NEW message
    assert rig.offers_in(new + 0.5, math.inf) == []
    assert rig.ended_at is not None and 2.0 <= rig.ended_at - new <= 2.0 + 1.0 / FPS + 1e-6
    assert base.end_status(rig.node) == SENTENCE[source]
    assert [t for t, _ in rig.comm.actions if t >= rig.ended_at] == []
    assert rig.last_new_arrival(source) == new
    assert rig.last_arrival(source) >= rig.ended_at - 1.0 / CAM_HZ - 1e-6   # it kept arriving


def test_a_frozen_picture_under_new_stamps_only_warns(capsys):
    """A still scene, or a driver re-emitting its buffer under fresh stamps: new messages, the same
    JPEG bytes. Warn only (owner decision item 3), as local inference and recording do."""
    rig = _running()
    t_s = CLOCK.t
    rig.frozen_picture['gripper'] = (t_s, math.inf)
    rig.run_until(t_s + 7.0)
    _still_running(rig, t_s, t_s + 7.0)
    out = capsys.readouterr()
    lines = [ln for ln in (out.out + out.err).splitlines() if 'liefert seit über 5s dasselbe Bild' in ln]
    assert len(lines) == 1 and 'Kamera "gripper"' in lines[0]
    assert base._state(rig.node)['stale_camera'] == 'gripper'


# ── the end never fires on a source that is still delivering ─────────────────

def test_a_busy_default_group_never_ends_a_run_whose_sources_deliver():
    """The tick runs in the main node's default group; the subscriptions on the sensor node's own
    executor thread. A default-group callback busy 2.5 s holds the tick, never an arrival."""
    rig = _running()
    t_s = CLOCK.t
    rig.block(t_s, t_s + 2.5)
    rig.run_until(t_s + 6.0)
    assert rig.offers_in(t_s, t_s + 2.5) == [] and rig.actions_in(t_s, t_s + 2.5) == []
    hands = rig.handed['gripper']
    assert max(b - a for a, b in zip(hands, hands[1:])) < 1.5 / CAM_HZ   # delivered throughout
    assert rig.offers_in(t_s + 2.5, t_s + 2.75)                           # at the next cadence step
    _still_running(rig, t_s + 3.0, t_s + 6.0)


def test_a_cpu_bound_callback_on_another_thread_never_starves_the_arrivals(monkeypatch):
    """In real time and real threads: while one thread spins 2.2 s in pure Python (a default-group
    callback), the callback thread (the sensor executor's) still runs every frame; the interpreter
    hands it the GIL every switch interval. Measured on the build machine: gaps of at most 45 ms at
    30 Hz; the bound is SOURCE_FRESH_S (0.5 s), 11 times that."""
    monkeypatch.setattr(tcs.COMM, 'time', time)
    comm = _real_communicator(CAMS)
    stop, hands = threading.Event(), []

    def sensor_thread():
        k = 0
        while not stop.is_set():
            k += 1
            comm._camera_callback('gripper', CamMsg(JPEGS[k % len(JPEGS)], EPOCH + time.monotonic()))
            hands.append(time.monotonic())
            time.sleep(1.0 / CAM_HZ)

    thread = threading.Thread(target=sensor_thread, daemon=True)
    thread.start()
    try:
        t0 = time.monotonic()
        spins = 0
        while time.monotonic() - t0 < 2.2:
            spins += 1
        end = time.monotonic()
        new = {c['id']: c for c in comm.source_counters()}['camera:gripper']['new_mono']
    finally:
        stop.set()
        thread.join(timeout=5.0)
    gaps = [b - a for a, b in zip(hands, hands[1:]) if t0 <= a and b <= end]
    assert spins > 0 and gaps and max(gaps) < 0.5
    assert end - new < 0.5


def test_a_death_inside_a_busy_default_group_ends_two_on_time_seconds_later():
    """The span of a late tick is never silence, so the end waits for 2 s of on-time ticks after
    the group frees: later than a death seen on time, never earlier than 2 s after the last frame."""
    rig = _running()
    t_s = CLOCK.t
    rig.silent['gripper'] = (t_s, math.inf)
    rig.block(t_s, t_s + 2.5)
    rig.run_until(t_s + 6.0)
    last = rig.last_arrival('gripper')
    assert rig.ended_at is not None and rig.ended_at - last >= 2.0
    assert rig.ended_at <= t_s + 2.5 + 2.0 + 1.0 / FPS + 1e-6
    assert rig.offers_in(t_s, math.inf) == []
    assert base.end_status(rig.node) == SENTENCE['gripper']


def test_a_last_frame_inside_a_busy_default_group_leaves_only_the_rest_unseen():
    """The camera's last frame arrives in the middle of a 2.5 s busy default group: only the part
    of that late interval AFTER the frame is unseen, so the run ends 2 on-time seconds after the
    group frees, never later."""
    rig = _running()
    t_s = CLOCK.t
    rig.silent['gripper'] = (t_s + 1.0, math.inf)
    rig.block(t_s, t_s + 2.5)
    rig.run_until(t_s + 6.0)
    last = rig.last_arrival('gripper')
    assert t_s + 0.9 < last < t_s + 1.0
    assert rig.ended_at is not None
    assert 2.0 <= rig.ended_at - (t_s + 2.5004) <= 2.0 + 1.0 / FPS + 1e-6


@pytest.mark.parametrize('race', [False, True])
def test_a_process_stall_with_a_late_burst_never_ends_the_run(race):
    """Nothing runs for 2.5 s; every source's messages wait in DDS and arrive in one burst. With
    ``race`` the late tick and an on-time tick 0.6 ms after it both run before the burst."""
    rig = _running()
    t_s = CLOCK.t
    rig.block(t_s, t_s + 2.5, stall=True, race=race)
    rig.run_until(t_s + 6.0)
    burst = t_s + 2.5 + (0.002 if race else 0.0)
    for source in ('gripper', 'scene', 'follower'):
        assert not [x for x in rig.handed[source] if t_s <= x < burst], source     # nothing ran
        assert rig.handed[source].count(burst) == DEPTH, source                    # KEEP_LAST 32
    after = [t for t in rig.tick_times if t >= t_s]
    if race:      # the late tick and an on-time one ran on arrivals 2.5 s old, before the burst
        assert after[:2] == [t_s + 2.5004, t_s + 2.5010] and after[2] > burst
    else:
        assert after[0] > burst
    _still_running(rig, t_s + 3.0, t_s + 6.0)


@pytest.mark.parametrize('race', [False, True])
def test_a_stall_longer_than_the_stall_rule_ends_with_the_stall_sentence_never_blaming_a_source(race):
    """The whole process stands still 16 s (the request in flight is lost meanwhile). The first tick
    after it ends the run by the 15 s stall rule, as before 2.41.12 — with the stall sentence and
    the reason 'stall', never a camera that was delivering all along, even when that tick runs
    before the burst that waited in DDS (F-7 names only a source with nothing cached)."""
    rig = _running()
    t_s = CLOCK.t
    rig.answered = set(range(10 ** 5))               # the cloud answers nothing from here on
    rig.block(t_s, t_s + 16.0, stall=True, race=race)
    rig.run_until(t_s + 20.0)
    assert rig.ended_at == t_s + 16.0004             # the late tick
    assert rig.client.closed[0][0] == 'stall'
    assert base.end_status(rig.node) == base.cloud_texts_de.stall_de(15.0)


def test_a_camera_reopen_back_within_2_s_never_ends_the_run():
    """A camera reopened or its publisher restarted: silent 1.5 s, then frames again whose stamps
    restart 100 s lower (a new epoch offset). The subscription is the same; the stamps differ."""
    rig = _running()
    t_s = CLOCK.t
    rig.silent['scene'] = (t_s, t_s + 1.5)
    rig.stamp_offset['scene'] = (t_s + 1.5, -100.0)
    rig.run_until(t_s + 5.0)
    back = rig.first_arrival_after('scene', t_s + 1.5)
    _still_running(rig, back + 0.5, back + 3.5)
    assert rig.last_new_arrival('scene') > back
