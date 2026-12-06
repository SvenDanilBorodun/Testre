// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The Start page's contract, after the „Lagebericht" rebuild.
//
// WHAT HAPPENED TO THE OLD SUITE. It pinned the hero's „Aufnahme starten"
// button against `capabilities.recordable`, so that a student on a
// follower-only rig could not slip into the (hidden) Aufnahme tab through it.
// That button no longer exists: the page reports and does not dispatch, and
// navigation is the rail's job. The invariant is NOT dropped — it is now
// satisfied structurally, and the first block below asserts exactly that, on
// the same four capability fixtures the old suite used. The tab-level gate it
// backed up lives in utils/navGating (`isCapabilityVisible`) with its own
// tests.
//
// The rest of the file pins the reason the page was rebuilt: every value is
// real or absent. Unknown renders „—", never 0, never green, and never the
// SPA's own package version dressed up as the product's.

import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { configureStore } from '@reduxjs/toolkit';
import { Provider } from 'react-redux';

import tasksReducer, { setTaskStatus, setHeartbeatStatus } from '../../features/tasks/taskSlice';
import authReducer, { setProfile, setSession } from '../../features/auth/authSlice';
import rosReducer from '../../features/ros/rosSlice';
import uiReducer from '../../features/ui/uiSlice';
import workshopReducer from '../../features/workshop/workshopSlice';
import hfTokenReducer, {
  accountLoaded,
  robotStateReceived,
} from '../../features/hfToken/hfTokenSlice';
import { HF_TOKEN_COPY } from '../../features/hfToken/hfTokenCopy';
import HomePage from '../HomePage';
import { STREAM_RECONNECTING_DE } from '../../constants/streamConfig';
import { installFakeMjpegFetch } from '../../hooks/__tests__/fakeMjpegFetch';
import { RECONNECT_NOTICE_MS } from '../../utils/mjpegStream';

// three.js has no WebGL in jsdom, and the twin has its own suite. The hero
// lazy-loads it, so this stub also keeps the lazy boundary honest.
vi.mock('../../components/UrdfTwin', () => ({
  __esModule: true,
  default: () => <div data-testid="urdf-twin" />,
}));

// The joint-liveness probe is a rosbridge subscription with its own contract;
// HomePage's job is to own it once and hand the same value to both surfaces.
let mockJointsLive = null;
vi.mock('../../hooks/useJointLiveness', () => ({
  __esModule: true,
  default: () => mockJointsLive,
}));

// The two ROS calls the Startseite makes. Both read a value that ONLY another
// page populates in Redux, so the page asks for itself — see the note at the
// top of HealthCard.jsx. The topic list is asked ONCE for the page and shared
// by the Health-Check and the hero (hooks/useRobotImageTopics, 2.41.9).
let mockCalibrationResult = null;
let mockCalibrationThrows = false;
let mockTopicListResult = null;
let mockTopicListCalls = 0;
// When non-empty, the next answers in order (null = the call throws).
let mockTopicListAnswers = [];
// NAMED export, mirroring the real module. A `default:` mock here compiled
// fine under vitest and let a broken production import ship — the bundler
// caught it, the suite did not. Mock the shape that exists.
vi.mock('../../hooks/useRosServiceCaller', () => ({
  __esModule: true,
  useRosServiceCaller: () => ({
    getCalibrationStatus: () => (mockCalibrationThrows
      ? Promise.reject(new Error('kein Dienst'))
      : Promise.resolve(mockCalibrationResult)),
    getImageTopicList: () => {
      mockTopicListCalls += 1;
      const answer = mockTopicListAnswers.length ? mockTopicListAnswers.shift() : mockTopicListResult;
      return answer
        ? Promise.resolve(answer)
        : Promise.reject(new Error('kein Dienst'));
    },
  }),
}));

// Cloud reads for „Deine Arbeit". Default: everything fails, which is the
// state that must render „—" rather than „0".
let mockDatasets = null;
let mockTrainings = null;
let mockWorkflows = null;
let mockQuota = null;
const reject = () => Promise.reject(new Error('offline'));
vi.mock('../../services/datasetsApi', () => ({
  __esModule: true,
  listDatasets: () => (mockDatasets ? Promise.resolve(mockDatasets) : reject()),
}));
vi.mock('../../services/workflowApi', () => ({
  __esModule: true,
  listWorkflows: () => (mockWorkflows ? Promise.resolve(mockWorkflows) : reject()),
}));
vi.mock('../../services/cloudTrainingApi', () => ({
  __esModule: true,
  getTrainingJobs: () => (mockTrainings ? Promise.resolve(mockTrainings) : reject()),
  getQuota: () => (mockQuota ? Promise.resolve(mockQuota) : reject()),
}));

