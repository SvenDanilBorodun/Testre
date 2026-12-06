// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The camera cell streams web_video_server through the same-origin /video
// proxy as an <img> and never opens a rosbridge topic subscription.

import React from 'react';
import { render, screen, act, waitFor } from '@testing-library/react';
// Safe to import the component here even though the vi.mock() calls sit
// below: Vitest HOISTS every vi.mock() above all imports (like babel-jest's
// jest.mock), so the component always resolves the mocked react-redux/
// rosConnectionManager/roslib modules regardless of source order. The
// `mock*`-prefixed variables referenced inside the factories are exempt from
// the hoist-time "cannot access before initialization" guard (same naming
// convention Jest used).
import ImageGridCell from '../ImageGridCell';
import { installFakeMjpegFetch } from '../../hooks/__tests__/fakeMjpegFetch';
import { RECONNECT_NOTICE_MS } from '../../utils/mjpegStream';

// react-redux: a selector-aware stub backed by a mutable module-level state.
let mockState;
vi.mock('react-redux', () => ({
  __esModule: true,
  useSelector: (sel) => sel(mockState),
}));

// piMode: controllable usePiMode snapshot (defaults to a resolved non-Pi rig,
// matching the provider-less DEFAULT_CONTEXT the pre-mock tests relied on).
// videoStreamBase & friends stay REAL via importActual — the tests below assert
// the actual /video-vs-:8080 URL routing.
let mockPiState;
vi.mock('../../utils/piMode', async () => {
  const actual = await vi.importActual('../../utils/piMode');
  return { ...actual, usePiMode: () => mockPiState };
});

// rosbridge connection manager: resolve a dummy ros handle.
vi.mock('../../utils/rosConnectionManager', () => ({
  __esModule: true,
  default: { getConnection: vi.fn(() => Promise.resolve({ rosHandle: true })) },
}));

// roslib Topic: capture constructor opts + the subscribe callback.
const mockTopicCtor = vi.fn();
const mockSubscribe = vi.fn();
const mockUnsubscribe = vi.fn();
vi.mock('roslib', () => ({
  __esModule: true,
  default: {
    Topic: function TopicMock(opts) {
      mockTopicCtor(opts);
      this.subscribe = mockSubscribe;
      this.unsubscribe = mockUnsubscribe;
    },
  },
}));

const noop = () => {};

function renderCell(topic = '/gripper/image_raw') {
  return render(
    <ImageGridCell topic={topic} idx={1} isActive onClose={noop} onPlusClick={noop} />
  );
}

let fake;

beforeEach(() => {
  mockTopicCtor.mockClear();
  mockSubscribe.mockClear();
  mockUnsubscribe.mockClear();
  mockPiState = { piMode: false, piModeResolved: true };
  fake = installFakeMjpegFetch();
});

afterEach(() => {
  fake.restore();
  vi.useRealTimers();
});

describe('ImageGridCell — camera transport', () => {
  test('uses the same-origin /video proxy, no rosbridge subscription', async () => {
    // Changed 2026-08-06: web_video_server is no longer host-published on the
    // student rig — both robot transports ride the manager's nginx proxy, so
    // the unauthenticated rosbridge is no longer reachable cross-origin from
    // any page open in the student's browser. The cell must use an <img>
    // stream (Origin-less, and therefore deliberately ungated in nginx.conf)
    // and must NOT open a rosbridge topic subscription.
    mockState = {
      ros: { rosHost: '192.168.0.5', rosbridgeUrl: 'ws://192.168.0.5:9090' },
    };
    renderCell('/gripper/image_raw');

    // 2.41.9: the stream is READ (hooks/useMjpegStream), never handed to the
    // <img> as its src — the reader puts each frame in through a blob URL.
    const img = await screen.findByRole('img');
    expect(img.dataset.stream).toContain('/video/stream');
    expect(img.dataset.stream).not.toContain(':8080');
    expect(img.dataset.stream).toContain('topic=/gripper/image_raw');
    expect(img.hasAttribute('src')).toBe(false);
    await waitFor(() => expect(fake.requests).toHaveLength(1));
    expect(fake.requests[0].url).toMatch(/^\/video\/stream\?quality=\d+&type=ros_compressed&default_transport=compressed&topic=\/gripper\/image_raw&t=\d+-0$/);
    expect(mockTopicCtor).not.toHaveBeenCalled();
  });
});

