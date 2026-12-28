// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The Phase 4 end-to-end run (spec C, C4-12, acceptance 8 and 9): whole lessons through the real student build, the real station, robot tier,
// arm link and capture process, with a simulated V1 at the end of its cable and a simulated kit before its camera. What a step reaches is
// asked of the servos, the camera and the disk (lesson_rig.py), never of the page alone.
//
//   npx playwright test native/tests/e2e/phase4.spec.mjs        (first: npm ci here and in physical_ai_manager, make_dev_venv.sh)
import { T_LINK_S, areFresh, drawnArm, expect, follows, near, showed, shows, tells, test, TOKEN } from './lesson.mjs';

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
  await expect(page.getByText('Gelenke live')).toBeVisible();          // until it knows how the arm stands the page draws it at 0, 0, 0, 0, 0, and says so
  await expect.poll(async () => near((await drawnArm(page)) || [9, 9, 9, 9, 9], (await pc.ask('arm')).joints, 0.01), 'the drawn arm stands as the arm does').toBe(true);
  await page.getByRole('button', { name: 'Roboter aktivieren' }).click();
  await follows(pc, page);
  await expect(page.getByRole('img', { name: 'aktiv', exact: true })).toBeVisible();
  const { joints } = await pc.ask('arm');
  expect(near(joints, HOME, 0.02), `„aktiv“, and the arm stands at ${joints}`).toBe(true);
}

const RESTS_S = 5;                                                    // longer than the arm check rests at any pose (service.py, FIRST_DWELL_S)
const ENOUGH_POSES = 14;                                              // the product's own (arm_check.MIN_POSES); a slow PC's pictures miss some of the 20
const STOPS_S = 2;                                                     // a click's way through page, station and robot tier on a full PC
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

/** A program, block after block out of the box: each let go right under the last one, for Blockly joins only what is near where it belongs (28 of
 *  its units, 25 px at the zoom the editor opens with). After each the student looks whether it hangs there. */
async function writes(page, blocks) {
  const program = page.locator('.blocklySvg .blocklyBlockCanvas > .blocklyDraggable');       // what hangs together is one of these
  const written = [];
  for (const [category, block] of blocks) {
    await page.getByRole('treeitem', { name: category }).click();
    const from = page.locator('.blocklyFlyout .blocklyDraggable', { hasText: block }).first();
    await expect(from).toBeVisible();
    const [paper, above] = [await editor(page).boundingBox(), written.length ? await program.boundingBox() : null];
    const [x, y] = above ? [above.x, above.y + above.height] : [paper.x + paper.width * 0.5, paper.y + 80];
    await from.hover({ position: { x: 12, y: 12 } });
    await page.mouse.down();
    await page.mouse.move(x + 8, y + 4, { steps: 12 });
    await page.mouse.up();
    written.push(block);
    const reads = async () => (await program.allTextContents()).map((each) => each.replace(/\s+/g, ' '));
    await expect.poll(reads, `${block} hangs under the program`).toEqual([expect.stringMatching(new RegExp(written.join('.*')))]);
  }
}

/** A place of the mat before the arm, as parts of the picture's width and height. „bewege zu“ brings the fingertips over it, so high above the table
 *  (motion.py, DROP_HEIGHT_M), or the claw runs into what lies there. */
const PLACE = { across: 0.3, down: 0.45 };
const ABOVE_MM = 50;
const NEAR_MM = 15;
const startKey = (page) => page.getByRole('button', { name: 'Start', exact: true }).last();
/** How far the arm is from the Grundstellung, in radians: the joint that is furthest. */
const offHome = async (pc) => Math.max(...(await pc.ask('arm')).joints.map((angle, joint) => Math.abs(angle - HOME[joint])));

/** A program as a pupil's first ones are: close the claw, go to the place that was clicked in the camera's picture, open the claw, go home. */
async function writesAProgram({ page }) {
  const [x0, y0, wide, high] = await page.getByRole('img', { name: '/scene/image_raw/compressed' }).evaluate((img) => {
    const [{ x, y, width, height }, { naturalWidth: w, naturalHeight: h }] = [img.getBoundingClientRect(), img];
    const by = Math.min(width / w, height / h);                       // the whole picture is shown, in the middle, with a border where it does not fit
    return [x + (width - w * by) / 2, y + (height - h * by) / 2, w * by, h * by];
  });
  await page.mouse.click(x0 + wide * PLACE.across, y0 + high * PLACE.down);
  await expect(page.getByText('Ziel „Ziel 1" gesetzt.')).toBeVisible();
  await writes(page, [['Arm', 'Greifer schließen'], ['Ziele', 'bewege zu'], ['Arm', 'Greifer öffnen'], ['Arm', 'Heimposition']]);
}

