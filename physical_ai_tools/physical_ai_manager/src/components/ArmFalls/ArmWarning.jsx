// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// What somebody beside the arm has to know right now, above every tab and before
// any login (spec C, C4-08b): the station says it for exactly as long as it is
// true (`arm.warning` in /status), so nothing here remembers it or takes it away.
// Only the station's own silence is this page's to say. Every other host's status
// has no such word, and nothing is drawn.

import React, { useEffect, useState } from 'react';
import { usePiMode } from '../../utils/piMode';
import { readStation } from '../System/stationModel';
import Icon from '../icons/Icon';
import { STATION_SILENT_ARM_DE } from './armFallsCopy';

// One answer that came late is no silence. The board holds the arm for minutes.
export const SILENT_AFTER_MS = 10000;

export default function ArmWarning() {
  const { agentStatus, agentReachable } = usePiMode();
  const [silent, setSilent] = useState(false);
  useEffect(() => {
    setSilent(false);
    if (agentReachable !== false) return undefined;
    const timer = setTimeout(() => setSilent(true), SILENT_AFTER_MS);
    return () => clearTimeout(timer);
  }, [agentReachable]);

  if (agentStatus?.host_kind !== 'windows') return null;
  const station = readStation(agentStatus);
  const text = silent && (station.active || station.armWarning) ? STATION_SILENT_ARM_DE : station.armWarning;
  if (!text) return null;
  return (
    <div role="alert" data-testid="arm-warning" className="arm-warning shrink-0 mx-4 mt-3 rounded-[12px] bg-[var(--danger-wash)] px-3 py-2 text-sm font-medium text-[color:var(--danger)] flex items-start gap-2">
      <Icon name="warning" size={16} className="mt-0.5 shrink-0" />
      <span>{text}</span>
    </div>
  );
}
