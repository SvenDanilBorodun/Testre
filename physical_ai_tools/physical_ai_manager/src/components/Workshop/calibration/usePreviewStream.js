/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The hand-held lens step's live picture as a stream: the robot's own JPEGs
// (`handheld.preview.topic`, the calibration service's PREVIEW_TOPIC) through
// web_video_server, the bytes passed through, so the picture and the outlines
// the robot drew are one frame. Read by hooks/useMjpegStream (2.41.9), which
// sees every frame and reconnects by itself when the stream ends, breaks or
// stalls (it replaced this file's own retry after an `<img>` error, which never
// fired for a stream that ended); while the picture is lost the view says so.
// While the robot solves (its capture complete), the picture cannot come: the
// view pauses the reader (the last frame stays, no connection, no sentence).
// Shared by the two views that show it (HandheldView's KameraTafel and
// TablePlanView), so neither imports the other.

import { useRef } from 'react';
import useMjpegStream from '../../../hooks/useMjpegStream';
import { videoStreamUrl } from '../../../utils/mjpegStream';
import { videoStreamBase } from '../../../utils/piMode';

// The preview comes at most 5 times a second and pauses while the robot
// solves, so a quiet second or two is no stall; a camera stream's 4 s would
// reconnect a healthy preview.
export const PREVIEW_STALL_MS = 10000;

/**
 * `{ imgRef, streamUrl, lost }` of the stream of `topic` ('' streams nothing);
 * `paused` while the robot solves.
 */
export function usePreviewStream(topic, { paused = false } = {}) {
  const imgRef = useRef(null);
  const streamUrl = videoStreamUrl(topic, { base: videoStreamBase() });
  const { lost } = useMjpegStream(streamUrl, imgRef, { stallMs: PREVIEW_STALL_MS, paused });
  return { imgRef, streamUrl, lost };
}
