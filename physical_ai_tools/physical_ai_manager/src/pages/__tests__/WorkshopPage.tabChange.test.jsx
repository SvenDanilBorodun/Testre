/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// StudentApp takes the page down when the student opens another tab. A saved program with unsaved work came back as the cloud
// had it, marked „Gespeichert", and the work was gone. Now what was left is there again, still not saved, and nobody is asked.
// The page, the toolbar, the canvas, the store and the autosave are the real ones, and the page really goes down. And after a
// reload or a closed window, when only the draft on the disk is left, it is the same program again, not a copy without a row.

import React from 'react';
import { flushSync } from 'react-dom';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import * as Blockly from 'blockly/core';
import {
  act, cleanup, fireEvent, render, screen, waitFor, within,
} from '@testing-library/react';
import WorkshopPage from '../WorkshopPage';
import workshopReducer, {
  openWorkflow, selectHasUnsavedWork, setCalibrationState, setSelectedWorkflowId,
} from '../../features/workshop/workshopSlice';
import { signedOut } from '../../features/session/sessionActions';
import { DE } from '../../components/Workshop/blocks/messages_de';
import { CODE_DE } from '../../components/Workshop/code/codeMessagesDe';

const stub = vi.hoisted(() => (name) => ({ __esModule: true, default: () => name }));
const seen = vi.hoisted(() => ({ code: null, sim: null }));
vi.mock('../../components/Workshop/RightDock', () => stub('dock'));
vi.mock('../../components/Workshop/SimStage', () => ({ __esModule: true, default: (props) => { seen.sim = props; return 'sim'; } }));
vi.mock('../../components/Workshop/calibration/CalibrationPanel', () => stub('calibration'));
vi.mock('../../components/Workshop/LeaderToggle', () => stub('leader'));
vi.mock('../../components/Workshop/RunControls', () => stub('run'));
vi.mock('../../components/Workshop/CameraFeedOverlay', () => stub('camera'));
vi.mock('../../components/Workshop/DebugPanel', () => stub('debug'));
vi.mock('../../components/Workshop/SkillmapPlayer', () => stub('skillmap'));
vi.mock('../../components/Workshop/JogPanel', () => stub('jog'));
vi.mock('../../components/Workshop/teach/TeachHost', () => stub('teach'));
// The code editor's host: its files, and what it is handed to change them and the Ziele.
vi.mock('../../components/Workshop/code/CodeWorkspace', () => ({ __esModule: true, default: (props) => { seen.code = props; return 'code'; } }));
vi.mock('../../hooks/useRsBridgeStatus', () => ({
  __esModule: true,
  default: () => ({ available: false, followerOnly: false, hasLeader: undefined, busy: false, leaderOn: false }),
}));
const ros = vi.hoisted(() => ({
  startCalibration: vi.fn(() => Promise.resolve({ success: true, message: '' })),
  getObjectCatalog: vi.fn(() => Promise.resolve({ success: true, type_names: ['wuerfel'], labels_de: ['Würfel'] })),
}));
vi.mock('../../hooks/useRosServiceCaller', () => ({ __esModule: true, useRosServiceCaller: () => ros }));
vi.mock('../../hooks/useRosTopicSubscription', () => ({
  __esModule: true,
  useRosTopicSubscription: () => ({ subscribeToWorkflowStatus: () => {}, subscribeToWorkflowSensors: () => {}, connected: true }),
}));
const disk = vi.hoisted(() => new Map());
vi.mock('idb-keyval', () => ({
  get: async (key) => disk.get(key), set: async (key, value) => { disk.set(key, structuredClone(value)); }, del: async (key) => { disk.delete(key); },
}));
vi.mock('../../hooks/useSupabaseWorkflows', () => ({ __esModule: true, default: () => ({ workflows: [], loading: false }) }));
const cloud = vi.hoisted(() => ({ rows: {}, getWorkflow: vi.fn(), createWorkflow: vi.fn(), updateWorkflow: vi.fn(), listWorkflows: vi.fn(async () => []) }));
vi.mock('../../services/workflowApi', () => ({ __esModule: true, ...cloud }));
const said = vi.hoisted(() => Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), dismiss: vi.fn() }));
vi.mock('react-hot-toast', () => ({ __esModule: true, default: said, useToasterStore: () => ({ toasts: [] }) }));

const chain = (...types) => types.reduceRight((next, type, k) => ({ type, id: `${type}-${k}`, ...(next ? { next: { block: next } } : {}) }), null);
const program = (...types) => ({ blocks: { languageVersion: 0, blocks: [{ ...chain(...types), x: 20, y: 20 }] } });
const SCENE = { version: 1, objects: [], zones: [] };
const ZIEL = { version: 1, entries: [{ id: 'd_00000001', name: 'Ablage', kind: 'pin', x: 0.18, y: -0.06, z: 0.01, source: 'camera' }] };
const row = (id, more) => ({ id, name: id, blockly_json: {}, sim_scene: SCENE, code_language: '', code_files: {}, updated_at: '2026-12-01T10:00:00Z', ...more });