/** The program runs and ends. What it did is asked of the servos: closed, there, open again, at home. */
async function theProgramRuns({ pc, page }) {
  const done = page.getByText('Workflow abgeschlossen.');
  await expect(done, 'the one before').toHaveCount(0);
  const began = Date.now();
  await startKey(page).click();
  await expect(done).toBeVisible({ timeout: 60_000 });
  const off = await offHome(pc);
  await expect(page.getByText('Bereit', { exact: true })).toBeVisible();
  const within = { within_s: (Date.now() - began) / 1000 };
  expect(await pc.ask('claw', within), 'the first block').toBeLessThan(0.05);
  const { beside, above } = await pc.ask('reached', { ...PLACE, ...within });
  test.info().annotations.push({ type: 'the place that was clicked', description: `${beside.toFixed(1)} mm beside it, ${above.toFixed(1)} mm above the table` });
  test.info().annotations.push({ type: 'from home when the page said it was over', description: `${off.toFixed(4)} rad` });
  expect(beside, 'the second one: over the place that was clicked').toBeLessThan(NEAR_MM);
  expect(Math.abs(above - ABOVE_MM), `the second one: as high as it should be, and not at ${above} mm`).toBeLessThan(NEAR_MM);
  expect((await pc.ask('arm')).claw, 'the third one').toBeGreaterThan(0.85);
  expect(off, 'the last one: at home when the page says that it is over').toBeLessThan(0.03);
}

/** „Stopp“ of the editor while the arm is on its way: it stands, it is held, and no other block comes. */
async function theProgramIsStopped(lesson) {
  const { pc, page } = lesson;
  await startKey(page).click();
  await expect.poll(() => offHome(pc), { intervals: [30], timeout: 15_000 }).toBeGreaterThan(0.1);
  const stood = await aPressAndTheArmStands(lesson, page.getByRole('button', { name: 'Stopp', exact: true }).last());
  test.info().annotations.push({ type: '„Stopp“ of a program', description: `${stood} s` });
  expect(stood, '„Stopp“ takes too long').toBeLessThan(STOPS_S);
  await page.waitForTimeout(RESTS_S * 1000);
  expect(await pc.ask('moves', { within_s: RESTS_S - 1 }), 'it goes on by itself').toBe(false);
  expect(await offHome(pc), 'it went home').toBeGreaterThan(0.1);
  const arm = await pc.ask('arm');
  expect(arm).toMatchObject({ powered: true, held: true });
  expect(arm.claw, 'the block after it never came').toBeLessThan(0.05);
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
    await pc.ask('lets_go');
    await stop.click();
    await expect(asks.or(page.getByRole('button', { name: 'Wird gestoppt …' })).or(page.getByText('Roboter-Umgebung gestoppt.')).first()).toBeVisible();
    if (await asks.count() === 0) return;
    await expect(asks).toContainText(/Wohin, weiß EduBotics gerade nicht\.|nach vorne fallen\./);
    await asks.getByRole('button', { name: 'Abbrechen' }).click();
    throw new Error('it asked: the robot has not said yet where the arm would fall');
  }).toPass({ timeout: 60_000 });
  await expect(page.getByRole('button', { name: 'Umgebung starten' })).toBeEnabled({ timeout: 120_000 });
  expect((await pc.ask('ended', { name: 'robot tier' })).at(-1), 'it was told to end, and nobody had to kill it').toBe(0);
  await expect.poll(async () => (await pc.ask('arm')).held).toBe(false);
  await expect(page.getByText('Die Roboter-Umgebung hält den Arm nicht mehr. Steht er noch unter Strom')).toBeVisible();
  expect((await pc.ask('arm')).powered, '„Stoppen“ leaves the motors as they are; if not, what the page says of it is not true').toBe(true);
}

/** On a workstation others use as well (`EDUBOTICS_E2E_LIGHTLY`), for a moment: the lesson is tried, and nothing proven. */
const LIGHTLY = !!process.env.EDUBOTICS_E2E_LIGHTLY;

/** An arm that moves by itself for two and a half minutes: the arm check. */
async function theArmMoves(lesson) {
  await test.step('signs in', () => signsIn(lesson));
  await test.step('starts the environment', () => startsTheEnvironment(lesson));
  await test.step('activates the arm', () => activates(lesson));
  await test.step('the arm check begins', () => startsTheArmCheck(lesson));
}

/** What a click on a key does to a moving arm: the student sees the key and presses there. `page.mouse`, because `locator.click` first waits for two
 *  pictures of the page, which nobody does. Seconds to the arm's last movement, from the press. */
async function aPressAndTheArmStands({ pc, page }, button) {
  const { x, y, width, height } = await button.boundingBox();
  const pressed = Date.now() / 1000;
  await page.mouse.click(x + width / 2, y + height / 2);
  return pc.ask('stood', { since: pressed });
}

