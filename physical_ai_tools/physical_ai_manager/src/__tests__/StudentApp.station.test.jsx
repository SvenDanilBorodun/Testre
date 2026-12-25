// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// What a student reads in the native app's window (spec C, C4-08b, RC-4): no page
// names Docker, a desktop icon, the Orange Pi or a label on a device, in any state
// of the station; and nothing covers the System tab while the robot's environment
// is down, since that is where it is started. The whole student app over its own
// store; the station's answers are recorded from the station
// (pages/__tests__/stationAnswers.fixtures.json).

/* eslint-disable testing-library/no-node-access -- what is read on the whole page, tooltips included, and what covers it */
import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { Provider } from 'react-redux';

import { store } from '../store/store';
import { setIsLoading, setSession } from '../features/auth/authSlice';
import { setHeartbeatStatus, setTaskStatus } from '../features/tasks/taskSlice';
import { signedOut } from '../features/session/sessionActions';
import { moveToPage } from '../features/ui/uiSlice';
import PageType from '../constants/pageType';
import StudentApp from '../StudentApp';
import { PI_PORT_BLOCKED_HINT, PiModeProvider, STATION_DOWN_HINT, STATION_LINK_HINT } from '../utils/piMode';
import { STATION_SILENT_ARM_DE } from '../components/ArmFalls/armFallsCopy';
import { SILENT_AFTER_MS } from '../components/ArmFalls/ArmWarning';
import { STATION_DE } from '../components/System/stationModel';
import { setPageHostnameForTests } from '../utils/pageHost';
import ANSWERS from '../pages/__tests__/stationAnswers.fixtures.json';

vi.mock('../components/UrdfTwin', () => ({ __esModule: true, default: () => <i /> }));
vi.mock('../pages/InferencePage', () => ({ __esModule: true, default: () => <i /> }));
vi.mock('../pages/TrainingPage', () => ({ __esModule: true, default: () => <i /> }));
vi.mock('../pages/EditDatasetPage', () => ({ __esModule: true, default: () => <i /> }));
vi.mock('../pages/WorkshopPage', () => ({ __esModule: true, default: () => <i /> }));
vi.mock('../hooks/useRosTopicSubscription', () => ({
  useRosTopicSubscription: () => ({ initializeSubscriptions: () => {} }),
}));
vi.mock('../hooks/useMeProfile', () => ({ __esModule: true, useMeProfile: () => ({}), default: () => ({}) }));
vi.mock('../hooks/useHfTokenSync', () => ({ __esModule: true, default: () => {} }));
const ros = vi.hoisted(() => ({ connected: false }));
vi.mock('../utils/rosConnectionManager', () => ({
  __esModule: true,
  isLocalRosbridgeUrl: () => true,
  default: {
    ros: null, setOnConnected: () => {}, setConnectGate: () => {}, disconnect: () => {}, resetReconnectCounter: () => {},
    isConnected: () => ros.connected, getConnection: () => Promise.reject(new Error('no robot')), getCurrentConnection: () => null,
  },
}));
vi.mock('../lib/supabaseClient', () => ({
  supabase: { auth: {
    getSession: () => new Promise(() => {}),
    onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => {} } } }),
  } },
}));

const STATUSES = Object.entries(ANSWERS).filter(([name]) => name.startsWith('status: ')).map(([name, { body }]) => [name, body]);
const OF_ANOTHER_HOST =
  /docker|desktop|orange|\bpi\b|etikett|einrichtungscode|container|registry|\bagent\b|dialout|\.local\b|edubotics-programm|noch nie/i;

const STATION = { host: ['127.0.0.1', '29184'], marker: { pi: false, station: 'windows' } };
const PI = { host: ['192.168.1.50', ''], marker: { pi: true } };
let status;
const wait = async (ms) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); };
// Second by second: what an effect starts begins only when an `act` ends, so in one long one it would never come.
const pass = async (seconds) => { for (let i = 0; i < seconds; i += 1) await wait(1000); }; // eslint-disable-line no-await-in-loop
const json = (body, code = 200) => ({ ok: code < 400, status: code, json: () => Promise.resolve(body) });

