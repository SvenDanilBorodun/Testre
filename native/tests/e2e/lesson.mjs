// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// What phase4.spec.mjs needs: a school's PC (native/tests/tools/lesson_rig.py), the cloud the page speaks to, and three looks at the page
// that ask the page itself and never its words: which picture a tile shows, how the drawn arm stands, what its policy refused.
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, mkdirSync } from 'node:fs';
import { constants, setPriority } from 'node:os';
import { dirname, join } from 'node:path';
import readline from 'node:readline';
import { fileURLToPath } from 'node:url';
import { test as base, expect } from '@playwright/test';

const HERE = dirname(fileURLToPath(import.meta.url));
const given = (name, otherwise) => process.env[`EDUBOTICS_E2E_${name}`] || otherwise;
const REPO = given('REPO', join(HERE, '..', '..', '..'));
export const TOKEN = `hf_${'a'.repeat(34)}`;          // no account's; the Hub on this PC knows it as lena-schmidt's
// Whoever looks and clicks is no program of this PC. At the ordinary priority Windows woke this one up to 3.4 s late beside an ordinary load; and the page
// with it, for each request of the page, those to the station too, waits for this process (`context.route` makes the browser hold them all).
if (process.platform === 'win32') setPriority(constants.priority.PRIORITY_HIGH);
const RIG_S = 300;                                    // above the rig's own wait for a window, or nobody hears why there was none

