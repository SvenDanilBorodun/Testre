// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The V1's live camera-tower hint (spec 40 WP-HINT, 52 §5.3–§5.5; decisions
// D56, D57 Q1, D88). The robot judges; the page only shows what it said and
// holds the action back while the robot would refuse it anyway:
//   * TowerHint — the animation: a render of the real V1 URDF with the tower
//     (WP-ART; robotAssets.js `towerHintPicture`), stepped by CSS. Reduced
//     motion shows the last frame — the safe pose — standing still.
//   * TowerActivationHint — the Startseite's panel while /edubotics/tower_state
//     is not `clear`: the sentence and the way out of an energised arm that
//     lies back (52 §5.4): „Arm lockern", then „Ich halte ihn" =
//     /workshop/hand_guide(true) with JogPanel's keepalive, the student lays
//     it forward, „Arm festsetzen" = hand_guide(false). No new torque path and
//     no new service: the arbiter, its 30 s idle re-torque, the driver's
//     `Goal = Present` seeding, its edge refusal and its post-energise abort
//     are all the existing ones.
//   * TowerStopDialog — „Stoppen" asks first unless the limp arm would fall
//     forward. It speaks of the tower only while the robot says `back`.

import React, { useCallback, useEffect, useRef, useState } from 'react';
import clsx from 'clsx';

import ArmFallsDialog from '../ArmFalls/ArmFallsDialog';
import { STATION_ARM_TITLE_DE } from '../ArmFalls/armFallsCopy';
import { Btn } from '../EbUI';
import { towerHintPicture } from '../icons/robotAssets';
import { Screen, useReducedMotion } from '../sucher';
import { useRosServiceCaller } from '../../hooks/useRosServiceCaller';
import { FALL_BACK, FALL_FORWARD, GLIDE_REFUSED, GLIDE_UNJUDGEABLE } from '../../hooks/useTowerState';
import { stripSeverityPrefix } from '../../utils/homeHealth';
import {
  STATION_STOP_BACK_DE, STATION_STOP_FORWARD_DE, STATION_STOP_UNKNOWN_DE, TOWER_CANCEL_DE, TOWER_FREE_DE, TOWER_FREE_FAILED_DE, TOWER_FREEING_DE,
  TOWER_HINT_ACTIVATE_DE, TOWER_HINT_HOLD_DE, TOWER_HINT_LIMP_DE, TOWER_HINT_STOP_DE,
  TOWER_HINT_STOP_TITLE_DE, TOWER_HOLDING_DE, TOWER_LOCK_DE, TOWER_LOCK_FAILED_DE,
  TOWER_HINT_UNJUDGED_DE, TOWER_LOCKING_DE, TOWER_STOP_ANYWAY_DE, TOWER_STOP_FORWARD_DE,
  TOWER_STOP_UNKNOWN_DE, TOWER_UNREACHABLE_DE,
} from './towerHintCopy';
import './towerHint.css';

// JogPanel's keepalive period (spec 40 §2 correction 24): the server re-torques
// a hand-guide session after 30 s without a manual call
// (_MANUAL_IDLE_RETORQUE_S), and a student laying the arm down by hand makes
// none, so the idempotent hand_guide(true) is re-sent every 15 s.
export const TOWER_KEEPALIVE_MS = 15000;

/**
 * The animated strip of `scene` ('forward' | 'fall') for `profile`, or nothing
 * for a profile without the tower. `light` picks the cream arm for a dark
 * screen. Decorative: the sentence beside it carries the meaning.
 */
export default function TowerHint({ profile, scene, light = false, className }) {
  const reduced = useReducedMotion();
  const pic = towerHintPicture(profile, scene, { light });
  if (!pic) return null;
  // Reduced motion: the last frame, still (the CSS media query does the same
  // before this hook has answered).
  const still = reduced
    ? { animation: 'none', transform: `translateX(-${(pic.safeFrame / pic.frames) * 100}%)` }
    : undefined;
  return (
    <div
      className={clsx('tower-hint', reduced && 'tower-hint--still', className)}
      data-tower-hint={scene}
      data-robot-picture={pic.file}
      aria-hidden="true"
      style={{ aspectRatio: `${pic.width} / ${pic.height}`, '--tower-hint-frames': pic.frames }}
    >
      <div className="tower-hint__clip">
        <img className="tower-hint__strip" src={pic.url} alt="" draggable="false" decoding="async" style={still} />
      </div>
    </div>
  );
}

// The freeing flow's phases: 'idle' → „Arm lockern" → 'confirm' → „Ich halte
// ihn" → 'releasing' (hand_guide(true) on its way) → 'limp' → „Arm festsetzen"
// → 'locking' (hand_guide(false) on its way) → 'idle'.
const HELD_LIMP = new Set(['releasing', 'limp', 'locking']);

