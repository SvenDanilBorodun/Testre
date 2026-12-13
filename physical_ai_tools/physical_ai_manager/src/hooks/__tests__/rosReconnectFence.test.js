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
// alias, named or deep import (`roslib/…`), re-export, `export *`, `require`,
// `import()` or a global `ROSLIB` — except the two short-lived subscriptions
// reviewed below, each with its reason. And the factory is the only code that
// asks for the link (verification round 2, M1): a function that hands a
// subscription to it never checks the connection first (`getConnection`,
// `getCurrentConnection`, `isConnected`, the manager's `ros`), because a caller
// that did never subscribed when it first asked while the link was down.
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

// The package and any module inside it (`roslib/src/core/Topic`).
const isRoslib = (node) => node && node.type === 'Literal' && typeof node.value === 'string'
  && /^roslib(\/|$)/.test(node.value);
const isRoslibRoot = (node) => isRoslib(node) && node.value === 'roslib';

// Every use of roslib in `source` that is not one of ALLOWED_MEMBERS, as short descriptions.
function roslibViolations(source) {
  const ast = espree.parse(source, OPTIONS);
  const bindings = new Set();
  const found = [];
  walk(ast, null, (node) => {
    if (node.type === 'ImportDeclaration' && isRoslib(node.source)) {
      if (!isRoslibRoot(node.source)) found.push(`deep import ${node.source.value}`);
      else {
        node.specifiers.forEach((s) => {
          if (s.type === 'ImportSpecifier') found.push(`named import ${s.imported.name}`);
          else bindings.add(s.local.name);
        });
      }
    }
    if ((node.type === 'ExportNamedDeclaration' || node.type === 'ExportAllDeclaration') && isRoslib(node.source)) {
      found.push(`re-export of ${node.source.value}`);
    }
    if (node.type === 'CallExpression' && node.callee.type === 'Identifier' && node.callee.name === 'require'
      && isRoslib(node.arguments[0])) found.push('require(\'roslib\')');
    if (node.type === 'ImportExpression' && isRoslib(node.source)) found.push('import(\'roslib\')');
    if (node.type === 'MemberExpression' && !node.computed && node.property.name === 'ROSLIB') {
      found.push('a global ROSLIB');
    }
  });
  walk(ast, null, (node, parent) => {
    if (node.type !== 'Identifier') return;
    if (node.name === 'ROSLIB' && !bindings.has('ROSLIB') && parent
      && !(parent.type === 'MemberExpression' && parent.property === node)) {
      found.push('a global ROSLIB');
      return;
    }
    if (!bindings.has(node.name)) return;
    if (parent && (parent.type === 'ImportDefaultSpecifier' || parent.type === 'ImportNamespaceSpecifier')) return;
    const member = parent && parent.type === 'MemberExpression' && parent.object === node;
    if (member && !parent.computed && ALLOWED_MEMBERS.has(parent.property.name)) return;
    found.push(member && !parent.computed ? `${node.name}.${parent.property.name}` : `${node.name} used as a value`);
  });
  return found;
}

const SUBSCRIBE_CALLS = new Set(['subscribeRosTopic', 'useRosTopic']);
const LINK_CHECKS = new Set(['getConnection', 'getCurrentConnection', 'isConnected']);
const FUNCTIONS = new Set(['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression']);

// The link checks inside the function that hands a subscription to the factory
// (its own body; a nested function — a service call beside it — is its own).
function linkChecksBeforeSubscribing(source) {
  const found = [];
  const visit = (node, fn, state) => {
    if (!node || typeof node.type !== 'string') return;
    if (FUNCTIONS.has(node.type) && node !== fn) {
      const own = { checks: [], subscribes: false };
      Object.keys(node).forEach((k) => {
        const c = node[k];
        if (Array.isArray(c)) c.forEach((x) => visit(x, node, own));
        else if (c && typeof c.type === 'string') visit(c, node, own);
      });
      if (own.subscribes) own.checks.forEach((c) => found.push(c));
      return;
    }
    if (node.type === 'CallExpression') {
      const callee = node.callee.type === 'Identifier' ? node.callee.name : null;
      if (callee && SUBSCRIBE_CALLS.has(callee)) state.subscribes = true;
    }
    if (node.type === 'Identifier' && LINK_CHECKS.has(node.name)) state.checks.push(node.name);
    if (node.type === 'MemberExpression' && !node.computed && node.property.name === 'ros'
      && node.object.type === 'Identifier' && node.object.name === 'rosConnectionManager') {
      state.checks.push('rosConnectionManager.ros');
    }
    Object.keys(node).forEach((k) => {
      const c = node[k];
      if (Array.isArray(c)) c.forEach((x) => visit(x, fn, state));
      else if (c && typeof c.type === 'string') visit(c, fn, state);
    });
  };
  const top = { checks: [], subscribes: false };
  visit(espree.parse(source, OPTIONS), null, top);
  if (top.subscribes) top.checks.forEach((c) => found.push(c));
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

  it('no function that hands a subscription to the factory checks the link first', () => {
    const offenders = FILES
      .filter((f) => f.rel !== TOPIC_FACTORY)
      .map((f) => [f.rel, linkChecksBeforeSubscribing(f.source)])
      .filter(([, found]) => found.length > 0);
    expect(offenders).toEqual([]);
  });

  it.each([
    ['an await of the connection', "async function f(u) { await rosConnectionManager.getConnection(u); subscribeRosTopic(u, '/x', 't', {}, g); }",
      ['getConnection']],
    ['an isConnected guard', "function H() { const r = rosConnectionManager.ros; useRosTopic('/x', 't', { enabled: r.isConnected }, g); }",
      ['rosConnectionManager.ros', 'isConnected']],
    ['a service call beside it', "function H() { useRosTopic('/x', 't', {}, g); const call = async () => { await rosConnectionManager.getConnection(u); }; }",
      []],
  ])('the link-check scan reads %s', (_what, source, expected) => {
    expect(linkChecksBeforeSubscribing(source)).toEqual(expected);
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
    ['a deep import', "import Topic from 'roslib/src/core/Topic';\nnew Topic({});", ['deep import roslib/src/core/Topic']],
    ['a re-export', "export { default as RL } from 'roslib';", ['re-export of roslib']],
    ['export *', "export * from 'roslib';", ['re-export of roslib']],
    ['a global', 'new window.ROSLIB.Topic({});', ['a global ROSLIB']],
    ['a bare global', 'new ROSLIB.Topic({});', ['a global ROSLIB']],
    ['the services', "import ROSLIB from 'roslib';\nnew ROSLIB.Service({});\nnew ROSLIB.ServiceRequest({});", []],
  ])('the scan reads %s', (_what, source, expected) => {
    expect(roslibViolations(source)).toEqual(expected);
  });
});