/** One PC: `ask` puts a question to `does_…` of lesson_rig.py. */
export class Pc {
  constructor(folder, flags) {
    const python = given('PYTHON', join(REPO, '.venv-native', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python'));
    this.rig = spawn(python, [join(REPO, 'native', 'tests', 'tools', 'lesson_rig.py'), folder, ...flags,
      ...(given('WEB') ? ['--web', given('WEB')] : []), ...(given('APP_PYTHON') ? ['--python', given('APP_PYTHON')] : [])],
    { stdio: ['pipe', 'pipe', 'inherit'] });
    this.waiting = new Map();
    this.asked = 0;
    this.over = new Promise((done) => { this.rig.on('exit', done); });
    this.ready = new Promise((done, no) => {
      this.over.then((code) => no(new Error(`the PC ended with ${code}`)));
      setTimeout(() => no(new Error(`no PC within ${RIG_S} s`)), RIG_S * 1000).unref();
      readline.createInterface({ input: this.rig.stdout }).on('line', (line) => {
        const said = JSON.parse(line);
        if (said.ready) done(said.ready);
        else if ('left' in said) this.left = said.left;
        else this.waiting.get(said.id)(said);
      });
    });
  }

  async ask(what, more = {}) {
    const id = this.asked += 1;
    const answer = new Promise((done, no) => {
      this.waiting.set(id, done);
      this.over.then(() => no(new Error(`the PC is gone: ${what}`)));
    });
    this.rig.stdin.write(`${JSON.stringify({ id, do: what, ...more })}\n`);
    const { said, failed } = await answer;
    if (failed) throw new Error(`${what}: ${failed}`);
    return said;
  }

  /** Everything ends; who of the app is left? */
  async closes() {
    this.rig.stdin.end();
    await this.over;
    return this.left;
  }
}

// ── the cloud ────────────────────────────────────────────────────────────────────────────────────────────────

const CORS = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' };
const part = (value) => Buffer.from(JSON.stringify(value)).toString('base64url');

/** Supabase and our API as Anna's page meets them, answered in the browser: the page's policy lets it speak to `https:` alone, and it
 *  stays as it ships. What nobody foresaw is in `unknown`, and is an empty list, as for a new account. */
export async function aCloud(context) {
  const cloud = { asked: [], unknown: [], datasets: [], programs: [], token: null };
  const user = { id: 'anna', aud: 'authenticated', role: 'authenticated', email: 'anna@edubotics.local' };
  const account = () => (cloud.token ? {
    stored: true, usable: true, hf_username: 'lena-schmidt', hint: `hf_…${cloud.token.slice(-4)}`, role: 'write', validated_at: new Date().toISOString(),
    fp: createHash('sha256').update(`edubotics-hf-token-fp:${cloud.token}`).digest('hex').slice(0, 16),
  } : { stored: false, usable: false, hf_username: null, hint: null, fp: null, role: null, validated_at: null });
  const session = () => {
    const until = Math.floor(Date.now() / 1000) + 36_000;
    return {
      access_token: `${part({ alg: 'HS256', typ: 'JWT' })}.${part({ sub: user.id, exp: until, role: 'authenticated' })}.${part('nobody checks it')}`,
      refresh_token: 'refresh', token_type: 'bearer', expires_in: 36_000, expires_at: until, user,
    };
  };
  const answers = {
    'POST /auth/v1/token': (request) => (request.postDataJSON().password === 'richtig-1' ? session() : [400, { code: 400, error_code: 'invalid_credentials', msg: 'Invalid login credentials' }]),
    'GET /auth/v1/user': () => user,
    'GET /me': () => ({ id: user.id, role: 'student', username: 'anna', full_name: 'Anna Schmidt', classroom_id: 'c1', pool_total: 10, consents: {}, training_hours: {} }),
    'GET /me/hf-token': account,
    'PUT /me/hf-token': (request) => { cloud.token = request.postDataJSON().token; return account(); },
    'POST /me/hf-token/reveal': () => ({ token: cloud.token, fp: account().fp }),
    'GET /version': () => ({}),
    'GET /me/group-members': () => ({ workgroup_id: null, members: [{ full_name: 'Anna Schmidt', hf_username: 'lena-schmidt', is_me: true }] }),
    'GET /datasets': () => cloud.datasets,
    'POST /datasets': (request) => { cloud.datasets.push({ id: cloud.datasets.length + 1, ...request.postDataJSON() }); return cloud.datasets.at(-1); },
    'GET /trainings/list': () => [],
    'GET /trainings/quota': () => ({}),
    'GET /workflows': () => cloud.programs,
    'POST /workflows': (request) => { cloud.programs.push({ id: `wf-${cloud.programs.length + 1}`, is_template: false, created_at: now(), ...request.postDataJSON(), updated_at: now() }); return cloud.programs.at(-1); },
  };
  const now = () => new Date().toISOString();
  for (const n of [1, 2, 3]) {                                        // the programs she has saved so far
    const row = () => cloud.programs[n - 1];
    answers[`GET /workflows/wf-${n}`] = row;
    answers[`PATCH /workflows/wf-${n}`] = (request) => Object.assign(row(), request.postDataJSON(), { updated_at: now() });
    answers[`GET /workflows/wf-${n}/versions`] = () => [];
    answers[`GET /workflows/wf-${n}/trajectories`] = () => [];
  }
  await context.route(/^https:\/\//, async (route) => {
    const request = route.request();
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: CORS });
    const what = `${request.method()} ${new URL(request.url()).pathname}`;
    cloud.asked.push(what);
    if (!answers[what]) cloud.unknown.push(what);
    const answer = answers[what] ? answers[what](request) : [];
    const [status, body] = Array.isArray(answer) && typeof answer[0] === 'number' ? answer : [200, answer];
    return route.fulfill({ status, headers: CORS, contentType: 'application/json', body: JSON.stringify(body) });
  });
  return cloud;
}

// ── the page ─────────────────────────────────────────────────────────────────────────────────────────────────

/** Before the page's own scripts: three.js shows its scenes to whoever has this name (its own hook for developer tools), and the browser tells
 *  what the policy refused. `drawn`: the joints of the arm in the last picture of it, taken when three.js has drawn that and not before. `sees`: what
 *  whoever sits in front of the page has seen, and when. The page writes it down itself, because a test on a full PC hears of it many seconds later. */
