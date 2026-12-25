/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// A box that is taken away under the mouse ends the library's pause
// (components/ToastPause.jsx). The app's own <Toaster> and a page's real limit
// of three; the page around it and the cloud are stubs. In jsdom the mouse is
// what the browser would report: it enters a box, and once that box is gone
// nothing says that it left (measured in Chromium, docs/changelog).

import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import toast from 'react-hot-toast';

import App from '../App';
import { showUndoToast } from '../components/Workshop/sammlung/drawerParts';

vi.mock('../components/Daten/DatenPage', () => ({ __esModule: true, default: () => <i /> }));
vi.mock('../WebApp', () => ({ __esModule: true, default: () => <i /> }));
vi.mock('../components/BuildConfigBanner', () => ({ __esModule: true, default: () => null }));
vi.mock('../hooks/useVersionCheck', () => ({ __esModule: true, default: () => {} }));
vi.mock('../utils/piMode', () => ({ __esModule: true, PiModeProvider: ({ children }) => children }));
// Daten is the page here: its limit is the same loop as the other four pages'.
vi.mock('../StudentApp', async () => ({ __esModule: true, default: (await import('../pages/EditDatasetPage')).default }));

const pass = async (seconds) => {
  for (let i = 0; i < seconds * 4; i += 1) {
    await act(async () => { await vi.advanceTimersByTimeAsync(250); }); // eslint-disable-line no-await-in-loop
  }
};
const say = (text) => act(() => { toast.error(text); }); // stands 6 s
const boxes = () => screen.queryAllByRole('status').map((box) => box.textContent);
const mouseOn = (text) => fireEvent.mouseOver(screen.getByText(text));
const mouseLeaves = (text) => fireEvent.mouseOut(screen.getByText(text), { relatedTarget: document.body });

beforeEach(() => {
  vi.useFakeTimers();
  window.matchMedia = () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} });
});
afterEach(() => {
  act(() => { toast.remove(); });
  vi.useRealTimers();
});

test('the limit takes the box the mouse is on: the others, and later ones, go after their time', async () => {
  render(<App />);
  for (const n of [1, 2, 3]) say(`Meldung ${n}`);
  mouseOn('Meldung 1');
  say('Meldung 4');
  await pass(2);
  expect(boxes()).toEqual(['Meldung 4', 'Meldung 3', 'Meldung 2']);
  await pass(6);
  expect(boxes()).toEqual([]);
  say('Meldung 5');
  await pass(8);
  expect(boxes()).toEqual([]);
});

test('„Rückgängig" in a box: it goes under the mouse, and the next one goes after its time', async () => {
  render(<App />);
  const undo = vi.fn();
  act(() => { showUndoToast('Gelöscht.', undo); });
  mouseOn('Rückgängig');
  fireEvent.click(screen.getByRole('button', { name: 'Rückgängig' }));
  expect(undo).toHaveBeenCalledTimes(1);
  await pass(2);
  say('Meldung');
  await pass(8);
  expect(boxes()).toEqual([]);
});

test('reading a box: it stays under the mouse for as long as nobody takes one away, and goes once the mouse has left', async () => {
  render(<App />);
  say('Meldung 1');
  await pass(5.5);
  say('Meldung 2');
  await pass(0.25);
  mouseOn('Meldung 2');
  await pass(30);
  expect(boxes()).toEqual(['Meldung 2', 'Meldung 1']);
  mouseLeaves('Meldung 2');
  await pass(8);
  expect(boxes()).toEqual([]);
});

test('a box that ran out by itself just before the mouse came is not one that was taken away', async () => {
  render(<App />);
  say('Meldung 1');
  await pass(3);
  say('Meldung 2');
  await pass(3.25); // the first has run out and is on its way out
  mouseOn('Meldung 2');
  await pass(30);
  expect(boxes()).toEqual(['Meldung 2']);
});
