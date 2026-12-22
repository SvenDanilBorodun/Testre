#!/usr/bin/env python3
"""Aufnahme 2.0 — record-FSM smoke test against the REAL LeRobot writer.

Runs INSIDE the built physical-ai-server image (docker-publish.yml::smoke-test,
with /opt/ros/jazzy and /root/ros2_ws sourced), so everything below is the
shipped code: DataManager, LeRobotDatasetWrapper, LeRobot's DatasetWriter and
its streaming h264 encoder (PyAV). No network: push_to_hub is False.

Each scenario drives DataManager.record() in real time with synthetic frames
and asserts what ends up ON DISK, which is the one thing the stub-based unit
tests cannot see: FINISH in the first warm-up, FINISH < 1 s into a run (Q3),
MOVE_TO_NEXT skipping the warm-up, „Verwerfen und beenden“ (Q4),
„Wiederholen“ and a collision discard with Zurücksetzen 0 (no discarded frame
kept; the next take starts without a real-time hole — the discarded take's
encoder is cancelled before it), one normal episode.
Round 5 adds: a take built by the slot sampler from synthetic timestamped
histories with burnt-in frame counters (two cameras off 30 Hz, jitter, a
300 ms process stall), a forced encoder frame drop detected through LeRobot's
PUBLIC warning (re-recorded twice, the third ends the session — C7), an old
client's multi-task MOVE_TO_NEXT in the first warm-up (no phantom count), the
source-gap re-record (two redos, the third kept), and the official discard's
duration. Round 6 adds a FINISH that lands while the official discard after
„Wiederholen“ holds the recorder lock: accepted at once (queued) and applied
at the release, ending the session with the discarded take dropped.
Release 2.41.6 adds the record rule: a take decided by GridSampler (the
default `grid` rule, the one inference uses) from the same streams and stall
as slot_sampler_take, every frame's follower and leader counter equal to the
rule's own expectation and the dataset stamped
meta/edubotics_record_rule.json; and a `grid` dataset that a `phase` session
refuses to resume in German without touching a file, while a `grid` session
resumes it.
Launch plan step 8 (2026-11-10) adds the environment stop: a child process
records under a real rclpy MultiThreadedExecutor set up exactly like the node's
main() (SIGINT to SIG_DFL before rclpy.init), is sent SIGINT (the launch's
first shutdown signal) or SIGTERM after 2 saved episodes with a third take
running, and finalizes through the node's own helper (recording_shutdown) in
its finally: LeRobot loads exactly the 2 episodes, the crash marker is gone, no
streaming temp file is left, and the next session resumes the dataset.
Exit code 0 = all scenarios passed.

Spec C, C4-05b: with EDUBOTICS_SMOKE_RUNTIME=native the same scenarios run on
the native app's compatibility runtime (native/tests/smokes runs it on the
native stack). Only the two shutdown scenarios change, since the native robot
tier gets no signal: shutdown_control_after_two_episodes (the parent sends
`shutdown` on the child's control channel) and
shutdown_parent_gone_after_two_episodes (the parent closes the channel, as
when the station is gone) start the child as the station starts the robot
tier, run today's child with the channel attached before rclpy.init(), and
check the same on disk. Without the variable nothing changes (the ROS images
of release/2.41 keep SIGINT and SIGTERM).

Robust on a slow or noisy runner by construction:
  * ticks are paced by DEADLINE on a monotonic 30 Hz schedule (a slow record()
    call eats into the next wait instead of stretching every period; a runner
    that falls more than one period behind re-anchors instead of bursting);
  * frame counts are compared with the frames the writer was actually FED (a
    counter around add_frame), never with a wall-clock guess;
  * every timing precondition a scenario relies on (still in the warm-up; a run
    shorter / longer than EARLY_SAVE_MIN_S; inside the RERECORD window) is read
    off the DataManager's own clocks right before the command and, if a stall
    broke it, the scenario is re-run on a fresh dataset (up to ATTEMPTS times)
    instead of asserting something it did not set up.
"""
import glob
import json
import logging
import math
import os
import random
import sys
import tempfile
import time
from pathlib import Path

# LeRobot resolves its dataset home at import time; DataManager's save root and
# LeRobot's must be the same directory (production: ~/.cache/huggingface/lerobot).
ROOT = Path(os.environ.get('EDUBOTICS_SMOKE_ROOT') or tempfile.mkdtemp(prefix='edubotics_smoke_'))
os.environ['HF_LEROBOT_HOME'] = str(ROOT)

# The runtime: unset, the ROS image's rclpy; `native`, the native app's
# compatibility runtime. Its shim must serve the ROS names before the first
# import of one below, and a child gets its import path in its own code (the
# staged Windows interpreter ignores PYTHONPATH).
SMOKE_RUNTIME = os.environ.get('EDUBOTICS_SMOKE_RUNTIME', '')
if SMOKE_RUNTIME not in ('', 'native'):
    sys.exit(f'EDUBOTICS_SMOKE_RUNTIME={SMOKE_RUNTIME!r}: leave it unset (ROS) or set it to native')
NATIVE = SMOKE_RUNTIME == 'native'
if NATIVE:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'native' / 'engine'))
    from edubotics_robot import bootstrap
    bootstrap.install()

import numpy as np  # noqa: E402

from physical_ai_server.utils import platform_compat  # noqa: E402

# `--generations`: every dataset stored as on Windows (spec C, C5-05), in this
# process and the children it starts.
GENERATIONS = [flag for flag in sys.argv[1:] if flag == '--generations']
if GENERATIONS:
    sys.argv.remove('--generations')
    platform_compat.DATASET_GENERATIONS = True

from physical_ai_interfaces.msg import TaskInfo  # noqa: E402
from physical_ai_server.communication import capture_timeline  # noqa: E402
from physical_ai_server.data_processing import data_manager as dm_module  # noqa: E402
from physical_ai_server.data_processing import dataset_paths  # noqa: E402
from physical_ai_server.data_processing import dataset_sync  # noqa: E402
from physical_ai_server.data_processing import record_profiles, record_texts_de  # noqa: E402
from physical_ai_server.data_processing.data_manager import DataManager  # noqa: E402
from physical_ai_server.data_processing.lerobot_dataset_wrapper import (  # noqa: E402
    LeRobotDatasetWrapper,
)

FPS = 30
PERIOD_S = 1.0 / FPS
H, W = 120, 160          # small frames keep the smoke test fast; same code path
JOINTS = ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1']
EARLY_SAVE_MIN_S = dm_module.EARLY_SAVE_MIN_S
RERECORD_FINISH_WINDOW_S = dm_module.RERECORD_FINISH_WINDOW_S
ATTEMPTS = 3
FAILURES = []


def task(name, *, warmup, episode, reset, n, instructions=('Smoke test',)):
    t = TaskInfo()
    t.task_name = name
    t.task_type = 'record'
    t.user_id = 'smoke'
    t.task_instruction = list(instructions)
    t.fps = FPS
    t.tags = []
    t.warmup_time_s = warmup
    t.episode_time_s = episode
    t.reset_time_s = reset
    t.num_episodes = n
    t.push_to_hub = False
    t.private_mode = True
    t.use_optimized_save_mode = True
    t.record_rosbag2 = False
    return t


def folder_of(dm):
    """The folder with the files of the dataset `dm` records."""
    return dataset_paths.live_dir(dm._save_path)


def frame(i):
    rng = np.random.default_rng(i)
    img = rng.integers(0, 255, (H, W, 3), dtype=np.uint8)
    return {'gripper': img, 'scene': img[::-1].copy()}