function lookIn() {
  const sees = { tiles: {}, recording: [], still: [], arrived: [], asked: [] };
  window.lesson = { drawn: null, refused: [], sees };
  // Of each tile two pictures a second (kit_camera.py's number: 20 squares of 40 px from (560, 12) of the 1080p picture; the tile has its middle 1440
  // columns, 640 wide), and every time it had none for two seconds.
  const pen = Object.assign(document.createElement('canvas'), { width: 640, height: 480 }).getContext('2d', { willReadFrequently: true });
  const came = new WeakMap();
  document.addEventListener('load', ({ target: img }) => {
    if (img.tagName !== 'IMG' || !img.src.startsWith('blob:')) return;
    const [now, { last, read }] = [Date.now(), came.get(img) ?? {}];
    const tile = sees.tiles[img.alt] ??= { pictures: [], dark: [], last: now };
    if (now - last > 2_000) tile.dark.push([now, now - last]);
    tile.last = now;
    came.set(img, { last: now, read: now - read < 500 ? read : now });
    if (now - read < 500) return;
    pen.drawImage(img, 0, 0, 640, 480);
    let number = 0;
    for (let bit = 0; bit < 20; bit += 1) {
      const [red] = pen.getImageData(Math.round(((560 + 40 * bit + 20 - 300) * 640) / 1440), Math.round((32 * 480) / 1080), 1, 1).data;
      if (red > 127) number += 2 ** bit;
    }
    tile.pictures.push([now, number]);
  }, true);
  // Where a picture was lost that did not come: each time the page got none for two seconds, whatever it showed, and each time it asked for a stream.
  let arrived = null;
  const [makes, asks] = [URL.createObjectURL, window.fetch];
  URL.createObjectURL = function createObjectURL(what) {
    if (what?.type?.startsWith('image/')) {
      const now = Date.now();
      if (arrived && now - arrived > 2_000) sees.arrived.push([now, now - arrived]);
      arrived = now;
    }
    return makes.call(URL, what);
  };
  window.fetch = function fetch(what, ...more) {
    const url = String(what?.url ?? what);
    if (url.includes('stream')) sees.asked.push([Date.now(), url.slice(0, 120)]);
    return asks.call(window, what, ...more);
  };
  // What the Aufnahme says: `[when, whether „REC“ stands there, how many are „gespeichert“]`, at each change. And when the page did nothing for half
  // a second and more, which whoever clicks feels.
  let before = Date.now();
  setInterval(() => {
    const now = Date.now();
    if (now - before > 600) sees.still.push([now, now - before - 100]);
    before = now;
    let [rec, saved] = [false, 0];
    for (const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); texts.nextNode();) {
      const text = texts.currentNode.data;
      rec ||= text.startsWith('REC ');
      saved = Math.max(saved, Number(/^(\d+) gespeichert$/.exec(text)?.[1] ?? 0));
    }
    const last = sees.recording.at(-1);
    if (!last || last[1] !== rec || last[2] !== saved) sees.recording.push([now, rec, saved]);
  }, 100);
  window.__THREE_DEVTOOLS__ = new EventTarget();
  window.__THREE_DEVTOOLS__.addEventListener('observe', ({ detail: scene }) => {
    if (!scene.isScene) return;
    window.lesson.drawn = null;                                       // another tab's arm is gone
    scene.onAfterRender = () => scene.traverse((each) => {
      if (each.isURDFRobot && each.joints?.joint5) window.lesson.drawn = [1, 2, 3, 4, 5].map((n) => each.joints[`joint${n}`].angle);
    });
  });
  document.addEventListener('securitypolicyviolation', (event) => window.lesson.refused.push(`${event.effectiveDirective} ${event.blockedURI}`));
}

/** How the arm stands that the page has drawn, in radians, `null` before its first picture: read off the model the browser draws, not off what
 *  came to the page. */
export const drawnArm = (page) => page.evaluate(() => window.lesson.drawn);

/** The tile of that name lives: six pictures one after the other, each made after the last, none older than 2 s, and no longer than 2 s without one.
 *  The first is there within 8 s. `opened`: when somebody opened the tile (`Date.now()`), for one that had shown nothing yet. How long a slow PC takes
 *  for its first picture is bounded by those 8 s; it only must not be one from before. How old they were is told, so that everybody sees how near a PC
 *  comes to the limit. All of it is by the page's own notes (`lookIn`): a test that is late itself says nothing about the page. */
export async function shows(pc, page, name, what, opened = null) {
  const since = opened ?? Date.now();
  let shown;
  do {
    await page.waitForTimeout(100);
    shown = await showed(page, name, since);
    if (shown.now - since > (shown.pictures.length ? 20_000 : 8_000)) throw new Error(`${what}: ${JSON.stringify(shown)}`);
  } while (shown.pictures.length < 6);
  await areFresh(pc, shown, what, opened && (shown.pictures[0][0] - opened) / 1000);
}

/** How long the page did nothing at all, by its own notes: whoever sits in front of it feels that. Asked before a window goes. */
export async function tells(page) {
  const { still } = await page.evaluate(() => window.lesson.sees);
  test.info().annotations.push({ type: 'how long the page stood still', description: still.map(([at, ms]) => `${(ms / 1000).toFixed(1)} s until ${new Date(at).toLocaleTimeString('de-DE')}`).join(', ') || 'never for half a second' });
}

