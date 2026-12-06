/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The MJPEG stream reader's pure half (release 2.41.9; no React, no DOM).
//
// Why a reader at all: every camera picture on the page is a web_video_server
// MJPEG stream (`multipart/x-mixed-replace`) behind nginx's `/video/stream`.
// Given to an `<img>` directly, Chromium fires ONE `load` (the first frame) and
// NO `error` when that stream ends cleanly, resets or stays open but silent: the
// picture just keeps its last frame. web_video_server is respawned by the
// bringup launch after a crash, which ends every stream, so a picture froze
// until the student switched tabs (a remount built a new URL). The reader
// (hooks/useMjpegStream.js) fetches the stream itself, sees every frame through
// the parser below, and reconnects by the policy below.
//
// The wire is web_video_server's own (multipart_stream.cpp): `--B\r\n` once,
// then per part the headers `Content-type`, `X-Timestamp` and `Content-Length`
// (sendPartHeader always sends it), a blank line, the payload and `\r\n--B\r\n`
// (sendPartFooter). The parser reads a part by its Content-Length and checks
// that the next delimiter follows; it falls back to the next delimiter when a
// part names no length, resyncs to the next delimiter after anything it cannot
// read, and never throws.

// ── the reconnect policy ─────────────────────────────────────────────────────

/** Wait before the n-th reconnect in a row (the last value repeats). */
export const RECONNECT_DELAYS_MS = Object.freeze([500, 1000, 2000, 5000, 10000, 15000]);

/** A connection with no frame this long after it was opened is given up. */
export const FIRST_FRAME_TIMEOUT_MS = 8000;

/** A connection with no new frame this long is given up (a caller may pass more). */
export const FRAME_STALL_MS = 4000;

/**
 * A picture that has been reconnecting this long, with no frame meanwhile, is
 * „lost": the views say so in German and ImageGridCell reports `onStreamError`.
 * Shorter than a stall, longer than a quick respawn's first retry.
 */
export const RECONNECT_NOTICE_MS = 2000;

/**
 * A lost picture whose SOURCE the page knows to be alive (the Roboter-Studio
 * feed's ROS-side ping, the Aufnahme tiles' /edubotics/signal_status) does not
 * wait out the backoff (up to 15 s after a long outage): it gets a fresh
 * backoff at the earliest this long after its failures began (or its last
 * fresh backoff), and again this often while it stays lost. Resets spaced this
 * far apart keep any `sourceLive` pattern to at most four requests per 5 s.
 */
export const SOURCE_LIVE_RETRY_MS = 5000;

/** The delay before reconnect number `failures` (1 = the first after a frame). */
export function reconnectDelayMs(failures) {
  const n = Number.isFinite(failures) ? Math.floor(failures) : 1;
  const idx = Math.min(Math.max(n, 1), RECONNECT_DELAYS_MS.length) - 1;
  return RECONNECT_DELAYS_MS[idx];
}

/**
 * The per-attempt token: every connection is a URL of its own, because
 * Chromium reuses an image (and a cache may reuse a response) for the same URL.
 */
export function streamToken(nowMs, attempt) {
  return `${Math.floor(nowMs)}-${attempt}`;
}

/** `url` with the attempt's `t` parameter appended. */
export function withStreamToken(url, nowMs, attempt) {
  const sep = String(url).includes('?') ? '&' : '?';
  return `${url}${sep}t=${streamToken(nowMs, attempt)}`;
}

/**
 * The one builder of a camera stream URL. The shape is web_video_server's:
 * `quality` (when given), `type=ros_compressed` (the robot's own JPEG bytes
 * passed through), `default_transport=compressed` and the BARE topic: the
 * compressed transport appends `/compressed` itself, so a suffixed name would
 * subscribe to `<topic>/compressed/compressed`, which nobody publishes. The
 * topic goes in raw, never URL-encoded: web_video_server does not decode its
 * query (2.41.9, the Startseite hero), and a ROS topic name holds only letters,
 * digits, `_` and `/`. `base` is utils/piMode.js::videoStreamBase (`/video`).
 * The URL carries no `t`: the reader adds one per attempt.
 */
export function videoStreamUrl(topic, { base = '/video', quality } = {}) {
  if (typeof topic !== 'string' || !topic.trim()) return '';
  const name = topic.trim();
  const bare = name.endsWith('/compressed') ? name.slice(0, -'/compressed'.length) : name;
  const q = quality === undefined || quality === null ? '' : `quality=${quality}&`;
  return `${base}/stream?${q}type=ros_compressed&default_transport=compressed&topic=${bare}`;
}

/** The boundary a `multipart/*` Content-Type names, or null. */
export function boundaryFromContentType(contentType) {
  if (typeof contentType !== 'string') return null;
  const m = /;\s*boundary\s*=\s*("([^"]+)"|([^;\s]+))/i.exec(contentType);
  if (!m) return null;
  return m[2] || m[3] || null;
}

