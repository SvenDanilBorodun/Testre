// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The app's own modules for the Node harnesses of spec C, C4-06 (acceptance 6, 6b and the roslib check): nothing
// here re-types what the app does. `importApp` loads an ES module of physical_ai_manager/src as it is written, from
// a data: URL (an ES module on every Node, whatever the package's "type"); it must import nothing itself
// (utils/mjpegStream.js imports nothing). `appRequire` loads a package from the app's own node_modules.

import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
export const MGR = path.join(REPO, 'physical_ai_tools', 'physical_ai_manager');

export async function importApp(relative) {
  const source = readFileSync(path.join(MGR, relative), 'utf8');
  return import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
}

export const appRequire = createRequire(path.join(MGR, 'package.json'));
