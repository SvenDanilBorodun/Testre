# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Inference observes each camera's newest frame (release 2.41.6, SPEC-2.41.6 WP-2).

``Communicator.get_latest_data()`` returns a SNAPSHOT of each camera's newest delivered
message (and of the follower's and leader's), the observation rule LeRobot's own
loop uses and the recorder's ``grid`` rule applies at its slot instants. The old
two-camera pair picker walked back to an older pair whenever the two cameras' stamps
did not meet within its slop (72 % of calls with stamps 16.5 ms apart, P5).

The real Communicator is loaded through ``test_communicator_source_counters.py``'s stub
loader (ROS modules stubbed, a fake monotonic clock); deliveries go through the real
callbacks in arrival order.
"""

from __future__ import annotations

import math
import random
import types
from pathlib import Path

import test_communicator_source_counters as tcs

COMM = tcs.COMM
CAMERAS = ('gripper', 'scene')
CAM_OFFSET_S = {'gripper': 0.0, 'scene': 0.0165}
EPOCH = 1_700_000_000.0


class Msg:
    def __init__(self, stamp_s, label):
        sec = math.floor(stamp_s)
        nsec = int(round((stamp_s - sec) * 1e9))
        if nsec >= 1_000_000_000:
            sec, nsec = sec + 1, nsec - 1_000_000_000
        self.header = types.SimpleNamespace(stamp=types.SimpleNamespace(sec=int(sec), nanosec=nsec))
        self.label = label

    def __repr__(self):
        return f'Msg{self.label}'


def make_stream(seed, quantum=0.0, with_leader=False, frames=200):
    """Arrival-ordered events ``(arrival, kind, name, msg)``: two cameras at 30 Hz whose stamps are
    16.5 ms apart with seeded N(0, 2 ms) jitter (optionally quantised to ``quantum`` with a random
    grid phase), a 100 Hz follower and, optionally, a 100 Hz leader."""
    rng = random.Random(seed)
    phase = rng.random() * quantum if quantum else 0.0
    events = []
    for i in range(frames):
        for name in CAMERAS:
            cap = 1.0 + i / 30.0 + CAM_OFFSET_S[name]
            stamp = cap + rng.gauss(0.0, 0.002) + EPOCH
            if quantum:
                stamp = math.floor((stamp + phase) / quantum) * quantum
            events.append((cap + 0.020 + rng.random() * 0.002, 'cam', name, Msg(stamp, (name, i))))
    for j in range(int(frames / 30 * 100)):
        cap = 1.0 + j / 100.0
        events.append((cap + 0.001 + rng.random() * 0.001, 'fol', 'follower', Msg(cap + EPOCH, ('f', j))))
        if with_leader:
            events.append((cap + 0.0015 + rng.random() * 0.001, 'lea', 'leader', Msg(0.0, ('l', j))))
    events.sort(key=lambda e: e[0])
    return events


def deliver(comm, event):
    arrival, kind, name, msg = event
    tcs._Clock.t = arrival
    if kind == 'cam':
        comm._camera_callback(name, msg)
    elif kind == 'fol':
        comm._follower_callback(name, msg)
    else:
        comm._leader_callback(name, msg)


def _check_newest(mode, quantum, with_leader):
    calls = 0
    for seed in range(20):
        comm = tcs._comm(mode)
        last = {}
        for ev in make_stream(seed, quantum, with_leader):
            deliver(comm, ev)
            last[ev[2]] = ev[3]
            need = set(CAMERAS) | {'follower'} | ({'leader'} if with_leader else set())
            if not need <= set(last):
                continue
            cams, fol, lea = comm.get_latest_data()
            calls += 1
            for name in CAMERAS:
                assert cams[name] is last[name], (mode, quantum, seed, name)
            assert fol['follower'] is last['follower']
            if with_leader:
                assert lea['leader'] is last['leader']
            else:
                assert lea is None
    assert calls > 20 * 300


def test_get_latest_data_gives_each_cameras_newest_frame():
    _check_newest('inference', 0.0, False)


def test_quantised_stamps_change_nothing():
    _check_newest('inference', 0.015625, False)


def test_collection_mode_with_a_leader_gives_the_newest_of_every_source():
    _check_newest('collection', 0.0, True)


def _fed(mode='collection'):
    comm = tcs._comm(mode)
    for ev in make_stream(0, 0.0, mode == 'collection', frames=10):
        deliver(comm, ev)
    return comm


def test_the_returned_dicts_are_snapshots_of_the_live_dicts():
    comm = _fed('collection')
    cams, fol, lea = comm.get_latest_data()
    assert cams is not comm.camera_topic_msgs
    assert fol is not comm.follower_topic_msgs
    assert lea is not comm.leader_topic_msgs
    for got, live in ((cams, comm.camera_topic_msgs), (fol, comm.follower_topic_msgs),
                      (lea, comm.leader_topic_msgs)):
        assert set(got) == set(live)
        for key in live:
            assert got[key] is live[key]
    before = (dict(cams), dict(fol), dict(lea))
    comm.clear_latest_data()
    assert all(v is None for v in comm.camera_topic_msgs.values())
    assert (cams, fol, lea) == before
    assert all(v is not None for v in cams.values())


def test_the_none_contract_is_unchanged():
    comm = _fed('collection')
    comm.camera_topic_msgs['scene'] = None
    assert comm.get_latest_data() == (None, None, None)

    comm = _fed('collection')
    comm.follower_topic_msgs['follower'] = None
    cams, fol, lea = comm.get_latest_data()
    assert cams == comm.camera_topic_msgs and fol is None and lea is None

    comm = _fed('collection')
    comm.leader_topic_msgs['leader'] = None
    cams, fol, lea = comm.get_latest_data()
    assert cams == comm.camera_topic_msgs and fol == comm.follower_topic_msgs and lea is None

    comm = _fed('inference')
    cams, fol, lea = comm.get_latest_data()
    assert cams == comm.camera_topic_msgs and fol == comm.follower_topic_msgs and lea is None


def test_the_pair_picker_is_gone():
    # The names are built here so this file never matches the repository-wide grep.
    gone = ('_pick_synced' + '_camera_msgs', '_CAMERA_SYNC' + '_SLOP_NS', '_CAMERA_SYNC' + '_HISTORY',
            '_camera_recent' + '_msgs')
    src = Path(COMM.__file__).read_text(encoding='utf-8')
    for name in gone:
        assert name not in src, name
        assert not hasattr(COMM.Communicator, name), name
    comm = _fed('inference')
    for name in gone:
        assert not hasattr(comm, name), name
