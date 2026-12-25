// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The Phase 4 end-to-end run (spec C, C4-12, acceptance 8 and 9): whole lessons through the real student build, the real station, robot tier,
// arm link and capture process, with a simulated V1 at the end of its cable and a simulated kit before its camera. What a step reaches is
// asked of the servos, the camera and the disk (lesson_rig.py), never of the page alone.
//
//   npx playwright test native/tests/e2e/phase4.spec.mjs        (first: npm ci here and in physical_ai_manager, make_dev_venv.sh)
import { drawnArm, expect, follows, near, shows, test, TOKEN } from './lesson.mjs';

const HOME = [0, 0.64, 0.64, 0, 0];
const TO_THE_FRONT = [0.1, 0.95, 1.05, -0.4, 0.1];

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
  await expect(page.getByText('1 Kamera(s) zugeordnet.')).toBeVisible();
  const tower = page.getByRole('checkbox', { name: /Turm-Kamera/ });
  await tower.click();
  await expect(page.getByText('Turm-Kamera ausgewählt.')).toBeVisible();           // it was tried first: twenty pictures of its own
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

const T_LINK_S = 1.0;                                                 // without a heartbeat for so long the board stops the arm
const RESTS_S = 5;                                                    // longer than the arm check rests at any pose (service.py, FIRST_DWELL_S)
const ENOUGH_POSES = 14;                                              // the product's own (arm_check.MIN_POSES); a slow PC's pictures miss some of the 20
const STOPS_S = 5;                                                     // a click's way through page, station and robot tier on a full PC
const ATTACHED_DE = 'Am Greifer steckt noch das Kalibrier-Ziel. Bitte abnehmen.';
const editor = (page) => page.locator('.blocklySvg').first();
const calibration = (page) => page.getByRole('region', { name: 'Kalibrierung' });

/** The student takes the target off, and the camera sees it: its pictures are on their way for a moment, so „Erneut prüfen“ is pressed again, as
 *  anybody would. Then the panel asks for the student's word as well. */
async function takesTheTargetOff({ pc, page }) {
  const panel = calibration(page);
  const says = panel.getByRole('button', { name: 'Kalibrier-Ziel ist abgenommen' });
  await pc.ask('clip', { on: false });
  await expect(async () => {
    await panel.getByRole('button', { name: 'Erneut prüfen' }).click({ timeout: 5_000 });
    await expect(says).toBeVisible({ timeout: 5_000 });
  }).toPass({ timeout: 60_000 });
  await says.click();
}

/** The panel sees an arm without the target first, then the student puts it on and starts: the arm goes through twenty poses by itself. */
async function startsTheArmCheck({ pc, page }) {
  await pc.ask('clip', { on: false });
  await goesTo(page, 'Roboter Studio');
  const panel = calibration(page);
  await expect(panel.getByText('Dieser Roboter ist noch nicht eingemessen.')).toBeVisible();
  await pc.ask('clip', { on: true });
  await panel.getByRole('button', { name: 'Arm-Check starten' }).click();
  await expect(panel.getByText('Arm-Check läuft: Pose 1 von 20.')).toBeVisible();
}

/** From „noch nicht eingemessen“ to a calibration, as a class does it with a new kit. */
async function calibrates({ pc, page }) {
  await startsTheArmCheck({ pc, page });
  const panel = calibration(page);
  const removed = panel.getByRole('button', { name: 'Kalibrier-Ziel ist abgenommen' });
  await expect(removed).toBeVisible({ timeout: 400_000 });             // 20 poses and a rest at each: 150 s on a workstation
  const found = await pc.ask('calibration');
  test.info().annotations.push({ type: 'the calibration found', description: JSON.stringify(found) });
  expect(found.poses).toBeGreaterThanOrEqual(ENOUGH_POSES);
  expect(found.lens_off_mm, JSON.stringify(found)).toBeLessThan(3);
  expect(found.focal_off_percent, JSON.stringify(found)).toBeLessThan(1);
  await removed.click();                                               // and has forgotten it
  await expect(panel.getByText(ATTACHED_DE).first()).toBeVisible();
  await expect(editor(page)).toHaveCount(0);
  await takesTheTargetOff({ pc, page });
  await expect(editor(page)).toBeVisible();
}

