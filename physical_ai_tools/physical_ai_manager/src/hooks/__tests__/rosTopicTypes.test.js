/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The message type and the roslib options of every ROSLIB.Topic the app makes:
// each call of the topic factory (hooks/useRosTopic.js) and each short-lived
// Topic rosReconnectFence.test.js lets a reviewed file make on its own
// (LeaderToggle's preparation watch, TeachOverlay's preview feed). The wire
// inventory (src/__tests__/wireInventory.test.js) reads every NAME handed to
// rosbridge but no type: a caller whose type changed (/heartbeat as
// std_msgs/msg/String) subscribed a topic that never delivers, and a caller
// that passed an option the factory does not forward (`compression`) was
// silently heard without it; no test failed for either.
//
// Here every Topic is found from the source: the factory by any name its
// import gives it (the named export, the default under any name, a namespace
// member), a raw Topic by `new <roslib's default import>.Topic(…)`. Its type
// must be a string literal and its options an object literal (or a const bound
// once to one) with plain keys; the factory's options must be among
// TOPIC_OPTION_KEYS. The list equals TOPIC_TYPES: a changed type, a new option,
// a new Topic or one that went fails, also for a call no test executes. The
// factory's own forward and its own Topic are its parameters, not a topic.
// Services are not covered here.
//
// A stopgap: the typed wire manifest (a decided follow-up package) will carry
// each name's type in native/tests/fixtures/wire_manifest.json, checked from the
// robot's side too; this table goes then.

import fs from 'node:fs';
import path from 'node:path';
import * as espree from 'espree';
import { describe, expect, it } from 'vitest';

import { TOPIC_OPTION_KEYS } from '../useRosTopic';

const SRC = path.resolve(__dirname, '../..');
const OPTIONS = { ecmaVersion: 'latest', sourceType: 'module', ecmaFeatures: { jsx: true }, range: true };
const FACTORY = 'hooks/useRosTopic.js';
// Where each export of the factory takes the name, the type and the options; the
// hook's own `enabled` and `url` are not Topic options.
const ARGS = { subscribeRosTopic: [1, 2, 3], default: [0, 1, 2] };
const HOOK_KEYS = new Set(['enabled', 'url']);
// What a raw Topic's options carry besides its roslib options.
const RAW_KEYS = new Set(['ros', 'name', 'messageType']);

