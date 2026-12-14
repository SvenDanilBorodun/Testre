/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The wire inventory, React's half (spec C, C4-02, acceptance 1; C4-02b): every ROS name this app hands
// rosbridge, with the type it names, derived from the source and held equal to `used` in
// native/tests/fixtures/wire_manifest.json. The Python half (native/tests/test_wire_inventory.py) derives what the
// robot serves, with its types, and holds it to `served` in the same file, and asserts that served equals used up to
// the manifest's named exceptions, name for name and type for type: ONE truth, checked from both sides. A
// subscription whose type differs from the one the robot serves its topic with is refused by rosbridge
// (TypeConflictException, logged on the robot, never sent to the page) when it is the topic's first rosbridge
// subscription, and the page hears nothing; after another subscription with the served type it is only logged.
//
// Read with a real parser and scope analyser, never a scanner: eslint's own Linter parses every non-test module
// with espree and analyses it with eslint-scope (eslint is a direct devDependency, so nothing new is installed).
// A ROS name reaches rosbridge at three kinds of position:
//   * the `name` of `new ROSLIB.Topic({...})` / `new ROSLIB.Service({...})`;
//   * the first parameter of utils/mjpegStream.js::videoStreamUrl, a stream topic: web_video_server
//     subscribes to `<topic>/compressed` (the builder strips one suffix, the transport adds it again);
//   * through any function parameter that flows to one of those (callService, a hook, a component's prop).
// Every value at such a position must resolve, through scope analysis, to a string literal or a module constant:
// a literal, a template or `+` of them, a conditional's both branches, a const bound once, a member of an
// object-literal table, an import of such a constant, or a parameter, whose values are its default (a
// pattern's whole-object default included) and what every caller hands it. FAIL CLOSED: anything else fails
// the test instead of being read as nothing, notably
//   * a binding written again (`let` reassigned, `export let` reassigned), declared twice or destructured;
//   * a table a site reads whose members are written (`T.k =`, `T[k] =`, `delete`, `[T.k] = …`,
//     `({ a: T.k } = …)`, `for (T.k of …)`), or that is handed on (`Object.assign(T, …)`, `f(T)`, `const U = T`);
//   * a spread or a computed key inside the Topic or Service options, a spread among a call's arguments or a
//     JSX element's props;
//   * a function with a ROS-name parameter that is handed on as a value (an alias, `.call`, `.apply`,
//     `.bind`, an argument), destructured from a hook's result under another name, imported under another
//     name or as a namespace, re-exported, or imported at run time other than as react's
//     `lazy(() => import(…))`;
//   * ROSLIB reached other than as the default import of 'roslib' constructed as `new ROSLIB.X(…)`, and any
//     roslib operation the inventory does not read (ROS_OPERATIONS: a raw `callOnConnection`, the rosapi
//     helpers, `ros.Topic(…)`, a `.constructor`, the `.socket`), on whatever object;
//   * outside utils/rosConnectionManager.js, a `WebSocket` and an object literal whose `op` is one of rosbridge's;
//   * a code file under src this reader does not parse (.mjs, .cjs, .ts, .tsx, .mts, .cts), or a module imported
//     from outside src (data, `.json`, aside): Vite builds them too.
// Six positions carry a value the robot answers at run time; each is named in RUNTIME_SITES, resolved to what
// it can carry (the robot's camera list, the manifest's `camera_topics`, which the Python half derives from the
// server's config; or the calibration preview's constant), and met exactly once. Each hop from the robot's
// answer to the position is pinned (pinProvenance), and no function on that chain (CHAIN) writes a ROS name of
// its own. Any other unresolvable position fails.
//
// The type: a Topic's `messageType` and a Service's `serviceType` (exactly one each), resolved by the same rules,
// JOINTLY with the name: where the name and the type pass through the parameters of one function, each call site
// (and the defaults) is one context, so a caller's name is paired with that caller's type, never with another's.
// A name that reaches rosbridge without a type fails. A type is normalised the way rosbridge's ros_loader reads
// it: `pkg/Name` takes the endpoint's kind (`msg` for a Topic, `srv` for a Service), `pkg/msg/Name` or
// `pkg/srv/Name` must name that kind; any other spelling fails. A stream topic is consumed as
// sensor_msgs/msg/CompressedImage, the type web_video_server's ros_compressed streamer subscribes with. rosbridge
// 2.4.2 compares a subscription's type with the served one and ignores a service call's type (it converts the
// request with the served type); a Service's type is held to the served one anyway: the declared type is a
// declaration that must be true, and the check already holds when a later rosbridge compares service types.
// Every call of the topic factory (hooks/useRosTopic.js, reached by any name its import gives it) passes its
// Topic options as an object literal (or a const bound once to one) of plain keys among TOPIC_OPTION_KEYS (and
// the hook's own `enabled` and `url`); a raw Topic or Service carries only the keys ENDPOINT_KEYS allows.

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import * as espree from 'espree';
import { Linter } from 'eslint';
import { describe, expect, test } from 'vitest';

import { TOPIC_OPTION_KEYS } from '../hooks/useRosTopic';

const SRC = path.resolve(__dirname, '..');
const MANIFEST_PATH = path.resolve(SRC, '../../../native/tests/fixtures/wire_manifest.json');
const MANIFEST = JSON.parse(fs.readFileSync(MANIFEST_PATH, 'utf8'));

const PARSER_OPTIONS = { ecmaVersion: 'latest', sourceType: 'module', ecmaFeatures: { jsx: true } };
const ROSLIB_CLASSES = new Set(['Topic', 'Service', 'Ros', 'ServiceRequest', 'Message']);
const ENDPOINTS = new Set(['Topic', 'Service']);
// Each endpoint's type key and kind, and the keys its options may carry.
const TYPE_KEY = { Topic: 'messageType', Service: 'serviceType' };
const KIND = { Topic: 'msg', Service: 'srv' };
const ENDPOINT_KEYS = {
  Topic: ['ros', 'name', 'messageType', ...TOPIC_OPTION_KEYS],
  Service: ['ros', 'name', 'serviceType'],
};
// The topic factory's two exports and the index of each one's Topic options; the hook also takes these two.
const FACTORY = { rel: 'hooks/useRosTopic.js', options: { subscribeRosTopic: 3, default: 2 } };
const HOOK_KEYS = ['enabled', 'url'];
// web_video_server 2.1.1's ros_compressed streamer: rclcpp::Subscription<sensor_msgs::msg::CompressedImage>.
const STREAM_TYPE = 'sensor_msgs/msg/CompressedImage';
const HOOKS_WITH_DEPS = new Set(['useCallback', 'useMemo', 'useEffect', 'useLayoutEffect', 'useImperativeHandle']);
const WRAPPERS = new Set(['useCallback', 'memo', 'forwardRef']);
const STREAM_BUILDER = { rel: 'utils/mjpegStream.js', name: 'videoStreamUrl' };
const PREVIEW_CONSTANT = {
  rel: 'components/Workshop/calibration/calibrationCopy.js',
  name: 'CALIBRATION_PREVIEW_TOPIC',
};

// What a roslib connection or endpoint does with a name the inventory does not read: raw operations, rosapi
// helpers, the factories that make a Topic or Service without `new ROSLIB.X`, and a constructor read back.
const ROS_OPERATIONS = new Set(['authenticate', 'sendEncodedMessage', 'callOnConnection', 'setStatusLevel',
  'getActionServers', 'getTopics', 'getTopicsForType', 'getServices', 'getServicesForType', 'getServiceRequestDetails',
  'getServiceResponseDetails', 'getNodes', 'getNodeDetails', 'getParams', 'getTopicType', 'getServiceType',
  'getMessageDetails', 'decodeTypeDefs', 'getTopicsAndRawTypes', 'Param', 'Service', 'Topic', 'ActionClient',
  'SimpleActionServer', 'TFClient', 'constructor', 'socket']);
// The one module that may hold a socket and write a rosbridge op itself.
const CONNECTION_MANAGER = 'utils/rosConnectionManager.js';
// Every op rosbridge 2.4.2 registers (rosbridge_library/capabilities) and the two roslib 1.4.1 sends on its own.
const ROSBRIDGE_OPS = new Set(['subscribe', 'unsubscribe', 'publish', 'advertise', 'unadvertise', 'call_service',
  'service_response', 'advertise_service', 'unadvertise_service', 'send_action_goal', 'cancel_action_goal',
  'action_feedback', 'action_result', 'advertise_action', 'unadvertise_action', 'fragment', 'auth', 'set_level']);
// Code files Vite builds that this reader does not parse: each fails, never goes unread.
const UNREAD_CODE = /\.(mjs|cjs|ts|tsx|mts|cts)$/;
const MEMBER_BY_MEMBER = 'a ref holding a function with a ROS-name parameter read other than member by member';

const bare = (t) => (t.endsWith('/compressed') ? t.slice(0, -'/compressed'.length) : t);

// The six run-time positions: (module, the expression's tokens) -> what it carries.
const RUNTIME_SITES = [
  { rel: 'hooks/useCameraLiveness.js', expr: 'fullTopic', carries: 'cameras' },
  { rel: 'components/ImageGrid.js', expr: 'asignedImageTopicList[idx]', carries: 'camera list' },
  { rel: 'components/Record/CameraTiles.jsx', expr: 'tile.topic', carries: 'camera list' },
  { rel: 'components/Home/RobotHero.jsx', expr: 'sceneTopic', carries: 'camera list' },
  { rel: 'components/Workshop/calibration/HandheldView.jsx', expr: 'preview.topic', carries: 'preview' },
  { rel: 'components/Workshop/calibration/TablePlanView.jsx', expr: 'preview.topic', carries: 'preview' },
];

class Refusal extends Error {}

// Thrown while a name and a type are resolved jointly and a parameter of a function not yet bound to one call
// context is reached: the caller resolves once per context of that function.
class Unbound {
  constructor(fnKey, contexts) {
    this.fnKey = fnKey;
    this.contexts = contexts;
  }
}
const DEFAULTS = { kind: 'defaults' };   // the context in which a function's parameters take their defaults

const linter = new Linter();
let captured = null;
linter.defineRule('wire-inventory-capture', {
  create: (context) => ({ Program() { captured = context.sourceCode || context.getSourceCode(); } }),
});

const tokens = (code) => espree.tokenize(code, PARSER_OPTIONS).map((t) => t.value).join(' ');

function parse(rel, source) {
  captured = null;
  const config = { parserOptions: PARSER_OPTIONS, rules: { 'wire-inventory-capture': 'error' } };
  const messages = linter.verify(source, config);
  const fatal = messages.find((m) => m.fatal);
  if (fatal) throw new Error(`${rel}:${fatal.line}: ${fatal.message}`);
  const code = captured;
  const refs = new Map();
  code.scopeManager.scopes.forEach((scope) => scope.references.forEach((r) => refs.set(r.identifier, r)));
  const nodes = [];
  (function walk(node) {
    nodes.push(node);
    (code.visitorKeys[node.type] || []).forEach((key) => {
      const child = node[key];
      (Array.isArray(child) ? child : [child]).forEach((c) => { if (c && typeof c.type === 'string') walk(c); });
    });
  }(code.ast));
  return { rel, source, code, ast: code.ast, sm: code.scopeManager, refs, nodes };
}

function sourceFiles(dir, root = dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      return entry.name === '__tests__' || entry.name === '__mocks__' ? [] : sourceFiles(full, root);
    }
    const rel = path.relative(root, full).split(path.sep).join('/');
    if (UNREAD_CODE.test(entry.name)) throw new Refusal(`${rel}: a code file this inventory does not parse`);
    if (!/\.(js|jsx)$/.test(entry.name) || /\.(test|spec)\.jsx?$/.test(entry.name) || entry.name === 'setupTests.js') {
      return [];
    }
    return [[rel, fs.readFileSync(full, 'utf8')]];
  });
}

// ── the analysis ───────────────────────────────────────────────────────────────────────────────────

