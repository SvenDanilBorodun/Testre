/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The reconnect fence (release 2.41.12). utils/rosConnectionManager opens a
// NEW ROSLIB.Ros for every connection and a ROSLIB.Topic stays bound to the
// Ros it was made with, so a subscription that is not made again on the new
// connection hears nothing after a reconnect: a page then said a working camera
// or arm delivered nothing until a tab switch remounted it (field report
// 2026-12-13). hooks/useRosTopic.js (`useRosTopic`, `subscribeRosTopic`) is the
// ONE place a ROSLIB.Topic is made, and it follows every new connection; from
// the source, every other file uses roslib only for `Ros`, `Service`,
// `ServiceRequest` and `Message` — no `Topic` by member, index, destructuring,
// alias, named import, `require` or `import()` — except the two short-lived
// subscriptions reviewed below, each with its reason.
// hooks/__tests__/rosReconnect.test.jsx proves the behaviour.

import fs from 'node:fs';
import path from 'node:path';
import * as espree from 'espree';
import { describe, expect, it } from 'vitest';

const SRC = path.resolve(__dirname, '../..');
const OPTIONS = { ecmaVersion: 'latest', sourceType: 'module', ecmaFeatures: { jsx: true } };
const TOPIC_FACTORY = 'hooks/useRosTopic.js';
// What a roslib binding may be used for outside the factory.
const ALLOWED_MEMBERS = new Set(['Ros', 'Service', 'ServiceRequest', 'Message']);

// A file that makes its own ROSLIB.Topic, and why that is right.
const REVIEWED = Object.freeze({
  'components/Workshop/LeaderToggle.jsx':
    'the preparation overlay\'s two topics live for one leader switch, which recreates only the arm container '
    + 'and keeps rosbridge up; a lost link ends in the overlay\'s own „Trotzdem fortfahren"',
  'components/Workshop/teach/TeachOverlay.jsx':
    'the follower feed lives for one Vormachen preview and is opened on the link of its moment',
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
const byRel = new Map(FILES.map((f) => [f.rel, f]));

function walk(node, parent, visit) {
  if (!node || typeof node.type !== 'string') return;
  visit(node, parent);
  Object.keys(node).forEach((key) => {
    const child = node[key];
    if (Array.isArray(child)) child.forEach((c) => walk(c, node, visit));
    else if (child && typeof child.type === 'string') walk(child, node, visit);
  });
}

const isRoslib = (node) => node && node.type === 'Literal' && node.value === 'roslib';

// Every use of roslib in `source` that is not one of ALLOWED_MEMBERS, as short descriptions.
function roslibViolations(source) {
  const ast = espree.parse(source, OPTIONS);
  const bindings = new Set();
  const found = [];
  walk(ast, null, (node) => {
    if (node.type === 'ImportDeclaration' && isRoslib(node.source)) {
      node.specifiers.forEach((s) => {
        if (s.type === 'ImportSpecifier') found.push(`named import ${s.imported.name}`);
        else bindings.add(s.local.name);
      });
    }
    if (node.type === 'CallExpression' && node.callee.type === 'Identifier' && node.callee.name === 'require'
      && isRoslib(node.arguments[0])) found.push('require(\'roslib\')');
    if (node.type === 'ImportExpression' && isRoslib(node.source)) found.push('import(\'roslib\')');
  });
  walk(ast, null, (node, parent) => {
    if (node.type !== 'Identifier' || !bindings.has(node.name)) return;
    if (parent && (parent.type === 'ImportDefaultSpecifier' || parent.type === 'ImportNamespaceSpecifier')) return;
    const member = parent && parent.type === 'MemberExpression' && parent.object === node;
    if (member && !parent.computed && ALLOWED_MEMBERS.has(parent.property.name)) return;
    found.push(member && !parent.computed ? `${node.name}.${parent.property.name}` : `${node.name} used as a value`);
  });
  return found;
}

function makesTopic(source) {
  return roslibViolations(source).some((v) => /\.Topic$/.test(v));
}

describe('a ROSLIB.Topic is made only by hooks/useRosTopic.js', () => {
  it('finds the roslib users (the scan is not empty)', () => {
    expect(FILES.filter((f) => /from 'roslib'/.test(f.source)).length).toBeGreaterThanOrEqual(8);
  });

  it('the factory makes the topic', () => {
    expect(makesTopic(byRel.get(TOPIC_FACTORY).source)).toBe(true);
  });

  it('no other file makes one, by any spelling', () => {
    const offenders = FILES
      .filter((f) => f.rel !== TOPIC_FACTORY && !Object.prototype.hasOwnProperty.call(REVIEWED, f.rel))
      .map((f) => [f.rel, roslibViolations(f.source)])
      .filter(([, found]) => found.length > 0);
    expect(offenders).toEqual([]);
  });

  it.each(Object.entries(REVIEWED))('the reviewed %s still makes a short-lived topic of its own', (rel, reason) => {
    expect(makesTopic(byRel.get(rel).source)).toBe(true);
    expect(reason.length).toBeGreaterThan(20);
  });

  it.each([
    ['a member', "import ROSLIB from 'roslib';\nnew ROSLIB.Topic({});", ['ROSLIB.Topic']],
    ['a destructured alias', "import ROSLIB from 'roslib';\nconst { Topic } = ROSLIB;\nnew Topic({});",
      ['ROSLIB used as a value']],
    ['an index', "import R from 'roslib';\nnew R['Topic']({});", ['R used as a value']],
    ['a call', "import ROSLIB from 'roslib';\nROSLIB.Topic.call(null, {});", ['ROSLIB.Topic']],
    ['a named import', "import { Topic } from 'roslib';\nnew Topic({});", ['named import Topic']],
    ['a namespace', "import * as R from 'roslib';\nnew R.Topic({});", ['R.Topic']],
    ['require', "const R = require('roslib');\nnew R.Topic({});", ["require('roslib')"]],
    ['the services', "import ROSLIB from 'roslib';\nnew ROSLIB.Service({});\nnew ROSLIB.ServiceRequest({});", []],
  ])('the scan reads %s', (_what, source, expected) => {
    expect(roslibViolations(source)).toEqual(expected);
  });
});