class FakeResizeObserver { observe() {} disconnect() {} } // eslint-disable-line class-methods-use-this, lines-between-class-members
vi.setConfig({ testTimeout: 60_000 });
let store;
const newStore = (student = 'u1') => {
  store = configureStore({
    reducer: {
      workshop: workshopReducer,
      auth: (s = { session: { access_token: 'jwt', user: { id: student } } }) => s,
      tasks: (s = { heartbeatStatus: 'connected' }) => s,
      tab: (s = 'studio', a) => (a.type === 'tab' ? a.to : s),
    },
    middleware: (given) => given({ serializableCheck: false }),
  });
  store.dispatch(setCalibrationState({ state: 'ok' }));
};
beforeEach(() => {
  globalThis.ResizeObserver = FakeResizeObserver;
  vi.useFakeTimers({ shouldAdvanceTime: true });
  disk.clear();
  vi.clearAllMocks();
  vi.spyOn(console, 'error').mockImplementation(() => {});
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  cloud.rows = {
    A: row('A', { blockly_json: program('edubotics_home', 'edubotics_open_gripper') }),
    B: row('B', { blockly_json: program('edubotics_close_gripper') }),
    python: row('python', { code_language: 'python', code_files: { 'main.py': 'import robot\n' }, blockly_json: { 'edubotics-destinations': ZIEL } }),
    java: row('java', { code_language: 'java', code_files: { 'Main.java': 'class Main {}\n' } }),
  };
  cloud.getWorkflow.mockImplementation(async (_token, id) => structuredClone(cloud.rows[id]));
  let saves = 0;
  const stamp = () => { saves += 1; return `2026-12-02T10:00:${String(saves).padStart(2, '0')}+00:00`; };
  cloud.updateWorkflow.mockImplementation(async (_token, id, body) => structuredClone(Object.assign(cloud.rows[id], structuredClone(body), { updated_at: stamp() })));
  cloud.createWorkflow.mockImplementation(async (_token, body) => { cloud.rows.neu = row('neu', { ...structuredClone(body), updated_at: stamp() }); return structuredClone(cloud.rows.neu); });
  newStore();
});
afterEach(async () => {
  cleanup();
  await vi.advanceTimersByTimeAsync(100);         // Blockly's one queue of late events goes out on this clock
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const settled = (ms = 900) => act(() => vi.advanceTimersByTimeAsync(ms));
const canvas = () => Blockly.getMainWorkspace();
const blocksOf = (json) => [...JSON.stringify(json?.blocks || {}).matchAll(/"type":"edubotics_(\w+)"/g)].map((m) => m[1]);
const blocks = () => blocksOf(Blockly.serialization.workspaces.save(canvas()));
const status = () => screen.getByTestId('save-status').textContent.trim();
const press = async (element) => { fireEvent.click(element); await settled(); };
const save = () => press(screen.getByRole('button', { name: DE.TOOLBAR_SAVE }));
const held = () => { let let_go; const promise = new Promise((resolve, reject) => { let_go = { resolve, reject }; }); return { promise, ...let_go }; };
const adds = (type) => act(() => { Blockly.serialization.blocks.append({ type: `edubotics_${type}`, x: 300, y: 300 }, canvas(), { recordUndo: true }); });

// As StudentApp does it: one page is up at a time.
function App() {
  const tab = React.useSyncExternalStore(store.subscribe, () => store.getState().tab);
  return tab === 'studio' ? <WorkshopPage isActive /> : <p>{tab}</p>;
}
const leaves = () => act(() => { store.dispatch({ type: 'tab', to: 'start' }); });
const returns = async () => { act(() => { store.dispatch({ type: 'tab', to: 'studio' }); }); await settled(2000); };
async function opens(id) {
  if (id) store.dispatch(setSelectedWorkflowId(id));
  const before = canvas();
  seen.code = null;
  render(<Provider store={store}><App /></Provider>);
  // The canvas' plugins are fetched the first time, in real time.
  await waitFor(() => expect(seen.code !== null || canvas() !== before).toBe(true), { timeout: 20_000 });
  await settled(2000);
}
async function starts(language) {
  await press(screen.getByRole('button', { name: CODE_DE.NEW_TITLE }));
  await press(within(screen.getByRole('dialog', { name: CODE_DE.NEW_TITLE })).getByText(language));
}

describe('unsaved work is there again after another tab, still not saved, and nobody is asked', () => {
  afterEach(() => { expect(window.confirm).not.toHaveBeenCalled(); });

  test('blocks in a saved program; „Speichern" writes them into its row', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    leaves();
    await returns();
    expect(blocks()).toEqual(['home', 'open_gripper', 'lift']);
    expect(status()).toBe('Nicht gespeichert');
    expect(cloud.getWorkflow).toHaveBeenCalledTimes(1);
    await save();
    expect(cloud.updateWorkflow.mock.calls.map(([, id, body]) => [id, blocksOf(body.blockly_json)])).toEqual([['A', ['home', 'open_gripper', 'lift']]]);
    expect(cloud.createWorkflow).not.toHaveBeenCalled();
    expect(status()).toBe('Gespeichert: gerade eben');
  });

  test('going away twice changes nothing', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    leaves();
    await returns();
    leaves();
    await returns();
    expect(blocks()).toEqual(['home', 'open_gripper', 'lift']);
    expect(status()).toBe('Nicht gespeichert');
  });

  test('also a block dropped the moment before, which the canvas has not reported yet', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    await save();
    adds('home');                                  // and in the same breath, so that no clock runs in between
    expect(status()).toBe('Gespeichert: gerade eben');
    leaves();
    await returns();
    expect(blocks()).toEqual(['home', 'open_gripper', 'lift', 'home']);
    expect(status()).toBe('Nicht gespeichert');
  });

  test('the Ziele, the backpack and the simulator table with it', async () => {
    await opens('A');
    const file = { ...program('home', 'edubotics_lift'), ...program('edubotics_lift'), 'edubotics-destinations': ZIEL, backpack: ['{"kind":"edubotics_home"}'] };
    fireEvent.change(screen.getByTestId('import-file'), { target: { files: [new File([JSON.stringify(file)], 'f.json')] } });
    await waitFor(() => expect(said.success).toHaveBeenCalled());
    await settled(2000);
    await press(screen.getByRole('button', { name: /Test im Simulator/ }));
    const table = { ...SCENE, objects: [{ id: 'o1', type: 'wuerfel', x: 0.2, y: 0, yaw: 0 }] };
    act(() => { seen.sim.onChange(table); });
    const left = Blockly.serialization.workspaces.save(canvas());
    leaves();
    await returns();
    const now = Blockly.serialization.workspaces.save(canvas());
    expect([now.blocks, now['edubotics-destinations'], now.backpack]).toEqual([left.blocks, left['edubotics-destinations'], left.backpack]);
    expect(blocksOf(now)).toEqual(['lift']);
    await save();
    const [, id, body] = cloud.updateWorkflow.mock.calls[0];
    expect([id, body.sim_scene, body.blockly_json['edubotics-destinations'].entries]).toEqual(['A', table, ZIEL.entries]);
  });

  test.each([['python', 'main.py'], ['java', 'Main.java']])('a saved %s program, with its Ziele', async (id, main) => {
    await opens(id);
    act(() => { seen.code.onFilesChange({ ...seen.code.files, [main]: 'neu', 'hilfe.txt': 'x' }); });
    leaves();
    seen.code = null;
    await returns();
    expect([seen.code.language, seen.code.files]).toEqual([id, { [main]: 'neu', 'hilfe.txt': 'x' }]);
    expect(seen.code.assetDoc.getStore().getEntries().map((e) => e.name)).toEqual(id === 'python' ? ['Ablage'] : []);
    expect(status()).toBe('Nicht gespeichert');
    expect(cloud.getWorkflow).toHaveBeenCalledTimes(1);
  });

  test('a Python program whose last Ziel was deleted: the row loses it with the next save', async () => {
    await opens('python');
    act(() => { const ziele = seen.code.assetDoc.getStore(); ziele.remove(ziele.getEntries()[0].id); });
    leaves();
    await returns();
    await save();
    expect(cloud.updateWorkflow.mock.calls.map(([, id, body]) => [id, body.blockly_json])).toEqual([['python', {}]]);
  });

  test.each([[CODE_DE.LANG_BLOCKS, ''], [CODE_DE.LANG_PYTHON, 'python']])('a program that was never saved (%s): one row, with the first save', async (label, language) => {
    await opens(null);
    await starts(label);
    if (language) act(() => { seen.code.onFilesChange({ 'main.py': 'neu' }); });
    else await adds('lift');
    leaves();
    seen.code = null;
    await returns();
    expect(status()).toBe('Nicht gespeichert');
    await save();
    await save();
    expect(cloud.createWorkflow).toHaveBeenCalledTimes(1);
    const [, body] = cloud.createWorkflow.mock.calls[0];
    expect(language ? body.code_files : blocksOf(body.blockly_json)).toEqual(language ? { 'main.py': 'neu' } : ['lift']);
  });
});

