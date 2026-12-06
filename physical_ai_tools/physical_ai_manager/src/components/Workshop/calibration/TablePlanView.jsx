/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// „Kamera mit der Tafel vermessen": the Kamera-Tafel never leaves the table.
// The robot shows its resting spots one after another and takes the photo
// itself once the board lies where the glowing frame is (handheld.py's table
// plan). This view shows what the robot says (its `handheld` state, with a
// `plan`), top to bottom:
//   * the intro and the print of the board (KameraTafelLink);
//   * the LIVE PICTURE (the robot's own JPEGs, its tags outlined orange, green
//     while the board lies in place) with the spot's GHOST over it — the sheet
//     the robot computes in capture pixels, drawn in an SVG of the capture's
//     size (no scaling arithmetic here), dashed and pulsing in the accent
//     colour, solid emerald while the robot says `in_place`; a standing spot's
//     foot drawn thick. The whole picture is turned by the robot's
//     `view_rotation_deg` (180: as the student in front of the robot sees the
//     table), „Bild drehen" turns it back; the turn is the page's own, never
//     stored;
//   * the robot's ONE hint line (a live region) and the photos counted;
//   * the plan: every spot with a sketch of the table in the same turn, its
//     words and its state, the current one marked as the step;
//   * „Bild drehen", „Diesen Platz überspringen", „Abbrechen".

import React, { useState } from 'react';
import Icon from '../../icons/Icon';
import KameraTafelLink from './KameraTafelLink';
import SpotPictogram from './SpotPictogram';
import { usePreviewStream } from './usePreviewStream';
import { CALIBRATION_DE, fillDe } from './calibrationCopy';

const KEY = 'inline-flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-[var(--line)] '
  + 'bg-white text-[var(--ink-3)] hover:bg-[var(--bg-sunk)] disabled:opacity-50 disabled:cursor-not-allowed';

const STATUS_WORD = {
  done: CALIBRATION_DE.TABLE_SPOT_DONE,
  skipped: CALIBRATION_DE.TABLE_SPOT_SKIPPED,
  open: CALIBRATION_DE.TABLE_SPOT_OPEN,
  active: CALIBRATION_DE.TABLE_SPOT_ACTIVE,
};

const pointsOf = (pts) => pts.map(([u, v]) => `${u},${v}`).join(' ');

function Ghost({ ghost, inPlace }) {
  const [w, h] = ghost.image;
  const colour = inPlace ? 'stroke-emerald-600' : 'stroke-[var(--accent)] motion-safe:animate-pulse';
  return (
    <svg
      role="img"
      aria-label={CALIBRATION_DE.TABLE_GHOST}
      viewBox={`0 0 ${w} ${h}`}
      preserveAspectRatio="none"
      className="pointer-events-none absolute inset-0 h-full w-full"
    >
      <polygon
        points={pointsOf(ghost.sheet)}
        strokeWidth={6}
        strokeDasharray={inPlace ? undefined : '18 12'}
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
        className={`fill-white/10 ${colour}`}
      />
      {ghost.foot && (
        <line
          x1={ghost.foot[0][0]} y1={ghost.foot[0][1]} x2={ghost.foot[1][0]} y2={ghost.foot[1][1]}
          strokeWidth={12}
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
          className={inPlace ? 'stroke-emerald-600' : 'stroke-[var(--accent)]'}
        />
      )}
    </svg>
  );
}

function Picture({ handheld, rotation }) {
  const { preview, ghost, match } = handheld;
  // While the robot solves (no spot open) the picture cannot come: paused.
  const stream = usePreviewStream(preview ? preview.topic : '', { paused: Boolean(handheld.captureComplete) });
  const ratio = preview ? `${preview.width} / ${preview.height}` : `${ghost ? ghost.image[0] : 16} / ${ghost ? ghost.image[1] : 9}`;
  return (
    <figure className="flex flex-col gap-1">
      <div className="relative w-full overflow-hidden rounded-md bg-black" style={{ aspectRatio: ratio }}>
        <div
          data-testid="table-picture"
          data-rotation={rotation}
          className="absolute inset-0"
          style={{ transform: `rotate(${rotation}deg)` }}
        >
          {preview && stream.streamUrl && (
            <img
              ref={stream.imgRef}
              data-stream={stream.streamUrl}
              alt={CALIBRATION_DE.HANDHELD_PICTURE}
              className="absolute inset-0 block h-full w-full object-fill"
            />
          )}
          {ghost && <Ghost ghost={ghost} inPlace={match === 'in_place'} />}
        </div>
        {preview && stream.lost && (
          <p className="absolute inset-0 flex items-center justify-center bg-black/60 text-sm text-white/80">
            {CALIBRATION_DE.HANDHELD_PICTURE_MISSING}
          </p>
        )}
      </div>
      <figcaption className="text-xs text-[var(--ink-3)]">{CALIBRATION_DE.HANDHELD_PICTURE}</figcaption>
    </figure>
  );
}

function PlanList({ plan, rotation }) {
  return (
    <ol aria-label={CALIBRATION_DE.TABLE_PLAN} className="m-0 flex list-none flex-col gap-1.5 p-0">
      {plan.map((spot) => {
        const active = spot.status === 'active';
        return (
          <li
            key={spot.name}
            data-spot={spot.name}
            data-status={spot.status}
            aria-current={active ? 'step' : undefined}
            className={'flex items-center gap-2 rounded-md border px-2 py-1.5 text-sm '
              + (active ? 'border-2 border-[var(--accent)] bg-white' : 'border-[var(--line)]')}
          >
            <SpotPictogram spot={spot} rotationDeg={rotation} />
            <span className="flex-1 text-[var(--ink)]">{spot.label}</span>
            <span
              className={'inline-flex items-center gap-1 text-xs '
                + (spot.status === 'done' ? 'text-emerald-700' : 'text-[var(--ink-3)]')}
            >
              {spot.status === 'done' && <Icon name="check" />}
              {STATUS_WORD[spot.status]}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function TablePlanView({ handheld, onCancel, onSkipSpot, disabled = false }) {
  const [rotation, setRotation] = useState(handheld.viewRotationDeg === 0 ? 0 : 180);
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-[var(--ink-3)]">{CALIBRATION_DE.TABLE_INTRO}</p>
      <KameraTafelLink />
      <Picture handheld={handheld} rotation={rotation} />
      <p
        role="status"
        aria-live="polite"
        data-hint={handheld.hint ? handheld.hint.code : ''}
        className="min-h-[1.5rem] rounded-md bg-[var(--bg-sunk)] px-3 py-2 text-base font-medium text-[var(--ink)]"
      >
        {handheld.hint ? handheld.hint.message : ''}
      </p>
      <p className="text-sm font-medium text-[var(--ink)]">
        {fillDe(CALIBRATION_DE.HANDHELD_PHOTOS, { k: handheld.photos, n: handheld.photosNeeded })}
      </p>
      <PlanList plan={handheld.plan} rotation={rotation} />
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={KEY} onClick={() => setRotation((r) => (r === 180 ? 0 : 180))}>
          <Icon name="rotateView" />
          {CALIBRATION_DE.TABLE_ROTATE}
        </button>
        <button
          type="button"
          className={KEY}
          disabled={disabled || handheld.spot === null}
          onClick={onSkipSpot}
        >
          <Icon name="skipForward" />
          {CALIBRATION_DE.TABLE_SKIP}
        </button>
        <button type="button" className={KEY} disabled={disabled} onClick={onCancel}>
          <Icon name="close" />
          {CALIBRATION_DE.HANDHELD_CANCEL}
        </button>
      </div>
    </div>
  );
}

export default TablePlanView;
