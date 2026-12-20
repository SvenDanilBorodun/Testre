// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// GDPR Art. 17 deletion requests (launch plan step 5): the dates the queue and
// the student's notice show, and the ONE reading of a deletion's answer that the
// roster's delete and the queue's confirmation share.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  DELETION_DE,
  HUB_UNREACHABLE_CODE,
  announceStudentDeletion,
  deadlineState,
  formatDateDe,
  onStudentDeletionDialog,
  runStudentDeletion,
} from '../deletionRequest';

describe('formatDateDe', () => {
  it('shows the Berlin calendar date', () => {
    expect(formatDateDe('2026-12-03T10:00:00+00:00')).toBe('03.12.2026');
    // 23:30 UTC on 31 Dec is already 1 Jan in Berlin
    expect(formatDateDe('2026-12-31T23:30:00+00:00')).toBe('01.01.2027');
  });

  it('never invents a date', () => {
    for (const bad of [null, undefined, '', 'gestern', 17]) expect(formatDateDe(bad)).toBe('–');
  });
});

describe('deadlineState', () => {
  const now = Date.parse('2026-11-20T12:00:00Z');
  it('tells overdue, soon (≤ 7 days) and ok apart', () => {
    expect(deadlineState('2026-11-19T12:00:00Z', now)).toBe('overdue');
    expect(deadlineState('2026-11-27T12:00:00Z', now)).toBe('soon');
    expect(deadlineState('2026-11-28T12:00:01Z', now)).toBe('ok');
    expect(deadlineState(null, now)).toBe('unknown');
  });
});

describe('announceStudentDeletion', () => {
  const toastApi = () => ({ success: vi.fn(), error: vi.fn() });

  it('says „Schüler gelöscht" only when the erasure completed', () => {
    const t = toastApi();
    expect(announceStudentDeletion({ ok: true, hf_erasure_complete: true }, t)).toBe('complete');
    expect(t.success).toHaveBeenCalledWith('Schüler gelöscht');
    expect(t.error).not.toHaveBeenCalled();
  });

  it('shows the server sentence for a partial erasure, for 15 s', () => {
    const t = toastApi();
    const res = { ok: true, hf_erasure_complete: false, hf_failures: [{}], detail: 'Das Konto wurde gelöscht, aber …' };
    expect(announceStudentDeletion(res, t)).toBe('partial');
    expect(t.error).toHaveBeenCalledWith('Das Konto wurde gelöscht, aber …', { duration: 15000 });
    expect(t.success).not.toHaveBeenCalled();
  });

  it('names the remaining repos itself when the server sent no detail', () => {
    const t = toastApi();
    announceStudentDeletion({ ok: true, hf_erasure_complete: false, hf_failures: [{}, {}] }, t);
    expect(t.error.mock.calls[0][0]).toBe(DELETION_DE.hfRemaining(2));
    expect(t.error.mock.calls[0][0]).toContain('2 HuggingFace-');
  });

  it('keeps an older API’s bare {ok: true} a plain success', () => {
    const t = toastApi();
    announceStudentDeletion({ ok: true }, t);
    expect(t.success).toHaveBeenCalledWith('Schüler gelöscht');
  });
});

