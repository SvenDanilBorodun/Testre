/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Every robot fact a page keeps subscribed follows the robot link across a
// reconnect (release 2.41.12, field report 2026-12-13: a page said the camera
// or the arm delivered nothing while both worked, and a tab switch cleared it).
// utils/rosConnectionManager opens a NEW ROSLIB.Ros for every connection; a
// ROSLIB.Topic stays bound to the Ros it was made with, so after an
// environment restart, a Wi-Fi blip or a sleeping PC a subscription made on
// the old connection hears nothing ever again, and only a remount (the tab
// switch) subscribed afresh. Here the REAL manager runs over a roslib double
// whose dead socket delivers nothing: each hook must hear what the robot says
// on the NEW connection.

import React from 'react';
import { act, renderHook } from '@testing-library/react';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';

import rosConnectionManager from '../../utils/rosConnectionManager';
import { fakeRoslib } from '../../utils/__tests__/fakeRoslib';
import workshopReducer from '../../features/workshop/workshopSlice';
import useCalibrationState, { CALIBRATION_STATE_TOPIC } from '../../components/Workshop/calibration/useCalibrationState';
import useSignalStatus from '../useSignalStatus';
import { SIGNAL_STATUS_TOPIC } from '../../utils/signalStatus';
import useSceneCameraProfile, { SCENE_CAMERA_PROFILE_TOPIC } from '../useSceneCameraProfile';
import useTowerState, { TOWER_STATE_TOPIC, useHomeGlideState, HOME_GLIDE_STATE_TOPIC } from '../useTowerState';
import { useCameraLiveness } from '../useCameraLiveness';
import useJointLiveness from '../useJointLiveness';
import useRobotActivation, { ACTIVATION_TOPIC } from '../useRobotActivation';
import useSimObjects from '../useSimObjects';
import useCloudInferenceState from '../useCloudInferenceState';
import { STATE_TOPIC as CLOUD_STATE_TOPIC } from '../../features/cloudInference/robotContract';
import useDatenState, { resetDatenStateForTests } from '../../features/editDataset/hooks/useDatenState';
import { subscribeTokenState } from '../../features/hfToken/robotChannel';
import { store as appStore } from '../../store/store';
import { setRosHost } from '../../features/ros/rosSlice';
import { useRosTopicSubscription } from '../useRosTopicSubscription';
import { STATE_TOPIC as DATEN_STATE_TOPIC } from '../../features/editDataset/datenContract';

vi.mock('roslib', async () => (await import('../../utils/__tests__/fakeRoslib')).fakeRoslib.module);

const URL = 'ws://localhost/rosbridge';

function makeStore() {
  return configureStore({ reducer: { workshop: workshopReducer, ros: () => ({ rosbridgeUrl: URL }) } });
}

function mount(hook, store = makeStore()) {
  const wrapper = ({ children }) => <Provider store={store}>{children}</Provider>;
  return { store, ...renderHook(hook, { wrapper }) };
}

const flush = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });

// The first connection: a hook asked the manager, rosbridge accepts.
async function connect() {
  await flush();
  await act(async () => { fakeRoslib.open(); await vi.advanceTimersByTimeAsync(0); });
}

// The socket drops; the manager's own reconnect timer makes a new socket (the
// local rosbridge: 1 s), which rosbridge accepts.
async function reconnect() {
  await act(async () => { fakeRoslib.drop(); await vi.advanceTimersByTimeAsync(0); });
  const before = fakeRoslib.sockets.length;
  await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
  expect(fakeRoslib.sockets.length).toBe(before + 1);
  await act(async () => { fakeRoslib.open(); await vi.advanceTimersByTimeAsync(0); });
}

const say = (topic, payload) => act(() => {
  fakeRoslib.publish(topic, { data: typeof payload === 'string' ? payload : JSON.stringify(payload) });
});

beforeEach(() => {
  vi.useFakeTimers();
  rosConnectionManager.disconnect();
  fakeRoslib.reset();
  resetDatenStateForTests();
});

afterEach(() => {
  rosConnectionManager.disconnect();
  resetDatenStateForTests();
  vi.useRealTimers();
});

const calibration = (state, code) => ({
  v: 1, state, code, message_de: '', notes: [], camera: { state: 'streaming' }, arm_check: null,
  handheld: null, quality: null, fixture: { id: 'tower_v1', lift_m: 0.0072 }, droop_warning: null,
  mat_check: null,
});
const signal = (seq) => ({
  v: 1, seq, uptime_s: 30, recording: false,
  sources: [{ kind: 'camera', name: 'scene', topic: '/scene/image_raw', hz: 30, age_s: 0.02 }],
  disk: { free_bytes: 5e10, start_floor_bytes: 3e9, critical_floor_bytes: 1e9 },
});
const cloud = (seq) => ({
  v: 1, seq, active: true, phase: 'running', rtt_ms_p50: 100, plan_age_ms: 50, gpu_ms_p50: 20, hold_s: null,
  ends_in_s: 600, stale_camera: null, end_text_de: null,
});

