/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The reconnect fence (release 2.41.12). utils/rosConnectionManager opens a
// NEW ROSLIB.Ros for every connection and a ROSLIB.Topic stays bound to the
// Ros it was made with, so a subscription that is not made again on a new
// connection hears nothing after a reconnect: the page then said a working
// camera or arm delivered nothing until a tab switch remounted it (field report
// 2026-12-13). From the source: every file that makes a ROSLIB.Topic reads the
// robot link's generation (useRosConnectionGeneration, or the store's
// subscribeRosConnectionGeneration), or is one of the reviewed files below,
// each with its reason. hooks/__tests__/rosReconnect.test.jsx proves the
// behaviour of the long-lived ones.

import fs from 'node:fs';
import path from 'node:path';
import * as espree from 'espree';
import { describe, expect, it } from 'vitest';

const SRC = path.resolve(__dirname, '../..');
const OPTIONS = { ecmaVersion: 'latest', sourceType: 'module', ecmaFeatures: { jsx: true } };
const GENERATION_READERS = new Set(['useRosConnectionGeneration', 'subscribeRosConnectionGeneration']);

// A file that makes a ROSLIB.Topic without reading the generation, and why
// that is right. `caller`: the file is a function library whose one caller
// must read the generation instead.
const REVIEWED = Object.freeze({
  'hooks/useRosTopicSubscription.js': {
    reason: 'its core topics are made again by initializeSubscriptions, which the manager calls on every '
      + 'connection (StudentApp: setOnConnected); its program-status topics by WorkshopPage on every new link',
    caller: 'pages/WorkshopPage.js',
  },
  'components/Workshop/LeaderToggle.jsx': {
    reason: 'the preparation overlay\'s two topics live for one leader switch, which recreates only the arm '
      + 'container and keeps rosbridge up; a lost link ends in the overlay\'s own „Trotzdem fortfahren"',
  },
  'components/Workshop/teach/TeachOverlay.jsx': {
    reason: 'the follower feed lives for one Vormachen preview and is opened on the link of its moment',
  },
  'features/cloudInference/robotCalls.js': {
    reason: 'subscribeCloudState is a function: its hook subscribes again on every new link',
    caller: 'hooks/useCloudInferenceState.js',
  },
  'features/hfToken/robotChannel.js': {
    reason: 'subscribeTokenState is a function: its hook subscribes again on every new link',
    caller: 'hooks/useHfTokenSync.js',
  },
});

function sourceFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === '__tests__' ? [] : sourceFiles(full);
    return /\.(js|jsx)$/.test(entry.name) && !/\.(test|spec)\.jsx?$/.test(entry.name) ? [full] : [];
  });
}

const FILES = sourceFiles(SRC).map((file) => ({
  rel: path.relative(SRC, file).split(path.sep).join('/'),
  source: fs.readFileSync(file, 'utf8'),
}));

function walk(node, visit) {
  if (!node || typeof node.type !== 'string') return;
  visit(node);
  Object.keys(node).forEach((key) => {
    const child = node[key];
    if (Array.isArray(child)) child.forEach((c) => walk(c, visit));
    else if (child && typeof child.type === 'string') walk(child, visit);
  });
}

function makesTopic(source) {
  let found = false;
  walk(espree.parse(source, OPTIONS), (node) => {
    if (node.type === 'NewExpression' && node.callee.type === 'MemberExpression'
      && node.callee.object.name === 'ROSLIB' && node.callee.property.name === 'Topic') found = true;
  });
  return found;
}

// An identifier in the code, never a comment.
function readsGeneration(source) {
  return espree.tokenize(source, OPTIONS).some((t) => t.type === 'Identifier' && GENERATION_READERS.has(t.value));
}

const byRel = new Map(FILES.map((f) => [f.rel, f]));
const TOPIC_FILES = FILES.filter((f) => makesTopic(f.source));

describe('every ROSLIB.Topic follows the robot link', () => {
  it('finds the topic makers (the scan is not empty)', () => {
    expect(TOPIC_FILES.length).toBeGreaterThanOrEqual(10);
  });

  it.each(TOPIC_FILES.map((f) => [f.rel]))('%s reads the link generation or is reviewed', (rel) => {
    const reviewed = Object.prototype.hasOwnProperty.call(REVIEWED, rel);
    expect(readsGeneration(byRel.get(rel).source) || reviewed).toBe(true);
  });

  it.each(Object.entries(REVIEWED))('the reviewed %s still makes a topic, without the generation, for a reason',
    (rel, entry) => {
      expect(byRel.has(rel)).toBe(true);
      expect(makesTopic(byRel.get(rel).source)).toBe(true);
      expect(readsGeneration(byRel.get(rel).source)).toBe(false);
      expect(entry.reason.length).toBeGreaterThan(20);
    });

  it.each(Object.entries(REVIEWED).filter(([, entry]) => entry.caller).map(([rel, entry]) => [rel, entry.caller]))(
    'the caller of the reviewed %s (%s) reads the generation', (_rel, caller) => {
      expect(readsGeneration(byRel.get(caller).source)).toBe(true);
    },
  );

  it('the connection manager moves the generation on every new connection', () => {
    const manager = byRel.get('utils/rosConnectionManager.js').source;
    expect(espree.tokenize(manager, OPTIONS).some((t) => t.type === 'Identifier' && t.value === 'noteRosConnected'))
      .toBe(true);
  });
});
