// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// „Roboter-Zustand" — a health check, not a dashboard.
//
// Explicitly NOT CPU / RAM / disk gauges. Three numbers a student cannot act
// on are three numbers that teach them to ignore this card; what they need to
// know is whether the thing in front of them will work, and if not, what to do
// about it. The decision lives in utils/homeHealth (pure, unit-tested); this
// file only renders it and supplies the one platform-dependent sentence.
//
// TWO rows read a value the page asks the robot for itself, and both for the
// same reason: the Redux value they would otherwise read is only ever
// populated by ANOTHER page, so on Start it is an initial value masquerading as
// a measurement.
//
// `state.ros.imageTopicList` is written by exactly one component —
// `ImageGrid.js`, on the Aufnahme / Inferenz tabs — and its initial state is
// `[]`, which is indistinguishable from "asked, and there are none". Reading it
// here would report „keine erkannt" on every fresh session. The page asks for
// the list once (hooks/useRobotImageTopics, shared with the hero's camera key
// since 2.41.9) and hands it down as `imageTopics`: null until answered.
//
// `setCalibrationStatus` is dispatched from exactly ONE place in the app —
// Roboter Studio's calibration panel (Workshop/calibration/CalibrationPanel.jsx)
// — so on the Start page those Redux flags are all `false` until the student
// has opened Roboter Studio in this session. Rendering „Kalibrierung fehlt"
// from that would be an invented claim about the rig, so this asks the robot
// once (/calibration/status is cheap: whether a valid arm check is stored) and
// shows „—" until it answers.
//
// Both are ONE shot per connection, never polled. Neither dispatches into
// Redux: these answers belong to this page, and writing `imageTopicList` from
// here would hand the Aufnahme tab a list it did not ask for.

import React, { useEffect, useMemo, useRef, useState } from 'react';
import clsx from 'clsx';
import { useSelector } from 'react-redux';

import { Card } from '../EbUI';
import { Led, Readout } from '../sucher';
import { useRosServiceCaller } from '../../hooks/useRosServiceCaller';
import { usePiMode, PI_PORT_BLOCKED_HINT, STATION_DOWN_HINT, STATION_LINK_HINT } from '../../utils/piMode';
import { expectedCameraRoles } from '../../utils/robotIdentity';
import {
  deriveHealth, VERDICT_LABEL_DE, OK, WARN, BAD, READY, LIMITED, NOT_READY,
} from '../../utils/homeHealth';

// Row light per state; unknown is the off light (never a colour, never a guess).
const ROW_LED = { [OK]: 'ok', [WARN]: 'warn', [BAD]: 'rec' };

const VERDICT_LED = { [READY]: 'ok', [LIMITED]: 'warn', [NOT_READY]: 'rec' };

/**
 * The German next step for a dead bridge, per platform.
 *
 * On an Orange Pi and in the native app's window the Windows wording („Umgebung
 * starten") names a desktop app the student does not have; `HeartbeatStatus`
 * already makes exactly this distinction, and the wording is shared from
 * utils/piMode so the two surfaces cannot drift apart.
 */
export function disconnectedHintDe({ piMode, stationMode, robotTierUp }) {
  if (stationMode) return robotTierUp ? STATION_LINK_HINT : STATION_DOWN_HINT;
  if (piMode) {
    return robotTierUp
      ? PI_PORT_BLOCKED_HINT
      : 'Die Roboter-Umgebung läuft nicht. Starte sie im Tab „System".';
  }
  return 'Die Umgebung läuft nicht. Öffne EduBotics auf dem Desktop und klicke „Umgebung starten".';
}

export default function HealthCard({ jointsLive = null, cloudOnly = false, imageTopics = null }) {
  const { piMode, stationMode, agentStatus } = usePiMode();
  const { getCalibrationStatus } = useRosServiceCaller();

  const heartbeatStatus = useSelector((s) => s.tasks.heartbeatStatus);
  const caps = useSelector((s) => s.tasks.taskStatus.capabilities);
  const errorText = useSelector((s) => s.tasks.taskStatus.error);

  const connected = heartbeatStatus === 'connected';
  // Both null until the robot answers. `calibration` is never an object of
  // falses and `cameraCount` is never 0 before the service replies — either
  // would read as "measured, and there is nothing".
  const [calibration, setCalibration] = useState(null);
  const cameraCount = Array.isArray(imageTopics) ? imageTopics.length : null;
  // The latest caller, read by the one-shot effect without re-running it: an
  // effect keyed on the function's identity was cancelled by any re-render while
  // the ask was in flight, and its guard never asked again, so the answer was
  // dropped and the row stayed „—" (seen once the page re-rendered more often).
  const askCalibrationRef = useRef(getCalibrationStatus);
  useEffect(() => { askCalibrationRef.current = getCalibrationStatus; }, [getCalibrationStatus]);

  // One shot per connection. Re-asked when the bridge comes back, because a
  // reconnect usually means the stack restarted and the answer may have
  // changed; NOT polled, in line with the rest of this page.
  useEffect(() => {
    if (cloudOnly || !connected) {
      setCalibration(null);
      return undefined;
    }
    let cancelled = false;
    (async () => {
      try {
        const res = await askCalibrationRef.current();
        if (cancelled || !res) return;
        setCalibration({
          intrinsic: !!res.has_scene_intrinsics,
          handeye: !!res.has_scene_handeye,
          table: !!res.has_table_plane,
        });
      } catch {
        // Leave it null: „—" is the honest answer to a question that failed.
        if (!cancelled) setCalibration(null);
      }
    })();
    return () => { cancelled = true; };
  }, [cloudOnly, connected]);

  const health = useMemo(() => {
    const roles = expectedCameraRoles(caps);
    return deriveHealth({
      connected,
      jointsLive,
      cameraCount,
      expectedCameras: roles ? roles.length : null,
      calibration,
      // A profile without Roboter Studio never runs the calibration, so
      // the row would be permanently „—". Absent caps keep it visible: hiding a
      // row on missing information is itself a claim.
      showCalibration: caps ? caps.roboter_studio !== false : true,
      errorText,
      cloudOnly,
    });
  }, [connected, jointsLive, cameraCount, caps, calibration, errorText, cloudOnly]);

  const hint = health.hint
    ? {
      ...health.hint,
      body: health.hint.body
        || disconnectedHintDe({ piMode, stationMode, robotTierUp: !!(agentStatus && agentStatus.robot_tier_up) }),
    }
    : null;

  return (
    <Card
      title="Roboter-Zustand"
      right={(
        <Readout size="sm" led={VERDICT_LED[health.verdict] || 'off'}>
          {VERDICT_LABEL_DE[health.verdict]}
        </Readout>
      )}
      className="su-health h-full"
    >
      <ul className="su-health__rows">
        {health.rows.map((row) => (
          <li key={row.key} className="su-health__row">
            <Led tone={ROW_LED[row.state] || 'off'} />
            <span className="su-health__label">{row.label}</span>
            <span className="su-health__value">{row.value}</span>
          </li>
        ))}
      </ul>

      {hint && (
        <div
          className={clsx(
            'su-health__hint',
            hint.tone === BAD
              ? 'bg-[var(--danger-wash)] text-[color:var(--danger)]'
              : 'bg-[var(--amber-wash)] text-[color:var(--amber)]',
          )}
        >
          <div className="text-[13.5px] font-semibold leading-snug">{hint.title}</div>
          {hint.body && <p className="text-[13px] leading-snug mt-1">{hint.body}</p>}
        </div>
      )}
    </Card>
  );
}