/** The same while the PC has much to do. */
async function aClickAndTheArmStands(lesson, button, kind) {
  const { pc, page } = lesson;
  await page.evaluate(() => {
    window.addEventListener('pointerdown', (event) => { window.lesson.heard = performance.now() - event.timeStamp; }, { capture: true, once: true });
  });
  await expect(button).toBeVisible();
  await pc.ask('fills_the_pc', { kind });
  await page.waitForTimeout(2000);
  await expect.poll(async () => pc.ask('moves')).toBe(true);
  const stood = await aPressAndTheArmStands(lesson, button);
  await pc.ask('fills_the_pc', { kind: 'calm' });
  return { kind, stood_s: stood, page_s: Math.round(await page.evaluate(() => window.lesson.heard)) / 1000 };
}

test.describe('a PC that has other things to do as well', () => {
  /** Nobody clicks, and the page may be as slow as it is. What the board heard, and whether the arm stopped, is asked of the board. */
  test('lets the arm go on', async ({ lesson }) => {
    const { pc, page } = lesson;
    await theArmMoves(lesson);
    if (lesson.window) {
      const [holdsTheArm, studentSees] = [0x80, 0x8000];             // edubotics_proc/spawn.py
      expect(await pc.ask('places')).toEqual({ 'arm link': holdsTheArm, 'robot tier': holdsTheArm, camera: studentSees, station: studentSees,
        window: studentSees, browser: [studentSees] });
    }
    await test.step('without them, and beside them', async () => {
      const told = await pc.ask('goes_on', { phases: ['calm', 'ordinary', 'ordinary'], seconds: LIGHTLY ? 8 : 30 });
      for (const each of told) {
        test.info().annotations.push({ type: `longest without a heartbeat, ${each.kind}`,
          description: `${each.longest_s} s (a bare program ${each.bare_s} s, the robot blind ${each.blind_s} s); had of a processor: ${JSON.stringify(each.took)}` });
      }
      console.log(told.map(({ worked, ...each }) => [JSON.stringify(each), ...worked].join('\n  ')).join('\n'));
      expect.soft(told.filter((each) => each.longest_s > T_LINK_S || each.stopped_for.length), 'the board is without a heartbeat for too long').toEqual([]);
      expect.soft(told.map((each) => each.moved_s > 0), 'it moved in each').toEqual(told.map(() => true));
    });
    await test.step('and the arm check has come through', async () => {
      const through = calibration(page).getByRole('button', { name: 'Kalibrier-Ziel ist abgenommen' });
      await expect(through.or(calibration(page).getByRole('button', { name: 'Arm-Check starten' })).first()).toBeVisible({ timeout: 400_000 });
      await expect(through, 'other programs ended the lesson').toBeVisible({ timeout: 5000 });
      const found = await pc.ask('calibration');
      test.info().annotations.push({ type: 'the calibration found', description: JSON.stringify(found) });
      expect(found.poses).toBeGreaterThanOrEqual(ENOUGH_POSES);
    });
  });

  test('is stopped by a click', async ({ lesson }) => {
    const { pc, page } = lesson;
    const stops = [];
    await signsIn(lesson);
    await startsTheEnvironment(lesson);
    await activates(lesson);
    for (const kind of ['ordinary', 'ordinary']) {
      await test.step(`„Stopp“ of the arm check, ${kind}`, async () => {
        await startsTheArmCheck(lesson);
        stops.push(await aClickAndTheArmStands(lesson, calibration(page).getByRole('button', { name: 'Stopp', exact: true }), kind));
        await goesTo(page, 'Start');
        await page.getByRole('button', { name: /^(Roboter aktivieren|Grundstellung erneut anfahren)$/ }).click();
        await expect.poll(async () => near((await pc.ask('arm')).joints, HOME, 0.02)).toBe(true);
        await expect(page.getByRole('img', { name: 'aktiv', exact: true })).toBeVisible();
      });
    }
    for (const { kind, ...took } of stops) test.info().annotations.push({ type: `„Stopp“, ${kind}`, description: JSON.stringify(took) });
    console.log(`STOPS ${JSON.stringify(stops)}`);
    expect(stops.filter((each) => each.stood_s > STOPS_S), '„Stopp“ takes too long').toEqual([]);
  });
});

/** The robot tier alone stands still for 5 s, as on a PC that froze; page, station and arm link go on. What had the arm is over then: when the tier
 *  wakes nothing moves by itself, also where the arm had been resting and the board had nothing to stop. The page says why, and what to press. */
