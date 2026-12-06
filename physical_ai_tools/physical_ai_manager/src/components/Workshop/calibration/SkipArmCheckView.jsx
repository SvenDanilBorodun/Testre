/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Skipping the arm check (owner request 2026-11-29): the calibration panel's
// way to Roboter Studio on the real robot without the arm moving on its own.
// Offered wherever the arm check is offered but the robot is not `ok`
// (calibrationModel's `canSkipArmCheck`). Collapsed it is one quiet button;
// open it names the risks, asks for „Ich habe die Risiken verstanden" and only
// then sends step `skip_arm_check`. The robot needs a MEASURED lens for it:
// until it reports one (`skipLensReady`) the box says so. „Kamera mit der Tafel
// vermessen" (the handheld step — the arm does not move there either) is
// always in reach from the box — beside the press with the print of the board,
// or, when the panel already shows that button, named instead of shown twice —
// since a refused skip can
// ask for it with a lens ready too (a camera swapped for another unit). The
// robot judges everything again; a refusal reads its own sentence (the
// panel's `answer`).

import React, { useEffect, useState } from 'react';
import Icon from '../../icons/Icon';
import KameraTafelLink from './KameraTafelLink';
import { CALIBRATION_DE } from './calibrationCopy';

const SECONDARY = 'inline-flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border '
  + 'border-[var(--line)] bg-white text-[var(--ink-3)] hover:bg-[var(--bg-sunk)] '
  + 'disabled:opacity-50 disabled:cursor-not-allowed';
const WARNING = 'inline-flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border '
  + 'bg-amber-600 text-white border-amber-600 hover:bg-amber-700 '
  + 'disabled:opacity-50 disabled:cursor-not-allowed';

/**
 * @param {object} props
 * @param {object} props.view            calibrationView(state)
 * @param {?string} props.blockedReason  why a press is not possible now (German), or null
 * @param {boolean} [props.pending]      the skip's answer is awaited
 * @param {function} props.onSkip        sends step `skip_arm_check`
 * @param {function} props.onHandheld    sends step `handheld`
 */
function SkipArmCheckView({ view, blockedReason = null, pending = false, onSkip, onHandheld }) {
  const [open, setOpen] = useState(false);
  const [understood, setUnderstood] = useState(false);

  // A new offer starts unticked: the risks are confirmed for one press, never carried over.
  useEffect(() => {
    if (!view.canSkipArmCheck) setUnderstood(false);
  }, [view.canSkipArmCheck]);

  if (!view.canSkipArmCheck) return null;

  if (!open) {
    return (
      <div>
        <button
          type="button"
          className={SECONDARY}
          aria-expanded={false}
          onClick={() => setOpen(true)}
        >
          <Icon name="skipForward" />
          {CALIBRATION_DE.SKIP_OPEN}
        </button>
      </div>
    );
  }

  const lensReady = view.skipLensReady;
  const canGo = lensReady && understood && !blockedReason && !pending;
  return (
    <section
      aria-labelledby="skip-arm-check-title"
      className="flex flex-col gap-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-3 text-sm text-amber-900"
    >
      <h3 id="skip-arm-check-title" className="flex items-center gap-1.5 font-semibold">
        <Icon name="warning" className="shrink-0" />
        {CALIBRATION_DE.SKIP_TITLE}
      </h3>
      <p>{CALIBRATION_DE.SKIP_INTRO}</p>
      <ul className="list-disc pl-5">
        {CALIBRATION_DE.SKIP_RISKS.map((line) => <li key={line}>{line}</li>)}
      </ul>
      <p>{CALIBRATION_DE.SKIP_LATER}</p>
      {!lensReady && (
        <p className="font-medium">
          {view.canStartHandheld ? CALIBRATION_DE.SKIP_NEEDS_LENS_BELOW : CALIBRATION_DE.SKIP_NEEDS_LENS}
        </p>
      )}
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={understood}
          disabled={!lensReady}
          onChange={(e) => setUnderstood(e.target.checked)}
        />
        <span>{CALIBRATION_DE.SKIP_CONFIRM}</span>
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className={WARNING}
          disabled={!canGo}
          title={blockedReason || undefined}
          onClick={onSkip}
        >
          <Icon name="skipForward" />
          {pending ? CALIBRATION_DE.SKIP_PENDING : CALIBRATION_DE.SKIP_GO}
        </button>
        {!view.canStartHandheld && (
          <button
            type="button"
            className={SECONDARY}
            disabled={!!blockedReason || pending}
            title={blockedReason || undefined}
            onClick={onHandheld}
          >
            <Icon name="camera" />
            {CALIBRATION_DE.HANDHELD_START}
          </button>
        )}
        {!view.canStartHandheld && <KameraTafelLink />}
        <button
          type="button"
          className={SECONDARY}
          onClick={() => { setOpen(false); setUnderstood(false); }}
        >
          {CALIBRATION_DE.SKIP_CANCEL}
        </button>
        {blockedReason && <span className="text-xs">{blockedReason}</span>}
      </div>
    </section>
  );
}

export default SkipArmCheckView;
