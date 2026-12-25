// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The X of the native app's window (spec C, C4-12, RC-8). The host raises
// `edubotics:close-requested` and reads from `preventDefault()` whether the page
// takes it; where nobody does (no page, a page that crashed, a station this page
// knows to be silent) it asks in the window itself (native/host).
//
// Closing ends the robot's environment exactly as „Stoppen" does, and no other
// way: `POST /host/close` ends it, and the station then tells the host to go. The
// questions are „Stoppen"'s own (the tower's) and, for an arm that is or may be
// under power, one more than „Stoppen" asks: that nobody holds it afterwards is
// what `arm.warning` says on every tab, and there is no tab any more.
// A question, never a guard (Rule §2). Once it is answered there is no way back:
// a recording is being saved, and the window stays until the station has ended.

import React, { useCallback, useEffect, useRef, useState } from 'react';
import ReactDOM from 'react-dom';

import { usePiMode } from '../utils/piMode';
import useTowerState, {
  stopNeedsTowerWarning, TOWER_ARM_PROFILE, towerTierRunning, useOptionalRosbridgeUrl,
  useRunningSceneProfile,
} from '../hooks/useTowerState';
import ArmFallsDialog, { armMayFall } from './ArmFalls/ArmFallsDialog';
import { STATION_ARM_DE, STATION_ARM_TITLE_DE } from './ArmFalls/armFallsCopy';
import { TowerStopDialog } from './TowerHint/TowerHint';
import { readStation, STATION_DE } from './System/stationModel';
import Icon from './icons/Icon';

export const CLOSE_EVENT = 'edubotics:close-requested';

// The host says the same where the page cannot (native/host/edubotics_host/texts_de.py,
// native/tests/test_host_session.py).
export const CLOSE_DE = Object.freeze({
  running:
    'Eine hier gestartete Roboter-Umgebung wird beim Schließen beendet, eine laufende Aufnahme wird vorher noch gespeichert, '
    + 'wenn das noch geht. Den Roboterarm hält danach niemand mehr. Steht er unter Strom, können sich seine Motoren jederzeit '
    + 'abschalten, dann fällt er. Fass ihn erst an, wenn EduBotics beendet ist: Halte ihn dann fest oder lege ihn ab, keine Hand darunter.',
  anyway: 'Trotzdem schließen',
  title: 'EduBotics wird beendet',
  closing:
    'Eine laufende Aufnahme wird vorher noch gespeichert, wenn das noch geht. Das kann bis zu drei Minuten dauern. Danach '
    + 'schließt sich dieses Fenster von selbst.',
  refusedTitle: 'EduBotics konnte nicht beendet werden',
  refused: 'Die Roboter-Umgebung ließ sich nicht beenden. Bitte noch einmal versuchen.',
});

// What „bis zu drei Minuten" promises: a station that hangs answers no request,
// and the student read „wird beendet" for ever.
export const CLOSING_MS = 180_000;

/** Which question is true for the arm, from what the station says now; '' for none. */
function questionFor(status, towerAsks) {
  // No word of the station: its environment may run, and the arm counts as held.
  if (!status) return 'running';
  const { active } = readStation(status);
  // Another account has the robot: this app holds nothing of it.
  if (!active && status.kit?.holder) return '';
  if (!armMayFall(status)) return '';
  if (towerAsks) return 'tower';
  return active ? 'running' : 'rest';
}

async function endTheApp(force) {
  try {
    const answer = await fetch('/api/system/host/close', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(force ? { force: true } : {}),
      signal: AbortSignal.timeout(CLOSING_MS),
    });
    if (answer.ok) return null;
    const said = await answer.json().catch(() => null);
    return said?.message || CLOSE_DE.refused;
  } catch {
    return STATION_DE.unreachable;
  }
}

