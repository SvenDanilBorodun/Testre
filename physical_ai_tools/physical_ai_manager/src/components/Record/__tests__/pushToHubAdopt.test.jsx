// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// „Hochladen" is the student's own choice, and no /task/status tick writes it.
//
// End to end on a freshly loaded page (`vi.resetModules()`: a new store
// singleton, exactly what a page load builds): the REAL /task/status handler
// (useRosTopicSubscription) and the REAL reducers feed the REAL Aufnahme
// controller (useRecordController) and its TaskCard, whose Start goes out
// through the REAL service caller. Only roslib, the connection manager, the
// toasts, the rig-fact hooks, the phase clock and the sounds are doubles.
//
// The robot's `task_info.push_to_hub` is the RECORDER's decision, not a
// student's choice: the starter's switch, turned off by the recorder when its
// token is missing or refused (DataManager._upload_off). Copied into the form
// on every running tick, it
//   1. left „Hochladen" off after the student's OWN session ran without upload,
//      so the next Start sent push_to_hub false;
//   2. did the same after ANOTHER student's session without upload;
//   3. turned it ON from another student's UPLOADING session while this student
//      had it off: the next Start sent push_to_hub true with private_mode false,
//      a public upload of a recording the student had chosen not to upload.
// While a recording runs, the save name says whether THAT session uploads, from
// the status's own push_to_hub (also on a page loaded mid-session, which never
// saw the robot's upload-off notice).

import React from 'react';
import { act, render, waitFor, within } from '@testing-library/react';
import { Provider } from 'react-redux';

import TaskPhase from '../../../constants/taskPhases';
import TaskCommand from '../../../constants/taskCommand';