describe('a reconnect: every robot fact a page holds comes from the new connection', () => {
  test('the calibration state (Roboter Studio\'s panel and its editor lock)', async () => {
    const { store } = mount(() => useCalibrationState({ enabled: true }));
    await connect();
    say(CALIBRATION_STATE_TOPIC, calibration('blocked', 'camera_missing'));
    expect(store.getState().workshop.calibration.code).toBe('camera_missing');
    await reconnect();
    // A new link forgets nothing: the robot's last word stands until its next one (B1).
    expect(store.getState().workshop.calibration.code).toBe('camera_missing');
    say(CALIBRATION_STATE_TOPIC, calibration('ok', 'ok'));
    expect(store.getState().workshop.calibration.state).toBe('ok');
    say(SCENE_CAMERA_PROFILE_TOPIC, { v: 1, profile: 'tower_v1' });
    expect(store.getState().workshop.sceneCameraProfile).toBe('tower_v1');
  });

  test('the signal status (Aufnahme: „sendet keine Bilder", the follower and leader rows)', async () => {
    const { result } = mount(() => useSignalStatus({ enabled: true }));
    await connect();
    say(SIGNAL_STATUS_TOPIC, signal(1));
    expect(result.current.payload.seq).toBe(1);
    await reconnect();
    say(SIGNAL_STATUS_TOPIC, signal(2));
    expect(result.current.payload && result.current.payload.seq).toBe(2);
  });

  test('the stated scene-camera profile (Inferenz, the tower hint)', async () => {
    const { result } = mount(() => useSceneCameraProfile({ enabled: true }));
    await connect();
    say(SCENE_CAMERA_PROFILE_TOPIC, { v: 1, profile: 'legacy' });
    expect(result.current).toBe('legacy');
    await reconnect();
    say(SCENE_CAMERA_PROFILE_TOPIC, { v: 1, profile: 'tower_v1' });
    expect(result.current).toBe('tower_v1');
  });

  test('the tower verdict and the home glide verdict (Startseite, Roboter Studio)', async () => {
    const { result } = mount(() => ({
      tower: useTowerState({ enabled: true, rosbridgeUrl: URL }),
      glide: useHomeGlideState({ enabled: true, rosbridgeUrl: URL }),
    }));
    await connect();
    say(TOWER_STATE_TOPIC, { v: 1, glide: 'refused', fall: 'back', gen: 1 });
    say(HOME_GLIDE_STATE_TOPIC, { v: 1, glide: 'refused', gen: 1 });
    expect(result.current.tower.glide).toBe('refused');
    await reconnect();
    say(TOWER_STATE_TOPIC, { v: 1, glide: 'clear', fall: 'forward', gen: 2 });
    say(HOME_GLIDE_STATE_TOPIC, { v: 1, glide: 'clear', gen: 2 });
    expect(result.current.tower && result.current.tower.glide).toBe('clear');
    expect(result.current.glide && result.current.glide.glide).toBe('clear');
  });

  test('the camera liveness (Inferenz: the „n / m" camera chip)', async () => {
    const topics = ['/scene/image_raw'];
    const { result } = mount(() => useCameraLiveness({ topics, rosbridgeUrl: URL, enabled: true }));
    await connect();
    say('/scene/image_raw/compressed', '');
    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
    expect(result.current.liveCount).toBe(1);
    await reconnect();
    // The camera keeps sending (one throttled message every 4 s) past the 8 s window.
    for (let i = 0; i < 4; i += 1) {
      say('/scene/image_raw/compressed', '');
      await act(async () => { await vi.advanceTimersByTimeAsync(4000); });
    }
    expect(result.current.liveCount).toBe(1);
  });

  test('the arm\'s joint liveness (Startseite: „Gelenke live", „Arm antwortet")', async () => {
    const { result } = mount(() => useJointLiveness({ enabled: true }));
    await connect();
    say('/joint_states', '');
    expect(result.current).toBe(true);
    await reconnect();
    for (let i = 0; i < 5; i += 1) {
      say('/joint_states', '');
      await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    }
    expect(result.current).toBe(true);
  });

  test('the activation state (Startseite „Roboter aktivieren", Aufnahme, Vormachen)', async () => {
    const { result } = mount(() => useRobotActivation({ enabled: true }));
    await connect();
    say(ACTIVATION_TOPIC, { state: 'active' });
    expect(result.current.status.state).toBe('active');
    await reconnect();
    say(ACTIVATION_TOPIC, { state: 'idle' });
    expect(result.current.status && result.current.status.state).toBe('idle');
  });

  test('the simulator\'s objects (Roboter Studio)', async () => {
    const { result } = mount(() => useSimObjects(URL, true));
    await connect();
    say('/sim/objects', { epoch: 1, held: null, objects: [{ key: 0, x: 0.2, y: 0 }] });
    expect(result.current.epoch).toBe(1);
    await reconnect();
    say('/sim/objects', { epoch: 2, held: null, objects: [{ key: 0, x: 0.2, y: 0 }] });
    expect(result.current && result.current.epoch).toBe(2);
  });

  test('the Cloud-Inferenz state (Inferenz: Antwortzeit, a stale camera, the end sentence)', async () => {
    const { result } = mount(() => useCloudInferenceState({ enabled: true }));
    await connect();
    say(CLOUD_STATE_TOPIC, cloud(1));
    expect(result.current.seq).toBe(1);
    await reconnect();
    say(CLOUD_STATE_TOPIC, cloud(2));
    expect(result.current && result.current.seq).toBe(2);
  });

  test('the robot\'s token state (the Startseite\'s Hugging-Face-Token card, the upload)', async () => {
    const seen = [];
    let stop = null;
    const pending = subscribeTokenState(URL, (state) => seen.push(state.seq));
    await connect();
    stop = await pending;
    const token = (seq) => ({ v: 1, seq, accepts: true, present: false, fp: null, busy: false });
    say('/edubotics/hf_token_state', token(1));
    await reconnect();
    say('/edubotics/hf_token_state', token(2));
    expect(seen).toEqual([1, 2]);
    stop();
  });

  test('the Daten state (the Daten tab\'s busy datasets)', async () => {
    const { result } = mount(() => useDatenState({ enabled: true }));
    await connect();
    say(DATEN_STATE_TOPIC, { v: 1, seq: 1, busy: [], jobs: [] });
    expect(result.current.payload.seq).toBe(1);
    await reconnect();
    say(DATEN_STATE_TOPIC, { v: 1, seq: 2, busy: [], jobs: [] });
    expect(result.current.payload && result.current.payload.seq).toBe(2);
  });
});

