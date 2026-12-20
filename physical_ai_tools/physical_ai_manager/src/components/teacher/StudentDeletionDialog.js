// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The dashboards' one dialog of a student deletion (TeacherDashboard and
// AdminDashboard mount it; utils/deletionRequest.js::runStudentDeletion opens
// it). Two questions of the re-verification's owner answers: what happened in
// the student's own Hugging Face account, every dataset with its German reason
// (OQ-RV3; the cloud names only that account's datasets), and, when Hugging
// Face kept failing, whether to go on without it (OQ-RV2). It lives on the
// dashboard because the roster row that started a deletion leaves the page.

import React, { useEffect, useRef, useState } from 'react';
import { Btn, Pill } from '../EbUI';
import Icon from '../icons/Icon';
import Modal from './Modal';
import { DELETION_DE, onStudentDeletionDialog } from '../../utils/deletionRequest';

const OUTCOME_TONE = { deleted: 'success', kept: 'danger', left: 'amber' };

export default function StudentDeletionDialog() {
  const [dialog, setDialog] = useState(null);
  const [busy, setBusy] = useState(false);
  const shown = useRef(null);

  useEffect(
    () => onStudentDeletionDialog((next) => {
      shown.current = next;
      setDialog(next);
    }),
    []
  );

  if (!dialog) return null;

  const close = () => {
    shown.current = null;
    setDialog(null);
  };

  if (dialog.kind === 'hub') {
    const proceed = async () => {
      setBusy(true);
      try {
        await dialog.proceed();
      } finally {
        setBusy(false);
        // A refusal on the way on goes to the caller; the question is answered either way.
        if (shown.current === dialog) close();
      }
    };
    return (
      <Modal
        title={DELETION_DE.hubTitle}
        onClose={() => (busy ? null : close())}
        footer={
          <>
            <Btn variant="ghost" onClick={close} disabled={busy}>
              {DELETION_DE.hubLater}
            </Btn>
            <Btn variant="danger" onClick={proceed} disabled={busy}>
              {busy ? <Icon name="loading" className="animate-spin" /> : <Icon name="trash" />}
              {DELETION_DE.hubWithout}
            </Btn>
          </>
        }
      >
        <div data-testid="student-deletion-dialog">
          <p className="leading-relaxed text-[var(--ink-2)]">{dialog.detail}</p>
          <p className="mt-3 text-xs text-[var(--ink-3)]">{DELETION_DE.hubWithoutNote}</p>
        </div>
      </Modal>
    );
  }

  const { res } = dialog;
  return (
    <Modal
      title={DELETION_DE.outcomeTitle}
      onClose={close}
      widthClass="max-w-2xl"
      footer={<Btn onClick={close}>{DELETION_DE.understood}</Btn>}
    >
      <div data-testid="student-deletion-dialog" className="text-sm">
        <p className="leading-relaxed text-[var(--ink-2)]">{res.detail}</p>
        <p className="mt-4 mb-2 text-xs text-[var(--ink-3)]">{DELETION_DE.outcomeList}</p>
        <ul className="divide-y divide-[var(--line)] border border-[var(--line)] rounded-[var(--radius)]">
          {res.hf_repos.map((repo) => (
            <li key={repo.repo_id} data-testid="deletion-repo" className="px-4 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <span data-testid="deletion-repo-id" className="font-mono text-[12px] text-[var(--ink)] break-all">
                  {repo.repo_id}
                </span>
                <Pill tone={OUTCOME_TONE[repo.outcome] || 'neutral'}>
                  <span data-testid="deletion-repo-outcome">
                    {DELETION_DE.outcomeWord[repo.outcome] || DELETION_DE.outcomeWord.kept}
                  </span>
                </Pill>
              </div>
              <p className="mt-1 text-xs leading-snug text-[var(--ink-3)]">{repo.reason}</p>
            </li>
          ))}
        </ul>
      </div>
    </Modal>
  );
}
