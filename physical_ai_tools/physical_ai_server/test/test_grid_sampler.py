# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The one observation rule (release 2.41.6, SPEC-2.41.6 §3 and WP-3a).

``capture_timeline.observation_at(g, …)`` is LeRobot's rule: at a decision instant g, each
source's newest sample at or before g (a camera's frame by ``min(arrival, t + d)``, d the
upper median of its recent ``arrival − t``). ``GridSampler`` applies it at the recorder's slot
instants and inherits ``SlotSampler``'s schedule, catch-up, give-up, integrity and gap rules
unchanged. Inference applies it at its tick, where it is exactly each camera's newest
delivered frame (WP-2's ``get_latest_data``).

Every expectation below is written from the spec's text, never from the implementation: an
independent reference re-derives each decision on the snapshot the sampler was given.
"""

from __future__ import annotations

import ast
import inspect
import math
import random
from pathlib import Path

import pytest

from physical_ai_server.communication import capture_timeline as ct
import test_capture_timeline as tc
import test_communicator_source_counters as tcs
import test_inference_observation_rule as tior

REPO = Path(__file__).resolve().parents[3]
SMOKE = REPO / '.github' / 'scripts' / 'record_fsm_smoke.py'
GridSampler = ct.GridSampler
FPS = 30.0
T = 1.0 / FPS
WALL = 1_764_000_000.0

# ── generator G (SPEC-2.41.6 §3) ─────────────────────────────────────────────


def _g_camera(rng, dur, hz, name):
    """Exposure e_i = φ + i/f; read return a_i (60 ms pipeline, N(0, 1.5 ms) + Exp(0.5 ms));
    stamp = read return on the host's clock; arrival = a_i + 12 ms + Exp(3 ms), in order."""
    out, e0, pa, pr, i = [], rng.random() / hz, -1.0, -1.0, 0
    while True:
        e = e0 + i / hz
        if e > dur:
            return out
        a = max(pa + 1e-4, e + 0.060 + rng.gauss(0.0, 0.0015) + rng.expovariate(1 / 0.0005))
        pa = a
        r = max(pr + 1e-4, a + 0.012 + rng.expovariate(1 / 0.003))
        pr = r
        out.append({'src': name, 'i': i, 'e': e, 's': a + WALL, 'r': r})
        i += 1


def _g_joints(rng, dur, name, stamped):
    out, ph, pr, i = [], rng.random() / 100.0, -1.0, 0
    while True:
        tau = ph + i / 100.0
        if tau > dur:
            return out
        r = max(pr + 1e-5, tau + 0.001 + rng.expovariate(1 / 0.0005))
        pr = r
        out.append({'src': name, 'i': i, 'e': tau, 'r': r,
                    's': (tau + WALL - 7.5) if stamped else 0.0})
        i += 1


def _g_world(seed, dur, cams_hz):
    rng = random.Random(seed)
    cams = {n: _g_camera(rng, dur, hz, n) for n, hz in cams_hz.items()}
    events = [it for c in cams.values() for it in c]
    events += _g_joints(rng, dur, 'fol', True) + _g_joints(rng, dur, 'lea', False)
    events.sort(key=lambda x: x['r'])
    return list(cams), events


def _drive_g(seed, sampler_cls, cams_hz, dur=40.0, on_decision=None, on_inference=None):
    """The record tick (now_k = k/30 + N(0, 2 ms)) and an inference tick whose phase is drawn
    per tick (τ_k = (k−1)/30 + U(0, 1/30)) over the same histories, in time order."""
    names, events = _g_world(seed, dur, cams_hz)
    hist = {n: ct.SourceHistory(ct.CAMERA_HISTORY_LEN) for n in names}
    hist['fol'] = ct.SourceHistory(ct.JOINT_HISTORY_LEN)
    hist['lea'] = ct.SourceHistory(ct.JOINT_HISTORY_LEN)
    rng = random.Random(seed + 777)
    sampler = sampler_cls(FPS, names)
    ei, k = 0, 0
    while True:
        k += 1
        now = k * T + rng.gauss(0.0, 0.002)
        tau = (k - 1) * T + rng.random() * T
        if now > dur - 0.5:
            return sampler
        for target, kind in sorted(((tau, 'inf'), (now, 'rec'))):
            while ei < len(events) and events[ei]['r'] <= target:
                it = events[ei]
                ei += 1
                hist[it['src']].append(it['r'], it['s'], it)
            snap = ({n: hist[n].snapshot() for n in names}, hist['fol'].snapshot(), hist['lea'].snapshot())
            if kind == 'inf':
                if on_inference is not None and target >= 2.0:
                    on_inference(target, snap)
            else:
                out = sampler.decide_due(target, *snap)
                assert len(out) <= ct.SlotSampler.MAX_SLOTS_PER_TICK
                for d in out:
                    if on_decision is not None and d['g'] >= 2.0:
                        on_decision(d, snap)


# ── an independent reference, written from §3's text ──────────────────────────


def _ref_camera(items, g):
    xs = sorted([it[1] - it[2] for it in items if it[2] <= g][-60:])
    d = xs[len(xs) // 2] if len(xs) >= 5 else 0.0
    best = None
    for it in items:
        if min(it[1], it[2] + d) <= g and (best is None or it[0] > best[0]):
            best = it
    return best


def _ref_follower(items, g):
    best = None
    for it in items:
        if it[2] <= g and (best is None or it[0] > best[0]):
            best = it
    return best


def test_every_decision_is_the_observation_at_its_slot_instant():
    total = [0]
    for seed in range(8):
        last = {}

        def check(d, snap):
            g = d['g']
            total[0] += 1
            for name, items in snap[0].items():
                ref = _ref_camera(items, g)
                assert ref is not None
                if name in last and ref[0] < last[name][0]:
                    ref = last[name]           # never step back: the previous frame repeats
                assert d['cams'][name]['item'][0] == ref[0], (seed, g, name)
                last[name] = d['cams'][name]['item']
            ref_f = _ref_follower(snap[1], g)
            assert ref_f is not None and d['fol'][0] == ref_f[0]
            ref_l = ct._newest_le_backdated(snap[2], g, math.inf, 0.25)
            assert ref_l is not None and d['lea'] == ref_l

        _drive_g(seed, GridSampler, {'gripper': 30.0, 'scene': 29.97}, on_decision=check)
    assert total[0] > 8500                      # 8 seeds x ~1 120 slots after 2 s


# ── recording matches inference ───────────────────────────────────────────────


def _w1(a, b, n=400):
    a, b = sorted(a), sorted(b)
    qa = [a[min(len(a) - 1, int(i / n * len(a)))] for i in range(n)]
    qb = [b[min(len(b) - 1, int(i / n * len(b)))] for i in range(n)]
    return sum(abs(x - y) for x, y in zip(qa, qb)) / n


def _image_ages(sampler_cls, seeds=range(8)):
    rec, inf = [], []
    for seed in seeds:
        def on_rec(d, _snap):
            for v in d['cams'].values():
                rec.append(d['fol'][3]['e'] - v['item'][3]['e'])

        def on_inf(tau, snap):
            # Inference, modelled independently: each source's newest DELIVERED sample.
            cams, fol, _lea = snap
            if not fol or any(not items for items in cams.values()):
                return
            for items in cams.values():
                inf.append(fol[-1][3]['e'] - items[-1][3]['e'])

        _drive_g(seed, sampler_cls, {'gripper': 30.0, 'scene': 29.97},
                 on_decision=on_rec, on_inference=on_inf)
    return rec, inf


def test_recording_matches_inference_image_age():
    rec, inf = _image_ages(GridSampler)
    d_mean = sum(inf) / len(inf) - sum(rec) / len(rec)
    assert abs(d_mean) <= 0.005, d_mean
    assert _w1(rec, inf) <= 0.005


def test_the_slot_sampler_does_not_match_inference():
    # The control: today's phase rule records images ~13 ms fresher than inference sees them.
    rec, inf = _image_ages(ct.SlotSampler, seeds=range(2))
    assert sum(inf) / len(inf) - sum(rec) / len(rec) > 0.008


def test_a_slow_camera_never_duplicates_arm_labels():
    for seed in range(4):
        prev = []
        _drive_g(seed, GridSampler, {'scene': 25.0}, on_decision=lambda d, _s: prev.append(d))
        assert len(prev) > 1000
        for a, b in zip(prev, prev[1:]):
            assert a['fol'][0] != b['fol'][0]
            assert a['lea'][0] != b['lea'][0]
        reps = sum(1 for a, b in zip(prev, prev[1:])
                   if a['cams']['scene']['item'][0] == b['cams']['scene']['item'][0])
        assert reps > 0.1 * len(prev)          # the slow camera repeats its frame instead


# ── a stall: the smoke's own generators, the slot sampler's schedule ──────────


def _smoke_generators():
    ns = {'random': random}
    for node in ast.parse(SMOKE.read_text(encoding='utf-8')).body:
        if isinstance(node, ast.FunctionDef) and node.name in ('_camera_events', '_joint_events', '_stalled'):
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(SMOKE), 'exec'), ns)
    return ns


