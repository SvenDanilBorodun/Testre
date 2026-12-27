/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The robot is heard ONCE. The app and Roboter Studio each hold an instance of
// useRosTopicSubscription, and both used to subscribe the robot's own topics:
// one notice stood there as two boxes. The whole app over its real store,
// hooks, connection manager and <Toaster>; roslib is a double whose closed
// socket delivers nothing, and only the drawing canvases, the account and the
// cloud are stubs.

import React from 'react';
import { act, render, screen } from '@testing-library/react';
import { Provider } from 'react-redux';
import toast from 'react-hot-toast';

import App from '../App';
import { store } from '../store/store';
import { setIsLoading, setSession } from '../features/auth/authSlice';
import { signedOut } from '../features/session/sessionActions';
import { recordIntent } from '../features/tasks/taskSlice';
import { moveToPage } from '../features/ui/uiSlice';
import PageType from '../constants/pageType';
import TaskPhase from '../constants/taskPhases';
import rosConnectionManager from '../utils/rosConnectionManager';
import { fakeRoslib } from '../utils/__tests__/fakeRoslib';

vi.mock('roslib', async () => (await import('../utils/__tests__/fakeRoslib')).fakeRoslib.module);
vi.mock('../components/UrdfTwin', () => ({ __esModule: true, default: () => <i /> }));
vi.mock('../components/Workshop/BlocklyWorkspace', () => ({ __esModule: true, default: () => <i /> }));
vi.mock('../hooks/useMeProfile', () => ({ __esModule: true, useMeProfile: () => ({}), default: () => ({}) }));
vi.mock('../lib/supabaseClient', () => {
  const channel = { on: () => channel, subscribe: () => channel };
  return {
    isSupabaseConfigured: true,
    supabase: {
      auth: {
        getSession: () => new Promise(() => {}),
        onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => {} } } }),
      },
      channel: () => channel,
      removeChannel: () => {},
    },
  };
});
const registerDataset = vi.hoisted(() => vi.fn(() => Promise.resolve({})));
vi.mock('../services/datasetsApi', async (importOriginal) => ({ ...(await importOriginal()), registerDataset }));

const ROBOT = ['/task/status', '/heartbeat', '/training/status', '/huggingface/status'];
const PROGRAM = ['/workflow/status', '/workflow/sensors'];
const live = (names) => names.map((name) => fakeRoslib.live(name).length);
const wait = async (ms) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); };
const publish = async (name, msg) => { act(() => { fakeRoslib.publish(name, msg); }); await wait(50); };
const go = async (page) => { act(() => { store.dispatch(moveToPage(page)); }); await wait(100); };
const tick = (over = {}) => ({
  robot_type: 'omx_f', robot_profile: '', capabilities_json: '', phase: TaskPhase.READY, error: '',
  total_time: 0, proceed_time: 0, current_episode_number: 0, task_info: { task_name: '', task_type: '', task_instruction: [] },
  ...over,
});
async function openTheApp() {
  store.dispatch(setSession({ access_token: 't', user: { id: 'u', email: 'max@schule.example' } }));
  store.dispatch(setIsLoading(false));
  render(<Provider store={store}><App /></Provider>);
  await wait(100);
  await act(async () => { fakeRoslib.open(); });
  await wait(100);
  await publish('/heartbeat', {});
  await publish('/task/status', tick());
}

beforeEach(() => {
  vi.useFakeTimers();
  // The marker says a Windows PC; nothing else answers.
  global.fetch = vi.fn((url) => (String(url).startsWith('/pi-mode.json')
    ? Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ pi: false }) })
    : Promise.reject(new TypeError('Failed to fetch'))));
  window.matchMedia = () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} });
  rosConnectionManager.disconnect();
  fakeRoslib.reset();
  store.dispatch(signedOut());
  store.dispatch(moveToPage(PageType.HOME));
  registerDataset.mockClear();
});
afterEach(() => {
  act(() => { toast.remove(); });
  rosConnectionManager.disconnect();
  vi.useRealTimers();
});

const PAGES = Object.values(PageType);
const NOTICE = 'Die Kamera liefert kein Bild.';

test.each(PAGES)('%s: one notice of the robot is one box', async (page) => {
  await openTheApp();
  await go(page);
  await publish('/task/status', tick({ error: NOTICE }));
  expect(screen.getAllByText(NOTICE)).toHaveLength(1);
});