async function theTierStandsStill(lesson, given) {
  const { pc, page } = lesson;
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
    await writes(page, [['Arm', 'Greifer schließen'], ['Arm', 'Greifer öffnen']]);
    await page.getByRole('button', { name: 'Start', exact: true }).last().click();
    await test.step('in the first block', () => theTierStandsStill(lesson, { into_s: 0.1 }));
    expect((await pc.ask('arm')).claw, 'the second block never came').toBeLessThan(0.05);
    await expect(page.getByText('Bereit', { exact: true })).toBeVisible();
    await test.step('and what the page says to press helps', async () => {
      await goesTo(page, 'Start');
      await page.getByRole('button', { name: /^(Roboter aktivieren|Grundstellung erneut anfahren)$/ }).click();
      await expect(page.getByRole('img', { name: 'aktiv', exact: true })).toBeVisible({ timeout: 60_000 });
      expect((await pc.ask('arm')).claw, 'the Grundstellung has it open').toBeGreaterThan(0.85);
    });
  });

  test('a lesson', async ({ lesson }) => {
    const { pc, page } = lesson;
    await test.step('signs in', () => signsIn(lesson));
    await test.step('starts the environment', () => startsTheEnvironment(lesson));
    await test.step('activates the arm, and the drawn one goes with it', () => activates(lesson));
    await test.step('the camera shows new pictures on the Startseite', async () => {
      const opened = Date.now();
      await page.getByRole('button', { name: 'Kamera', exact: true }).click();
      await shows(pc, page, 'Livebild der Kamera /scene/image_raw', 'the Startseite', opened);
    });
    const opened = Date.now();
    await test.step('the mat is checked at the door of Roboter Studio, and that is all', async () => {
      await goesTo(page, 'Roboter Studio');
      await expect(editor(page)).toBeVisible();
    });
    await test.step('the camera shows new pictures there', () => shows(pc, page, '/scene/image_raw/compressed', 'Roboter Studio', opened));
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
    await test.step('a program goes to a place in the camera\'s picture and home again', async () => {
      await writesAProgram(lesson);
      await theProgramRuns(lesson);
    });
    await test.step('„Stopp“ on the way, and the arm stands', () => theProgramIsStopped(lesson));
    await test.step('the next program runs', () => theProgramRuns(lesson));
    await test.step('„Stoppen“, and nothing runs', () => stops(lesson));
  });
});

// ── a class that writes code ─────────────────────────────────────────────────────────────────────────────────

/** What a student writes in place of the last command of the program the editor opens with: a cube is taken and put down. `line`: where that begins.
 *  `mistakes`: what they get wrong, and the sentence that has to help. `lights`: the editor lights the line the program is at; a Java program does not
 *  say where it is. */
const ABLAGE = [0.22, -0.08];
const CODE = {
  Python: { lights: true, file: 'main.py', last: 'robot.log("Hallo Roboter!")', line: 6, takes: 'robot.grasp("wuerfel")', puts: 'robot.drop_at("Ablage")',
    program: [`robot.pin("Ablage", ${ABLAGE.join(', ')}, 0.0)`, 'robot.grasp("wuerfel")', 'robot.drop_at("Ablage")', 'robot.home()'],
    mistakes: { 'a wrong name': ['robot.grap("wuerfel")', 'Zeile 7 in main.py: robot.grap gibt es nicht.'],
      'a bracket that is missing': ['robot.grasp("wuerfel"', 'Zeile 7 in main.py: Die Klammer „(“ wird nicht wieder geschlossen.'] } },
  Java: { lights: false, file: 'Main.java', last: 'Robot.log("Hallo Roboter!");', line: 8, takes: 'Robot.grasp("wuerfel");', puts: 'Robot.dropAt("Ablage");',
    program: [`Robot.pin("Ablage", ${ABLAGE.join(', ')}, 0.0);`, 'Robot.grasp("wuerfel");', 'Robot.dropAt("Ablage");', 'Robot.home();'],
    mistakes: { 'a wrong name': ['Robot.grap("wuerfel");', 'Zeile 9 in Main.java: Der Java-Compiler meldet einen Fehler'],
      'a bracket that is missing': ['Robot.grasp("wuerfel";', 'Zeile 9 in Main.java: Der Java-Compiler meldet einen Fehler'] } },
};
const lines = (page) => page.locator('.cm-content .cm-line');
const text = async (page) => (await lines(page).allTextContents()).join('\n');

/** The student clicks into a line, marks it, and types these in its place. What the editor adds by itself, it adds: brackets, quotes, the indent. */
async function types(page, there, instead) {
  await lines(page).filter({ hasText: there }).last().click();
  await page.keyboard.press('End');
  await page.keyboard.press('Shift+Home');
  for (const [at, line] of instead.entries()) {
    await page.keyboard.type(line, { delay: 15 });
    if (await page.locator('.cm-tooltip-autocomplete').count()) await page.keyboard.press('Escape');
    for (let extra = (await text(page)).split('\n').find((each) => each.trim().startsWith(line))?.trim().length ?? line.length; extra > line.length; extra -= 1) {
      await page.keyboard.press('Delete');                             // a bracket of the editor's that the student did not mean
    }
    if (at < instead.length - 1) await page.keyboard.press('Enter');
  }
}

