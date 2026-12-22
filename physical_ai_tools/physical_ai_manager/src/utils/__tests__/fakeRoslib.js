/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// A roslib double for tests that drive the REAL utils/rosConnectionManager:
// every `new ROSLIB.Ros` is one websocket the test opens (`open`) or drops
// (`drop`), and a message the test publishes reaches only the topics bound to
// the socket that is open — rosbridge sends nothing down a closed socket, and a
// ROSLIB.Topic stays bound to the Ros it was made with.
//
// Use: vi.mock('roslib', async () => (await import('<path>/fakeRoslib')).fakeRoslib.module);

class Emitter {
  constructor() {
    this.handlers = new Map();
  }

  on(event, fn) {
    if (!this.handlers.has(event)) this.handlers.set(event, []);
    this.handlers.get(event).push(fn);
    return this;
  }

  once(event, fn) {
    const wrapped = (...args) => {
      this.off(event, wrapped);
      fn(...args);
    };
    return this.on(event, wrapped);
  }

  off(event, fn) {
    const list = this.handlers.get(event);
    if (list) this.handlers.set(event, list.filter((h) => h !== fn));
    return this;
  }

  emit(event, ...args) {
    (this.handlers.get(event) || []).slice().forEach((fn) => fn(...args));
  }
}

const sockets = [];
const topics = [];

class Ros extends Emitter {
  constructor(opts = {}) {
    super();
    this.url = opts.url;
    this.isConnected = false;
    this.closed = false;
    sockets.push(this);
  }

  close() {
    if (this.closed) return;
    this.closed = true;
    this.isConnected = false;
    this.emit('close');
  }
}

class Topic {
  constructor(opts = {}) {
    this.ros = opts.ros;
    this.name = opts.name;
    this.opts = opts;
    this.callbacks = [];
    this.subscribed = false;
    topics.push(this);
  }

  subscribe(cb) {
    if (typeof cb === 'function') this.callbacks.push(cb);
    this.subscribed = true;
  }

  unsubscribe(cb) {
    if (cb) {
      this.callbacks = this.callbacks.filter((c) => c !== cb);
      if (this.callbacks.length) return;
    }
    this.callbacks = [];
    this.subscribed = false;
  }
}

class Service {
  constructor(opts = {}) {
    this.ros = opts.ros;
    this.name = opts.name;
  }

  callService(_request, _onResult, onError) {
    if (onError) onError(new Error('fakeRoslib: no service answers'));
  }
}

function ServiceRequest(values) {
  Object.assign(this, values);
}

/** The newest socket (the one the manager holds or is opening). */
function current() {
  return sockets[sockets.length - 1] || null;
}

export const fakeRoslib = {
  module: { __esModule: true, default: { Ros, Topic, Service, ServiceRequest } },
  sockets,
  topics,
  current,
  /** The newest socket opens: rosbridge accepted the connection. */
  open() {
    const ros = current();
    if (!ros) throw new Error('fakeRoslib.open: no socket was made');
    if (ros.closed) throw new Error('fakeRoslib.open: a closed websocket never opens; no new one was made');
    ros.isConnected = true;
    ros.emit('connection');
    return ros;
  },
  /** The open socket closes (an environment restart, a Wi-Fi blip, a sleeping PC). */
  drop() {
    const ros = current();
    if (ros) ros.close();
  },
  /** rosbridge publishes `msg` on `name`: only topics bound to an open socket hear it. */
  publish(name, msg) {
    let heard = 0;
    topics.slice().forEach((t) => {
      if (t.name !== name || !t.subscribed || !t.ros || !t.ros.isConnected) return;
      heard += 1;
      t.callbacks.slice().forEach((cb) => cb(msg));
    });
    return heard;
  },
  /** The live subscriptions of `name` on the open socket. */
  live(name) {
    return topics.filter((t) => t.name === name && t.subscribed && t.ros && t.ros.isConnected);
  },
  reset() {
    sockets.length = 0;
    topics.length = 0;
  },
};