describe('runStudentDeletion', () => {
  // The cloud's answer since the re-verification (OQ-RV2, OQ-RV3): a list of the student's own datasets with their
  // reasons, and a 503 with code `hub_unreachable` when Hugging Face kept failing (the account still exists).
  const toastApi = () => ({ success: vi.fn(), error: vi.fn() });
  const LISTED = {
    ok: true,
    hf_erasure_complete: false,
    hf_failures: [{ repo_id: 'alice/omx_f_b', repo_type: 'dataset', reason: 'Nicht gelöscht: …' }],
    hf_repos: [
      { repo_id: 'alice/omx_f_a', outcome: 'deleted', reason: 'Gelöscht.' },
      { repo_id: 'alice/omx_f_b', outcome: 'kept', reason: 'Nicht gelöscht: …' },
    ],
    detail: 'Das Konto wurde gelöscht. Im eigenen Hugging-Face-Konto …',
  };
  const stuck = () => {
    const err = new Error('Hugging Face hat … nicht rechtzeitig geantwortet (0 von 1 gelöscht). …');
    err.status = 503;
    err.code = HUB_UNREACHABLE_CODE;
    return err;
  };
  let dialogs;
  let stop;
  beforeEach(() => {
    dialogs = [];
    stop = onStudentDeletionDialog((d) => dialogs.push(d));
  });
  afterEach(() => stop());

  it('shows the list of the student’s own datasets instead of a toast once the account is gone', async () => {
    const t = toastApi();
    const onDone = vi.fn();
    await runStudentDeletion(() => Promise.resolve(LISTED), { onDone, onError: vi.fn(), toastApi: t });
    expect(onDone).toHaveBeenCalledWith(LISTED);
    expect(dialogs).toEqual([{ kind: 'outcome', res: LISTED }]);
    expect(t.error).not.toHaveBeenCalled();
    expect(t.success).not.toHaveBeenCalled();
  });

  it('keeps the toast for an answer without a list', async () => {
    const t = toastApi();
    await runStudentDeletion(() => Promise.resolve({ ok: true, hf_erasure_complete: true }),
      { onDone: vi.fn(), onError: vi.fn(), toastApi: t });
    expect(dialogs).toEqual([]);
    expect(t.success).toHaveBeenCalledWith('Schüler gelöscht');
  });

  it('offers „Ohne Hugging Face fortfahren“ when Hugging Face kept failing, and goes on only when asked', async () => {
    const calls = [];
    const call = (opts) => {
      calls.push(opts);
      return opts.withoutHub ? Promise.resolve(LISTED) : Promise.reject(stuck());
    };
    const onDone = vi.fn();
    const onError = vi.fn();
    await runStudentDeletion(call, { onDone, onError, toastApi: toastApi() });
    expect(calls).toEqual([{ withoutHub: false }]);
    expect(onDone).not.toHaveBeenCalled();
    expect(onError).not.toHaveBeenCalled();
    expect(dialogs).toHaveLength(1);
    expect(dialogs[0].kind).toBe('hub');
    expect(dialogs[0].detail).toBe(stuck().message);
    await dialogs[0].proceed();
    expect(calls).toEqual([{ withoutHub: false }, { withoutHub: true }]);
    expect(onDone).toHaveBeenCalledWith(LISTED);
    expect(dialogs[1]).toEqual({ kind: 'outcome', res: LISTED });
  });

  it('hands every other failure to the caller', async () => {
    for (const make of [() => Object.assign(new Error('weg'), { status: 409 }),
      () => Object.assign(new Error('Hub'), { status: 503 }),
      () => Object.assign(new Error('Code'), { status: 500, code: HUB_UNREACHABLE_CODE })]) {
      const err = make();
      const onError = vi.fn();
      await runStudentDeletion(() => Promise.reject(err), { onDone: vi.fn(), onError, toastApi: toastApi() });
      expect(onError).toHaveBeenCalledWith(err);
    }
    expect(dialogs).toEqual([]);
  });

  it('falls back to the toast and the caller when no dialog is mounted', async () => {
    stop();
    const t = toastApi();
    await runStudentDeletion(() => Promise.resolve(LISTED), { onDone: vi.fn(), onError: vi.fn(), toastApi: t });
    expect(t.error).toHaveBeenCalledWith(LISTED.detail, { duration: 15000 });
    const onError = vi.fn();
    const err = stuck();
    await runStudentDeletion(() => Promise.reject(err), { onDone: vi.fn(), onError, toastApi: t });
    expect(onError).toHaveBeenCalledWith(err);
  });
});

describe('the copy', () => {
  it('names the Art. 12(3) deadline and has no decline', () => {
    expect(DELETION_DE.deadlineNote).toContain('Art. 12 Abs. 3 DSGVO');
    expect(DELETION_DE.deadlineNote).toContain('einen Monat');
    expect(Object.keys(DELETION_DE).some((k) => /decline|reject|ablehn/i.test(k))).toBe(false);
    expect(DELETION_DE.openCount(1)).toBe('1 offene Löschanfrage');
    expect(DELETION_DE.openCount(3)).toBe('3 offene Löschanfragen');
    expect(DELETION_DE.studentNotice('03.11.2026', '03.12.2026')).toContain('spätestens bis zum 03.12.2026');
  });
});
