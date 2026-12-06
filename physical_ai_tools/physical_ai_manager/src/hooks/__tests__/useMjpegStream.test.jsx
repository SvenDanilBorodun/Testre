/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// useMjpegStream (release 2.41.9): the one reader of every camera picture on
// the page. Measured in Chromium 151: an MJPEG `<img>` fires one `load` and no
// `error` when its stream ends, resets or stays open but silent, so the picture
// froze until a tab switch remounted it. The reader fetches the stream itself,
// shows every frame in the existing <img> through a blob URL (never through
// React state), and reconnects: on a stream that ends, a broken connection, a
// non-2xx answer (401 tells the robot login first), no first frame, a stall.
// Hidden tab → disconnected; visible → connected again. One connection at a time.

import React, { useRef } from 'react';
import { act, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import useMjpegStream, { WATCHDOG_TICK_MS } from '../useMjpegStream';
import {
  FIRST_FRAME_TIMEOUT_MS,
  FRAME_STALL_MS,
  RECONNECT_NOTICE_MS,
  SOURCE_LIVE_RETRY_MS,
} from '../../utils/mjpegStream';
import { installFakeMjpegFetch, mostInAnyWindow, tokenOf } from './fakeMjpegFetch';

const mockNoteUnauthorized = vi.fn();
vi.mock('../../features/piAuth/piAuth', () => ({
  __esModule: true,
  noteUnauthorized: () => mockNoteUnauthorized(),
}));

const URL_BASE = '/video/stream?quality=70&type=ros_compressed&default_transport=compressed&topic=/scene/image_raw';

let probeCommits = 0;
let api = null;

function Probe({ url = URL_BASE, options }) {
  probeCommits += 1;
  const ref = useRef(null);
  const s = useMjpegStream(url, ref, options);
  api = s;
  return <img ref={ref} alt="Kamera" data-status={s.status} data-lost={s.lost ? 'true' : 'false'} />;
}

let fake;

// Let the read loop and the fake stream exchange their promises.
async function flush(ms = 0) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}

function setHidden(hidden) {
  Object.defineProperty(document, 'visibilityState', { value: hidden ? 'hidden' : 'visible', configurable: true });
  act(() => { document.dispatchEvent(new Event('visibilitychange')); });
}

beforeEach(() => {
  vi.useFakeTimers();
  probeCommits = 0;
  api = null;
  mockNoteUnauthorized.mockClear();
  fake = installFakeMjpegFetch();
});

afterEach(() => {
  fake.restore();
  vi.useRealTimers();
  Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
});

const img = () => screen.getByRole('img', { name: 'Kamera' });

describe('useMjpegStream — frames', () => {
  it('fetches the stream with a token, same-origin, and shows each frame through a blob URL', async () => {
    render(<Probe />);
    await flush();
    expect(fake.requests).toHaveLength(1);
    const req = fake.requests[0];
    expect(req.url.startsWith(`${URL_BASE}&t=`)).toBe(true);
    expect(tokenOf(req.url)).toMatch(/^\d+-0$/);
    expect(req.init.credentials).toBeUndefined(); // the default: same-origin cookies go along
    expect(req.init.signal).toBeDefined();
    expect(img().dataset.status).toBe('connecting');
    fake.pushFrames(1);
    await flush();
    expect(img().getAttribute('src')).toBe('blob:fake/1');
    expect(img().dataset.status).toBe('live');
    fake.pushFrames(1);
    await flush();
    expect(img().getAttribute('src')).toBe('blob:fake/2');
  });

  it('frames cause no React re-render: only the status change does', async () => {
    render(<Probe />);
    await flush();
    const countBefore = probeCommits;
    fake.pushFrames(1);
    await flush();
    const countLive = probeCommits;
    expect(countLive - countBefore).toBe(1); // connecting → live
    for (let i = 0; i < 60; i += 1) {
      fake.pushFrames(1);
      // eslint-disable-next-line no-await-in-loop
      await flush(33);
    }
    expect(fake.created.length).toBe(61);
    expect(probeCommits).toBe(countLive);
  });

  it('revokes the previous blob URL once the new one has loaded, and a superseded one at once', async () => {
    render(<Probe />);
    await flush();
    fake.pushFrames(1);
    await flush();
    act(() => { img().dispatchEvent(new Event('load')); }); // blob:fake/1 shown
    fake.pushFrames(1);
    await flush();
    expect(fake.alive()).toEqual(['blob:fake/1', 'blob:fake/2']);
    fake.pushFrames(1); // blob:fake/2 never loaded: superseded
    await flush();
    expect(fake.alive()).toEqual(['blob:fake/1', 'blob:fake/3']);
    act(() => { img().dispatchEvent(new Event('load')); }); // blob:fake/3 shown
    expect(fake.alive()).toEqual(['blob:fake/3']);
  });
});