test('what the page hands over is a copy: the store freezes it, and a program still holds its own', async () => {
  await opens('python');
  const files = { 'main.py': 'neu' };
  act(() => { seen.code.onFilesChange(files); });
  leaves();
  expect(store.getState().workshop.leftWork.files).toEqual(files);
  expect(Object.isFrozen(files)).toBe(false);
});

describe('it ends where the work ends', () => {
  test('a template cloned before the tab change arrives while the page is down: that one opens', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    leaves();
    act(() => { store.dispatch(openWorkflow('B')); });
    await returns();
    expect([blocks(), status().startsWith('Gespeichert')]).toEqual([['close_gripper'], true]);
  });

  test('nothing changed, or all of it saved: the row is loaded, as somebody else may have left it', async () => {
    await opens('A');
    leaves();
    cloud.rows.A.blockly_json = program('edubotics_lift');
    await returns();
    expect([blocks(), status().startsWith('Gespeichert')]).toEqual([['lift'], true]);
    await adds('home');
    await settled();
    await save();
    leaves();
    cloud.rows.A.blockly_json = program('edubotics_close_gripper');
    await returns();
    expect([blocks(), status().startsWith('Gespeichert')]).toEqual([['close_gripper'], true]);
  });

  test('another program was opened, or a new one begun', async () => {
    await opens('A');
    await adds('lift');
    leaves();
    await returns();
    act(() => { store.dispatch(openWorkflow('B')); });
    await settled(2000);
    leaves();
    await returns();
    expect([blocks(), status().startsWith('Gespeichert')]).toEqual([['close_gripper'], true]);
    await adds('lift');
    await settled();
    await starts(CODE_DE.LANG_BLOCKS);
    leaves();
    await returns();
    expect(blocks()).toEqual([]);
  });

  test('left while another program was on its way: that one opens, and nothing of the first is under it', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    const slow = held();
    cloud.getWorkflow.mockImplementationOnce(() => slow.promise);
    act(() => { store.dispatch(openWorkflow('B')); });
    leaves();
    await returns();
    slow.resolve(cloud.rows.B);
    await settled();
    expect([blocks(), status().startsWith('Gespeichert')]).toEqual([['close_gripper'], true]);
    await adds('home');
    await settled();
    await save();
    expect(cloud.updateWorkflow.mock.calls.map(([, id, body]) => [id, blocksOf(body.blockly_json)])).toEqual([['B', ['close_gripper', 'home']]]);
  });

  test.each([['before it', false], ['with the page still open', true]])('the student signed out, %s: the next one finds nothing', async (_when, open) => {
    await opens('A');
    await adds('lift');
    await settled();
    if (!open) leaves();
    // useTakeSession: the page of the student before is taken down by the sign-out itself.
    act(() => { flushSync(() => { store.dispatch(signedOut()); store.dispatch({ type: 'tab', to: 'login' }); }); });
    disk.clear();
    await returns();
    expect(JSON.stringify(store.getState().workshop)).not.toContain('edubotics_');
    expect(blocks()).toEqual([]);
    expect(status()).toBe('Noch nicht gespeichert');
  });
});

