// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The question before a press that takes the arm's torque off (owner REL-Q1,
// 2026-12-20; the tower's „Stoppen" dialog is this one with the limp-fall
// picture, TowerHint::TowerStopDialog). Warning only (Rule §2): „Abbrechen"
// does nothing, the other button runs the press exactly as before; no guard,
// no new path to the robot. Focus starts on „Abbrechen", the choice that takes
// no torque off. Portalled to <body>: a `fixed` overlay inside a transformed
// ancestor would be clipped.

import React from 'react';
import ReactDOM from 'react-dom';

import Icon from '../icons/Icon';
import { ARM_FALLS_CANCEL_DE } from './armFallsCopy';

export default function ArmFallsDialog({
  open, title, text, confirmLabel, onCancel, onConfirm, picture = null, idPrefix = 'arm-falls',
}) {
  if (!open) return null;
  const titleId = `${idPrefix}-title`;
  const textId = `${idPrefix}-text`;
  const overlay = (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 backdrop-blur-sm"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={textId}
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
              onClick={onCancel}
              // eslint-disable-next-line jsx-a11y/no-autofocus
              autoFocus
              className="rounded-xl border border-gray-300 bg-white px-5 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50"
            >
              {ARM_FALLS_CANCEL_DE}
            </button>
            <button
              type="button"
              onClick={onConfirm}
              className="rounded-xl bg-red-600 px-5 py-2.5 text-sm font-semibold text-white shadow hover:bg-red-700"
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
