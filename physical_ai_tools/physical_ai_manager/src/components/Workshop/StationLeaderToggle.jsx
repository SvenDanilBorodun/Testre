/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

/*
 * The leader's switch in the native app's window (spec C, C5-02, RC-13).
 *
 * Nothing starts anew here and nothing falls. „Leader abschalten" lets the arm
 * hold where it is. „Leader verbinden" MOVES it: it goes slowly to where the
 * leader stands and follows from there. So the press announces that and counts
 * down, as the way home after a re-lock does (HomeGlidePrompt), and while it is
 * under way „Stopp" is on the screen.
 *
 * How it is the station says (`/roboter-studio/status`), never the press: the
 * overlay ends the moment the arm follows, also when the page was loaded in the
 * middle of it or another window pressed. A refusal stays until it is read.
 */

import React, { useCallback, useEffect, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import { noteRsStatusChanged, RS_STATUS_TIMEOUT_MS } from '../../hooks/useRsBridgeStatus';
import { rsControlBase } from '../../utils/piMode';
import { stripSeverityPrefix } from '../../utils/homeHealth';
import Icon from '../icons/Icon';

export const COUNTDOWN_S = 5;
const POLL_MS = 8000;
const POLL_BUSY_MS = 500;
const SILENT_MS = 10000;                                // a busy PC misses a question now and then: „Stopp" stays for that
// The station answers when the arm follows or why it does not (system_api.py's LEADER_ANSWER_S is 120 s).
const PRESS_TIMEOUT_MS = 130000;

export const STATION_LEADER_DE = Object.freeze({
  off: 'Leader abschalten (Roboter Studio)',
  offTitle: 'Der Follower-Arm hält dann seine Stellung, und Roboter Studio steuert ihn allein.',
  isOff: 'Leader abgeschaltet: Roboter Studio aktiv',
  on: 'Leader verbinden',
  taskBusy: 'Während Aufnahme/Inferenz nicht verfügbar.',
  title: 'Achtung: Der Follower-Arm fährt gleich los',
  text: 'Der Follower-Arm fährt gleich langsam in die Stellung des Leader-Arms. Halte den Leader-Arm ruhig und halte Abstand '
    + 'zum Follower.',
  go: 'Jetzt fahren',
  cancel: 'Abbrechen',
  onItsWay: 'Der Leader-Arm wird verbunden …',
  stop: 'Stopp',
  stopping: 'Wird gestoppt …',
  refused: 'Der Leader-Arm ist nicht verbunden',
  notStopped: 'Bitte Abstand halten',
  close: 'Schließen',
  unreachable: 'EduBotics antwortet gerade nicht. Bitte kurz warten und noch einmal versuchen.',
});

const BUTTON_CLASS = 'st-key text-xs px-3 py-1.5 rounded-md border border-[var(--line)] bg-white '
  + 'text-[var(--ink-3)] hover:bg-[var(--bg-sunk)] disabled:opacity-50 disabled:cursor-not-allowed '
  + 'whitespace-nowrap';

async function stationFetch(path, options, timeoutMs) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(`${rsControlBase(true)}${path}`, { ...options, signal: ctrl.signal });
    const body = await res.json().catch(() => ({}));
    return { ok: res.ok, body: body || {} };
  } finally {
    clearTimeout(timer);
  }
}

/** The dialog on top of the page: a warning, the way itself, or why there was none. */
function Box({ id, title, children, buttons }) {
  return ReactDOM.createPortal(
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 backdrop-blur-sm"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-text`}
    >
      <div className="mx-4 max-w-md rounded-2xl border-2 border-amber-500 bg-white p-6 shadow-2xl">
        <div className="flex flex-col items-center gap-3 text-center">
          <Icon name="warning" size="2.5rem" className="text-amber-600" />
          <h2 id={`${id}-title`} className="text-xl font-bold text-amber-700">{title}</h2>
          {children}
          <div className="mt-1 flex flex-wrap items-center justify-center gap-2">{buttons}</div>
        </div>
      </div>
    </div>,
    document.body,
  );
}

const QUIET_BUTTON = 'rounded-xl border border-gray-300 bg-white px-5 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50';

