/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// A beep the hook schedules for later never plays after the hook is gone.
//
// /task/status schedules its audio cues with setTimeout: the recording-start
// beep 100 ms after a tick enters RECORDING, the second tone of the falling
// two-tone 200 ms after RECORDING ends, the three warning beeps 0/250/500 ms
// in the last 3 s of an episode. Unmounting left those timers running, so a
// beep played after the page was gone and created an AudioContext the
// cleanup had already closed. In the test suite the same timer logged
// „Audio playback failed" (jsdom has no Web Audio) after a test file had
// ended, and vitest failed the whole run with „EnvironmentTeardownError:
// Closing rpc while "onUserConsoleLog" was pending" (react-tests, run
// 48982593812, origin useRosTopicSubscription.caps.test.js).
//
// Driven through the hook's REAL /task/status subscribe callback (the idiom of
// useRosTopicSubscription.caps.test.js), with fake timers and a counting
// stand-in for window.AudioContext.

import { renderHook, act } from '@testing-library/react';
import { useRosTopicSubscription } from '../useRosTopicSubscription';
import TaskPhase from '../../constants/taskPhases';

const mockDispatch = vi.fn();
vi.mock('react-redux', () => ({
  __esModule: true,
  useDispatch: () => mockDispatch,
  useSelector: (sel) => sel({ ros: { rosbridgeUrl: 'ws://localhost:9090' } }),
}));

vi.mock('react-hot-toast', () => {
  const fn = vi.fn();
  fn.success = vi.fn();
  fn.error = vi.fn();
  fn.dismiss = vi.fn();
  return { __esModule: true, default: fn };
});

vi.mock('../../utils/rosConnectionManager', () => ({
  __esModule: true,
  default: {
    getConnection: vi.fn(() =>
      Promise.resolve({ isConnected: true, on: () => {}, off: () => {} })
    ),
  },
}));

const mockTopicSubscribe = vi.fn();
vi.mock('roslib', () => ({
  __esModule: true,
  default: {
    Topic: function TopicMock(opts) {
      this.name = opts ? opts.name : undefined;
      this.subscribe = (cb) => { mockTopicSubscribe(this.name, cb); };
      this.unsubscribe = () => {};
    },
  },
}));

// Every AudioContext the hook creates (one per beep that really plays while
// none is open).
let contexts = [];
class FakeAudioContext {
  constructor() {
    this.state = 'running';
    this.currentTime = 0;
    this.destination = {};
    contexts.push(this);
  }

  createOscillator() {
    return { connect() {}, frequency: {}, type: '', start() {}, stop() {} };
  }

  createGain() {
    return { connect() {}, gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} } };
  }

  resume() { return Promise.resolve(); }

  close() {
    this.state = 'closed';
    return Promise.resolve();
  }
}

function status(overrides = {}) {
  return {
    robot_type: 'omx_f',
    robot_profile: '',
    capabilities_json: '',
    phase: TaskPhase.READY,
    error: '',
    total_time: 0,
    proceed_time: 0,
    encoding_progress: 0,
    current_episode_number: 1,
    current_scenario_number: 0,
    current_task_instruction: '',
    used_storage_size: 0,
    total_storage_size: 0,
    used_cpu: 0,
    used_ram_size: 0,
    total_ram_size: 0,
    joint_dist_to_home: [],
    task_info: {
      task_name: '',
      task_type: '',
      task_instruction: [],
      policy_path: '',
      record_inference_mode: false,
      user_id: '',
      fps: 0,
      episode_time_s: 0,
      reset_time_s: 0,
      num_episodes: 0,
      push_to_hub: false,
      private_mode: true,
      use_optimized_save_mode: false,
      record_rosbag2: false,
      tags: [],
      warmup_time_s: 0,
    },
    ...overrides,
  };
}

async function mount() {
  const { unmount } = renderHook(() => useRosTopicSubscription());
  await act(async () => { await Promise.resolve(); });
  const calls = mockTopicSubscribe.mock.calls.filter((c) => c[0] === '/task/status');
  return { unmount, tick: calls[calls.length - 1][1] };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  contexts = [];
  window.AudioContext = FakeAudioContext;
  mockDispatch.mockClear();
  mockTopicSubscribe.mockClear();
});

afterEach(() => {
  vi.useRealTimers();
  delete window.AudioContext;
});

describe('useRosTopicSubscription — a scheduled beep never outlives the hook', () => {
  it('the recording-start beep plays 100 ms after RECORDING while the hook lives', async () => {
    const { tick, unmount } = await mount();
    act(() => tick(status({ phase: TaskPhase.RECORDING })));
    expect(contexts).toHaveLength(0);
    act(() => { vi.advanceTimersByTime(150); });
    expect(contexts).toHaveLength(1);
    unmount();
  });

  it('the recording-start beep does not play once the hook unmounted', async () => {
    const { tick, unmount } = await mount();
    act(() => tick(status({ phase: TaskPhase.RECORDING })));
    unmount();
    act(() => { vi.advanceTimersByTime(1000); });
    expect(contexts).toHaveLength(0);
  });

  it('the second tone of the falling two-tone does not play once the hook unmounted', async () => {
    const { tick, unmount } = await mount();
    act(() => tick(status({ phase: TaskPhase.RECORDING })));
    act(() => { vi.advanceTimersByTime(150); });
    act(() => tick(status({ phase: TaskPhase.SAVING })));
    expect(contexts).toHaveLength(1);           // the first tone plays at once
    unmount();                                   // closes that context
    expect(contexts[0].state).toBe('closed');
    act(() => { vi.advanceTimersByTime(1000); });
    expect(contexts).toHaveLength(1);           // no new context for the 440 Hz tone
  });

  it('the warning beeps of an episode\'s last seconds do not play once the hook unmounted', async () => {
    const { tick, unmount } = await mount();
    act(() => tick(status({ phase: TaskPhase.RECORDING, total_time: 10, proceed_time: 8 })));
    unmount();
    act(() => { vi.advanceTimersByTime(1000); });
    expect(contexts).toHaveLength(0);
  });
});