function analyse(files, { runtimeSites = [], cameraTopics = [] } = {}) {
  const mods = new Map([...files].map(([rel, source]) => [rel, parse(rel, source)]));
  const met = [];
  const used = new Set();

  const text = (mod, node) => tokens(mod.source.slice(node.range[0], node.range[1]));
  const refuse = (mod, node, why) => {
    throw new Refusal(`${mod.rel}:${node.loc.start.line}: ${why}: ${text(mod, node).slice(0, 100)}`);
  };
  const union = (sets) => new Set(sets.flatMap((s) => [...s]));
  const product = (a, b) => new Set([...a].flatMap((x) => [...b].map((y) => x + y)));
  const isFunction = (n) => /^(FunctionDeclaration|FunctionExpression|ArrowFunctionExpression)$/.test(n.type);
  const propName = (p) => (p.computed ? (p.key.type === 'Literal' ? String(p.key.value) : null)
    : (p.key.type === 'Identifier' ? p.key.name : String(p.key.value)));

  function resolveModule(fromRel, spec) {
    if (typeof spec !== 'string' || !spec.startsWith('.')) return null;
    const base = path.posix.normalize(path.posix.join(path.posix.dirname(fromRel), spec));
    return [base, `${base}.js`, `${base}.jsx`, `${base}/index.js`, `${base}/index.jsx`].find((c) => mods.has(c));
  }
  const moduleScope = (mod) => mod.sm.acquire(mod.ast, true);
  const scopeAt = (mod, node) => mod.code.getScope(node);
  function lookup(scope, name) {
    for (let s = scope; s; s = s.upper) if (s.set.has(name)) return s.set.get(name);
    return null;
  }
  const variableOf = (mod, id) => (mod.refs.get(id) || {}).resolved || null;

  // A runtime position named in RUNTIME_SITES, matched by its module and its expression's tokens; met once by the
  // names' own resolution (env-less), never by the joint one.
  function runtimeSite(mod, node, env) {
    const site = runtimeSites.find((s) => s.rel === mod.rel && tokens(s.expr) === text(mod, node));
    if (!site) return null;
    if (!env) met.push(`${site.rel} ${site.expr}`);
    if (site.carries === 'cameras') return new Set(cameraTopics);
    if (site.carries === 'camera list') return new Set(cameraTopics.map(bare));
    return exportValues(mods.get(PREVIEW_CONSTANT.rel), PREVIEW_CONSTANT.name, []);
  }

  // The strings `node` can carry. With `env` (resolving jointly), a parameter of a function `env` binds to one
  // context takes that context's values, and one of a function it does not bind throws Unbound.
  function values(mod, node, trail, env = null) {
    const site = runtimeSite(mod, node, env);
    if (site) return site;
    switch (node.type) {
      case 'Literal':
        if (typeof node.value === 'string') return new Set([node.value]);
        break;
      case 'TemplateLiteral':
        return node.quasis.reduce((acc, q, i) => {
          const withText = product(acc, new Set([q.value.cooked]));
          return i < node.expressions.length
            ? product(withText, values(mod, node.expressions[i], trail, env)) : withText;
        }, new Set(['']));
      case 'BinaryExpression':
        if (node.operator === '+') {
          return product(values(mod, node.left, trail, env), values(mod, node.right, trail, env));
        }
        break;
      case 'ConditionalExpression':
        return union([values(mod, node.consequent, trail, env), values(mod, node.alternate, trail, env)]);
      case 'Identifier': {
        const variable = variableOf(mod, node);
        if (!variable) refuse(mod, node, 'bound nowhere in this module');
        return bindingValues(mod, variable, trail, env);
      }
      case 'MemberExpression':
        return memberValues(mod, node, trail, env);
      default:
    }
    return refuse(mod, node, 'neither a literal, a constant nor a parameter every caller fills');
  }

  function writesBeyondInit(variable) {
    return variable.references.filter((r) => r.isWrite() && !r.init);
  }

  function bindingValues(mod, variable, trail, env = null) {
    if (variable.defs.length !== 1) refuse(mod, variable.identifiers[0], 'declared more than once');
    const def = variable.defs[0];
    if (def.type === 'Variable') {
      const decl = def.node;
      if (decl.id.type !== 'Identifier') refuse(mod, decl, 'a destructured binding');
      if (!decl.init) refuse(mod, decl, 'declared without a value');
      if (writesBeyondInit(variable).length) refuse(mod, writesBeyondInit(variable)[0].identifier, 'written again');
      return values(mod, decl.init, trail, env);
    }
    if (def.type === 'ImportBinding') {
      if (def.node.type === 'ImportNamespaceSpecifier') refuse(mod, def.node, 'a namespace used as a value');
      const target = resolveModule(mod.rel, def.parent.source.value);
      if (!target) refuse(mod, def.parent, 'a value from a package or a missing module');
      const name = def.node.type === 'ImportDefaultSpecifier' ? 'default' : def.node.imported.name;
      return exportValues(mods.get(target), name, trail, env);
    }
    if (def.type === 'Parameter') return parameterValues(mod, variable, def, trail, env);
    return refuse(mod, def.name, `a ${def.type} binding`);
  }

  function exportValues(mod, name, trail, env = null) {
    for (const node of mod.ast.body) {
      if (node.type === 'ExportNamedDeclaration' && !node.source) {
        if (node.declaration && node.declaration.type === 'VariableDeclaration') {
          const decl = node.declaration.declarations.find((d) => d.id.type === 'Identifier' && d.id.name === name);
          if (decl) return bindingValues(mod, mod.sm.getDeclaredVariables(decl)[0], trail, env);
        }
        const spec = node.specifiers.find((s) => s.exported.name === name);
        if (spec) return bindingValues(mod, lookup(moduleScope(mod), spec.local.name), trail, env);
      }
      if (node.type === 'ExportNamedDeclaration' && node.source) {
        const spec = node.specifiers.find((s) => s.exported.name === name);
        if (spec) {
          if (spec.local.name !== name) refuse(mod, node, 're-exported under another name');
          return exportValues(mods.get(resolveModule(mod.rel, node.source.value)) || refuse(mod, node, 'no module'),
            name, trail, env);
        }
      }
      if (node.type === 'ExportDefaultDeclaration' && name === 'default') {
        const d = node.declaration;
        if (d.type === 'Identifier') {
          return bindingValues(mod, variableOf(mod, d) || refuse(mod, d, 'unbound'), trail, env);
        }
        return values(mod, d, trail, env);
      }
    }
    return refuse(mod, mod.ast, `exports no constant ${name}`);
  }

  // A table: an object literal of string values, bound once, whose members nothing writes or hands on.
  function tableOf(mod, variable) {
    if (variable.defs.length !== 1) refuse(mod, variable.identifiers[0], 'declared more than once');
    const def = variable.defs[0];
    if (def.type === 'ImportBinding' && def.node.type !== 'ImportNamespaceSpecifier') {
      const target = mods.get(resolveModule(mod.rel, def.parent.source.value) || '');
      if (!target) refuse(mod, def.parent, 'a table from a package or a missing module');
      untouchedTable(mod, variable);
      const name = def.node.type === 'ImportDefaultSpecifier' ? 'default' : def.node.imported.name;
      const exported = exportedBinding(target, name);
      return tableOf(target, exported);
    }
    if (def.type !== 'Variable' || def.node.id.type !== 'Identifier' || !def.node.init) {
      refuse(mod, def.name, 'not a table bound once to an object literal');
    }
    let init = def.node.init;
    if (init.type === 'CallExpression' && text(mod, init.callee) === tokens('Object.freeze')
        && init.arguments.length === 1) {
      [init] = init.arguments;
    }
    if (init.type !== 'ObjectExpression') refuse(mod, init, 'not an object literal');
    untouchedTable(mod, variable);
    importersOf(mod, variable).forEach(({ mod: m, variable: v }) => untouchedTable(m, v));
    const table = new Map();
    init.properties.forEach((p) => {
      if (p.type !== 'Property' || p.kind !== 'init' || p.method || propName(p) === null) {
        refuse(mod, p, 'a table entry that is not a plain key and value');
      }
      table.set(propName(p), p.value);
    });
    return { mod, table };
  }

  function untouchedTable(mod, variable) {
    variable.references.forEach((r) => {
      const id = r.identifier;
      const p = id.parent;
      if (r.isWrite()) {
        if (r.init) return;
        refuse(mod, id, 'a table written again');
      }
      if (p.type === 'ExportSpecifier') return;
      const member = p.type === 'MemberExpression' && p.object === id;
      const written = member && (assignedTo(p) || p.parent.type === 'UpdateExpression'
        || (p.parent.type === 'UnaryExpression' && p.parent.operator === 'delete'));
      if (!member || written) refuse(mod, id, 'a table whose members are written or that is handed on');
    });
  }

  // Whether a member expression is the target of an assignment: `T.a = …`, `[T.a] = …`, `({ x: T.a } = …)`,
  // `for (T.a of …)`, `T.a += …`.
  function assignedTo(node) {
    let n = node;
    for (;;) {
      const p = n.parent;
      if ((p.type === 'AssignmentExpression' && p.left === n) || ((p.type === 'ForOfStatement'
          || p.type === 'ForInStatement') && p.left === n)) {
        return true;
      }
      const inPattern = p.type === 'ArrayPattern' || p.type === 'RestElement' || p.type === 'ObjectPattern'
        || (p.type === 'AssignmentPattern' && p.left === n)
        || (p.type === 'Property' && p.value === n && p.parent.type === 'ObjectPattern');
      if (!inPattern) return false;
      n = p;
    }
  }

  function exportedBinding(mod, name) {
    for (const node of mod.ast.body) {
      if (node.type === 'ExportNamedDeclaration' && !node.source) {
        if (node.declaration && node.declaration.type === 'VariableDeclaration') {
          const decl = node.declaration.declarations.find((d) => d.id.type === 'Identifier' && d.id.name === name);
          if (decl) return mod.sm.getDeclaredVariables(decl)[0];
        }
        const spec = node.specifiers.find((s) => s.exported.name === name);
        if (spec) return lookup(moduleScope(mod), spec.local.name);
      }
      if (node.type === 'ExportDefaultDeclaration' && name === 'default' && node.declaration.type === 'Identifier') {
        return variableOf(mod, node.declaration);
      }
    }
    return refuse(mod, mod.ast, `exports no binding ${name}`);
  }

  function memberValues(mod, node, trail, env) {
    if (node.object.type !== 'Identifier') refuse(mod, node, 'a member of something that is not a name');
    const variable = variableOf(mod, node.object) || refuse(mod, node.object, 'bound nowhere in this module');
    const def = variable.defs[0];
    if (variable.defs.length === 1 && def.type === 'ImportBinding' && def.node.type === 'ImportNamespaceSpecifier') {
      const target = mods.get(resolveModule(mod.rel, def.parent.source.value) || '');
      if (!target || (node.computed && node.property.type !== 'Literal')) refuse(mod, node, 'a namespace member');
      return exportValues(target, node.computed ? String(node.property.value) : node.property.name, trail, env);
    }
    const { mod: tmod, table } = tableOf(mod, variable);
    if (!node.computed || node.property.type === 'Literal') {
      const key = node.computed ? String(node.property.value) : node.property.name;
      if (!table.has(key)) refuse(mod, node, 'no such table entry');
      return values(tmod, table.get(key), trail, env);
    }
    return union([...table.values()].map((v) => values(tmod, v, trail, env)));
  }

  // ── parameters: their default and what every caller hands them ──
  // Each context of a function hands its parameters values: its defaults (DEFAULTS) and each call site. Alone,
  // a parameter carries the union over every context; resolved jointly (`env`), one context's.
  function parameterValues(mod, variable, def, trail, env) {
    const fn = def.node;
    let position = null;
    let whole = null;
    fn.params.forEach((param, index) => {
      const outer = param.type === 'AssignmentPattern' ? param.left : param;
      if (outer === def.name) {
        position = { index, key: null, fallback: param.type === 'AssignmentPattern' ? param.right : null };
      }
      if (outer.type === 'ObjectPattern' && outer.properties.some((p) => p.type !== 'RestElement'
          && (p.value.type === 'AssignmentPattern' ? p.value.left : p.value) === def.name)) {
        whole = param.type === 'AssignmentPattern' ? param.right : null;
      }
      if (outer.type === 'ObjectPattern') {
        outer.properties.forEach((p) => {
          if (p.type === 'RestElement') {
            if (p.argument === def.name) refuse(mod, p, 'a rest parameter');
            return;
          }
          const target = p.value.type === 'AssignmentPattern' ? p.value.left : p.value;
          if (target === def.name) {
            if (propName(p) === null) refuse(mod, p, 'a computed parameter key');
            const fallback = p.value.type === 'AssignmentPattern' ? p.value.right : null;
            position = { index, key: propName(p), fallback };
          }
        });
      }
    });
    if (!position) refuse(mod, def.name, 'a parameter in a pattern this inventory does not read');
    if (writesBeyondInit(variable).some((r) => r.identifier !== def.name)) {
      refuse(mod, def.name, 'a parameter written again');
    }
    // `({ topic = d } = { topic: w })`: a call without the argument takes w.
    if (whole && (whole.type !== 'ObjectExpression'
        || whole.properties.some((p) => p.type !== 'Property' || propName(p) === null))) {
      refuse(mod, whole, 'a whole-object default that is not a plain object literal');
    }
    const key = `${mod.rel}:${fn.range[0]}:${position.index}:${position.key}`;
    if (trail.includes(key)) refuse(mod, fn, 'a parameter that reaches itself');
    const next = [...trail, key];
    const contexts = () => [DEFAULTS, ...callSites(mod, fn)];
    const inContext = (context) => contextValues(mod, context, position, whole, next, env);
    if (env) {
      const fnKey = `${mod.rel}:${fn.range[0]}`;
      if (!env.has(fnKey)) throw new Unbound(fnKey, contexts);
      return inContext(env.get(fnKey));
    }
    const out = union(contexts().map(inContext));
    if (!out.size) refuse(mod, def.name, 'no value reaches this parameter');
    return out;
  }

  // What one context hands the parameter at `position`: one call site's argument, or the default where the call
  // leaves it out (the whole-object default where it leaves the object out); DEFAULTS, a call without arguments.
  function contextValues(mod, context, position, whole, next, env) {
    const fallback = () => (position.fallback ? values(mod, position.fallback, next, env) : new Set());
    const wholeDefault = () => {
      const given = whole ? whole.properties.filter((p) => propName(p) === position.key) : [];
      return given.length ? union(given.map((p) => values(mod, p.value, next, env))) : fallback();
    };
    if (context === DEFAULTS) return position.key === null ? fallback() : union([fallback(), wholeDefault()]);
    const out = [];
    if (context.kind === 'jsx') {
      if (position.index !== 0 || position.key === null) {
        refuse(context.mod, context.node, 'a component whose positional parameter is a ROS name');
      }
      context.node.attributes.forEach((a) => {
        if (a.type === 'JSXSpreadAttribute') {
          refuse(context.mod, a, 'spread props into a component that forwards a ROS name');
        }
        if (a.name.name !== position.key) return;
        if (!a.value) refuse(context.mod, a, 'a ROS-name prop without a value');
        out.push(a.value.type === 'Literal' ? new Set([a.value.value])
          : values(context.mod, a.value.expression, next, env));
      });
      return out.length ? union(out) : fallback();
    }
    const args = context.node.arguments;
    if (args.slice(0, position.index + 1).some((a) => a.type === 'SpreadElement')) {
      refuse(context.mod, context.node, 'spread arguments');
    }
    const arg = args[position.index];
    if (!arg) return position.key === null ? fallback() : wholeDefault();
    if (position.key === null) return values(context.mod, arg, next, env);
    if (arg.type !== 'ObjectExpression') refuse(context.mod, arg, 'a ROS-name option not handed as an object literal');
    arg.properties.forEach((p) => {
      if (p.type === 'SpreadElement') refuse(context.mod, p, 'a spread among ROS-name options');
      if (propName(p) === null) refuse(context.mod, p, 'a computed option key');
      if (propName(p) === position.key) out.push(values(context.mod, p.value, next, env));
    });
    return out.length ? union(out) : fallback();
  }

  // The (name, type) pairs a Topic or Service can carry, resolved JOINTLY: a function whose parameters either
  // reaches is resolved once per context, so a call site's name is paired only with that call site's type.
  function jointValues(mod, nameNode, typeNode, env = new Map()) {
    let names;
    let types;
    try {
      names = values(mod, nameNode, [], env);
      types = values(mod, typeNode, [], env);
    } catch (e) {
      if (!(e instanceof Unbound)) throw e;
      const bound = (context) => new Map(env).set(e.fnKey, context);
      return union(e.contexts().map((context) => jointValues(mod, nameNode, typeNode, bound(context))));
    }
    if (names.size && !types.size) refuse(mod, typeNode, `a name that reaches rosbridge without a type: ${[...names]}`);
    return new Set([...names].flatMap((n) => [...types].map((t) => JSON.stringify([n, t]))));
  }

  // The bindings a function is reached through: its name, or the const it is assigned to (through one
  // useCallback / memo / forwardRef), or the module's default export.
  function bindingsOf(mod, fn) {
    if (fn.type === 'FunctionDeclaration' && fn.id) {
      return [{ mod, variable: mod.sm.getDeclaredVariables(fn).find((v) => v.defs[0].type === 'FunctionName') }];
    }
    let node = fn;
    let p = fn.parent;
    const callee = p.type === 'CallExpression' ? text(mod, p.callee) : '';
    const wrapper = WRAPPERS.has(callee) || /^React \. (memo|forwardRef)$/.test(callee);
    if (p.type === 'CallExpression' && p.arguments[0] === node && wrapper) {
      node = p;
      p = p.parent;
    }
    if (p.type === 'VariableDeclarator' && p.init === node && p.id.type === 'Identifier') {
      return [{ mod, variable: mod.sm.getDeclaredVariables(p)[0] }];
    }
    if (p.type === 'ExportDefaultDeclaration') return [{ mod, variable: null, defaultExport: true }];
    return refuse(mod, fn, 'a parameter of a function nothing names');
  }

  function inHookDeps(id) {
    const arr = id.parent;
    const call = arr && arr.parent;
    return arr.type === 'ArrayExpression' && call && call.type === 'CallExpression'
      && call.arguments[call.arguments.length - 1] === arr
      && call.callee.type === 'Identifier' && HOOKS_WITH_DEPS.has(call.callee.name);
  }

  // Every place a function is called, through every binding, export, import and hook result it reaches.
  function callSites(mod, fn) {
    const out = [];
    const seen = new Set();
    bindingsOf(mod, fn).forEach((b) => follow(b.mod, b.variable, b.defaultExport ? ['default'] : null, out, seen));
    return out;
  }

  function follow(mod, variable, exportNames, out, seen) {
    const key = `${mod.rel}#${variable ? variable.name + variable.identifiers[0].range[0] : 'default'}`;
    if (seen.has(key)) return;
    seen.add(key);
    if (variable) {
      variable.references.forEach((r) => {
        const id = r.identifier;
        const p = id.parent;
        if (r.isWrite()) {
          if (r.init) return;
          refuse(mod, id, 'a function with a ROS-name parameter written again');
        }
        if (p.type === 'CallExpression' && p.callee === id) out.push({ kind: 'call', mod, node: p });
        else if (inHookDeps(id) || p.type === 'ExportSpecifier' || p.type === 'ExportDefaultDeclaration') {
          // a dependency list or an export: the export is followed below
        } else if (p.type === 'Property' && p.value === id && !p.computed && returnedObjectOwner(p.parent)) {
          const owner = returnedObjectOwner(p.parent);
          if (propName(p) !== variable.name) refuse(mod, p, 'returned under another name');
          hookResultConsumers(mod, owner, propName(p)).forEach((c) => follow(c.mod, c.variable, null, out, seen));
        } else if (p.type === 'Property' && p.value === id && !p.computed && refOf(mod, p.parent)) {
          if (propName(p) !== variable.name) refuse(mod, p, 'kept in a ref under another name');
          refReads(mod, refOf(mod, p.parent), variable.name, out);
        } else {
          refuse(mod, id, 'a function with a ROS-name parameter handed on as a value');
        }
      });
      mod.nodes.filter((n) => n.type === 'JSXOpeningElement').forEach((el) => {
        if (el.name.type === 'JSXIdentifier' && lookup(scopeAt(mod, el), el.name.name) === variable) {
          out.push({ kind: 'jsx', mod, node: el });
        }
        if (el.name.type === 'JSXMemberExpression' && lookup(scopeAt(mod, el), rootName(el.name)) === variable) {
          refuse(mod, el, 'a component reached as a member');
        }
      });
    }
    (exportNames || exportNamesOf(mod, variable)).forEach((name) => {
      importsOf(mod, name).forEach((imp) => follow(imp.mod, imp.variable, null, out, seen));
    });
  }

  // `R.current = { f, … }` with `const R = useRef(…)`: the function is read back as `R.current.f(…)` or as
  // `const v = R.current; v.f(…)`; any other read of R, R.current or v cannot be followed.
  function refOf(mod, obj) {
    const assign = obj.parent;
    if (obj.type !== 'ObjectExpression' || assign.type !== 'AssignmentExpression' || assign.right !== obj
        || assign.left.type !== 'MemberExpression' || assign.left.computed || assign.left.property.name !== 'current'
        || assign.left.object.type !== 'Identifier') {
      return null;
    }
    const ref = variableOf(mod, assign.left.object);
    const def = ref && ref.defs.length === 1 ? ref.defs[0] : null;
    if (!def || def.type !== 'Variable' || def.parent.kind !== 'const' || !def.node.init
        || text(mod, def.node.init.callee || def.node.init) !== 'useRef') {
      return null;
    }
    return ref;
  }

  function refReads(mod, ref, name, out) {
    const readMember = (member, holder) => {
      const parent = member.parent;
      if (parent.type === 'MemberExpression' && parent.object === member && !parent.computed) {
        if (parent.property.name !== name) return;
        if (parent.parent.type !== 'CallExpression' || parent.parent.callee !== parent) {
          refuse(mod, parent, `${name} read out of a ref other than to call it`);
        }
        out.push({ kind: 'call', mod, node: parent.parent });
        return;
      }
      if (holder) refuse(mod, member, MEMBER_BY_MEMBER);
      if (parent.type === 'VariableDeclarator' && parent.init === member && parent.id.type === 'Identifier'
          && parent.parent.kind === 'const') {
        mod.sm.getDeclaredVariables(parent)[0].references.forEach((r) => {
          if (r.init) return;
          const use = r.identifier.parent;
          if (use.type !== 'MemberExpression' || use.object !== r.identifier || use.computed) {
            refuse(mod, r.identifier, MEMBER_BY_MEMBER);
          }
          readMember(r.identifier, true);
        });
        return;
      }
      refuse(mod, member, MEMBER_BY_MEMBER);
    };
    ref.references.forEach((r) => {
      if (r.init || inHookDeps(r.identifier)) return;
      const member = r.identifier.parent;
      if (member.type !== 'MemberExpression' || member.object !== r.identifier || member.computed
          || member.property.name !== 'current') {
        refuse(mod, r.identifier, 'a ref holding a function with a ROS-name parameter handed on');
      }
      if (member.parent.type === 'AssignmentExpression' && member.parent.left === member) return;
      readMember(member, false);
    });
  }

  const rootName = (n) => (n.type === 'JSXMemberExpression' ? rootName(n.object) : n.name);

  function exportNamesOf(mod, variable) {
    const names = new Set();
    mod.ast.body.forEach((node) => {
      if (node.type === 'ExportNamedDeclaration' && !node.source) {
        const d = node.declaration;
        if (d && mod.sm.getDeclaredVariables(d).includes(variable)) names.add(variable.name);
        node.specifiers.forEach((s) => {
          if (lookup(moduleScope(mod), s.local.name) !== variable) return;
          if (s.exported.name !== s.local.name) refuse(mod, s, 'exported under another name');
          names.add(s.exported.name);
        });
      }
      if (node.type === 'ExportDefaultDeclaration') {
        const d = node.declaration;
        if ((d.type === 'Identifier' && variableOf(mod, d) === variable)
            || (isFunction(d) && mod.sm.getDeclaredVariables(d).includes(variable))) {
          names.add('default');
        }
      }
    });
    return [...names];
  }

  // The bindings other modules import `name` of `mod` under, refusing every form that cannot be followed.
  function importsOf(mod, name) {
    const found = [];
    mods.forEach((m) => {
      if (m === mod) return;
      m.nodes.forEach((n) => {
        const spec = n.source && n.source.type === 'Literal' ? n.source.value : null;
        const target = spec !== null ? resolveModule(m.rel, spec) : null;
        if (target !== mod.rel) return;
        if (n.type === 'ImportDeclaration') {
          n.specifiers.forEach((s) => {
            if (s.type === 'ImportNamespaceSpecifier') {
              refuse(m, s, `a namespace import of a module whose ${name} forwards a ROS name`);
            }
            const imported = s.type === 'ImportDefaultSpecifier' ? 'default' : s.imported.name;
            if (imported !== name) return;
            if (s.type === 'ImportSpecifier' && s.local.name !== name) refuse(m, s, 'imported under another name');
            found.push({ mod: m, variable: m.sm.getDeclaredVariables(s)[0] });
          });
        } else if (n.type === 'ExportNamedDeclaration' || n.type === 'ExportAllDeclaration') {
          refuse(m, n, `re-exports a module whose ${name} forwards a ROS name`);
        } else if (n.type === 'ImportExpression') {
          const lazy = lazyBinding(m, n);
          if (!lazy || name !== 'default') {
            refuse(m, n, `imports a module whose ${name} forwards a ROS name at run time`);
          }
          found.push({ mod: m, variable: lazy });
        }
      });
    });
    return found;
  }

  // `const X = lazy(() => import('…'))` / `React.lazy(…)` at module level: X is the module's default export.
  function lazyBinding(mod, importExpr) {
    const arrow = importExpr.parent;
    const call = arrow && arrow.parent;
    const decl = call && call.parent;
    if (arrow.type !== 'ArrowFunctionExpression' || arrow.body !== importExpr || arrow.params.length
        || !call || call.type !== 'CallExpression' || !reactsLazy(mod, call.callee) || call.arguments.length !== 1
        || decl.type !== 'VariableDeclarator' || decl.id.type !== 'Identifier' || decl.parent.kind !== 'const') {
      return null;
    }
    return mod.sm.getDeclaredVariables(decl)[0];
  }

  // `lazy` imported from 'react', or `React.lazy` with React the default or namespace import of 'react'.
  function reactsLazy(mod, callee) {
    const fromReact = (id, kinds, imported) => {
      const v = id.type === 'Identifier' ? variableOf(mod, id) : null;
      const d = v && v.defs.length === 1 ? v.defs[0] : null;
      return Boolean(d && d.type === 'ImportBinding' && d.parent.source.value === 'react' && kinds.includes(d.node.type)
        && (imported === null || (d.node.imported && d.node.imported.name === imported)));
    };
    if (callee.type === 'Identifier') return fromReact(callee, ['ImportSpecifier'], 'lazy');
    return callee.type === 'MemberExpression' && !callee.computed && callee.property.name === 'lazy'
      && fromReact(callee.object, ['ImportDefaultSpecifier', 'ImportNamespaceSpecifier'], null);
  }

  // A hook returns a function in `return { f, … }`: every caller must take it as `const { f } = hook()`.
  function returnedObjectOwner(obj) {
    if (obj.type !== 'ObjectExpression') return null;
    if (obj.parent.type === 'ReturnStatement') {
      let n = obj.parent.parent;
      while (n && !isFunction(n)) n = n.parent;
      return n;
    }
    return obj.parent.type === 'ArrowFunctionExpression' && obj.parent.body === obj ? obj.parent : null;
  }

  function hookResultConsumers(mod, hook, name) {
    return callSites(mod, hook).map((site) => {
      const decl = site.node.parent;
      if (site.kind !== 'call' || decl.type !== 'VariableDeclarator' || decl.init !== site.node
          || decl.id.type !== 'ObjectPattern') {
        return refuse(site.mod, site.node, `a hook result that hands out ${name} used other than destructured`);
      }
      let consumer = null;
      decl.id.properties.forEach((p) => {
        if (p.type === 'RestElement') refuse(site.mod, p, `a rest pattern over a hook result that hands out ${name}`);
        if (propName(p) !== name) return;
        if (p.value.type !== 'Identifier' || p.value.name !== name) refuse(site.mod, p, 'renamed destructuring');
        consumer = { mod: site.mod, variable: site.mod.sm.getDeclaredVariables(decl).find((v) => v.name === name) };
      });
      return consumer;
    }).filter(Boolean);
  }

  function importersOf(mod, variable) {
    return exportNamesOf(mod, variable).flatMap((name) => importsOf(mod, name));
  }

  // ── the positions ──
  function roslibSites(mod) {
    const sites = [];
    mod.nodes.forEach((n) => {
      if (n.type === 'ImportExpression' && n.source.type !== 'Literal') {
        refuse(mod, n, 'a run-time import of a computed module');
      }
      if ((n.type === 'ImportExpression' && n.source.value === 'roslib')
          || (n.type === 'CallExpression' && n.callee.type === 'Identifier' && n.callee.name === 'require')) {
        refuse(mod, n, 'roslib or a module reached other than by a static import');
      }
    });
    mod.sm.globalScope.through.forEach((r) => {
      if (r.identifier.name === 'ROSLIB') refuse(mod, r.identifier, 'ROSLIB used without importing roslib');
    });
    mod.nodes.forEach((n) => {
      const spec = n.source && n.source.type === 'Literal' ? n.source.value : null;
      if (typeof spec === 'string' && spec.startsWith('.') && !spec.endsWith('.json')
          && /^\.\.(\/|$)/.test(path.posix.normalize(path.posix.join(path.posix.dirname(mod.rel), spec)))) {
        refuse(mod, n, 'a module imported from outside src, which this reader does not parse');
      }
    });
    const roslib = new Set(mod.ast.body.filter((n) => n.type === 'ImportDeclaration' && n.source.value === 'roslib')
      .flatMap((imp) => imp.specifiers.flatMap((sp) => mod.sm.getDeclaredVariables(sp))));
    mod.nodes.forEach((n) => {
      if (n.type !== 'MemberExpression') return;
      const key = n.property;
      const name = !n.computed ? key.name : (key.type === 'Literal' ? key.value
        : (key.type === 'TemplateLiteral' && !key.expressions.length ? key.quasis[0].value.cooked : null));
      if (!ROS_OPERATIONS.has(name)) return;
      if (!n.computed && n.object.type === 'Identifier' && roslib.has(variableOf(mod, n.object))) return;
      refuse(mod, n, 'a roslib operation the inventory does not read');
    });
    if (mod.rel !== CONNECTION_MANAGER) {
      mod.nodes.forEach((n) => {
        const named = n.type === 'Literal' ? n.value
          : (n.type === 'TemplateLiteral' && !n.expressions.length ? n.quasis[0].value.cooked : null);
        if ((n.type === 'Identifier' && n.name === 'WebSocket') || named === 'WebSocket') {
          refuse(mod, n, 'a WebSocket outside the connection manager');
        }
        const op = n.type === 'Property' && propName(n) === 'op' ? n.value : null;
        const opText = op && (op.type === 'Literal' ? op.value
          : (op.type === 'TemplateLiteral' && !op.expressions.length ? op.quasis[0].value.cooked : null));
        if (ROSBRIDGE_OPS.has(opText)) refuse(mod, n, 'a rosbridge op written outside the connection manager');
      });
    }
    mod.ast.body.filter((n) => n.type === 'ImportDeclaration' && n.source.value === 'roslib').forEach((imp) => {
      if (imp.specifiers.length !== 1 || imp.specifiers[0].type !== 'ImportDefaultSpecifier') {
        refuse(mod, imp, 'roslib imported other than as its default');
      }
      mod.sm.getDeclaredVariables(imp.specifiers[0])[0].references.forEach((r) => {
        const member = r.identifier.parent;
        const construct = member.parent;
        if (member.type !== 'MemberExpression' || member.object !== r.identifier || member.computed
            || !ROSLIB_CLASSES.has(member.property.name) || construct.type !== 'NewExpression'
            || construct.callee !== member) {
          refuse(mod, r.identifier, 'ROSLIB used other than as new ROSLIB.X(…)');
        }
        const endpoint = member.property.name;
        if (!ENDPOINTS.has(endpoint)) return;
        const [options] = construct.arguments;
        if (!options || options.type !== 'ObjectExpression') {
          refuse(mod, construct, 'a Topic or Service without an object literal');
        }
        if (options.properties.some((p) => p.type === 'SpreadElement')) {
          refuse(mod, options, 'a spread inside Topic or Service options');
        }
        if (options.properties.some((p) => p.computed)) {
          refuse(mod, options, 'a computed key in Topic or Service options');
        }
        const names = options.properties.filter((p) => propName(p) === 'name');
        if (names.length !== 1) refuse(mod, options, 'a Topic or Service without exactly one name');
        const types = options.properties.filter((p) => propName(p) === TYPE_KEY[endpoint]);
        if (types.length !== 1) refuse(mod, options, `a ${endpoint} without exactly one ${TYPE_KEY[endpoint]}`);
        const stray = options.properties.find((p) => !ENDPOINT_KEYS[endpoint].includes(propName(p)));
        if (stray) refuse(mod, stray, `a ${endpoint} option this inventory does not allow`);
        sites.push({ name: names[0].value, type: types[0].value, kind: KIND[endpoint] });
      });
    });
    return sites;
  }

  const absolute = (name) => (name.startsWith('/') ? name : `/${name}`);
  // A type as rosbridge's ros_loader reads it: `pkg/Name` takes the endpoint's kind; `pkg/<kind>/Name` must name
  // it (ros_loader would fall back from another middle part; this inventory refuses the spelling instead).
  function normalise(mod, node, type, kind) {
    const parts = type.split('/');
    const ok = /^[a-z][a-z0-9_]*$/.test(parts[0]) && /^[A-Z][A-Za-z0-9]*$/.test(parts[parts.length - 1])
      && (parts.length === 2 || (parts.length === 3 && parts[1] === kind));
    if (!ok) refuse(mod, node, `not a ${kind} type as rosbridge reads it: ${type}`);
    return parts.length === 2 ? `${parts[0]}/${kind}/${parts[1]}` : type;
  }
  const typed = new Map();
  const note = (name, type) => typed.set(name, new Set([...(typed.get(name) || []), type]));

  mods.forEach((mod) => roslibSites(mod).forEach((site) => {
    const names = new Set([...values(mod, site.name, [])].map(absolute));
    names.forEach((n) => used.add(n));
    const pairs = [...jointValues(mod, site.name, site.type)].map((pair) => JSON.parse(pair));
    const paired = new Set(pairs.map(([n]) => absolute(n)));
    if ([...names].sort().join() !== [...paired].sort().join()) {
      refuse(mod, site.name, `names resolved alone and with their type differ: ${[...names]} / ${[...paired]}`);
    }
    pairs.forEach(([n, t]) => note(absolute(n), normalise(mod, site.type, t, site.kind)));
  }));
  const builder = mods.get(STREAM_BUILDER.rel);
  if (builder) {
    const fn = builder.ast.body
      .map((n) => (n.type === 'ExportNamedDeclaration' ? n.declaration : n))
      .find((n) => n && n.type === 'FunctionDeclaration' && n.id.name === STREAM_BUILDER.name);
    const topic = fn ? builder.sm.getDeclaredVariables(fn)
      .find((v) => v.defs[0].type === 'Parameter' && v.defs[0].name === fn.params[0])
      : null;
    if (!topic) throw new Refusal(`${STREAM_BUILDER.rel}: no ${STREAM_BUILDER.name}(topic, …)`);
    if (!builder.source.slice(fn.range[0], fn.range[1]).includes('type=ros_compressed&')) {
      refuse(builder, fn, `a stream not of type ros_compressed, the streamer that consumes ${STREAM_TYPE}`);
    }
    bindingValues(builder, topic, []).forEach((t) => {
      if (!t) return;   // '' streams nothing
      used.add(`${absolute(bare(t))}/compressed`);
      note(`${absolute(bare(t))}/compressed`, STREAM_TYPE);
    });
  }
  const factoryCalls = mods.has(FACTORY.rel) ? factoryOptions(mods.get(FACTORY.rel)) : 0;
  const shown = Object.fromEntries([...typed].sort().map(([n, ts]) => [n, [...ts].sort().join(' | ')]));
  return { used, typed: shown, factoryCalls, met, mods, text };

  // Every call of the topic factory's two exports, reached by any name its import gives them, hands its Topic
  // options as an object literal (or a const bound once to one) of plain keys the factory forwards. The hook's
  // own forward inside the factory is held by subscribeRosTopic's TypeError at run time. Answers the calls seen.
  function factoryOptions(factory) {
    const calls = Object.entries(FACTORY.options).flatMap(([exported, index]) => {
      const kind = exported === 'default' ? 'ExportDefaultDeclaration' : 'ExportNamedDeclaration';
      const fn = factory.ast.body.filter((n) => n.type === kind).map((n) => n.declaration)
        .find((d) => d && d.type === 'FunctionDeclaration' && (exported === 'default' || d.id.name === exported));
      if (!fn) throw new Refusal(`${FACTORY.rel}: no export ${exported}`);
      const allowed = exported === 'default' ? [...TOPIC_OPTION_KEYS, ...HOOK_KEYS] : TOPIC_OPTION_KEYS;
      return callSites(factory, fn).map((site) => {
        if (site.kind !== 'call') refuse(site.mod, site.node, 'the topic factory used as a component');
        return { site, arg: site.node.arguments[index], allowed };
      }).filter(({ site }) => site.mod !== factory);
    });
    const handed = new Set(calls.map(({ arg }) => arg));
    calls.forEach(({ site, arg, allowed }) => {
      const stray = optionKeys(site.mod, arg, handed).filter((k) => !allowed.includes(k));
      if (stray.length) refuse(site.mod, site.node, `a Topic option the factory does not forward: ${stray}`);
    });
    return calls.length;
  }

  // The keys of Topic options: an object literal, or a const bound once to one that is only read or handed to the
  // factory (`handed`, the factory calls' option arguments).
  function optionKeys(mod, arg, handed) {
    if (!arg) return [];
    let options = arg;
    if (arg.type === 'Identifier') {
      const v = variableOf(mod, arg);
      const def = v && v.defs.length === 1 ? v.defs[0] : null;
      if (!def || def.type !== 'Variable' || def.parent.kind !== 'const' || def.node.id.type !== 'Identifier') {
        refuse(mod, arg, 'Topic options not bound once by const');
      }
      v.references.forEach((r) => {
        const use = r.identifier.parent;
        const read = use.type === 'MemberExpression' && use.object === r.identifier && !assignedTo(use)
          && use.parent.type !== 'UpdateExpression' && !(use.parent.type === 'UnaryExpression'
          && use.parent.operator === 'delete');
        if (!r.init && !handed.has(r.identifier) && !read) {
          refuse(mod, r.identifier, 'Topic options written or handed on');
        }
      });
      options = def.node.init;
    }
    if (!options || options.type !== 'ObjectExpression') {
      refuse(mod, arg, 'Topic options that are not an object literal');
    }
    return options.properties.map((p) => {
      if (p.type !== 'Property' || p.computed) refuse(mod, p, 'a spread or computed key in Topic options');
      return propName(p);
    });
  }
}

