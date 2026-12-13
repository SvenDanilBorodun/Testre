// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Pi-mode stream gating (audit fix 4): the MJPEG <img> URL must not be built
// off the DEFAULT piMode=false before the static /pi-mode.json marker resolves
// — on a Pi that would point the feed at the direct :8080 host port (filtered
// by school firewalls) instead of the same-origin /video nginx proxy. The
// stream effect waits for `piModeResolved`, then routes by the real flag.

import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import CameraFeedOverlay from '../CameraFeedOverlay';
import { STREAM_RECONNECTING_DE } from '../../../constants/streamConfig';
import { installFakeMjpegFetch } from '../../../hooks/__tests__/fakeMjpegFetch';
import { RECONNECT_NOTICE_MS } from '../../../utils/mjpegStream';

// react-redux: selector-aware stub backed by a mutable module-level state.
let mockState;
vi.mock('react-redux', () => ({
  __esModule: true,
  useSelector: (sel) => sel(mockState),
}));

// piMode: controllable usePiMode snapshot; videoStreamBase stays REAL via
// importActual so the tests assert the actual /video-vs-:8080 URL routing.
let mockPiState;
vi.mock('../../../utils/piMode', async () => {
  const actual = await vi.importActual('../../../utils/piMode');
  return { ...actual, usePiMode: () => mockPiState };
});

vi.mock('../../../hooks/useRosServiceCaller', () => ({
  __esModule: true,
  useRosServiceCaller: () => ({ callService: vi.fn() }),
}));

vi.mock('../../../utils/cloudMode', () => ({
  __esModule: true,
  isCloudOnlyMode: () => false,
}));

// No live rosbridge by default → the F24 liveness subscription short-circuits.
// A test that needs the ROS-side liveness ping opens the robot link (`linkUp`):
// the store names the rosbridge, the heartbeat is up and the manager answers.
let mockRos = null;
vi.mock('../../../utils/rosConnectionManager', () => ({
  __esModule: true,
  default: {
    get ros() { return mockRos; },
    getConnection: () => (mockRos ? Promise.resolve(mockRos) : Promise.reject(new Error('no robot link'))),
  },
}));
function linkUp() {
  mockRos = { isConnected: true };
  mockState = {
    ...mockState,
    ros: { ...mockState.ros, rosbridgeUrl: 'ws://192.168.0.5/rosbridge' },
    tasks: { heartbeatStatus: 'connected' },
  };
}

// roslib Topic: delivers nothing by itself (a camera topic gone quiet); a test
// delivers a message through `mockTopicMessage()`.
let mockTopicCallback = null;
const mockTopicMessage = () => { if (mockTopicCallback) mockTopicCallback({}); };
vi.mock('roslib', () => ({
  __esModule: true,
  default: {
    Topic: function TopicMock() {
      this.subscribe = (cb) => { mockTopicCallback = cb; };
      this.unsubscribe = () => { mockTopicCallback = null; };
    },
  },
}));

let fake;

beforeEach(() => {
  mockState = { ros: { rosHost: '192.168.0.5' }, workshop: { detections: [] } };
  mockPiState = { piMode: false, piModeResolved: true };
  mockRos = null;
  mockTopicCallback = null;
  fake = installFakeMjpegFetch();
});

afterEach(() => {
  fake.restore();
  vi.useRealTimers();
});

async function tick(ms = 0) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}

describe('CameraFeedOverlay — Pi-mode stream gating (piModeResolved)', () => {
  it('builds no stream <img> while the Pi-mode marker is still resolving', async () => {
    mockPiState = { piMode: false, piModeResolved: false };
    render(<CameraFeedOverlay camera="scene" />);
    // One microtask tick — the gated effect appends synchronously when armed,
    // so an <img> here would mean the piModeResolved gate regressed.
    await Promise.resolve();
    expect(screen.queryByRole('img')).toBeNull();
    expect(fake.requests).toHaveLength(0);
  });

  it('routes the stream through the same-origin /video proxy once resolved as Pi', async () => {
    mockPiState = { piMode: true, piModeResolved: true };
    render(<CameraFeedOverlay camera="scene" />);
    const img = await screen.findByRole('img');
    expect(img.dataset.stream).toContain('/video/stream');
    expect(img.dataset.stream).not.toContain(':8080');
    // 2.41.9: the reader fetches the stream; the <img> carries no stream src.
    expect(img.hasAttribute('src')).toBe(false);
    await waitFor(() => expect(fake.requests).toHaveLength(1));
    // The /compressed suffix is stripped for web_video_server (it re-appends it).
    expect(fake.requests[0].url).toContain('topic=/scene/image_raw&t=');
  });

  it('rides the SAME same-origin /video proxy on a resolved non-Pi rig', async () => {
    // Changed 2026-08-06: the Windows student rig no longer publishes :8080
    // (nor :9090) to the host at all — both robot transports go through the
    // manager's nginx proxy so the unauthenticated rosbridge stops being
    // reachable cross-origin from any page in the student's browser. A URL
    // naming :8080 here would now point at a closed port.
    render(<CameraFeedOverlay camera="scene" />);
    const img = await screen.findByRole('img');
    expect(img.dataset.stream).toContain('/video/stream');
    expect(img.dataset.stream).not.toContain(':8080');
    await waitFor(() => expect(fake.requests).toHaveLength(1));
    expect(fake.requests[0].url.startsWith('/video/stream?')).toBe(true);
  });
});