// ── the multipart parser ─────────────────────────────────────────────────────

/** The parser never holds more than this (a stream with no boundary in sight is dropped and resynced). */
export const MAX_BUFFER_BYTES = 8 * 1024 * 1024;

/** A part's header block longer than this is garbage. */
export const MAX_HEADER_BYTES = 8 * 1024;

const CR = 13;
const LF = 10;
const DASH = 45;
const MAX_BOUNDARY_LINE = 200;

function ascii(s) {
  const out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i += 1) out[i] = s.charCodeAt(i) & 0xff;
  return out;
}

function text(buf, from, to) {
  let s = '';
  for (let i = from; i < to; i += 1) s += String.fromCharCode(buf[i]);
  return s;
}

/** First index of `pat` in `buf[from, to)`, or -1. */
function indexOfBytes(buf, pat, from, to) {
  const m = pat.length;
  const last = to - m;
  if (last < from) return -1;
  // A view bounded at `to`, so a native search never runs into stale capacity.
  const view = buf.subarray(0, to);
  const first = pat[0];
  let i = from;
  while (i <= last) {
    const j = view.indexOf(first, i);
    if (j < 0 || j > last) return -1;
    let k = 1;
    while (k < m && buf[j + k] === pat[k]) k += 1;
    if (k === m) return j;
    i = j + 1;
  }
  return -1;
}

/** Index just past the line end at or after `from` (CRLF or LF), or -1. */
function lineEnd(buf, from, to) {
  if (from >= to) return -1;
  const j = buf.subarray(0, to).indexOf(LF, from);
  if (j < 0 || j >= to) return -1;
  return j + 1;
}

/**
 * A parser fed Uint8Array chunks; `push(chunk)` answers the frames completed by
 * that chunk as `{ bytes, type }` (`bytes` a copy, never a view of the buffer).
 */
