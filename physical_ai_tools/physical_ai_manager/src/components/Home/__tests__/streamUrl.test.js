/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
// The Startseite hero's camera URL (2.41.9): web_video_server does not decode
// its query, so an encoded topic (`%2Fscene%2Fimage_raw`) names no topic and the
// hero streamed nothing. The topic goes in raw, like every other stream URL.
// Since the stream reader (same release) every stream URL is built by ONE
// function, utils/mjpegStream.js::videoStreamUrl; the source guard below finds
// that builder, and hooks/__tests__/mjpegStreamFence.test.js keeps every camera
// view on it.
import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { streamUrlFor } from '../RobotHero';

const SRC = path.resolve(__dirname, '../../..');

function sourceFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === '__tests__' ? [] : sourceFiles(full);
    return /\.(js|jsx)$/.test(entry.name) && !/\.test\.jsx?$/.test(entry.name) ? [full] : [];
  });
}

describe('streamUrlFor (the Startseite hero)', () => {
  it('passes the bare topic raw, never URL-encoded', () => {
    const url = streamUrlFor('/scene/image_raw/compressed', '/video');
    expect(url).toMatch(/^\/video\/stream\?quality=\d+&type=ros_compressed&default_transport=compressed&topic=\/scene\/image_raw$/);
    expect(url).not.toContain('%2F');
  });

  it('keeps a bare topic as it is and answers nothing without one', () => {
    expect(streamUrlFor('/gripper/image_raw', 'http://localhost/video')).toContain('&topic=/gripper/image_raw');
    expect(streamUrlFor('', '/video')).toBe('');
    expect(streamUrlFor(null, '/video')).toBe('');
  });
});

describe('every stream URL the page builds', () => {
  it('never URL-encodes the topic', () => {
    // Every file that names `/stream?` or a `topic=` query: the one builder,
    // plus a comment mention (utils/piMode.js) — both read.
    const builders = sourceFiles(SRC).filter((file) => fs.readFileSync(file, 'utf8').includes('/stream?'));
    expect(builders.map((file) => path.relative(SRC, file).split(path.sep).join('/')))
      .toEqual(expect.arrayContaining(['utils/mjpegStream.js']));
    const encoded = sourceFiles(SRC).filter((file) => {
      const text = fs.readFileSync(file, 'utf8');
      return /topic=\$\{\s*encodeURIComponent\(/.test(text)
        || (text.includes('/stream?') && /encodeURIComponent\(\s*(topic|bare|name)\b/.test(text));
    });
    expect(encoded.map((file) => path.relative(SRC, file))).toEqual([]);
  });
});