// [file, how it is made, the name as written, the type as written, its roslib options]
const TOPIC_TYPES = [
  ['components/UrdfTwin.jsx', 'factory', 'jointTopic', "'sensor_msgs/msg/JointState'", 'throttle_rate,queue_length'],
  ['components/Workshop/CameraFeedOverlay.jsx', 'factory', 'topic', "'sensor_msgs/CompressedImage'", 'throttle_rate'],
  ['components/Workshop/LeaderToggle.jsx', 'raw', 'PREP_SCENE_TOPIC', "'sensor_msgs/CompressedImage'",
    'throttle_rate,queue_length'],
  ['components/Workshop/LeaderToggle.jsx', 'raw', 'PREP_JOINTS_TOPIC', "'sensor_msgs/msg/JointState'",
    'throttle_rate,queue_length'],
  ['components/Workshop/calibration/useCalibrationState.js', 'factory', 'CALIBRATION_STATE_TOPIC',
    "'std_msgs/msg/String'", 'throttle_rate,queue_length'],
  ['components/Workshop/calibration/useCalibrationState.js', 'factory', 'SCENE_CAMERA_PROFILE_TOPIC',
    "'std_msgs/msg/String'", 'throttle_rate,queue_length'],
  ['components/Workshop/teach/TeachOverlay.jsx', 'raw', "'/joint_states'", "'sensor_msgs/msg/JointState'",
    'throttle_rate'],
  ['features/cloudInference/robotCalls.js', 'factory', 'STATE_TOPIC', "'std_msgs/msg/String'",
    'throttle_rate,queue_length'],
  ['features/editDataset/hooks/useDatenState.js', 'factory', 'STATE_TOPIC', "'std_msgs/msg/String'", 'queue_length'],
  ['features/hfToken/robotChannel.js', 'factory', 'STATE_TOPIC', "'std_msgs/msg/String'", 'throttle_rate,queue_length'],
  ['hooks/useCameraLiveness.js', 'factory', 'fullTopic', "'sensor_msgs/msg/CompressedImage'",
    'throttle_rate,queue_length'],
  ['hooks/useJointLiveness.js', 'factory', 'topic', "'sensor_msgs/msg/JointState'", 'throttle_rate,queue_length'],
  ['hooks/useRobotActivation.js', 'factory', 'ACTIVATION_TOPIC', "'std_msgs/msg/String'", 'throttle_rate,queue_length'],
  ['hooks/useRosTopic.js', 'factory', 'name', 'messageType', 'JSON.parse(optionsKey)'],
  ['hooks/useRosTopicSubscription.js', 'factory', "'/task/status'", "'physical_ai_interfaces/msg/TaskStatus'", ''],
  ['hooks/useRosTopicSubscription.js', 'factory', "'/heartbeat'", "'std_msgs/msg/Empty'", ''],
  ['hooks/useRosTopicSubscription.js', 'factory', "'/huggingface/status'",
    "'physical_ai_interfaces/msg/HFOperationStatus'", ''],
  ['hooks/useRosTopicSubscription.js', 'factory', "'/workflow/sensors'", "'physical_ai_interfaces/msg/SensorSnapshot'",
    ''],
  ['hooks/useRosTopicSubscription.js', 'factory', "'/workflow/status'", "'physical_ai_interfaces/msg/WorkflowStatus'",
    ''],
  ['hooks/useSceneCameraProfile.js', 'factory', 'SCENE_CAMERA_PROFILE_TOPIC', "'std_msgs/msg/String'",
    'throttle_rate,queue_length'],
  ['hooks/useSignalStatus.js', 'factory', 'SIGNAL_STATUS_TOPIC', "'std_msgs/msg/String'", 'throttle_rate,queue_length'],
  ['hooks/useSimObjects.js', 'factory', 'SIM_OBJECTS_TOPIC', "'std_msgs/msg/String'", 'throttle_rate,queue_length'],
  ['hooks/useTowerState.js', 'factory', 'topicName', "'std_msgs/msg/String'", 'throttle_rate,queue_length'],
];

function sourceFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === '__tests__' ? [] : sourceFiles(full);
    return /\.(js|jsx)$/.test(entry.name) && !/\.(test|spec)\.jsx?$/.test(entry.name) ? [full] : [];
  });
}

function walk(node, visit) {
  if (!node || typeof node.type !== 'string') return;
  visit(node);
  Object.keys(node).forEach((key) => {
    const child = node[key];
    if (Array.isArray(child)) child.forEach((c) => walk(c, visit));
    else if (child && typeof child.type === 'string') walk(child, visit);
  });
}

const isFactoryModule = (node) => node && node.type === 'Literal' && typeof node.value === 'string'
  && /(^|\/)useRosTopic(\.js)?$/.test(node.value);
const isRoslib = (node) => node && node.type === 'Literal' && node.value === 'roslib';

