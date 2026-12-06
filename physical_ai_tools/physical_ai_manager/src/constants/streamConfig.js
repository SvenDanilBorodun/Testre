/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Audit F35: single source of truth for MJPEG stream quality.
// CameraFeedOverlay and ImageGridCell used to disagree (70 vs 50);
// pinning them here lets the teacher tune for school Wi-Fi.
export const STREAM_QUALITY = 70;

// Release 2.41.9: what a camera view says while its stream reader
// (hooks/useMjpegStream) has been reconnecting for a while without a frame.
// One sentence for every view that already shows a camera status in words
// (the Roboter-Studio feed, the Startseite hero's chip); the calibration
// preview keeps its own sentence (calibrationCopy.HANDHELD_PICTURE_MISSING).
export const STREAM_RECONNECTING_DE = 'Kamerabild wird neu verbunden …';