// Every string literal or template inside `fn` that is or can become a ROS name: a literal starting with `/`,
// a template whose text starts with `/`, or starts with an expression followed by `/` (`${a}/x`).
function rosNameLiterals(mod, fn) {
  const found = [];
  mod.nodes.filter((n) => n.range[0] >= fn.range[0] && n.range[1] <= fn.range[1]).forEach((n) => {
    if (n.type === 'Literal' && typeof n.value === 'string' && n.value.startsWith('/')) {
      found.push(mod.source.slice(n.range[0], n.range[1]));
    }
    if (n.type === 'TemplateLiteral') {
      const q = n.quasis.map((x) => x.value.cooked);
      if (q[0].startsWith('/') || (q[0] === '' && q.slice(1).some((x) => x.startsWith('/')))) {
        found.push(mod.source.slice(n.range[0], n.range[1]));
      }
    }
  });
  return found;
}

// The functions every run-time value passes through, from the robot's answer to its position. None may write a
// ROS name of its own (rosNameLiterals), except the named texts below, each of which is no such name.
const CHAIN = [
  ['hooks/useRosServiceCaller.js', 'getImageTopicList'],
  ['components/ImageGrid.js', 'ImageGrid'],
  ['components/ImageTopicSelectModal.js', 'ImageTopicSelectModal'],
  ['components/CloudInference/CloudInferenceView.jsx', 'CloudInferenceView'],
  ['hooks/useCameraLiveness.js', 'useCameraLiveness'],
  ['pages/RecordPage.js', 'RecordPage'],
  ['components/Record/CameraTiles.jsx', 'CameraTiles'],
  ['components/Record/CameraTiles.jsx', 'cameraTiles'],
  ['components/Record/CameraTiles.jsx', 'Tile'],
  ['hooks/useRobotImageTopics.js', 'useRobotImageTopics'],
  ['pages/HomePage.js', 'HomePage'],
  ['components/Home/RobotHero.jsx', 'RobotHero'],
  ['components/Home/RobotHero.jsx', 'pickSceneTopic'],
  ['components/Home/RobotHero.jsx', 'streamUrlFor'],
  ['components/Workshop/calibration/calibrationModel.js', 'calibrationView'],
  ['components/Workshop/calibration/calibrationModel.js', 'previewOf'],
  ['components/Workshop/calibration/CalibrationPanel.jsx', 'CalibrationPanel'],
  ['components/Workshop/calibration/HandheldView.jsx', 'HandheldView'],
  ['components/Workshop/calibration/TablePlanView.jsx', 'TablePlanView'],
  ['components/Workshop/calibration/usePreviewStream.js', 'usePreviewStream'],
];
const CHAIN_EXEMPT = {
  // the robot is asked for the list: the service name, itself a position this inventory reads
  'hooks/useRosServiceCaller.js': [/^'\/image\/get_available_list'$/],
  // the pinned fullTopic expression
  'hooks/useCameraLiveness.js': [/^'\/compressed'$/, /^`\$\{bareTopic\}\/compressed`$/],
  // stateKey, a dependency of one effect and nothing else (pinned below)
  'components/Workshop/calibration/CalibrationPanel.jsx': [/^`\$\{state\.state\}\/\$\{state\.code\}`$/],
};

