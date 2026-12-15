// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Spec C, C4-06 acceptance 6: the stream URLs React builds, by its own builder
// (utils/mjpegStream.js::videoStreamUrl, the one builder of a stream URL) and its reader's per-attempt token
// (withStreamToken, attempt 1 at t = 1 ms): the scene camera with quality 70, the same topic given with its
// `/compressed` suffix, and the calibration preview (no quality, usePreviewStream.js). One JSON list on stdout.

import { importApp } from './app_source.mjs';

const { videoStreamUrl, withStreamToken } = await importApp('src/utils/mjpegStream.js');
const urls = [
  videoStreamUrl('/scene/image_raw', { quality: 70 }),
  videoStreamUrl('/scene/image_raw/compressed', { quality: 70 }),
  videoStreamUrl('/edubotics/calibration_preview'),
].map((url) => withStreamToken(url, 1, 1));
process.stdout.write(`${JSON.stringify(urls)}\n`);
