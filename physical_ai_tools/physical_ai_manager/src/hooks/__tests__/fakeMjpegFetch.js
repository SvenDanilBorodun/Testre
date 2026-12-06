/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// A hand-fed web_video_server for the camera-stream tests (not a test file:
// vitest's include names only *.test.js / *.test.jsx). jsdom has no real
// multipart streaming, so `installFakeMjpegFetch()` replaces `fetch` with one
// that answers every request with a ReadableStream the test feeds by hand, in
// web_video_server's own wire format, and records every request with its URL,
// its abort state and a handle to push frames, end the stream or fail it. It
// also stands in for URL.createObjectURL / revokeObjectURL (jsdom has
// neither) and records which blob URLs are still alive.

import { vi } from 'vitest';

export const BOUNDARY = 'boundarydonotcross';

const enc = (s) => Uint8Array.from(s, (c) => c.charCodeAt(0));

export function fakeJpeg(n = 64, seed = 1) {
  const out = new Uint8Array(n);
  out[0] = 0xff; out[1] = 0xd8;
  for (let i = 2; i < n - 2; i += 1) out[i] = (i + seed) & 0xff;
  out[n - 2] = 0xff; out[n - 1] = 0xd9;
  return out;
}

function partBytes(payload) {
  const head = enc(`Content-type: image/jpeg\r\nX-Timestamp: 1765040000.000000\r\nContent-Length: ${payload.length}\r\n\r\n`);
  const foot = enc(`\r\n--${BOUNDARY}\r\n`);
  const out = new Uint8Array(head.length + payload.length + foot.length);
  out.set(head, 0); out.set(payload, head.length); out.set(foot, head.length + payload.length);
  return out;
}

function abortError() {
  const e = new Error('The operation was aborted.');
  e.name = 'AbortError';
  return e;
}

/**
 * Replace fetch and the object-URL functions. `respond(url)` may answer
 * `{ status }` to make a request fail with that HTTP status, or `'hang'` to
 * leave the request without an answer; the default is a 200 stream.
 */
export function installFakeMjpegFetch({ respond = () => null } = {}) {
  const requests = [];
  const created = [];
  const revoked = new Set();
  let nextBlob = 0;

  const originals = {
    fetch: globalThis.fetch,
    create: URL.createObjectURL,
    revoke: URL.revokeObjectURL,
  };

  const fetchMock = vi.fn((url, init = {}) => {
    // `at`: when it was sent (Date.now(), faked under fake timers), for rate checks.
    const req = { url: String(url), init, aborted: false, controller: null, ended: false, at: Date.now() };
    requests.push(req);
    const { signal } = init;
    const answer = respond(req.url);
    return new Promise((resolve, reject) => {
      const onAbort = () => {
        req.aborted = true;
        if (req.controller) {
          try { req.controller.error(abortError()); } catch { /* already closed */ }
        } else {
          reject(abortError());
        }
      };
      if (signal) {
        if (signal.aborted) { onAbort(); return; }
        signal.addEventListener('abort', onAbort);
      }
      if (answer === 'hang') return;
      if (answer && answer.status && answer.status !== 200) {
        resolve({
          ok: false,
          status: answer.status,
          headers: { get: () => 'text/plain' },
          body: { getReader: () => ({ read: () => Promise.resolve({ done: true }) }), cancel: () => Promise.resolve() },
        });
        return;
      }
      const body = new ReadableStream({
        start(controller) {
          req.controller = controller;
          controller.enqueue(enc(`--${BOUNDARY}\r\n`));
        },
      });
      resolve({
        ok: true,
        status: 200,
        headers: { get: (k) => (String(k).toLowerCase() === 'content-type'
          ? `multipart/x-mixed-replace;boundary=${BOUNDARY}` : null) },
        body,
      });
    });
  });

  globalThis.fetch = fetchMock;
  URL.createObjectURL = vi.fn(() => {
    nextBlob += 1;
    const u = `blob:fake/${nextBlob}`;
    created.push(u);
    return u;
  });
  URL.revokeObjectURL = vi.fn((u) => { revoked.add(u); });

  const live = () => requests.filter((r) => !r.aborted && !r.ended);

  return {
    fetchMock,
    requests,
    /** Requests neither aborted nor ended. */
    live,
    /** The newest request. */
    last: () => requests[requests.length - 1],
    /** Push `count` JPEG frames into a request's stream (default: the newest). */
    pushFrames(count = 1, req = requests[requests.length - 1], size = 64) {
      for (let i = 0; i < count; i += 1) req.controller.enqueue(partBytes(fakeJpeg(size, i + 1)));
    },
    /** Raw bytes (for split or garbled input). */
    pushRaw(bytes, req = requests[requests.length - 1]) { req.controller.enqueue(bytes); },
    /** The server closes the stream cleanly. */
    end(req = requests[requests.length - 1]) { req.ended = true; req.controller.close(); },
    /** The connection breaks. */
    fail(req = requests[requests.length - 1]) { req.ended = true; req.controller.error(new TypeError('network error')); },
    created,
    revoked,
    /** Blob URLs created and not revoked. */
    alive: () => created.filter((u) => !revoked.has(u)),
    restore() {
      globalThis.fetch = originals.fetch;
      URL.createObjectURL = originals.create;
      URL.revokeObjectURL = originals.revoke;
    },
  };
}

/** The most requests sent within any half-open window of `windowMs`. */
export function mostInAnyWindow(requests, windowMs) {
  const times = requests.map((r) => r.at).sort((a, b) => a - b);
  let most = 0;
  times.forEach((t, i) => {
    let n = 0;
    for (let j = i; j < times.length && times[j] < t + windowMs; j += 1) n += 1;
    most = Math.max(most, n);
  });
  return most;
}

/** The `t` token of a stream request URL. */
export function tokenOf(url) {
  const m = /[?&]t=([^&]+)/.exec(url);
  return m ? m[1] : null;
}