async function openTheApp({ at = STATION, link = 'disconnected', signedIn = true } = {}) {
  setPageHostnameForTests(...at.host);
  global.fetch = vi.fn(async (url) => {
    const path = String(url).split('?')[0];
    if (path === '/pi-mode.json') return json(at.marker);
    if (path === '/api/system/status' && status === 'no answer yet') return new Promise(() => {});
    if (path === '/api/system/status' && status !== null) return json(status);
    throw new TypeError('Failed to fetch');
  });
  store.dispatch(signedOut());
  store.dispatch(setIsLoading(false));
  if (signedIn) store.dispatch(setSession({ access_token: 't', user: { id: 'u', email: 'max@schule.example' } }));
  store.dispatch(setTaskStatus({ running: false, robotType: 'v1_studio', robotProfile: 'v1_studio', taskType: '', topicReceived: false }));
  store.dispatch(moveToPage(PageType.HOME));
  render(<Provider store={store}><PiModeProvider><StudentApp /></PiModeProvider></Provider>);
  await wait(100);
  act(() => { store.dispatch(setHeartbeatStatus(link)); });
}
const show = async (page, link = 'disconnected') => {
  act(() => { store.dispatch(moveToPage(page)); store.dispatch(setHeartbeatStatus(link)); });
  await wait(50);
};
/** Everything that is read on the page: its text, and what a tooltip or a screen reader says. */
const words = () => [document.body.textContent, ...Array.from(document.querySelectorAll('[title], [aria-label], [alt]'))
  .flatMap((el) => ['title', 'aria-label', 'alt'].map((name) => el.getAttribute(name) || ''))].join('\n');

beforeEach(() => {
  vi.useFakeTimers();
  ros.connected = false;
  status = ANSWERS['status: follower only'].body;
});
afterEach(() => {
  vi.useRealTimers();
  setPageHostnameForTests(null);
});

describe('the station\'s window names nothing of another host', () => {
  it.each(STATUSES)('%s', async (_, body) => {
    status = body;
    await openTheApp();
    for (const page of [PageType.HOME, PageType.RECORD, PageType.SYSTEM]) {
      for (const link of ['disconnected', 'connected']) {
        await show(page, link); // eslint-disable-line no-await-in-loop
        expect(words()).not.toMatch(OF_ANOTHER_HOST);
      }
    }
  });
});

describe('while the robot\'s environment is down', () => {
  it('no screen covers the page, the System tab is a click away and „Umgebung starten“ works', async () => {
    await openTheApp({ signedIn: false });
    expect(document.querySelector('.fixed.inset-0')).toBeNull();
    await wait(120000);
    expect(document.querySelector('.fixed.inset-0')).toBeNull();
    fireEvent.click(screen.getByTitle('System'));
    await wait(50);
    expect(screen.getByRole('button', { name: 'Umgebung starten' })).toBeEnabled();
    fireEvent.click(screen.getByRole('button', { name: 'Umgebung starten' }));
    await wait(0);
    expect(global.fetch).toHaveBeenCalledWith('/api/system/environment/start', expect.objectContaining({ method: 'POST' }));
  });

  it('before the station\'s first answer nobody is silent, and nothing is said to be stopped', async () => {
    status = 'no answer yet';
    await openTheApp();
    await show(PageType.SYSTEM);
    expect(screen.queryByText(STATION_DE.silent)).toBeNull();
    expect(screen.queryByText('gestoppt')).toBeNull();
  });

  it('Start and Aufnahme send the student to the System tab', async () => {
    await openTheApp();
    await show(PageType.HOME);
    expect(screen.getByText(STATION_DOWN_HINT)).toBeInTheDocument();
    await show(PageType.RECORD);
    expect(screen.getByText(/Die Umgebung läuft nicht\. Starte sie im Tab „System“/)).toBeInTheDocument();
  });
});

