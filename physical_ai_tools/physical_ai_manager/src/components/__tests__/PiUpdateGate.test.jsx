// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The Orange Pi forced-update gate: the Pi's parity for the Windows GUI's
// non-closable startup update modal. These lock the load-bearing UX: the modal
// shows ONLY when the cloud advertises a newer release AND we're in Pi mode, and
// the „Ohne Update fortfahren" skip appears ONLY after a FAILED attempt.

import React from 'react';
import { render, screen, waitFor, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import PiUpdateGate from '../PiUpdateGate';
import {
  ARM_FALLS_CANCEL_DE, UPDATE_ANYWAY_DE, UPDATE_DE, UPDATE_TITLE_DE,
} from '../ArmFalls/armFallsCopy';

// usePiMode — controllable snapshot.
let mockPi;
vi.mock('../../utils/piMode', () => ({
  __esModule: true,
  usePiMode: () => mockPi,
}));

function jsonRes(body, { ok = true, status = 200 } = {}) {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) });
}

// Per-test knobs for the fetch dispatcher.
let checkPayload;
let statusPayload;

beforeEach(() => {
  mockPi = { piMode: true, piModeResolved: true };
  checkPayload = { update_available: true, latest_version: '2.13.0', current_version: '2.12.2' };
  statusPayload = { status: 'succeeded', message: 'Aktualisierung abgeschlossen.' };

  global.fetch = vi.fn((url, opts = {}) => {
    const u = String(url);
    if (u.includes('/update/check')) return jsonRes(checkPayload);
    if (u.includes('/update/status/')) return jsonRes(statusPayload);
    if (u.includes('/update') && (opts.method || 'GET') === 'POST') {
      return jsonRes({ ok: true, job_id: 'j1', status: 'running' }, { status: 202 });
    }
    return jsonRes({});
  });
});

