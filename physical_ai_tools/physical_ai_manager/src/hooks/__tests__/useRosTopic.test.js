/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// hooks/useRosTopic's own guards (release 2.41.12, verification round 2, m1):
// an older attempt still waiting for its connection makes no topic; only the
// current topic delivers; a new link drops the old topic; stop() ends the
// listening and every delivery; a change of options re-subscribes; the Topic
// gets the two options the app sets by name, and any other option is refused
// at the call; and the factory itself is the only code that asks for the
// connection.

import { act, renderHook } from '@testing-library/react';

import useRosTopic, { subscribeRosTopic } from '../useRosTopic';
import { noteRosConnected } from '../../utils/rosConnectionGeneration';

// Each getConnection() is answered by the test, in any order.
const mockLink = vi.hoisted(() => ({ asks: [] }));
vi.mock('../../utils/rosConnectionManager', () => ({
  __esModule: true,
  default: {
    getConnection: () => new Promise((resolve, reject) => { mockLink.asks.push({ resolve, reject }); }),
  },
}));

const mockTopics = vi.hoisted(() => []);
vi.mock('roslib', () => ({
  __esModule: true,
  default: {
    Topic: function TopicMock(opts) {
      this.opts = opts;
      this.ros = opts.ros;
      this.callbacks = [];
      this.subscribed = false;
      this.subscribe = (cb) => { this.callbacks.push(cb); this.subscribed = true; };
      this.unsubscribe = () => { this.subscribed = false; };
      mockTopics.push(this);
    },
  },
}));

const URL = 'ws://localhost/rosbridge';
const settle = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

beforeEach(() => {
  mockLink.asks.length = 0;
  mockTopics.length = 0;
});

test('an older attempt that answers after a newer one makes no topic', async () => {
  const heard = [];
  const { stop } = subscribeRosTopic(URL, '/x', 'std_msgs/msg/String', {}, (m) => heard.push(m));
  noteRosConnected();                       // a new link while the first attempt still waits
  expect(mockLink.asks).toHaveLength(2);
  await act(async () => { mockLink.asks[1].resolve({ id: 'new' }); });
  await act(async () => { mockLink.asks[0].resolve({ id: 'old' }); });
  expect(mockTopics.map((t) => t.ros.id)).toEqual(['new']);
  stop();
});

test('a new link drops the old topic, and only the current topic delivers', async () => {
  const heard = [];
  const { stop } = subscribeRosTopic(URL, '/x', 'std_msgs/msg/String', { throttle_rate: 500 }, (m) => heard.push(m));
  await act(async () => { mockLink.asks[0].resolve({ id: 'one' }); });
  const [first] = mockTopics;
  const firstCallback = first.callbacks[0];
  expect(first.opts).toMatchObject({ name: '/x', messageType: 'std_msgs/msg/String', throttle_rate: 500 });
  noteRosConnected();
  await act(async () => { mockLink.asks[1].resolve({ id: 'two' }); });
  expect(first.subscribed).toBe(false);
  firstCallback('late, from the old connection');
  mockTopics[1].callbacks[0]('fresh');
  expect(heard).toEqual(['fresh']);
  stop();
});

test('the Topic gets exactly the name, the type and the two options the app sets', async () => {
  const { stop } = subscribeRosTopic(URL, '/x', 'std_msgs/msg/String', { throttle_rate: 500, queue_length: 1 },
    () => {});
  await act(async () => { mockLink.asks[0].resolve({ id: 'one' }); });
  expect(mockTopics[0].opts).toEqual({
    ros: { id: 'one' }, name: '/x', messageType: 'std_msgs/msg/String', throttle_rate: 500, queue_length: 1,
  });
  stop();
});

test('an option the factory does not forward is refused at the call, never dropped', () => {
  expect(() => subscribeRosTopic(URL, '/x', 'std_msgs/msg/String', { throttle_rate: 500, compression: 'cbor' },
    () => {})).toThrow('subscribeRosTopic: unsupported Topic option(s) compression; only throttle_rate and '
    + 'queue_length are forwarded');
  expect(mockLink.asks).toHaveLength(0);
  expect(mockTopics).toHaveLength(0);
});

test('stop() ends the listening to new links and every delivery', async () => {
  const heard = [];
  const { stop } = subscribeRosTopic(URL, '/x', 'std_msgs/msg/String', {}, (m) => heard.push(m));
  await act(async () => { mockLink.asks[0].resolve({ id: 'one' }); });
  const callback = mockTopics[0].callbacks[0];
  stop();
  expect(mockTopics[0].subscribed).toBe(false);
  callback('after stop');
  noteRosConnected();
  expect(mockLink.asks).toHaveLength(1);
  expect(heard).toEqual([]);
});

test('an attempt still waiting when stop() comes makes no topic', async () => {
  const { stop } = subscribeRosTopic(URL, '/x', 'std_msgs/msg/String', {}, () => {});
  stop();
  await act(async () => { mockLink.asks[0].resolve({ id: 'late' }); });
  expect(mockTopics).toHaveLength(0);
});

test('no connection now: ready settles, and the next link subscribes', async () => {
  const { stop, ready } = subscribeRosTopic(URL, '/x', 'std_msgs/msg/String', {}, () => {});
  mockLink.asks[0].reject(new Error('refused'));
  await act(async () => { await ready; });
  expect(mockTopics).toHaveLength(0);
  noteRosConnected();
  await act(async () => { mockLink.asks[1].resolve({ id: 'up' }); });
  expect(mockTopics).toHaveLength(1);
  stop();
});

test('the hook re-subscribes when its options change and stops on unmount', async () => {
  const { rerender, unmount } = renderHook(
    ({ rate }) => useRosTopic('/x', 'std_msgs/msg/String', { url: URL, throttle_rate: rate }, () => {}),
    { initialProps: { rate: 500 } },
  );
  await act(async () => { mockLink.asks[0].resolve({ id: 'one' }); });
  rerender({ rate: 1000 });
  await act(async () => { mockLink.asks[1].resolve({ id: 'one' }); });
  expect(mockTopics.map((t) => [t.opts.throttle_rate, t.subscribed])).toEqual([[500, false], [1000, true]]);
  unmount();
  await settle();
  expect(mockTopics[1].subscribed).toBe(false);
});
