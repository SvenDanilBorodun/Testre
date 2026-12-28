/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

import * as Blockly from 'blockly/core';
import { DE, formatDe } from './blocks/messages_de';
import { SAVE_PAYLOAD_SERIALIZER_KEYS } from '../../utils/blocklyPayload';

/** Runs a load that may throw. Blockly's own leaves the undo recording switched off and its event group open then, for
 * every canvas of the page: no edit could be undone any more, or all of them at once. */
function guarded(load) {
  const group = Blockly.Events.getGroup();
  const recordsUndo = Blockly.Events.getRecordUndo();
  try {
    load();
  } finally {
    Blockly.Events.setGroup(group);
    Blockly.Events.setRecordUndo(recordsUndo);
  }
}

/** Puts a saved program on the canvas. Throws at the first block it cannot build, with the part before it on the canvas. */
export function loadProgram(json, workspace) {
  guarded(() => Blockly.serialization.workspaces.load(json, workspace));
}

const serializer = (key) => Blockly.registry.getObject(Blockly.registry.Type.SERIALIZER, key);

/** Loads the document on a workspace nobody sees, in Blockly's own order, and throws what the canvas would. Not through
 * `workspaces.load`: that one also clears the plugins' part, and the backpack needs a drawn canvas. */
function tryProgram(json) {
  const unseen = new Blockly.Workspace();
  Blockly.Events.disable();
  try {
    guarded(() => SAVE_PAYLOAD_SERIALIZER_KEYS.filter((key) => json[key])
      .sort((a, b) => serializer(b).priority - serializer(a).priority)
      .forEach((key) => serializer(key).load(json[key], unseen)));
  } finally {
    unseen.dispose();
    Blockly.Events.enable();
  }
}

/** The first block type in these saved blocks that this page does not know, or null. */
function unknownType(blocks) {
  for (const block of blocks) {
    if (block && typeof block === 'object') {
      if (typeof block.type === 'string' && !Blockly.Blocks[block.type]) return block.type;
      const inside = [...Object.values(block.inputs || {}), block.next].flatMap((link) => [link?.block, link?.shadow]);
      const found = unknownType(inside);
      if (found) return found;
    }
  }
  return null;
}

/**
 * What a file chosen with „Importieren" holds: `{ json }`, a program this page can show, or `{ error }`, the German
 * sentence that says what is wrong with the file. Judged before the open program is touched: a load empties the canvas
 * first.
 */
export function readProgramFile(text, fileName) {
  let json;
  try {
    json = JSON.parse(text);
  } catch (_) {
    json = null;
  }
  const blocks = json?.blocks?.blocks;
  if (!Array.isArray(blocks) || blocks.length === 0) return { error: formatDe(DE.IMPORT_NO_BLOCKS, fileName) };
  // Not part of the trial, and no list only when somebody broke it by hand: the canvas would throw at it.
  if (!Array.isArray(json.backpack)) delete json.backpack;
  try {
    tryProgram(json);
  } catch (e) {
    const type = unknownType(blocks);
    if (type) return { error: formatDe(DE.IMPORT_UNKNOWN_BLOCK, fileName, type) };
    console.error('readProgramFile: the file does not load', e);
    return { error: formatDe(DE.IMPORT_DAMAGED, fileName) };
  }
  return { json };
}
