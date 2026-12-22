// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The manager holds ONE socket, and only that socket's events move it. A
// websocket's 'close' comes long after the page gave the socket up (a connect
// that timed out, disconnect(), a new URL); it used to clear whatever
// connection was open by then. Here, as in a browser, closing a socket fires
// nothing by itself: each test fires the event when it arrives.

import { vi } from 'vitest';

const made = [];

vi.mock('roslib', () => {
  class FakeRos {
    constructor({ url }) {
      this.url = url;
      this.isConnected = false;
      this.closed = false;
      this.handlers = {};
      made.push(this);
    }

    on(event, fn) {
      this.handlers[event] = fn;
    }

    close() {
      this.closed = true;
    }

    fire(event, arg) {
      if (event === 'connection') this.isConnected = true;
      if (event === 'close') this.isConnected = false;
      if (this.handlers[event]) this.handlers[event](arg);
    }
  }
  return { __esModule: true, default: { Ros: FakeRos } };
});

// eslint-disable-next-line import/first
import rosConnectionManager from '../rosConnectionManager';

const LOCAL = 'ws://localhost/rosbridge';
const OTHER = 'ws://192.168.1.20/rosbridge';
const CONNECT_TIMEOUT_MS = 10000;

/** Open the attempt's socket and return it. */
async function connect(url = LOCAL) {
  const pending = rosConnectionManager.getConnection(url);
  const ros = made[made.length - 1];
  ros.fire('connection');
  await expect(pending).resolves.toBe(ros);
  return ros;
}

/** Start an attempt whose outcome the test reads later. */
function attempt(url = LOCAL) {
  const outcome = { error: null, ros: null };
  outcome.done = rosConnectionManager.getConnection(url).then(
    (ros) => { outcome.ros = ros; },
    (error) => { outcome.error = error; },
  );
  return outcome;
}

function expectHeld(ros) {
  expect(rosConnectionManager.getCurrentConnection()).toBe(ros);
  expect(ros.closed).toBe(false);
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(console, 'log').mockImplementation(() => {});
  vi.spyOn(console, 'warn').mockImplementation(() => {});
  vi.spyOn(console, 'error').mockImplementation(() => {});
  rosConnectionManager.disconnect();
  rosConnectionManager.setConnectGate(null);
  vi.clearAllTimers();
  made.length = 0;
});