test('one listener per topic of the robot on every page; the program\'s only in Roboter Studio, again on coming back', async () => {
  await openTheApp();
  for (const page of [...PAGES, PageType.WORKSHOP, PageType.HOME]) {
    await go(page); // eslint-disable-line no-await-in-loop
    expect([page, live(ROBOT)]).toEqual([page, [1, 1, 1, 1]]);
    expect([page, live(PROGRAM)]).toEqual([page, page === PageType.WORKSHOP ? [1, 1] : [0, 0]]);
  }
});

test('the robot restarts under Roboter Studio: every topic is heard again, once, and the program\'s status arrives', async () => {
  await openTheApp();
  await go(PageType.WORKSHOP);
  await act(async () => { fakeRoslib.drop(); });
  await wait(1000); // the manager's own reconnect
  await act(async () => { fakeRoslib.open(); });
  await wait(100);
  expect(live([...ROBOT, ...PROGRAM])).toEqual([1, 1, 1, 1, 1, 1]);
  await publish('/heartbeat', {});
  expect(store.getState().tasks.heartbeatStatus).toBe('connected');
  await publish('/task/status', tick({ error: NOTICE }));
  expect(screen.getAllByText(NOTICE)).toHaveLength(1);
  await publish('/workflow/status', { phase: 'running', log_message: '[TOAST:info:3:Hallo Roboter]', active_detections: [] });
  expect(store.getState().workshop.runState).toBe('running');
  expect(screen.getAllByText('Hallo Roboter')).toHaveLength(1);
});

test('Roboter Studio opened while there is no link: heard as soon as there is one', async () => {
  await openTheApp();
  await act(async () => { fakeRoslib.drop(); });
  await go(PageType.WORKSHOP);
  await wait(1000);
  await act(async () => { fakeRoslib.open(); });
  await wait(100);
  expect(live([...ROBOT, ...PROGRAM])).toEqual([1, 1, 1, 1, 1, 1]);
});

test('going into Roboter Studio and out again is no lost link', async () => {
  await openTheApp();
  const link = [];
  const stop = store.subscribe(() => { link.push(store.getState().tasks.heartbeatStatus); });
  await go(PageType.WORKSHOP);
  await go(PageType.HOME);
  stop();
  expect(link.length).toBeGreaterThan(0);
  expect([...new Set(link)]).toEqual(['connected']);
});

const TASK = { task_name: 'Becher', task_type: 'record', task_instruction: ['Becher greifen'], push_to_hub: true };
const recording = (over = {}) => tick({ phase: TaskPhase.RECORDING, total_time: 20, proceed_time: 1, task_info: TASK, ...over });

test('Roboter Studio opened during a recording does not announce its start again', async () => {
  await openTheApp();
  await publish('/task/status', recording());
  expect(screen.getAllByText('Aufnahme gestartet!')).toHaveLength(1);
  act(() => { toast.remove(); });
  await go(PageType.WORKSHOP);
  await publish('/task/status', recording({ proceed_time: 2 }));
  expect(screen.queryByText('Aufnahme gestartet!')).toBeNull();
});

test('an upload that ends in Roboter Studio is told and registered once', async () => {
  await openTheApp();
  act(() => {
    store.dispatch(recordIntent({ kind: 'start', at: Date.now(), snapshot: { userId: 'max', robotType: 'omx_f', taskName: 'Becher', pushToHub: true } }));
  });
  await publish('/task/status', recording());
  await publish('/task/status', recording({ phase: TaskPhase.SAVING, current_episode_number: 1 }));
  await publish('/task/status', tick({ current_episode_number: 1, task_info: TASK }));
  const repo = store.getState().tasks.recordSession.finish.expectedRepoId;
  expect(repo).toBe('max/omx_f_Becher');
  await go(PageType.WORKSHOP);
  const upload = { operation: 'upload', repo_id: repo, repo_type: 'dataset', progress_current: 0, progress_total: 1 };
  await publish('/huggingface/status', { ...upload, status: 'Uploading', message: '', progress_percentage: 10 });
  await publish('/huggingface/status', { ...upload, status: 'Success', message: 'Hochgeladen.', progress_percentage: 100 });
  expect(screen.getAllByText('Hochgeladen.')).toHaveLength(1);
  expect(registerDataset).toHaveBeenCalledTimes(1);
});
