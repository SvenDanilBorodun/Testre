// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The teacher web's half of utils/__tests__/sessionHandover.test.jsx: a session
// that ended without „Abmelden", then another teacher in the same page. The
// previous teacher's classes and students must be gone; the same teacher coming
// back keeps them. WebApp and the dashboard are real, over the app's own store;
// the cloud's answers and Supabase's auth events come from the test.

import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import React from 'react';
import { act, render, screen } from '@testing-library/react';
import { Provider } from 'react-redux';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { store } from '../store/store';
import { signedOut } from '../features/session/sessionActions';
import { selectClassroom } from '../features/teacher/teacherSlice';
import WebApp from '../WebApp';

const h = vi.hoisted(() => ({
  fire: null,
  dashboards: 0,
  held: null, // a token whose answers wait in `late` until the test lets them in
  late: [],
  authSignOut: vi.fn(() => Promise.resolve({ error: null })),
}));

const CLASSES = {
  anna: [{ id: 'c-7b', name: 'Klasse 7b von Anna', student_count: 1 }],
  ben: [{ id: 'c-9a', name: 'Klasse 9a von Ben', student_count: 0 }],
};
const who = (token) => token.split('-')[1];
const answer = (token, value) =>
  token === h.held ? new Promise((resolve) => { h.late.push(() => resolve(value)); }) : Promise.resolve(value);

vi.mock('../services/teacherApi', async (importOriginal) => ({
  ...(await importOriginal()),
  listClassrooms: (token) => answer(token, CLASSES[who(token)]),
  listDeletionRequests: () => Promise.resolve([]),
  // The cloud answers another teacher's class with a 404 (Rule §4).
  getClassroom: (token, id) => {
    const found = CLASSES[who(token)].find((c) => c.id === id);
    return found
      ? answer(token, { ...found, students: [{ id: 's-mia', username: 'mia', full_name: 'Mia Muster' }] })
      : Promise.reject(Object.assign(new Error('Klasse nicht gefunden'), { status: 404 }));
  },
}));
vi.mock('../services/meApi', async (importOriginal) => ({
  ...(await importOriginal()),
  getMe: (token) => Promise.resolve({ role: 'teacher', username: who(token), full_name: `Lehrkraft ${who(token)}` }),
}));
vi.mock('../components/teacher/StudentRow', () => ({ default: ({ student }) => <div>{student.full_name}</div> }));
vi.mock('../components/LoginForm', () => ({ default: () => <div data-testid="login" /> }));
vi.mock('../components/teacher/StudentDeletionDialog', async () => {
  const { useEffect } = await vi.importActual('react');
  function CountsDashboardMounts() {
    useEffect(() => { h.dashboards += 1; }, []);
    return null;
  }
  return { default: CountsDashboardMounts };
});
vi.mock('../lib/supabaseClient', () => ({
  supabase: {
    auth: {
      getSession: () => Promise.resolve({ data: { session: sessionOf('anna') } }),
      signOut: h.authSignOut,
      onAuthStateChange: (callback) => {
        h.fire = callback;
        return { data: { subscription: { unsubscribe: () => {} } } };
      },
    },
  },
}));

function sessionOf(name, version = 1) {
  return { access_token: `token-${name}-${version}`, user: { id: `id-${name}`, email: `${name}@edubotics.local` } };
}

/** Teacher „anna" is signed in and has opened a class. */
async function mountWithAnnasClassOpen() {
  render(<Provider store={store}><WebApp /></Provider>);
  await screen.findByText('Klasse 7b von Anna');
  act(() => { store.dispatch(selectClassroom('c-7b')); });
  await screen.findByText('Mia Muster');
}

const fire = (event, session) => act(async () => { h.fire(event, session); });

beforeEach(() => {
  store.dispatch(signedOut());
  Object.assign(h, { dashboards: 0, held: null, late: [] });
  vi.clearAllMocks();
});
afterEach(() => vi.restoreAllMocks());

describe('another teacher in a page whose session ended by itself', () => {
  for (const [how, end] of [
    ['after the login form', () => fire('SIGNED_OUT', null)],
    ['swapped in place', () => Promise.resolve()],
  ]) {
    it(`finds neither the previous teacher's classes nor their students (${how})`, async () => {
      await mountWithAnnasClassOpen();
      await end();
      await fire('SIGNED_IN', sessionOf('ben'));
      expect(await screen.findByText('Klasse 9a von Ben')).toBeInTheDocument();
      expect(screen.queryByText('Mia Muster')).toBeNull();
      expect(document.body.textContent).not.toMatch(/7b|Anna/i);
      expect(store.getState().teacher).toMatchObject({ selectedClassroomId: null, selectedClassroom: null });
      expect(store.getState().auth.session.user.id).toBe('id-ben');
      expect(h.dashboards).toBe(2);                     // what the page held in its own state is gone too
      expect(h.authSignOut).not.toHaveBeenCalled();     // the fresh login is not revoked
    });
  }
});

describe('an answer of the previous teacher that comes late', () => {
  it("writes nothing over the next teacher's classes", async () => {
    await mountWithAnnasClassOpen();
    h.held = 'token-anna-2';
    await fire('TOKEN_REFRESHED', sessionOf('anna', 2)); // the class list and the open class are asked again
    expect(h.late).toHaveLength(2);
    await fire('SIGNED_IN', sessionOf('ben'));
    await screen.findByText('Klasse 9a von Ben');
    await act(async () => { h.late.forEach((arrive) => arrive()); });
    expect(screen.getByText('Klasse 9a von Ben')).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/7b|Anna/i);
    expect(store.getState().teacher).toMatchObject({ classrooms: CLASSES.ben, selectedClassroom: null });
  });

  it('has one way into the store on every teacher and admin page', () => {
    const around = ['pages/teacher', 'components/teacher', 'pages/admin', 'components/admin'].flatMap((dir) =>
      readdirSync(join(process.cwd(), 'src', dir))
        .filter((name) => /\.jsx?$/.test(name))
        .map((name) => join(dir, name))
        .filter((file) => /\buseDispatch\b/.test(readFileSync(join(process.cwd(), 'src', file), 'utf8'))));
    expect(around).toEqual([]);
  });
});

describe('the same teacher', () => {
  it('keeps the open class over a token refresh and over signing in again', async () => {
    await mountWithAnnasClassOpen();
    await fire('TOKEN_REFRESHED', sessionOf('anna', 2));
    expect(h.dashboards).toBe(1);
    expect(await screen.findByText('Mia Muster')).toBeInTheDocument();
    await fire('SIGNED_OUT', null);
    expect(screen.getByTestId('login')).toBeInTheDocument();
    await fire('SIGNED_IN', sessionOf('anna', 3));
    expect(await screen.findByText('Mia Muster')).toBeInTheDocument();
  });
});
