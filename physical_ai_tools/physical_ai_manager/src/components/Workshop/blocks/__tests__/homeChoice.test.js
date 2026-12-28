/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// „Arm aus dem Bild fahren" is a choice of the Grundstellung's block, so that a
// page older than the command still opens the whole program.

import * as Blockly from 'blockly/core';
import { afterEach, beforeAll, describe, expect, it } from 'vitest';
import { generatePython } from '../../pythonCodeGen';
import { apiTooltip } from '../apiDocs';
import { CLEAR_VIEW_CHOICE, HOME_CHOICE_FIELD } from '../homeChoice';
import { DE } from '../messages_de';
import { buildToolbox } from '../toolbox';
import { registerEverything, tooltipOf } from './_apiBlocks';

const save = (ws) => JSON.parse(JSON.stringify(Blockly.serialization.workspaces.save(ws)));
const chain = (...states) => states.reduceRight((next, s) => ({ ...s, ...(next ? { next: { block: next } } : {}) }), null);
const program = (...states) => ({ blocks: { languageVersion: 0, blocks: [{ x: 10, y: 20, ...chain(...states) }] } });
const HOME = { type: 'edubotics_home', id: 'h' };
const CLEAR = { type: 'edubotics_home', id: 'c', fields: { WOHIN: 'CLEAR_VIEW' } };
const GRASP = { type: 'edubotics_grasp_object', id: 'g', fields: { OBJECT_TYPE: 'wuerfel' } };
const settled = () => new Promise((resolve) => { setTimeout(resolve, 20); });

let ws;
beforeAll(() => { registerEverything(); });
afterEach(() => { if (ws) ws.dispose(); });

function open(state) {
  ws = new Blockly.Workspace();
  Blockly.serialization.workspaces.load(JSON.parse(JSON.stringify(state)), ws);
  return ws;
}

describe('the block of the Grundstellung and its other choice', () => {
  it('writes the two names a program carries', () => {
    expect([HOME_CHOICE_FIELD, CLEAR_VIEW_CHOICE]).toEqual(['WOHIN', 'CLEAR_VIEW']);
  });

  it('opens a program saved before the choice existed and saves it as it was, with no edit reported', async () => {
    const saved = program(HOME, GRASP, { ...HOME, id: 'h2' });
    const edits = [];
    ws = new Blockly.Workspace();
    ws.addChangeListener((e) => { if (e.type === Blockly.Events.BLOCK_CHANGE) edits.push(e.type); });
    Blockly.serialization.workspaces.load(JSON.parse(JSON.stringify(saved)), ws);
    await settled();
    expect(save(ws)).toEqual(saved);
    expect(edits).toEqual([]);
    expect(ws.getBlockById('h').toString()).toBe(DE.HOME);
  });

  it('keeps the other choice, and forgets it when the student goes back', () => {
    open(program(CLEAR, GRASP));
    expect(save(ws)).toEqual(program(CLEAR, GRASP));
    const block = ws.getBlockById('c');
    expect(block.toString()).toBe(DE.CLEAR_VIEW);
    expect(Blockly.serialization.blocks.save(block, { addNextBlocks: false }).fields).toEqual({ WOHIN: 'CLEAR_VIEW' });
    block.setFieldValue('HOME', HOME_CHOICE_FIELD);
    expect(save(ws)).toEqual(program({ type: 'edubotics_home', id: 'c' }, GRASP));
  });

  it('has the name and the help of what it does', () => {
    open(program(HOME, CLEAR));
    expect(tooltipOf(ws.getBlockById('h'))).toBe(apiTooltip('edubotics_home'));
    expect(tooltipOf(ws.getBlockById('c'))).toBe(apiTooltip('edubotics_clear_view'));
    expect(apiTooltip('edubotics_clear_view')).toMatch(/aus dem Bild der Turm-Kamera/);
  });

  it('lies in the toolbox twice, each ready-made', () => {
    const items = buildToolbox().contents.flatMap((c) => c.contents || []).filter((b) => b.type === 'edubotics_home');
    const names = items.map((item) => {
      ws = new Blockly.Workspace();
      const name = Blockly.serialization.blocks.append(JSON.parse(JSON.stringify(item)), ws).toString();
      return name;
    });
    expect(names).toEqual(['Heimposition', 'Arm aus dem Bild fahren']);
  });

  it('is shown as the right call of the text API', async () => {
    open(program(HOME, CLEAR, GRASP));
    expect(await generatePython(ws)).toMatch(/robot\.home\(\)\nrobot\.clear_view\(\)\nrobot\.grasp\(.wuerfel.\)/);
  });
});
