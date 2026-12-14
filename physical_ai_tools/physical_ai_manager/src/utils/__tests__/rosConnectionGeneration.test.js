/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The robot link's generation (release 2.41.12): it moves once per rosbridge
// connection the REAL manager opens — never on a close, an error or a
// connection that never opened — and a component reading it re-renders then.

import { act, renderHook } from '@testing-library/react';

import rosConnectionManager from '../rosConnectionManager';
import { noteRosConnected, rosConnectionGeneration, subscribeRosConnectionGeneration } from '../rosConnectionGeneration';
import useRosConnectionGeneration from '../../hooks/useRosConnectionGeneration';
import { fakeRoslib } from './fakeRoslib';

vi.mock('roslib', async () => (await import('./fakeRoslib')).fakeRoslib.module);

const URL = 'ws://localhost/rosbridge';

beforeEach(() => {
  vi.useFakeTimers();
  rosConnectionManager.disconnect();
  fakeRoslib.reset();
});

afterEach(() => {
  rosConnectionManager.disconnect();
  vi.useRealTimers();
});

test('one step per opened connection, none for a close or an error', async () => {
  const seen = [];
  const stop = subscribeRosConnectionGeneration(() => seen.push(rosConnectionGeneration()));
  const start = rosConnectionGeneration();

  const first = rosConnectionManager.getConnection(URL);
  fakeRoslib.open();
  await first;
  expect(rosConnectionGeneration()).toBe(start + 1);

  fakeRoslib.drop();
  expect(rosConnectionGeneration()).toBe(start + 1);

  // The manager's own reconnect timer (local rosbridge: 1 s) opens a new socket.
  await vi.advanceTimersByTimeAsync(1000);
  fakeRoslib.current().emit('error', new Error('refused'));
  expect(rosConnectionGeneration()).toBe(start + 1);

  const again = rosConnectionManager.getConnection(URL);
  fakeRoslib.open();
  await again;
  expect(rosConnectionGeneration()).toBe(start + 2);
  expect(seen).toEqual([start + 1, start + 2]);
  stop();
});

test('a listener that throws costs only itself: every other one still hears the new connection', () => {
  const error = vi.spyOn(console, 'error').mockImplementation(() => {});
  const heard = [];
  const stops = [
    subscribeRosConnectionGeneration(() => heard.push('first')),
    subscribeRosConnectionGeneration(() => { throw new Error('a broken listener'); }),
    subscribeRosConnectionGeneration(() => heard.push('third')),
  ];
  try {
    noteRosConnected();
    expect(heard).toEqual(['first', 'third']);
    expect(error).toHaveBeenCalledTimes(1);
  } finally {
    stops.forEach((stop) => stop());
    error.mockRestore();
  }
});

test('the hook re-renders with the new generation', async () => {
  const { result } = renderHook(() => useRosConnectionGeneration());
  const before = result.current;
  await act(async () => {
    const pending = rosConnectionManager.getConnection(URL);
    fakeRoslib.open();
    await pending;
  });
  expect(result.current).toBe(before + 1);
});