function makeStore({ withHfToken = false } = {}) {
  return configureStore({
    reducer: {
      tasks: tasksReducer, auth: authReducer, ros: rosReducer, ui: uiReducer,
      // ActivationCard refuses to move the arm while a Roboter-Studio program
      // runs, so the page now reads this slice too.
      workshop: workshopReducer,
      // The token card reads its slice through tolerant selectors, so the
      // default store (like every other page test's) has none: the card must
      // render, as „unknown", without it.
      ...(withHfToken ? { hfToken: hfTokenReducer } : {}),
    },
  });
}

// setTaskStatus adopts only COMPLETE six-boolean manifests, so fixtures must
// ship the whole server-contract key set — an incomplete one is IGNORED and
// the page behaves as if capabilities were unknown.
function fullCaps(overrides = {}) {
  return {
    recordable: true, editable: true, trainable: true,
    inferable: true, roboter_studio: true, has_leader: true,
    ...overrides,
  };
}

function renderHome({
  caps = fullCaps(), connected = true, status = {}, profile = null, withHfToken = false, hfActions = [],
} = {}) {
  const store = makeStore({ withHfToken });
  store.dispatch(setHeartbeatStatus(connected ? 'connected' : 'disconnected'));
  store.dispatch(setTaskStatus({ robotType: 'omx_f', capabilities: caps, ...status }));
  if (profile) store.dispatch(setProfile(profile));
  hfActions.forEach((a) => store.dispatch(a));
  render(<Provider store={store}><HomePage /></Provider>);
  return store;
}

beforeEach(() => {
  mockJointsLive = null;
  mockCalibrationResult = null;
  mockCalibrationThrows = false;
  mockTopicListResult = null;
  mockTopicListCalls = 0;
  mockTopicListAnswers = [];
  mockDatasets = null;
  mockTrainings = null;
  mockWorkflows = null;
  mockQuota = null;
  try { localStorage.clear(); } catch { /* jsdom always has it */ }
});

// ── the old suite's invariant, kept ────────────────────────────────────────

describe('HomePage — no recording entry point, on any profile', () => {
  const cases = [
    ['omx_full (recordable true)', fullCaps()],
    ['omx_follower (recordable false)', fullCaps({ recordable: false, has_leader: false })],
    ['unknown capabilities (null)', null],
    ['a PARTIAL manifest, which is never adopted', { recordable: false }],
  ];

  it.each(cases)('offers no „Aufnahme starten" control on %s', (_label, caps) => {
    renderHome({ caps });
    // The gate the old suite protected is now structural: there is nothing to
    // gate. A future hero CTA would fail here and would have to be re-argued
    // against `capabilities.recordable`, which is the point of keeping this.
    expect(screen.queryByRole('button', { name: /Aufnahme starten/ })).toBeNull();
    expect(screen.queryByText(/Aufnahme starten/)).toBeNull();
  });
});

describe('HomePage — the activation button, on every profile', () => {
  // The page documents having no CTA, and the block above pins that. This
  // button is not that: it navigates nowhere and is gated on NO capability.
  // Bringing the environment up no longer moves the arm — nothing else in the
  // product can start it — so a rig where this button were hidden would be a
  // rig a student cannot use. It must therefore render on all four fixtures,
  // including the ones where `recordable` is false.
  const cases = [
    ['omx_full', fullCaps()],
    ['omx_follower (recordable false)', fullCaps({ recordable: false, has_leader: false })],
    ['unknown capabilities (null)', null],
    ['a PARTIAL manifest, which is never adopted', { recordable: false }],
  ];

  it.each(cases)('offers „Roboter aktivieren" on %s', (_label, caps) => {
    renderHome({ caps });
    expect(screen.getByRole('button', { name: 'Roboter aktivieren' }))
      .toBeInTheDocument();
  });

  it('says what will happen before it happens', () => {
    renderHome({});
    expect(screen.getByText(/Beim Start bewegt sich nichts/)).toBeInTheDocument();
  });

  it('is not offered when the bridge is down', () => {
    renderHome({ connected: false });
    expect(screen.getByRole('button', { name: 'Roboter aktivieren' })).toBeDisabled();
  });
});