// ── the provenance of the run-time positions ───────────────────────────────────────────────────────

function only(list, what) {
  if (list.length !== 1) throw new Error(`${what}: found ${list.length}`);
  return list[0];
}

function declarators(mod, name) {
  return mod.nodes.filter((n) => n.type === 'VariableDeclarator' && n.id.type === 'Identifier' && n.id.name === name);
}

function pinProvenance({ mods, text }) {
  const isFn = (n) => n && /^(FunctionDeclaration|FunctionExpression|ArrowFunctionExpression)$/.test(n.type);
  const wrapsFn = (n) => isFn(n) || (n && n.type === 'CallExpression' && isFn(n.arguments[0]));
  const fnOf = (m, name) => only(m.nodes.filter((n) => (n.type === 'FunctionDeclaration' && n.id && n.id.name === name)
    || (n.type === 'VariableDeclarator' && n.id.type === 'Identifier' && n.id.name === name && wrapsFn(n.init))),
  `${m.rel}: ${name}`);
  const elements = (name) => [...mods.values()].flatMap((m) => m.nodes
    .filter((n) => n.type === 'JSXOpeningElement' && n.name.name === name).map((el) => ({ m, el })));
  const attr = (m, el, name) => text(m, el.attributes.find((a) => a.name && a.name.name === name).value.expression);

  const mod = (rel) => mods.get(rel) || expect.unreachable(`no ${rel}`);
  const initOf = (rel, name) => text(mod(rel), only(declarators(mod(rel), name), `${rel}: one ${name}`).init);
  const calls = (m, name) => m.nodes.filter((n) => n.type === 'CallExpression' && n.callee.type === 'Identifier'
    && n.callee.name === name);

  // No function on a chain writes a ROS name of its own.
  CHAIN.forEach(([rel, name]) => {
    const m = mod(rel);
    const stray = rosNameLiterals(m, fnOf(m, name)).filter((t) => !(CHAIN_EXEMPT[rel] || []).some((re) => re.test(t)));
    expect([rel, name, stray]).toEqual([rel, name, []]);
  });
  const panel = mod('components/Workshop/calibration/CalibrationPanel.jsx');
  const stateKey = panel.sm.getDeclaredVariables(only(declarators(panel, 'stateKey'), 'one stateKey'))[0];
  expect(stateKey.references.filter((r) => !r.init).map((r) => text(panel, r.identifier.parent.parent.callee)))
    .toEqual(['useEffect']);

  // The camera list: the robot's answer to /image/get_available_list (the Python half pins the robot side).
  const asks = only(declarators(mod('hooks/useRosServiceCaller.js'), 'getImageTopicList'), 'one getImageTopicList');
  const asked = mod('hooks/useRosServiceCaller.js').nodes.filter((n) => n.type === 'CallExpression'
    && n.callee.name === 'callService' && n.range[0] > asks.range[0] && n.range[1] < asks.range[1]);
  expect(asked.map((c) => c.arguments[0].value)).toEqual(['/image/get_available_list']);

  // state.ros.imageTopicList holds only that answer (ImageGrid writes it) or []: the slice's one reducer takes
  // the payload, and no other module names the action or writes the field.
  const slice = mod('features/ros/rosSlice.js');
  const keyed = (n, name) => n.type === 'Property' && !n.computed && n.key.name === name;
  expect(slice.nodes.filter((n) => keyed(n, 'imageTopicList') || (keyed(n, 'setImageTopicList') && isFn(n.value)))
    .map((n) => text(slice, n)))
    .toEqual([tokens('imageTopicList: []'),
      tokens('setImageTopicList: (state, action) => { state.imageTopicList = action.payload; }')]);
  expect([...mods.values()].flatMap((m) => m.nodes.filter((n) => n.type === 'AssignmentExpression'
    && n.left.type === 'MemberExpression' && text(m, n.left.property) === 'imageTopicList')
    .map((n) => [m.rel, text(m, n)])))
    .toEqual([['features/ros/rosSlice.js', tokens('state.imageTopicList = action.payload')]]);
  const writers = [...mods.values()].filter((m) => m !== slice && m.source.includes('setImageTopicList'));
  expect(writers.map((m) => m.rel)).toEqual(['components/ImageGrid.js']);
  const grid = mod('components/ImageGrid.js');
  expect(new Set(calls(grid, 'setImageTopicList').map((c) => text(grid, c.arguments[0]))))
    .toEqual(new Set(['imageTopics', '[ ]']));
  expect(new Set(declarators(grid, 'imageTopics').map((d) => text(grid, d.init))))
    .toEqual(new Set([tokens('result.image_topic_list || []')]));
  expect(new Set(declarators(grid, 'result').map((d) => text(grid, d.init))))
    .toEqual(new Set([tokens('await getImageTopicList()')]));

  // useCameraLiveness: each entry of its `topics` plus /compressed; its one caller hands it that list.
  const live = mod('hooks/useCameraLiveness.js');
  const full = only(declarators(live, 'fullTopic'), 'one fullTopic').init;
  expect([full.type, text(live, full.test), text(live, full.consequent)])
    .toEqual(['ConditionalExpression', tokens("bareTopic.endsWith('/compressed')"), 'bareTopic']);
  expect([full.alternate.quasis.map((q) => q.value.cooked), full.alternate.expressions.map((e) => e.name)])
    .toEqual([['', '/compressed'], ['bareTopic']]);
  const each = only(live.nodes.filter((n) => n.type === 'ArrowFunctionExpression' && n.params.length === 1
    && n.params[0].name === 'bareTopic'), 'one bareTopic');
  expect(text(live, each.parent.callee)).toBe(tokens('topics.map'));
  const view = mod('components/CloudInference/CloudInferenceView.jsx');
  const liveCalls = [...mods.values()].flatMap((m) => calls(m, 'useCameraLiveness').map((c) => ({ m, c })));
  expect(liveCalls.map(({ m }) => m.rel)).toEqual(['components/CloudInference/CloudInferenceView.jsx']);
  const handed = liveCalls[0].c.arguments[0].properties.find((p) => p.key.name === 'topics');
  expect(text(view, handed.value)).toBe('imageTopicList');
  expect(initOf('components/CloudInference/CloudInferenceView.jsx', 'imageTopicList'))
    .toBe(tokens('useSelector((s) => s.ros.imageTopicList)'));

  // ImageGrid: a cell's topic is one the auto-assignment took from the answer or one picked from imageTopicList.
  expect(new Set(calls(grid, 'setAsignedImageTopicList').map((c) => text(grid, c.arguments[0])))).toEqual(new Set([
    'autoTopics', tokens('Array(layout.length).fill(null)'),
    tokens('asignedImageTopicList.map((t, i) => (i === selectedIdx ? topic : t))'),
    tokens('asignedImageTopicList.map((t, i) => (i === idx ? null : t))'),
  ]));
  expect(new Set(calls(grid, 'autoAssignTopics').map((c) => text(grid, c.arguments[0]))))
    .toEqual(new Set(['imageTopics']));
  const picked = only(grid.nodes.filter((n) => n.type === 'JSXAttribute' && n.name.name === 'topicList'), 'one topicList');
  expect(text(grid, picked.value.expression))
    .toBe('imageTopicList');
  expect(initOf('components/ImageGrid.js', 'imageTopicList'))
    .toBe(tokens('useSelector((state) => state.ros.imageTopicList)'));

  // CameraTiles: a tile's topic comes from the list fetchTopics answers; the Aufnahme page hands it getImageTopicList.
  const tiles = mod('components/Record/CameraTiles.jsx');
  expect(calls(tiles, 'setTopics').map((c) => text(tiles, c.arguments[0]))).toEqual(['list']);
  expect(initOf('components/Record/CameraTiles.jsx', 'tiles'))
    .toBe(tokens('useMemo(() => cameraTiles(topics, roles), [topics, roles])'));
  const record = mod('pages/RecordPage.js');
  expect(record.nodes.filter((n) => n.type === 'JSXAttribute' && n.name.name === 'fetchTopics')
    .map((a) => text(record, a.value.expression)))
    .toEqual(['getImageTopicList']);

  // RobotHero: the scene topic is picked from the list the Startseite asked for.
  expect(initOf('components/Home/RobotHero.jsx', 'sceneTopic'))
    .toBe(tokens('useMemo(() => pickSceneTopic(imageTopics), [imageTopics])'));
  const home = mod('pages/HomePage.js');
  const hero = only(home.nodes.filter((n) => n.type === 'JSXOpeningElement' && n.name.name === 'RobotHero'),
    'one RobotHero');
  expect(text(home, hero.attributes.find((a) => a.name.name === 'imageTopics').value.expression)).toBe('imageTopics');
  const list = only(home.nodes.filter((n) => n.type === 'VariableDeclarator' && n.id.type === 'ObjectPattern'
    && n.id.properties.some((p) => p.value.name === 'imageTopics')), 'one imageTopics');
  expect([text(home, list.id), text(home, list.init)]).toEqual([
    tokens('{ topics: imageTopics, searching: camerasSearching }'),
    tokens('useRobotImageTopics({ enabled: !cloudOnly })')]);
  const ask = mod('hooks/useRobotImageTopics.js');
  expect(text(ask, only(declarators(ask, 'askRef'), 'one askRef').init)).toBe(tokens('useRef(getImageTopicList)'));
  expect(calls(ask, 'setTopics').map((c) => text(ask, c.arguments[0]))).toEqual(['null', 'list', 'null']);

  // The calibration preview: the model keeps a preview only when its topic IS the constant.
  const model = mod('components/Workshop/calibration/calibrationModel.js');
  expect(tokens(model.source))
    .toContain(tokens('if (!isObject(raw) || raw.topic !== CALIBRATION_PREVIEW_TOPIC) return null;'));
  expect(tokens(model.source)).toContain(tokens('preview: previewOf(h.preview),'));
  ['HandheldView.jsx', 'TablePlanView.jsx'].forEach((file) => {
    const m = mod(`components/Workshop/calibration/${file}`);
    const preview = only(m.nodes.filter((n) => n.type === 'VariableDeclarator' && n.id.type === 'ObjectPattern'
      && n.id.properties.some((p) => p.key && p.key.name === 'preview')), `${file}: one preview`);
    expect(text(m, preview.init)).toBe('handheld');
  });

  // Each hop, pinned: the helpers, the list derivations, the props that carry a value.
  const robotHero = mod('components/Home/RobotHero.jsx');
  expect(text(robotHero, fnOf(robotHero, 'pickSceneTopic')))
    .toBe(tokens("function pickSceneTopic(topics) { const list = Array.isArray(topics) ? topics.filter((t) => "
      + "typeof t === 'string' && t) : []; return list.find((t) => t.includes('scene')) || list[0] || ''; }"));
  expect(text(tiles, fnOf(tiles, 'cameraTiles'))).toBe(tokens('function cameraTiles(topics, roles) { const list = '
    + "Array.isArray(topics) ? topics.filter((t) => typeof t === 'string' && t.trim()) : []; const byRole = new Map(); "
    + 'list.forEach((t) => { if (!byRole.has(topicRole(t))) byRole.set(topicRole(t), t); }); if (Array.isArray(roles) '
    + '&& roles.length) { return roles.map((role) => ({ role, topic: byRole.get(role) || null })); } return '
    + '[...byRole.entries()].map(([role, topic]) => ({ role, topic })); }'));
  expect(text(model, fnOf(model, 'previewOf')))
    .toBe(tokens('function previewOf(raw) { if (!isObject(raw) || raw.topic !== CALIBRATION_PREVIEW_TOPIC) return null; '
      + 'return { topic: raw.topic, width: finite(raw.width) ? raw.width : 960, '
      + 'height: finite(raw.height) ? raw.height : 540 }; }'));
  // autoAssignTopics fills autoTopics from imageTopics alone and hands it only to the cell list (and the log).
  const auto = fnOf(grid, 'autoAssignTopics');
  const autoTopics = grid.sm.getDeclaredVariables(only(declarators(grid, 'autoTopics'), 'one autoTopics'))[0];
  expect(text(grid, autoTopics.defs[0].node.init)).toBe(tokens('Array(layout.length).fill(null)'));
  expect(autoTopics.references.filter((r) => !r.init).map((r) => {
    const use = r.identifier.parent;
    if (use.type === 'MemberExpression') return text(grid, use.parent);
    return text(grid, use.callee);
  }).sort()).toEqual([tokens('autoTopics[assignmentOrder[i]] = imageTopics[i]'), tokens('console.log'),
    'setAsignedImageTopicList']);
  const filled = autoTopics.defs[0].node;
  expect(auto.range[0] < filled.range[0] && filled.range[1] < auto.range[1]).toBe(true);
  // A picked cell takes the topic the modal hands back, one of the topicList it was given.
  expect(text(grid, fnOf(grid, 'handleTopicSelect'))).toBe(tokens('handleTopicSelect = (topic) => { '
    + 'setAsignedImageTopicList(asignedImageTopicList.map((t, i) => (i === selectedIdx ? topic : t))); '
    + 'setModalOpen(false); setSelectedIdx(null); }'));
  expect(elements('ImageTopicSelectModal')
    .map(({ m, el }) => [m.rel, attr(m, el, 'topicList'), attr(m, el, 'onSelect')]))
    .toEqual([['components/ImageGrid.js', 'imageTopicList', 'handleTopicSelect']]);
  const modal = mod('components/ImageTopicSelectModal.js');
  expect(calls(modal, 'onSelect').map((c) => {
    const v = modal.sm.getDeclaredVariables(modal.refs.get(c.arguments[0]).resolved.defs[0].node)
      .find((x) => x.name === 'topic');
    return [text(modal, c.arguments[0]), text(modal, v.defs[0].node.parent.callee)];
  })).toEqual([['topic', tokens('topicList.map')]]);
  expect(elements('ImageGridCell').filter(({ m }) => m.rel === 'components/ImageGrid.js')
    .map(({ m, el }) => attr(m, el, 'topic')))
    .toEqual([tokens('asignedImageTopicList[idx]')]);
  // The two list derivations: the robot's answer, or nothing.
  const LISTS = [['hooks/useRobotImageTopics.js', 'askRef'], ['components/Record/CameraTiles.jsx', 'fetchRef']];
  LISTS.forEach(([rel, ref]) => {
    const m = mod(rel);
    const decl = only(declarators(m, 'list').filter((d) => d.init && d.init.type === 'Literal'),
      `${rel}: one let list`);
    const list = m.sm.getDeclaredVariables(decl)[0];
    expect(list.references.filter((r) => r.isWrite() && !r.init).map((r) => text(m, r.identifier.parent.right)).sort())
      .toEqual([tokens('Array.isArray(res.image_topic_list) ? res.image_topic_list : []'), 'null']);
    expect(declarators(m, 'res').map((d) => text(m, d.init))).toEqual([tokens(`await ${ref}.current()`)]);
  });
  // The tiles: each tile a cameraTiles entry, handed to its Tile.
  expect(elements('Tile').map(({ m, el }) => [m.rel, attr(m, el, 'tile')]))
    .toEqual([['components/Record/CameraTiles.jsx', 'tile']]);
  const tileArg = only(tiles.nodes.filter((n) => n.type === 'ArrowFunctionExpression' && n.params[0]
    && n.params[0].name === 'tile'), 'one tile =>');
  expect(text(tiles, tileArg.parent.callee)).toBe(tokens('tiles.map'));
  // The preview: the panel hands the model's view on, the view hands its table plan view the same object.
  const PANEL = 'components/Workshop/calibration/CalibrationPanel.jsx';
  expect(initOf(PANEL, 'view')).toBe(tokens('useMemo(() => calibrationView(state), [state])'));
  expect(initOf(PANEL, 'state')).toBe(tokens('useSelector((s) => s.workshop.calibration)'));
  expect(elements('HandheldView').map(({ m, el }) => [m.rel, attr(m, el, 'handheld')]))
    .toEqual([['components/Workshop/calibration/CalibrationPanel.jsx', tokens('view.handheld')]]);
  expect(elements('TablePlanView').map(({ m, el }) => [m.rel, attr(m, el, 'handheld')]))
    .toEqual([['components/Workshop/calibration/HandheldView.jsx', 'handheld']]);
}

