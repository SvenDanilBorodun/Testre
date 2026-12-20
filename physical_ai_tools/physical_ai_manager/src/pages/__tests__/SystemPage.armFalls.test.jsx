// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// „Arme scannen" / „Arm scannen", „Jetzt aktualisieren" and „Daten zurücksetzen"
// on the Orange Pi's System tab stop the robot tier, which takes the arm's
// torque off: the arm falls (owner REL-Q1, 2026-12-20; warning only, Rule §2).
// While the tier runs the scan and the update ask first — „Abbrechen" sends
// nothing, the other button sends exactly the request the press always sent —
// and the reset's own confirmation says it. With the tier stopped there is no
// torque to lose: no question.

import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import SystemPage from '../SystemPage';
import {
  ARM_FALLS_CANCEL_DE, RESET_DE, SCAN_ANYWAY_DE, SCAN_DE, SCAN_TITLE_DE, UPDATE_ANYWAY_DE, UPDATE_DE,
  UPDATE_TITLE_DE,
} from '../../components/ArmFalls/armFallsCopy';

let mockPi;
vi.mock('../../utils/piMode', () => ({ __esModule: true, usePiMode: () => mockPi }));
vi.mock('../../features/piAuth/piAuth', () => ({
  __esModule: true,
  PI_AUTH_PHASE: { SESSION: 'session' },
  usePiAuth: () => ({ phase: 'session', role: 'teacher' }),
  setPiResetCode: () => {},
  noteUnauthorized: () => {},
}));
const mockToast = vi.hoisted(() => {
  const t = vi.fn();
  t.success = vi.fn();
  t.error = vi.fn();
  return t;
});
vi.mock('react-hot-toast', () => ({ __esModule: true, default: mockToast }));

function jsonRes(body, status = 200) {
  return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
}

function renderWith(robotTierUp) {
  mockPi = {
    piMode: true,
    piModeResolved: true,
    agentReachable: true,
    refreshAgentStatus: vi.fn(() => Promise.resolve(null)),
    agentStatus: {
      lan_ip: '192.168.1.7', hostname: 'edubotics-07', agent_ready: true, manager_up: true,
      robot_tier_up: robotTierUp, arms_identified: { leader: null, follower: null, both: false },
      cameras: [], images: { age_days: null, is_stale: true },
    },
  };
  global.fetch = vi.fn((url, opts = {}) => {
    const u = String(url);
    if (u.includes('/scan-arms')) return jsonRes({ ok: true, message: 'Beide Arme erkannt.' });
    if (u.includes('/update') && opts.method === 'POST') return jsonRes({ ok: true, job_id: 'j1' }, 202);
    if (u.includes('/update/status/')) return jsonRes({ status: 'running', message: 'läuft' });
    return jsonRes({});
  });
  return render(<SystemPage />);
}

const posted = (path) => global.fetch.mock.calls.filter(
  ([url, opts]) => String(url).includes(path) && opts && opts.method === 'POST');

describe('the System tab says the arm falls before it stops the robot tier', () => {
  it('„Arme scannen" while the tier runs: the warning first, „Abbrechen" scans nothing', async () => {
    renderWith(true);
    await userEvent.click(screen.getByRole('button', { name: 'Arme scannen' }));
    const dialog = screen.getByRole('alertdialog');
    expect(dialog).toHaveAccessibleName(SCAN_TITLE_DE);
    expect(dialog).toHaveAccessibleDescription(SCAN_DE);
    expect(posted('/scan-arms')).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: ARM_FALLS_CANCEL_DE }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(posted('/scan-arms')).toEqual([]);
  });

  it('„Trotzdem scannen" scans exactly as the press did, the full rescan with its force', async () => {
    renderWith(true);
    await userEvent.click(screen.getByRole('button', { name: 'Arme scannen' }));
    await userEvent.click(screen.getByRole('button', { name: SCAN_ANYWAY_DE }));
    await waitFor(() => expect(posted('/scan-arms')).toHaveLength(1));
    expect(JSON.parse(posted('/scan-arms')[0][1].body)).toEqual({});
    await waitFor(() => expect(screen.getByRole('button', { name: 'Vollständig neu scannen' })).toBeEnabled());
    await userEvent.click(screen.getByRole('button', { name: 'Vollständig neu scannen' }));
    await userEvent.click(screen.getByRole('button', { name: SCAN_ANYWAY_DE }));
    await waitFor(() => expect(posted('/scan-arms')).toHaveLength(2));
    expect(JSON.parse(posted('/scan-arms')[1][1].body)).toEqual({ force: true });
  });

  it('„Jetzt aktualisieren" while the tier runs: the warning first, then the update', async () => {
    renderWith(true);
    await userEvent.click(screen.getByRole('button', { name: 'Jetzt aktualisieren' }));
    const dialog = screen.getByRole('alertdialog');
    expect(dialog).toHaveAccessibleName(UPDATE_TITLE_DE);
    expect(dialog).toHaveAccessibleDescription(UPDATE_DE);
    await userEvent.click(screen.getByRole('button', { name: ARM_FALLS_CANCEL_DE }));
    expect(posted('/update')).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Jetzt aktualisieren' }));
    await userEvent.click(screen.getByRole('button', { name: UPDATE_ANYWAY_DE }));
    await waitFor(() => expect(posted('/update')).toHaveLength(1));
  });

  it('with the tier stopped, scan and update run at once, without a question', async () => {
    renderWith(false);
    await userEvent.click(screen.getByRole('button', { name: 'Arme scannen' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    await waitFor(() => expect(posted('/scan-arms')).toHaveLength(1));
    await userEvent.click(screen.getByRole('button', { name: 'Jetzt aktualisieren' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    await waitFor(() => expect(posted('/update')).toHaveLength(1));
  });

  it('„Daten zurücksetzen" says it in its own confirmation while the tier runs', async () => {
    renderWith(true);
    await userEvent.click(screen.getByRole('button', { name: 'Daten zurücksetzen' }));
    expect(screen.getByTestId('reset-arm-falls')).toHaveTextContent(RESET_DE);
    expect(posted('/factory-reset')).toEqual([]);
  });

  it('„Daten zurücksetzen" with the tier stopped says nothing about the arm', async () => {
    renderWith(false);
    await userEvent.click(screen.getByRole('button', { name: 'Daten zurücksetzen' }));
    expect(screen.queryByTestId('reset-arm-falls')).toBeNull();
  });
});
