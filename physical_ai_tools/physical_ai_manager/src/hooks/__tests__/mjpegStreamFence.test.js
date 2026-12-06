/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The camera-stream fence (release 2.41.9). A `/video/stream` URL handed to an
// `<img src>` froze when its stream ended (one `load`, no `error`, measured in
// Chromium 151); every web_video_server picture is therefore read by
// hooks/useMjpegStream. (The Pi System tab's setup preview is the pi-agent's
// own MJPEG at /api/system/cameras/preview, not web_video_server, and is the
// one known exception; CLAUDE.md names it.) This file keeps it that way, from
// the source:
//   1. utils/mjpegStream.js is the ONE place a stream URL (`/stream?`) is
//      spelled in code (comments do not count);
//   2. every file that builds a stream URL (`videoStreamUrl(` or
//      `videoStreamBase(`) hands it to the reader (`useMjpegStream(`, or
//      `usePreviewStream(`, which is the reader for the calibration preview);
//   3. no source but the reader assigns an element's `src`, and no `<img>` in a
//      stream file carries a `src` attribute.
// Tokenised and parsed with espree (the parser eslint itself uses), like
// components/icons/__tests__/noIconGlyphs.test.js.

import fs from 'node:fs';
import path from 'node:path';
import * as espree from 'espree';
import { describe, expect, it } from 'vitest';

const SRC = path.resolve(__dirname, '../..');
const OPTIONS = { ecmaVersion: 'latest', sourceType: 'module', ecmaFeatures: { jsx: true } };

function sourceFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === '__tests__' ? [] : sourceFiles(full);
    return /\.(js|jsx)$/.test(entry.name) && !/\.(test|spec)\.jsx?$/.test(entry.name) ? [full] : [];
  });
}

const FILES = sourceFiles(SRC).map((file) => ({
  file,
  rel: path.relative(SRC, file).split(path.sep).join('/'),
  source: fs.readFileSync(file, 'utf8'),
}));

// The code's own text: string and template tokens, never comments.
function codeStrings(source) {
  return espree.tokenize(source, OPTIONS)
    .filter((t) => t.type === 'String' || t.type === 'Template' || t.type === 'JSXText')
    .map((t) => t.value);
}

function walk(node, visit) {
  if (!node || typeof node.type !== 'string') return;
  visit(node);
  Object.keys(node).forEach((key) => {
    if (key === 'parent') return;
    const child = node[key];
    if (Array.isArray(child)) child.forEach((c) => walk(c, visit));
    else if (child && typeof child.type === 'string') walk(child, visit);
  });
}

function calls(ast, name) {
  let found = false;
  walk(ast, (n) => {
    if (n.type === 'CallExpression' && n.callee.type === 'Identifier' && n.callee.name === name) found = true;
  });
  return found;
}

const parsed = new Map();
const astOf = (f) => {
  if (!parsed.has(f.rel)) parsed.set(f.rel, espree.parse(f.source, OPTIONS));
  return parsed.get(f.rel);
};

const STREAM_FILES = FILES.filter((f) => {
  if (f.rel === 'utils/mjpegStream.js' || f.rel === 'utils/piMode.js') return false;
  const ast = astOf(f);
  return calls(ast, 'videoStreamUrl') || calls(ast, 'videoStreamBase');
});

describe('every web_video_server camera picture goes through the stream reader', () => {
  it('spells a stream URL in exactly one place', () => {
    const spelling = FILES.filter((f) => codeStrings(f.source).some((s) => s.includes('/stream?')));
    expect(spelling.map((f) => f.rel)).toEqual(['utils/mjpegStream.js']);
  });

  it('finds the camera views that build a stream URL (the fence is not empty)', () => {
    const rels = STREAM_FILES.map((f) => f.rel).sort();
    expect(rels).toEqual(expect.arrayContaining([
      'components/Home/RobotHero.jsx',
      'components/ImageGridCell.js',
      'components/Workshop/CameraFeedOverlay.jsx',
      'components/Workshop/calibration/usePreviewStream.js',
    ]));
  });

  it('every file that builds a stream URL hands it to the reader', () => {
    const loose = STREAM_FILES.filter((f) => !calls(astOf(f), 'useMjpegStream'));
    expect(loose.map((f) => f.rel)).toEqual([]);
  });

  it('no source but the reader assigns an element\'s src', () => {
    const assigners = FILES.filter((f) => {
      let hit = false;
      walk(astOf(f), (n) => {
        if (n.type === 'AssignmentExpression' && n.left.type === 'MemberExpression'
          && !n.left.computed && n.left.property.name === 'src') hit = true;
        if (n.type === 'CallExpression' && n.callee.type === 'MemberExpression'
          && n.callee.property.name === 'setAttribute'
          && n.arguments[0] && n.arguments[0].value === 'src') hit = true;
      });
      return hit;
    });
    expect(assigners.map((f) => f.rel)).toEqual(['hooks/useMjpegStream.js']);
  });

  it('no <img> in a file that builds a stream URL (or in the calibration views) carries a src', () => {
    const views = [
      ...STREAM_FILES,
      ...FILES.filter((f) => calls(astOf(f), 'usePreviewStream')),
    ];
    const offenders = [];
    views.forEach((f) => {
      walk(astOf(f), (n) => {
        if (n.type === 'JSXOpeningElement' && n.name.type === 'JSXIdentifier' && n.name.name === 'img'
          && n.attributes.some((a) => a.type === 'JSXAttribute' && a.name.name === 'src')) {
          offenders.push(f.rel);
        }
      });
    });
    expect(offenders).toEqual([]);
  });

  it('every <img> of a stream view names its stream, and index.css hides it until its first frame', () => {
    const views = [
      ...STREAM_FILES.filter((f) => f.rel !== 'components/Workshop/calibration/usePreviewStream.js'),
      ...FILES.filter((f) => calls(astOf(f), 'usePreviewStream')),
    ];
    const unnamed = [];
    views.forEach((f) => {
      walk(astOf(f), (n) => {
        if (n.type === 'JSXOpeningElement' && n.name.type === 'JSXIdentifier' && n.name.name === 'img'
          && !n.attributes.some((a) => a.type === 'JSXAttribute' && a.name.name === 'data-stream')) {
          unnamed.push(f.rel);
        }
      });
    });
    expect(unnamed).toEqual([]);
    const css = fs.readFileSync(path.join(SRC, 'index.css'), 'utf8');
    expect(css).toMatch(/img\[data-stream\]:not\(\[src\]\)\s*\{\s*visibility:\s*hidden;\s*\}/);
  });

  it('the calibration views read their picture through usePreviewStream', () => {
    const viaPreview = FILES.filter((f) => calls(astOf(f), 'usePreviewStream')).map((f) => f.rel).sort();
    expect(viaPreview).toEqual([
      'components/Workshop/calibration/HandheldView.jsx',
      'components/Workshop/calibration/TablePlanView.jsx',
    ]);
  });
});
