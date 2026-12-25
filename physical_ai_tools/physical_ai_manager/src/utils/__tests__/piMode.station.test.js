// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Station mode (spec C, C4-08b, RC-1 to RC-3): the native app's window is
// http://127.0.0.1:<its own port>, on a PC where the OLD product may serve
// http://localhost/ and http://localhost:8769 at the same time. The marker
// decides which of the hosts a page is, and a marker that did not answer must
// never turn the app's window into the old page. The provider, the shell and the
// robot login are the real ones; the network and the pages are stand-ins.

import React from 'react';
import { act, render, screen } from '@testing-library/react';
import { Provider } from 'react-redux';

import { store } from '../../store/store';
import { setIsLoading, setSession } from '../../features/auth/authSlice';
import { setHeartbeatStatus, setTaskStatus } from '../../features/tasks/taskSlice';
import { signedOut } from '../../features/session/sessionActions';
import { moveToPage } from '../../features/ui/uiSlice';
import { getPiAuthState, resetPiAuthForTests } from '../../features/piAuth/piAuth';
import useRsBridgeStatus from '../../hooks/useRsBridgeStatus';
import PageType from '../../constants/pageType';
import StudentApp from '../../StudentApp';
import { fetchPiMarker, getPiModeSync, PiModeProvider, readHostBlock, rsControlBase, usePiMode } from '../piMode';
import { robotIsRemote, setPageHostnameForTests } from '../robotLocality';

vi.mock('../../pages/HomePage', () => ({ __esModule: true, default: () => <div data-testid="page-home" /> }));
vi.mock('../../pages/RecordPage', () => ({ __esModule: true, default: () => <div data-testid="page-record" /> }));
vi.mock('../../pages/InferencePage', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../pages/TrainingPage', () => ({ __esModule: true, default: () => <div data-testid="page-training" /> }));
vi.mock('../../pages/EditDatasetPage', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../pages/WorkshopPage', () => ({ __esModule: true, default: () => <div data-testid="page-workshop" /> }));
vi.mock('../../pages/SystemPage', () => ({ __esModule: true, default: () => <div data-testid="page-system" /> }));
vi.mock('../../components/LoginForm', () => ({ __esModule: true, default: () => <div data-testid="login" /> }));
vi.mock('../../components/CollisionModal', () => ({ __esModule: true, default: () => null }));
vi.mock('../../hooks/useRosTopicSubscription', () => ({
  useRosTopicSubscription: () => ({ initializeSubscriptions: () => {} }),
}));
vi.mock('../../hooks/useHfTokenSync', () => ({ __esModule: true, default: () => {} }));
vi.mock('../../hooks/useHfUserList', () => ({ useHfUserList: () => ({ reload: () => Promise.resolve([]) }) }));
vi.mock('../../hooks/useMeProfile', () => ({ __esModule: true, useMeProfile: () => ({}), default: () => ({}) }));
const ros = vi.hoisted(() => ({ connected: false, gates: [] }));
vi.mock('../rosConnectionManager', () => ({
  __esModule: true,
  default: {
    setOnConnected: () => {}, disconnect: () => {}, getConnection: () => Promise.resolve({}),
    setConnectGate: (gate) => { if (gate) ros.gates.push(gate); },
    isConnected: () => ros.connected, resetReconnectCounter: () => {},
  },
}));
vi.mock('../../lib/supabaseClient', () => ({
  supabase: { auth: {
    getSession: () => Promise.resolve({ data: { session: null } }),
    onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => {} } } }),
  } },
}));
const toast = vi.hoisted(() => { const t = vi.fn(); t.error = vi.fn(); t.success = vi.fn(); return t; });
vi.mock('react-hot-toast', () => ({ __esModule: true, default: toast }));