// ── the tests ──────────────────────────────────────────────────────────────────────────────────────

const REAL = analyse(new Map(sourceFiles(SRC)), { runtimeSites: RUNTIME_SITES, cameraTopics: MANIFEST.camera_topics });

describe('the wire inventory, React half', () => {
  test('React uses exactly the names and the types the manifest lists', () => {
    expect(REAL.typed).toEqual(MANIFEST.used);
  });

  test('every call of the topic factory is read for its options', () => {
    expect(REAL.factoryCalls).toBeGreaterThan(10);
  });

  test('every run-time position is met exactly once', () => {
    expect([...REAL.met].sort()).toEqual(RUNTIME_SITES.map((s) => `${s.rel} ${s.expr}`).sort());
  });

  test('the run-time positions carry what their provenance says', () => {
    pinProvenance(REAL);
  });
});

const run = (files, options = {}) => analyse(new Map(Object.entries(files)), options).used;
const ROS = "import ROSLIB from 'roslib';\n";
const STRING = "messageType: 'std_msgs/msg/String'";
const CALLER = `${ROS}export function useCaller() {
  const callService = useCallback(async (serviceName, serviceType) => new ROSLIB.Service({
    ros, name: serviceName, serviceType }), []);
  const ping = useCallback(() => callService('/a/ping', 'std_srvs/srv/Trigger'), [callService]);
  return { callService, ping };
}
`;
const TWIN = `${ROS}export default function Twin({ jointTopic = '/joint_states' }) {
  return new ROSLIB.Topic({ ros, name: jointTopic, messageType: 'sensor_msgs/msg/JointState' });
}
`;
const LIVE = `${ROS}export default function useLive({ topic = '/joint_states' } = {}) {
  return new ROSLIB.Topic({ ros, name: topic, messageType: 'sensor_msgs/msg/JointState' });
}
`;

