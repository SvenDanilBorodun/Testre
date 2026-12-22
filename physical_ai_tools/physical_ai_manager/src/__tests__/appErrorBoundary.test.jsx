// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// A render error anywhere in the app used to unmount everything and leave a
// white page. The real entry file is executed here, once per build, with an app
// that throws: the page must say what to do, and the console must still name
// the error.

import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

vi.mock('../utils/bootScrubOnLoad', () => ({}));
vi.mock('../reportWebVitals', () => ({ __esModule: true, default: () => {} }));
vi.mock('../hooks/useVersionCheck', () => ({ __esModule: true, default: () => {} }));
vi.mock('../StudentApp', () => ({
  __esModule: true,
  default: () => { throw new Error('student render error'); },
}));
vi.mock('../WebApp', () => ({
  __esModule: true,
  default: () => { throw new Error('teacher render error'); },
}));

const realLocation = window.location;

describe.each([
  ['student', 'student render error'],
  ['web', 'teacher render error'],
])('the %s build after a render error', (mode, message) => {
  let logged;
  beforeEach(() => {
    vi.resetModules();
    vi.doMock('../constants/appMode', () => ({ APP_MODE: mode }));
    document.body.innerHTML = '<div id="root"></div>';
    logged = [];
    vi.spyOn(console, 'error').mockImplementation((...args) => logged.push(...args));
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.doUnmock('../constants/appMode');
    Object.defineProperty(window, 'location', { configurable: true, value: realLocation });
  });

  it('says so in German, offers a reload, and the error reaches the console', async () => {
    await import('../index');
    expect(await screen.findByRole('alert')).toHaveTextContent('Die Seite kann gerade nicht angezeigt werden.');
    await waitFor(() => expect(logged.some((entry) => String(entry?.message ?? entry).includes(message))).toBe(true));

    const reload = vi.fn();
    Object.defineProperty(window, 'location', { configurable: true, value: { reload } });
    await userEvent.click(screen.getByRole('button', { name: 'Seite neu laden' }));
    expect(reload).toHaveBeenCalledTimes(1);
  });
});
