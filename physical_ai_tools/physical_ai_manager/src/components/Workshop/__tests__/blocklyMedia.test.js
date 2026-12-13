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

const keyName = (prop) => prop.key && (prop.key.name ?? prop.key.value);
const BLOCKLY_MODULE = /^blockly(\/|$)/;
const FUNCTIONS = new Set(['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression']);

// The names a declaration pattern binds.
function patternNames(pattern) {
  if (!pattern) return [];
  switch (pattern.type) {
    case 'Identifier': return [pattern.name];
    case 'ObjectPattern':
      return pattern.properties.flatMap((p) => patternNames(p.type === 'RestElement' ? p.argument : p.value));
    case 'ArrayPattern': return pattern.elements.flatMap(patternNames);
    case 'AssignmentPattern': return patternNames(pattern.left);
    case 'RestElement': return patternNames(pattern.argument);
    default: return [];
  }
}

// Every call of Blockly's inject in `source`, with its line and whether its
// options start with BLOCKLY_TEST_INJECT_OPTIONS and override neither media nor
// sounds. A call through a member (`Blockly.inject(…)`) counts whatever the
// object; a call of a bare name counts when the name is resolved, scope by
// scope, to Blockly's inject: imported from a blockly module, destructured out
// of a blockly import, or assigned (or bound) from its `.inject`. A local
// function or parameter of the same name is not Blockly's.
function injectCalls(source) {
  const ast = espree.parse(source, {
    ecmaVersion: 'latest', sourceType: 'module', ecmaFeatures: { jsx: true }, loc: true,
  });
  const parents = new Map();
  const nodes = [];
  const index = (node, parent) => {
    if (!node || typeof node !== 'object') return;
    if (Array.isArray(node)) { node.forEach((n) => index(n, parent)); return; }
    if (typeof node.type !== 'string') return;
    parents.set(node, parent);
    nodes.push(node);
    for (const [k, v] of Object.entries(node)) if (k !== 'loc' && v && typeof v === 'object') index(v, node);
  };
  index(ast, null);

  const bindingIn = (scope, name) => {
    if (FUNCTIONS.has(scope.type) && scope.params.some((p) => patternNames(p).includes(name))) {
      return { kind: 'parameter' };
    }
    if (!Array.isArray(scope.body)) return null;
    for (const raw of scope.body) {
      const st = raw.type.startsWith('Export') && raw.declaration ? raw.declaration : raw;
      if (st.type === 'ImportDeclaration') {
        const spec = st.specifiers.find((sp) => sp.local.name === name);
        if (spec) return { kind: 'import', spec, from: st.source.value };
      } else if (st.type === 'FunctionDeclaration' || st.type === 'ClassDeclaration') {
        if (st.id?.name === name) return { kind: 'local' };
      } else if (st.type === 'VariableDeclaration') {
        const declarator = st.declarations.find((d) => patternNames(d.id).includes(name));
        if (declarator) return { kind: 'variable', declarator };
      }
    }
    return null;
  };
  const resolve = (name, from) => {
    for (let scope = parents.get(from); scope; scope = parents.get(scope)) {
      const binding = bindingIn(scope, name);
      if (binding) return binding;
    }
    return null;
  };
  const isBlocklyObject = (expr, at) => {
    const binding = expr?.type === 'Identifier' ? resolve(expr.name, at) : null;
    return binding?.kind === 'import' && BLOCKLY_MODULE.test(binding.from)
      && binding.spec.type !== 'ImportSpecifier';
  };
  const isInjectOf = (expr, at) => {
    if (expr?.type === 'MemberExpression') return expr.property.name === 'inject' && isBlocklyObject(expr.object, at);
    return expr?.type === 'CallExpression' && expr.callee.type === 'MemberExpression'
      && expr.callee.property.name === 'bind' && isInjectOf(expr.callee.object, at);
  };
  const isBlocklyInject = (name, at) => {
    const binding = resolve(name, at);
    if (binding?.kind === 'import') {
      return BLOCKLY_MODULE.test(binding.from) && binding.spec.type === 'ImportSpecifier'
        && binding.spec.imported.name === 'inject';
    }
    if (binding?.kind !== 'variable') return false;
    const { declarator } = binding;
    if (declarator.id.type === 'ObjectPattern') {
      const prop = declarator.id.properties.find((p) => p.type === 'Property' && patternNames(p.value).includes(name));
      return keyName(prop ?? {}) === 'inject' && isBlocklyObject(declarator.init, declarator);
    }
    if (declarator.init) return isInjectOf(declarator.init, declarator);
    return nodes.some((n) => n.type === 'AssignmentExpression' && n.left.type === 'Identifier'
      && n.left.name === name && resolve(name, n)?.declarator === declarator && isInjectOf(n.right, n));
  };

  const calls = [];
  for (const node of nodes) {
    if (node.type !== 'CallExpression') continue;
    const { callee } = node;
    const isInject = callee.type === 'MemberExpression'
      ? callee.property.name === 'inject'
      : callee.type === 'Identifier' && isBlocklyInject(callee.name, node);
    if (!isInject) continue;
    const [first, ...rest] = node.arguments[1]?.type === 'ObjectExpression' ? node.arguments[1].properties : [];
    const ok = first?.type === 'SpreadElement'
      && first.argument.type === 'Identifier' && first.argument.name === 'BLOCKLY_TEST_INJECT_OPTIONS'
      && rest.every((prop) => prop.type === 'Property' && !['media', 'sounds'].includes(keyName(prop)));
    calls.push({ line: node.loc.start.line, ok });
  }
  return calls;
}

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

    const injects = [];
    const bad = [];
    for (const file of testFiles) {
      const source = fs.readFileSync(file, 'utf8');
      if (!source.includes('inject')) continue;
      for (const { line, ok } of injectCalls(source)) {
        const where = `${path.relative(APP, file)}:${line}`;
        injects.push(where);
        if (!ok) bad.push(where);
      }
    }
    expect(injects.length).toBeGreaterThanOrEqual(10);
    expect(bad).toEqual([]);
  });

  // The fence follows Blockly's inject however a test takes it out of Blockly,
  // and it tells a local helper of the same name apart (destinationRefKind's
  // `inject()`): a mutation of every shape, judged by injectCalls.
  it('the fence finds an inject taken out of Blockly and only that', () => {
    const NS = "import * as Blockly from 'blockly/core';\n";
    const OK = '{ ...BLOCKLY_TEST_INJECT_OPTIONS }';
    const judged = (source) => injectCalls(source).map(({ ok }) => ok);
    // Taken out of Blockly and called without its options: found, refused.
    for (const source of [
      `${NS}const { inject } = Blockly;\ninject(host, {});`,
      `${NS}const { inject: put } = Blockly;\nput(host, {});`,
      `${NS}const put = Blockly.inject;\nput(host, {});`,
      `${NS}let put;\nput = Blockly.inject;\nput(host, {});`,
      `${NS}const put = Blockly.inject.bind(Blockly);\nput(host, {});`,
      "import Blockly from 'blockly';\nconst { inject } = Blockly;\ninject(host, {});",
      "import { inject } from 'blockly/core';\ninject(host, {});",
      "import { inject as put } from 'blockly';\nput(host, {});",
    ]) {
      expect({ source, found: judged(source) }).toEqual({ source, found: [false] });
    }
    // The same with the shared options: found, accepted.
    expect(judged(`${NS}const { inject } = Blockly;\ninject(host, ${OK});`)).toEqual([true]);
    expect(judged(`import { inject } from 'blockly/core';\ninject(host, ${OK});`)).toEqual([true]);
    // A local helper named inject is not Blockly's; the inject inside it is.
    expect(judged(`${NS}function inject() { return Blockly.inject(host, ${OK}); }\ninject();\ninject([]);`))
      .toEqual([true]);
    // A name that only looks like it: another module's inject, a shadowing parameter.
    expect(judged("import { inject } from 'other-package';\ninject(host, {});")).toEqual([]);
    expect(judged("import { inject } from 'blockly/core';\nfunction f(inject) { inject(host, {}); }")).toEqual([]);
  });
});