/** What the page has written down of that tile, from `since` to `until`: `pictures`, `[when it was shown, its number]`, and `dark`, how long none came. */
export const showed = (page, name, since, until = Infinity) => page.evaluate(([alt, from, to]) => {
  const [now, tile] = [Date.now(), window.lesson.sees.tiles[alt] ?? { pictures: [], dark: [], last: NaN }];
  const within = ([at]) => at >= from && at <= to;
  const never = Math.min(now, to) - tile.last;                        // none came after that one
  const { arrived, asked } = window.lesson.sees;
  return { now, arrived: arrived.filter(within), asked: asked.filter(within), pictures: tile.pictures.filter(within), dark: [...tile.dark.filter(within), ...(never > 2_000 ? [[now, never]] : [])] };
}, [name, since, until === Infinity ? Number.MAX_SAFE_INTEGER : until]);

export async function areFresh(pc, { pictures, dark, arrived, asked }, what, firstAtMost = null) {
  const ages = await pc.ask('ages', { shown: pictures });
  const told = `${what}: ${JSON.stringify({ pictures, ages, dark, arrived, asked })}`;
  const [first, ...later] = ages;
  test.info().annotations.push({ type: `age of the pictures, ${what}`, description: `the first ${first.toFixed(2)} s, then ${Math.max(...later).toFixed(2)} s at the most` });
  pictures.forEach(([, number], at) => expect(number, `each newer than the last, ${told}`).toBeGreaterThan(at ? pictures[at - 1][1] : -1));
  expect(first, `too old, ${told}`).toBeLessThan(firstAtMost ?? 2);
  expect(Math.max(...later), `too old, ${told}`).toBeLessThan(2);
  expect(dark, `no picture for so long, ${told}`).toEqual([]);
}

/** The drawn arm goes where the arm goes: while it moves, `poses` different ones, and each is one the servos were in during the last `withinS`. */
export async function follows(pc, page, { poses = 5, withinS = 1.5, forS = 30 } = {}) {
  const seen = [];
  const until = Date.now() + forS * 1000;
  while (seen.length < poses) {
    if (Date.now() > until) throw new Error(`the drawn arm took ${seen.length} poses in ${forS} s: ${JSON.stringify(seen)}`);
    const drawn = await drawnArm(page);
    if (drawn && !seen.some((each) => near(each, drawn, 0.03))) {
      expect(await pc.ask('near', { joints: drawn, within_s: withinS }), `the servos were never where the page draws them: ${drawn}`).toBeLessThan(0.03);
      seen.push(drawn);
    }
    await page.waitForTimeout(50);
  }
}
export const near = (one, other, by) => one.every((angle, joint) => Math.abs(angle - other[joint]) < by);

// ── a lesson ─────────────────────────────────────────────────────────────────────────────────────────────────

/** Where the lesson is held: a browser that comes to the station with its key, or the app's own window (`EDUBOTICS_E2E_WINDOW`: Windows, what
 *  stage_host.py staged), to whose page one connects as to every WebView2. It has shown the page once by then, so that is loaded again. */
async function theWindow(chromium, ready) {
  if (ready.tools) {
    const browser = await chromium.connectOverCDP(ready.tools);
    const [context] = browser.contexts();
    const ours = () => context.pages().find((each) => each.url().startsWith(ready.origin));
    await expect.poll(() => !!ours(), { timeout: 60_000 }).toBe(true);
    const page = ours();
    await page.waitForLoadState();
    // The page's size, not the window's: a runner has no screen, or one as small as a phone's.
    const tools = await context.newCDPSession(page);
    await tools.send('Emulation.setDeviceMetricsOverride', { ...VIEWPORT, deviceScaleFactor: 1, mobile: false });
    return { browser, context, page, opens: () => page.reload() };
  }
  const browser = await chromium.launch({
    // The browser of whoever runs it: students' WebView2 is this month's Chromium as well. A path names another one.
    ...(given('BROWSER') ? { executablePath: given('BROWSER') } : { channel: 'chrome' }),
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader',            // the 3D model without a graphics card
      '--no-proxy-server'],                  // own_computer.py's is for the app; what the page asks is answered here (`aCloud`)
  });
  const context = await browser.newContext({ viewport: VIEWPORT, locale: 'de-DE', timezoneId: 'Europe/Berlin' });
  const page = await context.newPage();
  return { browser, context, page, opens: () => page.goto(`${ready.origin}/__session?k=${ready.key}&next=%2F`) };
}
const VIEWPORT = { width: 1400, height: 860 };