/** „Neu“, and the language. */
async function begins(page, language) {
  await page.getByRole('button', { name: 'Neues Programm anlegen' }).click();
  await page.getByRole('dialog', { name: 'Neues Programm anlegen' }).getByRole('button', { name: new RegExp(`^${language}`) }).click();
  await expect(lines(page).filter({ hasText: CODE[language].last })).toBeVisible();
}

/** The program takes the cube and puts it down where it says. Asked is what the claw did, and which line was lit in the editor then. */
async function takesTheCube({ pc, page }, { takes, puts, lights }) {
  const done = page.getByText('Workflow abgeschlossen.');
  await expect(done, 'the one before').toHaveCount(0);
  const before = (await pc.ask('cubes')).story.length;
  await startKey(page).click();
  await expect(done).toBeVisible({ timeout: 90_000 });
  const { lie: [[, x, y]], held, story } = await pc.ask('cubes');
  const [[first, , , took], [second, , , put], ...more] = story.slice(before);
  expect([first, second, more, held], 'the claw took it once, and let it go once').toEqual(['takes', 'puts', [], null]);
  const beside = Math.hypot(x - ABLAGE[0], y - ABLAGE[1]) * 1000;
  test.info().annotations.push({ type: 'the cube lies beside where the program says', description: `${beside.toFixed(1)} mm` });
  expect(beside).toBeLessThan(NEAR_MM);
  if (!lights) return;
  const lit = await page.evaluate(() => window.lesson.lit);
  const at = (when) => lit.filter((each) => each.at <= when * 1000).at(-1)?.line;
  expect([at(took), at(put)], `the line that is lit goes along: ${JSON.stringify(lit)}`).toEqual([takes, puts]);
}

