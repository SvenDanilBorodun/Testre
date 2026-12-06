/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The one reader of every camera picture on the page (release 2.41.9).
//
// Why: an MJPEG stream given to an `<img src>` fires ONE `load` (the first
// frame) and NO `error` when the stream ends cleanly, resets or stays open but
// silent (measured in Chromium 151) — the picture keeps its last frame. A
// web_video_server crash (the bringup launch respawns it after 2 s) ended every
// stream, and no view reconnected: the picture froze until a tab switch
// remounted it with a new URL. Re-setting the same URL does not reconnect
// either (Chromium reuses the image), so every attempt carries its own token.
//
// What: `useMjpegStream(url, imgRef, options)` fetches the stream itself (one
// connection at a time, same-origin with the default credentials, so the Pi's
// robot-login cookie goes along), reads every frame through the pure parser in
// utils/mjpegStream.js and puts it into the EXISTING `<img>` by setting
// `img.src` to a blob URL through the ref — never through React state, so a
// frame re-renders nothing. The previous blob URL is revoked once the new one
// has loaded (a superseded one that never loaded at once; all on unmount).
//
// It reconnects (utils/mjpegStream.js's policy: 0.5, 1, 2, 5, 10, 15 s, the
// last repeating, starting over after a frame) on a stream that ends, a broken
// connection, a non-2xx answer (a 401 tells the robot login first, through
// features/piAuth::noteUnauthorized), no first frame within
// FIRST_FRAME_TIMEOUT_MS, no frame within the stall limit (FRAME_STALL_MS, or
// the caller's `stallMs`). It disconnects while the tab is hidden and connects
// again when it shows. It answers `{ status, lost, reconnect }`: `status` is
// 'connecting' | 'live' | 'reconnecting', `lost` turns true once it has been
// reconnecting for RECONNECT_NOTICE_MS without a frame; both are set in state
// only when they change. `reconnect()` is for a caller that knows better (the
// Roboter-Studio feed's stale-topic check).
//
// The `<img>` a caller renders carries `data-stream={url}` and no `src`: the
// reader owns `src`. index.css hides such an image until its first frame, so
// its alt text never flashes.

import { useCallback, useEffect, useRef, useState } from 'react';
import { noteUnauthorized } from '../features/piAuth/piAuth';
import {
  FIRST_FRAME_TIMEOUT_MS,
  FRAME_STALL_MS,
  RECONNECT_NOTICE_MS,
  boundaryFromContentType,
  createMjpegParser,
  reconnectDelayMs,
  withStreamToken,
} from '../utils/mjpegStream';

/** How often an open connection checks for its first frame and for a stall. */
export const WATCHDOG_TICK_MS = 500;

function hiddenNow() {
  return typeof document !== 'undefined' && document.visibilityState === 'hidden';
}

function cancelBody(res) {
  try {
    if (res && res.body && typeof res.body.cancel === 'function') {
      const p = res.body.cancel();
      if (p && typeof p.catch === 'function') p.catch(() => {});
    }
  } catch { /* already closed */ }
}

// The blob URLs of one reader: the one shown and the one loading, nothing else.
function createBlobSlot(getImg) {
  let urls = [];
  let loaded = null;
  let listened = null;

  const revoke = (u) => { try { URL.revokeObjectURL(u); } catch { /* gone */ } };
  const prune = (current) => {
    urls = urls.filter((u) => {
      if (u === current || u === loaded) return true;
      revoke(u);
      return false;
    });
  };
  const onLoad = (e) => {
    const src = e.currentTarget && e.currentTarget.getAttribute('src');
    if (!urls.includes(src)) return;
    loaded = src;
    prune(src);
  };
  const listen = (img) => {
    if (img === listened) return;
    if (listened) listened.removeEventListener('load', onLoad);
    listened = img;
    if (img) img.addEventListener('load', onLoad);
  };

  return {
    show(frame) {
      const img = getImg();
      if (!img || typeof URL === 'undefined' || typeof URL.createObjectURL !== 'function') return;
      listen(img);
      let u;
      try {
        u = URL.createObjectURL(new Blob([frame.bytes], { type: frame.type || 'image/jpeg' }));
      } catch {
        return;
      }
      urls.push(u);
      img.src = u;
      prune(u);
    },
    clear() {
      const img = listened || getImg();
      if (img && urls.includes(img.getAttribute('src'))) img.removeAttribute('src');
      urls.forEach(revoke);
      urls = [];
      loaded = null;
      listen(null);
    },
  };
}