// ── the second control: the student's own Hugging-Face token ───────────────

describe('HomePage — the Hugging-Face-Token card', () => {
  // Like „Roboter aktivieren" it navigates nowhere and is gated on no
  // capability: every profile needs a namespace to upload to. The „Aufnahme
  // starten" fence above stays, and this card adds no recording entry point.
  const cases = [
    ['omx_full', fullCaps()],
    ['omx_follower (recordable false)', fullCaps({ recordable: false, has_leader: false })],
    ['unknown capabilities (null)', null],
    ['a PARTIAL manifest, which is never adopted', { recordable: false }],
  ];

  it.each(cases)('is on the page on %s, next to the activation button', (_label, caps) => {
    renderHome({ caps });
    expect(screen.getByText(HF_TOKEN_COPY['card.title'])).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Roboter aktivieren' })).toBeInTheDocument();
  });

  it('renders as „unknown" in a store with no hfToken slice, and offers no recording entry point', () => {
    renderHome({});
    expect(screen.getByText(HF_TOKEN_COPY['card.unknown'])).toBeInTheDocument();
    expect(screen.queryByText(/Aufnahme starten/)).toBeNull();
  });

  it('sits directly after the activation card, before the Health-Check', () => {
    renderHome({});
    const text = document.body.textContent;
    const activation = text.indexOf('Roboter aktivieren');
    const token = text.indexOf(HF_TOKEN_COPY['card.title']);
    const health = text.indexOf('Roboter-Zustand');
    expect(activation).toBeGreaterThanOrEqual(0);
    expect(token).toBeGreaterThan(activation);
    expect(health).toBeGreaterThan(token);
  });

  it('asks for a token when the account has none: the steps, a password field and „Token speichern"', () => {
    renderHome({ withHfToken: true, hfActions: [accountLoaded({ status: 'none' })] });
    expect(screen.getByText(HF_TOKEN_COPY['card.none.body'])).toBeInTheDocument();
    expect(screen.getByLabelText(HF_TOKEN_COPY['card.input.aria'])).toHaveAttribute('type', 'password');
    expect(screen.getByRole('button', { name: HF_TOKEN_COPY['card.save'] })).toBeDisabled();
  });

  it('shows who the token connects, and that the robot holds it, once both agree', () => {
    renderHome({
      withHfToken: true,
      hfActions: [
        accountLoaded({
          status: 'stored', hfUsername: 'anna', hint: 'hf_…aaaa', fp: 'c1770a7966b0771e', role: 'write',
          validatedAt: '2026-10-03T10:05:00Z',
        }),
        robotStateReceived(
          { v: 1, seq: 1, accepts: true, present: true, fp: 'c1770a7966b0771e', busy: false },
          1,
        ),
      ],
    });
    expect(screen.getByText('anna')).toBeInTheDocument();
    expect(screen.getByText(HF_TOKEN_COPY['card.pill.active'])).toBeInTheDocument();
  });

  it('is not on the page in cloud-only mode, where there is no robot to give a token to', () => {
    const before = window.location.href;
    window.history.pushState({}, '', '/?cloud=1');
    try {
      renderHome({ withHfToken: true, hfActions: [accountLoaded({ status: 'none' })] });
      expect(screen.queryByText(HF_TOKEN_COPY['card.title'])).toBeNull();
      expect(screen.queryByRole('button', { name: 'Roboter aktivieren' })).toBeNull();
    } finally {
      window.history.pushState({}, '', before);
    }
  });
});

// ── identity ───────────────────────────────────────────────────────────────

