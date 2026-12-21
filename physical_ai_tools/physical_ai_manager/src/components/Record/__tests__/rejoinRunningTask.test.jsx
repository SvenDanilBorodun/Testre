// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// A page loaded while the robot runs a task joins it (StudentApp's first-load
// rejoin). It reads the robot's task type from the wire (`taskStatus.taskType`),
// never from the form: since E2E-08 a task is adopted into the form only when it
// names the signed-in student, and that identity (`/me`) may arrive after the
// first /task/status tick, so the form's type would still be empty then.
// StudentApp is rendered for real over a real store, as in navFocus.test.jsx;
// the pages, the ROS/Supabase plumbing and the global overlays are stubs.

import React from 'react';
import { render, waitFor } from '@testing-library/react';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';

import tasksReducer from '../../../features/tasks/taskSlice';
import uiReducer from '../../../features/ui/uiSlice';
import rosReducer from '../../../features/ros/rosSlice';
import trainingReducer from '../../../features/training/trainingSlice';
import authReducer, { setSession, setIsLoading } from '../../../features/auth/authSlice';
import workshopReducer from '../../../features/workshop/workshopSlice';
import { setHeartbeatStatus, setTaskStatus } from '../../../features/tasks/taskSlice';
import { moveToPage } from '../../../features/ui/uiSlice';
import PageType from '../../../constants/pageType';
import TaskPhase from '../../../constants/taskPhases';
import StudentApp from '../../../StudentApp';

vi.mock('../../../pages/HomePage', () => ({ __esModule: true, default: () => <div data-testid="page-home" /> }));
vi.mock('../../../pages/RecordPage', () => ({ __esModule: true, default: () => <div data-testid="page-record" /> }));
vi.mock('../../../pages/InferencePage', () => ({ __esModule: true, default: () => <div data-testid="page-inference" /> }));
vi.mock('../../../pages/TrainingPage', () => ({ __esModule: true, default: () => <div data-testid="page-training" /> }));
vi.mock('../../../pages/EditDatasetPage', () => ({ __esModule: true, default: () => <div data-testid="page-data" /> }));
vi.mock('../../../pages/WorkshopPage', () => ({ __esModule: true, default: () => <div data-testid="page-workshop" /> }));
vi.mock('../../../pages/SystemPage', () => ({ __esModule: true, default: () => <div data-testid="page-system" /> }));
vi.mock('../../../components/StartupGate', () => ({ __esModule: true, default: ({ children }) => children }));
vi.mock('../../../components/PiUpdateGate', () => ({ __esModule: true, default: () => null }));
vi.mock('../../../components/CollisionModal', () => ({ __esModule: true, default: () => null }));
vi.mock('../../../components/LoginForm', () => ({ __esModule: true, default: () => <div data-testid="login" /> }));
vi.mock('../../../hooks/useRosTopicSubscription', () => ({
  useRosTopicSubscription: () => ({ initializeSubscriptions: () => {} }),
}));
vi.mock('../../../hooks/useHfUserList', () => ({ useHfUserList: () => ({ reload: () => Promise.resolve([]) }) }));
vi.mock('../../../hooks/useHeartbeatWatchdog', () => ({ useHeartbeatWatchdog: () => {} }));
vi.mock('../../../hooks/useMeProfile', () => ({
  __esModule: true,
  useMeProfile: () => ({}),
  default: () => ({}),
}));
vi.mock('../../../utils/rosConnectionManager', () => ({
  __esModule: true,
  default: { setOnConnected: () => {}, disconnect: () => {}, getConnection: () => Promise.resolve({}) },
}));
vi.mock('../../../lib/supabaseClient', () => ({
  supabase: {
    auth: {
      getSession: () => new Promise(() => {}),
      onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => {} } } }),
    },
  },
}));

const CAPS = {
  recordable: true, editable: true, trainable: true, inferable: true, roboter_studio: true, has_leader: true,
};

function mountApp(task) {
  const store = configureStore({
    reducer: {
      tasks: tasksReducer, ui: uiReducer, ros: rosReducer, training: trainingReducer,
      auth: authReducer, workshop: workshopReducer,
    },
  });
  store.dispatch(setSession({ user: { id: 'u1', email: 'schueler@schule.de' }, access_token: 't' }));
  store.dispatch(setIsLoading(false));
  store.dispatch(setHeartbeatStatus('connected'));
  store.dispatch(setTaskStatus({
    robotType: 'omx_f', robotProfile: 'omx_full', capabilities: CAPS, topicReceived: true, ...task,
  }));
  store.dispatch(moveToPage(PageType.HOME));
  render(<Provider store={store}><StudentApp /></Provider>);
  return store;
}

describe('StudentApp — a page loaded during a task joins it, before the form knows the task', () => {
  it('a running recording opens the Aufnahme page', async () => {
    const store = mountApp({ taskType: 'record', running: true, phase: TaskPhase.RECORDING });
    expect(store.getState().tasks.taskInfo.taskType).toBe('');
    await waitFor(() => expect(store.getState().ui.currentPage).toBe(PageType.RECORD));
  });

  it('a running inference opens the Inferenz page', async () => {
    const store = mountApp({ taskType: 'inference', running: true, phase: TaskPhase.INFERENCING });
    await waitFor(() => expect(store.getState().ui.currentPage).toBe(PageType.INFERENCE));
  });

  it('an idle robot leaves the Startseite', async () => {
    const store = mountApp({ taskType: '', running: false, phase: TaskPhase.READY });
    await new Promise((r) => { setTimeout(r, 50); });
    expect(store.getState().ui.currentPage).toBe(PageType.HOME);
  });
});
