// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

import { useCallback, useRef } from 'react';
import { flushSync } from 'react-dom';
import { useDispatch } from 'react-redux';
import { setSession } from '../features/auth/authSlice';
import { dropPreviousStudent } from '../utils/signOut';

/**
 * Every session StudentApp and WebApp get goes through the function returned
 * here. A session can end without „Abmelden" (a revoked refresh token, a
 * sign-out in another tab), and then everything stays for the same person
 * coming back. When the NEXT session is another person's, everything of the
 * previous one goes first. A token refresh is the same person and clears
 * nothing.
 */
export default function useTakeSession() {
  const dispatch = useDispatch();
  const lastSessionRef = useRef(null);
  return useCallback(
    (next) => {
      const last = lastSessionRef.current;
      if (next) lastSessionRef.current = next;
      if (last && next && last.user?.id !== next.user?.id) {
        // flushSync: the login gate closes for one commit, so a page still open
        // (the session was swapped in place) is unmounted with what it holds.
        flushSync(() => dispatch(dropPreviousStudent(last.access_token)));
      }
      dispatch(setSession(next));
    },
    [dispatch]
  );
}
