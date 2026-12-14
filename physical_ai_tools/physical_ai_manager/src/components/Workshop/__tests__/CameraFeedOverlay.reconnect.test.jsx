/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Roboter Studio's camera feed and its F24 ping across the robot link
// (release 2.41.12, field report 2026-12-13). The picture comes from
// web_video_server and keeps arriving when the rosbridge socket drops; the
// ping is a rosbridge subscription. Bound to the old connection it heard
// nothing after a reconnect, so „Kamera eingefroren" stood over a live picture
// until a tab switch remounted the feed — and a feed mounted before the first
// connection never pinged at all. The REAL manager runs over a roslib double.

import React from 'react';
import { act, render, screen } from '@testing-library/react';

import CameraFeedOverlay from '../CameraFeedOverlay';
import rosConnectionManager from '../../../utils/rosConnectionManager';
import { fakeRoslib } from '../../../utils/__tests__/fakeRoslib';

vi.mock('roslib', async () => (await import('../../../utils/__tests__/fakeRoslib')).fakeRoslib.module);

vi.mock('react-redux', () => ({
  __esModule: true,
  useSelector: (sel) => sel({
    ros: { rosHost: 'localhost', rosbridgeUrl: 'ws://localhost/rosbridge' },
    tasks: { heartbeatStatus: 'connected' },
    workshop: { detections: [] },
  }),
}));
vi.mock('../../../utils/piMode', async () => {
  const actual = await vi.importActual('../../../utils/piMode');
  return { ...actual, usePiMode: () => ({ piMode: false, piModeResolved: true }) };
});
vi.mock('../../../hooks/useRosServiceCaller', () => ({
  __esModule: true,
  useRosServiceCaller: () => ({ callService: vi.fn() }),
}));
vi.mock('../../../utils/cloudMode', () => ({ __esModule: true, isCloudOnlyMode: () => false }));
// The picture itself is not the subject: the stream reader stands still.
vi.mock('../../../hooks/useMjpegStream', () => ({
  __esModule: true,
  default: () => ({ status: 'live', lost: false, reconnect: vi.fn() }),
}));

const URL = 'ws://localhost/rosbridge';
const PING_TOPIC = '/scene/image_raw/compressed';

const tick = (ms) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

async function openLink() {
  const pending = rosConnectionManager.getConnection(URL);
  await act(async () => { fakeRoslib.open(); await pending; });
}

async function reconnect() {
  await act(async () => { fakeRoslib.drop(); await vi.advanceTimersByTimeAsync(0); });
  await tick(1000); // the manager's own reconnect timer (local rosbridge: 1 s) makes a new socket
  await act(async () => { fakeRoslib.open(); await vi.advanceTimersByTimeAsync(0); });
}

// The camera topic keeps publishing (the ping's 1 Hz throttle) for `seconds`.
async function cameraSends(seconds) {
  for (let i = 0; i < seconds * 2; i += 1) {
    act(() => { fakeRoslib.publish(PING_TOPIC, { data: '' }); });
    await tick(500);
  }
}

beforeEach(() => {
  vi.useFakeTimers();
  rosConnectionManager.disconnect();
  fakeRoslib.reset();
});

afterEach(() => {
  rosConnectionManager.disconnect();
  vi.useRealTimers();
});

describe('CameraFeedOverlay — the F24 ping follows the robot link', () => {
  test('after a reconnect a camera that keeps sending is never „eingefroren"', async () => {
    await openLink();
    render(<CameraFeedOverlay camera="scene" />);
    await cameraSends(3);
    expect(screen.queryByText('Kamera eingefroren')).toBeNull();
    await reconnect();
    await cameraSends(4);
    expect(screen.queryByText('Kamera eingefroren')).toBeNull();
  });

  test('a feed mounted before the first connection pings once the link is up', async () => {
    render(<CameraFeedOverlay camera="scene" />);
    const pending = rosConnectionManager.getConnection(URL);
    await act(async () => { fakeRoslib.open(); await pending; });
    await tick(0);
    expect(fakeRoslib.live(PING_TOPIC)).toHaveLength(1);
  });

  test('a camera that stops sending is still „eingefroren" (the ping is not weakened)', async () => {
    await openLink();
    render(<CameraFeedOverlay camera="scene" />);
    await cameraSends(2);
    await reconnect();
    await cameraSends(1);
    await tick(3000);
    expect(screen.getByText('Kamera eingefroren')).toBeInTheDocument();
  });
});
