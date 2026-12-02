/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The hand-held lens step of the calibration panel (spec 40 S4, decision D9's
// fallback; the Kamera-Tafel, release 2.41.4). The student holds the printed
// board in front of the tower camera; the robot takes the photos itself and
// names the next need. This view shows what the robot says:
//   * the LIVE PICTURE (the robot's `handheld.preview`): the whole tower-camera
//     frame, reduced, with the tags the robot recognised IN THAT FRAME outlined
//     by the robot (web_video_server streams the robot's JPEGs unchanged, so
//     picture and outlines are one frame); over it the 4 × 3 image areas, a
//     tick on every area the board's corners reached, the next area marked;
//   * the ONE hint line the robot chooses (`handheld.hint`), a live region;
//   * the progress: photos, the four tilts, near and far;
//   * „Abbrechen" (/calibration/cancel: nothing written).
// A robot from before 2.41.4 sends no picture: the view draws its grid of
// filled cells as before (its step still uses the clip-on target).

import React, { useEffect, useMemo, useState } from 'react';
import Icon from '../../icons/Icon';
import { videoStreamBase } from '../../../utils/piMode';
import {
  CALIBRATION_DE,
  HANDHELD_AREA_COLS_DE,
  HANDHELD_AREA_ROWS_DE,
  fillDe,
} from './calibrationCopy';

// The robot's size classes of the plate step (handheld.py before 2.41.4): 0 = farther away, 1 = near.
const SIZE_CLASSES = [
  { size: 1, label: CALIBRATION_DE.HANDHELD_CELL_NEAR },
  { size: 0, label: CALIBRATION_DE.HANDHELD_CELL_FAR },
];
const TILT_EDGES = ['left', 'right', 'top', 'bottom'];

const CANCEL = 'inline-flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-[var(--line)] '
  + 'bg-white text-[var(--ink-3)] hover:bg-[var(--bg-sunk)] disabled:opacity-50';

function areaName(col, row) {
  return `${HANDHELD_AREA_ROWS_DE[row] || ''}, ${HANDHELD_AREA_COLS_DE[col] || ''}`;
}

function CancelButton({ onCancel, disabled }) {
  return (
    <div>
      <button type="button" onClick={onCancel} disabled={disabled} className={CANCEL}>
        <Icon name="close" />
        {CALIBRATION_DE.HANDHELD_CANCEL}
      </button>
    </div>
  );
}

// ── a robot before 2.41.4: the grid of filled cells ──────────────────────────
function PlateGrid({ handheld, onCancel, disabled }) {
  const filled = new Set((handheld ? handheld.filled : []).map(([c, r, s]) => `${c}:${r}:${s}`));
  const cols = handheld ? handheld.cols : 4;
  const rows = handheld ? handheld.rows : 3;
  const cells = [];
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      cells.push(
        <div key={`${c}:${r}`} className="flex flex-col gap-0.5 rounded border border-[var(--line)] p-0.5">
          {SIZE_CLASSES.map(({ size, label }) => {
            const on = filled.has(`${c}:${r}:${size}`);
            return (
              <span
                key={size}
                data-filled={on ? 'true' : 'false'}
                title={label}
                className={'h-3 rounded-sm ' + (on ? 'bg-[var(--accent)]' : 'bg-[var(--bg-sunk)]')}
              />
            );
          })}
        </div>,
      );
    }
  }
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-[var(--ink-3)]">{CALIBRATION_DE.HANDHELD_HINT}</p>
      <div
        role="group"
        aria-label={CALIBRATION_DE.HANDHELD_GRID}
        className="grid max-w-xs gap-1"
        style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}
      >
        {cells}
      </div>
      <CancelButton onCancel={onCancel} disabled={disabled} />
    </div>
  );
}

// A picture that did not come is asked for again after this long (a stream that broke while the step runs:
// web_video_server restarted, the link dropped for a moment); the message stands meanwhile.
export const PICTURE_RETRY_MS = 3000;