test.describe('a class that writes code', () => {
  test.use({ flags: [['--measured', '--code'], { option: true }] });

  for (const [language, code] of Object.entries(CODE)) {
    test(`takes a cube with a program in ${language}`, async ({ lesson }) => {
      const { pc, page, cloud } = lesson;
      await test.step('signs in', () => signsIn(lesson));
      await test.step('starts the environment', () => startsTheEnvironment(lesson));
      await test.step('activates the arm', () => activates(lesson));
      await goesTo(page, 'Roboter Studio');
      await expect(editor(page)).toBeVisible();
      await page.evaluate(() => {
        window.lesson.lit = [];
        new MutationObserver(() => {
          const line = document.querySelector('.cm-edubotics-run-line')?.textContent.trim() ?? null;
          if (line !== (window.lesson.lit.at(-1)?.line ?? null)) window.lesson.lit.push({ at: Date.now(), line });
        }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
      });
      let written;
      await test.step('writes a program', async () => {
        await begins(page, language);
        const was = await text(page);
        await types(page, code.last, code.program);
        const indent = was.split('\n').find((each) => each.includes(code.last)).match(/^ */)[0];
        written = was.replace(code.last, code.program.join(`\n${indent}`));
        expect(await text(page), 'what the student meant to write').toBe(written);
      });
      await test.step('it takes the cube and puts it down', () => takesTheCube(lesson, code));
      await test.step('„Stopp“ on the way, and the arm stands', async () => {
        await startKey(page).click();
        await expect.poll(() => offHome(pc), { intervals: [30], timeout: 30_000 }).toBeGreaterThan(0.1);
        const stood = await aPressAndTheArmStands(lesson, page.getByRole('button', { name: 'Stopp', exact: true }).last());
        test.info().annotations.push({ type: `„Stopp“ of a program in ${language}`, description: `${stood} s` });
        expect(stood, '„Stopp“ takes too long').toBeLessThan(STOPS_S);
        expect(await pc.ask('arm')).toMatchObject({ powered: true, held: true });
      });
      await test.step('„Start“ again brings the whole of it', () => takesTheCube(lesson, code));
      for (const [mistake, [line, says]] of Object.entries(code.mistakes)) {
        await test.step(`${mistake}: a sentence that helps, and the arm stays`, async () => {
          await types(page, code.takes, [line]);
          const { story } = await pc.ask('cubes');
          await startKey(page).click();
          await expect(page.getByText(says).first()).toBeVisible({ timeout: 60_000 });
          await expect(page.getByText('Bereit', { exact: true }).or(page.getByText('Fehler', { exact: true })).first()).toBeVisible();
          expect(await offHome(pc), 'the arm has not gone anywhere').toBeLessThan(0.03);
          expect((await pc.ask('cubes')).story).toEqual(story);
          await types(page, line, [code.takes]);
          expect(await text(page)).toBe(written);
        });
      }
      await test.step('saves it, begins another one, and opens it again', async () => {
        await page.getByRole('button', { name: 'Speichern', exact: true }).click();
        await expect(page.getByText('Gespeichert.', { exact: true }).first()).toBeVisible();
        expect(cloud.programs.map((each) => [each.code_language, each.code_files])).toEqual([[language.toLowerCase(), { [code.file]: written }]]);
        await begins(page, language);
        await page.getByRole('button', { name: 'Öffnen', exact: true }).click();
        await page.getByRole('dialog', { name: 'Öffnen' }).getByRole('listitem').filter({ hasText: 'Neues Programm' }).getByRole('button', { name: 'Öffnen' }).click();
        await expect.poll(() => text(page)).toBe(written);
      });
      await test.step('and it does what it did', () => takesTheCube(lesson, code));
      await test.step('„Stoppen“, and nothing runs', () => stops(lesson));
    });
  }
});

// SPIKE, never merged: how long a pupil waits between „Start“ and the first line of his program, by the page's own clock.
test.describe('how long a pupil waits', () => {
  test.use({ flags: [['--measured', '--code'], { option: true }] });
  const told = (type, description) => test.info().annotations.push({ type, description: String(description) });
  const REFUSED = /ist gerade belegt|läuft nicht|startet gerade kein|starten auf diesem PC nicht|noch gelöscht/;

  for (const language of Object.keys(CODE)) {
    test(`waits for a program in ${language}`, async ({ lesson }) => {
      const { page } = lesson;
      await signsIn(lesson);
      await startsTheEnvironment(lesson);
      const up = Date.now();
      await activates(lesson);
      await goesTo(page, 'Roboter Studio');
      await expect(editor(page)).toBeVisible();
      await begins(page, language);
      await types(page, language === 'Java' ? 'Robot.home();' : 'robot.home()',               // three seconds of the arm's, and no wait
        [language === 'Java' ? 'Robot.log("Es geht los");' : 'robot.log("Es geht los")']);
      await page.evaluate((refused) => {
        const [says, no] = ['Es geht los', new RegExp(refused)];
        window.waits = { presses: [], lines: [], refusals: [] };
        document.addEventListener('click', (event) => {
          if (event.target.closest('button')?.textContent.trim() === 'Start') window.waits.presses.push(Date.now());
        }, true);
        const looks = (node) => {
          const element = node.nodeType === 1 ? node : node.parentElement;
          if (!element || element.closest('.cm-editor')) return;
          if (node.textContent.includes(says)) window.waits.lines.push(Date.now());
          else if (no.test(node.textContent)) window.waits.refusals.push([Date.now(), node.textContent.match(no)[0]]);
        };
        new MutationObserver((changes) => changes.forEach((each) => (each.type === 'characterData' ? looks(each.target) : each.addedNodes.forEach(looks))))
          .observe(document.body, { subtree: true, childList: true, characterData: true });
      }, REFUSED.source);
      const first = Date.now();
      for (let number = 1; number <= 6; number += 1) {
        const before = await page.evaluate(() => ({ presses: window.waits.presses.length, lines: window.waits.lines.length, refusals: window.waits.refusals.length }));
        let refused = 0;
        for (;;) {
          await expect(startKey(page)).toBeEnabled({ timeout: 60_000 });
          await startKey(page).click();
          await page.waitForFunction(([lines, refusals]) => window.waits.lines.length > lines || window.waits.refusals.length > refusals, [before.lines, before.refusals + refused], { timeout: 180_000 });
          const now = await page.evaluate(() => window.waits);
          if (now.lines.length > before.lines) break;
          refused = now.refusals.length - before.refusals;
          await page.waitForTimeout(1000);                              // he reads it, and presses again
        }
        const now = await page.evaluate(() => window.waits);
        const [asked, press, line] = [now.presses[before.presses], now.presses.at(-1), now.lines[before.lines]];
        told(`${language}, press ${number}`, `${((line - asked) / 1000).toFixed(2)} s after his first press, ${((line - press) / 1000).toFixed(2)} s after the one that ran, `
          + `${now.presses.length - before.presses - 1} refused: ${JSON.stringify([...new Set(now.refusals.slice(before.refusals).map(([, says]) => says))])}`);
        await expect(page.getByRole('button', { name: 'Stopp', exact: true })).toHaveCount(0, { timeout: 60_000 }).catch(() => {});
        await page.waitForTimeout(1500);
      }
      told(`${language}, his first press`, `${((first - up) / 1000).toFixed(1)} s after „Die Roboter-Umgebung läuft.“`);
      if (language !== 'Python') return;
      await types(page, CODE.Python.last, ['while True: print("x" * 200)']);
      for (let number = 1; number <= 3; number += 1) {
        await startKey(page).click();
        await page.waitForTimeout(4000);
        const pressed = Date.now();
        await page.getByRole('button', { name: 'Stopp', exact: true }).last().click();
        const clicked = Date.now();
        await expect(startKey(page)).toBeEnabled({ timeout: 60_000 });
        told(`„Stopp“ of a print without end, ${number}`, `the click got through after ${clicked - pressed} ms, „Start“ was there again after ${Date.now() - pressed} ms`);
        await page.waitForTimeout(1000);
      }
    });
  }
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
      await expect.poll(async () => (await pc.ask('arm')).powered, { timeout: STOPS_S * 1000 }).toBe(false);
      await pc.ask('hand', { joints: TO_THE_FRONT });
      await page.getByRole('button', { name: 'Arm festsetzen' }).click();
      await expect(page.getByText('Der Arm ist jetzt weich.')).toHaveCount(0);
      await expect(hint).toHaveCount(0);
      await expect.poll(async () => (await pc.ask('arm')).powered, { timeout: STOPS_S * 1000 }).toBe(true);
      const arm = await pc.ask('arm');
      expect(near(arm.joints, TO_THE_FRONT, 0.05), JSON.stringify(arm)).toBe(true);
    });
    await test.step('now it goes home', () => activates(lesson));
    await test.step('„Stoppen“, and nothing runs', () => stops(lesson));
  });
});

