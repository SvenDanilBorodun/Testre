// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The locked progress dialog of a running job (spec §D4): driven by the job's
// row on /edubotics/daten_state — the step its stage stands for; the steps
// before it done, the one after it pending (an OUTLINE circle, `stepPending`).
// `row` counts within the running step: on a slow disk one can take minutes, and
// a moving number says that the robot is at it. It cannot be closed: the job ends it.

import React from 'react';
import Dialog from './Dialog';
import Icon from '../../icons/Icon';
import COPY from '../../../features/editDataset/datenCopy';
import { fill } from '../../../features/editDataset/model/format';

export default function ProgressDialog({
  title, sub = '', steps = [], step = 0, row = null,
}) {
  const count = row && row.done > 0 && row.total > 1 ? ` (${fill(COPY.progress.count, row)})` : '';
  return (
    <Dialog title={title} icon="loading" iconTone="accent" iconSpin locked onClose={() => {}} testId="dat-progress">
      {sub ? <p className="dat-small">{sub}</p> : null}
      {steps.length ? (
        <ul className="dat-steps">
          {steps.map((s, k) => {
            const state = k < step ? 'done' : (k === step ? 'now' : '');
            return (
              <li key={s} className={state ? `dat-${state}` : undefined} data-step-state={state || 'pending'}>
                {state === 'done' ? <Icon name="checkCircle" size={16} /> : null}
                {state === 'now' ? <Icon name="loading" size={16} className="animate-spin" /> : null}
                {state === '' ? <Icon name="stepPending" size={16} /> : null}
                {state === 'now' ? s + count : s}
              </li>
            );
          })}
        </ul>
      ) : null}
    </Dialog>
  );
}