describe('HomePage — the robot names itself in German', () => {
  it('shows display_de from the capability manifest', () => {
    renderHome({ caps: fullCaps({ display_de: 'V1 – Roboter Studio' }) });
    expect(screen.getByText('V1 – Roboter Studio')).toBeInTheDocument();
  });

  it('renders help_de under the name when the server sent one', () => {
    renderHome({
      caps: fullCaps({
        display_de: 'OMX – Voll',
        help_de: 'Beide Arme: mit dem Leader-Arm führst du.',
      }),
    });
    expect(screen.getByText(/Beide Arme: mit dem Leader-Arm führst du\./))
      .toBeInTheDocument();
  });

  it('falls back to the profile id on an older server image', () => {
    // Not pretty, but true — and it is what the page showed before the key
    // existed, so an un-updated rig is no worse off.
    renderHome({ caps: fullCaps(), status: { robotProfile: 'v1_studio' } });
    // Twice on purpose in this fallback case: once as the hero's name, once in
    // the footer, where the profile id is a permanent diagnostic a support call
    // can quote. With `display_de` present the two differ, which is the point.
    expect(screen.getAllByText('v1_studio').length).toBeGreaterThan(0);
  });

  it('says the robot is being detected rather than showing an empty heading', () => {
    const store = makeStore();
    store.dispatch(setHeartbeatStatus('connected'));
    render(<Provider store={store}><HomePage /></Provider>);
    expect(screen.getByText('Roboter wird erkannt …')).toBeInTheDocument();
  });
});

// ── the hero's camera (2.41.9) ─────────────────────────────────────────────