const mockTopics = [];
const mockRequests = [];
vi.mock('roslib', () => ({
  __esModule: true,
  default: {
    Topic: function TopicMock(opts) {
      this.subscribe = (cb) => { mockTopics.push({ name: opts.name, cb }); };
      this.unsubscribe = () => {};
    },
    Service: function ServiceMock(opts) {
      this.callService = (req, ok) => {
        mockRequests.push({ name: opts.name, req });
        ok({ success: true, message: '' });
      };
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

// The rig facts: no signal topic, no bridge, activation unknown (none of them
// blocks a Start), a still clock and silent sounds.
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

// The robot's upload-off sentence for a missing token (record_texts_de.UPLOAD_OFF_NO_TOKEN_DE).
const UPLOAD_OFF_NO_TOKEN = 'Aufnahme ohne Hochladen: Auf dem Roboter ist kein Hugging-Face-Token gespeichert. '
  + 'Der Datensatz bleibt auf dem Roboter; hinterlege dein Token auf der Startseite und lade ihn später im '
  + 'Tab Daten hoch.';

// A TaskInfo as the robot echoes it for a one-episode recording of student A.
const TASK = Object.freeze({
  task_name: 'Würfel in die Schale',
  task_type: 'record',
  task_instruction: ['Greife den Würfel.'],
  policy_path: '',
  record_inference_mode: false,
  user_id: 'schule-A',
  fps: 30,
  tags: ['omx_f', 'edubotics'],
  warmup_time_s: 5,
  episode_time_s: 20,
  reset_time_s: 5,
  num_episodes: 1,
  push_to_hub: true,
  private_mode: false,
  use_optimized_save_mode: true,
  record_rosbag2: false,
});

// The idle identity tick carries a default-constructed TaskInfo (TaskInfo.msg:
// every field empty, `private_mode` true).
const IDLE_TASK = Object.freeze({
  task_name: '', task_type: '', task_instruction: [], policy_path: '', record_inference_mode: false, user_id: '',
  fps: 0, tags: [], warmup_time_s: 0, episode_time_s: 0, reset_time_s: 0, num_episodes: 0,
  push_to_hub: false, private_mode: true, use_optimized_save_mode: false, record_rosbag2: false,
});

function wire({ phase = TaskPhase.READY, episode = 0, task = TASK, error = '' } = {}) {
  return {
    robot_type: 'omx_f',
    robot_profile: '',
    capabilities_json: '',
    phase,
    error,
    total_time: 20,
    proceed_time: 2,
    encoding_progress: 0,
    current_episode_number: episode,
    current_scenario_number: 0,
    current_task_instruction: 'Greife den Würfel.',
    used_storage_size: 0,
    total_storage_size: 0,
    used_cpu: 0,
    used_ram_size: 0,
    total_ram_size: 0,
    joint_dist_to_home: [],
    task_info: task,
  };
}

// Student B's form, valid for a Start.
const FORM_B = Object.freeze({
  taskName: 'Turm bauen',
  taskInstruction: ['Staple die Würfel.'],
  userId: 'schule-B',
  fps: 30,
  warmupTime: 5,
  episodeTime: 20,
  resetTime: 5,
  numEpisodes: 3,
  tags: ['omx_f', 'edubotics'],
});

/**
 * A freshly loaded Aufnahme page, signed in as `hfUsername`, with `form` typed
 * in (or the page's own defaults). Returns the store, the page (its controller
 * as last rendered), a /task/status tick feeder, Start (resolving to the
 * TaskInfo the robot was sent) and „Neue Aufnahme".
 */
async function loadPage({ hfUsername, form = null } = {}) {
  vi.resetModules();
  mockTopics.length = 0;
  mockRequests.length = 0;
  const { store } = await import('../../../store/store');
  const tasks = await import('../../../features/tasks/taskSlice');
  const { moveToPage } = await import('../../../features/ui/uiSlice');
  const { setRosHost } = await import('../../../features/ros/rosSlice');
  const { setSession, setHfUsername } = await import('../../../features/auth/authSlice');
  const { useRosTopicSubscription } = await import('../../../hooks/useRosTopicSubscription');
  const { default: useRecordController } = await import('../useRecordController');
  const { default: TaskCard } = await import('../TaskCard');
  const { default: RECORD_COPY } = await import('../model/recordCopy');
  const PageType = (await import('../../../constants/pageType')).default;

  store.dispatch(setRosHost('localhost'));
  store.dispatch(moveToPage(PageType.RECORD));
  store.dispatch(setSession({ access_token: 'jwt-1', user: { id: 'u-1' } }));
  store.dispatch(setHfUsername(hfUsername));
  if (form) store.dispatch(tasks.setTaskInfo(form));

  const page = { c: null };
  function Harness() {
    // StudentApp's instance: it subscribes /task/status, /heartbeat and
    // /huggingface/status itself once the robot's URL is known.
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
  tick(wire({ task: IDLE_TASK }));

  const starts = () => mockRequests
    .filter((r) => r.name === '/task/command' && r.req.command === TaskCommand.START_RECORD)
    .map((r) => r.req.task_info);
  // The page's own act(), called by id (named apart from testing-library's act).
  const pageAct = (id) => page.c.act(id);
  const start = async () => {
    const before = starts().length;
    await act(async () => { pageAct('start'); });
    await waitFor(() => expect(starts()).toHaveLength(before + 1));
    return starts().at(-1);
  };
  // „Neue Aufnahme" after the finish card.
  const newRecording = () => act(() => { page.c.dismissFinish(); });
  const saveNameText = () => within(container).getByTestId('rec-savename').textContent;
  return { store, page, tick, start, newRecording, saveNameText, RECORD_COPY };
}

// One whole one-episode session as the robot publishes it: warm-up, the take,
// the save, the terminating READY tick (its TaskInfo still the session's), then
// the idle identity tick.
function runSession(tick, task) {
  tick(wire({ phase: TaskPhase.WARMING_UP, task }));
  tick(wire({ phase: TaskPhase.RECORDING, task }));
  tick(wire({ phase: TaskPhase.SAVING, task }));
  tick(wire({ phase: TaskPhase.READY, episode: 1, task }));
  tick(wire({ task: IDLE_TASK }));
}

// A module graph's FIRST import transforms and evaluates every module the page
// needs: about 1 s on an idle core, over 5 s with 36 vitest processes on 18
// cores, where the first test timed out and its late render and ticks reached
// the next one. Done once here, so each test's fresh page only re-evaluates.
beforeAll(async () => {
  await import('../useRecordController');
  await import('../../../hooks/useRosTopicSubscription');
  await import('../TaskCard');
}, 60_000);

describe('„Hochladen" is never adopted from a running task', () => {
  it('1: the student\'s OWN session the robot ran without upload leaves it on for the next Start', async () => {
    const p = await loadPage({
      hfUsername: 'schule-A',
      form: { ...FORM_B, userId: 'schule-A', pushToHub: true, privateMode: false },
    });
    const sent = await p.start();
    expect(sent.push_to_hub).toBe(true);

    // The robot found no token: this session records without upload, its first
    // record tick says so, and every tick carries push_to_hub false.
    const own = { ...TASK, task_name: 'Turm bauen', user_id: 'schule-A', push_to_hub: false };
    p.tick(wire({ phase: TaskPhase.WARMING_UP, task: own, error: `[WARNUNG] ${UPLOAD_OFF_NO_TOKEN}` }));
    expect(p.page.c.saveName).toMatchObject({ local: true, public: false, text: p.RECORD_COPY.save.uploadOff });
    expect(p.saveNameText()).toContain(p.RECORD_COPY.save.uploadOff);
    p.tick(wire({ phase: TaskPhase.RECORDING, task: own }));
    p.tick(wire({ phase: TaskPhase.SAVING, task: own }));
    p.tick(wire({ phase: TaskPhase.READY, episode: 1, task: own }));
    // Ended: the finish card says what happened, and the save name, already on
    // the terminating tick, speaks of the next Start again.
    expect(p.store.getState().tasks.recordSession.finish.state).toBe('local_done');
    expect(p.page.c.saveName).toMatchObject({ local: false, public: true, text: p.RECORD_COPY.save.public });
    p.tick(wire({ task: IDLE_TASK }));

    expect(p.store.getState().tasks.taskInfo.pushToHub).toBe(true);
    p.newRecording();
    expect(p.page.c.saveName.local).toBe(false);
    const next = await p.start();
    expect(next).toMatchObject({ push_to_hub: true, private_mode: false, user_id: 'schule-A' });
  });

  it('2: another student\'s session without upload leaves it on, and the card says that session stays local', async () => {
    const p = await loadPage({ hfUsername: 'schule-B', form: { ...FORM_B, pushToHub: true, privateMode: false } });
    const foreign = { ...TASK, push_to_hub: false };
    p.tick(wire({ phase: TaskPhase.WARMING_UP, task: foreign }));
    p.tick(wire({ phase: TaskPhase.RECORDING, task: foreign }));

    // The card speaks of the RUNNING session: it stays on the robot.
    expect(p.page.c.saveName).toMatchObject({ local: true, public: false, text: p.RECORD_COPY.save.local });
    expect(p.saveNameText()).toContain('Wird nur auf diesem Rechner gespeichert als');
    expect(p.store.getState().tasks.taskInfo.pushToHub).toBe(true);

    p.tick(wire({ phase: TaskPhase.SAVING, task: foreign }));
    p.tick(wire({ phase: TaskPhase.READY, episode: 1, task: foreign }));
    p.tick(wire({ task: IDLE_TASK }));
    expect(p.store.getState().tasks.taskInfo.pushToHub).toBe(true);
    p.newRecording();
    const next = await p.start();
    expect(next).toMatchObject({ push_to_hub: true, private_mode: false, user_id: 'schule-B' });
  });

  it.each([
    ['public, the default (N7)', false],
    ['private', true],
  ])('3: another student\'s UPLOADING session never switches it on (visibility %s)', async (_label, privateMode) => {
    const p = await loadPage({ hfUsername: 'schule-B', form: { ...FORM_B, pushToHub: false, privateMode } });
    runSession(p.tick, { ...TASK, push_to_hub: true, private_mode: false });

    expect(p.store.getState().tasks.taskInfo.pushToHub).toBe(false);
    p.newRecording();
    expect(p.page.c.saveName).toMatchObject({ local: true, text: p.RECORD_COPY.save.local });
    const next = await p.start();
    // The adopt sent push_to_hub true here: with the default visibility, a public upload.
    expect(next).toMatchObject({ push_to_hub: false, private_mode: privateMode, user_id: 'schule-B' });
  });
});

// The recorder keeps a dataset private whose earlier lessons were recorded with „Privat" (D-20261225): it says so on
// the wire. That is about THIS dataset, not a choice for the student's next task, which could not be trained then.
describe('„Sichtbarkeit" is the student\'s own choice too', () => {
  const own = { ...TASK, task_name: 'Turm bauen', user_id: 'schule-A' };
  const kept = { ...own, private_mode: true };

  it('a dataset the robot keeps private: the save name says so, the next Start is public again', async () => {
    const p = await loadPage({ hfUsername: 'schule-A', form: { ...FORM_B, userId: 'schule-A', pushToHub: true, privateMode: false } });
    expect((await p.start()).private_mode).toBe(false);
    p.tick(wire({ phase: TaskPhase.WARMING_UP, task: own }));
    expect(p.page.c.saveName).toMatchObject({ public: true, text: p.RECORD_COPY.save.public });
    p.tick(wire({ phase: TaskPhase.WARMING_UP, task: kept }));
    expect(p.page.c.saveName).toMatchObject({ public: false, text: p.RECORD_COPY.save.private });
    p.tick(wire({ phase: TaskPhase.RECORDING, task: kept }));
    p.tick(wire({ phase: TaskPhase.SAVING, task: kept }));
    p.tick(wire({ phase: TaskPhase.READY, episode: 1, task: kept }));
    p.tick(wire({ task: IDLE_TASK }));
    expect(p.page.c.finish.steps[1].label).toBe('Zu Hugging Face hochladen (privat)');
    expect(p.page.c.finish.note).toBe(p.RECORD_COPY.finish.staysPrivate);
    expect(p.store.getState().tasks.taskInfo.privateMode).toBe(false);
    p.newRecording();
    expect((await p.start()).private_mode).toBe(false);
  });

  it('a page loaded in the middle of its own session takes it from the robot, as before', async () => {
    const p = await loadPage({ hfUsername: 'schule-A' });
    p.tick(wire({ phase: TaskPhase.RECORDING, task: kept }));
    expect(p.store.getState().tasks.taskInfo.privateMode).toBe(true);
  });
});

describe('while a recording runs, the save name follows the session on the wire', () => {
  it('a page loaded in the middle of its own local-only session says it stays local', async () => {
    // The robot turned upload off at the session's first tick, before this page
    // loaded; it never saw the notice. The form is the page's default (on).
    const p = await loadPage({ hfUsername: 'schule-A' });
    expect(p.store.getState().tasks.taskInfo.pushToHub).toBe(true);
    const own = { ...TASK, push_to_hub: false, private_mode: false };
    p.tick(wire({ phase: TaskPhase.RECORDING, task: own }));

    expect(p.page.c.saveName).toMatchObject({ local: true, public: false, text: p.RECORD_COPY.save.local });
    expect(p.saveNameText()).toContain('Wird nur auf diesem Rechner gespeichert als');
    expect(p.store.getState().tasks.taskInfo.pushToHub).toBe(true);

    p.tick(wire({ phase: TaskPhase.SAVING, task: own }));
    p.tick(wire({ phase: TaskPhase.READY, episode: 1, task: own }));
    expect(p.store.getState().tasks.recordSession.finish.state).toBe('local_done');
  });

  it('an uploading session says it uploads, whatever the form says', async () => {
    const p = await loadPage({ hfUsername: 'schule-B', form: { ...FORM_B, pushToHub: false, privateMode: false } });
    expect(p.page.c.saveName.local).toBe(true);
    p.tick(wire({ phase: TaskPhase.RECORDING, task: { ...TASK, push_to_hub: true } }));
    expect(p.page.c.saveName).toMatchObject({ local: false, public: true, text: p.RECORD_COPY.save.public });
    expect(p.saveNameText()).toContain('Wird ÖFFENTLICH auf Hugging Face gespeichert als');
  });

  it('an inference run leaves the save name to the form: it names the next recording', async () => {
    const p = await loadPage({ hfUsername: 'schule-B', form: { ...FORM_B, pushToHub: true, privateMode: true } });
    p.tick(wire({ phase: TaskPhase.INFERENCING, task: { ...TASK, task_type: 'inference', push_to_hub: false } }));
    expect(p.store.getState().tasks.taskStatus.running).toBe(true);
    expect(p.page.c.saveName).toMatchObject({ local: false, public: false, text: p.RECORD_COPY.save.private });
  });
});