describe('ImageGridCell — Pi-mode stream gating (piModeResolved)', () => {
  test('builds no stream until the marker resolves, then rides the /video proxy on a Pi', async () => {
    mockState = {
      ros: { rosHost: '192.168.0.5', rosbridgeUrl: 'ws://192.168.0.5:9090' },
    };
    // Marker still resolving → the effect must NOT build a stream URL off the
    // default piMode=false (on a Pi that's the direct :8080 host port, not the
    // same-origin /video proxy — audit fix 4).
    mockPiState = { piMode: false, piModeResolved: false };
    const { rerender } = renderCell('/gripper/image_raw');
    // One microtask tick: the unresolved-marker path appends nothing, and the
    // idx=1 append is fully synchronous — so an <img> here would
    // mean the gate regressed. (Same bare-flush pattern as the PiUpdateGate
    // "never probes" test.)
    await Promise.resolve();
    expect(screen.queryByRole('img')).toBeNull();
    expect(fake.requests).toHaveLength(0);

    // Marker resolves to Pi → the stream rides the same-origin /video proxy.
    mockPiState = { piMode: true, piModeResolved: true };
    rerender(
      <ImageGridCell topic="/gripper/image_raw" idx={1} isActive onClose={noop} onPlusClick={noop} />
    );
    const img = await screen.findByRole('img');
    expect(img.dataset.stream).toContain('/video/stream');
    expect(img.dataset.stream).not.toContain(':8080');
    await waitFor(() => expect(fake.requests).toHaveLength(1));
    expect(fake.requests[0].url.startsWith('/video/stream?')).toBe(true);
  });
});

describe('ImageGridCell — icons and names (final review, minor 3)', () => {
  beforeEach(() => {
    mockState = { ros: { rosHost: 'pc', rosbridgeUrl: 'ws://pc/rosbridge' } };
  });

  test('the close button of a camera cell has a German name', () => {
    renderCell('/gripper/image_raw');
    expect(screen.getByRole('button', { name: 'Kamera entfernen' })).toBeInTheDocument();
  });

  test('an empty cell shows the plus icon, not a typed "+"', () => {
    const { container } = render(
      <ImageGridCell topic="" idx={0} isActive={false} onClose={noop} onPlusClick={noop} />
    );
    expect(container.querySelector('svg[data-icon="plus"]')).not.toBeNull(); // eslint-disable-line testing-library/no-node-access, testing-library/no-container
    expect(screen.queryByText('+')).toBeNull();
  });
});

