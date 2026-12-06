/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The MJPEG stream reader's pure half (release 2.41.9): the multipart parser
// that turns web_video_server's `multipart/x-mixed-replace` body into JPEG
// frames, and the reconnect policy. The wire is web_video_server's own
// (multipart_stream.cpp): `--B\r\n` once, then per part `Content-type`,
// `X-Timestamp` and `Content-Length` headers, a blank line, the payload, and
// `\r\n--B\r\n`.

import { describe, expect, it } from 'vitest';
import {
  FIRST_FRAME_TIMEOUT_MS,
  FRAME_STALL_MS,
  MAX_BUFFER_BYTES,
  RECONNECT_DELAYS_MS,
  RECONNECT_NOTICE_MS,
  boundaryFromContentType,
  createMjpegParser,
  reconnectDelayMs,
  streamToken,
  videoStreamUrl,
  withStreamToken,
} from '../mjpegStream';

const B = 'boundarydonotcross';
const enc = (s) => Uint8Array.from(s, (c) => c.charCodeAt(0));

function jpeg(n, seed = 1) {
  const out = new Uint8Array(n);
  out[0] = 0xff; out[1] = 0xd8;
  for (let i = 2; i < n - 2; i += 1) out[i] = (i * 31 + seed * 7) & 0xff;
  out[n - 2] = 0xff; out[n - 1] = 0xd9;
  return out;
}

function concat(...parts) {
  const total = parts.reduce((a, p) => a + p.length, 0);
  const out = new Uint8Array(total);
  let o = 0;
  parts.forEach((p) => { out.set(p, o); o += p.length; });
  return out;
}

// One part exactly as web_video_server writes it, after the opening delimiter.
function part(payload, { type = 'image/jpeg', length = payload.length, withLength = true } = {}) {
  const head = `Content-type: ${type}\r\nX-Timestamp: 1765040000.123456\r\n`
    + (withLength ? `Content-Length: ${length}\r\n` : '') + '\r\n';
  return concat(enc(head), payload, enc(`\r\n--${B}\r\n`));
}

const opening = () => enc(`--${B}\r\n`);

function feedAll(parser, bytes, cuts) {
  const frames = [];
  let last = 0;
  [...cuts, bytes.length].forEach((cut) => {
    frames.push(...parser.push(bytes.subarray(last, cut)));
    last = cut;
  });
  return frames;
}

const same = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);

