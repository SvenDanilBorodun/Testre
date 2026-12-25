// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// One lesson after the other: each has a whole robot of its own, and its arm waits a second for a heartbeat.
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { defineConfig } from '@playwright/test';

const folder = process.env.EDUBOTICS_E2E_FOLDER || join(tmpdir(), 'edubotics-e2e');

export default defineConfig({
  testDir: '.',
  outputDir: join(folder, 'shown'),
  workers: 1,
  retries: 0,                        // a lesson that passes at the second try is a finding
  forbidOnly: !!process.env.CI,
  timeout: 15 * 60_000,              // the longest took 4 minutes on a workstation; every wait in it has its own bound
  expect: { timeout: 30_000 },
  reporter: [['list'], ['json', { outputFile: join(folder, 'lessons.json') }]],
});