function answerOf(res, fallback) {
  return stripSeverityPrefix((res && res.message) || '') || fallback;
}

/**
 * The flow behind TowerActivationHint. `disabled` (no bridge, a task or a
 * program running, an activation under way) refuses a new „lockern" and
 * pauses the keepalive, exactly as JogPanel's `disabled` does; „festsetzen"
 * always stays possible. `onActiveChange(true)` from the first click until the
 * arm is locked again, so the card keeps the panel while the arm is limp
 * whatever the verdict says.
 */
function useTowerFreeing({ handGuide, disabled, onActiveChange }) {
  const [phase, setPhase] = useState('idle');
  const [message, setMessage] = useState('');
  const phaseRef = useRef('idle');
  const mountedRef = useRef(true);
  const handGuideRef = useRef(handGuide);
  const disabledRef = useRef(disabled);
  const activeChangeRef = useRef(onActiveChange);
  // The keepalive in flight, if any: a „festsetzen" waits for it, so a late
  // hand_guide(true) can never free the arm again after it was locked.
  const keepaliveRef = useRef(null);
  useEffect(() => { handGuideRef.current = handGuide; }, [handGuide]);
  useEffect(() => { disabledRef.current = disabled; }, [disabled]);
  useEffect(() => { activeChangeRef.current = onActiveChange; }, [onActiveChange]);

  const go = useCallback((next) => {
    phaseRef.current = next;
    if (mountedRef.current) setPhase(next);
    if (typeof activeChangeRef.current === 'function') activeChangeRef.current(next !== 'idle');
  }, []);

  const relock = useCallback(() => {
    const fn = handGuideRef.current;
    if (typeof fn !== 'function') return;
    try {
      Promise.resolve(fn(false)).catch(() => {});
    } catch (_) { /* fire-and-forget */ }
  }, []);

  // Never leave the arm limp: on unmount, and when the tab is closed or
  // navigated away (an unmount cleanup does not run then) — JogPanel's rule.
  useEffect(() => {
    mountedRef.current = true;
    const onLeave = () => { if (HELD_LIMP.has(phaseRef.current)) relock(); };
    window.addEventListener('pagehide', onLeave);
    window.addEventListener('beforeunload', onLeave);
    return () => {
      mountedRef.current = false;
      window.removeEventListener('pagehide', onLeave);
      window.removeEventListener('beforeunload', onLeave);
      onLeave();
      if (typeof activeChangeRef.current === 'function') activeChangeRef.current(false);
    };
  }, [relock]);

  // The keepalive, with JogPanel's guards: not while a „festsetzen" is on its
  // way (phaseRef is no longer 'limp' then, set synchronously), not while
  // disabled, never a second one on top of one in flight.
  useEffect(() => {
    if (phase !== 'limp') return undefined;
    const id = setInterval(() => {
      if (phaseRef.current !== 'limp' || disabledRef.current || keepaliveRef.current) return;
      const fn = handGuideRef.current;
      if (typeof fn !== 'function') return;
      keepaliveRef.current = Promise.resolve(fn(true))
        .catch(() => {})
        .finally(() => { keepaliveRef.current = null; });
    }, TOWER_KEEPALIVE_MS);
    return () => clearInterval(id);
  }, [phase]);

  const ask = useCallback(() => {
    if (phaseRef.current !== 'idle' || disabledRef.current) return;
    setMessage('');
    go('confirm');
  }, [go]);

  const cancel = useCallback(() => {
    if (phaseRef.current === 'confirm') go('idle');
  }, [go]);

  const release = useCallback(async () => {
    if (phaseRef.current !== 'confirm' || disabledRef.current) return;
    go('releasing');
    try {
      const res = await handGuideRef.current(true);
      if (!mountedRef.current) {
        // Gone while the call was on its way: the cleanup's lock may have
        // reached the robot first, so lock once more.
        if (!(res && res.success === false)) relock();
        return;
      }
      if (res && res.success === false) {
        setMessage(answerOf(res, TOWER_FREE_FAILED_DE));
        go('idle');
        return;
      }
      go('limp');
    } catch (_) {
      if (!mountedRef.current) return;
      setMessage(TOWER_UNREACHABLE_DE);
      go('idle');
    }
  }, [go, relock]);

  const lock = useCallback(async () => {
    if (phaseRef.current !== 'limp') return;
    go('locking');
    setMessage('');
    try {
      if (keepaliveRef.current) await keepaliveRef.current;
      const res = await handGuideRef.current(false);
      if (!mountedRef.current) return;
      if (res && res.success === false) {
        // The arm stays limp (the server keeps the session): say why, keep
        // the keepalive, offer „festsetzen" again.
        setMessage(answerOf(res, TOWER_LOCK_FAILED_DE));
        go('limp');
        return;
      }
      go('idle');
    } catch (_) {
      if (!mountedRef.current) return;
      setMessage(TOWER_UNREACHABLE_DE);
      go('limp');
    }
  }, [go]);

  return { phase, message, ask, cancel, release, lock };
}