describe('the multipart parser', () => {
  it('yields each JPEG of a web_video_server stream, byte for byte', () => {
    const f1 = jpeg(1000, 1);
    const f2 = jpeg(2048, 2);
    const parser = createMjpegParser({ boundary: B });
    const frames = parser.push(concat(opening(), part(f1), part(f2)));
    expect(frames).toHaveLength(2);
    expect(same(frames[0].bytes, f1)).toBe(true);
    expect(same(frames[1].bytes, f2)).toBe(true);
    expect(frames[0].type).toBe('image/jpeg');
  });

  it('is correct across every split of the stream, headers split across chunks included', () => {
    const f1 = jpeg(300, 3);
    const f2 = jpeg(257, 4);
    const f3 = jpeg(511, 5);
    const bytes = concat(opening(), part(f1), part(f2), part(f3));
    // Every single cut point, then cuts every 1..13 bytes.
    for (let cut = 1; cut < bytes.length; cut += 1) {
      const frames = feedAll(createMjpegParser({ boundary: B }), bytes, [cut]);
      expect(frames.map((f) => f.bytes.length)).toEqual([300, 257, 511]);
      expect(same(frames[2].bytes, f3)).toBe(true);
    }
    for (let step = 1; step <= 13; step += 1) {
      const cuts = [];
      for (let c = step; c < bytes.length; c += step) cuts.push(c);
      const frames = feedAll(createMjpegParser({ boundary: B }), bytes, cuts);
      expect(frames.map((f) => f.bytes.length)).toEqual([300, 257, 511]);
      expect(same(frames[0].bytes, f1) && same(frames[1].bytes, f2) && same(frames[2].bytes, f3)).toBe(true);
    }
  });

  it('a frame is a copy: later chunks never change a frame already handed out', () => {
    const parser = createMjpegParser({ boundary: B });
    const f1 = jpeg(400, 6);
    const [frame] = parser.push(concat(opening(), part(f1)));
    for (let i = 0; i < 50; i += 1) parser.push(part(jpeg(400, 7 + i)));
    expect(same(frame.bytes, f1)).toBe(true);
  });

  it('learns the boundary from the stream when the Content-Type named none', () => {
    const f1 = jpeg(120, 8);
    const parser = createMjpegParser({ boundary: null });
    const frames = parser.push(concat(opening(), part(f1), part(jpeg(80, 9))));
    expect(frames.map((f) => f.bytes.length)).toEqual([120, 80]);
  });

  it('resyncs past garbage before the first boundary and between parts, and never throws', () => {
    const f1 = jpeg(200, 10);
    const f2 = jpeg(220, 11);
    const parser = createMjpegParser({ boundary: B });
    const garbage = enc('HTTP noise \x00\x01\x02 not a part at all');
    const frames = parser.push(concat(garbage, opening(), part(f1), garbage, enc(`--${B}\r\n`), part(f2)));
    expect(frames.map((f) => f.bytes.length)).toEqual([200, 220]);
    expect(parser.stats.resyncs).toBeGreaterThan(0);
  });

  it('drops a part whose Content-Length lies (too short or too long) and finds the next one', () => {
    const good = jpeg(150, 12);
    const short = part(jpeg(300, 13), { length: 100 });
    const long = part(jpeg(300, 14), { length: 330 });
    for (const bad of [short, long]) {
      const parser = createMjpegParser({ boundary: B });
      const frames = parser.push(concat(opening(), bad, part(good)));
      expect(frames.map((f) => f.bytes.length)).toEqual([150]);
      expect(same(frames[0].bytes, good)).toBe(true);
    }
  });

  it('a garbled header block or a nonsense Content-Length is skipped, not fatal', () => {
    const good = jpeg(90, 15);
    const garbled = concat(enc('Content-type: image/jpeg\r\nContent-Length: zwölf\r\n\r\n'), jpeg(12, 16), enc(`\r\n--${B}\r\n`));
    const huge = concat(enc(`Content-Length: ${MAX_BUFFER_BYTES * 4}\r\n\r\n`), jpeg(40, 17), enc(`\r\n--${B}\r\n`));
    const parser = createMjpegParser({ boundary: B });
    const frames = parser.push(concat(opening(), garbled, huge, part(good)));
    expect(frames.map((f) => f.bytes.length)).toEqual([90]);
  });

  it('without a Content-Length the part ends at the next boundary', () => {
    const f1 = jpeg(333, 18);
    const parser = createMjpegParser({ boundary: B });
    const bytes = concat(opening(), part(f1, { withLength: false }), part(jpeg(44, 19)));
    const frames = feedAll(parser, bytes, [10, 100, 200, 300, 350]);
    expect(frames.map((f) => f.bytes.length)).toEqual([333, 44]);
    expect(same(frames[0].bytes, f1)).toBe(true);
  });

  it('bounds its buffer: a stream with no boundary in sight never holds more than the bound', () => {
    const parser = createMjpegParser({ boundary: B, maxBufferBytes: 64 * 1024 });
    const chunk = new Uint8Array(16 * 1024).fill(0x41);
    for (let i = 0; i < 200; i += 1) {
      expect(parser.push(chunk)).toEqual([]);
      expect(parser.bufferedBytes).toBeLessThanOrEqual(64 * 1024);
    }
    // ... and still reads a real part once one arrives.
    const f1 = jpeg(100, 20);
    expect(parser.push(concat(opening(), part(f1))).map((f) => f.bytes.length)).toEqual([100]);
  });

  it('bounds its buffer in a body with no Content-Length and no closing boundary', () => {
    const parser = createMjpegParser({ boundary: B, maxBufferBytes: 64 * 1024 });
    parser.push(concat(opening(), enc('Content-type: image/jpeg\r\n\r\n')));
    const chunk = new Uint8Array(8 * 1024).fill(0x42);
    for (let i = 0; i < 100; i += 1) {
      parser.push(chunk);
      expect(parser.bufferedBytes).toBeLessThanOrEqual(64 * 1024);
    }
    const f1 = jpeg(64, 21);
    expect(parser.push(concat(enc(`\r\n--${B}\r\n`), part(f1))).map((f) => f.bytes.length)).toContain(64);
  });

  it('keeps the part type (a PNG transport) and defaults to JPEG', () => {
    const parser = createMjpegParser({ boundary: B });
    const frames = parser.push(concat(opening(), part(jpeg(30, 22), { type: 'image/png' })));
    expect(frames[0].type).toBe('image/png');
  });
});

