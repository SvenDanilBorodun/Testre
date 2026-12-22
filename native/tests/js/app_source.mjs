// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The app's own modules for the Node harnesses of spec C, C4-06 (acceptance 6, 6b and the roslib check) and C4-07:
// nothing here re-types what the app does. `importApp` loads an ES module of physical_ai_manager/src as it is
// written, from a data: URL (an ES module on every Node, whatever the package's "type"); each module it imports must
// be named in `imports` with the URL that stands for it (utils/mjpegStream.js imports nothing), `appUrl` making one of
// another module of the app. `appRequire` loads a package from the app's own node_modules.

import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
export const MGR = path.join(REPO, 'physical_ai_tools', 'physical_ai_manager');

export const moduleUrl = (source) => `data:text/javascript;base64,${Buffer.from(source).toString('base64')}`;

export function appUrl(relative, imports = {}) {
  let source = readFileSync(path.join(MGR, relative), 'utf8');
  for (const [specifier, url] of Object.entries(imports)) {
    if (!source.includes(`from '${specifier}';`)) throw new Error(`${relative} does not import '${specifier}'`);
    source = source.replace(`from '${specifier}';`, `from '${url}';`);
  }
  return moduleUrl(source);
}

export const importApp = (relative, imports) => import(appUrl(relative, imports));

export const appRequire = createRequire(path.join(MGR, 'package.json'));
