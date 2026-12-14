/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The message type of every topic the app subscribes. hooks/useRosTopic.js is
// the one maker of a ROSLIB.Topic (rosReconnectFence.test.js), and the wire
// inventory (src/__tests__/wireInventory.test.js) reads every NAME handed to it
// but no type: a caller whose type changed (/heartbeat as std_msgs/msg/String)
// subscribed a topic that never delivers, and no test failed. Here every call
// of the factory, reached by any name its import gives it (the named export,
// the default under any name, a namespace member), hands a string literal as
// its type, and the calls equal TOPIC_TYPES: a changed type, a new call or a
// call that went fails. The factory's own forward is the one non-literal.

import fs from 'node:fs';
import path from 'node:path';
import * as espree from 'espree';
import { describe, expect, it } from 'vitest';

const SRC = path.resolve(__dirname, '../..');
const OPTIONS = { ecmaVersion: 'latest', sourceType: 'module', ecmaFeatures: { jsx: true }, range: true };
const FACTORY = 'hooks/useRosTopic.js';
// Where each export of the factory takes the name and the type.
const ARGS = { subscribeRosTopic: [1, 2], default: [0, 1] };

// [file, the name argument as written, the type argument as written]
const TOPIC_TYPES = [
  ['components/UrdfTwin.jsx', 'jointTopic', "'sensor_msgs/msg/JointState'"],
  ['components/Workshop/CameraFeedOverlay.jsx', 'topic', "'sensor_msgs/CompressedImage'"],
  ['components/Workshop/calibration/useCalibrationState.js', 'CALIBRATION_STATE_TOPIC', "'std_msgs/msg/String'"],
  ['components/Workshop/calibration/useCalibrationState.js', 'SCENE_CAMERA_PROFILE_TOPIC', "'std_msgs/msg/String'"],
  ['features/cloudInference/robotCalls.js', 'STATE_TOPIC', "'std_msgs/msg/String'"],
  ['features/editDataset/hooks/useDatenState.js', 'STATE_TOPIC', "'std_msgs/msg/String'"],
  ['features/hfToken/robotChannel.js', 'STATE_TOPIC', "'std_msgs/msg/String'"],
  ['hooks/useCameraLiveness.js', 'fullTopic', "'sensor_msgs/msg/CompressedImage'"],
  ['hooks/useJointLiveness.js', 'topic', "'sensor_msgs/msg/JointState'"],
  ['hooks/useRobotActivation.js', 'ACTIVATION_TOPIC', "'std_msgs/msg/String'"],
  ['hooks/useRosTopic.js', 'name', 'messageType'],
  ['hooks/useRosTopicSubscription.js', "'/task/status'", "'physical_ai_interfaces/msg/TaskStatus'"],
  ['hooks/useRosTopicSubscription.js', "'/heartbeat'", "'std_msgs/msg/Empty'"],
  ['hooks/useRosTopicSubscription.js', "'/huggingface/status'", "'physical_ai_interfaces/msg/HFOperationStatus'"],
  ['hooks/useRosTopicSubscription.js', "'/workflow/sensors'", "'physical_ai_interfaces/msg/SensorSnapshot'"],
  ['hooks/useRosTopicSubscription.js', "'/workflow/status'", "'physical_ai_interfaces/msg/WorkflowStatus'"],
  ['hooks/useSceneCameraProfile.js', 'SCENE_CAMERA_PROFILE_TOPIC', "'std_msgs/msg/String'"],
  ['hooks/useSignalStatus.js', 'SIGNAL_STATUS_TOPIC', "'std_msgs/msg/String'"],
  ['hooks/useSimObjects.js', 'SIM_OBJECTS_TOPIC', "'std_msgs/msg/String'"],
  ['hooks/useTowerState.js', 'topicName', "'std_msgs/msg/String'"],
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

// Every call of the factory in `source` as [name text, type text]; a type that is
// not a string literal is a refusal, except in the factory itself.
function factoryCalls(rel, source) {
  const ast = espree.parse(source, OPTIONS);
  const text = (node) => (node ? source.slice(node.range[0], node.range[1]) : '<none>');
  const local = new Map(rel === FACTORY ? [['subscribeRosTopic', 'subscribeRosTopic']] : []);
  const namespaces = new Set();
  walk(ast, (node) => {
    if (node.type !== 'ImportDeclaration' || !isFactoryModule(node.source)) return;
    node.specifiers.forEach((sp) => {
      if (sp.type === 'ImportNamespaceSpecifier') namespaces.add(sp.local.name);
      else if (sp.type === 'ImportDefaultSpecifier') local.set(sp.local.name, 'default');
      else if (ARGS[sp.imported.name]) local.set(sp.local.name, sp.imported.name);
    });
  });
  const found = [];
  walk(ast, (node) => {
    if (node.type !== 'CallExpression') return;
    const { callee } = node;
    let exported = null;
    if (callee.type === 'Identifier' && local.has(callee.name)) exported = local.get(callee.name);
    if (callee.type === 'MemberExpression' && !callee.computed && callee.object.type === 'Identifier'
      && namespaces.has(callee.object.name)) {
      exported = callee.property.name === 'default' ? 'default' : callee.property.name;
    }
    if (!ARGS[exported]) return;
    const [nameAt, typeAt] = ARGS[exported];
    const type = node.arguments[typeAt];
    if (rel !== FACTORY && !(type && type.type === 'Literal' && typeof type.value === 'string')) {
      throw new Error(`${rel}: a topic type that is not a string literal: ${text(type)}`);
    }
    found.push([text(node.arguments[nameAt]), text(type)]);
  });
  return found;
}

const CALLS = sourceFiles(SRC).flatMap((file) => {
  const rel = path.relative(SRC, file).split(path.sep).join('/');
  return factoryCalls(rel, fs.readFileSync(file, 'utf8')).map(([name, type]) => [rel, name, type]);
});

const sorted = (rows) => rows.map((r) => r.join(' | ')).sort();

describe('every topic the app subscribes names its message type', () => {
  it('the factory calls equal the table, type for type', () => {
    expect(sorted(CALLS)).toEqual(sorted(TOPIC_TYPES));
  });

  it.each([
    ['the named export', "import { subscribeRosTopic } from './useRosTopic';\nsubscribeRosTopic(u, '/x', 'a/msg/B', {}, f);",
      [["'/x'", "'a/msg/B'"]]],
    ['the default under another name', "import watch from '../hooks/useRosTopic';\nwatch(T, 'a/msg/B', {}, f);",
      [['T', "'a/msg/B'"]]],
    ['a named export under another name', "import { subscribeRosTopic as s } from './useRosTopic';\ns(u, T, 'a/msg/B');",
      [['T', "'a/msg/B'"]]],
    ['a namespace', "import * as R from './useRosTopic';\nR.subscribeRosTopic(u, T, 'a/msg/B');\nR.default(N, 'c/msg/D');",
      [['T', "'a/msg/B'"], ['N', "'c/msg/D'"]]],
    ['another module of the same name elsewhere', "import { subscribeRosTopic } from './other';\nsubscribeRosTopic(u, T, 'a/msg/B');",
      []],
  ])('the scan reads %s', (_what, source, expected) => {
    expect(factoryCalls('x.js', source)).toEqual(expected);
  });

  it('a type that is not a string literal is refused', () => {
    expect(() => factoryCalls('x.js', "import useRosTopic from './useRosTopic';\nuseRosTopic(T, TYPE, {}, f);"))
      .toThrow(/not a string literal/);
  });
});
