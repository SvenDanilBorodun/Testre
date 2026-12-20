// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The form is the student's: a task the robot holds is adopted into it only when
// it is the signed-in student's own (E2E-08).
//
// The robot node keeps `task_info` for the life of a task, so a /task/status tick
// still carries a task another student started (a shared robot in Pi mode, or a
// PC handed over). The handler used to copy that task's name, plan, fps and
// episodes into THIS student's Aufnahme form field by field (only the Benutzer-ID
// and the visibility were gated on the identity), so the next Start recorded at
// another student's fps under another student's task name. One gate now: the
// whole adopt runs only when the task names the signed-in student
// (`robotNamesMe`), as before only for a real task (D8). While another student's
// recording runs, the page shows THAT session from the status: its name, its
// visibility, never its owner's account.
//
// End to end on a freshly loaded page (`vi.resetModules()`), as in
// pushToHubAdopt.test.jsx: the REAL handler and reducers feed the REAL Aufnahme
// controller and its TaskCard; roslib, the connection manager, the toasts, the
// rig-fact hooks, the phase clock and the sounds are doubles.

import React from 'react';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import { Provider } from 'react-redux';

import TaskPhase from '../../../constants/taskPhases';

const mockTopics = [];
vi.mock('roslib', () => ({
  __esModule: true,
  default: {
    Topic: function TopicMock(opts) {
      this.subscribe = (cb) => { mockTopics.push({ name: opts.name, cb }); };
      this.unsubscribe = () => {};
    },
    Service: function ServiceMock() {
      this.callService = (req, ok) => { ok({ success: true, message: '' }); };
    },
    ServiceRequest: function ServiceRequestMock(req) { Object.assign(this, req); },
  },
}));

vi.mock('../../../utils/rosConnectionManager', async (importOriginal) => ({
  ...(await importOriginal()),
  __esModule: true,
  default: {
    getConnection: vi.fn(() => Promise.resolve({ isConnected: true, on: () => {}, off: () => {} })),
  },
}));

vi.mock('react-hot-toast', () => {
  const fn = vi.fn();
  fn.success = vi.fn();
  fn.error = vi.fn();
  fn.dismiss = vi.fn();
  return { __esModule: true, default: fn };
});

vi.mock('../../../hooks/useSmoothPhaseClock', () => ({
  __esModule: true,
  default: () => ({ subscribe: () => () => {}, secondsLeft: 0, elapsed: 0, instance: null }),
}));
vi.mock('../../../hooks/useSignalStatus', () => ({
  __esModule: true,
  default: () => ({ payload: null, receivedAt: null }),
}));
vi.mock('../../../hooks/useRsBridgeStatus', () => ({
  __esModule: true,
  default: () => ({ available: false, followerOnly: false, hasLeader: undefined, busy: false, leaderOn: false, probed: true }),
}));
vi.mock('../../../hooks/useRobotActivation', () => ({ __esModule: true, default: () => ({ status: null }) }));
vi.mock('../recordSounds', async (importOriginal) => ({
  ...(await importOriginal()),
  createRecordSounds: () => ({ prime: () => {}, tick: () => {}, dispose: () => {} }),
}));

// Student A's task as the robot echoes it.
const FOREIGN = Object.freeze({
  task_name: 'fremd',
  task_type: 'record',
  task_instruction: ['Greife den Würfel.', 'Lege ihn ab.'],
  policy_path: '',
  record_inference_mode: false,
  user_id: 'schule-A',
  fps: 15,
  tags: ['omx_f', 'fremd'],
  warmup_time_s: 9,
  episode_time_s: 44,
  reset_time_s: 7,
  num_episodes: 7,
  push_to_hub: true,
  private_mode: true,
  use_optimized_save_mode: true,
  record_rosbag2: false,
});