describe('the reader follows every form it accepts', () => {
  test('literals, templates, constants, tables, imports, parameters, components and hook results', () => {
    const used = run({
      'contract.js': "export const STATE = '/s/state';\n"
        + "export const CAMS = Object.freeze({ scene: '/scene/c', gripper: '/gripper/c' });\n",
      'names.js': "export const OTHER = '/s/other';\n",
      'caller.js': CALLER,
      'Twin.jsx': TWIN,
      'useLive.js': LIVE,
      'Page.jsx': `${ROS}import React from 'react';
import { STATE, CAMS } from './contract';
import * as N from './names';
import { useCaller } from './caller';
import Twin from './Twin';
import useLive from './useLive';
const SIM = '/sim/joint_states';
const LazyTwin = React.lazy(() => import('./Twin'));
function listen(name) { return new ROSLIB.Topic({ ros, name, messageType: 'std_msgs/String' }); }
export default function Page({ camera, ok }) {
  const { callService } = useCaller();
  callService(ok ? '/a/b' : \`\${SIM}/x\`, 'std_srvs/Trigger');
  listen(STATE);
  listen(N.OTHER);
  listen(CAMS[camera]);
  useLive({ topic: '/l/1' });
  useLive();
  return <div><Twin jointTopic={SIM} /><LazyTwin jointTopic="/z/lazy" /><Twin /></div>;
}
`,
    });
    expect([...used].sort()).toEqual(['/a/b', '/a/ping', '/gripper/c', '/joint_states', '/l/1', '/s/other', '/s/state',
      '/scene/c', '/sim/joint_states', '/sim/joint_states/x', '/z/lazy']);
  });

  test('a stream topic is used as <topic>/compressed, whatever reaches the builder', () => {
    const used = run({
      'utils/mjpegStream.js': "export function videoStreamUrl(topic, { base = '/video' } = {}) {\n"
        + "  return base + '/stream?type=ros_compressed&topic=' + topic;\n}\n",
      'Feed.jsx': "import { videoStreamUrl } from './utils/mjpegStream';\n"
        + "export const url = () => videoStreamUrl('/scene/image_raw/compressed');\n"
        + "export const none = () => videoStreamUrl('');\n",
    });
    expect([...used]).toEqual(['/scene/image_raw/compressed']);
  });

  test('a whole-object default of a pattern parameter is read', () => {
    const live = LIVE.replace("= {}) {", "= { topic: '/w/default' }) {");
    const use = "import useLive from './useLive';\nexport const Z = () => useLive();\n";
    expect([...run({ 'useLive.js': live, 'Z.js': use })].sort()).toEqual(['/joint_states', '/w/default']);
  });

  test('a lazy import is followed under whatever name it is bound to', () => {
    const use = "import React from 'react';\nconst LazyTwin = React.lazy(() => import('./Twin'));\n"
      + 'export const Z = () => <LazyTwin jointTopic="/not/x" />;\n';
    expect([...run({ 'Twin.jsx': TWIN, 'Z.jsx': use })]).toContain('/not/x');
  });
});