/** A block out of the box, on the workspace, under what is there already. */
async function drags(page, category, block, x, y) {
  await page.getByRole('treeitem', { name: category }).click();
  const from = page.locator('.blocklyFlyout .blocklyDraggable', { hasText: block }).first();
  await expect(from).toBeVisible();
  await from.hover({ position: { x: 12, y: 12 } });
  await page.mouse.down();
  await page.mouse.move(x, y, { steps: 12 });
  await page.mouse.up();
}

async function runsAProgram({ pc, page }) {
  const box = await page.locator('.blocklySvg').first().boundingBox();
  const [x, y] = [box.x + box.width * 0.5, box.y + 80];
  await drags(page, 'Arm', 'Greifer schließen', x, y);
  await drags(page, 'Arm', 'Greifer öffnen', x, y + 40);
  await drags(page, 'Arm', 'Heimposition', x, y + 80);
  expect((await pc.ask('claw', { within_s: 1 })).narrowest, 'the Grundstellung has it open').toBeGreaterThan(0.85);
  await page.getByRole('button', { name: 'Start', exact: true }).last().click();
  await expect.poll(async () => (await pc.ask('claw', { within_s: 5 })).narrowest, 'the first block').toBeLessThan(0.05);
  await expect(page.getByText('Workflow abgeschlossen.')).toBeVisible();
  await expect(page.getByText('Bereit', { exact: true })).toBeVisible();
  expect((await pc.ask('arm')).claw, 'the second one').toBeGreaterThan(0.85);
}

/** The X of the app's window; without one the page hears what that window's X tells it. */
async function pressesTheX({ pc, page, window }) {
  if (window) await pc.ask('x');
  else expect(await page.evaluate(await pc.ask('close_requested')), 'the page takes the X').toBe(true);
}

/** „Stoppen“ from the Grundstellung, from where the arm falls forward: nothing has to be asked. Before the robot has said so on this tab, the
 *  page asks, and says that nobody knows. Then the arm stands under power and nobody holds it, which the page says as long as it is so. */
async function stops({ pc, page }) {
  await goesTo(page, 'System');
  const [stop, asks] = [page.getByRole('button', { name: 'Stoppen' }), page.getByRole('alertdialog')];
  await expect(async () => {
    await stop.click();
    await expect(asks.or(page.getByRole('button', { name: 'Wird gestoppt …' })).or(page.getByText('Roboter-Umgebung gestoppt.')).first()).toBeVisible();
    if (await asks.count() === 0) return;
    await expect(asks).toContainText(/Wohin, weiß EduBotics gerade nicht\.|nach vorne fallen\./);
    await asks.getByRole('button', { name: 'Abbrechen' }).click();
    throw new Error('it asked: the robot has not said yet where the arm would fall');
  }).toPass({ timeout: 60_000 });
  await expect(page.getByRole('button', { name: 'Umgebung starten' })).toBeEnabled({ timeout: 120_000 });
  await expect.poll(async () => (await pc.ask('arm')).held).toBe(false);
  await expect(page.getByText('Die Roboter-Umgebung hält den Arm nicht mehr. Steht er noch unter Strom')).toBeVisible();
  expect((await pc.ask('arm')).powered, '„Stoppen“ leaves the motors as they are; if not, what the page says of it is not true').toBe(true);
}

/** On a workstation others use as well (`EDUBOTICS_E2E_LIGHTLY`) one ordinary program, for a moment: the lesson is tried, and nothing proven. */
const HARD = process.env.EDUBOTICS_E2E_LIGHTLY ? { seconds: 8, programs: 1 } : { seconds: 30 };

