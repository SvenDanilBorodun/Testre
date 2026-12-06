/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// A top-down sketch of the table for one spot of „Kamera mit der Tafel
// vermessen" (72 × 56): the robot's base, the camera tower's foot and where the
// board goes — a flat spot filled, a standing one outlined with its foot (the
// edge on the table, the robot's `footprint` lists it first) drawn thick and a
// short line from the foot's middle the way the markers look (`facing_deg`).
// Drawn in the SAME turn as the picture: the camera's view is sx = −y,
// sy = −x (fixture frame F, metres); turned by 180 it is the student's in front
// of the robot, sx = y, sy = x.

import React from 'react';

const TOWER_F = [-0.1, 0.1];         // scene_fixture.LENS_F's x, y: the camera tower's foot
const TOWER_SIZE_M = 0.05;
const BASE_RADIUS_M = 0.06;
const FACING_M = 0.08;
const REGION_F = { xMin: -0.35, xMax: 0.55, yMin: -0.55, yMax: 0.55 };

/** A point ``[x, y]`` of F in the sketch's coordinates for the picture's turn (0 or 180). */
export function pictogramPoint([x, y], rotationDeg) {
  return rotationDeg === 180 ? [y, x] : [-y, -x];
}

function viewBoxOf(rotationDeg) {
  const w = REGION_F.yMax - REGION_F.yMin;
  const h = REGION_F.xMax - REGION_F.xMin;
  return rotationDeg === 180 ? `${REGION_F.yMin} ${REGION_F.xMin} ${w} ${h}` : `${-REGION_F.yMax} ${-REGION_F.xMax} ${w} ${h}`;
}

const pointsOf = (pts) => pts.map(([u, v]) => `${u},${v}`).join(' ');

function SpotPictogram({ spot, rotationDeg }) {
  const at = (p) => pictogramPoint(p, rotationDeg);
  const [bx, by] = at([0, 0]);
  const [tx, ty] = at(TOWER_F);
  const footprint = spot.footprint.map(at);
  const standing = spot.kind === 'stand';
  let foot = null;
  let facing = null;
  if (standing) {
    foot = [footprint[0], footprint[1]];
    if (Number.isFinite(spot.facingDeg)) {
      const mid = [(spot.footprint[0][0] + spot.footprint[1][0]) / 2, (spot.footprint[0][1] + spot.footprint[1][1]) / 2];
      const rad = (spot.facingDeg * Math.PI) / 180;
      facing = [at(mid), at([mid[0] + FACING_M * Math.cos(rad), mid[1] + FACING_M * Math.sin(rad)])];
    }
  }
  return (
    <svg
      role="img"
      aria-label={spot.label}
      data-rotation={rotationDeg}
      width={72}
      height={56}
      viewBox={viewBoxOf(rotationDeg)}
      className="shrink-0 rounded bg-[var(--bg-sunk)]"
    >
      <circle cx={bx} cy={by} r={BASE_RADIUS_M} className="fill-[var(--ink-3)]" />
      <rect
        x={tx - TOWER_SIZE_M / 2}
        y={ty - TOWER_SIZE_M / 2}
        width={TOWER_SIZE_M}
        height={TOWER_SIZE_M}
        className="fill-[var(--ink)]"
      />
      <polygon
        points={pointsOf(footprint)}
        strokeWidth={1.5}
        vectorEffect="non-scaling-stroke"
        className={standing ? 'fill-none stroke-[var(--accent)]' : 'fill-[var(--accent)] opacity-60'}
      />
      {foot && (
        <line
          x1={foot[0][0]} y1={foot[0][1]} x2={foot[1][0]} y2={foot[1][1]}
          strokeWidth={4}
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
          className="stroke-[var(--accent)]"
        />
      )}
      {facing && (
        <line
          x1={facing[0][0]} y1={facing[0][1]} x2={facing[1][0]} y2={facing[1][1]}
          strokeWidth={1.5}
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
          className="stroke-[var(--accent)]"
        />
      )}
    </svg>
  );
}

export default SpotPictogram;