const IDLE_TASK = Object.freeze({
  task_name: '', task_type: '', task_instruction: [], policy_path: '', record_inference_mode: false, user_id: '',
  fps: 0, tags: [], warmup_time_s: 0, episode_time_s: 0, reset_time_s: 0, num_episodes: 0,
  push_to_hub: false, private_mode: true, use_optimized_save_mode: false, record_rosbag2: false,
});

function wire({ phase = TaskPhase.READY, episode = 0, task = FOREIGN, instruction = 'Greife den Würfel.' } = {}) {
  return {
    robot_type: 'omx_f',
    robot_profile: '',
    capabilities_json: '',
    phase,
    error: '',
    total_time: 44,
    proceed_time: 2,
    encoding_progress: 0,
    current_episode_number: episode,
    current_scenario_number: 0,
    current_task_instruction: instruction,
    used_storage_size: 0,
    total_storage_size: 0,
    used_cpu: 0,
    used_ram_size: 0,
    total_ram_size: 0,
    joint_dist_to_home: [],
    task_info: task,
  };
}

// Student B's own form.
const FORM_B = Object.freeze({
  taskName: 'Turm bauen',
  taskInstruction: ['Staple die Würfel.'],
  userId: 'schule-B',
  fps: 30,
  warmupTime: 5,
  episodeTime: 20,
  resetTime: 5,
  numEpisodes: 5,
  tags: ['omx_f', 'edubotics'],
  pushToHub: true,
  privateMode: false,
});
// The form fields a running task's tick used to write.
const ADOPTED = ['taskName', 'taskType', 'taskInstruction', 'policyPath', 'recordInferenceMode', 'fps',
  'episodeTime', 'resetTime', 'numEpisodes', 'useOptimizedSave', 'recordRosBag2', 'tags', 'warmupTime',
  'userId', 'privateMode'];

async function loadPage({ hfUsername, typed = FORM_B } = {}) {
  vi.resetModules();
  mockTopics.length = 0;
  const { store } = await import('../../../store/store');
  const tasks = await import('../../../features/tasks/taskSlice');
  const { moveToPage } = await import('../../../features/ui/uiSlice');
  const { setRosHost } = await import('../../../features/ros/rosSlice');
  const { setSession, setHfUsername } = await import('../../../features/auth/authSlice');
  const { useRosTopicSubscription } = await import('../../../hooks/useRosTopicSubscription');
  const { default: useRecordController } = await import('../useRecordController');
  const { default: TaskCard } = await import('../TaskCard');
  const { default: RECORD_COPY } = await import('../model/recordCopy');
  const { taskInfoWire } = await import('../../../features/cloudInference/taskInfoWire');
  const PageType = (await import('../../../constants/pageType')).default;

  store.dispatch(setRosHost('localhost'));
  store.dispatch(moveToPage(PageType.RECORD));
  store.dispatch(setSession({ access_token: 'jwt-1', user: { id: 'u-1' } }));
  store.dispatch(setHfUsername(hfUsername));
  store.dispatch(tasks.setTaskInfo(typed));

  const page = { c: null };
  function Harness() {
    useRosTopicSubscription();
    page.c = useRecordController();
    return (
      <TaskCard
        labels={RECORD_COPY.task}
        form={page.c.form}
        onChange={page.c.setField}
        editable={page.c.editable}
        steppers={page.c.steppers}
        saveName={page.c.saveName}
      />
    );
  }
  const { container } = render(<Provider store={store}><Harness /></Provider>);
  const topic = (name) => mockTopics.filter((t) => t.name === name).at(-1)?.cb;
  await waitFor(() => expect(topic('/task/status') && topic('/heartbeat')).toBeTruthy());
  act(() => { topic('/heartbeat')({}); });
  const tick = (msg) => act(() => { topic('/task/status')(msg); });
  const form = () => store.getState().tasks.taskInfo;
  const pick = (info) => Object.fromEntries(ADOPTED.map((k) => [k, info[k]]));
  const saveNameText = () => within(container).getByTestId('rec-savename').textContent;
  const openAdvanced = () => act(() => { screen.getByRole('button', { name: RECORD_COPY.task.advanced }).click(); });
  return { store, page, tick, form, pick, saveNameText, openAdvanced, RECORD_COPY, taskInfoWire };
}