export function createMjpegParser({ boundary = null, maxBufferBytes = MAX_BUFFER_BYTES } = {}) {
  const maxPartBytes = Math.floor(maxBufferBytes / 2);
  let buf = new Uint8Array(Math.min(64 * 1024, maxBufferBytes));
  let start = 0;
  let end = 0;
  let delim = boundary ? ascii(`--${boundary}`) : null;
  // 'boundary' → 'headers' → 'body' (by length) or 'scan' (to the next delimiter)
  let state = 'boundary';
  let partLength = 0;
  let partType = 'image/jpeg';
  let scanFrom = 0;
  const stats = { frames: 0, resyncs: 0, droppedBytes: 0 };

  function append(chunk) {
    const n = chunk.length;
    if (end + n > buf.length) {
      if (start > 0) {
        buf.copyWithin(0, start, end);
        end -= start;
        scanFrom = Math.max(0, scanFrom - start);
        start = 0;
      }
      if (end + n > buf.length) {
        let size = buf.length;
        while (size < end + n) size *= 2;
        const grown = new Uint8Array(size);
        grown.set(buf.subarray(0, end));
        buf = grown;
      }
    }
    buf.set(chunk, end);
    end += n;
  }

  function resync() {
    stats.resyncs += 1;
    state = 'boundary';
  }

  function dropAll() {
    stats.droppedBytes += end - start;
    start = 0;
    end = 0;
    scanFrom = 0;
    resync();
  }

  // Learn the boundary from the first line that starts with `--` (a server
  // that named none in its Content-Type). Returns false to wait for more bytes.
  function learnBoundary() {
    const view = buf.subarray(0, end);
    let i = start;
    while (i < end - 1) {
      const j = view.indexOf(DASH, i);
      if (j < 0 || j >= end - 1) break;
      const atLineStart = j === start || buf[j - 1] === LF;
      if (atLineStart && buf[j + 1] === DASH) {
        const le = lineEnd(buf, j, end);
        if (le < 0) {
          if (end - j > MAX_BOUNDARY_LINE) { start = j + 2; return true; }
          start = j;
          return false;
        }
        let stop = le - 1;
        if (stop > j && buf[stop - 1] === CR) stop -= 1;
        const name = text(buf, j + 2, stop).trim();
        if (name && name.length <= MAX_BOUNDARY_LINE) {
          delim = ascii(`--${name}`);
          start = j;
          return true;
        }
      }
      i = j + 1;
    }
    // Nothing yet: keep only a possible line start.
    const keep = Math.max(start, end - 1);
    stats.droppedBytes += keep - start;
    start = keep;
    return false;
  }

  function step(frames) {
    if (state === 'boundary') {
      if (!delim && !learnBoundary()) return false;
      if (!delim) return true;
      const idx = indexOfBytes(buf, delim, start, end);
      if (idx < 0) {
        const keep = Math.max(start, end - delim.length + 1);
        if (keep - start > 2) stats.droppedBytes += keep - start;
        start = keep;
        return false;
      }
      if (idx - start > 2) { stats.resyncs += 1; stats.droppedBytes += idx - start; }
      const le = lineEnd(buf, idx + delim.length, end);
      if (le < 0) {
        start = idx;
        if (end - idx > delim.length + MAX_BOUNDARY_LINE) { start = idx + delim.length; resync(); return true; }
        return false;
      }
      start = le;
      state = 'headers';
      return true;
    }

    if (state === 'headers') {
      // An empty header block: the blank line comes first.
      let headEnd;
      let bodyStart;
      if (end - start >= 2 && buf[start] === CR && buf[start + 1] === LF) {
        headEnd = start; bodyStart = start + 2;
      } else if (end - start >= 1 && buf[start] === LF) {
        headEnd = start; bodyStart = start + 1;
      } else {
        const crlf = indexOfBytes(buf, ascii('\r\n\r\n'), start, Math.min(end, start + MAX_HEADER_BYTES + 4));
        const lflf = indexOfBytes(buf, ascii('\n\n'), start, Math.min(end, start + MAX_HEADER_BYTES + 2));
        if (crlf < 0 && lflf < 0) {
          if (end - start > MAX_HEADER_BYTES) resync();
          return state !== 'headers';
        }
        if (crlf >= 0 && (lflf < 0 || crlf <= lflf)) { headEnd = crlf; bodyStart = crlf + 4; } else { headEnd = lflf; bodyStart = lflf + 2; }
      }
      // A delimiter inside the header block: what came before it was garbage.
      const inner = delim ? indexOfBytes(buf, delim, start, headEnd) : -1;
      if (inner >= 0) { start = inner; resync(); return true; }
      let length = null;
      let lengthBad = false;
      partType = 'image/jpeg';
      text(buf, start, headEnd).split(/\r?\n/).forEach((line) => {
        const colon = line.indexOf(':');
        if (colon <= 0) return;
        const name = line.slice(0, colon).trim().toLowerCase();
        const value = line.slice(colon + 1).trim();
        if (name === 'content-length') {
          if (/^\d{1,10}$/.test(value) && Number(value) <= maxPartBytes) length = Number(value);
          else lengthBad = true;
        } else if (name === 'content-type' && value) {
          partType = value.split(';')[0].trim() || 'image/jpeg';
        }
      });
      if (lengthBad) { start = bodyStart; resync(); return true; }
      start = bodyStart;
      if (length !== null) {
        partLength = length;
        state = 'body';
      } else if (delim) {
        scanFrom = start;
        state = 'scan';
      } else {
        resync();
      }
      return true;
    }

    if (state === 'body') {
      // The part, then the next delimiter (with its CRLF) must follow.
      const need = partLength + 2 + delim.length;
      if (end - start < need) return false;
      const after = start + partLength;
      const followedBy = (offset) => {
        for (let k = 0; k < delim.length; k += 1) if (buf[after + offset + k] !== delim[k]) return false;
        return true;
      };
      const ok = followedBy(0)
        || (buf[after] === CR && buf[after + 1] === LF && followedBy(2))
        || (buf[after] === LF && followedBy(1));
      if (ok) {
        frames.push({ bytes: buf.slice(start, after), type: partType });
        stats.frames += 1;
        start = after;
      } else {
        // The Content-Length lied: drop the part and look for the next delimiter.
        stats.droppedBytes += partLength;
      }
      if (!ok) resync(); else state = 'boundary';
      return true;
    }

    // 'scan': the part ends at CRLF + delimiter.
    const pat = new Uint8Array(delim.length + 2);
    pat[0] = CR; pat[1] = LF; pat.set(delim, 2);
    const idx = indexOfBytes(buf, pat, Math.max(start, scanFrom), end);
    if (idx < 0) {
      scanFrom = Math.max(start, end - pat.length + 1);
      return false;
    }
    if (idx - start <= maxPartBytes) {
      frames.push({ bytes: buf.slice(start, idx), type: partType });
      stats.frames += 1;
    } else {
      stats.droppedBytes += idx - start;
      stats.resyncs += 1;
    }
    start = idx;
    state = 'boundary';
    return true;
  }

  function push(chunk) {
    const frames = [];
    if (!chunk || !chunk.length) return frames;
    try {
      if ((end - start) + chunk.length > maxBufferBytes) dropAll();
      append(chunk);
      let guard = 0;
      while (step(frames)) {
        guard += 1;
        if (guard > 100000) { dropAll(); break; }
      }
      if (end - start > maxBufferBytes) dropAll();
      if (start === end) { start = 0; end = 0; scanFrom = 0; }
    } catch {
      // Never throw out of the read loop: drop what is buffered and resync.
      dropAll();
    }
    return frames;
  }

  return {
    push,
    get bufferedBytes() { return end - start; },
    stats,
  };
}