const itFollows = (pc) => expect.poll(() => pc.ask('moves'), 'the arm goes with the hand at its leader').toBe(true);

/** „Roboter aktivieren“ with a leader in its holder: the arm goes home and follows it. Then somebody takes the leader (robot_stand.py). */
async function isLed({ pc, page }) {
  await activates({ pc, page });
  await expect(page.getByText('Der Roboter ist aktiv. Der Follower-Arm folgt dem Leader-Arm.', { exact: true })).toBeVisible();
  await expect.poll(() => pc.ask('moves', { within_s: 1 }), 'nobody has touched the leader yet').toBe(false);
  await pc.ask('lead', { on: true });
  await itFollows(pc);
}

/** The leader's switch in Roboter Studio, while somebody goes on turning the leader. Off: the arm stands, and is held. On again: the page
 *  says that the arm will move, it goes to the leader, and follows it. */
async function switchesTheLeaderOffAndOn({ pc, page }) {
  const [off, on] = ['Leader abschalten (Roboter Studio)', 'Leader verbinden'].map((name) => page.getByRole('button', { name, exact: true }));
  await goesTo(page, 'Roboter Studio');
  await off.click();
  await expect(on).toBeVisible();
  await page.waitForTimeout(2000);
  expect(await pc.ask('moves', { within_s: 1.5 }), 'switched off, and it goes with the hand').toBe(false);
  expect(await pc.ask('arm')).toMatchObject({ powered: true, held: true });
  await on.click();
  const warns = page.getByRole('alertdialog', { name: 'Achtung: Der Follower-Arm fährt gleich los' });
  await expect(warns).toContainText('Der Follower-Arm fährt gleich langsam in die Stellung des Leader-Arms.');
  expect(await pc.ask('moves', { within_s: 1.5 }), 'nobody has said yes yet').toBe(false);
  await warns.getByRole('button', { name: 'Jetzt fahren' }).click();
  await expect(off).toBeEnabled();
  await expect(page.getByRole('alertdialog')).toHaveCount(0);
  await itFollows(pc);
}

/** A take of `seconds`, `takes` of them, of an arm that is led; the page is where somebody presses „Aufnahme starten“. */
async function getsReadyToRecord({ pc, page }, { seconds, takes }) {
  await goesTo(page, 'Start');
  await page.getByLabel('Hugging-Face-Token').fill(TOKEN);
  await page.getByRole('button', { name: 'Token speichern' }).click();
  await expect(page.getByText('auf dem Roboter aktiv')).toBeVisible();
  await goesTo(page, 'Aufnahme');
  await page.getByLabel('Aufgabenname').fill('Würfel');
  await page.getByLabel('Aufgabenanweisung').fill('Lege den Würfel in die Schale.');
  for (const [name, wanted] of [['Aufwärmen', '1s'], ['Episode', `${seconds}s`], ['Zurücksetzen', '1s'], ['Episoden', `${takes}`]]) {
    const shown = page.getByRole('status', { name, exact: true });
    await expect(async () => {
      const [is, wants] = [parseInt(await shown.innerText(), 10), parseInt(wanted, 10)];
      if (is !== wants) await page.getByRole('button', { name: `${name} ${is > wants ? 'verringern' : 'erhöhen'}`, exact: true }).click({ timeout: 5_000 });
      expect(await shown.innerText()).toBe(wanted);
    }).toPass({ intervals: [50], timeout: 30_000 });
  }
  await shows(pc, page, SCENE, 'the Aufnahme before a take');
}
const SCENE = '/scene/image_raw';
const DATASET = 'lena-schmidt/v1_studio_Wuerfel';

