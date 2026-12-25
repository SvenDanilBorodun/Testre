// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The compare dialogs' one read (spec §J.4.4): `hubstate` of the dataset when
// the dialog opens. Its `hub.head` is the head the dialog SHOWS and therefore
// the one the action sends (`expected_hub_sha` of an upload, `revision` of a
// pull, the head of „Beide behalten"), so a hub that moved between the dialog
// and the click is caught by the robot (§E2).

import { useEffect, useState } from 'react';

/**
 * `known`: what is known without asking, for a dataset whose copy here the robot cannot read. `again()` asks once more.
 */
export default function useHubState(fetchHubState, id, known = null) {
  const [state, setState] = useState(known ? { status: 'ready', data: known } : { status: 'loading', data: null });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (known) return undefined;
    let cancelled = false;
    setState({ status: 'loading', data: null });
    fetchHubState(id).then((data) => {
      if (!cancelled) setState({ status: 'ready', data });
    }).catch(() => {
      if (!cancelled) setState({ status: 'error', data: null });
    });
    return () => { cancelled = true; };
  }, [fetchHubState, id, known, attempt]);
  return { ...state, again: () => setAttempt((n) => n + 1) };
}