describe('useMjpegStream — reconnecting', () => {
  it('a stream that ends is opened again after the first delay, with a new token', async () => {
    render(<Probe />);
    await flush();
    fake.pushFrames(2);
    await flush();
    fake.end();
    await flush();
    expect(img().dataset.status).toBe('reconnecting');
    expect(fake.requests).toHaveLength(1);
    await flush(499);
    expect(fake.requests).toHaveLength(1);
    await flush(1);
    expect(fake.requests).toHaveLength(2);
    expect(tokenOf(fake.requests[1].url)).not.toBe(tokenOf(fake.requests[0].url));
    expect(tokenOf(fake.requests[1].url)).toMatch(/-1$/);
    // The last frame stays on screen while it reconnects.
    expect(img().getAttribute('src')).toBe('blob:fake/2');
    fake.pushFrames(1);
    await flush();
    expect(img().dataset.status).toBe('live');
  });

  it('a broken connection reconnects too', async () => {
    render(<Probe />);
    await flush();
    fake.pushFrames(1);
    await flush();
    fake.fail();
    await flush(500);
    expect(fake.requests).toHaveLength(2);
  });

  it('a stall (open but silent) is aborted and reconnected', async () => {
    render(<Probe />);
    await flush();
    fake.pushFrames(1);
    await flush();
    await flush(FRAME_STALL_MS - WATCHDOG_TICK_MS - 1);
    expect(fake.requests[0].aborted).toBe(false);
    await flush(WATCHDOG_TICK_MS + 1);
    expect(fake.requests[0].aborted).toBe(true);
    expect(img().dataset.status).toBe('reconnecting');
    await flush(500);
    expect(fake.requests).toHaveLength(2);
  });

  it('a caller may allow a longer stall', async () => {
    render(<Probe options={{ stallMs: 10000 }} />);
    await flush();
    fake.pushFrames(1);
    await flush();
    await flush(FRAME_STALL_MS + 2 * WATCHDOG_TICK_MS);
    expect(fake.requests[0].aborted).toBe(false);
    await flush(10000);
    expect(fake.requests[0].aborted).toBe(true);
  });

  it('a connection that never brings a first frame is given up after the first-frame timeout', async () => {
    render(<Probe />);
    await flush();
    await flush(FIRST_FRAME_TIMEOUT_MS - WATCHDOG_TICK_MS - 1);
    expect(fake.requests[0].aborted).toBe(false);
    await flush(WATCHDOG_TICK_MS + 1);
    expect(fake.requests[0].aborted).toBe(true);
    await flush(500);
    expect(fake.requests).toHaveLength(2);
  });

  it('a request that never answers is given up the same way', async () => {
    fake.restore();
    fake = installFakeMjpegFetch({ respond: () => 'hang' });
    render(<Probe />);
    await flush();
    await flush(FIRST_FRAME_TIMEOUT_MS + WATCHDOG_TICK_MS);
    expect(fake.requests[0].aborted).toBe(true);
    await flush(500);
    expect(fake.requests).toHaveLength(2);
  });

  it('a 401 tells the robot login first, then reconnects', async () => {
    fake.restore();
    fake = installFakeMjpegFetch({ respond: () => ({ status: 401 }) });
    render(<Probe />);
    await flush();
    expect(mockNoteUnauthorized).toHaveBeenCalledTimes(1);
    expect(img().dataset.status).toBe('reconnecting');
    await flush(500);
    expect(fake.requests).toHaveLength(2);
    expect(mockNoteUnauthorized).toHaveBeenCalledTimes(2);
  });

  it('another non-2xx answer reconnects without the robot login', async () => {
    fake.restore();
    fake = installFakeMjpegFetch({ respond: () => ({ status: 502 }) });
    render(<Probe />);
    await flush();
    await flush(500);
    expect(fake.requests).toHaveLength(2);
    expect(mockNoteUnauthorized).not.toHaveBeenCalled();
  });

  it('backs off 0.5, 1, 2, 5, 10, 15, 15 s while it keeps failing, and starts over after a frame', async () => {
    fake.restore();
    let failing = true;
    fake = installFakeMjpegFetch({ respond: () => (failing ? { status: 502 } : null) });
    render(<Probe />);
    await flush();
    const waits = [500, 1000, 2000, 5000, 10000, 15000, 15000];
    for (let i = 0; i < waits.length; i += 1) {
      const n = fake.requests.length;
      // eslint-disable-next-line no-await-in-loop
      await flush(waits[i] - 1);
      expect(fake.requests.length).toBe(n);
      // eslint-disable-next-line no-await-in-loop
      await flush(1);
      expect(fake.requests.length).toBe(n + 1);
    }
    failing = false;
    await flush(15000);
    fake.pushFrames(1);
    await flush();
    expect(img().dataset.status).toBe('live');
    const n = fake.requests.length;
    fake.end();
    await flush(500);
    expect(fake.requests.length).toBe(n + 1);
  });

  it('never runs two connections, whatever happens', async () => {
    render(<Probe />);
    let most = 0;
    const track = () => { most = Math.max(most, fake.live().length); };
    await flush(); track();
    fake.pushFrames(1); await flush(); track();
    act(() => { api.reconnect(); }); await flush(); track();
    act(() => { api.reconnect(); }); await flush(); track();
    fake.end(); await flush(250); track();
    act(() => { api.reconnect(); }); await flush(); track();
    await flush(600); track();
    await flush(FIRST_FRAME_TIMEOUT_MS + 1000); track();
    setHidden(true); await flush(); track();
    setHidden(false); await flush(); track();
    expect(most).toBe(1);
    expect(fake.live()).toHaveLength(1);
  });

  it('reconnect() resets the backoff: after a long outage it connects at once and the next wait is 0.5 s again', async () => {
    fake.restore();
    let failing = true;
    fake = installFakeMjpegFetch({ respond: () => (failing ? { status: 502 } : null) });
    render(<Probe />);
    await flush();
    await flush(500 + 1000 + 2000 + 5000 + 10000); // the wait is now 15 s
    const n = fake.requests.length;
    act(() => { api.reconnect(); });
    await flush();
    expect(fake.requests.length).toBe(n + 1);
    await flush(499);
    expect(fake.requests.length).toBe(n + 1);
    await flush(1);
    expect(fake.requests.length).toBe(n + 2);
    failing = false;
  });

  it('reconnect() opens a new connection at once', async () => {
    render(<Probe />);
    await flush();
    fake.pushFrames(1);
    await flush();
    act(() => { api.reconnect(); });
    await flush();
    expect(fake.requests).toHaveLength(2);
    expect(fake.requests[0].aborted).toBe(true);
  });
});