/** An arm that moves by itself for two and a half minutes: the arm check. */
async function theArmMoves(lesson) {
  await test.step('signs in', () => signsIn(lesson));
  await test.step('starts the environment', () => startsTheEnvironment(lesson));
  await test.step('activates the arm', () => activates(lesson));
  await test.step('the arm check begins', () => startsTheArmCheck(lesson));
}

/** What the student's clicks (`does`) do to a moving arm: seconds from the last one, by the browser's own clock, and from the moment the test began
 *  to click, to an arm that stands still. */
async function clicksAndTheArmStands({ pc, page }, what, does) {
  await page.evaluate(() => {
    window.addEventListener('pointerdown', (event) => { window.lesson.clicked = (performance.timeOrigin + event.timeStamp) / 1000; }, { capture: true });
  });
  await expect.poll(async () => pc.ask('moves')).toBe(true);
  const began = Date.now() / 1000;
  await does();
  const clicked = await page.evaluate(() => window.lesson.clicked);
  const [stood, all] = [await pc.ask('stood', { since: clicked }), await pc.ask('stood', { since: began })];
  test.info().annotations.push({ type: `${what}: from the click to an arm that stands`, description: `${stood} s (${all} s from the test's first word)` });
  return stood;
}

test.describe('a PC that has more to do than it can', () => {
  /** Nobody clicks, and the page may be as slow as it is. What the board heard, and whether the arm stopped, is asked of the board. */
  test('lets the arm go on', async ({ lesson }) => {
    const { pc, page } = lesson;
    await theArmMoves(lesson);
    await test.step('calm, and three times full', async () => {
      const told = await pc.ask('goes_on', { phases: [false, true, true, true], ...HARD });
      for (const each of told) {
        test.info().annotations.push({ type: `longest without a heartbeat, ${each.full ? 'full' : 'calm'}`,
          description: `${each.longest_s} s (a bare program ${each.bare_s} s, the robot blind ${each.blind_s} s, as the load began ${each.beginning_s} s)` });
      }
      console.log(told.map(({ worked, ...each }) => [JSON.stringify(each), ...worked].join('\n  ')).join('\n'));
      expect.soft(told.filter((each) => each.longest_s > T_LINK_S || each.stopped_for.length), 'the board is without a heartbeat for too long').toEqual([]);
      expect.soft(told.map((each) => each.moved_s > 0), 'it moved in each').toEqual(told.map(() => true));
    });
    await test.step('and the arm check has come through', async () => {
      const [through, over] = [calibration(page).getByRole('button', { name: 'Kalibrier-Ziel ist abgenommen' }), calibration(page).getByText('Arm-Check abgebrochen.')];
      await expect(through.or(over).first()).toBeVisible({ timeout: 400_000 });
      test.info().annotations.push({ type: 'the arm check', description: await through.isVisible() ? 'came through' : 'was ended by the slow PC' });
      await expect(through, 'a slow PC ended the lesson').toBeVisible();
      expect((await pc.ask('calibration')).poses).toBeGreaterThanOrEqual(ENOUGH_POSES);
    });
  });

  test('is stopped by a click', async ({ lesson }) => {
    const { pc, page } = lesson;
    const [full, calm] = [{ full: true, programs: HARD.programs }, { full: false }];
    await theArmMoves(lesson);
    await test.step('„Stopp“ of the arm check', async () => {
      await pc.ask('fills_the_pc', full);
      expect(await clicksAndTheArmStands(lesson, '„Stopp“', () => calibration(page).getByRole('button', { name: 'Stopp', exact: true }).click()))
        .toBeLessThan(STOPS_S);
      await pc.ask('fills_the_pc', calm);
    });
    await test.step('home again, and once more', async () => {
      await goesTo(page, 'Start');
      await page.getByRole('button', { name: /^(Roboter aktivieren|Grundstellung erneut anfahren)$/ }).click();
      await expect.poll(async () => near((await pc.ask('arm')).joints, HOME, 0.02)).toBe(true);
      await expect(page.getByRole('img', { name: 'aktiv', exact: true })).toBeVisible();
      await startsTheArmCheck(lesson);
      await goesTo(page, 'System');
    });
    await test.step('„Stoppen“ of the environment', async () => {
      await pc.ask('fills_the_pc', full);
      expect(await clicksAndTheArmStands(lesson, '„Stoppen“', async () => {
        await page.getByRole('button', { name: 'Stoppen' }).click();
        const asks = page.getByRole('alertdialog');                    // unless the arm would fall forward from where it is
        await expect(asks.or(page.getByRole('button', { name: 'Wird gestoppt …' })).first()).toBeVisible();
        if (await asks.count()) await asks.getByRole('button', { name: 'Trotzdem stoppen' }).click();
      })).toBeLessThan(STOPS_S);
      await pc.ask('fills_the_pc', calm);
      await expect(page.getByRole('button', { name: 'Umgebung starten' })).toBeEnabled({ timeout: 120_000 });
    });
  });
});

