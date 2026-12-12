// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// Blockly's media comes from our own origin (2026-11-11). Without the `media`
// option Blockly loads its sprites, cursors and sounds from
// https://blockly-demo.appspot.com/static/media/ — a Google host, contacted by
// every page with a canvas, and refused by the teacher web's CSP (`'self'`).

import fs from 'fs';
import path from 'path';
import * as espree from 'espree';
import { BLOCKLY_TEST_INJECT_OPTIONS } from './blocklyTestInject';

const APP = path.resolve(__dirname, '../../../..');
const SHIPPED = path.join(APP, 'public/blockly-media');
const PACKAGE = path.join(APP, 'node_modules/blockly/media');

describe('Blockly media is self-hosted', () => {
  it('public/blockly-media is a byte-identical copy of the installed blockly package media', () => {
    const shipped = fs.readdirSync(SHIPPED).sort();
    const packaged = fs.readdirSync(PACKAGE).sort();
    // A Blockly bump that adds, renames or changes a media file fails here:
    // copy node_modules/blockly/media/* over public/blockly-media/ again.
    expect(shipped).toEqual(packaged);
    for (const name of packaged) {
      expect(fs.readFileSync(path.join(SHIPPED, name)).equals(fs.readFileSync(path.join(PACKAGE, name)))).toBe(true);
    }
    expect(packaged).toEqual(expect.arrayContaining(['sprites.png', 'click.mp3', 'handopen.cur']));
  });

  it('the one inject passes media: BLOCKLY_MEDIA_PATH = "/blockly-media/"', () => {
    const src = fs.readFileSync(path.join(APP, 'src/components/Workshop/BlocklyWorkspace.jsx'), 'utf8');
    expect(src).toMatch(/export const BLOCKLY_MEDIA_PATH = '\/blockly-media\/';/);
    const injects = [...src.matchAll(/Blockly\.inject\(container, \{\s*\n\s*media: BLOCKLY_MEDIA_PATH,/g)];
    expect(injects).toHaveLength(1);
    expect(src.match(/Blockly\.inject\(container/g)).toHaveLength(1);
  });

  it('no source file injects a workspace anywhere else or names the appspot host', () => {
    const hits = [];
    const walk = (dir) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const p = path.join(dir, entry.name);
        if (entry.isDirectory()) {
          if (entry.name !== '__tests__') walk(p);
        } else if (/\.(js|jsx)$/.test(entry.name)) {
          const text = fs.readFileSync(p, 'utf8');
          if (/blockly-demo\.appspot\.com/.test(text)) hits.push(path.relative(APP, p));
          if (/\bBlockly\.inject\(/.test(text) && !p.endsWith('BlocklyWorkspace.jsx')) hits.push(path.relative(APP, p));
        }
      }
    };
    walk(path.join(APP, 'src'));
    expect(hits).toEqual([]);
  });

  // A test that injects a real workspace fetched Blockly's sounds from Google's
  // host (no `media`): on a slow network an ETIMEDOUT unhandled rejection
  // failed react-tests. Every inject in a test starts with the shared options
  // (our media path, no sounds) and overrides neither.
  it('every test inject starts with BLOCKLY_TEST_INJECT_OPTIONS: our media path, no sounds', () => {
    const src = fs.readFileSync(path.join(APP, 'src/components/Workshop/BlocklyWorkspace.jsx'), 'utf8');
    const media = src.match(/export const BLOCKLY_MEDIA_PATH = '([^']*)';/)[1];
    expect(BLOCKLY_TEST_INJECT_OPTIONS).toEqual({ media, sounds: false });

    const testFiles = [];
    const walk = (dir, inTests) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const p = path.join(dir, entry.name);
        if (entry.isDirectory()) walk(p, inTests || entry.name === '__tests__');
        else if (/\.(js|jsx)$/.test(entry.name) && (inTests || /\.test\.jsx?$/.test(entry.name))) testFiles.push(p);
      }
    };
    walk(path.join(APP, 'src'), false);

    const visit = (node, fn) => {
      if (!node || typeof node !== 'object') return;
      if (Array.isArray(node)) { node.forEach((n) => visit(n, fn)); return; }
      if (typeof node.type === 'string') fn(node);
      for (const [k, v] of Object.entries(node)) if (k !== 'loc' && v && typeof v === 'object') visit(v, fn);
    };
    const keyName = (prop) => prop.key && (prop.key.name ?? prop.key.value);
    const injects = [];
    const bad = [];
    for (const file of testFiles) {
      const source = fs.readFileSync(file, 'utf8');
      if (!source.includes('inject(')) continue;
      const ast = espree.parse(source, {
        ecmaVersion: 'latest', sourceType: 'module', ecmaFeatures: { jsx: true }, loc: true,
      });
      visit(ast, (node) => {
        if (node.type !== 'CallExpression' || node.callee.type !== 'MemberExpression'
            || node.callee.property.name !== 'inject') return;
        const where = `${path.relative(APP, file)}:${node.loc.start.line}`;
        injects.push(where);
        const [first, ...rest] = node.arguments[1]?.type === 'ObjectExpression' ? node.arguments[1].properties : [];
        const ok = first?.type === 'SpreadElement'
          && first.argument.type === 'Identifier' && first.argument.name === 'BLOCKLY_TEST_INJECT_OPTIONS'
          && rest.every((prop) => prop.type === 'Property' && !['media', 'sounds'].includes(keyName(prop)));
        if (!ok) bad.push(where);
      });
    }
    expect(injects.length).toBeGreaterThanOrEqual(10);
    expect(bad).toEqual([]);
  });
});