const json = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
const html = () => Promise.resolve({
  ok: true, status: 200, json: () => Promise.reject(new SyntaxError('Unexpected token <')),
});
// What a marker request can come to.
const MARKER_ANSWERS = {
  station: () => json({ pi: false, station: 'windows' }),
  'pi of a station': () => json({ pi: true, station: 'windows' }),
  pi: () => json({ pi: true }),
  'neither': () => json({ pi: false }),
  'the page itself': html,
  'a station of a later kind': () => json({ pi: false, station: 'linux' }),
  null: () => json(null),
  'a number': () => json(7),
  404: () => json({}, 404),
  500: () => json({}, 500),
  502: () => json({}, 502),
  401: () => json({}, 401),
  'network error': () => Promise.reject(new TypeError('Failed to fetch')),
  'cut off in the body': () => Promise.resolve({
    ok: true, status: 200, json: () => Promise.reject(new TypeError('network error')),
  }),
  timeout: (signal) => new Promise((_, reject) => {
    signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
  }),
};
const DEFINITE = ['station', 'pi of a station', 'pi', 'neither', 'the page itself', 'a station of a later kind', 'null',
  'a number', '404'];

let marker;                     // the answer's name, or a list of them, one a request
let requests;                   // [seconds since the start, the request]
let begun;
let status;                     // what /api/system/status answers; null: 502
function network() {
  requests = [];
  begun = Date.now();
  global.fetch = vi.fn((url, options = {}) => {
    const path = String(url).split('?')[0];
    requests.push([(Date.now() - begun) / 1000, `${options.method || 'GET'} ${path}`]);
    if (path === '/pi-mode.json') {
      const name = Array.isArray(marker) ? (marker.length > 1 ? marker.shift() : marker[0]) : marker;
      return MARKER_ANSWERS[name](options.signal);
    }
    if (path === '/api/system/status') return status ? json(status) : json({}, 502);
    if (path === '/api/system/roboter-studio/status') return json({ follower_only: true, has_leader: false });
    if (path === '/api/system/auth/state') return json({}, 404);
    // The OLD product on the same PC: its control bridge answers a GET to every page.
    if (path === 'http://localhost:8769/roboter-studio/status') return json({ follower_only: false });
    return json({}, 404);
  });
}
const asked = (part) => requests.filter(([, request]) => request.includes(part));
const wait = async (ms) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); };

function Probe() {
  const { piMode, stationMode, systemHost, piModeResolved, agentReachable } = usePiMode();
  const bridge = useRsBridgeStatus();
  return (
    <output data-testid="probe">
      {JSON.stringify({ piMode, stationMode, systemHost, piModeResolved, agentReachable, leaderOn: bridge.leaderOn })}
    </output>
  );
}
const seen = () => JSON.parse(screen.getByTestId('probe').textContent);

// A page load begins with nothing decided: the module's answer of the test before is taken back by a page of the old Windows.
async function newPageLoad() {
  setPageHostnameForTests('localhost');
  marker = '404';
  network();
  const { unmount } = render(<PiModeProvider><i /></PiModeProvider>);
  await wait(0);
  unmount();
}

beforeEach(async () => {
  vi.useFakeTimers();
  await newPageLoad();
  marker = 'station';
  status = { robot_tier_up: false, host_kind: 'windows' };
  ros.connected = false;
  ros.gates = [];
  toast.error.mockClear();
  resetPiAuthForTests();
  store.dispatch(signedOut());
  store.dispatch(setTaskStatus({ running: false, robotType: '', robotProfile: '', taskType: '', topicReceived: false }));
  store.dispatch(setHeartbeatStatus('disconnected'));
  store.dispatch(moveToPage(PageType.HOME));
  network();
});
afterEach(() => {
  vi.useRealTimers();
  setPageHostnameForTests(null);
});

describe('fetchPiMarker', () => {
  it.each(Object.keys(MARKER_ANSWERS))('%s', async (name) => {
    marker = name;
    const answer = fetchPiMarker();
    await vi.advanceTimersByTimeAsync(4000);
    expect(await answer).toEqual({
      pi: ['pi', 'pi of a station'].includes(name),
      station: ['station', 'pi of a station'].includes(name),
      definite: DEFINITE.includes(name),
    });
  });
});