// ── the Kamera-Tafel: the live picture ───────────────────────────────────────
function LivePicture({ handheld }) {
  const { preview, cols, rows } = handheld;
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
      + `&topic=${preview.topic}&t=${Date.now()}-${attempt}`,
    [preview.topic, attempt],
  );
  const done = new Set((handheld.areasDone || []).map(([c, r]) => `${c}:${r}`));
  const next = handheld.next && handheld.next.kind === 'area' ? `${handheld.next.area[0]}:${handheld.next.area[1]}` : null;
  const cells = [];
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      const key = `${c}:${r}`;
      const isDone = done.has(key);
      const isNext = key === next;
      const label = fillDe(isDone ? CALIBRATION_DE.HANDHELD_AREA_DONE
        : (isNext ? CALIBRATION_DE.HANDHELD_AREA_NEXT : CALIBRATION_DE.HANDHELD_AREA_OPEN), { area: areaName(c, r) });
      cells.push(
        <li
          key={key}
          data-area={key}
          data-done={isDone ? 'true' : 'false'}
          data-next={isNext ? 'true' : 'false'}
          aria-label={label}
          className={'relative ' + (isNext
            ? 'border-4 border-[var(--accent)] bg-white/10 motion-safe:animate-pulse'
            : 'border border-white/40')}
        >
          {isDone && (
            <span className="absolute right-1 top-1 rounded-full bg-emerald-600 p-0.5 text-white">
              <Icon name="check" />
            </span>
          )}
        </li>,
      );
    }
  }
  return (
    <figure className="flex flex-col gap-1">
      <div className="relative w-full overflow-hidden rounded-md bg-black" style={{ aspectRatio: `${preview.width} / ${preview.height}` }}>
        {broken ? (
          <p className="absolute inset-0 flex items-center justify-center text-sm text-white/80">
            {CALIBRATION_DE.HANDHELD_PICTURE_MISSING}
          </p>
        ) : (
          <img
            src={src}
            alt={CALIBRATION_DE.HANDHELD_PICTURE}
            onError={() => setBroken(true)}
            className="absolute inset-0 block h-full w-full object-fill"
          />
        )}
        <ol
          aria-label={CALIBRATION_DE.HANDHELD_GRID}
          className="pointer-events-none absolute inset-0 m-0 grid list-none p-0"
          style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`,
            gridTemplateRows: `repeat(${rows}, minmax(0, 1fr))` }}
        >
          {cells}
        </ol>
      </div>
      <figcaption className="text-xs text-[var(--ink-3)]">{CALIBRATION_DE.HANDHELD_PICTURE}</figcaption>
    </figure>
  );
}

function Chip({ done, children }) {
  return (
    <span
      data-done={done ? 'true' : 'false'}
      className={'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs '
        + (done ? 'border-emerald-600 text-emerald-700' : 'border-[var(--line)] text-[var(--ink-3)]')}
    >
      {done && <Icon name="check" />}
      {children}
    </span>
  );
}

function Progress({ handheld }) {
  const tilts = handheld.tilts || {};
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <p className="font-medium text-[var(--ink)]">
        {fillDe(handheld.photos < handheld.photosNeeded ? CALIBRATION_DE.HANDHELD_PHOTOS
          : CALIBRATION_DE.HANDHELD_PHOTOS_ENOUGH, { k: handheld.photos, n: handheld.photosNeeded })}
      </p>
      <div role="group" aria-label={CALIBRATION_DE.HANDHELD_TILTS} className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs text-[var(--ink-3)]">{CALIBRATION_DE.HANDHELD_TILTS}:</span>
        {TILT_EDGES.map((edge) => (
          <Chip key={edge} done={(tilts[edge] || 0) >= handheld.tiltPhotos}>
            {CALIBRATION_DE.HANDHELD_TILT_EDGES[edge]}
          </Chip>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Chip done={handheld.near >= handheld.distancePhotos}>
          {fillDe(CALIBRATION_DE.HANDHELD_NEAR, { k: Math.min(handheld.near, handheld.distancePhotos),
            n: handheld.distancePhotos })}
        </Chip>
        <Chip done={handheld.far >= handheld.distancePhotos}>
          {fillDe(CALIBRATION_DE.HANDHELD_FAR, { k: Math.min(handheld.far, handheld.distancePhotos),
            n: handheld.distancePhotos })}
        </Chip>
      </div>
    </div>
  );
}

function KameraTafel({ handheld, onCancel, disabled }) {
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-[var(--ink-3)]">{CALIBRATION_DE.HANDHELD_INTRO}</p>
      <LivePicture handheld={handheld} />
      <p
        role="status"
        aria-live="polite"
        data-hint={handheld.hint ? handheld.hint.code : ''}
        className="min-h-[1.5rem] rounded-md bg-[var(--bg-sunk)] px-3 py-2 text-base font-medium text-[var(--ink)]"
      >
        {handheld.hint ? handheld.hint.message : ''}
      </p>
      {Number.isFinite(handheld.photos) && <Progress handheld={handheld} />}
      <CancelButton onCancel={onCancel} disabled={disabled} />
    </div>
  );
}

function HandheldView({ handheld, onCancel, disabled = false }) {
  if (handheld && handheld.preview) {
    return <KameraTafel handheld={handheld} onCancel={onCancel} disabled={disabled} />;
  }
  return <PlateGrid handheld={handheld} onCancel={onCancel} disabled={disabled} />;
}

export default HandheldView;