describe('left while a save is on its way', () => {
  test('the page waits for it: what was sent is saved, and one row was made', async () => {
    await opens(null);
    await adds('lift');
    await settled();
    const slow = held();
    cloud.createWorkflow.mockImplementationOnce(() => slow.promise);
    await save();
    leaves();
    await returns();
    expect(status()).toBe('Wird geladen …');
    cloud.rows.neu = row('neu', { blockly_json: program('edubotics_lift') });
    slow.resolve(cloud.rows.neu);
    await settled(2000);
    expect([blocks(), status().startsWith('Gespeichert')]).toEqual([['lift'], true]);
    await adds('home');
    await settled();
    await save();
    expect(cloud.createWorkflow).toHaveBeenCalledTimes(1);
    expect(cloud.updateWorkflow.mock.calls.map(([, id]) => id)).toEqual(['neu']);
  });

  test.each([['A', 'updateWorkflow'], [null, 'createWorkflow']])('what was added since the press is kept (row %s)', async (id, call) => {
    await opens(id);
    await adds('lift');
    await settled();
    const slow = held();
    cloud[call].mockImplementationOnce(() => slow.promise);
    await save();
    await adds('home');
    leaves();
    slow.resolve(cloud.rows.neu = row('neu', { blockly_json: program('edubotics_lift') }));
    await settled();
    await returns();
    expect(blocks().slice(-2)).toEqual(['lift', 'home']);
    expect(status()).toBe('Nicht gespeichert');
    await save();
    expect(cloud.createWorkflow).toHaveBeenCalledTimes(id ? 0 : 1);
    const [, into, body] = cloud.updateWorkflow.mock.calls.at(-1);
    expect([into, blocksOf(body.blockly_json).slice(-2)]).toEqual([id || 'neu', ['lift', 'home']]);
  });

  test('the save was the program\'s before: its row is not the new one\'s', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    const slow = held();
    cloud.updateWorkflow.mockImplementationOnce(() => slow.promise);
    await save();
    await starts(CODE_DE.LANG_BLOCKS);
    await adds('close_gripper');
    await settled();
    leaves();
    await returns();
    expect([blocks(), status()]).toEqual([['close_gripper'], 'Nicht gespeichert']);
    slow.resolve(cloud.rows.A);
    await settled(2000);
    expect([blocks(), status()]).toEqual([['close_gripper'], 'Nicht gespeichert']);
    await save();
    expect(cloud.updateWorkflow).toHaveBeenCalledTimes(1);
    expect(cloud.createWorkflow.mock.calls.map(([, body]) => blocksOf(body.blockly_json))).toEqual([['close_gripper']]);
  });

  test('a second save that was waiting is not sent any more: what it was for is there, not saved', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    const slow = held();
    cloud.updateWorkflow.mockImplementationOnce(() => slow.promise);
    await save();
    await adds('home');
    await settled();
    fireEvent.keyDown(window, { key: 's', ctrlKey: true });
    leaves();
    slow.resolve(cloud.rows.A);
    await settled(2000);
    expect(cloud.updateWorkflow).toHaveBeenCalledTimes(1);
    await returns();
    expect([blocks(), status()]).toEqual([['home', 'open_gripper', 'lift', 'home'], 'Nicht gespeichert']);
  });

  test.each([['A', 'updateWorkflow'], [null, 'createWorkflow']])('it failed: the work is there, not saved, in its own row (%s)', async (id, call) => {
    await opens(id);
    await adds('lift');
    await settled();
    const slow = held();
    cloud[call].mockImplementationOnce(() => slow.promise);
    await save();
    leaves();
    await returns();
    slow.reject(new Error('weg'));
    await settled(2000);
    expect([blocks().at(-1), status()]).toEqual(['lift', 'Nicht gespeichert']);
    expect(said.error).toHaveBeenCalledTimes(1);
    await save();
    expect(cloud[call]).toHaveBeenCalledTimes(2);
    expect(cloud.updateWorkflow.mock.calls.map(([, into]) => into)).toEqual(id ? [id, id] : []);
  });

  test('the student signed out meanwhile: the late answer reaches nobody', async () => {
    await opens(null);
    await adds('lift');
    await settled();
    const slow = held();
    cloud.createWorkflow.mockImplementationOnce(() => slow.promise);
    await save();
    act(() => { flushSync(() => { store.dispatch(signedOut()); store.dispatch({ type: 'tab', to: 'login' }); }); });
    disk.clear();
    await returns();
    await adds('home');
    await settled();
    leaves();
    slow.resolve(row('neu', {}));
    await settled();
    await returns();
    expect(store.getState().workshop.selectedWorkflowId).toBeNull();
    expect([blocks(), status()]).toEqual([['home'], 'Nicht gespeichert']);
  });
});