describe('HomePage — the hero\'s camera', () => {
  let fake;
  beforeEach(() => { fake = installFakeMjpegFetch(); });
  afterEach(() => { fake.restore(); vi.useRealTimers(); });

  it('a fresh Startseite offers the camera once the robot answers with a scene topic', async () => {
    // `state.ros.imageTopicList` is written only by the Aufnahme / Inferenz
    // grid, so on a fresh session the hero read [] and said „Keine Kamera
    // erkannt" until the student had opened one of those pages.
    mockTopicListResult = { success: true, image_topic_list: ['/gripper/image_raw', '/scene/image_raw'] };
    const { getState } = renderHome({ caps: fullCaps({ camera_roles: ['gripper', 'scene'] }) });
    expect(getState().ros.imageTopicList).toEqual([]);
    const camera = screen.getByRole('button', { name: 'Kamera' });
    expect(camera).toBeDisabled(); // unknown until the robot answers
    await waitFor(() => expect(screen.getByRole('button', { name: 'Kamera' })).toBeEnabled());
    // ONE question for the whole page: the Health-Check counts the same answer.
    expect(await screen.findByText('2 von 2')).toBeInTheDocument();
    expect(mockTopicListCalls).toBe(1);
    // ... and the page hands nothing to the Aufnahme tab's Redux list.
    expect(getState().ros.imageTopicList).toEqual([]);
  });

  it('until the robot answers, the Kamera key says it is searching, not that there is no camera', async () => {
    mockTopicListAnswers = [null];
    renderHome({});
    // The first ask fails: still searching (a retry is on its way), never „Keine Kamera erkannt".
    await waitFor(() => expect(mockTopicListCalls).toBe(1));
    expect(screen.getByRole('button', { name: 'Kamera' })).toHaveAttribute('title', 'Kamera wird gesucht …');
    expect(screen.queryByTitle('Keine Kamera erkannt')).toBeNull();
  });

  it('a failed ask is retried after 2 s and 5 s, then given up until the next connection', async () => {
    // Only setTimeout: the header's HeartbeatStatus interval must keep the page connected.
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    renderHome({});
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(mockTopicListCalls).toBe(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(1999); });
    expect(mockTopicListCalls).toBe(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(mockTopicListCalls).toBe(2);
    await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
    expect(mockTopicListCalls).toBe(3);
    await act(async () => { await vi.advanceTimersByTimeAsync(120000); });
    expect(mockTopicListCalls).toBe(3);
    // Given up: unknown stays „—" in the Health-Check, and the key no longer claims to search.
    expect(screen.getByRole('button', { name: 'Kamera' })).toHaveAttribute('title', 'Keine Kamera erkannt');
    const row = screen.getAllByRole('listitem').find((li) => li.textContent.includes('Kameras'));
    expect(row).toHaveTextContent('—');
  });

  it('a retry that succeeds offers the camera; „success: false" counts as a failed ask', async () => {
    // Only setTimeout: the header's HeartbeatStatus interval must keep the page connected.
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    mockTopicListAnswers = [{ success: false, message: 'noch nicht bereit' }];
    mockTopicListResult = { success: true, image_topic_list: ['/scene/image_raw'] };
    renderHome({});
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(screen.getByRole('button', { name: 'Kamera' })).toBeDisabled();
    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
    expect(mockTopicListCalls).toBe(2);
    expect(screen.getByRole('button', { name: 'Kamera' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Kamera' })).toHaveAttribute('title', 'Livebild der Kamera zeigen');
  });

  it('a successful answer is never asked again (not polled)', async () => {
    // Only setTimeout: the header's HeartbeatStatus interval must keep the page connected.
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    mockTopicListResult = { success: true, image_topic_list: [] };
    renderHome({});
    await act(async () => { await vi.advanceTimersByTimeAsync(120000); });
    expect(mockTopicListCalls).toBe(1);
    // Answered, and no camera: now it may say so.
    expect(screen.getByRole('button', { name: 'Kamera' })).toHaveAttribute('title', 'Keine Kamera erkannt');
  });

  it('without an answer the camera stays unavailable and the Health-Check says „—"', async () => {
    renderHome({});
    await waitFor(() => expect(mockTopicListCalls).toBe(1));
    expect(screen.getByRole('button', { name: 'Kamera' })).toBeDisabled();
    const row = screen.getAllByRole('listitem').find((li) => li.textContent.includes('Kameras'));
    expect(row).toHaveTextContent('—');
  });

  it('streams the scene camera through the reader and says when it reconnects', async () => {
    mockTopicListResult = { success: true, image_topic_list: ['/scene/image_raw/compressed'] };
    renderHome({});
    await waitFor(() => expect(screen.getByRole('button', { name: 'Kamera' })).toBeEnabled());
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: 'Kamera' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    const img = screen.getByRole('img', { name: /Livebild der Kamera/ });
    expect(img.hasAttribute('src')).toBe(false);
    expect(fake.requests).toHaveLength(1);
    expect(fake.requests[0].url).toMatch(/^\/video\/stream\?quality=\d+&type=ros_compressed&default_transport=compressed&topic=\/scene\/image_raw&t=\d+-0$/);
    fake.pushFrames(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(img.getAttribute('src')).toMatch(/^blob:/);
    expect(screen.getByText('Kamerabild')).toBeInTheDocument();
    fake.end();
    await act(async () => { await vi.advanceTimersByTimeAsync(RECONNECT_NOTICE_MS); });
    expect(screen.getByText(STREAM_RECONNECTING_DE)).toBeInTheDocument();
    fake.pushFrames(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(screen.queryByText(STREAM_RECONNECTING_DE)).toBeNull();
  });
});

// ── the version that used to be wrong ──────────────────────────────────────

describe('HomePage — version', () => {
  it('never prints the SPA package version as the product version', () => {
    // The old page rendered „EduBotics v0.9.0" twice while the product was at
    // 2.17.0. Without a `?_v=` release the honest answer is to say nothing.
    renderHome({});
    expect(screen.queryByText(/0\.9\.0/)).toBeNull();
    expect(screen.queryByText(/EduBotics v/)).toBeNull();
  });
});

// ── health ─────────────────────────────────────────────────────────────────

describe('HomePage — Roboter-Zustand', () => {
  it('is „Nicht bereit" with a German remedy when the bridge is down', async () => {
    renderHome({ connected: false });
    expect(screen.getByText('Nicht bereit')).toBeInTheDocument();
    expect(screen.getByText('Kein Kontakt zum Roboter')).toBeInTheDocument();
    expect(screen.getByText(/Umgebung starten/)).toBeInTheDocument();
  });

  it('is „Alles bereit" only once every row has actually answered', async () => {
    mockJointsLive = true;
    mockCalibrationResult = {
      has_scene_intrinsics: true, has_scene_handeye: true, has_table_plane: true,
    };
    mockTopicListResult = {
      success: true,
      image_topic_list: ['/gripper/image_raw/compressed', '/scene/image_raw/compressed'],
    };
    renderHome({ caps: fullCaps({ camera_roles: ['gripper', 'scene'] }) });

    expect(await screen.findByText('Alles bereit')).toBeInTheDocument();
    expect(screen.getByText('2 von 2')).toBeInTheDocument();
    expect(screen.getByText('vollständig')).toBeInTheDocument();
  });

  it('shows „—" for cameras until the service answers, never „keine erkannt"', async () => {
    // `state.ros.imageTopicList` is populated ONLY by ImageGrid on the Aufnahme
    // tab and starts as [], which is indistinguishable from "asked, and there
    // are none". Reading it here reported „keine erkannt" on every fresh
    // session — a claim about the rig from an initial value.
    mockJointsLive = true;
    renderHome({});
    await screen.findByText('Kameras');
    const row = screen.getAllByRole('listitem')
      .find((li) => li.textContent.includes('Kameras'));
    expect(row).toHaveTextContent('—');
    expect(screen.queryByText('keine erkannt')).toBeNull();
  });

  it('shows „—" for calibration while /calibration/status has not answered', async () => {
    // The bug this exists for: the Redux calibration flags are hydrated only by
    // Roboter Studio's calibration panel, so reading them here would report
    // „0 von 3" about a rig nobody asked.
    mockJointsLive = true;
    mockCalibrationThrows = true;
    renderHome({});
    await screen.findByText('Kalibrierung');
    const row = screen.getAllByRole('listitem')
      .find((li) => li.textContent.includes('Kalibrierung'));
    expect(row).toHaveTextContent('—');
    expect(screen.queryByText('0 von 3')).toBeNull();
  });

  it('surfaces a server [FEHLER], which the page never used to render', async () => {
    renderHome({ status: { error: '[FEHLER] Kamera nicht gefunden' } });
    expect(await screen.findByText('Der Roboter meldet einen Fehler')).toBeInTheDocument();
    // The severity prefix drives the dot; the student reads the sentence.
    expect(screen.getByText('Kamera nicht gefunden')).toBeInTheDocument();
  });
});

// ── work ───────────────────────────────────────────────────────────────────

describe('HomePage — Deine Arbeit', () => {
  it('renders „—" when the cloud could not be asked, never „0"', async () => {
    renderHome({});
    await screen.findByText('Aufnahmen');
    // A network failure is not an empty portfolio, and the empty-state sentence
    // must not fire on unknown counts either.
    const dashes = screen.getAllByText('—');
    expect(dashes.length).toBeGreaterThan(0);
    expect(screen.queryByText(/Noch nichts aufgenommen/)).toBeNull();
  });

  it('labels the hours and models as the group\'s when the student is in one', async () => {
    // `/trainings/list` returns the group's rows and the quota answers the
    // group account's hours; both numbers are correct, and presenting them
    // unlabelled as personal would be the lie.
    renderHome({
      profile: {
        role: 'student', username: 'anna', full_name: 'Anna Müller',
        classroom_id: 'c1', workgroup_id: 'g1', workgroup_name: 'Rot',
        training_credits: 10,
      },
    });
    expect(await screen.findByText('Stunden der Gruppe')).toBeInTheDocument();
    expect(screen.getByText('Training und Stunden teilst du mit der Gruppe Rot'))
      .toBeInTheDocument();
    expect(screen.getByText('in der Gruppe')).toBeInTheDocument();
  });

  // „Deine Arbeit" asks the cloud only with a session token.
  const signIn = (store) => act(() => {
    store.dispatch(setSession({ access_token: 'jwt', user: { id: 'u1', email: 'a@b.c' } }));
  });

  it('shows the free training hours and the reserved ones (credit system v2)', async () => {
    mockQuota = { account: 'student', hours_free: 4, hours_reserved: 2, hours_spent: 1 };
    signIn(renderHome({}));
    expect(await screen.findByText('2 Stunden reserviert')).toBeInTheDocument();
    expect(screen.getByText('Trainingsstunden')).toBeInTheDocument();
    expect(screen.getByText('4')).toBeInTheDocument();
  });

  it('one reserved hour reads „1 Stunde reserviert"', async () => {
    mockQuota = { account: 'student', hours_free: 0, hours_reserved: 1, hours_spent: 0 };
    signIn(renderHome({}));
    expect(await screen.findByText('1 Stunde reserviert')).toBeInTheDocument();
  });

  it('no reserved hours read „frei", and the card never says Credit', async () => {
    mockQuota = { account: 'student', hours_free: 3, hours_reserved: 0, hours_spent: 0 };
    signIn(renderHome({}));
    expect(await screen.findByText('3')).toBeInTheDocument();
    expect(screen.getByText('Trainingsstunden')).toBeInTheDocument();
    expect(screen.getByText('frei')).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/Credit|Guthaben/);
  });

  it('greets the student by first name', () => {
    renderHome({
      profile: {
        role: 'student', username: 'anna', full_name: 'Anna Müller',
        classroom_id: 'c1', training_credits: 0,
      },
    });
    expect(screen.getByText(/, Anna\./)).toBeInTheDocument();
  });
});