// One reader for one URL: the connection, its watchdog, the reconnect wait and
// the lost notice. Plain closures; the hook only starts and disposes it.
function startReader({ url, getImg, stallMs, startDelayMs, nextAttempt, report }) {
  let disposed = false;
  let ctrl = null;
  let watchdog = null;
  let retryTimer = null;
  let lostTimer = null;
  let failures = 0;
  let phase = 'connecting';
  let hidden = hiddenNow();
  const blobs = createBlobSlot(getImg);

  const setPhase = (next) => { phase = next; report.status(next); };

  function clearLostTimer() {
    if (lostTimer) { clearTimeout(lostTimer); lostTimer = null; }
  }

  function markReconnecting() {
    setPhase('reconnecting');
    if (!lostTimer && !report.isLost()) {
      lostTimer = setTimeout(() => { lostTimer = null; if (!disposed) report.lost(true); }, RECONNECT_NOTICE_MS);
    }
  }

  function markLive() {
    clearLostTimer();
    report.lost(false);
    setPhase('live');
  }

  function closeConnection() {
    if (watchdog) { clearInterval(watchdog); watchdog = null; }
    if (ctrl) {
      const c = ctrl;
      ctrl = null;
      try { c.abort(); } catch { /* already aborted */ }
    }
  }

  function clearRetry() {
    if (retryTimer) { clearTimeout(retryTimer); retryTimer = null; }
  }

  function connectLater(delay) {
    clearRetry();
    retryTimer = setTimeout(() => { retryTimer = null; connect(); }, delay);
  }

  function fail(c) {
    if (disposed || c !== ctrl) return;
    closeConnection();
    failures += 1;
    markReconnecting();
    if (!hidden) connectLater(reconnectDelayMs(failures));
  }

  async function read(c, requestUrl, watch) {
    let res;
    try {
      res = await fetch(requestUrl, { signal: c.signal, cache: 'no-store' });
    } catch {
      fail(c);
      return;
    }
    if (c !== ctrl) { cancelBody(res); return; }
    if (!res || !res.ok || !res.body || typeof res.body.getReader !== 'function') {
      if (res && res.status === 401) noteUnauthorized();
      cancelBody(res);
      fail(c);
      return;
    }
    const type = res.headers && typeof res.headers.get === 'function' ? res.headers.get('content-type') : null;
    const parser = createMjpegParser({ boundary: boundaryFromContentType(type) });
    let reader;
    try {
      reader = res.body.getReader();
    } catch {
      fail(c);
      return;
    }
    try {
      for (;;) {
        // eslint-disable-next-line no-await-in-loop
        const { done, value } = await reader.read();
        if (c !== ctrl) {
          const p = reader.cancel();
          if (p && typeof p.catch === 'function') p.catch(() => {});
          return;
        }
        if (done) { fail(c); return; }
        const frames = parser.push(value);
        if (frames.length) {
          // A chunk holding several frames is a backlog: only the newest is shown.
          blobs.show(frames[frames.length - 1]);
          watch.lastFrameAt = Date.now();
          failures = 0;
          if (phase !== 'live') markLive();
        }
      }
    } catch {
      fail(c);
    }
  }

  function connect() {
    if (disposed || hidden) return;
    closeConnection();
    clearRetry();
    if (typeof fetch !== 'function' || typeof AbortController !== 'function') return;
    const c = new AbortController();
    ctrl = c;
    const watch = { openedAt: Date.now(), lastFrameAt: 0 };
    watchdog = setInterval(() => {
      if (c !== ctrl) return;
      const now = Date.now();
      const silent = watch.lastFrameAt === 0
        ? now - watch.openedAt >= FIRST_FRAME_TIMEOUT_MS
        : now - watch.lastFrameAt >= stallMs;
      if (silent) fail(c);
    }, WATCHDOG_TICK_MS);
    read(c, withStreamToken(url, Date.now(), nextAttempt()), watch);
  }

  function onVisibility() {
    const nowHidden = hiddenNow();
    if (nowHidden === hidden || disposed) return;
    hidden = nowHidden;
    if (hidden) {
      closeConnection();
      clearRetry();
      clearLostTimer();
      return;
    }
    failures = 0;
    if (phase !== 'connecting') markReconnecting();
    connect();
  }

  if (typeof document !== 'undefined') document.addEventListener('visibilitychange', onVisibility);
  setPhase('connecting');
  report.lost(false);
  if (!hidden) {
    if (startDelayMs > 0) connectLater(startDelayMs);
    else connect();
  }

  return {
    reconnect() {
      if (disposed) return;
      failures = 0;
      closeConnection();
      clearRetry();
      if (phase !== 'connecting') markReconnecting();
      if (!hidden) connect();
    },
    dispose() {
      disposed = true;
      closeConnection();
      clearRetry();
      clearLostTimer();
      if (typeof document !== 'undefined') document.removeEventListener('visibilitychange', onVisibility);
      blobs.clear();
    },
  };
}

/**
 * Read the MJPEG stream at `url` (without a `t` token) into `imgRef.current`.
 * Options: `enabled` (default true), `stallMs` (default FRAME_STALL_MS),
 * `startDelayMs` (default 0: the first connection waits this long).
 */
export default function useMjpegStream(url, imgRef, { enabled = true, stallMs = FRAME_STALL_MS, startDelayMs = 0 } = {}) {
  const [status, setStatus] = useState('connecting');
  const [lost, setLost] = useState(false);
  const statusRef = useRef('connecting');
  const lostRef = useRef(false);
  const attemptRef = useRef(0);
  const readerRef = useRef(null);

  // Stable reporters: state is written only when a value changes.
  const reportRef = useRef(null);
  if (!reportRef.current) {
    reportRef.current = {
      status(next) {
        if (statusRef.current === next) return;
        statusRef.current = next;
        setStatus(next);
      },
      lost(next) {
        if (lostRef.current === next) return;
        lostRef.current = next;
        setLost(next);
      },
      isLost: () => lostRef.current,
    };
  }

  const active = Boolean(enabled && url);

  useEffect(() => {
    const report = reportRef.current;
    if (!active) {
      report.status('connecting');
      report.lost(false);
      return undefined;
    }
    const reader = startReader({
      url,
      getImg: () => (imgRef ? imgRef.current : null),
      stallMs: Number.isFinite(stallMs) && stallMs > 0 ? stallMs : FRAME_STALL_MS,
      startDelayMs: Number.isFinite(startDelayMs) && startDelayMs > 0 ? startDelayMs : 0,
      nextAttempt: () => {
        const n = attemptRef.current;
        attemptRef.current += 1;
        return n;
      },
      report,
    });
    readerRef.current = reader;
    return () => {
      reader.dispose();
      if (readerRef.current === reader) readerRef.current = null;
    };
  }, [active, url, stallMs, startDelayMs, imgRef]);

  const reconnect = useCallback(() => {
    if (readerRef.current) readerRef.current.reconnect();
  }, []);

  return { status, lost, reconnect };
}
