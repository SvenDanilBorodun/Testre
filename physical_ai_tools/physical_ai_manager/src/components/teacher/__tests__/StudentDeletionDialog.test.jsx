// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// What a student deletion did in the student's own Hugging Face account reaches
// the teacher as a list, each dataset with its German reason (owner OQ-RV3), and
// a Hugging Face that kept failing offers „Ohne Hugging Face fortfahren“ (owner
// OQ-RV2): the dashboards' one dialog, fed by utils/deletionRequest.js.

import React from 'react';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import StudentDeletionDialog from '../StudentDeletionDialog';
import { HUB_UNREACHABLE_CODE, runStudentDeletion } from '../../../utils/deletionRequest';

const SHARED_REASON =
  'Nicht gelöscht: Dieses Hugging-Face-Konto ist auch bei einem anderen EduBotics-Konto hinterlegt. …';
const LISTED = {
  ok: true,
  hf_erasure_complete: false,
  hf_failures: [],
  hf_repos: [
    { repo_id: 'alice/omx_f_a', outcome: 'deleted', reason: 'Gelöscht.' },
    { repo_id: 'alice/omx_f_b', outcome: 'kept', reason: SHARED_REASON },
    { repo_id: 'alice/omx_f_c', outcome: 'left', reason: 'Nicht gelöscht: ohne Hugging Face fortgefahren – …' },
  ],
  detail: 'Das Konto wurde gelöscht. Im eigenen Hugging-Face-Konto der Schülerin bzw. des Schülers: 1 gelöscht, …',
};
const toastApi = () => ({ success: vi.fn(), error: vi.fn() });

afterEach(() => vi.restoreAllMocks());

describe('StudentDeletionDialog', () => {
  it('lists every dataset of the student’s own account with its outcome and reason', async () => {
    render(<StudentDeletionDialog />);
    await act(() => runStudentDeletion(() => Promise.resolve(LISTED),
      { onDone: vi.fn(), onError: vi.fn(), toastApi: toastApi() }));
    const dialog = await screen.findByTestId('student-deletion-dialog');
    expect(within(dialog).getByText(LISTED.detail)).toBeTruthy();
    const rows = within(dialog).getAllByTestId('deletion-repo');
    expect(rows.map((r) => within(r).getByTestId('deletion-repo-id').textContent))
      .toEqual(['alice/omx_f_a', 'alice/omx_f_b', 'alice/omx_f_c']);
    expect(rows.map((r) => within(r).getByTestId('deletion-repo-outcome').textContent))
      .toEqual(['gelöscht', 'nicht gelöscht', 'liegt noch dort']);
    expect(within(rows[1]).getByText(SHARED_REASON)).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Verstanden' }));
    expect(screen.queryByTestId('student-deletion-dialog')).toBeNull();
  });

  it('a Hugging Face that kept failing: „Später erneut versuchen“ changes nothing', async () => {
    render(<StudentDeletionDialog />);
    const err = Object.assign(new Error('Hugging Face hat … nicht rechtzeitig geantwortet.'),
      { status: 503, code: HUB_UNREACHABLE_CODE });
    const call = vi.fn(() => Promise.reject(err));
    await act(() => runStudentDeletion(call, { onDone: vi.fn(), onError: vi.fn(), toastApi: toastApi() }));
    const dialog = await screen.findByTestId('student-deletion-dialog');
    expect(within(dialog).getByText(err.message)).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Später erneut versuchen' }));
    expect(screen.queryByTestId('student-deletion-dialog')).toBeNull();
    expect(call).toHaveBeenCalledTimes(1);
  });

  it('„Ohne Hugging Face fortfahren“ deletes the account and then lists what stays', async () => {
    render(<StudentDeletionDialog />);
    const err = Object.assign(new Error('Hugging Face hat … nicht rechtzeitig geantwortet.'),
      { status: 503, code: HUB_UNREACHABLE_CODE });
    let release;
    const call = vi.fn((opts) => (opts.withoutHub
      ? new Promise((resolve) => { release = () => resolve(LISTED); })
      : Promise.reject(err)));
    const onDone = vi.fn();
    await act(() => runStudentDeletion(call, { onDone, onError: vi.fn(), toastApi: toastApi() }));
    const go = await screen.findByRole('button', { name: /Ohne Hugging Face fortfahren/ });
    await userEvent.click(go);
    expect(call).toHaveBeenLastCalledWith({ withoutHub: true });
    expect(go.disabled).toBe(true);                       // one press, one request
    await act(async () => release());
    await waitFor(() => expect(screen.getAllByTestId('deletion-repo')).toHaveLength(3));
    expect(onDone).toHaveBeenCalledWith(LISTED);
  });

  it('is true too when only models of the EduBotics organisation are left', async () => {
    // The same 503 comes for an organisation model (teacher.py::_erase_student_account). The answer to going on
    // then lists no dataset (`hf_repos` empty): its German `detail` counts the models, in a toast.
    render(<StudentDeletionDialog />);
    const err = Object.assign(new Error('Hugging Face hat beim Löschen der Modelle … nicht rechtzeitig geantwortet.'),
      { status: 503, code: HUB_UNREACHABLE_CODE });
    const res = {
      ok: true, hf_erasure_complete: false, hf_repos: [],
      hf_failures: [{ repo_id: 'EduBotics-Solutions/act-1', repo_type: 'model', reason: '503' }],
      detail: 'Das Konto wurde gelöscht. Modelle der EduBotics-Organisation: 2 gelöscht, 1 NICHT gelöscht.',
    };
    const api = toastApi();
    const call = (opts) => (opts.withoutHub ? Promise.resolve(res) : Promise.reject(err));
    await act(() => runStudentDeletion(call, { onDone: vi.fn(), onError: vi.fn(), toastApi: api }));
    const dialog = await screen.findByTestId('student-deletion-dialog');
    expect(within(dialog).getByText(err.message)).toBeTruthy();
    expect(dialog.textContent).toContain('Modelle in der EduBotics-Organisation');
    expect(dialog.textContent).toContain('Datensätze im Hugging-Face-Konto der Schülerin bzw. des Schülers');
    expect(dialog.textContent).not.toMatch(/Liste/);      // no list follows when no dataset is left
    await userEvent.click(screen.getByRole('button', { name: /Ohne Hugging Face fortfahren/ }));
    await waitFor(() => expect(api.error).toHaveBeenCalledWith(res.detail, expect.anything()));
    expect(screen.queryByTestId('student-deletion-dialog')).toBeNull();
  });

  it('a failure on the way on closes the question and goes to the caller', async () => {
    render(<StudentDeletionDialog />);
    const stuck = Object.assign(new Error('…'), { status: 503, code: HUB_UNREACHABLE_CODE });
    const gone = Object.assign(new Error('Diese Löschanfrage ist nicht mehr offen.'), { status: 409 });
    const call = (opts) => Promise.reject(opts.withoutHub ? gone : stuck);
    const onError = vi.fn();
    await act(() => runStudentDeletion(call, { onDone: vi.fn(), onError, toastApi: toastApi() }));
    await userEvent.click(await screen.findByRole('button', { name: /Ohne Hugging Face fortfahren/ }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(gone));
    expect(screen.queryByTestId('student-deletion-dialog')).toBeNull();
  });
});
