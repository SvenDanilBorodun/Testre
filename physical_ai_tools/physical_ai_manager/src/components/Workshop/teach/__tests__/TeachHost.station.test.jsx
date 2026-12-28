/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

/*
 * Vormachen with the leader on a V1 in the native app's window (spec C, C5-02): the station's own answer chooses the mode, the
 * clicks ask the robot for a take with the leader, and the arm is never let go. What such a take holds is
 * native/tests/test_teleop_gates.py's. Doubles: the network, the ROS services, the sounds and the activation's word.
 */

import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import studioAssetsReducer, { requestTeach } from '../../../../features/workshop/studioAssetsSlice';
import useRsBridgeStatus, { noteRsStatusChanged } from '../../../../hooks/useRsBridgeStatus';
import TeachHost from '../TeachHost';
import { DE } from '../../blocks/messages_de';

vi.mock('react-hot-toast', () => {
  const t = vi.fn();
  t.success = vi.fn();
  t.error = vi.fn();
  return { __esModule: true, default: t };
});
vi.mock('../../../../utils/piMode', async (importOriginal) => ({
  ...(await importOriginal()),
  usePiMode: () => ({ piMode: false, stationMode: true, systemHost: true, piModeResolved: true }),
}));
const mockRos = vi.hoisted(() => ({
  handGuide: vi.fn(), recordControl: vi.fn(), capturePose: vi.fn(), replayMotion: vi.fn(),
}));
vi.mock('../../../../hooks/useRosServiceCaller', () => ({ __esModule: true, useRosServiceCaller: () => mockRos }));
const mockGlide = vi.hoisted(() => vi.fn());
vi.mock('../../HomeGlidePrompt', () => ({
  __esModule: true,
  useHomeGlide: () => ({ offerHomeGlide: mockGlide, homeGlideDialog: null, homeGlideActive: false }),
}));
vi.mock('../teachSounds', () => ({
  __esModule: true,
  createTeachSounds: () => ({ tick() {}, start() {}, stop() {}, capture() {}, dispose() {} }),
}));
vi.mock('../../../../utils/rosConnectionManager', () => ({ __esModule: true, default: { ros: null } }));
vi.mock('roslib', () => ({
  __esModule: true,
  default: { Topic: function Topic() { this.subscribe = () => {}; this.unsubscribe = () => {}; } },
}));
vi.mock('../../../../hooks/useRobotActivation', async (importOriginal) => ({
  ...(await importOriginal()),
  default: () => ({
    status: { state: 'active', step: '', message: '', robotType: 'v1_studio', hasLeader: true, required: true },
    activate: vi.fn(), calling: false, error: null,
  }),
}));

const V1 = { has_leader: true, roboter_studio: true };
let station;
const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(1); });
const button = (name) => screen.getByRole('button', { name: new RegExp(name) });

function Studio() {
  const rsBridge = useRsBridgeStatus({ enabled: true });
  return (
    <TeachHost
      isActive workspace={{ hideChaff: vi.fn() }} accessToken="jwt" workflowId="wf-1" robotType="v1_studio" caps={V1}
      heartbeatStatus="connected" runState="idle" paused={false} simMode={false} jogHandGuideOn={false} previewActive={false}
      saveWorkflowNow={vi.fn()} refetchTrajectories={vi.fn()} rsBridge={rsBridge}
    />
  );
}

async function opens(says) {
  station = { follower_only: false, ready: true, busy: false, has_leader: true, message: '', ...says };
  global.fetch = vi.fn(() => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ...station }) }));
  const store = configureStore({
    reducer: { studioAssets: studioAssetsReducer, tasks: (s = { collision: { active: false } }) => s },
  });
  render(<Provider store={store}><Studio /></Provider>);
  await settle();
  await act(async () => { store.dispatch(requestTeach({ kind: 'recording' })); });
  await settle();
  return store;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  const points = Array.from({ length: 39 }, (_, n) => [n / 100, 0.64, 0.64, 0, 0, 0.9, n / 25]);
  mockRos.recordControl.mockImplementation(async (action) => (action === 'stop_leader'
    ? { success: true, sample_count: 39, duration_s: 1.6, points_json: JSON.stringify({ fps: 25, points }), message: '' }
    : { success: true, message: '' }));
});
afterEach(() => vi.useRealTimers());

describe('Vormachen with the leader of a V1', () => {
  it('records what the leader does, and never lets the arm go', async () => {
    const store = await opens();
    expect(global.fetch.mock.calls[0][0]).toBe('/api/system/roboter-studio/status');
    expect(store.getState().studioAssets.teach.mode).toBe('leader');
    fireEvent.click(button(DE.TEACH_KEY_REC));
    await settle();
    expect(screen.getByText(DE.TEACH_HINT_LEADER_REC)).toBeInTheDocument();
    fireEvent.click(button(DE.TEACH_KEY_STOP));
    await settle();
    expect(mockRos.recordControl.mock.calls).toEqual([['start_leader'], ['stop_leader']]);
    expect(screen.queryByText(DE.TEACH_HINT_LEADER_REC)).toBeNull();
    expect(mockRos.handGuide).not.toHaveBeenCalled();
    expect(mockGlide).not.toHaveBeenCalled();
  });

  it('says that the leader leads no more, as soon as the station does', async () => {
    await opens();
    fireEvent.click(button(DE.TEACH_KEY_REC));
    await settle();
    station.follower_only = true;
    await act(async () => { noteRsStatusChanged(); });
    await settle();
    expect(screen.getByText(DE.TEACH_LEADER_GONE)).toBeInTheDocument();
  });

  it.each([['switched off', { follower_only: true }], ['not there', { follower_only: true, has_leader: false }]])(
    'a leader that is %s: by hand', async (_, says) => {
      const store = await opens(says);
      expect(store.getState().studioAssets.teach.mode).toBe('hand');
    },
  );
});
