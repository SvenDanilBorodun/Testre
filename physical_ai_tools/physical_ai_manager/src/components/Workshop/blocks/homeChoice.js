/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// One block, two commands: the block of the Grundstellung has the choice „Arm
// aus dem Bild fahren". For a student it is a block of its own (the toolbox
// offers it ready-made, with its own name and help), but not a block TYPE of
// its own: `workspaces.load` stops at the first type a page does not know, so a
// page older than the command would show the program only up to it, and a save
// there would cut it. That page ignores the unknown field instead, opens the
// whole program, and its robot drives to the Grundstellung.
//
// The server reads the same field (handlers/__init__.py::statement_command).

import { DE } from './messages_de';
import { apiTooltip } from './apiDocs';

export const HOME_CHOICE_FIELD = 'WOHIN';
export const CLEAR_VIEW_CHOICE = 'CLEAR_VIEW';
const HOME_CHOICE = 'HOME';

export const HOME_CHOICES = [
  [DE.HOME, HOME_CHOICE],
  [DE.CLEAR_VIEW, CLEAR_VIEW_CHOICE],
];

/**
 * The robot_api row (its `block_type`) of what a block does: `type` is the
 * block's, `choice` its HOME_CHOICE_FIELD.
 */
export function blockCommand(type, choice) {
  return type === 'edubotics_home' && choice === CLEAR_VIEW_CHOICE ? 'edubotics_clear_view' : type;
}

/**
 * The block's extension. The ordinary choice is not written into a program, so
 * one saved before the choice existed opens and saves exactly as it was.
 */
export function homeChoiceExtension() {
  const field = this.getField(HOME_CHOICE_FIELD);
  field.isSerializable = () => field.getValue() !== HOME_CHOICE;
  this.setTooltip(() => apiTooltip(blockCommand(this.type, field.getValue())));
}