// „Erweitert" opens with a click, which the status hook takes as the user gesture that unlocks its
// beeps; jsdom has no AudioContext.
beforeEach(() => {
  vi.stubGlobal('AudioContext', function AudioContextStub() {
    this.state = 'running';
    this.resume = () => Promise.resolve();
    this.close = () => Promise.resolve();
  });
});
afterEach(() => { vi.unstubAllGlobals(); });

beforeAll(async () => {
  await import('../useRecordController');
  await import('../../../hooks/useRosTopicSubscription');
  await import('../TaskCard');
}, 60_000);

describe('a task the robot holds is adopted into the form only when it is the student\'s own', () => {
  it('another student\'s RUNNING task leaves every field of the form as the student left it', async () => {
    const p = await loadPage({ hfUsername: 'schule-B' });
    p.tick(wire({ task: IDLE_TASK }));
    const before = p.pick(p.form());
    p.tick(wire({ phase: TaskPhase.WARMING_UP }));
    p.tick(wire({ phase: TaskPhase.RECORDING }));
    expect(p.store.getState().tasks.taskStatus.running).toBe(true);
    expect(p.form()).toMatchObject({ taskName: 'Turm bauen', fps: 30, numEpisodes: 5, episodeTime: 20 });
    expect(p.pick(p.form())).toEqual(before);
    expect(p.store.getState().tasks.useMultiTaskMode).not.toBe(true);
  });

  it('another student\'s FINISHED task, still held by the node, writes nothing either', async () => {
    const p = await loadPage({ hfUsername: 'schule-B' });
    const before = p.pick(p.form());
    p.tick(wire({ phase: TaskPhase.READY, episode: 7 }));
    expect(p.pick(p.form())).toEqual(before);
  });

  it('the student\'s OWN running task (a reload in the middle of it) is adopted as before', async () => {
    const p = await loadPage({ hfUsername: 'schule-A', typed: { ...FORM_B, userId: 'schule-A' } });
    p.tick(wire({ phase: TaskPhase.RECORDING }));
    expect(p.form()).toMatchObject({
      taskName: 'fremd', taskType: 'record', fps: 15, numEpisodes: 7, episodeTime: 44, resetTime: 7,
      warmupTime: 9, tags: ['omx_f', 'fremd'], userId: 'schule-A', privateMode: true,
      taskInstruction: ['Greife den Würfel.', 'Lege ihn ab.'],
    });
    expect(p.store.getState().tasks.useMultiTaskMode).toBe(true);
    expect(p.store.getState().tasks.multiTaskIndex).toBe(0);
  });

  it('nobody signed in (the offline escape, or /me not answered yet) adopts nothing', async () => {
    const p = await loadPage({ hfUsername: null });
    const before = p.pick(p.form());
    p.tick(wire({ phase: TaskPhase.RECORDING }));
    expect(p.pick(p.form())).toEqual(before);
  });

  it('the student\'s OWN finished task, still held by the node (a reload right after it), is adopted', async () => {
    const p = await loadPage({ hfUsername: 'schule-A', typed: { ...FORM_B, userId: 'schule-A' } });
    p.tick(wire({ phase: TaskPhase.READY, episode: 7, task: { ...FOREIGN, task_name: 'eigen', fps: 15 } }));
    expect(p.store.getState().tasks.taskStatus.running).toBe(false);
    expect(p.form()).toMatchObject({ taskName: 'eigen', fps: 15, numEpisodes: 7, userId: 'schule-A' });
  });

  it('the student\'s own „In der Cloud" run leaves the Aufnahme form as the student left it (fps 15, model 30)', async () => {
    const own = { ...FORM_B, fps: 15, taskType: 'record' };
    const p = await loadPage({ hfUsername: 'schule-B', typed: own });
    const before = p.pick(p.form());
    // The cloud start's TaskInfo exactly as features/cloudInference/controller.js builds it: the
    // form, with the model's task type, policy and trained fps over it.
    const echo = p.taskInfoWire(p.form(), {
      task_type: 'inference', policy_path: 'EduBotics-Solutions/m', fps: 30, record_inference_mode: false,
    });
    expect(echo.user_id).toBe('schule-B');
    p.tick(wire({ phase: TaskPhase.INFERENCE_LOADING, task: echo, instruction: '' }));
    p.tick(wire({ phase: TaskPhase.INFERENCING, task: echo, instruction: '' }));
    p.tick(wire({ phase: TaskPhase.READY, task: echo, instruction: '' }));
    expect(p.pick(p.form())).toEqual(before);
    expect(p.form()).toMatchObject({ fps: 15, taskType: 'record', policyPath: '' });
    expect(p.page.c.editable).toBe(true);
    expect(p.page.c.form.fps).toBe(15);
  });

  it('a bare idle tick changes nothing, also for the student\'s own account (D8)', async () => {
    const p = await loadPage({ hfUsername: 'schule-B' });
    const before = p.pick(p.form());
    p.tick(wire({ task: IDLE_TASK }));
    p.tick(wire({ task: { ...IDLE_TASK, user_id: 'schule-B' } }));
    expect(p.pick(p.form())).toEqual(before);
  });
});