export default function StationCloseGuard() {
  const { agentStatus, agentReachable, refreshAgentStatus } = usePiMode();
  // 'idle', 'asked' (the station is), 'running' / 'rest' / 'tower' (a question), 'closing', 'refused'.
  const [phase, setPhase] = useState('idle');
  const [refusal, setRefusal] = useState('');

  // As on the System tab: the tower is the RUNNING tier's (SystemPage.js, X-C5).
  const v1TierRunning = !!agentStatus?.robot_tier_up && agentStatus?.robot_type === TOWER_ARM_PROFILE;
  const rosbridgeUrl = useOptionalRosbridgeUrl();
  const towerState = useTowerState({ enabled: v1TierRunning, rosbridgeUrl });
  const statement = useRunningSceneProfile({ enabled: v1TierRunning, rosbridgeUrl });

  // The host's event comes once a press, from outside React: it reads what is so at that moment.
  const now = useRef({});
  now.current = { agentReachable, refreshAgentStatus, towerState, statement };
  const at = useRef('idle');
  const go = useCallback((next) => { at.current = next; setPhase(next); }, []);

  const close = useCallback(async (force = false) => {
    go('closing');
    const why = await endTheApp(force);
    if (why === null) return;
    setRefusal(why);
    go('refused');
  }, [go]);

  useEffect(() => {
    const onClose = async (event) => {
      if (now.current.agentReachable === false) {
        // What the page could send reaches nobody. The host has a line of its own to the station.
        if (at.current !== 'closing') go('idle');
        return;
      }
      event.preventDefault();
      if (at.current !== 'idle') return;
      go('asked');
      const status = await now.current.refreshAgentStatus();
      if (at.current !== 'asked') return;
      const { towerState: verdict, statement: runs } = now.current;
      const towerAsks = !!status?.robot_tier_up && status.robot_type === TOWER_ARM_PROFILE
        && towerTierRunning({ towerState: verdict, statement: runs, stored: status.scene_camera_profile })
        && stopNeedsTowerWarning(verdict);
      const question = questionFor(status, towerAsks);
      if (question) go(question);
      else close();
    };
    window.addEventListener(CLOSE_EVENT, onClose);
    return () => window.removeEventListener(CLOSE_EVENT, onClose);
  }, [close, go]);

  const cancel = useCallback(() => go('idle'), [go]);
  return (
    <>
      <TowerStopDialog open={phase === 'tower'} profile={TOWER_ARM_PROFILE} onCancel={cancel} onConfirm={() => close()} />
      <ArmFallsDialog
        open={phase === 'running' || phase === 'rest'}
        idPrefix="station-close"
        title={STATION_ARM_TITLE_DE}
        text={phase === 'rest' ? STATION_ARM_DE : CLOSE_DE.running}
        confirmLabel={CLOSE_DE.anyway}
        onCancel={cancel}
        onConfirm={() => close()}
      />
      <ArmFallsDialog
        open={phase === 'refused'}
        idPrefix="station-refused"
        title={CLOSE_DE.refusedTitle}
        text={refusal}
        confirmLabel={CLOSE_DE.anyway}
        onCancel={cancel}
        onConfirm={() => close(true)}
      />
      {phase === 'closing' && <Closing />}
    </>
  );
}

function Closing() {
  const box = useRef(null);
  useEffect(() => { box.current?.focus(); }, []);
  // The page underneath hears no key: the space bar would begin a recording.
  const swallow = (event) => { event.preventDefault(); event.stopPropagation(); };
  return ReactDOM.createPortal(
    <div
      ref={box}
      tabIndex={-1}
      role="status"
      data-testid="station-closing"
      onKeyDown={swallow}
      className="fixed inset-0 z-[70] flex flex-col items-center justify-center gap-4 bg-[var(--su-body)] p-8 text-center outline-none"
    >
      <Icon name="loading" size={28} className="animate-spin text-teal-500" />
      <h1 className="su-serif text-[40px] leading-none text-[var(--su-ink)]">{CLOSE_DE.title}</h1>
      <p className="max-w-md text-sm text-[var(--ink-2)]">{CLOSE_DE.closing}</p>
    </div>,
    document.body,
  );
}