/** The robot tier alone stands still for 5 s, as on a PC that froze; page, station and arm link go on. What had the arm is over then: when the tier
 *  wakes nothing moves by itself, also where the arm had been resting and the board had nothing to stop. The page says why, and what to press. */
async function theTierStandsStill({ pc, page }, given) {
  const was = await pc.ask('freezes_the_tier', { seconds: 5, ...given });
  test.info().annotations.push({ type: 'the tier stood still', description: JSON.stringify(was) });
  expect(was.beats_meanwhile, 'nobody answers for it').toBe(0);
  expect(was.moved_until_s).toBeLessThan(T_LINK_S + 0.5);              // the board slows down on the path
  await expect(page.getByText(/Der Arm hat angehalten und hält seine Stellung\. Zum Weitermachen bitte auf der Startseite „Roboter aktivieren“ drücken\./).first()).toBeVisible();
  await page.waitForTimeout(RESTS_S * 1000);
  expect(await pc.ask('moves', { within_s: RESTS_S }), 'it goes on by itself').toBe(false);
  expect((await pc.ask('arm')).powered, 'it is held').toBe(true);
}

test('is over when the robot tier stood still between two poses', async ({ lesson }) => {
  const { pc, page } = lesson;
  await theArmMoves(lesson);
  await expect.poll(async () => pc.ask('moves')).toBe(true);
  await test.step('while the arm rests', () => theTierStandsStill(lesson, { resting: true }));
  await expect(calibration(page).getByText('Arm-Check abgebrochen. Es wurde nichts gespeichert.')).toBeVisible();
});

test('a first lesson with a new kit', async ({ lesson }) => {
  await test.step('signs in', () => signsIn(lesson));
  await test.step('starts the environment', () => startsTheEnvironment(lesson));
  await test.step('activates the arm', () => activates(lesson));
  await test.step('the arm check measures the kit', () => calibrates(lesson));
  await test.step('„Stoppen“, and nothing runs', () => stops(lesson));
});

