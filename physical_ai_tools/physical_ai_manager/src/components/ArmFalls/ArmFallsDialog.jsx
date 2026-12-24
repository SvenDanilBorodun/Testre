// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The question before a press that takes the arm's torque off (owner REL-Q1,
// 2026-12-20; the tower's „Stoppen" dialog is this one with the limp-fall
// picture, TowerHint::TowerStopDialog). Warning only (Rule §2): „Abbrechen"
// does nothing, the other button runs the press exactly as before; no guard,
// no new path to the robot. A modal dialog as the Daten dialogs are
// (Daten/dialogs/Dialog.jsx, the WAI-ARIA pattern): focus starts on
// „Abbrechen", the choice that takes no torque off; Escape is „Abbrechen"; Tab
// stays inside; the box holds focus (a click on its text lands there, so
// Escape and Tab still work); focus returns to the opener when it closes.
// `confirmDisabled` greys the other button while its press is not allowed.
// Portalled to <body>: a `fixed` overlay inside a transformed ancestor would
// be clipped.

import React, { useEffect, useRef } from 'react';
import ReactDOM from 'react-dom';

import Icon from '../icons/Icon';
import { ARM_FALLS_CANCEL_DE } from './armFallsCopy';

// Whether the arm container runs, from the agent's /status: the question is
// whether a stop or a recreate takes the arm's torque off, and that is the arm
// container, also while the rest of the robot tier is down (a crashed server).
export function armContainerRunning(status) {
  return status?.container_status?.open_manipulator === 'running' || !!status?.robot_tier_up;
}

// No arm of this PC: the station's words for a look that found none, and for an
// app that cannot look yet.
const NO_ARM_CODES = ['no_board', 'not_built'];

// Whether the arm can fall. The native app's station says whether the arm is
// under power (`arm.torqued`); „unknown" counts as yes. Its arm link's process
// says nothing about that: it lives beside a limp arm too. Every other host is
// asked for the arm container.
export function armMayFall(status) {
  if (status?.host_kind !== 'windows') return armContainerRunning(status);
  return status.arm?.torqued !== false && !NO_ARM_CODES.includes(status.arm?.follower?.code);
}

export default function ArmFallsDialog({
  open, title, text, confirmLabel, onCancel, onConfirm, picture = null, idPrefix = 'arm-falls',
  confirmDisabled = false,
}) {
  const boxRef = useRef(null);
  const cancelRef = useRef(null);
  const onCancelRef = useRef(onCancel);
  onCancelRef.current = onCancel;

  // On open, „Abbrechen" takes the focus; on close, it returns to the element
  // that had it.
  useEffect(() => {
    if (!open || typeof document === 'undefined') return undefined;
    const opener = document.activeElement;
    if (cancelRef.current) cancelRef.current.focus();
    return () => {
      if (opener && typeof opener.focus === 'function' && document.contains(opener)) opener.focus();
    };
  }, [open]);

  if (!open) return null;
  const titleId = `${idPrefix}-title`;
  const textId = `${idPrefix}-text`;

  const onKeyDown = (e) => {
    if (e.key === 'Escape') {
      e.stopPropagation();
      e.preventDefault();
      onCancelRef.current();
      return;
    }
    if (e.key === 'Tab' && boxRef.current) {
      const items = Array.from(boxRef.current.querySelectorAll('button:not([disabled])'));
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (!items.includes(document.activeElement)) {
        // The box itself (a click on its text focused it): Tab enters it.
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      } else if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  };

  const overlay = (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 backdrop-blur-sm"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={textId}
      ref={boxRef}
      tabIndex={-1}
      onKeyDown={onKeyDown}
    >
      <div className="mx-4 max-w-md rounded-2xl border-2 border-amber-500 bg-white p-6 shadow-2xl">
        <div className="flex flex-col items-center gap-3 text-center">
          <Icon name="warning" size="2.5rem" className="text-amber-600" />
          <h2 id={titleId} className="text-xl font-bold text-amber-700">{title}</h2>
          {picture}
          <p id={textId} className="text-sm text-gray-700">{text}</p>
          <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
            <button
              type="button"
              ref={cancelRef}
              onClick={onCancel}
              className="rounded-xl border border-gray-300 bg-white px-5 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50"
            >
              {ARM_FALLS_CANCEL_DE}
            </button>
            <button
              type="button"
              onClick={onConfirm}
              disabled={confirmDisabled}
              className="rounded-xl bg-red-600 px-5 py-2.5 text-sm font-semibold text-white shadow hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {confirmLabel}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
  if (typeof document === 'undefined' || !document.body) return overlay;
  return ReactDOM.createPortal(overlay, document.body);
}
