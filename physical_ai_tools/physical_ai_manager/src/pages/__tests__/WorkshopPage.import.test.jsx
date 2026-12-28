/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// „Importieren" put the file straight onto the open canvas: a file with a block nobody knows left half of itself there,
// any other .json emptied it („Workflow importiert."), undo stayed off for good and the autosave held the damage. Here the
// page, the toolbar, the canvas, the store and the autosave are the real ones; only the robot, the cloud and the disk are
// stand-ins. And the same question for every way that replaces a program: an unsaved one is never replaced unasked.

import React from 'react';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import * as Blockly from 'blockly/core';
import {
  act, cleanup, fireEvent, render, screen, waitFor, within,
} from '@testing-library/react';
import WorkshopPage from '../WorkshopPage';
import workshopReducer, { setCalibrationState, setRunState, setSelectedWorkflowId } from '../../features/workshop/workshopSlice';
import { DE } from '../../components/Workshop/blocks/messages_de';
import { CODE_DE } from '../../components/Workshop/code/codeMessagesDe';
import { slimSavePayload } from '../../utils/blocklyPayload';
import { loadProgram, readProgramFile } from '../../components/Workshop/loadProgram';
import { cases as CASES } from '../../components/Workshop/__tests__/fixtures/blockly-conformance-cases.json';

const stub = vi.hoisted(() => (name) => ({ __esModule: true, default: () => name }));
vi.mock('../../components/Workshop/RightDock', () => stub('dock'));
vi.mock('../../components/Workshop/SimStage', () => stub('sim'));
vi.mock('../../components/Workshop/calibration/CalibrationPanel', () => stub('calibration'));
vi.mock('../../components/Workshop/LeaderToggle', () => stub('leader'));
const start = vi.hoisted(() => ({ runs: [] }));      // what „Start" would run, at every render
vi.mock('../../components/Workshop/RunControls', () => ({ __esModule: true, default: ({ blocklyJson }) => { start.runs.push(blocklyJson); return 'run'; } }));
vi.mock('../../components/Workshop/CameraFeedOverlay', () => stub('camera'));
vi.mock('../../components/Workshop/DebugPanel', () => stub('debug'));
vi.mock('../../components/Workshop/SkillmapPlayer', () => stub('skillmap'));
vi.mock('../../components/Workshop/JogPanel', () => stub('jog'));
vi.mock('../../components/Workshop/teach/TeachHost', () => stub('teach'));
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
const cloud = vi.hoisted(() => ({
  getWorkflow: vi.fn(), createWorkflow: vi.fn(), updateWorkflow: vi.fn(), listWorkflows: vi.fn(), cloneWorkflow: vi.fn(),
  listWorkflowVersions: vi.fn(), restoreWorkflowVersion: vi.fn(),
}));
const shelf = vi.hoisted(() => ({ workflows: [] }));
vi.mock('../../hooks/useSupabaseWorkflows', () => ({ __esModule: true, default: () => ({ ...shelf, loading: false }) }));
vi.mock('../../services/workflowApi', () => ({ __esModule: true, ...cloud }));
const said = vi.hoisted(() => Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), dismiss: vi.fn() }));
vi.mock('react-hot-toast', () => ({ __esModule: true, default: said, useToasterStore: () => ({ toasts: [] }) }));

