// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// SA-21 (2026-11-13): the Windows GUI's :8769 bridge now REFUSES a POST
// without an Origin (gui/app/roboter_studio_control.py::_origin_allowed). That
// is safe only because the SPA's switch always carries one: its fetch is a
// cross-origin request (http://localhost → http://localhost:8769) in the
// default CORS mode, for which the Fetch standard always serializes the page's
// origin into `Origin` — whatever the referrer policy. A `mode: 'no-cors'` or
// `mode: 'same-origin'`, or a `referrerPolicy: 'no-referrer'` on a no-cors
// request, would change that, so this file fences the call's shape.

import fs from 'node:fs';
import path from 'node:path';
import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import LeaderToggle from '../LeaderToggle';

vi.mock('react-redux', () => ({ __esModule: true, useSelector: (sel) => sel({ tasks: { taskStatus: {} } }) }));
const page = vi.hoisted(() => ({ of: {} }));
vi.mock('../../../utils/piMode', async (importOriginal) => ({ ...(await importOriginal()), usePiMode: () => page.of }));

const SRC = fs.readFileSync(path.join(__dirname, '..', 'LeaderToggle.jsx'), 'utf8');

describe('the leader switch always carries an Origin', () => {
  it('posts through rsFetch with the default (CORS) mode and nothing that strips Origin', () => {
    expect(SRC).toMatch(/rsFetch\(rsControlBase\(systemHost\), path, \{ method: 'POST' \}, TOGGLE_TIMEOUT_MS\)/);
    expect(SRC).toMatch(/await fetch\(`\$\{base\}\$\{path\}`, \{ \.\.\.options, signal: ctrl\.signal \}\)/);
    expect(SRC).not.toMatch(/\bmode\s*:/);
    expect(SRC).not.toMatch(/referrerPolicy/);
    expect(SRC).not.toMatch(/no-cors/);
  });

  it('the Windows base is another origin than the page, so the request is cross-origin', async () => {
    const { rsControlBase } = await import('../../../utils/piMode');
    expect(rsControlBase(false)).toBe('http://localhost:8769');
    expect(rsControlBase(true)).toBe('/api/system');
  });
});

// RC-5 (spec C): in the native app's window the switch belongs to the station that serves the page. :8769 on that PC is the
// old product's: it would answer with the state of its own robot, and refuse the switch.
describe('where the leader switch sends its requests', () => {
  const requests = async (of, confirm) => {
    page.of = { piModeResolved: true, ...of };
    global.fetch = vi.fn(() => Promise.resolve({
      ok: true, status: 200, json: () => Promise.resolve({ ok: true, follower_only: true, ready: true, has_leader: true }),
    }));
    render(<LeaderToggle isActive />);
    fireEvent.click(await screen.findByRole('button', { name: 'Leader verbinden' }));
    fireEvent.click(screen.getByRole('button', { name: confirm }));
    await waitFor(() => expect(global.fetch.mock.calls.length).toBeGreaterThanOrEqual(2));
    return global.fetch.mock.calls.slice(0, 2).map(([url]) => url);
  };

  it.each([
    ['the native app\'s window', { piMode: false, stationMode: true, systemHost: true }, '/api/system', 'Jetzt fahren'],
    ['an Orange Pi', { piMode: true, stationMode: false, systemHost: true }, '/api/system', 'Verbinden'],
    ['today\'s Windows window', { piMode: false, stationMode: false, systemHost: false }, 'http://localhost:8769', 'Verbinden'],
  ])('%s', async (_, of, base, confirm) => {
    expect(await requests(of, confirm)).toEqual([`${base}/roboter-studio/status`, `${base}/roboter-studio/leader-enable`]);
  });
});
