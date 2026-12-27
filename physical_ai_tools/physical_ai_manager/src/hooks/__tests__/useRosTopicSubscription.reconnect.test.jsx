/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Every instance of useRosTopicSubscription keeps its topics across a
// reconnect (release 2.41.12, verification m2). StudentApp's instance is
// re-initialised by the manager's onConnected; WorkshopPage holds an instance
// of its own, whose program status (/workflow/status, /workflow/sensors) stayed
// bound to the dead connection. The robot's own topics are StudentApp's alone
// (src/__tests__/oneRobotListener.test.jsx). The REAL hook and the
// REAL manager over a roslib double whose closed socket delivers nothing.

import React from 'react';
import { act, renderHook } from '@testing-library/react';
import { Provider } from 'react-redux';

import { store } from '../../store/store';
import { setRosHost } from '../../features/ros/rosSlice';
import rosConnectionManager from '../../utils/rosConnectionManager';
import { fakeRoslib } from '../../utils/__tests__/fakeRoslib';
import { useRosTopicSubscription } from '../useRosTopicSubscription';

vi.mock('roslib', async () => (await import('../../utils/__tests__/fakeRoslib')).fakeRoslib.module);

const CORE = ['/task/status', '/heartbeat', '/training/status', '/huggingface/status'];
const live = (name) => fakeRoslib.live(name).length;
const settle = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

beforeEach(() => {
  vi.useFakeTimers();
  rosConnectionManager.disconnect();
  fakeRoslib.reset();
});

afterEach(() => {
  rosConnectionManager.setOnConnected(() => {});
  rosConnectionManager.disconnect();
  vi.useRealTimers();
});

test('the app\'s instance keeps the robot\'s topics and WorkshopPage\'s its program status after a reconnect', async () => {
  store.dispatch(setRosHost('localhost'));
  const wrapper = ({ children }) => <Provider store={store}>{children}</Provider>;
  // StudentApp's instance: the manager re-initialises it on every connection.
  const { result: app, unmount: unmountApp } = renderHook(() => useRosTopicSubscription(), { wrapper });
  rosConnectionManager.setOnConnected(() => app.current.initializeSubscriptions());
  // WorkshopPage's own instance.
  const { result: page, unmount: unmountPage } = renderHook(() => useRosTopicSubscription({ robotTopics: false }), { wrapper });
  await settle();
  await act(async () => { fakeRoslib.open(); await vi.advanceTimersByTimeAsync(0); });
  await act(async () => {
    await page.current.subscribeToWorkflowStatus();
    await page.current.subscribeToWorkflowSensors();
  });
  CORE.forEach((name) => expect([name, live(name)]).toEqual([name, 1]));
  expect(live('/workflow/status')).toBe(1);
  expect(live('/workflow/sensors')).toBe(1);

  await act(async () => { fakeRoslib.drop(); await vi.advanceTimersByTimeAsync(0); });
  await settle(1000); // the manager's own reconnect timer (local rosbridge: 1 s) makes a new socket
  await act(async () => { fakeRoslib.open(); await vi.advanceTimersByTimeAsync(0); });
  await settle();

  CORE.forEach((name) => expect([name, live(name)]).toEqual([name, 1]));
  expect(live('/workflow/status')).toBe(1);
  expect(live('/workflow/sensors')).toBe(1);
  unmountPage();
  unmountApp();
});