describe('PiUpdateGate', () => {
  it('shows the forced modal when the cloud advertises a newer release', async () => {
    render(<PiUpdateGate />);
    expect(await screen.findByText('Ein Update ist verfügbar!')).toBeInTheDocument();
    // The advertised + current versions are shown (GUI parity).
    expect(screen.getByText('2.13.0')).toBeInTheDocument();
    expect(screen.getByText(/2\.12\.2/)).toBeInTheDocument();
    // Primary action present; skip hidden until a failure.
    expect(screen.getByRole('button', { name: 'Jetzt aktualisieren' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ohne Update fortfahren' })).toBeNull();
  });

  it('renders nothing when no update is available', async () => {
    checkPayload = { update_available: false, latest_version: '', current_version: '2.12.2' };
    render(<PiUpdateGate />);
    await waitFor(() =>
      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/update/check'),
        expect.anything()
      )
    );
    expect(screen.queryByText('Ein Update ist verfügbar!')).toBeNull();
  });

  it('renders nothing (and never probes) when not in Pi mode', async () => {
    mockPi = { piMode: false, piModeResolved: true };
    render(<PiUpdateGate />);
    // Flush any pending microtasks so a stray probe would have fired.
    await Promise.resolve();
    expect(screen.queryByText('Ein Update ist verfügbar!')).toBeNull();
    const probed = global.fetch.mock.calls.some((c) => String(c[0]).includes('/update/check'));
    expect(probed).toBe(false);
  });

  it('reveals „Ohne Update fortfahren" only after a failed attempt, then dismisses on skip', async () => {
    statusPayload = { status: 'failed', message: 'Aktualisierung fehlgeschlagen.' };
    render(<PiUpdateGate />);

    await screen.findByText('Ein Update ist verfügbar!');
    // Skip is hidden before any attempt.
    expect(screen.queryByRole('button', { name: 'Ohne Update fortfahren' })).toBeNull();

    await userEvent.click(screen.getByRole('button', { name: 'Jetzt aktualisieren' }));

    // The update job failed → skip button now appears (fail-gated).
    const skip = await screen.findByRole('button', { name: 'Ohne Update fortfahren' });
    expect(skip).toBeInTheDocument();
    // The POST used method POST against the same-origin proxy.
    const postCall = global.fetch.mock.calls.find(
      (c) => String(c[0]).includes('/api/system/update') && (c[1]?.method) === 'POST'
    );
    expect(postCall).toBeTruthy();

    // Skipping dismisses the modal.
    await userEvent.click(skip);
    await waitFor(() =>
      expect(screen.queryByText('Ein Update ist verfügbar!')).toBeNull()
    );
  });

  it('recovers from a 409 (sibling browser updating): button re-enables, skip appears', async () => {
    // Audit fix 1a: the agent's single-flight guard 409s a second browser's
    // POST with NO job_id to poll. The non-closable modal must not be left with
    // a permanently-disabled button and no skip.
    global.fetch = vi.fn((url, opts = {}) => {
      const u = String(url);
      if (u.includes('/update/check')) return jsonRes(checkPayload);
      if (u.includes('/update') && (opts.method || 'GET') === 'POST') {
        return jsonRes(
          { ok: false, message: 'Eine Aktualisierung läuft bereits — bitte warten.' },
          { ok: false, status: 409 }
        );
      }
      return jsonRes({});
    });
    render(<PiUpdateGate />);
    await screen.findByText('Ein Update ist verfügbar!');

    await userEvent.click(screen.getByRole('button', { name: 'Jetzt aktualisieren' }));

    // Skip route unlocked + primary re-enabled (not stuck on „läuft …" disabled).
    const skip = await screen.findByRole('button', { name: 'Ohne Update fortfahren' });
    expect(skip).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Erneut versuchen' })).toBeEnabled();
    // The sibling's in-progress note shows; the failure banner does NOT (the
    // job is in flight, not failed).
    expect(screen.getByText(/läuft bereits/)).toBeInTheDocument();
    expect(screen.queryByText(/Aktualisierung fehlgeschlagen\./)).toBeNull();
  });

  it('retries the availability probe through the backoff and arms once the agent answers', async () => {
    // Audit fix 2: a 502 during the documented agent boot-race must not
    // silently disarm the forced gate for the whole page load.
    vi.useFakeTimers();
    try {
      let checkCalls = 0;
      global.fetch = vi.fn((url) => {
        const u = String(url);
        if (u.includes('/update/check')) {
          checkCalls += 1;
          if (checkCalls <= 2) return jsonRes({}, { ok: false, status: 502 });
          return jsonRes(checkPayload);
        }
        return jsonRes({});
      });
      render(<PiUpdateGate />);

      // Initial probe 502s → no gate yet (flush the fetch microtask chain).
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(screen.queryByText('Ein Update ist verfügbar!')).toBeNull();

      // First backoff step (1 s) → second probe 502s too.
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
      expect(screen.queryByText('Ein Update ist verfügbar!')).toBeNull();

      // Second backoff step (2 s) → the agent answers → the forced gate arms.
      await act(async () => {
        await vi.advanceTimersByTimeAsync(2000);
      });
      expect(screen.getByText('Ein Update ist verfügbar!')).toBeInTheDocument();
      expect(checkCalls).toBe(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it('gives up permanently after the backoff schedule exhausts (one logical probe)', async () => {
    vi.useFakeTimers();
    try {
      global.fetch = vi.fn((url) => {
        const u = String(url);
        if (u.includes('/update/check')) return jsonRes({}, { ok: false, status: 502 });
        return jsonRes({});
      });
      render(<PiUpdateGate />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      // The full schedule: initial + retries at 1/2/4/8/15 s.
      await act(async () => {
        await vi.advanceTimersByTimeAsync(60000);
      });
      const probes = () =>
        global.fetch.mock.calls.filter((c) => String(c[0]).includes('/update/check')).length;
      expect(probes()).toBe(6);
      // No periodic re-check after exhaustion — one logical probe.
      await act(async () => {
        await vi.advanceTimersByTimeAsync(120000);
      });
      expect(probes()).toBe(6);
      expect(screen.queryByText('Ein Update ist verfügbar!')).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});

// The update stops the robot tier first, which takes the arm's torque off: the
// arm falls (owner REL-Q1, 2026-12-20; warning only). While the tier runs the
// gate's „Jetzt aktualisieren" asks first; with it stopped it updates at once
// (the tests above: no agentStatus, nothing to lose).
describe('PiUpdateGate — the arm falls', () => {
  const posts = () => global.fetch.mock.calls.filter(
    (c) => String(c[0]).includes('/api/system/update') && (c[1]?.method) === 'POST');

  it('while the robot tier runs: the warning first, „Abbrechen" updates nothing, the other button updates', async () => {
    mockPi = { piMode: true, piModeResolved: true, agentStatus: { robot_tier_up: true } };
    render(<PiUpdateGate />);
    await userEvent.click(await screen.findByRole('button', { name: 'Jetzt aktualisieren' }));
    const dialog = screen.getByRole('alertdialog');
    expect(dialog).toHaveAccessibleName(UPDATE_TITLE_DE);
    expect(dialog).toHaveAccessibleDescription(UPDATE_DE);
    expect(posts()).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: ARM_FALLS_CANCEL_DE }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(posts()).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Jetzt aktualisieren' }));
    await userEvent.click(screen.getByRole('button', { name: UPDATE_ANYWAY_DE }));
    await waitFor(() => expect(posts()).toHaveLength(1));
  });

  it('with only the arm container running (the server crashed): the warning first', async () => {
    mockPi = { piMode: true, piModeResolved: true,
      agentStatus: { robot_tier_up: false, container_status: { open_manipulator: 'running', physical_ai_server: 'exited' } } };
    render(<PiUpdateGate />);
    await userEvent.click(await screen.findByRole('button', { name: 'Jetzt aktualisieren' }));
    expect(screen.getByRole('alertdialog')).toHaveAccessibleName(UPDATE_TITLE_DE);
    expect(posts()).toEqual([]);
  });

  it('with the robot tier stopped: no question', async () => {
    mockPi = { piMode: true, piModeResolved: true, agentStatus: { robot_tier_up: false } };
    render(<PiUpdateGate />);
    await userEvent.click(await screen.findByRole('button', { name: 'Jetzt aktualisieren' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    await waitFor(() => expect(posts()).toHaveLength(1));
  });
});