/** Without a heartbeat for so long the board stops the arm: in no lesson, whatever it is about. */
export const T_LINK_S = 1.0;

/** `lesson`: `{pc, page, cloud, window}`, Anna in front of the page's login. Whoever is left of the app at the end, and whatever the page's
 *  policy refused, makes the lesson red. So does a board that was alone with the arm for too long: whoever tells the app to let go of it says so
 *  first (`lets_go`), or it is one that nobody was there for. `flags`: lesson_rig.py's. */
export const test = base.extend({
  flags: [[], { option: true }],
  lesson: async ({ playwright, flags }, use, info) => {
    const root = given('FOLDER', join(info.project.outputDir, '..'));
    mkdirSync(root, { recursive: true });
    const pc = new Pc(mkdtempSync(join(root, 'pc-')), [...flags, ...(given('WINDOW') ? ['--window', given('WINDOW')] : [])]);
    const ready = await pc.ready.catch(async (why) => {
      await pc.closes();
      throw why;
    });
    const { browser, context, page, opens } = await theWindow(playwright.chromium, ready);
    context.setDefaultTimeout(30_000);
    const lesson = { pc, page, cloud: await aCloud(context), window: !!ready.tools, closed: false };
    const late = { ms: 0, before: Date.now() };
    const wakes = setInterval(() => {
      const now = Date.now();
      if (now - late.before - 100 > late.ms) Object.assign(late, { ms: now - late.before - 100, at: new Date(now).toLocaleTimeString('de-DE') });
      late.before = now;
    }, 100);
    try {
      await context.addInitScript(lookIn);
      if (given('LOAD')) await pc.ask('fills_the_pc', { kind: given('LOAD') });     // full_pc.py, for the whole lesson
      const answer = await opens();
      expect(answer.headers()['content-security-policy']).toContain("connect-src 'self' https: wss:");
      await use(lesson);
      info.annotations.push({ type: 'how late this test itself was woken', description: `${(late.ms / 1000).toFixed(2)} s at the most, at ${late.at}` });
      if (!lesson.closed) await tells(page).catch((why) => info.annotations.push({ type: 'how long the page stood still', description: `it does not answer: ${why.message}` }));
      const alone = await pc.ask('alone');
      info.annotations.push({ type: 'longest without a heartbeat', description: `${alone.seconds.toFixed(2)} s` });
      info.annotations.push({ type: 'where it arose', description: alone.where.join('; ') });
      info.annotations.push({ type: 'who had the processors then', description: `at ${alone.at}, ${alone.then.join('; ')}` });
      info.annotations.push({ type: 'who had them in the whole lesson', description: (await pc.ask('worked')).join('; ') });
      expect(alone.seconds, `so long nobody of the app was there for the arm: ${JSON.stringify(alone)}`).toBeLessThan(T_LINK_S);
      if (!lesson.closed) expect(await page.evaluate(() => window.lesson.refused), 'the policy that ships refused something of the page').toEqual([]);
      expect(lesson.cloud.unknown, 'the page asked the cloud for something this lesson does not know').toEqual([]);
    } finally {
      clearInterval(wakes);
      if (info.errors.length) {
        const log = await pc.ask('log').catch(() => ['gone']);
        await pc.ask('fills_the_pc', { kind: 'calm' }).catch(() => {});             // a page that gets no processor answers nobody
        await page.screenshot({ path: info.outputPath('page.png'), timeout: 20_000 }).catch(() => {});
        console.log(`the page:\n${await page.locator('body').innerText({ timeout: 5_000 }).catch(() => 'gone')}\nnoted:\n${info.annotations.map(({ type, description }) => `${type} | ${description}`).join('\n')}\nthe PC:\n${log.join('\n')}`);
      }
      const left = await pc.closes();
      await browser.close().catch(() => {});                         // the window went with the app
      expect.soft(left, 'somebody of the app is left').toEqual([]);
    }
  },
});
export { expect };
