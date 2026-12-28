// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// A session can end without „Abmelden": the refresh token was revoked, or a
// second tab signed out. Whoever signs in next in the same page must not find
// the previous student's recording form, Benutzer-ID or program; the same
// student coming back, and a token refresh, must lose nothing.
// StudentApp is rendered for real over the app's own store; Supabase's auth
// events are fired by the test, the pages and the robot plumbing are stubs.

import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { Provider } from 'react-redux';

import { store } from '../../store/store';
import { setHeartbeatStatus, setTaskInfo, setTaskStatus } from '../../features/tasks/taskSlice';
import { leaveWork, setUnsavedBlocklyJson, setUnsavedOnPage } from '../../features/workshop/workshopSlice';
import { moveToPage } from '../../features/ui/uiSlice';
import PageType from '../../constants/pageType';
import TaskPhase from '../../constants/taskPhases';
import { signedOut } from '../../features/session/sessionActions';
import StudentApp from '../../StudentApp';
import { LOGOUT_UNSAVED_DE, signOutStudent } from '../signOut';

const h = vi.hoisted(() => ({
  fire: null,
  bootSession: null,
  homeMounts: 0,
  endCloud: vi.fn(),
  clearRobotToken: vi.fn(() => Promise.resolve(true)),
  getConnection: vi.fn(() => Promise.resolve({})),
  authSignOut: vi.fn(() => Promise.resolve({ error: null })),
}));

