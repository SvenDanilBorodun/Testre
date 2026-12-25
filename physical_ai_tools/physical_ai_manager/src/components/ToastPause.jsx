/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

import { useEffect, useRef } from 'react';
import { useToasterStore } from 'react-hot-toast';

/**
 * react-hot-toast stops the time of every box while the mouse is on one, until
 * the mouse leaves. A box that is TAKEN AWAY under the mouse (by a page's limit
 * of three, by its own button) never says that the mouse left it, so the time
 * stood still for good and every later box stayed, over the buttons under it.
 *
 * While the time stands still no box runs out: one that goes was taken away.
 * Then this tells the library, in the browser's own words, that the mouse left.
 * It stands beside the app's one <Toaster> (App.js), whoever takes the box.
 */
export default function ToastPause() {
  const { toasts, pausedAt } = useToasterStore();
  const before = useRef([]);
  useEffect(() => {
    const shown = toasts.filter((t) => t.visible).map((t) => t.id);
    const taken = before.current.some((id) => !shown.includes(id));
    before.current = shown;
    if (pausedAt && taken) {
      document.querySelector('.su-toaster')?.dispatchEvent(new MouseEvent('mouseout', { bubbles: true }));
    }
  }, [toasts, pausedAt]);
  return null;
}