describe('the reader refuses what it cannot follow', () => {
  const refused = (files, match) => expect(() => run(files)).toThrow(match);
  const topicOf = (name) => `export const z = (ros) => new ROSLIB.Topic({ ros, name: ${name}, ${STRING} });\n`;

  test.each([
    ['callService destructured under another name', `${ROS}import { useCaller } from './caller';
export function Z() { const { callService, callService: cs } = useCaller(); cs('/not/x'); return callService; }
`, /renamed destructuring/],
    ['callService aliased', `${ROS}import { useCaller } from './caller';
export function Z() { const { callService } = useCaller(); const cs = callService; cs('/not/x'); }
`, /handed on as a value/],
    ['a hook result used whole', `${ROS}import { useCaller } from './caller';
export function Z() { const api = useCaller(); api.callService('/not/x'); }
`, /used other than destructured/],
  ])('%s', (_, use, match) => refused({ 'caller.js': CALLER, 'Z.js': use }, match));

  test.each([
    ['a dynamic import that is not lazy',
      "export const Z = () => import('./Twin').then((m) => m.default({ jointTopic: '/not/x' }));\n", /at run time/],
    ['a namespace import',
      "import * as T from './Twin';\nexport const Z = () => <T.default jointTopic=\"/not/x\" />;\n", /namespace import/],
    ['a re-export under another name', "export { default as Twin } from './Twin';\n", /re-exports/],
    ['spread props',
      "import Twin from './Twin';\nconst P = { jointTopic: '/not/x' };\nexport const Z = () => <Twin {...P} />;\n",
      /spread props/],
  ])('%s', (_, use, match) => refused({ 'Twin.jsx': TWIN, 'Z.jsx': use }, match));

  const hook = (body) => `import useLive from './useLive';\n${body}\n`;
  test.each([
    ['a hook aliased', hook("export function Z() { const u = useLive; u({ topic: '/not/x' }); }"), /handed on/],
    ['a hook called through .call', hook("export function Z() { useLive.call(null, { topic: '/not/x' }); }"),
      /handed on/],
    ['a hook called through .apply', hook("export function Z() { useLive.apply(null, [{ topic: '/not/x' }]); }"),
      /handed on/],
    ['a hook bound', hook("export function Z() { useLive.bind(null)({ topic: '/not/x' }); }"), /handed on/],
    ['options in a variable', hook("const O = { topic: '/not/x' };\nexport function Z() { useLive(O); }"),
      /object literal/],
    ['spread options', hook("const O = { topic: '/not/x' };\nexport function Z() { useLive({ ...O }); }"),
      /spread among/],
  ])('%s', (_, use, match) => refused({ 'useLive.js': LIVE, 'Z.js': use }, match));

  test.each([
    ['a reassigned let',
      `${ROS}export const z = (ros) => { let t = '/a'; t = '/b'; return new ROSLIB.Topic({ ros, name: t, ${STRING} }); };\n`,
      /written again/],
    ['a let built up',
      `${ROS}export const z = (ros) => { let t = '/a'; t += 'x'; return new ROSLIB.Topic({ ros, name: t, ${STRING} }); };\n`,
      /written again/],
    ['a table member written', `${ROS}const T = { a: '/a' };\nT.a = '/not/x';\n${topicOf('T.a')}`,
      /members are written/],
    ['a computed table member written', `${ROS}const T = { a: '/a' };\nT['a'] = '/not/x';\n${topicOf('T.a')}`,
      /members are written/],
    ['a table assigned into', `${ROS}const T = { a: '/a' };\nObject.assign(T, { a: '/not/x' });\n${topicOf('T.a')}`,
      /handed on/],
    ['a spread in the options',
      `${ROS}const O = { name: '/not/x' };\nexport const z = (ros) => new ROSLIB.Topic({ ros, name: '/a', ...O });\n`,
      /spread inside/],
    ['ROSLIB destructured',
      `${ROS}const { Topic } = ROSLIB;\nexport const z = (ros) => new Topic({ ros, name: '/a' });\n`, /new ROSLIB.X/],
    ['ROSLIB.Topic.call', `${ROS}export const z = (ros) => ROSLIB.Topic.call(null, { ros, name: '/a' });\n`,
      /new ROSLIB.X/],
    ['a named roslib import',
      "import { Topic } from 'roslib';\nexport const z = (ros) => new Topic({ ros, name: '/a' });\n",
      /other than as its default/],
    ['a name from a package', `${ROS}import { NAME } from 'somewhere';\n${topicOf('NAME')}`, /package/],
    ['a name computed at run time', `${ROS}${topicOf("['', 'a'].join('/')")}`, /neither a literal/],
    ['a computed key in the options',
      `${ROS}export const z = (ros) => new ROSLIB.Topic({ ros, name: '/a', ['na' + 'me']: '/b' });\n`, /computed key/],
    ['a template key in the options',
      `${ROS}export const z = (ros) => new ROSLIB.Topic({ ros, name: '/a', [\`name\`]: '/b' });\n`, /computed key/],
    ['a table member written by destructuring', `${ROS}const T = { a: '/a' };\n[T.a] = ['/not/x'];\n${topicOf('T.a')}`,
      /members are written/],
    ['a table member written by for-of', `${ROS}const T = { a: '/a' };\nfor (T.a of ['/not/x']);\n${topicOf('T.a')}`,
      /members are written/],
    ['a table member written by an object pattern',
      `${ROS}const T = { a: '/a' };\n({ a: T.a } = { a: '/not/x' });\n${topicOf('T.a')}`, /members are written/],
    ['a raw operation on a connection',
      "export const z = (ros) => ros.callOnConnection({ op: 'call_service', service: '/x' });\n", /roslib operation/],
    ['a rosapi helper', "export const z = (ros) => ros.getServiceType('/x', () => {});\n", /roslib operation/],
    ['a factory on a connection', "export const z = (ros) => ros.Topic({ name: '/x' });\n", /roslib operation/],
    ['an operation by a template key', 'export const z = (ros) => ros[`getTopics`](() => {});\n', /roslib operation/],
    ['a constructor read back', `${ROS}export const z = (ros) => { const t = new ROSLIB.Topic({ ros, name: '/a' });
  return new t.constructor({ ros, name: '/x' }); };\n`, /roslib operation/],
    ['a parameter of an unnamed function',
      `${ROS}export const z = (ros, list) => list.forEach((t) => new ROSLIB.Topic({ ros, name: t, ${STRING} }));\n`,
      /nothing names/],
  ])('%s', (_, text, match) => refused({ 'Z.js': text }, match));

  test('a home-made lazy is a run-time import', () => {
    const use = "const lazy = (load) => () => load();\nconst Twin = lazy(() => import('./Twin'));\n"
      + 'export const Z = () => <Twin jointTopic="/not/x" />;\n';
    refused({ 'Twin.jsx': TWIN, 'Z.jsx': use }, /at run time/);
  });

  test('a whole-object default that is not an object literal', () => {
    const live = LIVE.replace("= {}) {", '= OPTS) {');
    refused({ 'useLive.js': `const OPTS = { topic: '/x' };\n${live}` }, /whole-object default/);
  });

  test('an export let that is reassigned', () => {
    refused({
      'contract.js': "export let TOPIC = '/a';\nTOPIC = '/not/x';\n",
      'Z.js': `${ROS}import { TOPIC } from './contract';\n${topicOf('TOPIC')}`,
    }, /written again/);
  });

  test('an imported table whose member the importer writes', () => {
    refused({
      'contract.js': "export const T = { a: '/a' };\n",
      'Y.js': "import { T } from './contract';\nT.a = '/not/x';\n",
      'Z.js': `${ROS}import { T } from './contract';\n${topicOf('T.a')}`,
    }, /members are written/);
  });

  test('a ROS name may not be written in a function on a run-time chain', () => {
    const { mods } = analyse(new Map([['C.js', `export function pick(list) { return list[0] || ''; }
export function bad(list) { return list[0] || '/not/x'; }
export function tpl(list, a) { return \`\${a}/x\`; }
export function ok(list, a) { return \`\${a}-x\`; }
`]]));
    const fn = (name) => mods.get('C.js').nodes.find((n) => n.type === 'FunctionDeclaration' && n.id.name === name);
    expect(rosNameLiterals(mods.get('C.js'), fn('pick'))).toEqual([]);
    expect(rosNameLiterals(mods.get('C.js'), fn('bad'))).toEqual(["'/not/x'"]);
    expect(rosNameLiterals(mods.get('C.js'), fn('tpl'))).toEqual([expect.stringMatching(/^`\$\{a\}\/x`$/)]);
    expect(rosNameLiterals(mods.get('C.js'), fn('ok'))).toEqual([]);
  });

  test('a run-time position not named, or met twice', () => {
    const live = `${ROS}export function useLive({ topics }) {
  topics.forEach((bareTopic) => {
    const fullTopic = \`\${bareTopic}/compressed\`;
    new ROSLIB.Topic({ ros, name: fullTopic, messageType: 'sensor_msgs/msg/CompressedImage' });
  });
}
`;
    const sites = [{ rel: 'Live.js', expr: 'fullTopic', carries: 'cameras' }];
    expect(() => run({ 'Live.js': live })).toThrow(/nothing names/);
    const options = { runtimeSites: sites, cameraTopics: ['/c/image_raw/compressed'] };
    const { used, met } = analyse(new Map([['Live.js', live]]), options);
    expect([...used]).toEqual(['/c/image_raw/compressed']);
    expect(met).toEqual(['Live.js fullTopic']);
    const twice = `${live}export const z = (ros, fullTopic) => new ROSLIB.Topic({ ros, name: fullTopic, ${STRING} });\n`;
    expect(analyse(new Map([['Live.js', twice]]), options).met).toHaveLength(2);
  });
});