// C4-12: the station writes the marker's answer into the page it serves, as static.py::with_host does.
let block = null;
function told(text) {
  block = document.createElement('script');
  block.type = 'application/json';
  block.id = 'edubotics-host';
  block.textContent = text;
  document.head.append(block);
}

describe('a page that was told who serves it', () => {
  afterEach(() => { block?.remove(); });
  const STATION_BLOCK = '{"pi": false, "station": "windows"}';
  // The first render and the first effects of its children: nothing is decided later than that.
  const first = [];
  function First() {
    const { piMode, stationMode, systemHost, piModeResolved } = usePiMode();
    React.useEffect(() => {
      first.push({ piMode, stationMode, systemHost, piModeResolved, base: rsControlBase(), pi: getPiModeSync() });
    }); // every render
    return null;
  }
  beforeEach(() => { first.length = 0; });

  it('is the app\'s window from its first picture on and asks for no marker', async () => {
    setPageHostnameForTests('127.0.0.1', '29184');
    marker = 'timeout';
    told(STATION_BLOCK);
    render(<PiModeProvider><First /></PiModeProvider>);
    expect(first[0]).toEqual({ piMode: false, stationMode: true, systemHost: true, piModeResolved: true, base: '/api/system', pi: false });
    await wait(60000);
    expect(asked('/pi-mode.json')).toEqual([]);
    expect(asked('/api/system/status').length).toBeGreaterThan(1);
  });

  it('and is a Pi\'s on any other address, whatever it was told', () => {
    setPageHostnameForTests('192.168.1.50', '29500');
    told(STATION_BLOCK);
    render(<PiModeProvider><First /></PiModeProvider>);
    expect(first[0]).toMatchObject({ piMode: true, stationMode: false, systemHost: true, piModeResolved: true, pi: true });
  });

  it.each([['none', null], ['nothing', ''], ['no JSON', '{'], ['null', 'null'], ['a number', '7'], ['another host', '{"pi": true}'],
    ['a station of a later kind', '{"pi": false, "station": "linux"}']])('a block that says %s: the marker is asked as before', async (_, text) => {
    setPageHostnameForTests('127.0.0.1', '29184');
    if (text !== null) told(text);
    expect(readHostBlock()).toBeNull();
    render(<PiModeProvider><First /></PiModeProvider>);
    expect(first[0].piModeResolved).toBe(false);
    await wait(0);
    expect(asked('/pi-mode.json')).toHaveLength(1);
    expect(first.at(-1)).toMatchObject({ stationMode: true, piModeResolved: true });
  });
});

// RC-1's table. A page of the app has a port of its own; the old Windows window is exactly http://localhost/, whose port the
// browser leaves out. Every other name is a Pi's (or, later, an iPad's at a station).
const STATION = 'station';
const PI = 'pi';
const WINDOWS = 'windows';
const WAITS = 'waits';
const HOSTS = {
  'http://127.0.0.1:5173/': ['127.0.0.1', '5173'],
  'http://localhost:29184/': ['localhost', '29184'],
  'http://localhost/': ['localhost', ''],
  'http://127.0.0.1:80/': ['127.0.0.1', '80'],
  'http://192.168.1.50/': ['192.168.1.50', ''],
  'http://edubotics-07.local/': ['edubotics-07.local', ''],
  'http://192.168.1.50:29500/': ['192.168.1.50', '29500'],
};
const expected = (host, name) => {
  if (!host.includes('localhost') && !host.includes('127.0.0.1')) return PI;
  if (name === 'station') return STATION;
  if (name.startsWith('pi')) return PI;
  if (DEFINITE.includes(name)) return WINDOWS;
  return host.endsWith(':5173/') || host.endsWith(':29184/') ? WAITS : WINDOWS;
};