describe('while it runs and the page does not reach the robot\'s service', () => {
  beforeEach(() => { status = ANSWERS['status: up, no leader'].body; });

  it('the wait says so after a while and leads to the System tab, which it never covers', async () => {
    await openTheApp();
    expect(screen.getByText('Roboter wird verbunden...')).toBeInTheDocument();
    await wait(90000);
    const cover = document.querySelector('.fixed.inset-0');
    expect(cover.textContent).toContain(STATION_LINK_HINT);
    fireEvent.click(screen.getByRole('button', { name: 'Zum System-Fenster' }));
    await wait(0);
    expect(document.querySelector('.fixed.inset-0')).toBeNull();
  });

  it('every place that names the cause names the station\'s, not a blocked network', async () => {
    ros.connected = true;                     // it was connected once: the page is open, then the link is lost
    await openTheApp();
    await wait(4000);
    for (const page of [PageType.HOME, PageType.RECORD]) {
      await show(page); // eslint-disable-line no-await-in-loop
      // The card of the page, and the pill beside „Getrennt".
      expect(screen.getAllByText(STATION_LINK_HINT)).toHaveLength(2);
      expect(words()).not.toMatch(/Umgebung läuft nicht|Netzwerk-Anleitung/);
    }
  });

  it('an Orange Pi keeps its own words on the screen that waits', async () => {
    await openTheApp({ at: PI });
    await wait(90000);
    const cover = document.querySelector('.fixed.inset-0');
    expect(cover.textContent).toContain(PI_PORT_BLOCKED_HINT);
    expect(cover.textContent).not.toContain(STATION_LINK_HINT);
  });

  it('an Orange Pi in the same state keeps its own words', async () => {
    ros.connected = true;
    await openTheApp({ at: PI });
    await wait(4000);
    await show(PageType.HOME);
    expect(screen.getAllByText(PI_PORT_BLOCKED_HINT)).toHaveLength(2);
    await show(PageType.RECORD);
    expect(screen.getAllByText(PI_PORT_BLOCKED_HINT)).toHaveLength(1);
    expect(screen.getByText(/Die Umgebung läuft nicht\. Starte sie im Tab „System“/)).toBeInTheDocument();
    expect(words()).not.toContain(STATION_LINK_HINT);
  });
});

describe('an arm that may fall on a hand', () => {
  const PAGES = [PageType.HOME, PageType.RECORD, PageType.TRAINING, PageType.INFERENCE, PageType.EDIT_DATASET, PageType.WORKSHOP,
    PageType.SYSTEM];
  const STUCK = ANSWERS['status: stuck'].body;
  const ALONE = ANSWERS['status: after a stop'].body;
  const warnings = () => screen.queryAllByTestId('arm-warning').map((bar) => bar.textContent);

  it.each([['what cannot be ended', STUCK], ['nobody holds it any more', ALONE]])(
    'is said on every tab, for as long as the station says it: %s', async (_, body) => {
      status = body;
      expect(body.arm.warning).toMatch(/Halte ihn fest/);
      await openTheApp();
      for (const page of PAGES) {
        await show(page); // eslint-disable-line no-await-in-loop
        expect(warnings()).toEqual([body.arm.warning]);
      }
      await pass(60);
      expect(warnings()).toEqual([body.arm.warning]);
      status = { ...body, arm: { ...body.arm, warning: '' } };
      await pass(16);
      expect(warnings()).toEqual([]);
    });

  it('and to whoever is not signed in', async () => {
    status = STUCK;
    await openTheApp({ signedIn: false });
    expect(warnings()).toEqual([STUCK.arm.warning]);
  });

  it('a station that falls silent while its environment ran: the page says it, since nobody else does', async () => {
    status = ANSWERS['status: up, torqued, proxy'].body;
    await openTheApp();
    status = null;
    await pass(15 + SILENT_AFTER_MS / 2000);
    expect(warnings()).toEqual([]);                                     // one late answer is no silence
    await pass(SILENT_AFTER_MS / 1000);
    for (const page of PAGES) {
      await show(page); // eslint-disable-line no-await-in-loop
      expect(warnings()).toEqual([STATION_SILENT_ARM_DE]);
      expect(STATION_SILENT_ARM_DE).toMatch(/Fass ihn nicht an/); // it may still move: nobody is told to hold it
    }
    status = ANSWERS['status: up, torqued, proxy'].body;
    await pass(16);
    expect(warnings()).toEqual([]);
  });

  it('a silent station whose environment did not run says nothing of an arm', async () => {
    status = ANSWERS['status: follower only'].body;
    await openTheApp();
    status = null;
    await pass(60);
    expect(warnings()).toEqual([]);
  });

  it('an Orange Pi never has that bar', async () => {
    status = { ...STUCK, host_kind: undefined };
    await openTheApp({ at: PI });
    expect(warnings()).toEqual([]);
  });
});