class Session:
    def __init__(self, root, name, dataset_kwargs=None, frame_fn=None, record_rule=None, **timing):
        self.dm = DataManager(root, 'omx_f', task(name, **timing), upload_callback=None)
        self.dm._session_marker_enabled = True
        if record_rule is not None:
            # The rule the node injects per START (2.41.6): it stamps and judges.
            self.dm._record_rule = record_rule
        self.i = 0
        self.completed = False
        self.frame_fn = frame_fn or frame
        self.warnings = []
        if dataset_kwargs:
            # A dataset made through the wrapper with extra PUBLIC create()
            # arguments (the frame-drop scenario), installed as the node's
            # record tick would install its own.
            dataset = LeRobotDatasetWrapper.create(
                repo_id=self.dm._save_repo_name, fps=FPS,
                features=self.dm._dataset_features(self.frame_fn(0), JOINTS),
                root=folder_of(self.dm), use_videos=True, **dataset_kwargs)
            dataset.set_robot_type('omx_f')
            self.dm._lerobot_dataset = dataset
        # DataManager builds its LeRobot dataset lazily, exactly like the node's
        # record tick does before calling record().
        assert self.dm.check_lerobot_dataset(self.frame_fn(0), JOINTS), 'dataset init failed'
        self.fed = 0
        self.frame_log = []
        self.tick_log = []        # (tick number, started, ended)
        self._counted = None
        self._count_frames()
        self._next_tick = time.monotonic()

    def _count_frames(self):
        """Count the frames the writer really receives (recording path only),
        and when: (tick number, monotonic time the feed started, returned). F1:
        every per-episode checkpoint hands DataManager a reopened dataset
        object (in the save-completion step, which feeds no frame), so the
        counter wraps the object the next tick records into."""
        dataset = self.dm._lerobot_dataset
        if dataset is None or dataset is self._counted:
            return
        add_frame = dataset.add_frame_without_write_image

        def counted(*args, **kwargs):
            self.fed += 1
            started = time.monotonic()
            result = add_frame(*args, **kwargs)
            self.frame_log.append((self.i, started, time.monotonic()))
            return result

        dataset.add_frame_without_write_image = counted
        self._counted = dataset

    def tick(self, paced=True):
        self.i += 1
        self._count_frames()
        started = time.monotonic()
        state = [0.01 * self.i] * len(JOINTS)
        r = self.dm.record(images=self.frame_fn(self.i), state=state, action=state)
        self.tick_log.append((self.i, started, time.monotonic()))
        warning = self.dm.get_current_record_status().error
        if warning:
            self.warnings.append(warning)
        if r == DataManager.RECORD_COMPLETED:
            self.completed = True
        if not paced:
            return r
        # Deadline pacing: target 30 Hz on a monotonic schedule.
        self._next_tick += PERIOD_S
        delay = self._next_tick - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        elif delay < -PERIOD_S:
            self._next_tick = time.monotonic()
        return r

    def run_for(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not self.completed:
            self.tick()

    def run_while(self, condition, limit_s=15.0):
        end = time.monotonic() + limit_s
        while condition() and not self.completed and time.monotonic() < end:
            self.tick()
        return not condition()

    def until(self, status, limit_s=15.0):
        return self.run_while(lambda: self.dm.get_status() != status, limit_s)

    def run_age(self):
        return self.dm._run_age_s()

    def finish(self):
        self.dm.record_finish()
        end = time.monotonic() + 15.0
        while not self.completed and time.monotonic() < end:
            self.tick()
        return self.completed

    def on_disk(self):
        root = Path(self.dm._lerobot_dataset.root)
        info = json.loads((root / 'meta' / 'info.json').read_text())
        vids = sorted(p.stat().st_size for p in (root / 'videos').rglob('*.mp4')) if (root / 'videos').exists() else []
        return {'episodes': int(info.get('total_episodes', 0)),
                'frames': int(info.get('total_frames', 0)), 'mp4_sizes': vids}


def check(name, cond, detail):
    print(f'[{"OK" if cond else "FAIL"}] {name}: {detail}', flush=True)
    if not cond:
        FAILURES.append(name)


def scenario(name, body):
    """Run body(attempt) -> (precondition_met, passed, detail); re-run on a fresh
    dataset while a stall broke the precondition, then report."""
    detail = ''
    for attempt in range(1, ATTEMPTS + 1):
        precondition_met, passed, detail = body(attempt)
        if precondition_met:
            check(name, passed, detail + (f' (attempt {attempt})' if attempt > 1 else ''))
            return
        print(f'[RETRY] {name}: precondition not met ({detail})', flush=True)
    check(name, False, f'precondition not met in {ATTEMPTS} attempts: {detail}')


def finish_in_warmup(attempt):
    # FINISH during the FIRST warm-up (HEAD raised ValueError from save_episode).
    s = Session(ROOT, f'smoke finish warmup {attempt}', warmup=5, episode=10, reset=2, n=3)
    s.run_for(0.3)
    if s.dm.get_status() != 'warmup':
        return False, False, f'status {s.dm.get_status()} before FINISH'
    ok = s.finish()
    d = s.on_disk()
    return True, (ok and s.dm._record_episode_count == 0 and s.fed == 0
                  and d['episodes'] == 0 and d['frames'] == 0), \
        f'completed={ok} count={s.dm._record_episode_count} fed={s.fed} disk={d}'


def finish_under_1s(attempt):
    # FINISH while a run with real frames in flight is younger than
    # EARLY_SAVE_MIN_S: the run is dropped, nothing is kept (Q3).
    s = Session(ROOT, f'smoke finish short {attempt}', warmup=0, episode=10, reset=2, n=3)
    s.until('run')
    s.run_while(lambda: s.fed < 5)
    age = s.run_age()
    if s.dm.get_status() != 'run' or s.fed < 5 or age >= EARLY_SAVE_MIN_S:
        return False, False, f'status={s.dm.get_status()} fed={s.fed} run_age={age:.3f}s'
    fed = s.fed
    ok = s.finish()
    d = s.on_disk()
    return True, (ok and s.dm._record_episode_count == 0 and d['episodes'] == 0
                  and d['frames'] == 0), \
        f'completed={ok} fed_in_dropped_run={fed} run_age={age:.3f}s ' \
        f'count={s.dm._record_episode_count} disk={d}'


def skip_then_keep(attempt):
    # MOVE_TO_NEXT in the warm-up starts the run; a run of 45 fed frames
    # (1.5 s at 30 fps) is kept by FINISH, every fed frame on disk.
    s = Session(ROOT, f'smoke skip {attempt}', warmup=5, episode=10, reset=2, n=3)
    s.run_for(0.3)
    if s.dm.get_status() != 'warmup':
        return False, False, f'status {s.dm.get_status()} before MOVE_TO_NEXT'
    outcome = s.dm.record_early_save()
    s.run_while(lambda: s.fed < 45)
    age = s.run_age()
    if s.dm.get_status() != 'run' or s.fed < 45 or age < EARLY_SAVE_MIN_S:
        return False, False, f'status={s.dm.get_status()} fed={s.fed} run_age={age:.3f}s'
    fed = s.fed
    ok = s.finish()
    d = s.on_disk()
    return True, (outcome == 'run' and ok and s.dm._record_episode_count == 1
                  and d['episodes'] == 1 and d['frames'] == fed
                  and len(d['mp4_sizes']) == 2 and min(d['mp4_sizes']) > 0), \
        f'outcome={outcome} completed={ok} fed={fed} run_age={age:.3f}s ' \
        f'count={s.dm._record_episode_count} disk={d}'


def discard_then_finish(attempt):
    # „Verwerfen und beenden“ with Zurücksetzen = 0 s and a SLOW link: RERECORD,
    # a new run that is already OLDER than EARLY_SAVE_MIN_S (so Q3 alone would
    # keep it), then FINISH inside the RERECORD window — the run that started
    # after the RERECORD must not be kept (Q4, reviewer probe E).
    s = Session(ROOT, f'smoke discard finish {attempt}', warmup=0, episode=10, reset=0, n=3)
    s.until('run')
    s.run_while(lambda: s.fed < 30)
    accepted = s.dm.rerecord_from_command()
    fed_before = s.fed
    s.run_while(lambda: s.dm.get_status() != 'run'
                or s.run_age() < EARLY_SAVE_MIN_S + 0.2)
    age = s.run_age()
    since_rerecord = time.perf_counter() - s.dm._wire_rerecord_at
    new_run_fed = s.fed - fed_before
    if (s.dm.get_status() != 'run' or age < EARLY_SAVE_MIN_S or new_run_fed < 1
            or since_rerecord >= RERECORD_FINISH_WINDOW_S
            or s.dm._run_entered_at < s.dm._wire_rerecord_at):
        return False, False, (f'status={s.dm.get_status()} run_age={age:.3f}s '
                              f'since_rerecord={since_rerecord:.3f}s new_run_fed={new_run_fed}')
    ok = s.finish()
    d = s.on_disk()
    return True, (accepted and ok and s.dm._record_episode_count == 0
                  and d['episodes'] == 0 and d['frames'] == 0), \
        f'accepted={accepted} completed={ok} run_age={age:.3f}s ' \
        f'since_rerecord={since_rerecord:.3f}s new_run_fed={new_run_fed} ' \
        f'count={s.dm._record_episode_count} disk={d}'


def take_start_timing(s, discard_index):
    """How the take that starts after a discard begins, from the logs.

    LeRobot's encoder threads notice a cancel only after their 1 s queue
    timeout. The discarded take's encoder must be cancelled in the reset /
    discard tick (no frame), not lazily inside the new take's first frame, where
    it left a ~0.9 s real-time hole the dataset's index/fps timestamps do not
    know about. Returns a dict of seconds:
      first_fed_delay  new take's first frame fed, after the previous tick ENDED
      frame0_tick      the tick that fed that first frame
      gap01            real-time gap between the take's frames 0 and 1
      later_gap        largest gap between consecutive later frames
      later_tick       slowest tick that fed a later frame
      cancel_tick      slowest tick between the discard and the first frame
                       (where the cancel is expected to land; informational)
    The dataset says 1/30 s for every gap.
    """
    new_take = s.frame_log[discard_index:]
    ticks = {n: (start, end) for n, start, end in s.tick_log}

    def duration(n):
        return ticks[n][1] - ticks[n][0] if n in ticks else 0.0

    first_tick, _, first_fed = new_take[0]
    starts = [started for _, started, _ in new_take]
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    later_ticks = {n for n, _, _ in new_take[1:]} - {first_tick}
    old_last_tick = s.frame_log[discard_index - 1][0]
    between = [duration(n) for n in range(old_last_tick + 1, first_tick)]
    return {
        'first_fed_delay': first_fed - ticks[first_tick - 1][1],
        'frame0_tick': duration(first_tick),
        'gap01': gaps[0] if gaps else 0.0,
        'later_gap': max(gaps[1:], default=0.0),
        'later_tick': max((duration(n) for n in later_ticks), default=0.0),
        'cancel_tick': max(between, default=0.0),
    }


# A take start with a hole AT FRAME 0 is the defect this scenario exists for
# and always fails. A too-slow frame LATER in the take is the runner stalling
# (nothing is cancelled there); it earns ONE re-run of the scenario.
TIMING_LIMIT_S = 0.2
STALL_RETRIES_LEFT = {'redo_then_keep': 1}


def _frame0_ok(t):
    return (t['first_fed_delay'] < TIMING_LIMIT_S and t['frame0_tick'] < TIMING_LIMIT_S
            and t['gap01'] < TIMING_LIMIT_S)


def _later_ok(t):
    return t['later_gap'] < TIMING_LIMIT_S and t['later_tick'] < TIMING_LIMIT_S


def _timing_text(label, t):
    return f'{label}: ' + ' '.join(f'{k}={v:.3f}s' for k, v in t.items())


def redo_then_keep(attempt):
    # Two re-records with Zurücksetzen = 0 s, each followed by a take that is
    # kept (MOVE_TO_NEXT saves it): a wire RERECORD („Wiederholen“) in the FIRST
    # episode of a new dataset, and the collision-path re_record() in the
    # second. On disk: exactly the frames fed after each discard. (A fresh
    # LeRobotDataset is falsy — len() counts saved frames — and a truthiness
    # test once kept the discarded frames in the writer's buffer.) And each new
    # take starts without a real-time hole (see take_start_timing).
    s = Session(ROOT, f'smoke redo keep {attempt}', warmup=0, episode=10, reset=0, n=3)
    s.until('run')
    s.run_while(lambda: s.fed < 30)
    old_take = [started for _, started, _ in s.frame_log]
    baseline_gap = max(b - a for a, b in zip(old_take, old_take[1:]))
    if baseline_gap >= 0.2:
        return False, False, f'runner too slow: baseline frame gap {baseline_gap:.3f}s'
    kept = []
    timings = []
    accepted = None
    outcomes = []
    for episode in (1, 2):
        discard_index = s.fed
        if episode == 1:
            accepted = s.dm.rerecord_from_command()
        else:
            s.dm.re_record()
        s.run_while(lambda: s.dm.get_status() != 'run' or s.fed - discard_index < 45)
        age = s.run_age()
        if s.dm.get_status() != 'run' or age < EARLY_SAVE_MIN_S:
            return False, False, f'episode {episode}: status={s.dm.get_status()} run_age={age:.3f}s'
        kept.append(s.fed - discard_index)
        timings.append(take_start_timing(s, discard_index))
        outcomes.append(s.dm.record_early_save())
        s.run_while(lambda: s.dm.get_status() != 'reset', limit_s=10.0)
        if episode == 1:
            s.run_while(lambda: s.dm.get_status() != 'run')
            before = s.fed
            s.run_while(lambda: s.fed - before < 30)          # the take the collision discards
    ok = s.finish()
    d = s.on_disk()
    timing_text = ' | '.join(_timing_text(f'redo{n}', t) for n, t in enumerate(timings, 1))
    frame0_ok = all(_frame0_ok(t) for t in timings)
    later_ok = all(_later_ok(t) for t in timings)
    if frame0_ok and not later_ok and STALL_RETRIES_LEFT['redo_then_keep'] > 0:
        STALL_RETRIES_LEFT['redo_then_keep'] -= 1
        return False, False, f'runner stall after frame 0 (one re-run): {timing_text}'
    passed = (accepted and outcomes == ['save', 'save'] and ok
              and s.dm._record_episode_count == 2 and d['episodes'] == 2
              and d['frames'] == sum(kept)
              # F1: every committed episode is checkpointed, so each has its own
              # video file per camera (a resume starts new files)
              and len(d['mp4_sizes']) == 2 * d['episodes'] and min(d['mp4_sizes']) > 0
              and frame0_ok and later_ok)
    return True, passed, (
        f'accepted={accepted} outcomes={outcomes} kept={kept} completed={ok} '
        f'count={s.dm._record_episode_count} disk={d} baseline_gap={baseline_gap:.3f}s | '
        + timing_text)


def normal_episode(attempt):
    # One ordinary episode to completion: finalize writes a readable dataset
    # holding every fed frame.
    s = Session(ROOT, f'smoke normal {attempt}', warmup=0, episode=2, reset=0, n=1)
    end = time.monotonic() + 20
    while not s.completed and time.monotonic() < end:
        s.tick()
    d = s.on_disk()
    return True, (s.completed and s.dm._record_episode_count == 1 and d['episodes'] == 1
                  and s.fed >= 10 and d['frames'] == s.fed
                  and len(d['mp4_sizes']) == 2 and min(d['mp4_sizes']) > 0), \
        f'completed={s.completed} count={s.dm._record_episode_count} fed={s.fed} disk={d}'


# ── round 5 ──────────────────────────────────────────────────────────────────

def _state_columns(dm):
    """observation.state rows of every saved frame, in dataset order."""
    import pyarrow.parquet as pq
    root = Path(dm._lerobot_dataset.root)
    rows = []
    for path in sorted(glob.glob(str(root / 'data' / '*' / '*.parquet'))):
        table = pq.read_table(path, columns=['observation.state', 'frame_index', 'episode_index'])
        rows += [list(map(float, v)) for v in table.column('observation.state').to_pylist()]
    return rows


def _camera_events(hz, dur, *, phase, jit, rnd, offset):
    """(arrival, stamp, counter) of a free-running camera with its own clock."""
    out, prev, i = [], -1.0, 0
    while True:
        nominal = phase + i / hz
        if nominal > dur:
            return out
        capture = nominal + max(-0.4 / hz, min(0.4 / hz, rnd.gauss(0.0, jit)))
        arrival = max(capture + 0.015 + rnd.expovariate(1 / 0.001), prev + 1e-4)
        prev = arrival
        out.append((arrival, capture + offset, i))
        i += 1


def _joint_events(dur, *, rnd, stamped):
    out, phase, i = [], rnd.random() / 100.0, 0
    while True:
        capture = phase + i / 100.0
        if capture > dur:
            return out
        out.append((capture + 0.001 + rnd.expovariate(1 / 0.0005),
                    capture if stamped else 0.0, i))
        i += 1


def _stalled(events, a, b):
    """A process stall [a, b): every callback inside it runs at b, in order."""
    out, n = [], 0
    for arrival, stamp, counter in events:
        if a <= arrival < b:
            arrival, n = b + 0.00002 * n, n + 1
        out.append((arrival, stamp, counter))
    return sorted(out)


def slot_sampler_take(attempt):
    # A 10 s take (300 slots) built exactly like the node's record tick builds
    # it: the slot sampler decides every frame from timestamped histories, and
    # each decided frame goes through DataManager.record() into the REAL
    # LeRobot writer. Two free-running cameras off the nominal rate (29.97 and
    # 30.02 Hz, 3 ms jitter, their own clock domains) and a 300 ms process
    # stall that bunches every callback. Each camera's frame counter is burnt
    # into observation.state, so the dataset itself proves which frame each
    # slot used: the take has exactly 300 frames, no slot is lost, and a
    # counter repeats or skips only for the cameras' honest rate mismatch.
    rnd = random.Random(1000 + attempt)
    take_start, take_s, sim_end = 1.0, 10.0, 12.5
    stall = (6.0, 6.3)
    cams = {'gripper': _stalled(_camera_events(29.97, sim_end, phase=0.004, jit=0.003,
                                               rnd=rnd, offset=3.217), *stall),
            'scene': _stalled(_camera_events(30.02, sim_end, phase=0.019, jit=0.003,
                                             rnd=rnd, offset=-41.5), *stall)}
    follower = _stalled(_joint_events(sim_end, rnd=rnd, stamped=True), *stall)
    leader = _stalled(_joint_events(sim_end, rnd=rnd, stamped=False), *stall)
    events = sorted(
        [(a, name, s, c) for name, evs in cams.items() for a, s, c in evs]
        + [(a, 'follower', s, c) for a, s, c in follower]
        + [(a, 'leader', 0.0, c) for a, _s, c in leader])
    histories = {name: capture_timeline.SourceHistory(capture_timeline.CAMERA_HISTORY_LEN)
                 for name in cams}
    histories['follower'] = capture_timeline.SourceHistory(capture_timeline.JOINT_HISTORY_LEN)
    histories['leader'] = capture_timeline.SourceHistory(capture_timeline.JOINT_HISTORY_LEN)
    sampler = capture_timeline.SlotSampler(FPS, list(cams))
    integrity = capture_timeline.TakeIntegrity(list(cams), FPS)
    integrity.reset(start_mono=take_start)

    s = Session(ROOT, f'smoke slot take {attempt}', warmup=0, episode=take_s, reset=0, n=1)
    s.dm.record(images=None, state=None, action=None)            # warm-up 0 -> run
    if s.dm.get_status() != 'run':
        return False, False, f'status {s.dm.get_status()} after the warm-up'
    pool = [frame(i) for i in range(4)]
    recorded, ei, k, stall_ticked = 0, 0, 0, False
    wall0 = time.monotonic()
    while s.dm.get_status() == 'run':
        k += 1
        now = k * PERIOD_S + abs(rnd.gauss(0.0, 0.002))
        # Feed the REAL encoder in real time (the simulated clock runs at wall
        # speed): a burst producer would overrun its queue on a loaded runner.
        lag = (wall0 + now) - time.monotonic()
        if lag > 0:
            time.sleep(lag)
        if stall[0] <= now < stall[1]:
            if stall_ticked:
                continue                       # the timer skips the periods it missed
            stall_ticked, now = True, stall[1] + 0.002
        if now > sim_end:
            return True, False, f'the take did not end by {sim_end} s ({recorded} frames)'
        while ei < len(events) and events[ei][0] <= now:
            arrival, name, stamp, counter = events[ei]
            histories[name].append(arrival, stamp, counter)
            ei += 1
        decisions = sampler.decide_due(
            now, {name: histories[name].snapshot() for name in cams},
            histories['follower'].snapshot(), histories['leader'].snapshot())
        for d in decisions:
            if d['g'] < take_start or s.dm.get_status() != 'run':
                continue
            counters = [float(d['cams']['gripper']['item'][3]),
                        float(d['cams']['scene']['item'][3])]
            state = counters + [float(d['fol'][3]), float(d['lea'][3]), 0.0, 0.0]
            s.dm.record(images=pool[recorded % len(pool)], state=state, action=state)
            if s.dm.added_frame():
                recorded += 1
                integrity.add(d)
    ok = s.finish()
    lossy = record_texts_de.frame_loss_finish_de(1)
    if any(w == f'[WARNUNG] {lossy}' for w in s.warnings):
        return False, False, 'the encoder dropped a frame on this runner (overload), re-run'
    d = s.on_disk()
    rows = _state_columns(s.dm)
    steps = {name: [int(b[i] - a[i]) for a, b in zip(rows, rows[1:])]
             for i, name in enumerate(('gripper', 'scene'))}
    reps = {name: v.count(0) for name, v in steps.items()}
    skips = {name: sum(1 for x in v if x == 2) for name, v in steps.items()}
    odd = {name: sorted(set(v) - {0, 1, 2}) for name, v in steps.items()}
    passed = (ok and recorded == 300 and d['frames'] == 300 and d['episodes'] == 1
              and integrity.lost == 0 and not any(odd.values())
              and reps['gripper'] <= 1 and skips['gripper'] == 0
              and skips['scene'] <= 1 and reps['scene'] == 0)
    return True, passed, (f'completed={ok} recorded={recorded} disk={d} lost={integrity.lost} '
                          f'repeats={reps} skips={skips} odd_steps={odd} '
                          f'warning={integrity.warning_de(1)!r}')


GRID_STAMP = b'{"v":1,"record_rule":"grid"}'


def grid_rule_take(attempt):
    # 2.41.6: slot_sampler_take's streams, stall and real-time pacing under the
    # `grid` rule (GridSampler, inherited schedule). Every frame's follower and
    # leader counter is the rule's own expectation on the snapshot that decided
    # it (the newest follower t <= g; the leader back-dated), no slot is lost,
    # a camera counter steps 0, 1 or 2 (repeat/skip pairs at the fps are the
    # rule's, netted by C5), and the dataset carries the grid stamp.
    rnd = random.Random(1000 + attempt)
    take_start, take_s, sim_end = 1.0, 10.0, 12.5
    stall = (6.0, 6.3)
    cams = {'gripper': _stalled(_camera_events(29.97, sim_end, phase=0.004, jit=0.003,
                                               rnd=rnd, offset=3.217), *stall),
            'scene': _stalled(_camera_events(30.02, sim_end, phase=0.019, jit=0.003,
                                             rnd=rnd, offset=-41.5), *stall)}
    follower = _stalled(_joint_events(sim_end, rnd=rnd, stamped=True), *stall)
    leader = _stalled(_joint_events(sim_end, rnd=rnd, stamped=False), *stall)
    events = sorted(
        [(a, name, s, c) for name, evs in cams.items() for a, s, c in evs]
        + [(a, 'follower', s, c) for a, s, c in follower]
        + [(a, 'leader', 0.0, c) for a, _s, c in leader])
    histories = {name: capture_timeline.SourceHistory(capture_timeline.CAMERA_HISTORY_LEN)
                 for name in cams}
    histories['follower'] = capture_timeline.SourceHistory(capture_timeline.JOINT_HISTORY_LEN)
    histories['leader'] = capture_timeline.SourceHistory(capture_timeline.JOINT_HISTORY_LEN)
    sampler = capture_timeline.GridSampler(FPS, list(cams))
    integrity = capture_timeline.TakeIntegrity(list(cams), FPS)
    integrity.reset(start_mono=take_start)

    s = Session(ROOT, f'smoke grid take {attempt}', warmup=0, episode=take_s, reset=0, n=1,
                record_rule='grid')
    s.dm.record(images=None, state=None, action=None)            # warm-up 0 -> run
    if s.dm.get_status() != 'run':
        return False, False, f'status {s.dm.get_status()} after the warm-up'
    pool = [frame(i) for i in range(4)]
    expected = []
    recorded, ei, k, stall_ticked = 0, 0, 0, False
    wall0 = time.monotonic()
    while s.dm.get_status() == 'run':
        k += 1
        now = k * PERIOD_S + abs(rnd.gauss(0.0, 0.002))
        lag = (wall0 + now) - time.monotonic()
        if lag > 0:
            time.sleep(lag)
        if stall[0] <= now < stall[1]:
            if stall_ticked:
                continue
            stall_ticked, now = True, stall[1] + 0.002
        if now > sim_end:
            return True, False, f'the take did not end by {sim_end} s ({recorded} frames)'
        while ei < len(events) and events[ei][0] <= now:
            arrival, name, stamp, counter = events[ei]
            histories[name].append(arrival, stamp, counter)
            ei += 1
        snap_fol = histories['follower'].snapshot()
        snap_lea = histories['leader'].snapshot()
        decisions = sampler.decide_due(
            now, {name: histories[name].snapshot() for name in cams}, snap_fol, snap_lea)
        for d in decisions:
            if d['g'] < take_start or s.dm.get_status() != 'run':
                continue
            g = d['g']
            fol_exp = max((it for it in snap_fol if it[2] <= g), key=lambda it: it[0], default=None)
            lea_exp = capture_timeline._newest_le_backdated(
                snap_lea, g, math.inf, capture_timeline.GridSampler.LEADER_BURST_FRAC)
            counters = [float(d['cams']['gripper']['item'][3]),
                        float(d['cams']['scene']['item'][3])]
            state = counters + [float(d['fol'][3]), float(d['lea'][3]), 0.0, 0.0]
            s.dm.record(images=pool[recorded % len(pool)], state=state, action=state)
            if s.dm.added_frame():
                recorded += 1
                integrity.add(d)
                expected.append((None if fol_exp is None else float(fol_exp[3]),
                                 None if lea_exp is None else float(lea_exp[3])))
    ok = s.finish()
    lossy = record_texts_de.frame_loss_finish_de(1)
    if any(w == f'[WARNUNG] {lossy}' for w in s.warnings):
        return False, False, 'the encoder dropped a frame on this runner (overload), re-run'
    d = s.on_disk()
    rows = _state_columns(s.dm)
    arm_ok = len(rows) == len(expected) and all(
        (row[2], row[3]) == exp for row, exp in zip(rows, expected))
    steps = {name: [int(b[i] - a[i]) for a, b in zip(rows, rows[1:])]
             for i, name in enumerate(('gripper', 'scene'))}
    odd = {name: sorted(set(v) - {0, 1, 2}) for name, v in steps.items()}
    excess = {name: round(integrity.excess_repeats(name), 2) for name in cams}
    stamp_path = Path(s.dm._lerobot_dataset.root) / 'meta' / 'edubotics_record_rule.json'
    stamp = stamp_path.read_bytes() if stamp_path.is_file() else None
    passed = (ok and recorded == 300 and d['frames'] == 300 and d['episodes'] == 1
              and integrity.lost == 0 and arm_ok and not any(odd.values())
              and all(v < capture_timeline.EXCESS_REPEAT_WARN_MIN for v in excess.values())
              and stamp == GRID_STAMP)
    return True, passed, (f'completed={ok} recorded={recorded} disk={d} lost={integrity.lost} '
                          f'arm_counters_as_expected={arm_ok} odd_steps={odd} excess={excess} '
                          f'stamp={stamp!r}')


def _tree_digest(root):
    """sha256 of every file under data/ and videos/, by relative path."""
    import hashlib
    out = {}
    for sub in ('data', 'videos'):
        for p in sorted((Path(root) / sub).rglob('*')):
            if p.is_file():
                out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def record_rule_resume_refused(attempt):
    # 2.41.6 (D3): a `grid` dataset is never continued by a `phase` session
    # (refused in German before LeRobot opens anything, no file changed); a
    # `grid` session resumes it.
    name = f'smoke rule resume {attempt}'
    s = Session(ROOT, name, warmup=0, episode=2, reset=0, n=1, record_rule='grid')
    end = time.monotonic() + 20
    while not s.completed and time.monotonic() < end:
        s.tick()
    root = folder_of(s.dm)
    loaded = {}
    try:
        from lerobot.datasets.lerobot_dataset import LeRobotDataset
        ds = LeRobotDataset(s.dm._save_repo_name, root=root)
        loaded = {'episodes': ds.num_episodes, 'frames': ds.num_frames}
    except Exception as e:  # noqa: BLE001 — the detail names it
        loaded = {'error': f'{type(e).__name__}: {e}'}
    stamp_path = root / 'meta' / 'edubotics_record_rule.json'
    stamped = stamp_path.is_file() and stamp_path.read_bytes() == GRID_STAMP
    digest, files = dataset_sync.meta_digest(root), _tree_digest(root)

    phase = DataManager(ROOT, 'omx_f', task(name, warmup=0, episode=2, reset=0, n=1), upload_callback=None)
    phase._record_rule = 'phase'
    refused = phase.check_lerobot_dataset(frame(0), JOINTS) is False
    sentence = phase._last_warning_message
    unchanged = dataset_sync.meta_digest(root) == digest and _tree_digest(root) == files

    grid = DataManager(ROOT, 'omx_f', task(name, warmup=0, episode=2, reset=0, n=1), upload_callback=None)
    grid._record_rule = 'grid'
    resumed = grid.check_lerobot_dataset(frame(0), JOINTS) is True
    passed = (s.completed and loaded.get('episodes') == 1 and stamped and refused
              and sentence == record_texts_de.resume_record_rule_de(name, 'grid', 'phase')
              and unchanged and bool(files) and resumed)
    return True, passed, (f'completed={s.completed} loaded={loaded} stamped={stamped} refused={refused} '
                          f'sentence_ok={sentence == record_texts_de.resume_record_rule_de(name, "grid", "phase")} '
                          f'unchanged={unchanged} files={len(files)} resumed={resumed}')


DROP_H, DROP_W = 1080, 1920


def _drop_pool():
    rng = np.random.default_rng(7)
    pool = [rng.integers(0, 255, (DROP_H, DROP_W, 3), dtype=np.uint8) for _ in range(6)]
    return lambda i: {'gripper': pool[i % len(pool)], 'scene': pool[(i + 3) % len(pool)]}


def frame_drop_rerecord(attempt):
    # The encoder made slower than the producer through the PUBLIC
    # create(encoder_queue_maxsize=1), hevc, full-HD noise fed back to back: it
    # drops frames. The drop is detected through LeRobot's public "Encoder queue
    # full" warning (the wrapper's frame-drop watch), never a private counter;
    # the take is re-recorded twice (FRAME_LOSS_REDO_DE), and the third loss of
    # the same episode ends the session like „Beenden“ (C7): nothing saved,
    # the dataset finalized.
    s = Session(ROOT, f'smoke frame drop {attempt}', warmup=0, episode=3, reset=0, n=1,
                dataset_kwargs={**record_profiles.new_encoder('hevc'), 'encoder_queue_maxsize': 1},
                frame_fn=_drop_pool())
    end = time.monotonic() + 240.0
    while not s.completed and time.monotonic() < end:
        s.tick(paced=False)
    redo = record_texts_de.frame_loss_redo_de(1)
    final = record_texts_de.frame_loss_end_de(1)
    redos = sum(1 for w in s.warnings if w == f'[WARNUNG] {redo}')
    ends = sum(1 for w in s.warnings if w == f'[WARNUNG] {final}')
    d = s.on_disk()
    if redos == 0 and s.dm._record_episode_count == 1:
        return False, False, f'no frame drop on this runner (disk={d})'
    passed = (s.completed and redos == 2 and ends == 1 and s.dm._record_episode_count == 0
              and d['episodes'] == 0 and d['frames'] == 0)
    return True, passed, (f'completed={s.completed} redos={redos} ends={ends} '
                          f'count={s.dm._record_episode_count} disk={d} '
                          f'warnings={[w[:60] for w in s.warnings]}')


def multitask_next_first_warmup(attempt):
    # An old client's multi-task MOVE_TO_NEXT in the FIRST warm-up latches a
    # save that commits nothing; it must not count (HEAD: robot 2 / disk 1).
    s = Session(ROOT, f'smoke multitask {attempt}', warmup=5, episode=10, reset=2, n=3,
                instructions=('Aufgabe A', 'Aufgabe B'))
    s.run_for(0.2)
    if s.dm.get_status() != 'warmup':
        return False, False, f'status {s.dm.get_status()} before MOVE_TO_NEXT'
    s.dm.record_next_episode()
    s.run_while(lambda: s.dm.get_status() != 'run', limit_s=5.0)
    count_after_empty = s.dm._record_episode_count
    s.run_while(lambda: s.fed < 30)
    s.dm.record_next_episode()                      # a real take, saved
    s.run_while(lambda: s.dm.get_status() != 'run', limit_s=5.0)
    ok = s.finish()
    d = s.on_disk()
    passed = (ok and count_after_empty == 0 and s.dm._record_episode_count == d['episodes'] == 1
              and d['frames'] == 30)
    return True, passed, (f'completed={ok} count_after_empty_save={count_after_empty} '
                          f'count={s.dm._record_episode_count} disk={d}')


def source_gap_redo(attempt):
    # O2: a take whose source was silent >= SOURCE_GAP_S (the node's capture
    # integrity notes it) is re-recorded — twice; the third gapped take of the
    # same episode is kept with GAP_KEPT_DE. On disk: exactly the third take.
    s = Session(ROOT, f'smoke source gap {attempt}', warmup=0, episode=1.5, reset=0, n=1)
    takes = []
    for _ in range(3):
        if not s.until('run'):
            return False, False, f'status {s.dm.get_status()} waiting for a take'
        start = s.fed
        s.run_while(lambda: s.fed - start < 10)
        s.dm.note_take_gap(('leader', None))
        s.run_while(lambda: s.dm.get_status() == 'run')
        takes.append(s.fed - start)
        s.run_while(lambda: s.dm.get_status() not in ('run',) and not s.completed,
                    limit_s=5.0)
    s.run_while(lambda: not s.completed, limit_s=10.0)
    d = s.on_disk()
    gap = f'[WARNUNG] {record_texts_de.source_gap_de("leader", None, 1)}'
    kept = f'[WARNUNG] {record_texts_de.source_gap_kept_de("leader", None, 1)}'
    passed = (s.completed and takes == [45, 45, 45] and s.warnings.count(gap) == 2
              and s.warnings.count(kept) == 1 and s.dm._record_episode_count == 1
              and d['episodes'] == 1 and d['frames'] == 45)
    return True, passed, (f'completed={s.completed} takes={takes} count='
                          f'{s.dm._record_episode_count} disk={d} '
                          f'warnings={[w[:50] for w in s.warnings]}')


OFFICIAL_DISCARD_LIMIT_S = 1.5


def official_discard_timing(attempt):
    # O6: a discard is LeRobot's public clear_episode_buffer() (it waits for
    # the encoder threads' 1 s queue timeout). It runs in the record step after
    # the discard — no frame there — and must finish well inside the limit.
    s = Session(ROOT, f'smoke discard timing {attempt}', warmup=0, episode=10, reset=5, n=3)
    s.until('run')
    s.run_while(lambda: s.fed < 30)
    s.dm.rerecord_from_command()
    fed = s.fed
    s.tick()
    _n, started, ended = s.tick_log[-1]
    took = ended - started
    discarded = not s.dm._discard_pending and s.fed == fed
    return True, discarded and took < OFFICIAL_DISCARD_LIMIT_S, (
        f'discard step took {took:.3f}s (limit {OFFICIAL_DISCARD_LIMIT_S}s) '
        f'no_frame_in_it={s.fed == fed}')


def queued_finish_during_discard(attempt):
    # F1 (round 6): „Verwerfen und beenden“ = RERECORD, then FINISH while the
    # official ~1 s discard holds the recorder lock. The FINISH is accepted at
    # once (queued, never refused as busy) and applied at the release: the
    # session ends with the first episode only — the discarded take is gone and
    # no new take is kept.
    import threading
    s = Session(ROOT, f'smoke queued finish {attempt}', warmup=0, episode=1.5, reset=0, n=3)
    s.until('reset')
    first = s.fed
    s.run_while(lambda: s.dm.get_status() != 'run')
    start = s.fed
    s.run_while(lambda: s.fed - start < 30)
    if s.dm._record_episode_count != 1 or not s.dm.rerecord_from_command():
        return False, False, f'count={s.dm._record_episode_count} before the RERECORD'
    answer = {}

    def _finish_meanwhile():
        time.sleep(0.3)                       # the next tick is inside the discard
        t0 = time.monotonic()
        answer['applied'] = s.dm.request_end('finish')
        answer['ms'] = 1000 * (time.monotonic() - t0)
    helper = threading.Thread(target=_finish_meanwhile)
    helper.start()
    s.tick()                                  # the official discard (~1 s)
    helper.join(5)
    if answer.get('applied', True):
        return False, False, f'the FINISH did not land inside the discard: {answer}'
    end = time.monotonic() + 15.0
    while not s.completed and time.monotonic() < end:
        s.tick()
    d = s.on_disk()
    passed = (s.completed and answer['ms'] < 50 and s.dm._record_episode_count == 1
              and d['episodes'] == 1 and d['frames'] == first)
    return True, passed, (f'completed={s.completed} queued_in={answer["ms"]:.1f}ms '
                          f'count={s.dm._record_episode_count} first_take={first} disk={d}')


SHUTDOWN_CHILD_FLAG = '--shutdown-child'
SHUTDOWN_READY = 'SHUTDOWN_CHILD_READY'
SHUTDOWN_RESULT = 'SHUTDOWN_CHILD_RESULT '
SHUTDOWN_EPISODE_S = 1          # TaskInfo.episode_time_s is a uint16
SHUTDOWN_READY_LIMIT_S = 90.0      # imports + 2 episodes + 10 frames, on a slow runner
SHUTDOWN_EXIT_LIMIT_S = 60.0
CONTROL_FLAG = '--control'         # the robot tier's: the child's end of its control channel


def shutdown_child(name):
    """The child of the shutdown scenarios: the recorder ticked by a 30 Hz
    timer on a real rclpy MultiThreadedExecutor, the signal setup of the node's
    main(), and the node's finalize helper in the finally. Prints READY once 2
    episodes are saved and a third take holds frames, then one RESULT line."""
    import signal

    import rclpy
    from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
    from rclpy.executors import MultiThreadedExecutor

    from physical_ai_server import ros_shutdown
    from physical_ai_server.data_processing import recording_shutdown

    signal.signal(signal.SIGINT, signal.SIG_DFL)       # exactly the node's main()
    rclpy.init()
    node = rclpy.create_node('record_fsm_smoke_shutdown')
    s = Session(ROOT, name, warmup=0, episode=SHUTDOWN_EPISODE_S, reset=0, n=5)
    state = {'owned': True, 'ready': False}

    def _tick():
        # The node's record tick re-checks that it still owns the session (F5);
        # the shutdown hook takes it over first.
        if not state['owned'] or s.completed:
            return
        s.tick(paced=False)
        if (not state['ready'] and s.dm._record_episode_count >= 2
                and s.dm.get_status() == 'run' and s.dm._buffer_size() >= 10):
            state['ready'] = True
            print(SHUTDOWN_READY, flush=True)

    node.create_timer(PERIOD_S, _tick, callback_group=MutuallyExclusiveCallbackGroup())
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    outcome = {'verdict': 'never_ran'}
    try:
        executor.spin()          # returns once rclpy's handler shut the context down
    except KeyboardInterrupt:
        outcome['keyboard_interrupt'] = True        # must not happen (SIG_DFL)
    except Exception as error:  # noqa: BLE001 — re-raised unless it is the stop
        # Exactly the node's main(): the stop can land between spin()'s
        # context.ok() check and its next wait set, and rclpy then raises
        # RCLError instead of returning (2.41.2's opi run). Anything else fails.
        if not ros_shutdown.ended_by_shutdown(error, rclpy.ok):
            raise
        outcome['spin_ended_by'] = type(error).__name__
    finally:
        state['owned'] = False
        outcome.update(recording_shutdown.finalize_for_shutdown(
            s.dm, recording_shutdown.SHUTDOWN_FINALIZE_WAIT_S))
        outcome['fed'] = s.fed
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()
    print(SHUTDOWN_RESULT + json.dumps(outcome), flush=True)
    # No interpreter teardown: LeRobot's __del__ safety net would finalize there,
    # which the node cannot count on (a SIGKILL right after its finally, a
    # reference cycle collected after the modules are gone; the measured
    # environment stop left an unreadable parquet). What is on disk must come
    # from the finalize above — without it this scenario fails (checked).
    os._exit(0)


def _start_like_the_robot_tier(name, env):
    """The native shutdown child, started as the station starts the robot tier
    (spec C, C4-05): spawn_child with the child's end of a control channel
    inherited and named by --control. Its stdout is read as text like the ROS
    child's, its stderr passed on to ours with either line end taken."""
    import io
    import threading

    from edubotics_proc import channel, spawn

    control, child_end = channel.pair()
    proc = spawn.spawn_child(
        spawn.python_argv(os.path.abspath(__file__), SHUTDOWN_CHILD_FLAG, name,
                          CONTROL_FLAG, str(child_end.number), *GENERATIONS),
        inherit_handles=[child_end.number], env=env)
    child_end.close()
    proc.stdout = io.TextIOWrapper(proc.stdout, encoding='utf-8')

    def _pass_on_stderr():
        for raw in proc.stderr:
            print(raw.decode('utf-8', 'replace').rstrip('\r\n'), file=sys.stderr, flush=True)
    threading.Thread(target=_pass_on_stderr, daemon=True).start()
    return proc, control


# sig_name: the launch's signal (ROS), or on the native runtime the station's
# stop over the child's control channel: 'shutdown' or 'parent_gone'.
def _shutdown_scenario(sig_name):
    def body(attempt):
        import queue
        import signal
        import subprocess
        import threading

        name = f'smoke shutdown {sig_name.lower()} {attempt}'
        env = dict(os.environ, EDUBOTICS_SMOKE_ROOT=str(ROOT))
        if NATIVE:
            proc, control = _start_like_the_robot_tier(name, env)
        else:
            proc = subprocess.Popen(
                [sys.executable, os.path.abspath(__file__), SHUTDOWN_CHILD_FLAG, name, *GENERATIONS],
                stdout=subprocess.PIPE, text=True, env=env)
        lines = queue.Queue()

        def _read_stdout():
            for out_line in proc.stdout:
                lines.put(out_line)
        threading.Thread(target=_read_stdout, daemon=True).start()

        def _next_line(deadline):
            while time.monotonic() < deadline:
                try:
                    return lines.get(timeout=max(0.0, deadline - time.monotonic()))
                except queue.Empty:
                    break
            return None

        deadline = time.monotonic() + SHUTDOWN_READY_LIMIT_S
        while True:
            line = _next_line(deadline)
            if line is None or line.strip() == SHUTDOWN_READY:
                break
        if line is None:
            proc.kill()
            proc.wait(10)
            return False, False, f'the child never got 2 episodes saved (exit {proc.returncode})'
        signalled = time.monotonic()
        if NATIVE:
            if sig_name == 'shutdown':
                control.send('shutdown')
            else:
                control.close()             # 'parent_gone': the channel ends with the station
        else:
            proc.send_signal(getattr(signal, sig_name))
        try:
            proc.wait(SHUTDOWN_EXIT_LIMIT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(10)
            return True, False, f'the child did not exit within {SHUTDOWN_EXIT_LIMIT_S}s of {sig_name}'
        exit_s = time.monotonic() - signalled
        result = {}
        while True:
            line = _next_line(time.monotonic() + 2.0)
            if line is None:
                break
            if line.startswith(SHUTDOWN_RESULT):
                result = json.loads(line[len(SHUTDOWN_RESULT):])

        # The parent's own view of the same dataset (no frames recorded here).
        dm = DataManager(ROOT, 'omx_f', task(name, warmup=0, episode=SHUTDOWN_EPISODE_S,
                                             reset=0, n=1), upload_callback=None)
        root = folder_of(dm)
        marker_gone = not dm._session_marker_path().exists()
        strays = [str(p.relative_to(root)) for p in root.rglob('*_streaming.mp4')]
        loaded = {}
        try:
            from lerobot.datasets.lerobot_dataset import LeRobotDataset
            ds = LeRobotDataset(dm._save_repo_name, root=root)
            last = ds[ds.num_frames - 1]
            loaded = {'episodes': ds.num_episodes, 'frames': ds.num_frames,
                      'last_scene': tuple(last['observation.images.scene'].shape),
                      'last_gripper': tuple(last['observation.images.gripper'].shape)}
        except Exception as e:  # noqa: BLE001 — reported as a failure below
            loaded = {'error': f'{type(e).__name__}: {e}'}
        per_episode = int(round(SHUTDOWN_EPISODE_S * FPS))

        # The next session on the same task resumes the finalized dataset (the
        # D4 compatibility check included) and adds one episode. Unfinalized,
        # the dataset cannot be opened: the Start is refused (the old defect).
        resumed_ok, resumed_fed, after = False, 0, {}
        try:
            resumed = Session(ROOT, name, warmup=0, episode=SHUTDOWN_EPISODE_S, reset=0, n=1)
            end = time.monotonic() + 20
            while not resumed.completed and time.monotonic() < end:
                resumed.tick()
            resumed_ok, resumed_fed, after = resumed.completed, resumed.fed, resumed.on_disk()
        except Exception as e:  # noqa: BLE001 — an AssertionError too: reported as a failure
            after = {'error': f'{type(e).__name__}: {e}'}

        passed = (proc.returncode == 0 and result.get('verdict') == 'finalized'
                  and not result.get('keyboard_interrupt') and result.get('saved') == 2
                  and result.get('fed', 0) > 2 * per_episode       # a third take was running
                  and loaded.get('episodes') == 2 and loaded.get('frames') == 2 * per_episode
                  and loaded.get('last_scene') == (3, H, W) and loaded.get('last_gripper') == (3, H, W)
                  and marker_gone and not strays and exit_s < SHUTDOWN_EXIT_LIMIT_S
                  and resumed_ok and after.get('episodes') == 3
                  and after.get('frames') == 2 * per_episode + resumed_fed)
        return True, passed, (
            f'{sig_name}: exit={proc.returncode} in {exit_s:.2f}s child={result} '
            f'loaded={loaded} marker_gone={marker_gone} strays={strays} '
            f'resumed={resumed_ok} after={after}')
    return body


HARD_KILL_CHILD_FLAG = '--hard-kill-child'
HARD_KILL_READY = 'HARD_KILL_CHILD_READY'


def hard_kill_child(name):
    """Session 2 of hard_kill_after_resume: RESUMES the dataset session 1 made,
    saves 2 episodes and prints READY once a third take holds frames, then keeps
    recording until the parent's SIGKILL ends it (no finally, no finalize)."""
    s = Session(ROOT, name, warmup=0, episode=SHUTDOWN_EPISODE_S, reset=0, n=5)
    ready = False
    end = time.monotonic() + SHUTDOWN_READY_LIMIT_S
    while time.monotonic() < end and not s.completed:
        s.tick()
        if (not ready and s.dm._record_episode_count >= 2
                and s.dm.get_status() == 'run' and s.dm._buffer_size() >= 10):
            ready = True
            print(HARD_KILL_READY, flush=True)
    os._exit(3)                 # never reached when the parent killed it


def _encoder_strays(root):
    """LeRobot's streaming-encoder temp folders in the dataset root."""
    return sorted(p.name for p in Path(root).iterdir() if p.is_dir() and p.name.startswith('tmp'))


def hard_kill_after_resume(attempt):
    # F1 (2026-12-11, review D-1): a hard end (SIGKILL: a power cut, `wsl
    # --shutdown`, an OOM kill) in the third take of a RESUMED session. Before,
    # info.json already counted the resumed session's episodes while their data
    # and episode files had no footer, so LeRobot could not load the dataset at
    # all — the first session's episodes included — and the next Start of that
    # name failed. Now every committed episode is checkpointed (finalize, then
    # LeRobot's public resume()): all 4 saved episodes load and pass the Daten
    # integrity gate, and the next Start resumes the dataset, removing the
    # encoder's temp folders and the crash marker the kill left.
    import subprocess

    from physical_ai_server.data_processing import v3_surgery

    name = f'smoke hard kill {attempt}'
    per_episode = int(round(SHUTDOWN_EPISODE_S * FPS))
    first = Session(ROOT, name, warmup=0, episode=SHUTDOWN_EPISODE_S, reset=0, n=2)
    end = time.monotonic() + 30
    while not first.completed and time.monotonic() < end:
        first.tick()
    if not first.completed or first.on_disk()['episodes'] != 2:
        return False, False, f'session 1 did not save 2 episodes: {first.on_disk()}'
    root = folder_of(first.dm)

    env = dict(os.environ, EDUBOTICS_SMOKE_ROOT=str(ROOT))
    proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), HARD_KILL_CHILD_FLAG, name, *GENERATIONS],
                            stdout=subprocess.PIPE, text=True, env=env)
    ready = False
    for line in proc.stdout:
        if line.strip() == HARD_KILL_READY:
            ready = True
            break
    proc.kill()                                       # SIGKILL: nothing runs after it
    proc.wait(10)
    if not ready:
        return False, False, f'the child never reached its third take (exit {proc.returncode})'

    marker_left = Path(f'{first.dm._save_path}.session.json').exists()
    strays_left = _encoder_strays(root)
    loaded = {}
    try:
        from lerobot.datasets.lerobot_dataset import LeRobotDataset
        ds = LeRobotDataset(first.dm._save_repo_name, root=root)
        last = ds[ds.num_frames - 1]
        loaded = {'episodes': ds.num_episodes, 'frames': ds.num_frames,
                  'last_scene': tuple(last['observation.images.scene'].shape)}
    except Exception as e:  # noqa: BLE001 — reported as a failure below
        loaded = {'error': f'{type(e).__name__}: {str(e)[:200]}'}
    try:
        v3_surgery.integrity(root)
        intact = 'ok'
    except Exception as e:  # noqa: BLE001
        intact = f'{type(e).__name__}: {getattr(e, "detail", "") or e}'

    # The next Start of the same name resumes the dataset and adds an episode.
    resumed_ok, resumed_fed, after, strays_after = False, 0, {}, None
    try:
        third = Session(ROOT, name, warmup=0, episode=SHUTDOWN_EPISODE_S, reset=0, n=1)
        strays_after = _encoder_strays(root)
        end = time.monotonic() + 20
        while not third.completed and time.monotonic() < end:
            third.tick()
        resumed_ok, resumed_fed, after = third.completed, third.fed, third.on_disk()
    except Exception as e:  # noqa: BLE001 — an AssertionError too: reported as a failure
        after = {'error': f'{type(e).__name__}: {e}'}
    marker_after = Path(f'{first.dm._save_path}.session.json').exists()

    passed = (marker_left and bool(strays_left)
              and loaded.get('episodes') == 4 and loaded.get('frames') == 4 * per_episode
              and loaded.get('last_scene') == (3, H, W) and intact == 'ok'
              and resumed_ok and strays_after == [] and not marker_after
              and after.get('episodes') == 5 and after.get('frames') == 4 * per_episode + resumed_fed)
    return True, passed, (f'marker_left={marker_left} strays_left={strays_left} loaded={loaded} '
                          f'integrity={intact} resumed={resumed_ok} strays_after={strays_after} '
                          f'marker_after={marker_after} after={after}')