describe('while another student\'s recording runs, the page shows that session from the status', () => {
  it('the save name is the running task\'s, without its owner\'s account, at its visibility', async () => {
    const p = await loadPage({ hfUsername: 'schule-B' });
    p.tick(wire({ task: IDLE_TASK }));
    expect(p.saveNameText()).toContain('schule-B/omx_f_Turm-bauen');
    p.tick(wire({ phase: TaskPhase.RECORDING }));
    expect(p.page.c.saveName).toMatchObject({ repoId: '…/omx_f_fremd', public: false, local: false,
      text: p.RECORD_COPY.save.private });
    expect(p.saveNameText()).toContain('…/omx_f_fremd');
    expect(p.saveNameText()).not.toContain('schule-A');
    expect(p.saveNameText()).not.toContain('Turm');
    // The session ends: the save name speaks of this student's next Start again.
    p.tick(wire({ phase: TaskPhase.READY, episode: 7 }));
    expect(p.page.c.saveName).toMatchObject({ repoId: 'schule-B/omx_f_Turm-bauen', public: true });
  });

  it('only a running session withholds an account: with no Benutzer-ID yet the idle save name is the recorder\'s own fallback', async () => {
    const p = await loadPage({ hfUsername: 'schule-B', typed: { ...FORM_B, userId: '' } });
    p.tick(wire({ task: IDLE_TASK }));
    expect(p.page.c.editable).toBe(true);
    expect(p.page.c.saveName.repoId).toBe('unknown-user/omx_f_Turm-bauen');
  });

  it('a running session whose tick carries no visibility flag is shown as private, never public', async () => {
    const p = await loadPage({ hfUsername: 'schule-B' });
    const { private_mode: _absent, ...noFlag } = FOREIGN;
    p.tick(wire({ phase: TaskPhase.RECORDING, task: noFlag }));
    expect(p.page.c.saveName).toMatchObject({ repoId: '…/omx_f_fremd', public: false,
      text: p.RECORD_COPY.save.private });
    expect(p.page.c.form.privateMode).toBe(true);
  });

  it('the locked task card shows the running session, and the student\'s own form stays untouched', async () => {
    const p = await loadPage({ hfUsername: 'schule-B' });
    p.tick(wire({ task: IDLE_TASK }));
    const before = p.pick(p.form());
    p.tick(wire({ phase: TaskPhase.RECORDING }));
    expect(p.page.c.editable).toBe(false);
    expect(p.page.c.form).toMatchObject({
      taskName: 'fremd', taskInstruction: 'Greife den Würfel.', fps: 15, numEpisodes: 7, episodeTime: 44,
      resetTime: 7, warmupTime: 9, tags: ['omx_f', 'fremd'], pushToHub: true, privateMode: true, userId: '',
    });
    const nameField = () => screen.getByLabelText(p.RECORD_COPY.task.name);
    expect(nameField()).toHaveValue('fremd');
    expect(screen.getByLabelText(p.RECORD_COPY.task.instruction)).toHaveValue('Greife den Würfel.');
    // The estimate under the card is the session's plan: 9 s warm-up once, 7 × 44 s, 6 × 7 s resets.
    expect(p.page.c.estimate.totalS).toBe(9 + 7 * 44 + 6 * 7);
    expect(p.page.c.estimate.text).toBe(p.RECORD_COPY.estimate(9 + 7 * 44 + 6 * 7, 7));
    // „Erweitert" withholds the account like the save name („…"); it never says none was found.
    p.openAdvanced();
    expect(screen.queryByText(p.RECORD_COPY.task.noUserId)).toBeNull();
    expect(screen.getByTestId('rec-adv-user-hidden')).toHaveTextContent('…');
    expect(screen.queryByRole('combobox', { name: p.RECORD_COPY.task.userId })).toBeNull();
    expect(p.pick(p.form())).toEqual(before);
    // The session ends (the node still holds the task): the card is the student's own form again.
    p.tick(wire({ phase: TaskPhase.READY, episode: 7 }));
    expect(p.page.c.form).toMatchObject({ taskName: 'Turm bauen', fps: 30, numEpisodes: 5, userId: 'schule-B' });
    expect(nameField()).toHaveValue('Turm bauen');
  });

  it('during the warm-up the card shows the session\'s instruction, for another student\'s session', async () => {
    const p = await loadPage({ hfUsername: 'schule-B' });
    p.tick(wire({ phase: TaskPhase.WARMING_UP, instruction: '' }));
    expect(p.page.c.form.taskInstruction).toBe('Greife den Würfel.');
    expect(screen.getByLabelText(p.RECORD_COPY.task.instruction)).toHaveValue('Greife den Würfel.');
  });

  it('during the warm-up of the student\'s OWN recording the card keeps the instruction', async () => {
    const own = { ...FORM_B, userId: 'schule-B', taskType: 'record' };
    const p = await loadPage({ hfUsername: 'schule-B', typed: own });
    const task = { ...FOREIGN, user_id: 'schule-B', task_name: 'Turm bauen', task_instruction: ['Staple die Würfel.'] };
    p.tick(wire({ phase: TaskPhase.WARMING_UP, task, instruction: '' }));
    expect(p.page.c.editable).toBe(false);
    expect(p.page.c.form.taskInstruction).toBe('Staple die Würfel.');
    expect(screen.getByLabelText(p.RECORD_COPY.task.instruction)).toHaveValue('Staple die Würfel.');
    p.tick(wire({ phase: TaskPhase.RECORDING, task, instruction: 'Staple die Würfel.' }));
    expect(p.page.c.form.taskInstruction).toBe('Staple die Würfel.');
  });

  it('the student\'s own running recording names its own account', async () => {
    const p = await loadPage({ hfUsername: 'schule-A', typed: { ...FORM_B, userId: 'schule-A' } });
    p.tick(wire({ phase: TaskPhase.RECORDING, task: { ...FOREIGN, private_mode: false } }));
    expect(p.page.c.saveName).toMatchObject({ repoId: 'schule-A/omx_f_fremd', public: true });
    p.openAdvanced();
    expect(screen.queryByTestId('rec-adv-user-hidden')).toBeNull();
  });
});