const WHY_HELD = { [GLIDE_REFUSED]: TOWER_HINT_ACTIVATE_DE, [GLIDE_UNJUDGEABLE]: TOWER_HINT_UNJUDGED_DE };

/** Why „Roboter aktivieren" is held back, from the robot's verdict (/edubotics/tower_state); '' when it is not. */
export const towerHoldReason = (towerState) => WHY_HELD[towerState?.glide] ?? '';

/**
 * The Startseite's panel while the driver would refuse the activation glide
 * (52 §5.3 (a), §5.4). Mounted by ActivationCard only then, or while the arm
 * this panel freed is still limp: in the student's hands `why` it was held back
 * is over.
 */
export function TowerActivationHint({ profile, why, blockedReason = null, onActiveChange }) {
  const { handGuide } = useRosServiceCaller();
  const {
    phase, message, ask, cancel, release, lock,
  } = useTowerFreeing({ handGuide, disabled: !!blockedReason, onActiveChange });
  const asking = phase === 'confirm' || phase === 'releasing';
  const limp = phase === 'limp' || phase === 'locking';
  return (
    <div className="tower-hint-panel flex flex-col gap-2 rounded-[14px] bg-[var(--amber-wash)] p-3">
      <Screen bezel="thin" className="tower-hint-panel__screen">
        <TowerHint profile={profile} scene="forward" light />
      </Screen>
      {why && !limp && <p className="m-0 text-[13px] leading-snug text-[var(--ink)]">{why}</p>}
      {asking && <p className="m-0 text-[13px] font-semibold leading-snug text-[var(--ink)]">{TOWER_HINT_HOLD_DE}</p>}
      {limp && <p className="m-0 text-[13px] font-semibold leading-snug text-[var(--ink)]">{TOWER_HINT_LIMP_DE}</p>}
      {message && <p className="m-0 text-[13px] leading-snug text-[color:var(--danger)]">{message}</p>}
      <div className="flex flex-wrap items-center gap-2">
        {phase === 'idle' && (
          <Btn variant="secondary" onClick={ask} disabled={!!blockedReason} title={blockedReason || undefined}>
            {TOWER_FREE_DE}
          </Btn>
        )}
        {asking && (
          <>
            <Btn variant="primary" onClick={release} disabled={phase === 'releasing' || !!blockedReason}>
              {phase === 'releasing' ? TOWER_FREEING_DE : TOWER_HOLDING_DE}
            </Btn>
            <Btn variant="ghost" onClick={cancel} disabled={phase === 'releasing'}>{TOWER_CANCEL_DE}</Btn>
          </>
        )}
        {limp && (
          <Btn variant="primary" onClick={lock} disabled={phase === 'locking'}>
            {phase === 'locking' ? TOWER_LOCKING_DE : TOWER_LOCK_DE}
          </Btn>
        )}
      </div>
    </div>
  );
}

// Where the limp arm falls, as the robot says it at this moment; no word is „unknown".
const STOP_TEXTS = {
  arm: { [FALL_BACK]: TOWER_HINT_STOP_DE, [FALL_FORWARD]: TOWER_STOP_FORWARD_DE, unknown: TOWER_STOP_UNKNOWN_DE },
  station: { [FALL_BACK]: STATION_STOP_BACK_DE, [FALL_FORWARD]: STATION_STOP_FORWARD_DE, unknown: STATION_STOP_UNKNOWN_DE },
};

/**
 * „Stoppen" unless the limp arm falls forward (52 §5.3 (c), §6.3):
 * ArmFallsDialog with two choices, and while the robot says `back` with the
 * limp-fall animation. `towerState` is the live verdict, so what the question
 * says changes with it. `station`: in the native app the press leaves the
 * arm's power as it is.
 */
export function TowerStopDialog({ open, profile, towerState, station = false, onCancel, onConfirm }) {
  const texts = station ? STOP_TEXTS.station : STOP_TEXTS.arm;
  return (
    <ArmFallsDialog
      open={open}
      idPrefix="tower-stop"
      title={station ? STATION_ARM_TITLE_DE : TOWER_HINT_STOP_TITLE_DE}
      text={texts[towerState?.fall] ?? texts.unknown}
      confirmLabel={TOWER_STOP_ANYWAY_DE}
      picture={towerState?.fall === FALL_BACK ? <TowerHint profile={profile} scene="fall" /> : null}
      onCancel={onCancel}
      onConfirm={onConfirm}
    />
  );
}
