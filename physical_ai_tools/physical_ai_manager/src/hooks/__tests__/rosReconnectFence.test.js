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
import os from 'node:os';
import path from 'node:path';
import * as espree from 'espree';
import { describe, expect, it } from 'vitest';

const SRC = path.resolve(__dirname, '../..');
const OPTIONS = { ecmaVersion: 'latest', sourceType: 'module', ecmaFeatures: { jsx: true } };
const TOPIC_FACTORY = 'hooks/useRosTopic.js';
// The one other place that may speak rosbridge itself (callOnConnection).
const CONNECTION_MANAGER = 'utils/rosConnectionManager.js';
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
    // Vite builds these too; this scan does not parse them, so one fails it instead of going unread.
    if (/\.(mjs|cjs|ts|tsx|mts|cts)$/.test(entry.name)) throw new Error(`${full}: a code file this fence does not parse`);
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

// The relative imports of `source` (the module `rel` under src) that resolve outside src, data (`.json`) aside:
// Vite builds such a module too, and this fence would not read it.
function importsFromOutside(rel, source) {
  const found = [];
  walk(espree.parse(source, OPTIONS), null, (node) => {
    const spec = node.source && node.source.type === 'Literal' ? node.source.value : null;
    if (typeof spec === 'string' && spec.startsWith('.') && !spec.endsWith('.json')
        && /^\.\.(\/|$)/.test(path.posix.normalize(path.posix.join(path.posix.dirname(rel), spec)))) {
      found.push(`${rel}: ${spec}`);
    }
  });
  return found;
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
    if (node.type === 'ImportExpression' && node.source.type !== 'Literal') found.push('a computed import()');
    if (node.type === 'MemberExpression' && (node.computed
      ? node.property.type === 'Literal' && node.property.value === 'ROSLIB'
      : node.property.name === 'ROSLIB')) {
      found.push('a global ROSLIB');
    }
    // rosbridge's own subscribe op, past roslib's Topic.
    if (node.type === 'Identifier' && node.name === 'callOnConnection') found.push('a raw rosbridge op (callOnConnection)');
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

const SUBSCRIBE_EXPORTS = new Set(['subscribeRosTopic', 'useRosTopic', 'default']);
const LINK_CHECKS = new Set(['getConnection', 'getCurrentConnection', 'isConnected']);
const FUNCTIONS = new Set(['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression']);
const isFactoryModule = (node) => node && node.type === 'Literal' && typeof node.value === 'string'
  && /(^|\/)useRosTopic(\.js)?$/.test(node.value);

// The nodes of a scope's own body: a nested function is its own scope.
function ownNodes(scope) {
  const out = [];
  const visit = (node) => {
    if (!node || typeof node.type !== 'string') return;
    if (node !== scope && FUNCTIONS.has(node.type)) return;
    out.push(node);
    Object.keys(node).forEach((k) => {
      const c = node[k];
      if (Array.isArray(c)) c.forEach(visit);
      else if (c && typeof c.type === 'string') visit(c);
    });
  };
  visit(scope);
  return out;
}

function directChecks(nodes) {
  const found = [];
  nodes.forEach((node) => {
    if (node.type === 'Identifier' && LINK_CHECKS.has(node.name)) found.push(node.name);
    if (node.type === 'MemberExpression' && !node.computed && node.property.name === 'ros'
      && node.object.type === 'Identifier' && node.object.name === 'rosConnectionManager') {
      found.push('rosConnectionManager.ros');
    }
  });
  return found;
}

// The link checks in every scope that hands a subscription to the factory —
// the factory reached by any name its import gives it (an alias, the default,
// a namespace) — and every call there of a local helper that checks the link
// (at any depth). A nested function, a service call beside it, is its own.
function linkChecksBeforeSubscribing(source) {
  const ast = espree.parse(source, OPTIONS);
  const names = new Set(['subscribeRosTopic', 'useRosTopic']);
  const namespaces = new Set();
  const helpers = new Map();
  const scopes = [ast];
  walk(ast, null, (node) => {
    if (node.type === 'ImportDeclaration' && isFactoryModule(node.source)) {
      node.specifiers.forEach((sp) => {
        if (sp.type === 'ImportNamespaceSpecifier') namespaces.add(sp.local.name);
        else names.add(sp.local.name);
      });
    }
    if (FUNCTIONS.has(node.type)) scopes.push(node);
    if (node.type === 'FunctionDeclaration' && node.id) helpers.set(node.id.name, node);
    if (node.type === 'VariableDeclarator' && node.id.type === 'Identifier' && node.init
      && FUNCTIONS.has(node.init.type)) helpers.set(node.id.name, node.init);
  });
  const calls = (node, set) => node.type === 'CallExpression' && node.callee.type === 'Identifier'
    && set.has(node.callee.name);
  const isFactoryCall = (node) => calls(node, names) || (node.type === 'CallExpression'
    && node.callee.type === 'MemberExpression' && !node.callee.computed
    && node.callee.object.type === 'Identifier' && namespaces.has(node.callee.object.name)
    && SUBSCRIBE_EXPORTS.has(node.callee.property.name));
  const checking = new Set();
  for (let grew = true; grew;) {
    grew = false;
    helpers.forEach((fn, name) => {
      if (checking.has(name)) return;
      const nodes = ownNodes(fn);
      if (directChecks(nodes).length || nodes.some((n) => calls(n, checking))) {
        checking.add(name);
        grew = true;
      }
    });
  }
  const found = [];
  scopes.forEach((scope) => {
    const nodes = ownNodes(scope);
    if (!nodes.some(isFactoryCall)) return;
    directChecks(nodes).forEach((c) => found.push(c));
    nodes.filter((n) => calls(n, checking)).forEach((n) => found.push(`${n.callee.name}()`));
  });
  return found;
}

function makesTopic(source) {
  return roslibViolations(source).some((v) => /\.Topic$/.test(v));
}

describe('the fence reads every code file under src', () => {
  it.each(['mjs', 'cjs', 'ts', 'tsx', 'mts', 'cts'])('a .%s file fails the scan, never goes unread', (ext) => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'reconnect-fence-'));
    try {
      fs.writeFileSync(path.join(dir, 'ok.js'), 'export const a = 1;\n');
      expect(sourceFiles(dir)).toEqual([path.join(dir, 'ok.js')]);
      fs.writeFileSync(path.join(dir, `probe.${ext}`), 'export const b = 2;\n');
      expect(() => sourceFiles(dir)).toThrow(`probe.${ext}`);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

describe('the fence reads every module the app builds', () => {
  it.each([
    ["import { probe } from '../../shared/probe';\n"],
    ["export const z = () => import('../../shared/probe');\n"],
    ["export { probe } from '../../shared/probe';\n"],
  ])('a module imported from outside src fails the scan: %s', (source) => {
    expect(importsFromOutside('hooks/x.js', source)).not.toEqual([]);
  });

  it('data from outside src is no module, and no file of the app imports code from there', () => {
    expect(importsFromOutside('components/x.js', "import pkg from '../../package.json';\n")).toEqual([]);
    expect(importsFromOutside('hooks/x.js', "import { probe } from '../shared/probe';\n")).toEqual([]);
    expect(FILES.flatMap((f) => importsFromOutside(f.rel, f.source))).toEqual([]);
  });
});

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
      .map((f) => [f.rel, roslibViolations(f.source)
        .filter((v) => !(f.rel === CONNECTION_MANAGER && v.startsWith('a raw rosbridge op')))])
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
    ['an aliased import', "import { subscribeRosTopic as srt } from './useRosTopic';\nasync function f(u) { await rosConnectionManager.getConnection(u); srt(u, '/x', 't', {}, g); }",
      ['getConnection']],
    ['a namespace call', "import * as T from '../hooks/useRosTopic';\nasync function f(u) { await rosConnectionManager.getConnection(u); T.subscribeRosTopic(u, '/x', 't', {}, g); }",
      ['getConnection']],
    ['a default import under another name', "import watch from '../../hooks/useRosTopic';\nfunction H() { const up = rosConnectionManager.isConnected(); watch('/x', 't', { enabled: up }, g); }",
      ['isConnected']],
    ['a check moved into a helper', "const linkUp = () => rosConnectionManager.isConnected();\nfunction H() { useRosTopic('/x', 't', { enabled: linkUp() }, g); }",
      ['linkUp()']],
    ['a check two helpers deep', "function a() { return rosConnectionManager.isConnected(); }\nfunction b() { return a(); }\nfunction H() { useRosTopic('/x', 't', { enabled: b() }, g); }",
      ['b()']],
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
    ['an indexed global', "new window['ROSLIB'].Topic({});", ['a global ROSLIB']],
    ['a computed import()', "const m = 'ros' + 'lib';\nimport(m).then((R) => new R.default.Topic({}));", ['a computed import()']],
    ['raw rosbridge', "export function raw(ros) { ros.callOnConnection({ op: 'subscribe', topic: '/x' }); ros.on('/x', () => {}); }",
      ['a raw rosbridge op (callOnConnection)']],
    ['the services', "import ROSLIB from 'roslib';\nnew ROSLIB.Service({});\nnew ROSLIB.ServiceRequest({});", []],
  ])('the scan reads %s', (_what, source, expected) => {
    expect(roslibViolations(source)).toEqual(expected);
  });
});