test.describe('a kit that was measured', () => {
  test.use({ flags: [['--measured'], { option: true }] });

  test('is over when the robot tier stood still in a program', async ({ lesson }) => {
    const { pc, page } = lesson;
    await signsIn(lesson);
    await startsTheEnvironment(lesson);
    await activates(lesson);
    await goesTo(page, 'Roboter Studio');
    await expect(editor(page)).toBeVisible();
    const box = await page.locator('.blocklySvg').first().boundingBox();
    const [x, y] = [box.x + box.width * 0.5, box.y + 80];
    await drags(page, 'Arm', 'Greifer schließen', x, y);
    await drags(page, 'Arm', 'Greifer öffnen', x, y + 40);
    await page.getByRole('button', { name: 'Start', exact: true }).last().click();
    await test.step('in the first block', () => theTierStandsStill(lesson, { into_s: 0.1 }));
    expect((await pc.ask('arm')).claw, 'the second block never came').toBeLessThan(0.05);
    await expect(page.getByText('Bereit', { exact: true })).toBeVisible();
    await test.step('and what the page says to press helps', async () => {
      await goesTo(page, 'Start');
      await page.mouse.move(0, 0);                                     // a box over the button goes by itself, but not while the mouse is on it
      await expect(page.locator('.su-toast')).toHaveCount(0, { timeout: 30_000 });
      await page.getByRole('button', { name: /^(Roboter aktivieren|Grundstellung erneut anfahren)$/ }).click();
      await expect(page.getByRole('img', { name: 'aktiv', exact: true })).toBeVisible({ timeout: 60_000 });
      expect((await pc.ask('arm')).claw, 'the Grundstellung has it open').toBeGreaterThan(0.85);
    });
  });

  test('a lesson', async ({ lesson }) => {
    const { pc, page } = lesson;
    await test.step('signs in', () => signsIn(lesson));
    await test.step('starts the environment', () => startsTheEnvironment(lesson));
    await test.step('the drawn arm stands as the arm does', async () => {
      await goesTo(page, 'Start');
      await expect(page.getByText('Gelenke live')).toBeVisible();
      await expect.poll(async () => near((await drawnArm(page)) || [9, 9, 9, 9, 9], (await pc.ask('arm')).joints, 0.01)).toBe(true);
    });
    await test.step('activates the arm, and the drawn one goes with it', () => activates(lesson));
    await test.step('the camera shows new pictures on the Startseite', async () => {
      await page.getByRole('button', { name: 'Kamera', exact: true }).click();
      await shows(pc, page.getByRole('img', { name: 'Livebild der Kamera /scene/image_raw' }), 'the Startseite');
    });
    await test.step('the mat is checked at the door of Roboter Studio, and that is all', async () => {
      await goesTo(page, 'Roboter Studio');
      await expect(editor(page)).toBeVisible();
    });
    await test.step('the camera shows new pictures there', () => shows(pc, page.getByRole('img', { name: '/scene/image_raw/compressed' }), 'Roboter Studio'));
    await test.step('the panel says what the camera sees now', async () => {
      await page.getByRole('button', { name: 'Kalibrierung', exact: true }).click();
      await expect(calibration(page).getByText('Kalibrierung in Ordnung.')).toBeVisible();
      await pc.ask('clip', { on: true });
      await calibration(page).getByRole('button', { name: 'Erneut prüfen' }).click();
      await expect(calibration(page).getByText(ATTACHED_DE).first()).toBeVisible();
      await takesTheTargetOff(lesson);
      await expect(calibration(page).getByText('Kalibrierung in Ordnung.')).toBeVisible();
      await calibration(page).getByRole('button', { name: 'Weiter zum Editor' }).click();
      await expect(editor(page)).toBeVisible();
    });
    await test.step('a program of three blocks runs and ends', () => runsAProgram(lesson));
    await test.step('„Stoppen“, and nothing runs', () => stops(lesson));
  });
});