describe('the boundary of a Content-Type', () => {
  it('reads web_video_server\'s header, quoted or not, any case', () => {
    expect(boundaryFromContentType(`multipart/x-mixed-replace;boundary=${B}`)).toBe(B);
    expect(boundaryFromContentType(`multipart/x-mixed-replace; Boundary="${B}"`)).toBe(B);
    expect(boundaryFromContentType('image/jpeg')).toBeNull();
    expect(boundaryFromContentType(null)).toBeNull();
  });
});

describe('the reconnect policy', () => {
  it('waits 0.5, 1, 2, 5, 10, 15 s and then 15 s again', () => {
    expect(RECONNECT_DELAYS_MS).toEqual([500, 1000, 2000, 5000, 10000, 15000]);
    expect([1, 2, 3, 4, 5, 6, 7, 20].map(reconnectDelayMs)).toEqual([500, 1000, 2000, 5000, 10000, 15000, 15000, 15000]);
  });

  it('a count of no failures (reset by a frame) starts at the first delay again', () => {
    expect(reconnectDelayMs(0)).toBe(500);
    expect(reconnectDelayMs(-3)).toBe(500);
  });

  it('the timeouts are the measured design values', () => {
    expect(FIRST_FRAME_TIMEOUT_MS).toBe(8000);
    expect(FRAME_STALL_MS).toBe(4000);
    expect(RECONNECT_NOTICE_MS).toBeGreaterThan(0);
    expect(RECONNECT_NOTICE_MS).toBeLessThan(FRAME_STALL_MS);
  });
});

describe('the per-attempt token', () => {
  it('names the time and the attempt, so no two attempts share a URL', () => {
    expect(streamToken(1765040000123, 0)).toBe('1765040000123-0');
    expect(streamToken(1765040000123, 7)).toBe('1765040000123-7');
  });

  it('is appended as `t`, after a query or as the first parameter', () => {
    expect(withStreamToken('/video/stream?topic=/a', 5, 1)).toBe('/video/stream?topic=/a&t=5-1');
    expect(withStreamToken('/video/stream', 5, 2)).toBe('/video/stream?t=5-2');
  });
});

describe('the stream URL', () => {
  it('keeps web_video_server\'s shape: quality, ros_compressed, compressed transport, the bare topic raw', () => {
    expect(videoStreamUrl('/scene/image_raw/compressed', { base: '/video', quality: 70 }))
      .toBe('/video/stream?quality=70&type=ros_compressed&default_transport=compressed&topic=/scene/image_raw');
    expect(videoStreamUrl('/gripper/image_raw', { base: '/video', quality: 70 }))
      .toBe('/video/stream?quality=70&type=ros_compressed&default_transport=compressed&topic=/gripper/image_raw');
  });

  it('names no quality when none is given (the calibration preview passes the robot\'s bytes through)', () => {
    expect(videoStreamUrl('/edubotics/calibration_preview', { base: '/video' }))
      .toBe('/video/stream?type=ros_compressed&default_transport=compressed&topic=/edubotics/calibration_preview');
  });

  it('answers nothing without a topic, and never URL-encodes one', () => {
    expect(videoStreamUrl('', { base: '/video' })).toBe('');
    expect(videoStreamUrl(null, { base: '/video' })).toBe('');
    expect(videoStreamUrl('   ', { base: '/video' })).toBe('');
    expect(videoStreamUrl('/a/b', { base: '/video' })).not.toContain('%2F');
  });
});