describe('useMjpegStream — lost, hidden, unmount', () => {
  it('says the picture is lost only after it has been reconnecting a while, and clears it on the next frame', async () => {
    render(<Probe />);
    await flush();
    fake.pushFrames(1);
    await flush();
    fake.end();
    await flush();
    expect(img().dataset.lost).toBe('false');
    await flush(RECONNECT_NOTICE_MS - 1);
    expect(img().dataset.lost).toBe('false');
    await flush(1);
    expect(img().dataset.lost).toBe('true');
    fake.pushFrames(1);
    await flush();
    expect(img().dataset.lost).toBe('false');
    expect(img().dataset.status).toBe('live');
  });

  it('a hidden tab disconnects and reconnects nothing; a visible one connects at once', async () => {
    render(<Probe />);
    await flush();
    fake.pushFrames(1);
    await flush();
    setHidden(true);
    await flush();
    expect(fake.requests[0].aborted).toBe(true);
    await flush(60000);
    expect(fake.requests).toHaveLength(1);
    setHidden(false);
    await flush();
    expect(fake.requests).toHaveLength(2);
    expect(tokenOf(fake.requests[1].url)).not.toBe(tokenOf(fake.requests[0].url));
  });

  it('mounted in a hidden tab, it waits for the tab to show', async () => {
    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
    render(<Probe />);
    await flush(5000);
    expect(fake.requests).toHaveLength(0);
    setHidden(false);
    await flush();
    expect(fake.requests).toHaveLength(1);
  });

  it('unmount aborts the connection and revokes every blob URL', async () => {
    const { unmount } = render(<Probe />);
    await flush();
    fake.pushFrames(1);
    await flush();
    act(() => { img().dispatchEvent(new Event('load')); });
    fake.pushFrames(1);
    await flush();
    expect(fake.alive().length).toBe(2);
    unmount();
    await flush();
    expect(fake.requests[0].aborted).toBe(true);
    expect(fake.alive()).toEqual([]);
    await flush(60000);
    expect(fake.requests).toHaveLength(1);
  });

  it('a new URL closes the old stream and clears the old picture', async () => {
    const { rerender } = render(<Probe url={URL_BASE} />);
    await flush();
    fake.pushFrames(1);
    await flush();
    expect(img().getAttribute('src')).toBe('blob:fake/1');
    rerender(<Probe url={URL_BASE.replace('/scene/', '/gripper/')} />);
    await flush();
    expect(fake.requests[0].aborted).toBe(true);
    expect(fake.requests).toHaveLength(2);
    expect(fake.requests[1].url).toContain('topic=/gripper/image_raw&t=');
    expect(img().hasAttribute('src')).toBe(false);
    expect(img().dataset.status).toBe('connecting');
  });

  it('no URL (or disabled) opens nothing', async () => {
    render(<Probe url="" />);
    await flush(10000);
    expect(fake.requests).toHaveLength(0);
    render(<Probe options={{ enabled: false }} />);
    await flush(10000);
    expect(fake.requests).toHaveLength(0);
  });

  it('paused: the connection closes, the last frame stays, no notice however long; resumed: connected at once', async () => {
    const { rerender } = render(<Probe options={{ paused: false }} />);
    await flush();
    fake.pushFrames(1);
    await flush();
    rerender(<Probe options={{ paused: true }} />);
    await flush();
    expect(fake.requests[0].aborted).toBe(true);
    expect(img().getAttribute('src')).toBe('blob:fake/1');
    await flush(60000);
    expect(fake.requests).toHaveLength(1);
    expect(img().dataset.lost).toBe('false');
    rerender(<Probe options={{ paused: false }} />);
    await flush();
    expect(fake.requests).toHaveLength(2);
    fake.pushFrames(1);
    await flush();
    expect(img().dataset.status).toBe('live');
  });

  it('paused while the picture is lost takes the notice away', async () => {
    const { rerender } = render(<Probe options={{ paused: false }} />);
    await flush();
    fake.pushFrames(1);
    await flush();
    fake.end();
    await flush(RECONNECT_NOTICE_MS);
    expect(img().dataset.lost).toBe('true');
    rerender(<Probe options={{ paused: true }} />);
    await flush();
    expect(img().dataset.lost).toBe('false');
  });

  it('mounted paused, it opens nothing until resumed', async () => {
    const { rerender } = render(<Probe options={{ paused: true }} />);
    await flush(10000);
    expect(fake.requests).toHaveLength(0);
    rerender(<Probe options={{ paused: false }} />);
    await flush();
    expect(fake.requests).toHaveLength(1);
  });

  it('a lost picture whose source is known alive reconnects at once and then every SOURCE_LIVE_RETRY_MS', async () => {
    fake.restore();
    let failing = true;
    fake = installFakeMjpegFetch({ respond: () => (failing ? { status: 502 } : null) });
    const { rerender } = render(<Probe options={{ sourceLive: false }} />);
    await flush();
    await flush(500 + 1000 + 2000 + 5000 + 10000); // lost, the wait is 15 s
    expect(img().dataset.lost).toBe('true');
    const n = fake.requests.length;
    failing = false;
    rerender(<Probe options={{ sourceLive: true }} />);
    await flush();
    expect(fake.requests.length).toBe(n + 1); // at once, not after up to 15 s
    fake.pushFrames(1);
    await flush();
    expect(img().dataset.lost).toBe('false');
    expect(img().dataset.status).toBe('live');
  });

  it('a live source keeps nudging a lost picture every SOURCE_LIVE_RETRY_MS', async () => {
    fake.restore();
    fake = installFakeMjpegFetch({ respond: () => ({ status: 502 }) });
    render(<Probe options={{ sourceLive: true }} />);
    await flush();
    await flush(500 + 1000 + 2000 + 5000 + 10000);
    const n = fake.requests.length;
    await flush(SOURCE_LIVE_RETRY_MS);
    // Each nudge starts a fresh backoff (0.5, 1, 2 s): at most four requests
    // per SOURCE_LIVE_RETRY_MS against a server that keeps refusing.
    expect(fake.requests.length).toBeGreaterThanOrEqual(n + 1);
    expect(fake.requests.length).toBeLessThanOrEqual(n + 4);
  });

  it('a steady live source keeps a refused picture at about four requests per SOURCE_LIVE_RETRY_MS (the repeat has teeth)', async () => {
    // Without the repeating nudge the backoff alone would give about 6 requests
    // in these 30 s (0.5, 1, 2, 5, 10, 15 s); with it, 4 per 5 s.
    fake.restore();
    fake = installFakeMjpegFetch({ respond: () => ({ status: 502 }) });
    render(<Probe options={{ sourceLive: true }} />);
    await flush();
    await flush(RECONNECT_NOTICE_MS); // lost: the first nudge goes out now
    const start = Date.now();
    await flush(30000);
    const inWindow = fake.requests.filter((r) => r.at >= start && r.at < start + 30000);
    expect(inWindow.length).toBeGreaterThanOrEqual(22);
    expect(inWindow.length).toBeLessThanOrEqual(25);
    expect(mostInAnyWindow(fake.requests, SOURCE_LIVE_RETRY_MS)).toBeLessThanOrEqual(4);
  });

  it.each([
    ['every 1 s', 1000],
    ['every 2 s', 2000],
  ])('a FLAPPING live source (%s) never brings a refused picture above four requests per SOURCE_LIVE_RETRY_MS', async (_label, periodMs) => {
    // /edubotics/signal_status arrives once a second, so a camera stalling near
    // its 2 s limit can flip the Aufnahme badge; every false→true flip must not
    // restart the 0.5/1/2 s backoff faster than once per SOURCE_LIVE_RETRY_MS.
    fake.restore();
    fake = installFakeMjpegFetch({ respond: () => ({ status: 502 }) });
    let live = true;
    const { rerender } = render(<Probe options={{ sourceLive: live }} />);
    await flush();
    await flush(RECONNECT_NOTICE_MS);
    for (let t = 0; t < 30000; t += periodMs) {
      live = !live;
      rerender(<Probe options={{ sourceLive: live }} />);
      // eslint-disable-next-line no-await-in-loop
      await flush(periodMs);
    }
    expect(mostInAnyWindow(fake.requests, SOURCE_LIVE_RETRY_MS)).toBeLessThanOrEqual(4);
    // ... and the source being alive still helps: more than the backoff alone (about 6).
    expect(fake.requests.length).toBeGreaterThan(10);
  });

  it('a live source leaves a live picture alone', async () => {
    render(<Probe options={{ sourceLive: true }} />);
    await flush();
    for (let i = 0; i < 15; i += 1) {
      fake.pushFrames(1);
      // eslint-disable-next-line no-await-in-loop
      await flush(1000);
    }
    expect(fake.requests).toHaveLength(1);
    expect(img().dataset.status).toBe('live');
  });

  it('a start delay holds the first connection back', async () => {
    render(<Probe options={{ startDelayMs: 300 }} />);
    await flush(299);
    expect(fake.requests).toHaveLength(0);
    await flush(1);
    expect(fake.requests).toHaveLength(1);
  });
});