describe('which host a page is', () => {
  it.each(Object.keys(HOSTS).flatMap((host) => Object.keys(MARKER_ANSWERS).map((name) => [host, name, expected(host, name)])))(
    '%s with the marker „%s“: %s',
    async (host, name, kind) => {
      setPageHostnameForTests(...HOSTS[host]);
      marker = name;
      render(<PiModeProvider><Probe /></PiModeProvider>);
      await wait(4000);
      expect(seen()).toMatchObject({
        piMode: kind === PI, stationMode: kind === STATION, systemHost: kind === PI || kind === STATION,
        piModeResolved: kind !== WAITS,
      });
      await wait(20000);
      expect(getPiModeSync()).toBe(kind === PI);
      expect(robotIsRemote()).toBe(kind === PI);
      expect(asked('/pi-mode.json').length > 1).toBe(kind === WAITS);
      // Whose control bridge: the same origin's for whoever has a System tab, the old window's on the old page alone.
      expect(asked(':8769').length > 0).toBe(kind === WINDOWS);
      expect(asked('/api/system/roboter-studio/status').length > 0).toBe(kind === PI || kind === STATION);
      expect(asked('/api/system/status').length > 0).toBe(kind === PI || kind === STATION);
      expect(rsControlBase()).toBe(kind === PI || kind === STATION ? '/api/system' : 'http://localhost:8769');
    },
  );
});

describe('a marker that does not answer on the app\'s own address', () => {
  it('a timeout on 127.0.0.1:5173 is asked again, later each time, and is never the old Windows page', async () => {
    setPageHostnameForTests('127.0.0.1', '5173');
    marker = 'timeout';
    render(<PiModeProvider><Probe /></PiModeProvider>);
    await wait(120000);
    // 4 s for each, and 1, 2, 4, 8 and then 15 s between them.
    expect(asked('/pi-mode.json').map(([at]) => at)).toEqual([0, 5, 11, 19, 31, 50, 69, 88, 107]);
    expect(seen()).toMatchObject({ piMode: false, stationMode: false, systemHost: false, piModeResolved: false });
    expect(requests.filter(([, request]) => !request.includes('/pi-mode.json'))).toEqual([]);
  });

  it('the marker that comes late makes it the app\'s window, with nothing asked of the old product before', async () => {
    setPageHostnameForTests('127.0.0.1', '5173');
    marker = ['network error', '500', 'cut off in the body', 'station'];
    render(<PiModeProvider><Probe /></PiModeProvider>);
    await wait(6999);
    expect(seen().piModeResolved).toBe(false);
    await wait(1);
    expect(seen()).toMatchObject({ stationMode: true, piModeResolved: true, agentReachable: true, leaderOn: false });
    await wait(60000);
    expect(asked('/pi-mode.json')).toHaveLength(4);
    expect(asked(':8769')).toEqual([]);
  });

  it('a 404 there is an answer: today\'s page at once', async () => {
    setPageHostnameForTests('127.0.0.1', '5173');
    marker = '404';
    render(<PiModeProvider><Probe /></PiModeProvider>);
    await wait(0);
    expect(seen()).toMatchObject({ systemHost: false, piModeResolved: true });
  });

  it.each([['between two requests', 'network error', 500], ['in the middle of one', 'timeout', 2000]])(
    'a window that is closed %s asks no more', async (_, answer, after) => {
    setPageHostnameForTests('127.0.0.1', '5173');
    marker = answer;
    const { unmount } = render(<PiModeProvider><Probe /></PiModeProvider>);
    await wait(after);
    unmount();
    await wait(60000);
    expect(asked('/pi-mode.json')).toHaveLength(1);
  });
});

// ── the shell (RC-2, RC-3) ───────────────────────────────────────────────────

async function openTheApp(host = ['127.0.0.1', '5173']) {
  setPageHostnameForTests(...host);
  render(<Provider store={store}><PiModeProvider><StudentApp /></PiModeProvider></Provider>);
  await wait(100);
}
const tab = (name) => screen.queryByTitle(name);