afterEach(() => {
  rosConnectionManager.disconnect();
  rosConnectionManager.setConnectGate(null);
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('a connect that timed out', () => {
  it('closes its socket and says so to the caller', async () => {
    const first = attempt();
    await vi.advanceTimersByTimeAsync(CONNECT_TIMEOUT_MS);
    await first.done;
    expect(first.error.message).toMatch(/timeout/);
    expect(made[0].closed).toBe(true);
  });

  it('is tried again after 1 s, the first attempt of a page included', async () => {
    attempt();
    await vi.advanceTimersByTimeAsync(CONNECT_TIMEOUT_MS);
    expect(made).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1000);
    expect(made).toHaveLength(2);
    made[1].fire('connection');
    expectHeld(made[1]);
  });

  it.each(['close', 'error', 'connection'])('its late "%s" leaves the next connection alone', async (event) => {
    const first = attempt();
    await vi.advanceTimersByTimeAsync(CONNECT_TIMEOUT_MS);
    await first.done;
    const healthy = await connect();
    const sockets = made.length;
    made[0].fire(event, new Error('late'));
    expectHeld(healthy);
    await vi.advanceTimersByTimeAsync(60000);
    expectHeld(healthy);
    expect(made).toHaveLength(sockets);
  });

  it('its late "close" does not free the slot of the attempt that is running', async () => {
    attempt();
    await vi.advanceTimersByTimeAsync(CONNECT_TIMEOUT_MS);
    attempt();
    expect(made).toHaveLength(2);
    made[0].fire('close');
    attempt();
    expect(made).toHaveLength(2);
  });
});

describe('a socket the page gave up', () => {
  it.each(['close', 'error'])('its late "%s" after disconnect() and a new URL changes nothing', async (event) => {
    const old = await connect(LOCAL);
    const healthy = await connect(OTHER); // a new URL disconnects the old one
    expect(old.closed).toBe(true);
    old.fire(event, new Error('late'));
    expectHeld(healthy);
    await vi.advanceTimersByTimeAsync(60000);
    expect(made).toHaveLength(2);
  });

  it('disconnect() while it is still opening closes it, and a late open is not adopted', async () => {
    const pending = attempt(LOCAL);
    rosConnectionManager.disconnect();
    expect(made[0].closed).toBe(true);
    made[0].fire('connection');
    expect(rosConnectionManager.ros).toBeNull();
    made[0].fire('close');
    await pending.done;
    expect(pending.ros).toBeNull();
    await vi.advanceTimersByTimeAsync(60000);
    expect(made).toHaveLength(1);
  });

  it('a new URL while the old socket is still opening leaves only the new one', async () => {
    const pending = attempt(LOCAL);
    const healthy = await connect(OTHER);
    made[0].fire('error', new Error('closed before it opened'));
    made[0].fire('close');
    await pending.done;
    expect(pending.error).not.toBeNull();
    expectHeld(healthy);
  });
});

describe('a refused connect', () => {
  it('is tried again after 1 s, the first attempt of a page included', async () => {
    attempt();
    made[0].fire('error', new Error('502'));
    made[0].fire('close');
    await vi.advanceTimersByTimeAsync(1000);
    expect(made).toHaveLength(2);
    made[1].fire('connection');
    expectHeld(made[1]);
  });

  it('whose "close" arrives after a caller already tried again leaves that attempt running', async () => {
    const first = attempt();
    made[0].fire('error', new Error('refused'));
    await first.done;
    attempt();
    expect(made).toHaveLength(2);
    made[0].fire('close');
    attempt();
    expect(made).toHaveLength(2);
    made[1].fire('connection');
    expectHeld(made[1]);
  });

  it('that closes without an error answers its caller at once', async () => {
    const first = attempt();
    made[0].fire('close');
    await first.done;
    expect(first.error).not.toBeNull();
  });
});

describe('a real loss still reconnects', () => {
  it('after 1 s, then every 2 s without a cap, and from 1 s again after a connection', async () => {
    await connect();
    made[0].fire('close');
    expect(rosConnectionManager.getCurrentConnection()).toBeNull();
    const waits = [1000, ...Array(39).fill(2000)];
    for (let i = 0; i < waits.length; i += 1) {
      await vi.advanceTimersByTimeAsync(waits[i] - 1);
      expect(made).toHaveLength(i + 1);
      await vi.advanceTimersByTimeAsync(1);
      expect(made).toHaveLength(i + 2);
      made[i + 1].fire('error', new Error('refused'));
      made[i + 1].fire('close');
    }
    await vi.advanceTimersByTimeAsync(2000);
    const back = made[made.length - 1];
    back.fire('connection');
    expectHeld(back);
    const sockets = made.length;
    back.fire('close');
    await vi.advanceTimersByTimeAsync(1000);
    expect(made).toHaveLength(sockets + 1);
  });

  it('a page that keeps asking while the link is down starts no second loop', async () => {
    await connect();
    made[0].fire('close');
    const refused = async (ms, ask = false) => {
      const before = made.length;
      if (ask) attempt();
      await vi.advanceTimersByTimeAsync(ms);
      made.slice(before).forEach((ros) => {
        ros.fire('error', new Error('refused'));
        ros.fire('close');
      });
    };
    for (let i = 0; i < 5; i += 1) await refused(310, true);
    for (let i = 0; i < 40; i += 1) await refused(100);
    const settled = made.length;
    for (let i = 0; i < 200; i += 1) await refused(100);
    expect(made.length - settled).toBeLessThanOrEqual(10); // 20 s, one attempt per 2 s
  });

  it('an error on the open socket closes it and reconnects', async () => {
    const ros = await connect();
    ros.fire('error', new Error('broken'));
    expect(ros.closed).toBe(true);
    ros.fire('close');
    await vi.advanceTimersByTimeAsync(1000);
    expect(made).toHaveLength(2);
  });
});

describe('the connect gate', () => {
  it('a refusal that outlived disconnect() leaves the newer attempt running', async () => {
    let refuseOld;
    rosConnectionManager.setConnectGate(() => new Promise((_, reject) => { refuseOld = reject; }));
    const old = attempt(LOCAL);
    rosConnectionManager.setConnectGate(() => new Promise(() => {}));
    attempt(OTHER);
    refuseOld(new Error('login_required'));
    await old.done;
    const gate = vi.fn(() => Promise.resolve());
    rosConnectionManager.setConnectGate(gate);
    attempt(OTHER);
    expect(gate).not.toHaveBeenCalled();
  });

  it('a timed-out connect asks the gate again before the retry', async () => {
    const gate = vi.fn(() => Promise.resolve());
    rosConnectionManager.setConnectGate(gate);
    attempt();
    await vi.advanceTimersByTimeAsync(CONNECT_TIMEOUT_MS + 1000);
    expect(gate).toHaveBeenCalledTimes(2);
    expect(made).toHaveLength(2);
    expect(made[0].closed).toBe(true);
  });
});