export default function StationLeaderToggle({ isActive, lockedReason = null, taskBusy = false }) {
  const caps = useSelector((s) => s.tasks?.taskStatus?.capabilities);
  const [status, setStatus] = useState(null);          // the station's last word; null: none yet, or it is silent
  const [secondsLeft, setSecondsLeft] = useState(null); // of the warning; null: there is none
  const [pressed, setPressed] = useState('');           // 'enable' or 'disable' until the station has answered it
  const [stopping, setStopping] = useState(false);
  const [refusal, setRefusal] = useState(null);         // {title, text}, until it is read
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const heardAt = useRef(-Infinity);
  const look = useCallback(async () => {
    let said = null;
    try {
      const { ok, body } = await stationFetch('/roboter-studio/status', {}, RS_STATUS_TIMEOUT_MS);
      if (ok) said = body;
    } catch { /* it is silent */ }
    if (!mounted.current) return;
    if (said) heardAt.current = Date.now();
    if (said || Date.now() - heardAt.current > SILENT_MS) setStatus(said);
  }, []);

  const underWay = pressed === 'enable' || status?.busy === true;
  useEffect(() => {
    if (!isActive) return undefined;
    look();
    const id = setInterval(look, underWay ? POLL_BUSY_MS : POLL_MS);
    return () => clearInterval(id);
  }, [isActive, look, underWay]);

  // Whoever else asks this station (the run button, the previews, Vormachen) hears of the change now, not at their next look.
  const followerOnly = status?.follower_only;
  useEffect(() => { if (followerOnly !== undefined) noteRsStatusChanged(); }, [followerOnly]);

  const press = useCallback(async (ask) => {
    setRefusal(null);
    if (ask === 'disable') setStopping(true);
    setPressed((before) => before || ask);
    let said = STATION_LEADER_DE.unreachable;
    let done = false;
    try {
      const { ok, body } = await stationFetch(`/roboter-studio/leader-${ask}`, { method: 'POST' }, PRESS_TIMEOUT_MS);
      done = ok && body.ok === true;
      said = body.message || said;
    } catch { /* said above */ }
    await look();
    if (!mounted.current) return { done, said };
    if (ask === 'disable') setStopping(false);
    setPressed((before) => (before === ask ? '' : before));
    return { done, said };
  }, [look]);

  const connecting = useRef(false);                     // the countdown's end and „Jetzt fahren" can come together
  const stopped = useRef(false);
  const connect = useCallback(async () => {
    setSecondsLeft(null);
    if (connecting.current) return;
    connecting.current = true;
    stopped.current = false;
    const { done, said } = await press('enable');
    connecting.current = false;
    if (done) toast.success(said);
    else if (!stopped.current && mounted.current) setRefusal({ title: STATION_LEADER_DE.refused, text: said });
  }, [press]);

  const disconnect = useCallback(async () => {
    stopped.current = true;
    const { done, said } = await press('disable');
    if (done) toast.success(said);
    else if (mounted.current) setRefusal({ title: STATION_LEADER_DE.notStopped, text: said });
  }, [press]);

  const thereIsOne = !!status && status.has_leader === true && status.ready !== false && caps?.has_leader !== false;
  const blocked = taskBusy || !!lockedReason || !thereIsOne;
  useEffect(() => { if (blocked) setSecondsLeft(null); }, [blocked]);       // nothing moves into a recording that just began
  useEffect(() => {
    if (secondsLeft === null) return undefined;
    if (secondsLeft <= 0) {
      connect();
      return undefined;
    }
    const id = setTimeout(() => setSecondsLeft((s) => (s === null ? null : s - 1)), 1000);
    return () => clearTimeout(id);
  }, [secondsLeft, connect]);

  const why = lockedReason || (taskBusy ? STATION_LEADER_DE.taskBusy : undefined);

  // The dialogs stand by themselves: why there was no start is read also when the leader is gone by then.
  return (
    <>
      {thereIsOne && (
        <div className="leader-toggle flex items-center gap-2">
          {!status.follower_only ? (
            <button
              type="button"
              className={BUTTON_CLASS}
              disabled={blocked || underWay || stopping}
              onClick={disconnect}
              title={why || STATION_LEADER_DE.offTitle}
            >
              {STATION_LEADER_DE.off}
            </button>
          ) : (
            <>
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--success)] whitespace-nowrap">
                <Icon name="dot" size="0.6em" fill="currentColor" />
                {STATION_LEADER_DE.isOff}
              </span>
              <button
                type="button"
                className={BUTTON_CLASS}
                disabled={blocked || underWay || stopping}
                onClick={() => { setRefusal(null); setSecondsLeft(COUNTDOWN_S); }}
                title={why}
              >
                {STATION_LEADER_DE.on}
              </button>
            </>
          )}
        </div>
      )}

      {secondsLeft !== null && (
        <Box
          id="leader-warning"
          title={STATION_LEADER_DE.title}
          buttons={(
            <>
              <button
                type="button"
                onClick={connect}
                className="rounded-xl bg-amber-600 px-5 py-2.5 text-sm font-semibold text-white shadow hover:bg-amber-700"
              >
                {STATION_LEADER_DE.go}
              </button>
              {/* The focus is on what does not move the arm: a stray Enter starts nothing. */}
              {/* eslint-disable-next-line jsx-a11y/no-autofocus */}
              <button type="button" autoFocus onClick={() => setSecondsLeft(null)} className={QUIET_BUTTON}>
                {STATION_LEADER_DE.cancel}
              </button>
            </>
          )}
        >
          <p id="leader-warning-text" className="text-sm text-gray-700">{STATION_LEADER_DE.text}</p>
          <p className="text-base font-semibold text-gray-900" role="timer" aria-live="polite">
            {`Start in ${secondsLeft === 1 ? '1 Sekunde' : `${secondsLeft} Sekunden`}`}
          </p>
        </Box>
      )}

      {underWay && secondsLeft === null && (
        <Box
          id="leader-way"
          title={STATION_LEADER_DE.onItsWay}
          buttons={(
            // eslint-disable-next-line jsx-a11y/no-autofocus
            <button
              type="button"
              autoFocus
              onClick={disconnect}
              disabled={stopping}
              className="rounded-xl bg-red-600 px-6 py-2.5 text-base font-semibold text-white shadow hover:bg-red-700 disabled:opacity-50"
            >
              {stopping ? STATION_LEADER_DE.stopping : STATION_LEADER_DE.stop}
            </button>
          )}
        >
          <p id="leader-way-text" className="text-sm text-gray-700" aria-live="polite">{status?.message || STATION_LEADER_DE.text}</p>
        </Box>
      )}

      {refusal && !underWay && secondsLeft === null && (
        <Box
          id="leader-refusal"
          title={refusal.title}
          buttons={(
            // eslint-disable-next-line jsx-a11y/no-autofocus
            <button type="button" autoFocus onClick={() => setRefusal(null)} className={QUIET_BUTTON}>
              {STATION_LEADER_DE.close}
            </button>
          )}
        >
          <p id="leader-refusal-text" className="text-sm text-gray-700">{stripSeverityPrefix(refusal.text)}</p>
        </Box>
      )}
    </>
  );
}
