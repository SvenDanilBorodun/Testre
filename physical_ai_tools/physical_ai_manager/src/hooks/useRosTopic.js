/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The ONE place this app makes a ROSLIB.Topic (release 2.41.12;
// hooks/__tests__/rosReconnectFence.test.js keeps it so).
//
// utils/rosConnectionManager opens a NEW ROSLIB.Ros for every connection, and
// a ROSLIB.Topic stays bound to the Ros it was made with (roslib re-subscribes
// only on the SAME Ros reconnecting). A subscription made once therefore heard
// nothing after an environment restart, a Wi-Fi blip or a sleeping PC, and a
// page said a working camera or arm delivered nothing until a tab switch
// remounted it (field report 2026-12-13). A subscription made here is made
// again on every connection the manager opens (utils/rosConnectionGeneration),
// underneath its owner: the owner's last value stands until the new
// connection's first message replaces it, and nothing is reset or remounted
// (a reconnect once cleared the calibration state and remounted the editor,
// verification B1). Reusing one Ros across connections instead would replay
// every send queued while the link was down, motion included.
//
// The factory is the ONLY code that asks for the link for a subscription
// (verification round 2, M1): a caller that checked the connection first
// (`getConnection`, `isConnected`) and handed over only while it was up never
// subscribed when it first asked while the link was down.

import { useEffect, useRef } from 'react';
import ROSLIB from 'roslib';

import rosConnectionManager from '../utils/rosConnectionManager';
import { subscribeRosConnectionGeneration } from '../utils/rosConnectionGeneration';

// The roslib Topic options the factory forwards. Any other key is refused at the
// call, in every build, never dropped: a dropped option (`compression`, `latch`)
// would subscribe differently than its caller wrote, and nothing would say so.
// src/__tests__/wireInventory.test.js holds every call's keys to this list.
export const TOPIC_OPTION_KEYS = Object.freeze(['throttle_rate', 'queue_length']);

/**
 * Subscribe `name` (`messageType`) on the rosbridge at `url` until `stop()`,
 * on the connection open now and on every later one the manager opens.
 * `options` carries the two roslib Topic options this app sets,
 * `throttle_rate` and `queue_length` (TOPIC_OPTION_KEYS; any other key throws
 * a TypeError before anything is subscribed); the Topic is built from named keys,
 * never a spread, so the wire inventory (src/__tests__/wireInventory.test.js)
 * reads the one name and the one type it gets. `onMessage(msg)` hears only the
 * connection the subscription is on; `onSubscribed()`, when given, is called
 * each time the topic is made on a connection.
 *
 * @returns {{stop: () => void, ready: Promise<void>}} `ready` settles once the
 *   first attempt subscribed or found no connection (then the next one the
 *   manager opens subscribes it).
 */
export function subscribeRosTopic(url, name, messageType, options, onMessage, onSubscribed) {
  const unsupported = Object.keys(options || {}).filter((key) => !TOPIC_OPTION_KEYS.includes(key));
  if (unsupported.length) {
    throw new TypeError(`subscribeRosTopic: unsupported Topic option(s) ${unsupported.join(', ')}; `
      + `only ${TOPIC_OPTION_KEYS.join(' and ')} are forwarded`);
  }
  const { throttle_rate: throttleRate, queue_length: queueLength } = options || {};
  let stopped = false;
  let topic = null;
  let attempt = 0;

  const drop = () => {
    const old = topic;
    topic = null;
    if (!old) return;
    try { old.unsubscribe(); } catch (_) { /* its socket may already be gone */ }
  };

  const open = async () => {
    attempt += 1;
    const mine = attempt;
    let ros;
    try {
      ros = await rosConnectionManager.getConnection(url);
    } catch (_) {
      return; // unreachable now: the heartbeat's story; the next connection subscribes it
    }
    if (stopped || mine !== attempt || !ros) return;
    drop();
    const made = new ROSLIB.Topic({
      ros, name, messageType, throttle_rate: throttleRate, queue_length: queueLength,
    });
    // A newer connection's topic and stop() both retire `made`.
    made.subscribe((msg) => {
      if (topic === made) onMessage(msg);
    });
    topic = made;
    if (typeof onSubscribed === 'function') onSubscribed();
  };

  // stop() removes it: nothing else keeps a stopped subscription listening.
  const unlisten = subscribeRosConnectionGeneration(() => { open(); });
  const ready = open();
  return {
    ready,
    stop: () => {
      stopped = true;
      unlisten();
      drop();
    },
  };
}

/**
 * `subscribeRosTopic` for a component: subscribed while `enabled` and `url`
 * are set, `onMessage` read at each message (a new callback re-subscribes
 * nothing). `options` beyond `enabled` and `url` are `subscribeRosTopic`'s.
 */
export default function useRosTopic(name, messageType, { enabled = true, url = '', ...options } = {}, onMessage) {
  const onMessageRef = useRef(onMessage);
  useEffect(() => { onMessageRef.current = onMessage; });
  const optionsKey = JSON.stringify(options);
  useEffect(() => {
    if (!enabled || !url || !name) return undefined;
    const { stop } = subscribeRosTopic(url, name, messageType, JSON.parse(optionsKey), (msg) => {
      if (typeof onMessageRef.current === 'function') onMessageRef.current(msg);
    });
    return stop;
  }, [enabled, url, name, messageType, optionsKey]);
}