test.describe('an arm that lies toward the tower', () => {
  test.use({ flags: [['--fallen-back'], { option: true }] });

  test('is brought to the front first, and nobody lets it fall', async ({ lesson }) => {
    const { pc, page } = lesson;
    const hint = page.getByText('Der Arm liegt so, dass er beim Aktivieren dem Kameraturm zu nahe käme.');
    const asks = page.getByRole('alertdialog', { name: 'Achtung: Der Arm kann weich werden' });
    await test.step('signs in', () => signsIn(lesson));
    await test.step('starts the environment', () => startsTheEnvironment(lesson));
    await test.step('the Startseite does not offer the way home', async () => {
      await goesTo(page, 'Start');
      await expect(hint).toBeVisible();
      await expect(page.locator('[data-tower-hint="forward"] img')).toHaveJSProperty('complete', true);
      await expect(page.getByRole('button', { name: 'Roboter aktivieren' })).toBeDisabled();
    });
    await test.step('„Stoppen“ asks, and so does the X of the window', async () => {
      await goesTo(page, 'System');
      await page.getByRole('button', { name: 'Stoppen' }).click();
      await expect(asks).toContainText('aus dieser Lage nach hinten zum Kameraturm fallen');
      await asks.getByRole('button', { name: 'Abbrechen' }).click();
      await pressesTheX(lesson);
      await expect(asks).toContainText('Aus dieser Lage würde er nach hinten zum Kameraturm fallen');
      await asks.getByRole('button', { name: 'Abbrechen' }).click();
      await expect(asks).toHaveCount(0);
      expect(await pc.ask('arm')).toMatchObject({ powered: true, held: true });
    });
    await test.step('the student frees it, lays it to the front, and sets it fast', async () => {
      await goesTo(page, 'Start');
      await page.getByRole('button', { name: 'Arm lockern' }).click();
      await expect(page.getByText('Halte den Arm mit einer Hand – gleich wird er weich.')).toBeVisible();
      expect((await pc.ask('arm')).powered, 'not before a hand is on it').toBe(true);
      await page.getByRole('button', { name: 'Ich halte ihn' }).click();
      await expect(page.getByText('Der Arm ist jetzt weich.')).toBeVisible();
      await expect(hint).toHaveCount(0);
      await expect(page.getByText(/ist bestromt|bleibt es, bis du/)).toHaveCount(0);
      expect((await pc.ask('arm')).powered).toBe(false);
      await pc.ask('hand', { joints: TO_THE_FRONT });
      await page.getByRole('button', { name: 'Arm festsetzen' }).click();
      await expect(page.getByText('Der Arm ist jetzt weich.')).toHaveCount(0);
      await expect(hint).toHaveCount(0);
      const arm = await pc.ask('arm');
      expect(arm.powered && near(arm.joints, TO_THE_FRONT, 0.05), JSON.stringify(arm)).toBe(true);
    });
    await test.step('now it goes home', () => activates(lesson));
    await test.step('„Stoppen“, and nothing runs', () => stops(lesson));
  });
});

/** A take of `seconds`, `takes` of them; the page is where somebody presses „Aufnahme starten“. The arm is led (lesson_leader.py). */
async function getsReadyToRecord({ pc, page }, { seconds, takes }) {
  await goesTo(page, 'Start');
  await page.getByLabel('Hugging-Face-Token').fill(TOKEN);
  await page.getByRole('button', { name: 'Token speichern' }).click();
  await expect(page.getByText('auf dem Roboter aktiv')).toBeVisible();
  await activates({ pc, page });
  await pc.ask('lead', { on: true });
  await goesTo(page, 'Aufnahme');
  await page.getByLabel('Aufgabenname').fill('Würfel');
  await page.getByLabel('Aufgabenanweisung').fill('Lege den Würfel in die Schale.');
  for (const [name, wanted] of [['Aufwärmen', '1s'], ['Episode', `${seconds}s`], ['Zurücksetzen', '1s'], ['Episoden', `${takes}`]]) {
    const shown = page.getByRole('status', { name, exact: true });
    await expect(async () => {
      const [is, wants] = [parseInt(await shown.innerText(), 10), parseInt(wanted, 10)];
      if (is !== wants) await page.getByRole('button', { name: `${name} ${is > wants ? 'verringern' : 'erhöhen'}`, exact: true }).click();
      expect(await shown.innerText()).toBe(wanted);
    }).toPass({ intervals: [50], timeout: 30_000 });
  }
  await shows(pc, scene(page), 'the Aufnahme before a take');
}
const scene = (page) => page.getByRole('img', { name: '/scene/image_raw', exact: true });
const DATASET = 'lena-schmidt/v1_studio_Wuerfel';

/** What a take of the led arm has to hold: its length, every picture after the one before, and an arm that went where it was led. */
function isWhole(take, seconds) {
  expect(Math.abs(take.frames - 30 * seconds), JSON.stringify(take)).toBeLessThanOrEqual(1);
  expect(take.task).toBe('Lege den Würfel in die Schale.');
  take.numbers.forEach((number, at) => expect(number, JSON.stringify(take.numbers)).toBeGreaterThan(at ? take.numbers[at - 1] : 0));
  for (const turned of [take.state, take.action]) expect(turned[1] - turned[0], JSON.stringify(take)).toBeGreaterThan(0.2);
}