describe('CameraFeedOverlay — the stream reader (2.41.9)', () => {
  it('shows every frame, and a stream that ends is reconnected with the German notice meanwhile', async () => {
    vi.useFakeTimers();
    render(<CameraFeedOverlay camera="scene" />);
    await tick();
    fake.pushFrames(1);
    await tick();
    expect(screen.getByRole('img').getAttribute('src')).toMatch(/^blob:/);
    fake.end();
    await tick(RECONNECT_NOTICE_MS);
    expect(screen.getByText(STREAM_RECONNECTING_DE)).toBeInTheDocument();
    // The old dead end („… neu laden") is gone: the page reconnects by itself.
    expect(screen.queryByText(/neu laden/)).toBeNull();
    expect(fake.requests.length).toBeGreaterThanOrEqual(2);
    fake.pushFrames(1);
    await tick();
    expect(screen.queryByText(STREAM_RECONNECTING_DE)).toBeNull();
  });

  it('a camera topic silent on the ROS side (F24) is reconnected after F25\'s wait', async () => {
    vi.useFakeTimers();
    linkUp();
    render(<CameraFeedOverlay camera="scene" />);
    await tick();
    fake.pushFrames(1);
    await tick();
    // Keep the stream itself alive so only the ROS-side check can trigger.
    for (let i = 0; i < 6; i += 1) {
      // eslint-disable-next-line no-await-in-loop
      await tick(1000);
      fake.pushFrames(1);
    }
    await tick();
    expect(screen.getByText('Kamera eingefroren')).toBeInTheDocument();
    const before = fake.requests.length;
    for (let i = 0; i < 4; i += 1) {
      // eslint-disable-next-line no-await-in-loop
      await tick(1000);
      fake.pushFrames(1);
    }
    await tick();
    expect(fake.requests.length).toBe(before + 1);
    expect(fake.requests[before - 1].aborted).toBe(true);
  });

  it('after a long outage, the camera topic seen alive again reconnects a lost picture at once', async () => {
    // A minute of failures leaves the reader's backoff at 15 s; nothing reset it
    // when the source came back. The F24 ping is the page's own liveness signal.
    vi.useFakeTimers();
    fake.restore();
    let failing = true;
    fake = installFakeMjpegFetch({ respond: () => (failing ? { status: 502 } : null) });
    linkUp();
    render(<CameraFeedOverlay camera="scene" />);
    await tick(70000);
    expect(screen.getByText(STREAM_RECONNECTING_DE)).toBeInTheDocument();
    const before = fake.requests.length;
    failing = false;
    act(() => { mockTopicMessage(); });
    await tick();
    expect(fake.requests.length).toBe(before + 1);
    fake.pushFrames(1);
    await tick();
    expect(screen.queryByText(STREAM_RECONNECTING_DE)).toBeNull();
  });

  it('reads the picture size from every frame, so the click mapping follows a new resolution', async () => {
    vi.useFakeTimers();
    render(<CameraFeedOverlay camera="scene" data-testid="feed" />);
    await tick();
    const img = screen.getByRole('img');
    Object.defineProperty(img, 'naturalWidth', { value: 640, configurable: true });
    Object.defineProperty(img, 'naturalHeight', { value: 480, configurable: true });
    fireEvent.load(img);
    // eslint-disable-next-line testing-library/no-node-access
    const svgOf = () => screen.getByTestId('feed').querySelector('svg');
    expect(svgOf()).toBeNull(); // nothing detected yet
    mockState = { ...mockState, workshop: { detections: [{ cx: 10, cy: 10, w: 4, h: 4, label: 'x' }] } };
    Object.defineProperty(img, 'naturalWidth', { value: 1280, configurable: true });
    Object.defineProperty(img, 'naturalHeight', { value: 960, configurable: true });
    fireEvent.load(img);
    expect(svgOf().getAttribute('viewBox')).toBe('0 0 1280 960');
  });
});