// Aufnahme 2.0 (spec §3.12): the Aufnahme stage draws its own tile chrome, so a
// camera cell there is BARE — a dark box the image fills, with no close button,
// no plus and no aspect ratio. The stream itself (URL, Pi proxy,
// the F26 cancel token) is the same code; only the frame around it differs.
describe('ImageGridCell — bare (Aufnahme stage tiles)', () => {
  beforeEach(() => {
    mockState = { ros: { rosHost: 'pc', rosbridgeUrl: 'ws://pc/rosbridge' } };
  });

  test('a bare cell fills its box, has no close button and no aspect ratio', async () => {
    const { container } = render(
      <ImageGridCell bare topic="/scene/image_raw" idx={1} isActive aspect="16 / 9" onClose={noop} onPlusClick={noop} />
    );
    const img = await screen.findByRole('img');
    expect(img.dataset.stream).toContain('/video/stream');
    expect(img.dataset.stream).toContain('topic=/scene/image_raw');
    expect(img.className).toContain('object-cover');
    expect(img.className).not.toContain('rounded-3xl');
    expect(screen.queryByRole('button', { name: 'Kamera entfernen' })).toBeNull();
    const cell = container.firstChild; // eslint-disable-line testing-library/no-node-access
    expect(cell.className).toContain('h-full');
    expect(cell.className).toContain('overflow-hidden');
    expect(cell.className).toContain('bg-[#111618]');
    expect(cell.style.aspectRatio).toBe('');
  });

  test('a bare cell without a stream draws no plus and is not a button', () => {
    const onPlusClick = vi.fn();
    const { container } = render(
      <ImageGridCell bare topic="" idx={0} isActive={false} onClose={noop} onPlusClick={onPlusClick} />
    );
    expect(container.querySelector('svg[data-icon="plus"]')).toBeNull(); // eslint-disable-line testing-library/no-node-access, testing-library/no-container
    const cell = container.firstChild; // eslint-disable-line testing-library/no-node-access
    act(() => { cell.click(); });
    expect(onPlusClick).not.toHaveBeenCalled();
  });

  test('a picture lost for a while is reported through onStreamError, its return through onStreamRecovered', async () => {
    // Before 2.41.9 `img.onerror` reported a failed request at once, and a
    // stream that ENDED reported nothing at all. Now the reader reconnects by
    // itself; a picture that has been reconnecting for RECONNECT_NOTICE_MS is
    // reported once, and its first frame after that once more.
    vi.useFakeTimers();
    const onStreamError = vi.fn();
    const onStreamRecovered = vi.fn();
    render(
      <ImageGridCell bare topic="/gripper/image_raw" idx={1} isActive onStreamError={onStreamError} onStreamRecovered={onStreamRecovered} onClose={noop} onPlusClick={noop} />
    );
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    fake.pushFrames(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(screen.getByRole('img').getAttribute('src')).toMatch(/^blob:/);
    fake.end();
    await act(async () => { await vi.advanceTimersByTimeAsync(RECONNECT_NOTICE_MS - 1); });
    expect(onStreamError).not.toHaveBeenCalled();
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(onStreamError).toHaveBeenCalledTimes(1);
    // It kept reconnecting meanwhile (0.5 s, then 1 s): a new request, a new token.
    expect(fake.requests.length).toBeGreaterThanOrEqual(2);
    fake.pushFrames(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(onStreamRecovered).toHaveBeenCalledTimes(1);
    expect(onStreamError).toHaveBeenCalledTimes(1);
  });

  test('a stream that ends is opened again by itself (the freeze of 2026-12)', async () => {
    vi.useFakeTimers();
    renderCell('/gripper/image_raw');
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    fake.pushFrames(2);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    fake.end();
    await act(async () => { await vi.advanceTimersByTimeAsync(500); });
    expect(fake.requests).toHaveLength(2);
    expect(fake.requests[1].url).not.toBe(fake.requests[0].url);
  });

  test('a lost picture whose camera the page knows to be delivering reconnects at once (sourceLive)', async () => {
    vi.useFakeTimers();
    fake.restore();
    let failing = true;
    fake = installFakeMjpegFetch({ respond: () => (failing ? { status: 502 } : null) });
    const cell = (live) => (
      <ImageGridCell bare topic="/gripper/image_raw" idx={1} isActive sourceLive={live} onClose={noop} onPlusClick={noop} />
    );
    const { rerender } = render(cell(false));
    await act(async () => { await vi.advanceTimersByTimeAsync(500 + 1000 + 2000 + 5000 + 10000); });
    const before = fake.requests.length;
    failing = false;
    rerender(cell(true));
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(fake.requests.length).toBe(before + 1);
  });

  test('the side cells still connect after the centre one', async () => {
    vi.useFakeTimers();
    render(<ImageGridCell topic="/gripper/image_raw" idx={0} isActive onClose={noop} onPlusClick={noop} />);
    await act(async () => { await vi.advanceTimersByTimeAsync(299); });
    expect(fake.requests).toHaveLength(0);
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(fake.requests).toHaveLength(1);
  });

  test('the default (not bare) cell is unchanged: close button, rounded image', async () => {
    renderCell('/gripper/image_raw');
    const img = await screen.findByRole('img');
    expect(img.className).toContain('rounded-3xl');
    expect(screen.getByRole('button', { name: 'Kamera entfernen' })).toBeInTheDocument();
  });
});
