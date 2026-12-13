/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The robot link's generation (utils/rosConnectionGeneration) as a React
// value: a component re-renders on each new rosbridge connection, for a
// component that must act on a new link itself (WorkshopPage's entry mat
// check). Topics follow every new link through hooks/useRosTopic (release
// 2.41.12).

import { useSyncExternalStore } from 'react';

import {
  rosConnectionGeneration,
  subscribeRosConnectionGeneration,
} from '../utils/rosConnectionGeneration';

export default function useRosConnectionGeneration() {
  return useSyncExternalStore(subscribeRosConnectionGeneration, rosConnectionGeneration, rosConnectionGeneration);
}