// Only the disk is left: another page, another store.
async function reloads(student) {
  cleanup();
  await vi.advanceTimersByTimeAsync(100);
  newStore(student);
  cloud.getWorkflow.mockClear();
  await opens(null);
}
const table = { ...SCENE, objects: [{ id: 'o1', type: 'wuerfel', x: 0.2, y: 0, yaw: 0 }], zones: [{ id: 'z1', x: 0.1, y: 0.1, w: 0.05, h: 0.05 }] };
const toTheSimulator = () => press(screen.getByRole('button', { name: /Test im Simulator/ }));

describe('after a reload or a closed window a saved program is itself again', () => {
  test('changed blocks and the table, not saved; „Speichern" writes them into its row', async () => {
    await opens('A');
    await toTheSimulator();
    await adds('lift');
    act(() => { seen.sim.onChange(table); });
    await settled();
    await reloads();
    expect([blocks(), status()]).toEqual([['home', 'open_gripper', 'lift'], 'Nicht gespeichert']);
    await toTheSimulator();
    expect(seen.sim.scene).toEqual(table);
    await save();
    expect(cloud.updateWorkflow.mock.calls.map(([, id, body]) => [id, blocksOf(body.blockly_json), body.sim_scene])).toEqual([['A', ['home', 'open_gripper', 'lift'], table]]);
    expect(cloud.createWorkflow).not.toHaveBeenCalled();
  });

  test('also when only the table was changed, and changed again', async () => {
    await opens('A');
    await toTheSimulator();
    act(() => { seen.sim.onChange({ ...table, zones: [] }); });
    await settled();
    act(() => { seen.sim.onChange(table); });
    await settled();
    await reloads();
    expect(status()).toBe('Nicht gespeichert');
    await toTheSimulator();
    expect(seen.sim.scene).toEqual(table);
  });

  test.each([['python', 'main.py'], ['java', 'Main.java']])('a %s program', async (id, main) => {
    await opens(id);
    act(() => { seen.code.onFilesChange({ [main]: 'neu' }); });
    if (id === 'python') act(() => { const ziele = seen.code.assetDoc.getStore(); ziele.remove(ziele.getEntries()[0].id); });
    await settled();
    await reloads();
    expect([seen.code.language, seen.code.files, status()]).toEqual([id, { [main]: 'neu' }, 'Nicht gespeichert']);
    await save();
    expect(cloud.updateWorkflow.mock.calls.map(([, into, body]) => [into, body.code_files, body.blockly_json])).toEqual([[id, { [main]: 'neu' }, id === 'python' ? {} : undefined]]);
    expect(cloud.createWorkflow).not.toHaveBeenCalled();
  });

  test('unchanged, or saved before: the row is loaded, as somebody else may have left it', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    await save();
    cloud.rows.A.blockly_json = program('edubotics_close_gripper');
    await reloads();
    expect([blocks(), status().startsWith('Gespeichert')]).toEqual([['close_gripper'], true]);
    expect(store.getState().workshop.selectedWorkflowId).toBe('A');
  });

  const gone = () => Object.assign(new Error('Nicht gefunden.'), { status: 404 });
  const words = () => said.mock.calls.map(([sentence]) => sentence);
  const isIts = (program_) => expect(program_).toEqual([['home', 'open_gripper', 'lift'], 'Nicht gespeichert']);

  test('changed, and its row was deleted meanwhile: saving makes a new one, with a word, and only one', async () => {
    await opens('A');
    await toTheSimulator();
    await adds('lift');
    act(() => { seen.sim.onChange(table); });
    await settled();
    await reloads();
    isIts([blocks(), status()]);
    cloud.getWorkflow.mockRejectedValue(gone());
    await save();
    expect(words()).toContain(DE.SAVE_ROW_GONE);
    expect(cloud.updateWorkflow).not.toHaveBeenCalled();
    expect(cloud.createWorkflow.mock.calls.map(([, body]) => [blocksOf(body.blockly_json), body.sim_scene])).toEqual([[['home', 'open_gripper', 'lift'], table]]);
    expect(status()).toBe('Gespeichert: gerade eben');
    await adds('home');
    await settled();
    await save();
    expect(cloud.createWorkflow).toHaveBeenCalledTimes(1);
    expect(cloud.updateWorkflow.mock.calls.map(([, id]) => id)).toEqual(['neu']);
  });

  test('changed, and saved at another PC meanwhile: that one is never written over, both stay, with a word', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    await reloads();
    Object.assign(cloud.rows.A, { blockly_json: program('edubotics_close_gripper'), updated_at: '2026-12-03T08:00:00+00:00' });
    await save();
    expect(cloud.updateWorkflow).not.toHaveBeenCalled();
    expect(words()).toContain(DE.SAVE_ROW_NEWER);
    expect([blocksOf(cloud.rows.A.blockly_json), blocksOf(cloud.rows.neu.blockly_json)]).toEqual([['close_gripper'], ['home', 'open_gripper', 'lift']]);
    expect(store.getState().workshop.selectedWorkflowId).toBe('neu');
    expect(blocks()).toEqual(['home', 'open_gripper', 'lift']);
  });

  // The save arrived, its answer did not: the window was closed, or the net went. The database keeps its own order of the keys.
  const reordered = (x) => {
    if (Array.isArray(x)) return x.map(reordered);
    return x && typeof x === 'object' ? Object.fromEntries(Object.entries(x).reverse().map(([k, v]) => [k, reordered(v)])) : x;
  };
  const loseTheAnswer = () => cloud.updateWorkflow.mockImplementationOnce((_token, id, body) => {
    Object.assign(cloud.rows[id], reordered(structuredClone(body)), { updated_at: '2026-12-02T11:00:00+00:00' });
    return new Promise(() => {});
  });

  test.each(['A', 'python'])('the answer to its own save was lost: the same content is the same program, no second one and no word (%s)', async (id) => {
    await opens(id);
    await toTheSimulator();
    if (id === 'A') await adds('lift');
    else act(() => { seen.code.onFilesChange({ 'main.py': 'neu', 'hilfe.py': 'x' }); });
    act(() => { seen.sim.onChange(table); });
    await settled();
    loseTheAnswer();
    await save();
    await reloads();
    expect(status()).toBe('Nicht gespeichert');
    said.mockClear();
    await save();
    expect([words(), cloud.createWorkflow.mock.calls.length, status()]).toEqual([[], 0, 'Gespeichert: gerade eben']);
    expect(cloud.updateWorkflow.mock.calls.map(([, into]) => into)).toEqual([id, id]);
  });

  test.each([
    ['another table', () => { cloud.rows.A.sim_scene = table; }],
    ['another Ziel', () => { cloud.rows.A.blockly_json['edubotics-destinations'] = ZIEL; }],
  ])('the same blocks with %s are not the same: both stay', async (_what, elsewhere) => {
    await opens('A');
    await adds('lift');
    await settled();
    loseTheAnswer();
    await save();
    elsewhere();
    await reloads();
    await save();
    expect([words(), cloud.createWorkflow.mock.calls.length, cloud.updateWorkflow.mock.calls.length]).toEqual([[DE.SAVE_ROW_NEWER], 1, 1]);
  });

  test('other code in the row: both stay', async () => {
    await opens('python');
    act(() => { seen.code.onFilesChange({ 'main.py': 'neu', 'hilfe.py': 'x' }); });
    await settled();
    loseTheAnswer();
    await save();
    const elsewhere = { 'main.py': 'neu', 'hilfe.py': 'y' };
    cloud.rows.python.code_files = elsewhere;
    await reloads();
    await save();
    expect([words(), cloud.rows.python.code_files, cloud.rows.neu.code_files]).toEqual([[DE.SAVE_ROW_NEWER], elsewhere, { 'main.py': 'neu', 'hilfe.py': 'x' }]);
  });

  test('a file imported into it: the row is looked at all the same', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    await reloads();
    fireEvent.change(screen.getByTestId('import-file'), { target: { files: [new File([JSON.stringify(program('edubotics_home'))], 'f.json')] } });
    await waitFor(() => expect(said.success).toHaveBeenCalled());
    await settled(2000);
    Object.assign(cloud.rows.A, { blockly_json: program('edubotics_close_gripper'), updated_at: '2026-12-03T08:00:00+00:00' });
    await save();
    expect([words(), blocksOf(cloud.rows.A.blockly_json), blocksOf(cloud.rows.neu.blockly_json)]).toEqual([[DE.SAVE_ROW_NEWER], ['close_gripper'], ['home']]);
  });

  test('its own save, seconds before the window was closed, is not another PC\'s; the row is looked at once', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    await save();
    await adds('home');
    await settled();
    await reloads();
    leaves();
    await returns();
    await save();
    await adds('lift');
    await settled();
    await save();
    expect(cloud.updateWorkflow.mock.calls.map(([, id]) => id)).toEqual(['A', 'A', 'A']);
    expect(cloud.getWorkflow).toHaveBeenCalledTimes(1);
    expect(cloud.createWorkflow).not.toHaveBeenCalled();
    expect(words()).toEqual([]);
  });

  test('something new was begun while its save looks at the row: it is saved with its own table', async () => {
    await opens('A');
    await toTheSimulator();
    await adds('lift');
    act(() => { seen.sim.onChange(table); });
    await settled();
    await reloads();
    await toTheSimulator();
    const slow = held();
    cloud.getWorkflow.mockImplementationOnce(() => slow.promise);
    await save();
    await starts(CODE_DE.LANG_BLOCKS);
    slow.resolve(structuredClone(cloud.rows.A));
    await settled();
    expect(cloud.updateWorkflow.mock.calls.map(([, id, body]) => [id, blocksOf(body.blockly_json), body.sim_scene])).toEqual([['A', ['home', 'open_gripper', 'lift'], table]]);
    expect([blocks(), status()]).toEqual([[], 'Noch nicht gespeichert']);
  });

  test('of two drafts the Python one wins, however slowly the disk gives it: it is there only while code is open', async () => {
    await opens('python');
    act(() => { seen.code.onFilesChange({ 'main.py': 'neu' }); });
    await settled();
    disk.set('edubotics:workshop:autosave:u1', { state: program('edubotics_lift'), ts: 1, unsaved: true });
    const key = 'edubotics:workshop:code-autosave:u1';
    const draft = disk.get(key);
    disk.set(key, new Promise((resolve) => { setTimeout(() => resolve(draft), 1500); }));
    await reloads();
    await settled(3000);
    expect([seen.code.language, seen.code.files, status()]).toEqual(['python', { 'main.py': 'neu' }, 'Nicht gespeichert']);
    expect(disk.has(key)).toBe(true);
  });

  test('changed, and the cloud does not answer: it is there; nothing is saved blindly, and later into its row', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    cloud.getWorkflow.mockRejectedValue(Object.assign(new Error('Verbindung zum Server fehlgeschlagen.'), { status: 0 }));
    await reloads();
    isIts([blocks(), status()]);
    await save();
    expect([cloud.updateWorkflow.mock.calls.length, cloud.createWorkflow.mock.calls.length, said.error.mock.calls.length, status()]).toEqual([0, 0, 1, 'Nicht gespeichert']);
    cloud.getWorkflow.mockResolvedValue(cloud.rows.A);
    await save();
    expect(cloud.updateWorkflow.mock.calls.map(([, id]) => id)).toEqual(['A']);
  });

  test('saved, and the cloud does not answer: the program is there all the same, saved', async () => {
    await opens('A');
    await settled();
    cloud.getWorkflow.mockRejectedValue(Object.assign(new Error('Verbindung zum Server fehlgeschlagen.'), { status: 0 }));
    await reloads();
    expect([blocks(), status().startsWith('Gespeichert')]).toEqual([['home', 'open_gripper'], true]);
    expect(said.error).not.toHaveBeenCalled();
  });

  test('saved, and its row was deleted meanwhile: what is left of it, not saved, with a word', async () => {
    await opens('A');
    await settled();
    cloud.getWorkflow.mockRejectedValue(gone());
    await reloads();
    expect([blocks(), status(), words()]).toEqual([['home', 'open_gripper'], 'Nicht gespeichert', [DE.DRAFT_ROW_GONE]]);
    await save();
    expect([cloud.updateWorkflow.mock.calls.length, cloud.createWorkflow.mock.calls.length]).toEqual([0, 1]);
  });

  test.each(['B', null])('opened or begun while the row of a saved one is loaded (%s): that one stays', async (other) => {
    await opens('A');
    await settled();
    const slow = held();
    cloud.getWorkflow.mockImplementationOnce(() => slow.promise);
    await reloads();
    expect(status()).toBe('Wird geladen …');
    if (other) act(() => { store.dispatch(openWorkflow(other)); });
    else await starts(CODE_DE.LANG_BLOCKS);
    slow.reject(gone());
    await settled(2000);
    expect([blocks(), words()]).toEqual([other ? ['close_gripper'] : [], []]);
  });

  test('a program that was never saved is there with its table, and still has no row', async () => {
    await opens(null);
    await toTheSimulator();
    await adds('lift');
    act(() => { seen.sim.onChange(table); });
    await settled();
    await reloads();
    expect([blocks(), status()]).toEqual([['lift'], 'Nicht gespeichert']);
    await save();
    expect(cloud.createWorkflow.mock.calls.map(([, body]) => body.sim_scene)).toEqual([table]);
  });

  test('a draft from before this version opens as it did', async () => {
    disk.set('edubotics:workshop:autosave:u1', { state: program('edubotics_lift'), ts: 1 });
    await opens(null);
    expect([blocks(), status()]).toEqual([['lift'], 'Nicht gespeichert']);
    await save();
    expect(cloud.createWorkflow).toHaveBeenCalledTimes(1);
  });

  test('another student at the same PC finds nothing of it', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    await reloads('u2');
    expect([blocks(), status(), store.getState().workshop.selectedWorkflowId]).toEqual([[], 'Noch nicht gespeichert', null]);
  });
});