describe('the app\'s window', () => {
  it('a station marker on a loopback page shows the System tab and starts no robot login', async () => {
    await openTheApp();
    expect(tab('System')).toBeInTheDocument();
    expect(screen.getByTestId('login')).toBeInTheDocument();
    act(() => { tab('System').click(); });
    expect(screen.getByTestId('page-system')).toBeInTheDocument();
    expect(screen.queryByTestId('login')).toBeNull();
    await wait(60000);
    expect(getPiAuthState().phase).toBe('off');
    expect(ros.gates).toEqual([]);
    expect(asked('/api/system/auth')).toEqual([]);
    expect(robotIsRemote()).toBe(false);
  });

  // C4-12, RC-8: the host's X, taken by the page on whichever screen it is.
  const press = async () => {
    const event = new CustomEvent('edubotics:close-requested', { cancelable: true });
    await act(async () => { window.dispatchEvent(event); await vi.advanceTimersByTimeAsync(0); });
    return event.defaultPrevented;
  };

  it('takes the X, before any login too', async () => {
    status = { robot_tier_up: true, environment: 'up', host_kind: 'windows', arm: { torqued: true } };
    ros.connected = true;
    await openTheApp();
    expect(screen.getByTestId('login')).toBeInTheDocument();
    expect(await press()).toBe(true);
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Achtung: Der Arm kann weich werden');
  });

  it.each([['an Orange Pi', 'pi', ['192.168.1.50', '']], ['today\'s Windows page', 'the page itself', ['localhost', '']],
    ['a page that does not know yet', 'timeout', ['127.0.0.1', '5173']]])('%s has no X of its own', async (_, answer, host) => {
    marker = answer;
    await openTheApp(host);
    expect(await press()).toBe(false);
  });

  it('every other tab still wants the student\'s own login', async () => {
    await openTheApp();
    act(() => { tab('Training').click(); });
    expect(screen.getByTestId('login')).toBeInTheDocument();
    expect(screen.queryByTestId('page-training')).toBeNull();
  });

  it('today\'s Windows page keeps its tabs: no System', async () => {
    marker = 'the page itself';
    await openTheApp(['localhost', '']);
    expect(tab('System')).toBeNull();
    expect(tab('Aufnahme')).toBeInTheDocument();
  });

  it('while the marker is out, neither a tab nor a login of the wrong host is shown', async () => {
    marker = 'timeout';
    await openTheApp();
    expect(screen.getByText('System wird gestartet...')).toBeInTheDocument();
    expect(tab('Start')).toBeNull();
    expect(screen.queryByTestId('login')).toBeNull();
  });

  describe('a tab that needs the robot, before its environment runs', () => {
    const signIn = () => act(() => {
      store.dispatch(setSession({ access_token: 't', user: { id: 'u', email: 'max@schule.example' } }));
      store.dispatch(setIsLoading(false));
    });

    it('says where it is started, not that it is being connected', async () => {
      await openTheApp();
      signIn();
      act(() => { tab('Aufnahme').click(); });
      expect(toast.error).toHaveBeenCalledWith('Die Roboter-Umgebung läuft nicht. Starte sie im Tab „System“.', { duration: 4000 });
      expect(screen.getByTestId('page-home')).toBeInTheDocument();
    });

    it('nor that it does not run, before the station has said so', async () => {
      status = new Promise(() => {});
      await openTheApp();
      signIn();
      act(() => { tab('Aufnahme').click(); });
      expect(toast.error).toHaveBeenCalledWith(expect.stringMatching(/wird hergestellt/), { duration: 4000 });
    });

    it('and that it is being connected once it runs', async () => {
      status = { robot_tier_up: true, host_kind: 'windows' };
      ros.connected = true;
      await openTheApp();
      signIn();
      act(() => { tab('Aufnahme').click(); });
      expect(toast.error).toHaveBeenCalledWith(expect.stringMatching(/wird hergestellt/), { duration: 4000 });
    });

    it('the old hosts keep their one sentence', async () => {
      marker = 'pi';
      await openTheApp(['192.168.1.50', '']);
      signIn();
      act(() => { tab('Aufnahme').click(); });
      expect(toast.error).toHaveBeenCalledWith(expect.stringMatching(/wird hergestellt/), { duration: 4000 });
    });
  });
});
