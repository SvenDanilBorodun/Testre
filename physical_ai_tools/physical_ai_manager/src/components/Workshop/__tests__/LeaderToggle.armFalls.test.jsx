/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The leader toggle recreates the arm container, which takes the follower's
// torque off: the arm falls (owner REL-Q1, 2026-12-20; warning only, Rule §2).
// „Leader abschalten (Roboter Studio)" asks first, „Abbrechen" sends nothing and
// „Trotzdem abschalten" sends exactly the request it always sent; „Leader
// verbinden" says it in its own confirmation.

import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import LeaderToggle from '../LeaderToggle';
import {
  ARM_FALLS_CANCEL_DE, LEADER_OFF_ANYWAY_DE, LEADER_OFF_DE, LEADER_OFF_TITLE_DE, LEADER_ON_DE,
} from '../../ArmFalls/armFallsCopy';

vi.mock('react-redux', () => ({
  __esModule: true,
  useSelector: (sel) => sel({ tasks: { taskStatus: { phase: 0, capabilities: { has_leader: true } } } }),
}));
vi.mock('react-hot-toast', () => {
  const t = vi.fn();
  t.success = vi.fn();
  t.error = vi.fn();
  return { __esModule: true, default: t };
});
vi.mock('../../../utils/rosConnectionManager', () => ({ __esModule: true, default: { ros: null } }));
vi.mock('roslib', () => ({
  __esModule: true,
  default: { Topic: function () { this.subscribe = () => {}; this.unsubscribe = () => {}; } },
}));

const posts = () => global.fetch.mock.calls.filter(([, opts]) => opts && opts.method === 'POST')
  .map(([url]) => String(url));

function bridge(followerOnly) {
  global.fetch = vi.fn((url, opts = {}) => Promise.resolve({
    ok: true,
    json: () => Promise.resolve(opts.method === 'POST'
      ? { ok: true, message: 'ok' }
      : { follower_only: followerOnly, busy: false }),
  }));
}

describe('„Leader abschalten (Roboter Studio)" says first that the arm falls', () => {
  it('shows the warning before anything is sent', async () => {
    bridge(false);
    render(<LeaderToggle isActive />);
    fireEvent.click(await screen.findByRole('button', { name: 'Leader abschalten (Roboter Studio)' }));
    const dialog = screen.getByRole('alertdialog');
    expect(dialog).toHaveAccessibleName(LEADER_OFF_TITLE_DE);
    expect(dialog).toHaveAccessibleDescription(LEADER_OFF_DE);
    expect(screen.getByRole('button', { name: ARM_FALLS_CANCEL_DE })).toHaveFocus();
    expect(posts()).toEqual([]);
  });

  it('„Abbrechen" sends nothing', async () => {
    bridge(false);
    render(<LeaderToggle isActive />);
    fireEvent.click(await screen.findByRole('button', { name: 'Leader abschalten (Roboter Studio)' }));
    fireEvent.click(screen.getByRole('button', { name: ARM_FALLS_CANCEL_DE }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    await new Promise((r) => setTimeout(r, 20));
    expect(posts()).toEqual([]);
  });

  it('„Trotzdem abschalten" sends the leader-disable request, once', async () => {
    bridge(false);
    render(<LeaderToggle isActive />);
    fireEvent.click(await screen.findByRole('button', { name: 'Leader abschalten (Roboter Studio)' }));
    fireEvent.click(screen.getByRole('button', { name: LEADER_OFF_ANYWAY_DE }));
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(posts()[0]).toContain('/roboter-studio/leader-disable');
  });
});

describe('„Leader verbinden" says it in its own confirmation', () => {
  it('the confirmation names the fall before „Verbinden" sends anything', async () => {
    bridge(true);
    render(<LeaderToggle isActive />);
    fireEvent.click(await screen.findByRole('button', { name: 'Leader verbinden' }));
    expect(screen.getByTestId('leader-on-falls')).toHaveTextContent(LEADER_ON_DE);
    expect(posts()).toEqual([]);
    fireEvent.click(screen.getByRole('button', { name: 'Abbrechen' }));
    await new Promise((r) => setTimeout(r, 20));
    expect(posts()).toEqual([]);
    fireEvent.click(screen.getByRole('button', { name: 'Leader verbinden' }));
    fireEvent.click(screen.getByRole('button', { name: 'Verbinden' }));
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(posts()[0]).toContain('/roboter-studio/leader-enable');
  });
});