vi.mock('../../pages/HomePage', async () => {
  const { useEffect } = await vi.importActual('react');
  function HomePage() {
    useEffect(() => { h.homeMounts += 1; }, []);
    return <div data-testid="page-home" />;
  }
  return { __esModule: true, default: HomePage };
});
vi.mock('../../pages/RecordPage', () => ({ __esModule: true, default: () => <div data-testid="page-record" /> }));
vi.mock('../../pages/InferencePage', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../pages/TrainingPage', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../pages/EditDatasetPage', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../pages/WorkshopPage', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../pages/SystemPage', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../components/StartupGate', () => ({ __esModule: true, default: ({ children }) => children }));
vi.mock('../../components/PiUpdateGate', () => ({ __esModule: true, default: () => null }));
vi.mock('../../components/CollisionModal', () => ({ __esModule: true, default: () => null }));
vi.mock('../../components/LoginForm', () => ({ __esModule: true, default: () => <div data-testid="login" /> }));
vi.mock('../../hooks/useRosTopicSubscription', () => ({
  useRosTopicSubscription: () => ({ initializeSubscriptions: () => {} }),
}));
vi.mock('../../hooks/useHfUserList', () => ({ useHfUserList: () => ({ reload: () => Promise.resolve([]) }) }));
vi.mock('../../hooks/useHeartbeatWatchdog', () => ({ useHeartbeatWatchdog: () => {} }));
vi.mock('../../hooks/useMeProfile', () => ({ __esModule: true, useMeProfile: () => ({}), default: () => ({}) }));
vi.mock('../../utils/rosConnectionManager', () => ({
  __esModule: true,
  default: {
    setOnConnected: () => {}, disconnect: () => {}, setConnectGate: () => {}, getConnection: h.getConnection,
  },
}));
vi.mock('../../features/hfToken/robotChannel', async (importOriginal) => ({
  ...(await importOriginal()),
  clearRobotHfToken: h.clearRobotToken,
}));
vi.mock('../../features/cloudInference/controller', async (importOriginal) => ({
  ...(await importOriginal()),
  endCloudInferenceOnLogout: h.endCloud,
}));
vi.mock('../../lib/supabaseClient', () => ({
  supabase: {
    auth: {
      getSession: () => Promise.resolve({ data: { session: h.bootSession } }),
      signOut: h.authSignOut,
      onAuthStateChange: (callback) => {
        h.fire = callback;
        return { data: { subscription: { unsubscribe: () => {} } } };
      },
    },
  },
}));

const sessionOf = (name, token = `token-${name}`) => ({
  access_token: token,
  user: { id: `id-${name}`, email: `${name}@edubotics.local` },
});

/** Student „anna" is signed in and has filled the form and the editor. */
async function mountWithAnnaSignedIn() {
  h.bootSession = sessionOf('anna');
  render(<Provider store={store}><StudentApp /></Provider>);
  await screen.findByTestId('page-home');
  act(() => { h.fire('INITIAL_SESSION', sessionOf('anna')); });
  act(() => {
    store.dispatch(setTaskInfo({
      ...store.getState().tasks.taskInfo, taskName: 'Annas Becher', userId: 'anna-hf',
    }));
    store.dispatch(setUnsavedBlocklyJson({ blocks: 'annas program' }));
  });
}

const held = () => ({
  taskName: store.getState().tasks.taskInfo.taskName,
  userId: store.getState().tasks.taskInfo.userId,
  stored: window.localStorage.getItem('edubotics_userId'),
  program: store.getState().workshop.unsavedBlocklyJson,
});
const ANNAS = {
  taskName: 'Annas Becher',
  userId: 'anna-hf',
  stored: 'anna-hf',
  program: { blocks: 'annas program' },
};
const NOTHING = { taskName: '', userId: undefined, stored: null, program: null };

beforeEach(() => {
  store.dispatch(signedOut());
  store.dispatch(setTaskStatus({ running: false, phase: TaskPhase.READY, taskType: '' }));
  store.dispatch(moveToPage(PageType.HOME));
  window.localStorage.clear();
  h.homeMounts = 0;
  vi.clearAllMocks();
});

describe('a session that ended by itself, then a different student', () => {
  it('starts the next student with nothing of the previous one', async () => {
    await mountWithAnnaSignedIn();
    expect(held()).toEqual(ANNAS);
    act(() => { h.fire('SIGNED_OUT', null); });
    expect(screen.getByTestId('login')).toBeInTheDocument();
    act(() => { h.fire('SIGNED_IN', sessionOf('ben')); });
    expect(held()).toEqual(NOTHING);
    expect(store.getState().auth.session.user.id).toBe('id-ben');
    expect(store.getState().auth.isAuthenticated).toBe(true);
    // Anna's cloud session is ended with Anna's token, never with Ben's.
    expect(h.endCloud.mock.calls).toEqual([['token-anna']]);
  });

  it('does the same when the session is swapped in place, and the open page starts afresh', async () => {
    await mountWithAnnaSignedIn();
    expect(h.homeMounts).toBe(1);
    act(() => { h.fire('SIGNED_IN', sessionOf('ben')); });
    expect(held()).toEqual(NOTHING);
    expect(store.getState().auth.session.user.id).toBe('id-ben');
    expect(screen.getByTestId('page-home')).toBeInTheDocument();
    // What a page holds in its own state (the blocks on the canvas) goes too.
    expect(h.homeMounts).toBe(2);
  });

  it('leaves a running recording and the new session alone', async () => {
    await mountWithAnnaSignedIn();
    act(() => {
      store.dispatch(setHeartbeatStatus('connected'));
      store.dispatch(setTaskStatus({
        robotType: 'omx_f', robotProfile: 'omx_full', topicReceived: true,
        taskType: 'record', running: true, phase: TaskPhase.RECORDING, userId: 'anna-hf',
      }));
    });
    h.getConnection.mockClear();
    act(() => { h.fire('SIGNED_OUT', null); });
    act(() => { h.fire('SIGNED_IN', sessionOf('ben')); });
    const status = store.getState().tasks.taskStatus;
    expect({ running: status.running, phase: status.phase, robotType: status.robotType })
      .toEqual({ running: true, phase: TaskPhase.RECORDING, robotType: 'omx_f' });
    // Nothing is sent to the robot (useHfTokenSync moves its token slot over
    // once the profile is known), and Ben's fresh login is not revoked.
    expect(h.getConnection).not.toHaveBeenCalled();
    expect(h.clearRobotToken).not.toHaveBeenCalled();
    expect(h.authSignOut).not.toHaveBeenCalled();
    expect(held()).toEqual(NOTHING);
  });
});

describe('the same student', () => {
  it('a token refresh clears nothing and keeps the page', async () => {
    await mountWithAnnaSignedIn();
    act(() => { h.fire('TOKEN_REFRESHED', sessionOf('anna', 'token-anna-2')); });
    expect(held()).toEqual(ANNAS);
    expect(store.getState().auth.session.access_token).toBe('token-anna-2');
    expect(h.homeMounts).toBe(1);
    expect(h.endCloud).not.toHaveBeenCalled();
  });

  it('signing in again after the session ended finds everything as it was', async () => {
    await mountWithAnnaSignedIn();
    act(() => { h.fire('SIGNED_OUT', null); });
    act(() => { h.fire('SIGNED_IN', sessionOf('anna', 'token-anna-3')); });
    expect(held()).toEqual(ANNAS);
    expect(h.endCloud).not.toHaveBeenCalled();
  });
});

describe('„Abmelden" with work in Roboter Studio that is not saved', () => {
  let asked;
  beforeEach(() => { asked = vi.spyOn(window, 'confirm').mockReturnValue(false); });
  afterEach(() => { asked.mockRestore(); });
  const signsOut = () => fireEvent.click(screen.getAllByRole('button', { name: 'Abmelden' })[0]);
  const LEFT = { workflowId: 'w', savedAt: 1, unsaved: true, saving: false, saved: false, language: '', files: null, blocklyJson: { blocks: 'annas program' }, simScene: null };

  it.each([
    ['on the page', () => store.dispatch(setUnsavedOnPage(true))],
    ['left there before another tab', () => store.dispatch(leaveWork({ epoch: store.getState().workshop.studentEpoch, work: LEFT }))],
  ])('asks (%s); a no changes nothing, a yes signs out', async (_where, holds) => {
    await mountWithAnnaSignedIn();
    act(() => { holds(); });
    signsOut();
    expect(asked.mock.calls).toEqual([[LOGOUT_UNSAVED_DE]]);
    expect(h.authSignOut).not.toHaveBeenCalled();
    expect(held()).toEqual(ANNAS);
    asked.mockReturnValue(true);
    signsOut();
    expect(h.authSignOut).toHaveBeenCalledTimes(1);
    expect(held()).toEqual(NOTHING);
    expect(JSON.stringify(store.getState().workshop)).not.toContain('annas program');
  });

  it('asks nothing when all of it is saved, nor when the session ended by itself', async () => {
    await mountWithAnnaSignedIn();
    act(() => { store.dispatch(leaveWork({ epoch: store.getState().workshop.studentEpoch, work: { ...LEFT, unsaved: false } })); });
    signsOut();
    expect(h.authSignOut).toHaveBeenCalledTimes(1);
    act(() => { h.fire('SIGNED_IN', sessionOf('ben')); });
    act(() => { store.dispatch(setUnsavedOnPage(true)); });
    await act(async () => { await store.dispatch(signOutStudent({ reload: false })); });
    expect(asked).not.toHaveBeenCalled();
  });
});
