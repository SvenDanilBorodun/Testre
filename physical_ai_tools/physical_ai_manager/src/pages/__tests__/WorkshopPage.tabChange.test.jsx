/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// StudentApp takes the page down when the student opens another tab. A saved program with unsaved work came back as the cloud
// had it, marked „Gespeichert", and the work was gone. Now what was left is there again, still not saved, and nobody is asked.
// The page, the toolbar, the canvas, the store and the autosave are the real ones, and the page really goes down.

import React from 'react';
import { flushSync } from 'react-dom';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import * as Blockly from 'blockly/core';
import {
  act, cleanup, fireEvent, render, screen, waitFor, within,
} from '@testing-library/react';
import WorkshopPage from '../WorkshopPage';
import workshopReducer, { openWorkflow, setCalibrationState, setSelectedWorkflowId } from '../../features/workshop/workshopSlice';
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
  cloud.updateWorkflow.mockImplementation(async (_token, id, body) => { Object.assign(cloud.rows[id], structuredClone(body)); return cloud.rows[id]; });
  cloud.createWorkflow.mockImplementation(async (_token, body) => { cloud.rows.neu = row('neu', structuredClone(body)); return cloud.rows.neu; });
  store = configureStore({
    reducer: {
      workshop: workshopReducer,
      auth: (s = { session: { access_token: 'jwt', user: { id: 'u1' } } }) => s,
      tasks: (s = { heartbeatStatus: 'connected' }) => s,
      tab: (s = 'studio', a) => (a.type === 'tab' ? a.to : s),
    },
    middleware: (given) => given({ serializableCheck: false }),
  });
  store.dispatch(setCalibrationState({ state: 'ok' }));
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

describe('it ends where the work ends', () => {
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
