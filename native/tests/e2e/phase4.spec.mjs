// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The Phase 4 end-to-end run (spec C, C4-12, acceptance 8 and 9): whole lessons through the real student build, the real station, robot tier,
// arm link and capture process, with a simulated V1 at the end of its cable and a simulated kit before its camera. What a step reaches is
// asked of the servos, the camera and the disk (lesson_rig.py), never of the page alone.
//
//   npx playwright test native/tests/e2e/phase4.spec.mjs        (first: npm ci here and in physical_ai_manager, make_dev_venv.sh)
import { drawnArm, expect, follows, near, shows, test } from './lesson.mjs';

const HOME = [0, 0.64, 0.64, 0, 0];

async function signsIn({ page }) {
  await page.getByLabel('Benutzername').fill('anna');
  await page.getByLabel('Passwort').fill('richtig-1');
  await page.getByRole('button', { name: 'Anmelden' }).click();
  await expect(page.getByTitle('anna@edubotics.local').first()).toBeVisible();
}

const goesTo = (page, tab) => page.locator('aside').getByRole('button', { name: tab, exact: true }).click();

/** The camera gets its place, the tower its switch, and the environment runs. */
async function startsTheEnvironment({ pc, page }) {
  await goesTo(page, 'System');
  await page.getByRole('button', { name: 'Kameras suchen' }).click();
  await page.getByRole('combobox', { name: /^Rolle für/ }).selectOption({ label: 'Szene' });
  await page.getByRole('button', { name: 'Zuordnung speichern' }).click();
  await expect(page.getByText('Kamera-Zuordnung gespeichert.')).toBeVisible();
  const tower = page.getByRole('checkbox', { name: /Turm-Kamera/ });
  await tower.click();
  await expect(tower).toBeChecked();
  expect((await pc.ask('arm')).powered, 'nothing has switched the arm on yet').toBe(false);
  await page.getByRole('button', { name: 'Umgebung starten' }).click();
  await expect(page.getByText('Die Roboter-Umgebung läuft.')).toBeVisible({ timeout: 120_000 });
  await expect.poll(async () => pc.ask('arm')).toMatchObject({ powered: true, held: true });
}

async function activates({ pc, page }) {
  await goesTo(page, 'Start');
  await page.getByRole('button', { name: 'Roboter aktivieren' }).click();
  await follows(pc, page);
  await expect(page.getByRole('img', { name: 'aktiv', exact: true })).toBeVisible();
  const { joints } = await pc.ask('arm');
  expect(near(joints, HOME, 0.02), `„aktiv“, and the arm stands at ${joints}`).toBe(true);
}

test('a first lesson with a new kit', async ({ lesson }) => {
  const { pc, page } = lesson;
  await test.step('signs in', () => signsIn(lesson));
  await test.step('starts the environment', () => startsTheEnvironment(lesson));
  await test.step('the drawn arm stands as the arm does', async () => {
    await goesTo(page, 'Start');
    await expect(page.getByText('Gelenke live')).toBeVisible();
    await expect.poll(async () => near((await drawnArm(page)) || [9, 9, 9, 9, 9], (await pc.ask('arm')).joints, 0.01)).toBe(true);
  });
  await test.step('activates the arm, and the drawn one goes with it', () => activates(lesson));
  await test.step('the camera shows new pictures', async () => {
    await page.getByRole('button', { name: 'Kamera', exact: true }).click();
    await shows(pc, page.getByRole('img', { name: 'Livebild der Kamera /scene/image_raw' }), 'the Startseite');
  });
  await test.step('„Stoppen“, and nothing runs', async () => {
    await goesTo(page, 'System');
    await page.getByRole('button', { name: 'Stoppen' }).click();
    await expect(page.getByRole('button', { name: 'Umgebung starten' })).toBeEnabled({ timeout: 120_000 });
  });
});
