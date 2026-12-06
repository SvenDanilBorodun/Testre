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
// The answer is `null` until the robot has answered successfully (unknown,
// never an empty list), the list after it. One shot per connection, never
// polled: re-asked when the bridge comes back (a reconnect usually means the
// stack restarted). NOT dispatched into Redux: writing `imageTopicList` from
// here would hand the Aufnahme tab a list it did not ask for.

import { useEffect, useRef, useState } from 'react';
import { useSelector } from 'react-redux';
import { useRosServiceCaller } from './useRosServiceCaller';

export default function useRobotImageTopics({ enabled = true } = {}) {
  const { getImageTopicList } = useRosServiceCaller();
  const heartbeatStatus = useSelector((s) => s.tasks.heartbeatStatus);
  const connected = heartbeatStatus === 'connected';
  const [topics, setTopics] = useState(null);
  // The latest caller, read by the one-shot effect without re-running it.
  const askRef = useRef(getImageTopicList);
  useEffect(() => { askRef.current = getImageTopicList; }, [getImageTopicList]);

  useEffect(() => {
    if (!enabled || !connected) {
      setTopics(null);
      return undefined;
    }
    let cancelled = false;
    (async () => {
      try {
        const res = await askRef.current();
        if (cancelled) return;
        // `success === false` is the service reporting it could not look, which
        // is unknown — NOT zero cameras. Only a successful reply counts.
        if (res && res.success) {
          setTopics(Array.isArray(res.image_topic_list) ? res.image_topic_list : []);
        } else {
          setTopics(null);
        }
      } catch {
        if (!cancelled) setTopics(null);
      }
    })();
    return () => { cancelled = true; };
  }, [enabled, connected]);

  return topics;
}