SMOKE_NS = _smoke_generators()


def _smoke_take(attempt, sampler_cls, stall_len, take_start=1.0, take_s=10.0, sim_end=12.5):
    """Driven like the smoke's slot_sampler_take (ticks k/30 + |N(0, 2 ms)|, one tick at the
    stall's end); returns (in-take lost, frames, largest decisions per call, the C5 warning)."""
    g = SMOKE_NS
    rnd = random.Random(1000 + attempt)
    stall = (6.0, 6.0 + stall_len) if stall_len else None
    wrap = (lambda evs: g['_stalled'](evs, *stall)) if stall else (lambda evs: evs)
    cams = {'gripper': wrap(g['_camera_events'](29.97, sim_end, phase=0.004, jit=0.003, rnd=rnd, offset=3.217)),
            'scene': wrap(g['_camera_events'](30.02, sim_end, phase=0.019, jit=0.003, rnd=rnd, offset=-41.5))}
    fol = wrap(g['_joint_events'](sim_end, rnd=rnd, stamped=True))
    lea = wrap(g['_joint_events'](sim_end, rnd=rnd, stamped=False))
    events = sorted([(a, n, s, c) for n, evs in cams.items() for a, s, c in evs]
                    + [(a, 'f', s, c) for a, s, c in fol] + [(a, 'l', 0.0, c) for a, _s, c in lea])
    hist = {n: ct.SourceHistory(ct.CAMERA_HISTORY_LEN) for n in cams}
    hist['f'] = ct.SourceHistory(ct.JOINT_HISTORY_LEN)
    hist['l'] = ct.SourceHistory(ct.JOINT_HISTORY_LEN)
    sampler = sampler_cls(FPS, list(cams))
    integrity = ct.TakeIntegrity(list(cams), FPS)
    integrity.reset(start_mono=take_start)
    ei, k, stall_ticked, recorded, most = 0, 0, False, 0, 0
    while True:
        k += 1
        now = k * T + abs(rnd.gauss(0.0, 0.002))
        if stall and stall[0] <= now < stall[1]:
            if stall_ticked:
                continue
            stall_ticked, now = True, stall[1] + 0.002
        if now > sim_end:
            break
        while ei < len(events) and events[ei][0] <= now:
            a, n, s, c = events[ei]
            hist[n].append(a, s, c)
            ei += 1
        out = sampler.decide_due(now, {n: hist[n].snapshot() for n in cams},
                                 hist['f'].snapshot(), hist['l'].snapshot())
        most = max(most, len(out))
        for d in out:
            if d['g'] < take_start or recorded >= int(round(take_s * FPS)):
                continue
            recorded += 1
            integrity.add(d)
    return integrity.lost, recorded, most, integrity.warning_de(1)


