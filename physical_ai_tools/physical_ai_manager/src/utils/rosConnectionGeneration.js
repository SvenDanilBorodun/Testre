/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Which robot link the page holds now: a number that moves each time
// utils/rosConnectionManager opens a rosbridge connection (release 2.41.12).
//
// The manager opens a NEW ROSLIB.Ros for every connection, and a ROSLIB.Topic
// stays bound to the Ros it was made with: after an environment restart, a
// Wi-Fi blip or a sleeping PC, a subscription made on the old connection hears
// nothing ever again (roslib re-subscribes only on the SAME Ros reconnecting).
// A page then said the camera or the arm delivered nothing while both worked,
// until a tab switch remounted it (field report 2026-12-13). So every
// subscription a page keeps open names this generation among its inputs
// (hooks/useRosConnectionGeneration) and is made again on each new connection.
//
// Its own module, not a field of the manager: the hooks' tests stand the
// manager in with `getConnection` alone, and the generation must still read.

let generation = 0;
const listeners = new Set();

/** The current generation: 0 before the first connection, then +1 per connection. */
export function rosConnectionGeneration() {
  return generation;
}

/** Call `listener()` after every new connection; returns the unsubscribe. */
export function subscribeRosConnectionGeneration(listener) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The manager's one call: a rosbridge connection has just opened. */
export function noteRosConnected() {
  generation += 1;
  listeners.forEach((listener) => {
    try {
      listener();
    } catch (error) {
      console.error('rosConnectionGeneration listener failed:', error);
    }
  });
}