test('an open program that was deleted, or is somebody else\'s: saving makes a new one, with a word', async () => {
  await opens('A');
  await adds('lift');
  await settled();
  cloud.updateWorkflow.mockRejectedValueOnce(Object.assign(new Error('Nicht gefunden.'), { status: 404 }));
  await save();
  expect(said.mock.calls.map(([sentence]) => sentence)).toEqual([DE.SAVE_ROW_GONE]);
  expect([said.error.mock.calls.length, cloud.createWorkflow.mock.calls.length, status()]).toEqual([0, 1, 'Gespeichert: gerade eben']);
});

// The window is closed and opened again: only the draft on the disk is left. „Neu" asks exactly when the draft was not saved;
// a question that is wrong every morning is clicked away on the day it is right.
describe('the draft remembers whether it was saved', () => {
  const closesAndOpens = async () => {
    cleanup();
    await vi.advanceTimersByTimeAsync(0);
    newStore();
    await opens(null);
  };
  const asks = async () => {
    window.confirm.mockClear();
    await starts(CODE_DE.LANG_BLOCKS);
    return window.confirm.mock.calls.length;
  };
  const SAVED_AT = Date.parse('2026-12-01T10:00:00Z');
  const isSaved = () => status().startsWith('Gespeichert');

  test('a saved program that was only looked at is there, saved, and nobody is asked', async () => {
    await opens('A');
    act(() => { canvas().getTopBlocks(false)[0].select(); });
    await settled();
    await closesAndOpens();
    expect([blocks(), isSaved()]).toEqual([['home', 'open_gripper'], true]);
    expect([...disk.values()].at(-1).savedAt).toBe(SAVED_AT);
    expect(await asks()).toBe(0);
  });

  test.each([['after a while', 20_000], ['within a second', 100]])('changed and saved, the window closed %s: the same', async (_when, ms) => {
    await opens('A');
    await adds('lift');
    await settled();
    fireEvent.click(screen.getByRole('button', { name: DE.TOOLBAR_SAVE }));
    await settled(ms);
    expect(isSaved()).toBe(true);
    await closesAndOpens();
    expect([blocks(), isSaved()]).toEqual([['home', 'open_gripper', 'lift'], true]);
    expect(await asks()).toBe(0);
  });

  test('changed and not saved: it is there, not saved, and the page asks', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    await closesAndOpens();
    expect([blocks(), status()]).toEqual([['home', 'open_gripper', 'lift'], 'Nicht gespeichert']);
    expect(await asks()).toBe(1);
  });

  test('the draft that comes up is never written over by the empty canvas it replaces', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    const writes = vi.spyOn(disk, 'set');
    await closesAndOpens();
    await settled(20_000);
    expect(writes.mock.calls.length).toBeGreaterThan(0);
    expect(writes.mock.calls.map(([, draft]) => blocksOf(draft.state).length)).toEqual(writes.mock.calls.map(() => 3));
  });

  test('changed again after the save: not saved', async () => {
    await opens('A');
    await adds('lift');
    await settled();
    await save();
    await adds('home');
    await settled();
    await closesAndOpens();
    expect(status()).toBe('Nicht gespeichert');
    expect(await asks()).toBe(1);
  });

  test('a draft from before, without the mark, counts as not saved', async () => {
    disk.set('edubotics:workshop:autosave:u1', { state: program('edubotics_lift'), ts: 1 });
    await opens(null);
    expect([blocks(), status()]).toEqual([['lift'], 'Nicht gespeichert']);
    expect(await asks()).toBe(1);
  });

  test('so does one of a Python program', async () => {
    disk.set('edubotics:workshop:code-autosave:u1', { state: { language: 'python', files: { 'main.py': 'alt' } }, ts: 1 });
    await opens(null);
    expect([seen.code.files, status()]).toEqual([{ 'main.py': 'alt' }, 'Nicht gespeichert']);
    expect(await asks()).toBe(1);
  });

  test('an empty canvas that was only touched is nothing to ask about', async () => {
    await opens(null);
    act(() => { canvas().scroll(-40, -40); });
    await settled(20_000);
    await closesAndOpens();
    expect([blocks(), status()]).toEqual([[], 'Noch nicht gespeichert']);
    expect(await asks()).toBe(0);
  });

  test.each([['python', 'main.py'], ['java', 'Main.java']])('a %s program: the same rule', async (id, main) => {
    await opens(id);
    await settled();
    await closesAndOpens();
    expect([seen.code.language, isSaved()]).toEqual([id, true]);
    expect(await asks()).toBe(0);
    cleanup();
    await vi.advanceTimersByTimeAsync(100);
    disk.clear();
    newStore();
    await opens(id);
    act(() => { seen.code.onFilesChange({ [main]: 'neu' }); });
    await settled();
    fireEvent.click(screen.getByRole('button', { name: DE.TOOLBAR_SAVE }));
    await settled(100);
    await closesAndOpens();
    expect([seen.code.files, isSaved()]).toEqual([{ [main]: 'neu' }, true]);
    act(() => { seen.code.onFilesChange({ [main]: 'neuer' }); });
    await settled();
    await closesAndOpens();
    expect([seen.code.files, status()]).toEqual([{ [main]: 'neuer' }, 'Nicht gespeichert']);
    expect(await asks()).toBe(1);
  });

  test('and another tab changes nothing of it: saved stays saved, and an empty canvas is no work', async () => {
    await opens('A');
    await settled();
    await closesAndOpens();
    act(() => { canvas().getTopBlocks(false)[0].select(); });
    await settled();
    leaves();
    await returns();
    expect([blocks(), isSaved()]).toEqual([['home', 'open_gripper'], true]);
    expect(await asks()).toBe(0);
    act(() => { canvas().scroll(-40, -40); });
    await settled();
    leaves();
    await returns();
    expect([blocks(), status()]).toEqual([[], 'Noch nicht gespeichert']);
    expect(await asks()).toBe(0);
  });
});

test('the store knows whether something is not saved, on the page and away from it („Abmelden" asks)', async () => {
  const unsaved = () => selectHasUnsavedWork(store.getState());
  await opens('A');
  expect(unsaved()).toBe(false);
  await adds('lift');
  await settled();
  expect(unsaved()).toBe(true);
  leaves();
  expect(unsaved()).toBe(true);
  await returns();
  expect(unsaved()).toBe(true);
  const slow = held();
  cloud.getWorkflow.mockImplementationOnce(() => slow.promise);
  act(() => { store.dispatch(openWorkflow('B')); });
  expect(unsaved()).toBe(false);                    // let go of, and B is on its way
  slow.resolve(cloud.rows.B);
  await settled(2000);
  await adds('home');
  await settled();
  await save();
  expect(unsaved()).toBe(false);
  leaves();
  expect(unsaved()).toBe(false);
});