def main():
    # LeRobot's encoder warnings must reach the frame-drop watch (WARNING).
    logging.getLogger('lerobot.datasets.video_utils').setLevel(logging.WARNING)
    scenario('finish_in_warmup', finish_in_warmup)
    scenario('finish_under_1s', finish_under_1s)
    scenario('skip_then_keep', skip_then_keep)
    scenario('discard_then_finish', discard_then_finish)
    scenario('redo_then_keep', redo_then_keep)
    scenario('normal_episode', normal_episode)
    scenario('slot_sampler_take', slot_sampler_take)
    scenario('grid_rule_take', grid_rule_take)
    scenario('record_rule_resume_refused', record_rule_resume_refused)
    scenario('multitask_next_first_warmup', multitask_next_first_warmup)
    scenario('source_gap_redo', source_gap_redo)
    scenario('official_discard_timing', official_discard_timing)
    scenario('queued_finish_during_discard', queued_finish_during_discard)
    scenario('frame_drop_rerecord', frame_drop_rerecord)
    if NATIVE:
        scenario('shutdown_control_after_two_episodes', _shutdown_scenario('shutdown'))
        scenario('shutdown_parent_gone_after_two_episodes', _shutdown_scenario('parent_gone'))
    else:
        scenario('shutdown_sigint_after_two_episodes', _shutdown_scenario('SIGINT'))
        scenario('shutdown_sigterm_after_two_episodes', _shutdown_scenario('SIGTERM'))
    scenario('hard_kill_after_resume', hard_kill_after_resume)
    print('SMOKE RESULT:', 'PASS' if not FAILURES else f'FAIL {FAILURES}', flush=True)
    return 0 if not FAILURES else 1


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == SHUTDOWN_CHILD_FLAG:
        sys.exit(shutdown_child(sys.argv[2]))
    if NATIVE and len(sys.argv) == 5 and sys.argv[1] == SHUTDOWN_CHILD_FLAG and sys.argv[3] == CONTROL_FLAG:
        # The robot tier's end of its control channel, which the runtime reads
        # from rclpy.init() on: attached as bootstrap.boot attaches it before the
        # node's unchanged main(), for the node shutdown_child creates.
        from edubotics_robot.control import Control
        Control.from_handle(int(sys.argv[4])).attach('record_fsm_smoke_shutdown')
        sys.exit(shutdown_child(sys.argv[2]))
    if len(sys.argv) == 3 and sys.argv[1] == HARD_KILL_CHILD_FLAG:
        sys.exit(hard_kill_child(sys.argv[2]))
    sys.exit(main())
