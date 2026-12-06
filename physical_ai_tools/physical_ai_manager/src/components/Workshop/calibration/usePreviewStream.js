/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The hand-held lens step's live picture as a stream: the robot's own JPEGs
// (`handheld.preview.topic`, the calibration service's PREVIEW_TOPIC) through
// web_video_server, the bytes passed through, so the picture and the outlines
// the robot drew are one frame. A picture that does not come (web_video_server
// restarted, the link dropped for a moment) is asked for again after
// PICTURE_RETRY_MS with a new stream; meanwhile the view says so. Shared by the
// two views that show it (HandheldView's KameraTafel and TablePlanView), so
// neither imports the other.

import { useCallback, useEffect, useMemo, useState } from 'react';
import { videoStreamBase } from '../../../utils/piMode';

export const PICTURE_RETRY_MS = 3000;

/** `{ src, broken, onError }` of the stream of `topic`. */
export function usePreviewStream(topic) {
  const [broken, setBroken] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!broken) return undefined;
    const timer = setTimeout(() => { setAttempt((a) => a + 1); setBroken(false); }, PICTURE_RETRY_MS);
    return () => clearTimeout(timer);
  }, [broken]);
  // One stream per attempt; the timestamp keeps a browser from reusing an ended stream.
  const src = useMemo(
    () => `${videoStreamBase()}/stream?type=ros_compressed&default_transport=compressed`
      + `&topic=${topic}&t=${Date.now()}-${attempt}`,
    [topic, attempt],
  );
  const onError = useCallback(() => setBroken(true), []);
  return { src, broken, onError };
}