/** What a take of the led arm has to hold: its length, every picture after the one before, and an arm that went where it was led. */
function isWhole(take, seconds) {
  expect(Math.abs(take.frames - 30 * seconds), JSON.stringify(take)).toBeLessThanOrEqual(1);
  expect(take.task).toBe('Lege den Würfel in die Schale.');
  take.numbers.forEach((number, at) => expect(number, JSON.stringify(take.numbers)).toBeGreaterThan(at ? take.numbers[at - 1] : 0));
  for (const turned of [take.state, take.action]) expect(turned[1] - turned[0], JSON.stringify(take)).toBeGreaterThan(0.2);
}

test.describe('an arm that somebody leads', () => {
  test.use({ flags: [['--leader', '--measured'], { option: true }] });

  test('is recorded, and the takes are in „Daten“', async ({ lesson }) => {
    const { pc, page, cloud } = lesson;
    await test.step('signs in', () => signsIn(lesson));
    await test.step('starts the environment', () => startsTheEnvironment(lesson));
    await test.step('activates the arm, and it follows its leader', () => isLed(lesson));
    await test.step('the leader is switched off and on', () => switchesTheLeaderOffAndOn(lesson));
    await test.step('gets ready', () => getsReadyToRecord(lesson, { seconds: 8, takes: 2 }));
    await test.step('two takes', async () => {
      await page.getByRole('button', { name: /^Aufnahme starten/ }).click();
      await expect(page.getByRole('heading', { name: 'Dein Datensatz ist bereit' })).toBeVisible({ timeout: 120_000 });
      const said = await page.evaluate(() => window.lesson.sees.recording);
      const takes = said.flatMap(([from, rec], at) => (rec ? [[from, said[at + 1][0]]] : []));
      expect(takes, `„REC“, once for each: ${JSON.stringify(said)}`).toHaveLength(2);
      for (const [from, to] of takes) {
        const during = await showed(page, SCENE, from, to);
        expect(during.pictures.length, `the tile lives: ${JSON.stringify({ from, to, during })}`).toBeGreaterThanOrEqual(6);
        await areFresh(pc, during, 'the Aufnahme during a take');
      }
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
      await pc.ask('lets_go');
      await asks.getByRole('button', { name: 'Trotzdem schließen' }).click();
      await expect(page.getByRole('heading', { name: 'EduBotics wird beendet' })).toBeVisible();
      return pc.ask('ends', { how: 'closes' });
    },
    'Windows logs off': async ({ pc }) => {
      await pc.ask('lets_go');
      const ended = await pc.ask('ends', { how: 'logs_off' });
      expect(ended.seconds, 'what Windows waits for').toBeLessThan(6);
      // The arm link is told nothing at a logoff: it ends with the station's job, which only Windows has.
      return { ...ended, left: ended.left.filter((each) => process.platform === 'win32' || !each.includes('edubotics_armlink')) };
    },
    'the window is killed': async ({ pc }) => {
      await pc.ask('lets_go');
      return pc.ask('ends', { how: 'dies' });
    },
  })) {
    test(`keeps its take when ${ends} in the middle of the next`, async ({ lesson }) => {
      const { pc, page } = lesson;
      await test.step('signs in', () => signsIn(lesson));
      await test.step('starts the environment', () => startsTheEnvironment(lesson));
      await test.step('activates the arm, and it follows its leader', () => isLed(lesson));
      await test.step('gets ready', () => getsReadyToRecord(lesson, { seconds: 8, takes: 5 }));
      let saved;
      await test.step('a take, and a next one runs', async () => {
        await page.getByRole('button', { name: /^Aufnahme starten/ }).click();
        // Whichever take that is by the time the test hears of it: what counts is how many the page has called saved by then.
        saved = await (await page.waitForFunction(() => {
          const [since, rec, count] = window.lesson.sees.recording.at(-1);
          return rec && Date.now() - since > 2_000 && count;
        }, null, { polling: 100, timeout: 90_000 })).jsonValue();
        await tells(page);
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
        expect(takes.length, `the page called ${saved} saved`).toBeGreaterThanOrEqual(saved);
        expect(takes.length, 'it ended in the middle').toBeLessThan(5);
        takes.forEach((take) => isWhole(take, 8));
        test.info().annotations.push({ type: 'takes', description: `${saved} saved by what the page said, ${takes.length} there` });
      });
    });
  }
});