const chain = (...types) => types.reduceRight((next, type, k) => ({ type, id: `${type}-${k}`, ...(next ? { next: { block: next } } : {}) }), null);
const program = (...types) => ({ blocks: { languageVersion: 0, blocks: [{ ...chain(...types), x: 20, y: 20 }] } });
const SAVED = program('edubotics_home', 'edubotics_open_gripper', 'edubotics_close_gripper');
const ROWS = {
  'wf-1': { id: 'wf-1', name: 'Eins', blockly_json: SAVED, sim_scene: { version: 1, objects: [], zones: [] }, updated_at: '2026-12-01T10:00:00Z' },
  'wf-2': { id: 'wf-2', name: 'Zwei', blockly_json: program('edubotics_home'), sim_scene: { version: 1, objects: [], zones: [] }, updated_at: '2026-12-01T10:00:00Z' },
};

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
  cloud.getWorkflow.mockImplementation(async (_token, id) => ROWS[id]);
  cloud.createWorkflow.mockResolvedValue({ id: 'wf-new' });
  cloud.updateWorkflow.mockResolvedValue({});
  cloud.listWorkflowVersions.mockResolvedValue([{ id: 'v1', created_at: '2026-11-30T10:00:00Z' }]);
  cloud.restoreWorkflowVersion.mockResolvedValue({ ...ROWS['wf-1'], blockly_json: program('edubotics_home') });
  store = configureStore({
    reducer: {
      workshop: workshopReducer,
      auth: (s = { session: { access_token: 'jwt', user: { id: 'u1' } } }) => s,
      tasks: (s = { heartbeatStatus: 'connected' }) => s,
    },
    middleware: (given) => given({ serializableCheck: false, immutableCheck: false }),
  });
  store.dispatch(setCalibrationState({ state: 'ok' }));
});
afterEach(async () => {
  // Blockly keeps ONE queue of late events for the page and plans its delivery only when the queue was empty: what the
  // unmount fires has to go out on this clock, or no later test gets an event.
  cleanup();
  await vi.advanceTimersByTimeAsync(100);
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const settled = (ms = 900) => act(() => vi.advanceTimersByTimeAsync(ms));   // Blockly's late events, then the autosave's 750 ms
const canvas = () => Blockly.getMainWorkspace();
// The block types of a program, in its order; not those the plugins remember.
const types = (json = Blockly.serialization.workspaces.save(canvas())) => [...JSON.stringify(json?.blocks || {}).matchAll(/"type":"(\w+)"/g)].map((m) => m[1]);
const onDisk = () => types([...disk.values()].at(-1)?.state);
const status = () => screen.getByTestId('save-status').textContent.trim();

async function opened(id) {
  if (id) store.dispatch(setSelectedWorkflowId(id));
  const before = canvas();
  render(<Provider store={store}><WorkshopPage isActive /></Provider>);
  await waitFor(() => expect(canvas()).not.toBe(before), { timeout: 20_000 });   // the plugins are fetched the first time
  await settled();
}
async function adds(type) {
  act(() => { Blockly.serialization.blocks.append({ type, x: 300, y: 300 }, canvas(), { recordUndo: true }); });
  await settled();
}
async function click(element) {
  fireEvent.click(element);
  await settled();
}
// The button in the list row that shows this name.
const rowButton = (name) => within(screen.getAllByRole('listitem').find((row) => within(row).queryByText(name))).getByRole('button');
async function imports(content, name = 'programm.json') {
  const text = typeof content === 'string' ? content : JSON.stringify(content);
  fireEvent.change(screen.getByTestId('import-file'), { target: { files: [new File([text], name, { type: 'application/json' })] } });
  await settled();
}

const UNKNOWN = program('edubotics_open_gripper', 'edubotics_from_2030', 'edubotics_close_gripper');
const deep = (kind) => ({ blocks: { languageVersion: 0, blocks: [
  { type: 'edubotics_home', id: 'h' },
  { type: 'controls_repeat_ext', id: 'r', inputs: { TIMES: { [kind]: { type: 'math_from_2030', id: 'm' } } } }] } });
const DAMAGED = { blocks: { languageVersion: 0, blocks: [{ type: 'edubotics_home', id: 'h', inputs: { GIBTSNICHT: { block: { type: 'math_number', id: 'm' } } } }] } };
const BAD = [
  ['a file with a block nobody knows', UNKNOWN], ['one inside another block', deep('block')], ['one as a shadow', deep('shadow')],
  ['any other JSON', { name: 'paket', version: '1.0.0' }], ['an empty object', {}], ['a list', [1, 2]], ['null', 'null'], ['a word', '"hallo"'],
  ['blocks that are no list', { blocks: { blocks: 'x' } }], ['a list of nothing', { blocks: { blocks: [] } }], ['a list of null', { blocks: { blocks: [null] } }],
  ['no JSON', 'Hallo Welt'], ['an empty file', ''], ['half a file', JSON.stringify(SAVED).slice(0, -20)], ['a block that does not fit', DAMAGED],
];

const undo = async (redo) => {
  act(() => { canvas().undo(redo); });
  await settled(100);
};

describe.each([['a saved program', 'wf-1', []], ['an edited one', 'wf-1', ['edubotics_lift']], ['one never saved', null, ['edubotics_home', 'edubotics_lift']]])('a file that is no program, over %s', (_which, id, edits) => {
  test.each(BAD)('%s: nothing has changed', async (_name, content) => {
    await opened(id);
    for (const type of edits) await adds(type); // eslint-disable-line no-await-in-loop
    const before = { canvas: Blockly.serialization.workspaces.save(canvas()), ws: canvas(), history: [...canvas().getUndoStack()], disk: onDisk(), status: status() };
    await imports(content);
    expect(Blockly.serialization.workspaces.save(canvas())).toEqual(before.canvas);
    expect(canvas()).toBe(before.ws);
    expect(canvas().getUndoStack()).toEqual(before.history);
    expect(onDisk()).toEqual(before.disk);
    expect(status()).toBe(before.status);
    expect(said.success).not.toHaveBeenCalled();
    expect(said.error).toHaveBeenCalledTimes(1);
    expect(window.confirm).not.toHaveBeenCalled();
    expect([cloud.createWorkflow, cloud.updateWorkflow].flatMap((f) => f.mock.calls)).toEqual([]);
    // What is done from now on is recorded too, each step for itself.
    await adds('edubotics_close_gripper');
    await adds('edubotics_open_gripper');
    await undo(false);
    expect(types()).toEqual([...types(before.canvas), 'edubotics_close_gripper']);
    await undo(false);
    expect(types()).toEqual(types(before.canvas));
  });
});

test('undo and redo after a file that is no program go through what was done before it', async () => {
  await opened('wf-1');
  await adds('edubotics_lift');
  await imports(UNKNOWN);
  await undo(false);
  expect(types()).toEqual(types(SAVED));
  await undo(true);
  expect(types()).toEqual([...types(SAVED), 'edubotics_lift']);
});

test.each([
  [UNKNOWN, '„programm.json“ wurde nicht geöffnet: Diese EduBotics-Version kennt den Block „edubotics_from_2030“ nicht. '
    + 'Kommt die Datei aus einer neueren Version, bitte EduBotics auf diesem PC aktualisieren.'],
  [deep('shadow'), '„programm.json“ wurde nicht geöffnet: Diese EduBotics-Version kennt den Block „math_from_2030“ nicht. '
    + 'Kommt die Datei aus einer neueren Version, bitte EduBotics auf diesem PC aktualisieren.'],
  [{ name: 'paket' }, 'In „programm.json“ sind keine Blöcke. Importieren kannst du eine Datei mit Blöcken, die mit „Exportieren“ gespeichert wurde.'],
  ['Hallo Welt', 'In „programm.json“ sind keine Blöcke. Importieren kannst du eine Datei mit Blöcken, die mit „Exportieren“ gespeichert wurde.'],
  // What „Exportieren" writes of a canvas that holds a Ziel and no block.
  [{ 'edubotics-destinations': { version: 1, entries: [] } }, 'In „programm.json“ sind keine Blöcke. Importieren kannst du eine Datei mit Blöcken, die mit „Exportieren“ gespeichert wurde.'],
  [{ ...SAVED, variables: 'x' }, '„programm.json“ ist beschädigt und wurde nicht geöffnet.'],
  [DAMAGED, '„programm.json“ ist beschädigt und wurde nicht geöffnet.'],
])('the sentence names the file and what is wrong with it (%#)', async (content, sentence) => {
  await opened('wf-1');
  await imports(content);
  expect(said.error.mock.calls).toEqual([[sentence]]);
});

describe('a file that is a program', () => {
  const OTHER = {
    ...program('edubotics_open_gripper', 'edubotics_move_to', 'edubotics_home'),
    variables: [{ name: 'Punkte', id: 'v1' }],
    'edubotics-destinations': { version: 1, entries: [{ id: 'd_00000001', name: 'Ablage', kind: 'pin', x: 0.18, y: -0.06, z: 0.01, source: 'camera' }] },
  };

  test('replaces the open one whole, is not saved yet, and goes into the open row with the next save', async () => {
    await opened('wf-1');
    await imports(OTHER);
    expect(types()).toEqual(['edubotics_open_gripper', 'edubotics_move_to', 'edubotics_home']);
    await settled();
    expect(onDisk()).toEqual(types());
    expect(said.error).not.toHaveBeenCalled();
    expect(said.success).toHaveBeenCalledTimes(1);
    expect(status()).toBe('Nicht gespeichert');
    expect(cloud.updateWorkflow).not.toHaveBeenCalled();
    await click(screen.getByRole('button', { name: DE.TOOLBAR_SAVE }));
    const [, id, body] = cloud.updateWorkflow.mock.calls[0];
    expect(id).toBe('wf-1');
    expect(types(body.blockly_json)).toEqual(types());
    expect(body.blockly_json['edubotics-destinations'].entries).toEqual(OTHER['edubotics-destinations'].entries);
    expect(body.blockly_json.variables).toEqual(OTHER.variables);
  });

  test('is what „Start" runs from the first moment, never the last edit of the program before', async () => {
    await opened('wf-1');
    await adds('edubotics_lift');
    expect(types(start.runs.at(-1))).toEqual([...types(SAVED), 'edubotics_lift']);
    said.success.mockImplementation(() => { start.runs = []; });
    await imports(OTHER);
    expect(start.runs.length).toBeGreaterThan(0);
    expect(new Set(start.runs.map((json) => types(json).join()))).toEqual(new Set([types(OTHER).join()]));
  });

  test('has an undo history of its own: undo never puts a piece of the old program into it', async () => {
    await opened('wf-1');
    await adds('edubotics_lift');
    act(() => { canvas().getTopBlocks(true)[1].dispose(false); });
    await settled();
    await imports(OTHER);
    await undo(false);
    expect(types()).toEqual(types(OTHER));
    await adds('edubotics_close_gripper');
    await undo(false);
    expect(types()).toEqual(types(OTHER));
  });

  test('what „Exportieren" wrote comes back, plugins and all', async () => {
    await opened('wf-1');
    await adds('edubotics_home');
    const exported = Blockly.serialization.workspaces.save(canvas());
    act(() => { canvas().clear(); });
    await settled();
    await imports(exported);
    expect(slimSavePayload(Blockly.serialization.workspaces.save(canvas()))).toEqual(slimSavePayload(exported));
  });

  test.each([['a word', 'x'], ['true', true], ['an object', {}]])('opens without a backpack that was broken by hand (%s)', async (_name, backpack) => {
    await opened('wf-1');
    await imports({ ...OTHER, backpack });
    expect(types()).toEqual(types(OTHER));
    expect([said.error.mock.calls, said.success.mock.calls.length]).toEqual([[], 1]);
    expect(Blockly.serialization.workspaces.save(canvas())['edubotics-destinations'].entries).toEqual(OTHER['edubotics-destinations'].entries);
  });

  test('brings the backpack that is in it', async () => {
    await opened('wf-1');
    const backpack = ['{"kind":"edubotics_home"}'];
    await imports({ ...OTHER, backpack });
    expect(Blockly.serialization.workspaces.save(canvas()).backpack).toEqual(backpack);
  });

  test('is not opened while a program runs', async () => {
    await opened('wf-1');
    act(() => { store.dispatch(setRunState('running')); });
    expect(screen.getByRole('button', { name: DE.TOOLBAR_IMPORT })).toBeDisabled();
    await imports(OTHER);
    expect(types()).toEqual(types(SAVED));
    expect(said.error).toHaveBeenCalledWith(DE.STOP_PROGRAM_FIRST);
  });
});

// Every way that puts another program on the canvas: [its name, what the student clicks, what is there afterwards].
const WAYS = [
  ['„Importieren"', async () => imports(program('edubotics_home')), ['edubotics_home']],
  ['„Neu"', async () => {
    await click(screen.getByRole('button', { name: CODE_DE.NEW_TITLE }));
    await click(within(screen.getByRole('dialog', { name: CODE_DE.NEW_TITLE })).getByText(CODE_DE.LANG_BLOCKS));
  }, []],
  ['„Öffnen", an own program', async () => {
    await click(screen.getByRole('button', { name: /^Öffnen/ }));
    await click(rowButton('Zwei'));
  }, ['edubotics_home']],
  ['„Öffnen", a template', async () => {
    await click(screen.getByRole('button', { name: /^Öffnen/ }));
    await click(rowButton('Vorlage A'));
  }, ['edubotics_home']],
  ['the gallery', async () => {
    await click(screen.getByRole('button', { name: 'Galerie' }));
    await click(rowButton('Vorlage A'));
    if (screen.queryByRole('button', { name: 'Editor', pressed: false })) await click(screen.getByRole('button', { name: 'Editor' }));
  }, ['edubotics_home']],
  ['the version list', async () => {
    await click(screen.getByRole('button', { name: DE.VERSION_HISTORY }));
    await click(screen.getByRole('button', { name: DE.VERSION_LOAD }));
  }, ['edubotics_home']],
];

describe.each(WAYS)('another program through %s', (_way, goes, there) => {
  beforeEach(() => {
    shelf.workflows = [ROWS['wf-1'], ROWS['wf-2'], { id: 'wf-t', name: 'Vorlage A', is_template: true }];
    cloud.listWorkflows.mockResolvedValue(shelf.workflows);
    cloud.cloneWorkflow.mockResolvedValue(ROWS['wf-2']);
  });

  test('a program that is not saved: the page asks, and a no changes nothing, here or in the cloud', async () => {
    await opened('wf-1');
    await adds('edubotics_open_gripper');
    const before = types();
    window.confirm.mockReturnValue(false);
    await goes();
    expect(window.confirm.mock.calls).toEqual([[DE.UNSAVED_REPLACE_CONFIRM]]);
    expect(types()).toEqual(before);
    expect(onDisk()).toEqual(before);
    expect(status()).toBe('Nicht gespeichert');
    expect(store.getState().workshop.selectedWorkflowId).toBe('wf-1');
    expect([cloud.cloneWorkflow, cloud.restoreWorkflowVersion, cloud.updateWorkflow, cloud.createWorkflow].flatMap((f) => f.mock.calls)).toEqual([]);
  });

  test('a yes replaces it', async () => {
    await opened('wf-1');
    await adds('edubotics_open_gripper');
    await goes();
    expect(window.confirm).toHaveBeenCalledTimes(1);
    expect(types()).toEqual(there);
  });

  test('a saved program is replaced without a question', async () => {
    await opened('wf-1');
    await goes();
    expect(window.confirm).not.toHaveBeenCalled();
    expect(types()).toEqual(there);
  });
});

test('„Öffnen" of the program that is open and changed: nothing to lose, no question, and nothing changes', async () => {
  shelf.workflows = [ROWS['wf-1'], ROWS['wf-2']];
  await opened('wf-1');
  await adds('edubotics_open_gripper');
  const before = types();
  await click(screen.getByRole('button', { name: /^Öffnen/ }));
  await click(rowButton('Eins'));
  expect(window.confirm).not.toHaveBeenCalled();
  expect([types(), status()]).toEqual([before, 'Nicht gespeichert']);
});

// Blockly's own load empties the canvas first and, when it throws, leaves the undo switched off for every canvas.
test('nothing but loadProgram.js puts a program on a canvas with it', () => {
  const sources = import.meta.glob(['../../**/*.{js,jsx}', '!../../**/__tests__/**'], { query: '?raw', import: 'default', eager: true });
  expect(Object.keys(sources).length).toBeGreaterThan(200);
  expect(Object.keys(sources).filter((name) => sources[name].includes('workspaces.load('))).toEqual(['../../components/Workshop/loadProgram.js']);
});

// The file is tried on a workspace nobody sees. Refusing a good program there would be worse than the old fault.
describe('the trial says what the drawn canvas says', () => {
  const drawn = (json) => {
    try {
      loadProgram(json, canvas());
      return 'loads';
    } catch (_) {
      return 'throws';
    }
  };
  const tried = (json) => (readProgramFile(JSON.stringify(json), 'f').error ? 'throws' : 'loads');
  // Every place of a program where a block hangs, each cut off in turn and replaced.
  const spoiled = (json) => {
    const out = [];
    const visit = (block, replace) => {
      [{ type: 'edubotics_from_2030' }, { ...block, inputs: { ...block.inputs, NIX: { block: { type: 'math_number' } } } }, null, { ...block, type: undefined }]
        .forEach((bad) => out.push(replace(bad)));
      Object.entries(block.inputs || {}).forEach(([name, link]) => ['block', 'shadow'].filter((kind) => link[kind]).forEach((kind) => {
        visit(link[kind], (x) => replace({ ...block, inputs: { ...block.inputs, [name]: { ...link, [kind]: x } } }));
      }));
      if (block.next) visit(block.next.block, (x) => replace({ ...block, next: { block: x } }));
    };
    json.blocks.blocks.forEach((block, k) => visit(block, (x) => ({ ...json, blocks: { ...json.blocks, blocks: json.blocks.blocks.map((b, j) => (j === k ? x : b)) } })));
    return out;
  };

  test('about every block the page knows, as „Exportieren" writes it', async () => {
    await opened('wf-1');
    const known = Object.keys(Blockly.Blocks);
    expect(known).toEqual(expect.arrayContaining(['edubotics_pickup', 'edubotics_destination_pin', 'procedures_defreturn']));
    const wrong = known.filter((type) => {
      canvas().clear();
      const block = canvas().newBlock(type);
      block.initSvg();
      const json = Blockly.serialization.workspaces.save(canvas());
      return drawn(json) === 'loads' && tried(json) !== 'loads';
    });
    expect(wrong).toEqual([]);
  });

  // All 239 spoiled in every place take minutes (done once, 2026-12-27); every fortieth is spoiled here.
  test('about the saved programs of the conformance table, whole and spoiled in every place', async () => {
    await opened('wf-1');
    const programs = CASES.map((c) => c.ws);
    expect(programs.filter((json) => tried(json) !== 'loads')).toEqual([]);
    const all = programs.flatMap((json, k) => (k % 40 ? [] : [json, ...spoiled(json)]));
    const verdicts = all.map((json) => [tried(json), drawn(json)]);
    expect(all.filter((_json, k) => verdicts[k][0] !== verdicts[k][1])).toEqual([]);
    expect(new Set(verdicts.map(([trial]) => trial))).toEqual(new Set(['loads', 'throws']));
  });
});