const typedOf = (files) => analyse(new Map(Object.entries(files))).typed;
const FACTORY_SRC = `${ROS}export function subscribeRosTopic(url, name, messageType, options) {
  const { throttle_rate: throttleRate, queue_length: queueLength } = options || {};
  return new ROSLIB.Topic({ ros, name, messageType, throttle_rate: throttleRate, queue_length: queueLength });
}
export default function useTopicHook(name, messageType, { enabled = true, url = '', ...options } = {}) {
  return enabled && subscribeRosTopic(url, name, messageType, JSON.parse(JSON.stringify(options)));
}
`;
const withFactory = (use) => ({ 'hooks/useRosTopic.js': FACTORY_SRC, 'hooks/use.js': use });

describe('the reader pairs every name with its type', () => {
  test("a caller's name is paired with that caller's type, never with another caller's", () => {
    const use = "import useRosTopic, { subscribeRosTopic } from './useRosTopic';\n"
      + "export const a = () => useRosTopic('/a', 'std_msgs/msg/String', { throttle_rate: 1 });\n"
      + "export const b = () => useRosTopic('/b', 'sensor_msgs/msg/JointState', { enabled: true, url: 'u' });\n"
      + "export const c = () => subscribeRosTopic('u', '/c', 'std_msgs/msg/Empty', { queue_length: 1 });\n";
    expect(typedOf(withFactory(use))).toEqual({ '/a': 'std_msgs/msg/String', '/b': 'sensor_msgs/msg/JointState',
      '/c': 'std_msgs/msg/Empty' });
  });

  test('a pair passed through the parameters of several functions stays a pair', () => {
    const use = `${ROS}function make(n, t) { return new ROSLIB.Service({ ros, name: n, serviceType: t }); }
function call(service, type) { return make(service, type); }
export const x = () => [call('/x', 'std_srvs/srv/Trigger'), call('/y', 'std_srvs/srv/SetBool'), make('/z', 'std_srvs/Empty')];
`;
    expect(typedOf({ 'Z.js': use })).toEqual({ '/x': 'std_srvs/srv/Trigger', '/y': 'std_srvs/srv/SetBool',
      '/z': 'std_srvs/srv/Empty' });
  });

  test('a type is read through a constant, a table, an import and a default', () => {
    const contract = "export const TYPE = 'std_msgs/msg/String';\nexport const T = { joints: 'sensor_msgs/JointState' };\n";
    const use = `${ROS}import { TYPE, T } from './contract';
const LOCAL = TYPE;
function listen(name, messageType = 'std_msgs/msg/Empty') { return new ROSLIB.Topic({ ros, name, messageType }); }
export const z = () => [listen('/a', LOCAL), listen('/b', T.joints), listen('/c')];
`;
    expect(typedOf({ 'contract.js': contract, 'Z.js': use })).toEqual({ '/a': 'std_msgs/msg/String',
      '/b': 'sensor_msgs/msg/JointState', '/c': 'std_msgs/msg/Empty' });
  });

  test("pkg/Name takes the endpoint's kind, as rosbridge's ros_loader reads it", () => {
    const use = `${ROS}export const z = () => [new ROSLIB.Topic({ ros, name: '/t', messageType: 'std_msgs/Bool' }),
  new ROSLIB.Service({ ros, name: '/s', serviceType: 'std_srvs/Trigger' })];
`;
    expect(typedOf({ 'Z.js': use })).toEqual({ '/s': 'std_srvs/srv/Trigger', '/t': 'std_msgs/msg/Bool' });
  });

  test('a stream topic is a sensor_msgs/msg/CompressedImage, the type the ros_compressed streamer takes', () => {
    const typed = typedOf({
      'utils/mjpegStream.js': 'export function videoStreamUrl(topic) {\n'
        + "  return '/video/stream?type=ros_compressed&topic=' + topic;\n}\n",
      'Feed.jsx': "import { videoStreamUrl } from './utils/mjpegStream';\n"
        + "export const url = () => videoStreamUrl('/scene/image_raw');\n",
    });
    expect(typed).toEqual({ '/scene/image_raw/compressed': 'sensor_msgs/msg/CompressedImage' });
    expect(() => typedOf({ 'utils/mjpegStream.js': 'export function videoStreamUrl(topic) {\n'
      + "  return '/video/stream?type=mjpeg&topic=' + topic;\n}\n" })).toThrow(/ros_compressed/);
  });

  test('two types for one name are both shown, so the manifest cannot match', () => {
    const use = `${ROS}export const z = () => [new ROSLIB.Topic({ ros, name: '/t', messageType: 'std_msgs/msg/Bool' }),
  new ROSLIB.Topic({ ros, name: '/t', messageType: 'std_msgs/msg/String' })];
`;
    expect(typedOf({ 'Z.js': use })).toEqual({ '/t': 'std_msgs/msg/Bool | std_msgs/msg/String' });
  });
});

describe('the reader refuses a type it cannot read', () => {
  const topic = (options) => `${ROS}export const z = (ros) => new ROSLIB.Topic({ ros, name: '/t', ${options} });\n`;
  const service = (options) => `${ROS}export const z = (ros) => new ROSLIB.Service({ ros, name: '/s', ${options} });\n`;
  test.each([
    ['a Topic without a type', `${ROS}export const z = (ros) => new ROSLIB.Topic({ ros, name: '/t' });\n`,
      /without exactly one messageType/],
    ['a Service without a type', `${ROS}export const z = (ros) => new ROSLIB.Service({ ros, name: '/s' });\n`,
      /without exactly one serviceType/],
    ['a Topic given a service type', topic("messageType: 'std_srvs/srv/Trigger'"), /not a msg type/],
    ['a Service given a message type', service("serviceType: 'std_msgs/msg/String'"), /not a srv type/],
    ['a type with an empty part', topic("messageType: 'std_msgs//String'"), /not a msg type/],
    ['a type of four parts', topic("messageType: 'std_msgs/msg/sub/String'"), /not a msg type/],
    ['a type without its package', topic("messageType: 'String'"), /not a msg type/],
    ['a type computed at run time', topic("messageType: ['std_msgs', 'String'].join('/')"), /neither a literal/],
    ['a type from a package', `import { T } from 'somewhere';\n${topic('messageType: T')}`, /package/],
    ['a Topic option not allowed', topic("messageType: 'std_msgs/msg/Bool', latch: true"), /option this inventory/],
    ['a Service option not allowed', service("serviceType: 'std_srvs/srv/Trigger', timeout: 5"), /option this inventory/],
    ['a name reaching rosbridge without a type',
      `${ROS}function listen(name, messageType) { return new ROSLIB.Topic({ ros, name, messageType }); }
export const z = () => [listen('/a', 'std_msgs/msg/Bool'), listen('/b')];
`, /without a type/],
  ])('%s', (_, source, why) => {
    expect(() => run({ 'Z.js': source })).toThrow(why);
  });

  test.each([
    ['an option the factory does not forward', "useRosTopic('/a', 'std_msgs/msg/Bool', { compression: 'png' });",
      /does not forward: compression/],
    ['an option the hook takes, at the primitive', "subscribeRosTopic('u', '/a', 'std_msgs/msg/Bool', { url: 'u' });",
      /does not forward: url/],
    ['spread options', "const O = {};\nuseRosTopic('/a', 'std_msgs/msg/Bool', { ...O });", /spread or computed key/],
    ['a computed option key', "useRosTopic('/a', 'std_msgs/msg/Bool', { ['throttle_rate']: 1 });",
      /spread or computed key/],
    ['options from a call', "subscribeRosTopic('u', '/a', 'std_msgs/msg/Bool', opts());", /not an object literal/],
    ['options bound by let', "let O = {};\nuseRosTopic('/a', 'std_msgs/msg/Bool', O);", /bound once by const/],
    ['const options written after', "const O = {};\nO.compression = 'png';\nuseRosTopic('/a', 'std_msgs/msg/Bool', O);",
      /written or handed on/],
    ['const options handed on', "const O = {};\nfill(O);\nuseRosTopic('/a', 'std_msgs/msg/Bool', O);",
      /written or handed on/],
  ])('the topic factory refuses %s', (_, call, why) => {
    const use = "import useRosTopic, { subscribeRosTopic } from './useRosTopic';\n"
      + `export const ok = () => useRosTopic('/ok', 'std_msgs/msg/Bool');\nexport const z = () => {\n${call}\n};\n`;
    expect(() => run(withFactory(use))).toThrow(why);
  });

  test('options bound once by const are read, also when two calls share them', () => {
    const use = "import watch from './useRosTopic';\nconst O = { enabled: true, queue_length: 1 };\n"
      + "export const z = () => [watch('/a', 'std_msgs/msg/Bool', O), watch('/b', 'std_msgs/msg/Empty', O)];\n";
    expect(analyse(new Map(Object.entries(withFactory(use))))).toMatchObject({
      typed: { '/a': 'std_msgs/msg/Bool', '/b': 'std_msgs/msg/Empty' }, factoryCalls: 2 });
  });
});

describe('nothing reaches rosbridge unread', () => {
  test.each(['mjs', 'cjs', 'ts', 'tsx', 'mts', 'cts'])('a .%s file under src fails the reader, never goes unread', (ext) => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'wire-inventory-'));
    try {
      fs.mkdirSync(path.join(dir, 'utils'));
      fs.writeFileSync(path.join(dir, 'utils', 'ok.js'), 'export const a = 1;\n');
      expect(sourceFiles(dir).map(([rel]) => rel)).toEqual(['utils/ok.js']);
      fs.writeFileSync(path.join(dir, 'utils', `probe.${ext}`), 'export const b = 2;\n');
      expect(() => sourceFiles(dir)).toThrow(`utils/probe.${ext}`);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  test.each([
    ['a socket of the connection', "export const z = (ros) => ros.socket.send('{}');\n", /roslib operation/],
    ['a socket by a string key', "export const z = (ros) => ros['socket'].send('{}');\n", /roslib operation/],
    ['a WebSocket made', "export const z = (url) => new WebSocket(url);\n", /WebSocket/],
    ['a WebSocket reached through the window', "export const z = (url) => new window.WebSocket(url);\n", /WebSocket/],
    ['a WebSocket handed on', 'export const W = WebSocket;\n', /WebSocket/],
    ['a WebSocket by a template key', 'export const z = (url) => new window[`WebSocket`](url);\n', /WebSocket/],
    ['a module imported from outside src', "import { probe } from '../shared/probe';\nexport const z = probe;\n",
      /outside src/],
    ['a module imported from outside src at run time', "export const z = () => import('../shared/probe');\n",
      /outside src/],
    ['a module re-exported from outside src', "export * from '../shared/probe';\n", /outside src/],
    ['a rosbridge op written out', "export const m = { op: 'subscribe', topic: '/heartbeat', type: 'x/msg/Y' };\n",
      /rosbridge op/],
    ['a rosbridge op by a template', 'export const m = { op: `call_service`, service: \'/x\' };\n', /rosbridge op/],
    ['a rosbridge op by a computed key', "export const m = { ['op']: 'publish', topic: '/x' };\n", /rosbridge op/],
  ])('%s is refused', (_, source, why) => {
    expect(() => run({ 'Z.js': source })).toThrow(why);
  });

  test('the connection manager may hold a socket; an op of another protocol is no rosbridge op', () => {
    expect(() => run({ 'utils/rosConnectionManager.js': "export const z = (url) => new WebSocket(url);\n"
      + "export const m = { op: 'subscribe' };\n" })).not.toThrow();
    expect(() => run({ 'Z.js': "export const m = { op: 'delete', dataset: 'd' };\n" })).not.toThrow();
    expect(() => run({ 'Z.js': "import pkg from '../package.json';\nexport const v = pkg.version;\n" })).not.toThrow();
  });
});