test.describe('an arm that somebody leads', () => {
  test.use({ flags: [['--leader'], { option: true }] });

  test('is recorded, and the takes are in „Daten“', async ({ lesson }) => {
    const { pc, page, cloud } = lesson;
    await test.step('signs in', () => signsIn(lesson));
    await test.step('starts the environment', () => startsTheEnvironment(lesson));
    await test.step('gets ready', () => getsReadyToRecord(lesson, { seconds: 8, takes: 2 }));
    await test.step('two takes', async () => {
      await page.getByRole('button', { name: /^Aufnahme starten/ }).click();
      await expect(page.getByText(/^REC\b/)).toBeVisible();
      await shows(pc, scene(page), 'the Aufnahme during a take');
      await expect(page.getByRole('heading', { name: 'Dein Datensatz ist bereit' })).toBeVisible({ timeout: 120_000 });
      await pc.ask('lead', { on: false });
    });
    await test.step('they are what the camera and the arm did', async () => {
      const { [DATASET]: takes, ...others } = await pc.ask('takes');
      expect(others).toEqual({});
      expect(takes).toHaveLength(2);
      takes.forEach((take) => isWhole(take, 8));
    });
    await test.step('and they are in „Daten“', async () => {
      await goesTo(page, 'Daten');
      const card = page.getByRole('article').filter({ hasText: DATASET });
      await expect(card.getByRole('definition').first()).toHaveText('2');
      expect(cloud.datasets.map((each) => each.hf_repo_id || each.repo_id)).toEqual([DATASET]);
    });
    await test.step('„Stoppen“, and nothing runs', () => stops(lesson));
  });

  for (const [ends, how] of Object.entries({
    'the window is closed': async ({ pc, page, window }) => {
      await pressesTheX({ pc, page, window });
      const asks = page.getByRole('alertdialog');
      await expect(asks).toContainText('eine laufende Aufnahme wird vorher noch gespeichert');
      await asks.getByRole('button', { name: 'Trotzdem schließen' }).click();
      await expect(page.getByRole('heading', { name: 'EduBotics wird beendet' })).toBeVisible();
      return pc.ask('ends', { how: 'closes' });
    },
    'Windows logs off': async ({ pc }) => {
      const ended = await pc.ask('ends', { how: 'logs_off' });
      expect(ended.seconds, 'what Windows waits for').toBeLessThan(6);
      // The arm link is told nothing at a logoff: it ends with the station's job, which only Windows has.
      return { ...ended, left: ended.left.filter((each) => process.platform === 'win32' || !each.includes('edubotics_armlink')) };
    },
    'the window is killed': ({ pc }) => pc.ask('ends', { how: 'dies' }),
  })) {
    test(`keeps its take when ${ends} in the middle of the next`, async ({ lesson }) => {
      const { pc, page } = lesson;
      await test.step('signs in', () => signsIn(lesson));
      await test.step('starts the environment', () => startsTheEnvironment(lesson));
      await test.step('gets ready', () => getsReadyToRecord(lesson, { seconds: 8, takes: 3 }));
      await test.step('a take, and the next one has begun', async () => {
        await page.getByRole('button', { name: /^Aufnahme starten/ }).click();
        await expect(page.getByText('Episode 1 gespeichert')).toBeVisible({ timeout: 60_000 });
        await expect(page.getByText(/^REC\b/)).toBeVisible();
        await page.waitForTimeout(2_000);
      });
      await test.step(ends, async () => {
        const began = Date.now();
        const ended = await how(lesson);
        lesson.closed = true;
        test.info().annotations.push({ type: 'seconds to the end', description: `${((Date.now() - began) / 1000).toFixed(1)}, the station alone ${ended.seconds.toFixed(1)}` });
        expect(ended).toMatchObject({ code: 0, left: [] });
      });
      await test.step('the take is there', async () => {
        const { [DATASET]: takes } = await pc.ask('takes');
        expect(takes).toHaveLength(1);
        isWhole(takes[0], 8);
      });
    });
  }
});
