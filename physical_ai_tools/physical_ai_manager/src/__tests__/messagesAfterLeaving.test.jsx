/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Whoever leaves a page still gets every message. react-hot-toast 2.6.1 takes
// the FIRST listener off its list when any one ends. Aufnahme, Training,
// Inferenz, Daten and Roboter Studio listen (useToasterStore, for their limit
// of three boxes), and so does the app's <Toaster>, which came first: the first
// of these pages a student left took it off, and no message appeared anywhere
// until the page was loaded anew, while the boxes on screen stayed. So the
// library is held at exactly 2.5.2, and a version that does this again is red
// here. The whole app over its real store, hooks, connection manager and
// <Toaster>; only the drawing canvases, the account and the cloud are stubs.

import fs from 'fs';
import path from 'path';
import React from 'react';
import { act, render, screen } from '@testing-library/react';
import { Provider } from 'react-redux';
import toast from 'react-hot-toast';

import App from '../App';
import { store } from '../store/store';
import { setIsLoading, setSession } from '../features/auth/authSlice';
import { signedOut } from '../features/session/sessionActions';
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

const wait = async (ms) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); };
const go = async (page) => { act(() => { store.dispatch(moveToPage(page)); }); await wait(100); };
const robotSays = async (error) => {
  act(() => {
    fakeRoslib.publish('/task/status', {
      robot_type: 'omx_f', robot_profile: '', capabilities_json: '', phase: TaskPhase.READY, error,
      total_time: 0, proceed_time: 0, current_episode_number: 0,
      task_info: { task_name: '', task_type: '', task_instruction: [] },
    });
  });
  await wait(50);
};
const pageSays = async (text) => { act(() => { toast.success(text); }); await wait(50); };

async function openTheApp() {
  store.dispatch(setSession({ access_token: 't', user: { id: 'u', email: 'max@schule.example' } }));
  store.dispatch(setIsLoading(false));
  render(<Provider store={store}><App /></Provider>);
  await wait(100);
  await act(async () => { fakeRoslib.open(); });
  await wait(100);
  await robotSays('');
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
});
afterEach(() => {
  act(() => { toast.remove(); });
  rosConnectionManager.disconnect();
  vi.useRealTimers();
});

const PAGES = Object.values(PageType);
const LISTENING = [PageType.RECORD, PageType.TRAINING, PageType.INFERENCE, PageType.EDIT_DATASET, PageType.WORKSHOP];

/** One message of the robot and one of the page, each there, and every box gone after its time. */
async function everyMessageComesAndGoes() {
  await robotSays('Der Greifer klemmt.');
  await pageSays('Gespeichert.');
  expect(screen.queryAllByText('Der Greifer klemmt.')).toHaveLength(1);
  expect(screen.queryAllByText('Gespeichert.')).toHaveLength(1);
  // An error stands 6 s, then its exit. Second by second: what an effect starts begins only when an `act` ends.
  for (let i = 0; i < 8; i += 1) await wait(1000); // eslint-disable-line no-await-in-loop
  expect(screen.queryAllByText(/^(Vorher|Der Greifer klemmt|Gespeichert)\.$/)).toHaveLength(0);
}

describe.each(LISTENING)('leaving %s', (from) => {
  it.each(PAGES.filter((to) => to !== from))('for %s: every message comes, once, and goes after its time', async (to) => {
    await openTheApp();
    await go(from);
    await pageSays('Vorher.'); // still stands when the page is left
    await go(to);
    await everyMessageComesAndGoes();
  });
});

it('all of them, one after the other, and back', async () => {
  await openTheApp();
  for (const page of [...LISTENING, ...LISTENING.slice().reverse(), PageType.HOME]) await go(page); // eslint-disable-line no-await-in-loop
  await everyMessageComesAndGoes();
});

it('a session that ends on such a page: the sign-in page still gets its messages', async () => {
  await openTheApp();
  await go(PageType.TRAINING);
  act(() => { store.dispatch(signedOut()); store.dispatch(setIsLoading(false)); });
  await wait(100);
  await pageSays('Gespeichert.');
  expect(screen.queryAllByText('Gespeichert.')).toHaveLength(1);
});

// The library names its container differently in every version, so the rule uses a class of ours (App.js).
it('„Der Arm wird weich" keeps its words clear of the boxes: the rule finds the container they stand in', async () => {
  const css = fs.readFileSync(path.resolve(__dirname, '../components/sucher/sucher.css'), 'utf8');
  const container = css.match(/:has\(\.arm-warning\) (\S+) \{ margin-top: \d+px; \}/)[1];
  await openTheApp();
  await pageSays('Gespeichert.');
  expect(document.querySelector(container)).toContainElement(screen.getByText('Gespeichert.')); // eslint-disable-line testing-library/no-node-access
});
