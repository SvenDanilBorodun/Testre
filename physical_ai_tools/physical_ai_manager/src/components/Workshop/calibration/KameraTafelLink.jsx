/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// „Kamera-Tafel drucken (PDF)": the classroom kit's own print of the board
// (public/kamera_tafel.pdf is byte for byte classroom_kit/kamera_tafel.pdf,
// robotis_ai_setup/tests/test_scene_mat_generator.py), served by all three
// nginx images as a static file. The student needs it BEFORE pressing start,
// so it stands next to every start of the step and in the step itself. A new
// tab: in the Windows student window it opens in the system browser like every
// other external link of the page.

import React from 'react';
import Icon from '../../icons/Icon';
import { CALIBRATION_DE } from './calibrationCopy';

export const KAMERA_TAFEL_PDF = '/kamera_tafel.pdf';

function KameraTafelLink() {
  return (
    <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm">
      <a
        href={KAMERA_TAFEL_PDF}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center gap-1 text-[var(--accent)] underline-offset-2 hover:underline focus-visible:underline"
      >
        <Icon name="download" />
        {CALIBRATION_DE.TABLE_PDF}
      </a>
      <span className="text-xs text-[var(--ink-3)]">{CALIBRATION_DE.TABLE_PDF_HINT}</span>
    </p>
  );
}

export default KameraTafelLink;
