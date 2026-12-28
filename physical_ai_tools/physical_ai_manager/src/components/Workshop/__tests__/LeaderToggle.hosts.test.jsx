/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The leader's switch of the two hosts in schools, an Orange Pi and today's Windows window, is byte for byte what it was before
// the native app had one of its own (spec C, C5-02, RC-13). The snapshot was written by the component at 42de2679a: never write
// it anew with today's code; what changes there on purpose is changed in it by hand.

import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import LeaderToggle from '../LeaderToggle';

vi.mock('react-hot-toast', () => {
  const t = vi.fn();
  t.success = vi.fn();
  t.error = vi.fn();
  return { __esModule: true, default: t };
});
vi.mock('../../../utils/rosConnectionManager', () => ({ __esModule: true, default: { ros: null } }));
const page = vi.hoisted(() => ({ of: {}, state: {} }));
vi.mock('react-redux', () => ({ __esModule: true, useSelector: (sel) => sel(page.state) }));
vi.mock('../../../utils/piMode', async (importOriginal) => ({ ...(await importOriginal()), usePiMode: () => page.of }));

const HOSTS = {
  'an Orange Pi': { piMode: true, stationMode: false, systemHost: true, piModeResolved: true },
  "today's Windows window": { piMode: false, stationMode: false, systemHost: false, piModeResolved: true },
};
const settle = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

async function shows(host, status, { phase = 0, lockedReason = null } = {}, does = async () => {}) {
  page.of = HOSTS[host];
  page.state = { tasks: { taskStatus: { phase, capabilities: { has_leader: true } } } };
  global.fetch = vi.fn((_url, options = {}) => (options.method === 'POST'
    ? new Promise(() => {})
    : Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(status) })));
  render(<LeaderToggle isActive lockedReason={lockedReason} />);
  await settle();
  await does();
  return document.body.innerHTML;
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe.each(Object.keys(HOSTS))('%s', (host) => {
  it.each([
    ['the leader is on', { follower_only: false }, {}],
    ['the leader is off', { follower_only: true }, {}],
    ['a take is recorded', { follower_only: false }, { phase: 3 }],
    ['Vormachen has the arm', { follower_only: true }, { lockedReason: 'Vormachen ist offen.' }],
    ['the bridge is busy', { follower_only: false, busy: true }, {}],
    ['there is no leader', { follower_only: false, has_leader: false }, {}],
  ])('%s', async (_what, status, how) => {
    expect(await shows(host, status, how)).toMatchSnapshot();
  });

  it('both questions, and the wait after a press', async () => {
    expect(await shows(host, { follower_only: false }, {}, async () => {
      fireEvent.click(screen.getByRole('button', { name: /Leader abschalten/ }));
      await settle();
    })).toMatchSnapshot();
  });

  it('the way back', async () => {
    expect(await shows(host, { follower_only: true }, {}, async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Leader verbinden' }));
      await settle();
    })).toMatchSnapshot();
    fireEvent.click(screen.getByRole('button', { name: 'Verbinden' }));
    await settle();
    expect(document.body.innerHTML).toMatchSnapshot();
  });
});
