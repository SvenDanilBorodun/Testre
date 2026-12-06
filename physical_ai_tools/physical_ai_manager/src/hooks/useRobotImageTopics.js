/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The Startseite's camera topic list (2.41.9): asked ONCE per connection for
// the whole page and shared by the Health-Check's „Kameras" row and the hero's
// „Kamera" key, so the page asks the robot once, not twice.
//
// Why the page asks for itself: `state.ros.imageTopicList` is written only by
// the Aufnahme / Inferenz grid (ImageGrid.js) and starts as [], which is
// indistinguishable from "asked, and there are none" — the Health-Check read
// „keine erkannt" and the hero „Keine Kamera erkannt" on every fresh session.
//
// It answers `{ topics, searching }`: `topics` is `null` until the robot has
// answered successfully (unknown, never an empty list), the list after it;
// `searching` is true while an ask or one of its retries is still to come. One
// answer per connection, never polled: a successful answer is never asked
// again, a FAILED ask (an exception, or `success: false`: the service could not
// look — the camera container may still be starting) is asked again after
// RETRY_DELAYS_MS (2 s, then 5 s) and then left until the next connection; the
// bridge coming back asks afresh (a reconnect usually means the stack
// restarted). NOT dispatched into Redux: writing `imageTopicList` from here
// would hand the Aufnahme tab a list it did not ask for.

import { useEffect, useRef, useState } from 'react';
import { useSelector } from 'react-redux';
import { useRosServiceCaller } from './useRosServiceCaller';

/** The waits before asking again after a failed ask (bounded: then not again this connection). */
export const RETRY_DELAYS_MS = Object.freeze([2000, 5000]);

export default function useRobotImageTopics({ enabled = true } = {}) {
  const { getImageTopicList } = useRosServiceCaller();
  const heartbeatStatus = useSelector((s) => s.tasks.heartbeatStatus);
  const connected = heartbeatStatus === 'connected';
  const [topics, setTopics] = useState(null);
  const [searching, setSearching] = useState(false);
  // The latest caller, read by the one-shot effect without re-running it.
  const askRef = useRef(getImageTopicList);
  useEffect(() => { askRef.current = getImageTopicList; }, [getImageTopicList]);

  useEffect(() => {
    if (!enabled || !connected) {
      setTopics(null);
      setSearching(false);
      return undefined;
    }
    let cancelled = false;
    let timer = null;
    setSearching(true);
    const ask = async (failed) => {
      let list = null;
      try {
        const res = await askRef.current();
        // `success === false` is the service reporting it could not look, which
        // is unknown — NOT zero cameras. Only a successful reply counts.
        if (res && res.success) list = Array.isArray(res.image_topic_list) ? res.image_topic_list : [];
      } catch {
        list = null;
      }
      if (cancelled) return;
      if (list !== null) {
        setTopics(list);
        setSearching(false);
        return;
      }
      setTopics(null);
      if (failed < RETRY_DELAYS_MS.length) {
        timer = setTimeout(() => { timer = null; ask(failed + 1); }, RETRY_DELAYS_MS[failed]);
      } else {
        setSearching(false);
      }
    };
    ask(0);
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [enabled, connected]);

  return { topics, searching };
}