// Every Topic `source` makes, as [how, name text, type text, option keys]. A type
// that is not a string literal, or options that are not a plain object literal,
// are refused, except the factory's own forward and its own Topic.
function topicsIn(rel, source) {
  const ast = espree.parse(source, OPTIONS);
  const text = (node) => (node ? source.slice(node.range[0], node.range[1]) : '<none>');
  const refuse = (why, node) => { throw new Error(`${rel}: ${why}: ${text(node)}`); };
  const local = new Map(rel === FACTORY ? [['subscribeRosTopic', 'subscribeRosTopic']] : []);
  const namespaces = new Set();
  const roslib = new Set();
  const consts = new Map();
  walk(ast, (node) => {
    if (node.type === 'ImportDeclaration' && isFactoryModule(node.source)) {
      node.specifiers.forEach((sp) => {
        if (sp.type === 'ImportNamespaceSpecifier') namespaces.add(sp.local.name);
        else if (sp.type === 'ImportDefaultSpecifier') local.set(sp.local.name, 'default');
        else if (ARGS[sp.imported.name]) local.set(sp.local.name, sp.imported.name);
      });
    }
    if (node.type === 'ImportDeclaration' && isRoslib(node.source)) {
      node.specifiers.filter((sp) => sp.type === 'ImportDefaultSpecifier').forEach((sp) => roslib.add(sp.local.name));
    }
    if (node.type === 'VariableDeclaration') {
      node.declarations.filter((d) => d.id.type === 'Identifier').forEach((d) => {
        consts.set(d.id.name, [...(consts.get(d.id.name) || []), { kind: node.kind, init: d.init }]);
      });
    }
  });
  // The plain keys of an options argument: an object literal, or a const bound once to one.
  const keysOf = (arg) => {
    if (!arg) return [];
    let obj = arg;
    if (arg.type === 'Identifier') {
      const decls = consts.get(arg.name) || [];
      if (decls.length !== 1 || decls[0].kind !== 'const') refuse('options not bound once by const', arg);
      obj = decls[0].init;
    }
    if (!obj || obj.type !== 'ObjectExpression') refuse('options that are not an object literal', arg);
    return obj.properties.map((p) => {
      if (p.type !== 'Property' || p.computed) refuse('a spread or computed key in the options', p);
      return p.key.type === 'Identifier' ? p.key.name : String(p.key.value);
    });
  };
  const literalType = (node) => node && node.type === 'Literal' && typeof node.value === 'string';
  const found = [];
  walk(ast, (node) => {
    if (node.type === 'CallExpression') {
      const { callee } = node;
      let exported = null;
      if (callee.type === 'Identifier' && local.has(callee.name)) exported = local.get(callee.name);
      if (callee.type === 'MemberExpression' && !callee.computed && callee.object.type === 'Identifier'
        && namespaces.has(callee.object.name)) {
        exported = callee.property.name;
      }
      if (!ARGS[exported]) return;
      const [nameAt, typeAt, optionsAt] = ARGS[exported];
      const type = node.arguments[typeAt];
      if (rel === FACTORY) {
        found.push(['factory', text(node.arguments[nameAt]), text(type), text(node.arguments[optionsAt])]);
        return;
      }
      if (!literalType(type)) refuse('a topic type that is not a string literal', type);
      const keys = keysOf(node.arguments[optionsAt]).filter((k) => exported !== 'default' || !HOOK_KEYS.has(k));
      found.push(['factory', text(node.arguments[nameAt]), text(type), keys.join(',')]);
    }
    if (node.type === 'NewExpression' && node.callee.type === 'MemberExpression' && !node.callee.computed
      && node.callee.object.type === 'Identifier' && roslib.has(node.callee.object.name)
      && node.callee.property.name === 'Topic' && rel !== FACTORY) {
      const [opts] = node.arguments;
      const props = opts && opts.type === 'ObjectExpression' ? opts.properties : refuse('a raw Topic without an object literal', opts);
      const prop = (key) => props.find((p) => p.type === 'Property' && !p.computed && p.key.name === key);
      const type = prop('messageType') && prop('messageType').value;
      if (!literalType(type)) refuse('a topic type that is not a string literal', type || opts);
      const keys = keysOf(opts).filter((k) => !RAW_KEYS.has(k));
      found.push(['raw', text(prop('name') && prop('name').value), text(type), keys.join(',')]);
    }
  });
  return found;
}

