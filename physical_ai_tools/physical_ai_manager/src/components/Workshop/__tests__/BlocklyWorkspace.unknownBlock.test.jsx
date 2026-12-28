/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// A program from a newer version holds a block type this page does not know.
// Blockly stops loading there: the page says so, and hands nobody the part that
// did load, which a save would write over the whole program.

import React from 'react';
import * as Blockly from 'blockly/core';
import { act, render, screen, waitFor } from '@testing-library/react';
import BlocklyWorkspace from '../BlocklyWorkspace';
import { DE } from '../blocks/messages_de';

class FakeResizeObserver {
  observe() {}

  disconnect() {}
}

beforeEach(() => {
  globalThis.ResizeObserver = FakeResizeObserver;
  vi.spyOn(console, 'error').mockImplementation(() => {});
});
afterEach(() => {
  vi.restoreAllMocks();
  delete globalThis.ResizeObserver;
});

const program = (type) => ({
  blocks: {
    languageVersion: 0,
    blocks: [{ type: 'edubotics_home', id: 'a', next: { block: { type, id: 'b', next: { block: { type: 'edubotics_lift', id: 'c' } } } } }],
  },
});
const settled = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 200); }); });

test('it says so in one sentence, takes the canvas away and reports no document', async () => {
  const ready = vi.fn();
  const changed = vi.fn();
  const { container } = render(
    <BlocklyWorkspace initialJson={program('edubotics_from_2030')} onChange={changed} onWorkspaceReady={ready} />,
  );
  expect((await screen.findByRole('alert')).textContent).toBe(DE.PROGRAM_NOT_LOADABLE);
  await settled();
  expect(ready.mock.calls.at(-1)).toEqual([null]);
  expect(changed).not.toHaveBeenCalled();
  expect(container.innerHTML).not.toContain('injectionDiv');
});

test('the next program opens as always', async () => {
  let ws = null;
  const ready = (w) => { ws = w; };
  const { rerender } = render(<BlocklyWorkspace initialJson={program('edubotics_from_2030')} onWorkspaceReady={ready} />);
  await screen.findByRole('alert');
  rerender(<BlocklyWorkspace initialJson={program('edubotics_open_gripper')} onWorkspaceReady={ready} />);
  await waitFor(() => expect(ws).not.toBeNull());
  await settled();
  expect(screen.queryByRole('alert')).toBeNull();
  expect(ws.getAllBlocks(false)).toHaveLength(3);
  // Blockly leaves its undo switched off, for the whole page, when a load throws.
  act(() => { Blockly.serialization.blocks.append({ type: 'edubotics_home', x: 300, y: 300 }, ws, { recordUndo: true }); });
  await settled();
  expect(ws.getAllBlocks(false)).toHaveLength(4);
  await act(async () => { ws.undo(false); });
  expect(ws.getAllBlocks(false)).toHaveLength(3);
});