// Release 2.41.12, verification round 2 (M1): a subscriber that first asks while
// the link is DOWN — the page mounted during an environment restart, the first
// attempt refused — must still subscribe once the manager's own reconnect loop
// brings the link up, with nobody switching tabs. A caller that checked the link
// before handing the subscription to hooks/useRosTopic never subscribed.
describe('mounted while the link is down for longer than one attempt', () => {
  // The first socket is refused (rosbridge not up yet), the loop's next one opens.
  async function refusedThenUp() {
    await flush();
    await act(async () => { fakeRoslib.current().emit('error', new Error('502')); await vi.advanceTimersByTimeAsync(0); });
    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
    await act(async () => { fakeRoslib.open(); await vi.advanceTimersByTimeAsync(0); });
  }

  test('the Cloud-Inferenz state (the Inferenz page)', async () => {
    const { result } = mount(() => useCloudInferenceState({ enabled: true }));
    await refusedThenUp();
    say(CLOUD_STATE_TOPIC, cloud(1));
    expect(result.current && result.current.seq).toBe(1);
  });

  test('the program status and the sensors (Roboter Studio\'s own subscription)', async () => {
    appStore.dispatch(setRosHost('localhost'));
    const wrapper = ({ children }) => <Provider store={appStore}>{children}</Provider>;
    const { result } = renderHook(() => useRosTopicSubscription(), { wrapper });
    await flush();
    act(() => {
      result.current.subscribeToWorkflowStatus();
      result.current.subscribeToWorkflowSensors();
    });
    expect(result.current.connected).toBe(false);
    await refusedThenUp();
    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(fakeRoslib.live('/workflow/status')).toHaveLength(1);
    expect(fakeRoslib.live('/workflow/sensors')).toHaveLength(1);
    // `connected` comes from the subscription itself, never from a check of the link.
    expect(result.current.connected).toBe(true);
  });

  test('the robot\'s token state', async () => {
    const seen = [];
    const pending = subscribeTokenState(URL, (state) => seen.push(state.seq));
    await refusedThenUp();
    say('/edubotics/hf_token_state', { v: 1, seq: 7, accepts: true, present: false, fp: null, busy: false });
    expect(seen).toEqual([7]);
    (await pending)();
  });
});
