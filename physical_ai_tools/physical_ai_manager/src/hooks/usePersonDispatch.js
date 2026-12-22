// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

import { useCallback } from 'react';
import { useSelector, useStore } from 'react-redux';

/**
 * `dispatch` for the teacher's and the admin's pages, which store what the
 * cloud answers: an answer that arrives after another person signed in
 * (hooks/useTakeSession.js) writes nothing.
 */
export default function usePersonDispatch() {
  const store = useStore();
  const person = useSelector((s) => s.auth.session?.user?.id);
  return useCallback(
    (action) => (store.getState().auth.session?.user?.id === person ? store.dispatch(action) : undefined),
    [store, person]
  );
}