const TOPICS = sourceFiles(SRC).flatMap((file) => {
  const rel = path.relative(SRC, file).split(path.sep).join('/');
  return topicsIn(rel, fs.readFileSync(file, 'utf8')).map((row) => [rel, ...row]);
});

const sorted = (rows) => rows.map((r) => r.join(' | ')).sort();

describe('every Topic the app makes names its message type and its options', () => {
  it('the Topics equal the table, type for type and option for option', () => {
    expect(sorted(TOPICS)).toEqual(sorted(TOPIC_TYPES));
  });

  it('every factory call passes only options the factory forwards', () => {
    const passed = TOPICS.filter(([rel, how]) => how === 'factory' && rel !== FACTORY)
      .flatMap(([, , , , keys]) => (keys ? keys.split(',') : []));
    expect(passed.length).toBeGreaterThan(10);
    expect([...new Set(passed)].filter((k) => !TOPIC_OPTION_KEYS.includes(k))).toEqual([]);
  });

  it.each([
    ['the named export', "import { subscribeRosTopic } from './useRosTopic';\nsubscribeRosTopic(u, '/x', 'a/msg/B', {}, f);",
      [['factory', "'/x'", "'a/msg/B'", '']]],
    ['the default under another name', "import watch from '../hooks/useRosTopic';\nwatch(T, 'a/msg/B', { url, throttle_rate: 1 });",
      [['factory', 'T', "'a/msg/B'", 'throttle_rate']]],
    ['a named export under another name', "import { subscribeRosTopic as s } from './useRosTopic';\ns(u, T, 'a/msg/B');",
      [['factory', 'T', "'a/msg/B'", '']]],
    ['a namespace', "import * as R from './useRosTopic';\nR.subscribeRosTopic(u, T, 'a/msg/B');\nR.default(N, 'c/msg/D');",
      [['factory', 'T', "'a/msg/B'", ''], ['factory', 'N', "'c/msg/D'", '']]],
    ['options bound once by const', "import useRosTopic from './useRosTopic';\nconst O = { enabled, queue_length: 1 };\n"
      + "useRosTopic(T, 'a/msg/B', O);", [['factory', 'T', "'a/msg/B'", 'queue_length']]],
    ['a raw Topic under another roslib name', "import R from 'roslib';\nnew R.Topic({ ros, name: N, messageType: 'a/msg/B', latch: true });",
      [['raw', 'N', "'a/msg/B'", 'latch']]],
    ['another module of the same name elsewhere', "import { subscribeRosTopic } from './other';\nsubscribeRosTopic(u, T, 'a/msg/B');",
      []],
  ])('the scan reads %s', (_what, source, expected) => {
    expect(topicsIn('x.js', source)).toEqual(expected);
  });

  it.each([
    ['a type that is not a string literal', "import useRosTopic from './useRosTopic';\nuseRosTopic(T, TYPE, {}, f);",
      /not a string literal/],
    ['spread options', "import useRosTopic from './useRosTopic';\nuseRosTopic(T, 'a/msg/B', { ...O }, f);",
      /spread or computed key/],
    ['a computed option key', "import { subscribeRosTopic } from './useRosTopic';\nsubscribeRosTopic(u, T, 'a/msg/B', { [k]: 1 });",
      /spread or computed key/],
    ['options from a call', "import { subscribeRosTopic } from './useRosTopic';\nsubscribeRosTopic(u, T, 'a/msg/B', opts());",
      /not an object literal/],
    ['options bound by let', "import useRosTopic from './useRosTopic';\nlet O = {};\nuseRosTopic(T, 'a/msg/B', O);",
      /bound once by const/],
    ['a raw Topic with a computed type', "import ROSLIB from 'roslib';\nnew ROSLIB.Topic({ ros, name: N, messageType: T });",
      /not a string literal/],
  ])('the scan refuses %s', (_what, source, why) => {
    expect(() => topicsIn('x.js', source)).toThrow(why);
  });
});