@pytest.mark.parametrize('stall_ms', [250, 300, 320, 350, 400])
def test_a_stall_loses_exactly_what_the_slot_sampler_loses(stall_ms):
    for attempt in range(1, 51):
        lost_g, frames_g, most_g, _w = _smoke_take(attempt, GridSampler, stall_ms / 1000.0)
        lost_s, _frames_s, most_s, _w = _smoke_take(attempt, ct.SlotSampler, stall_ms / 1000.0)
        assert lost_g == lost_s, (stall_ms, attempt, lost_g, lost_s)
        assert most_g <= ct.SlotSampler.MAX_SLOTS_PER_TICK
        assert most_s <= ct.SlotSampler.MAX_SLOTS_PER_TICK
        if stall_ms in (300, 320):
            assert lost_g == 0 and frames_g == 300, (stall_ms, attempt)


def test_the_warning_stays_silent_on_clean_takes():
    for attempt in range(1, 51):
        lost, frames, _most, warning = _smoke_take(attempt, GridSampler, 0.0)
        assert lost == 0 and frames == 300
        assert warning == '', (attempt, warning)


# ── structure and shape ───────────────────────────────────────────────────────


def test_grid_sampler_overrides_only_the_rule():
    tree = ast.parse(Path(ct.__file__).read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'GridSampler')
    assert [b.id for b in cls.bases if isinstance(b, ast.Name)] == ['SlotSampler']
    funcs = sorted(n.name for n in cls.body if isinstance(n, ast.FunctionDef))
    assert funcs == ['__init__', '_complete', '_decide']
    assigns = [n for n in cls.body if isinstance(n, ast.Assign)]
    assert len(assigns) == 1 and assigns[0].targets[0].id == 'RULE'
    assert ast.literal_eval(assigns[0].value) == 'grid'
    others = [n for n in cls.body if not isinstance(n, (ast.FunctionDef, ast.Assign))
              and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    assert others == []
    assert GridSampler.decide_due is ct.SlotSampler.decide_due
    for name in ('_ingest', '_cam_rate', 'slot_time', 'MARGIN_S', 'CATCHUP_MAX_S', 'MAX_SLOTS_PER_TICK',
                 'HYST', 'LEADER_BURST_FRAC'):
        assert getattr(GridSampler, name) is getattr(ct.SlotSampler, name)
    assert GridSampler.RULE == 'grid'
    assert list(inspect.signature(GridSampler.__init__).parameters) == ['self', 'fps', 'cameras',
                                                                        'leader_stamped']


def test_every_decision_has_the_slot_samplers_shape():
    keys = {'k', 'g', 'r', 'cams', 'fol', 'lea', 'gaps', 'timed_out', 'late', 'decided_at', 'lost_before'}
    seen = [0]

    def check(d, _snap):
        seen[0] += 1
        assert set(d) == keys
        assert d['r'] == d['g']
        for v in d['cams'].values():
            assert set(v) == {'item', 'repeat', 'skip', 'locked', 'rate', 'step'}
            assert v['locked'] is False

    _drive_g(0, GridSampler, {'gripper': 30.0, 'scene': 29.97}, dur=8.0, on_decision=check)
    assert seen[0] > 150


# ── the gap re-record and C5 under grid (test_capture_timeline.py's tests, repeated) ──


def _take(**kw):
    return tc._decisions_for_take(sampler=GridSampler, **kw)


def test_grid_clean_take_has_no_warning_and_no_gap():
    decisions, _s = _take()
    ti = tc._integrity(decisions, n=240)
    assert ti.frames == 240
    assert ti.lost == 0
    assert ti.repeats['scene'] == ti.skips['scene']
    assert ti.gap_source() is None
    assert ti.warning_de(3) == ''


def test_grid_a_camera_gap_of_0_3s_makes_a_redo_and_0_2s_does_not():
    decisions, _s = _take(cam_gap=(4.0, 4.3))
    ti = tc._integrity(decisions, n=240)
    assert ti.gap_source() == ('camera', 'scene')
    assert ti.max_gap_s['camera:scene'] >= 0.3
    decisions, _s = _take(cam_gap=(4.0, 4.2))
    ti = tc._integrity(decisions, n=240)
    assert ti.max_gap_s['camera:scene'] == pytest.approx(0.2 + 1 / 30, abs=0.01)
    assert ti.gap_source() is None


def test_grid_a_source_that_dies_before_the_end_shows_an_open_gap():
    decisions, _s = _take(cam_gap=(8.6, 99.0))
    ti = tc._integrity(decisions, n=240)
    assert ti.gap_source() == ('camera', 'scene')


def test_grid_a_real_leader_dropout_counts_and_a_server_stall_does_not():
    decisions, _s = _take(leader_gap=(5.0, 5.35))
    ti = tc._integrity(decisions, n=240)
    assert ti.gap_source() == ('leader', None)
    decisions, _s = _take(stall=(5.0, 5.35))
    ti = tc._integrity(decisions, n=240)
    assert ti.gap_source() is None, ti.as_log_dict()


def test_grid_gaps_are_clipped_to_the_take_start():
    decisions, _s = _take(cam_gap=(0.5, 1.2))
    ti = tc._integrity(decisions, start=1.15, n=200)
    assert ti.max_gap_s['camera:scene'] < 0.12
    assert ti.gap_source() is None


def test_grid_lost_slots_warn_in_german():
    decisions, s = _take(dur=12.0, stall=(5.0, 5.9))
    assert s.lost > 0
    ti = tc._integrity(decisions, n=300)
    assert ti.lost == s.lost
    text = ti.warning_de(4)
    assert text.startswith('Episode 4: Der Rechner kam nicht hinterher, ')
    assert f'{ti.lost} von {ti.frames + ti.lost} Bildern fehlen' in text


def test_grid_excess_repeats_warn_only_beyond_the_cameras_honest_rate():
    decisions, _s = _take(hz=25.0)
    ti = tc._integrity(decisions, n=240)
    assert ti.repeats['scene'] >= 35
    assert abs(ti.excess_repeats('scene')) < 3
    assert ti.warning_de(1) == ''


# ── the step (critic m1) ──────────────────────────────────────────────────────


def _sixty_hz_take(pause, force_step=None, seed=1):
    rng = random.Random(seed)
    hist = {'scene': ct.SourceHistory(ct.CAMERA_HISTORY_LEN), 'f': ct.SourceHistory(ct.JOINT_HISTORY_LEN),
            'l': ct.SourceHistory(ct.JOINT_HISTORY_LEN)}
    events = []
    t, i = 0.0031, 0
    while t < 12.5:
        if not (pause and (t % 0.3) < 0.05):          # pauses 50 ms every 0.3 s
            events.append((t + 0.015 + rng.random() * 0.001, 'scene', t + WALL, i))
            i += 1
        t += 1 / 60.0
    for j in range(1250):
        c = j / 100.0 + 0.0007
        events.append((c + 0.001, 'f', c + 5.0, j))
        events.append((c + 0.0012, 'l', 0.0, j))
    events.sort()
    sampler = GridSampler(FPS, ['scene'])
    ti = ct.TakeIntegrity(['scene'], FPS)
    ti.reset(start_mono=1.0)
    ei, steps = 0, set()
    for k in range(1, 380):
        now = k / 30.0 + 0.004
        while ei < len(events) and events[ei][0] <= now:
            a, n, s, c = events[ei]
            hist[n].append(a, s, c)
            ei += 1
        for d in sampler.decide_due(now, {'scene': hist['scene'].snapshot()}, hist['f'].snapshot(),
                                    hist['l'].snapshot()):
            if not 1.0 <= d['g'] < 11.0:
                continue
            steps.add(d['cams']['scene']['step'])
            if force_step is not None:
                d['cams']['scene']['step'] = force_step
            ti.add(d)
    return steps, ti


def test_a_camera_twice_the_fps_steps_by_two_and_its_repeats_warn():
    steps, ti = _sixty_hz_take(pause=True)
    assert steps == {2}
    assert ti.excess_repeats('scene') >= 20
    assert ti.warning_de(1).startswith('Episode 1: Die Szenen-Kamera hat zu wenige Bilder geliefert')
    _steps, forced = _sixty_hz_take(pause=True, force_step=1)
    assert forced.warning_de(1) == ''                  # step 1 would net the repeats away
    steps, clean = _sixty_hz_take(pause=False)
    assert steps == {2} and clean.warning_de(1) == ''


# ── the identity with inference (WP-2's Communicator) ────────────────────────


@pytest.mark.parametrize('mode,quantum,with_leader', [
    ('inference', 0.0, False), ('inference', 0.015625, False), ('collection', 0.0, True)])
def test_observation_at_now_is_what_inference_reads(mode, quantum, with_leader):
    calls = 0
    for seed in range(20):
        comm = tcs._comm(mode)
        delivered = set()
        for ev in tior.make_stream(seed, quantum, with_leader):
            tior.deliver(comm, ev)
            delivered.add(ev[2])
            if not set(tior.CAMERAS) | {'follower'} <= delivered:
                continue
            now = tcs._Clock.t
            obs = ct.observation_at(now, *comm.history_snapshots())
            cams, fol, _lea = comm.get_latest_data()
            calls += 1
            for name in tior.CAMERAS:
                assert obs['cams'][name][3] is cams[name], (seed, name)
            assert obs['fol'][3] is comm.follower_topic_msgs['follower']
            assert obs['fol'][3] is fol['follower']
            if with_leader and 'leader' in delivered:
                assert obs['lea'][3] is comm.leader_topic_msgs['leader']
    assert calls > 20 * 300


# ── observation_at's edges ───────────────────────────────────────────────────


def test_observation_at_without_a_leader_or_data_never_raises():
    assert ct.observation_at(1.0, {}, [], None) == {'cams': {}, 'fol': None, 'lea': None}
    assert ct.observation_at(1.0, {'a': []}, [], []) == {'cams': {'a': None}, 'fol': None, 'lea': None}
    item = (1, 0.5, 0.4, 'x')
    obs = ct.observation_at(1.0, {'a': [item]}, [item], None)
    assert obs == {'cams': {'a': item}, 'fol': item, 'lea': None}
    assert ct.observation_at(0.1, {'a': [item]}, [item], [item]) == {'cams': {'a': None}, 'fol': None,
                                                                    'lea': None}


def test_the_camera_key_uses_the_upper_median_delivery_delay():
    # Ten frames, each delivered 20 ms after its time, then one delivered 100 ms late.
    items = [(i + 1, i / 30 + 0.020, i / 30, i) for i in range(10)]
    assert ct._camera_delay(items, 1.0) == pytest.approx(0.020)
    assert ct._camera_delay(items[:4], 1.0) == 0.0          # below CAMERA_DELAY_MIN_ITEMS
    xs = [0.001 * n for n in range(1, 21)]
    many = [(n, n + x, float(n), n) for n, x in enumerate(xs, 1)]
    assert ct._camera_delay(many, 100.0) == pytest.approx(0.011)   # sorted(xs)[len // 2]
    late = items + [(11, 10 / 30 + 0.100, 10 / 30, 10)]
    g = 10 / 30 + 0.050                                      # after t + d, before its arrival
    assert ct.observation_at(g, {'c': late}, [], None)['cams']['c'][0] == 11
    assert ct._camera_key(late[-1], 0.020) == pytest.approx(10 / 30 + 0.020)
    assert ct._camera_key(late[0], 0.5) == late[0][1]              # never after the arrival
    assert ct.CAMERA_DELAY_ITEMS == 60 and ct.CAMERA_DELAY_MIN_ITEMS == 5


def test_a_stamped_leader_is_taken_by_its_own_time():
    leader = [(1, 0.10, 0.10, 'a'), (2, 0.30, 0.20, 'b')]   # 'b' arrives late, stamped 0.20
    obs = ct.observation_at(0.25, {}, [], leader, leader_stamped=True)
    assert obs['lea'][3] == 'b'
    sampler = GridSampler(FPS, [], leader_stamped=True)
    assert sampler.leader_stamped is True
    assert GridSampler(FPS, []).leader_stamped is False


def test_a_late_frame_never_makes_the_next_slot_step_back():
    """§3 R „never step back": a frame that arrived 300 ms late was chosen for slot k (its key
    used the small delay of the frames before it); then a run of late frames raises the camera's
    median delay, and at slot k+1 the rule's own choice is an OLDER frame. The decision repeats
    the frame already recorded instead of going back in time (found by the end-to-end verifier:
    removing the branch left every other test green)."""
    s = GridSampler(10.0, ['c'])
    s.t0 = 0.0                                                   # slot k at k * 0.1 s
    small = [(1, 0.505, 0.50, 'c1'), (2, 0.605, 0.60, 'c2'), (3, 0.705, 0.70, 'c3'),
             (4, 0.805, 0.80, 'c4'), (5, 0.955, 0.95, 'c5')]
    late = (6, 1.29, 0.99, 'x')                                  # captured 0.99, arrived 1.29
    run = [(7, 1.40, 1.05, 'c7'), (8, 1.41, 1.06, 'c8'), (9, 1.42, 1.07, 'c9'),
           (10, 1.43, 1.08, 'c10'), (11, 1.44, 1.09, 'c11')]   # each about 0.35 s late
    follower = [(1, 0.95, 0.95, 'f1'), (2, 1.09, 1.09, 'f2')]

    first = s._decide(10, 1.30, {'c': small + [late]}, follower, None)
    assert first['cams']['c']['item'][0] == 6                    # the late frame, chosen at g = 1.0
    assert first['cams']['c']['repeat'] is False

    history = small + [late] + run
    raw = ct.observation_at(1.1, {'c': history}, follower, None)
    assert raw['cams']['c'][0] == 5                              # the rule alone would step back

    second = s._decide(11, 1.50, {'c': history}, follower, None)
    assert second['cams']['c']['item'][0] == 6                   # the recorded frame is repeated
    assert second['cams']['c']['repeat'] is True
    assert second['cams']['c']['skip'] == 0
