/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// What the page says of an arm that may fall on the camera tower, held to what
// is known at that moment (2026-12-25). „Stoppen", pressed before the robot's
// first word had come, said „Aus dieser Lage würde er nach hinten zum
// Kameraturm fallen" of an arm in the Grundstellung.
//
// `WORLDS` is every combination of a place that speaks, a host and a word of
// the robot. `TRUE_WHEN` is every sentence with the condition under which it is
// true, written in facts of the world and never in the page's own variables. A
// sentence without a row fails, and so does a row that no world shows.

import React from 'react';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';

import StationCloseGuard from '../../StationCloseGuard';
import { TowerActivationHint, towerHoldReason, TowerStopDialog } from '../TowerHint';

let mockPi;
vi.mock('../../../utils/piMode', async () => ({
  ...(await vi.importActual('../../../utils/piMode')), __esModule: true, usePiMode: () => mockPi,
}));
let mockVerdict;
vi.mock('../../../hooks/useTowerState', async () => ({
  ...(await vi.importActual('../../../hooks/useTowerState')), __esModule: true, default: () => mockVerdict,
}));
vi.mock('../../../hooks/useRosServiceCaller', () => ({
  __esModule: true, useRosServiceCaller: () => ({ handGuide: () => Promise.resolve({ success: true }) }),
}));

const UP = {
  host_kind: 'windows', robot_tier_up: true, robot_type: 'v1_studio', environment: 'up', kit: { holder: null },
  arm: { torqued: true, follower: { state: 'ok', code: 'ok', message: '' }, leader: { state: 'absent', code: 'leader_absent', message: '' } },
};
const nothing = () => {};
const settled = () => act(async () => { for (let i = 0; i < 5; i += 1) await Promise.resolve(); }); // eslint-disable-line no-await-in-loop

// `falls`, `way`: what the robot has said of the arm; null while it has said nothing.
const FALLS = [null, 'unknown', 'back', 'forward'];
const WORLDS = [
  ...['pi', 'windows'].flatMap((host) => FALLS.map((falls) => ({ place: 'stop', host, falls }))),
  ...FALLS.map((falls) => ({ place: 'close', host: 'windows', falls })),
  ...['refused', 'unjudgeable'].flatMap((way) => ['stiff', 'about to be freed', 'limp'].map((arm) => ({ place: 'activate', host: 'windows', way, arm }))),
];

async function sentencesOf(world) {
  const word = world.falls ? { glide: 'clear', fall: world.falls } : null;
  if (world.place === 'stop') {
    render(<TowerStopDialog open profile="v1_studio" towerState={word} station={world.host === 'windows'} onCancel={nothing} onConfirm={nothing} />);
  } else if (world.place === 'close') {
    mockPi = { agentStatus: UP, agentReachable: true, refreshAgentStatus: async () => UP };
    mockVerdict = word;
    render(<StationCloseGuard />);
    await act(async () => { window.dispatchEvent(new CustomEvent('edubotics:close-requested', { cancelable: true })); });
  } else {
    render(<TowerActivationHint profile="v1_studio" why={towerHoldReason({ glide: world.way, fall: 'back' })} />);
    if (world.arm !== 'stiff') fireEvent.click(screen.getByRole('button', { name: 'Arm lockern' }));
    if (world.arm === 'limp') fireEvent.click(screen.getByRole('button', { name: 'Ich halte ihn' }));
    await settled();
  }
  const texts = Array.from(document.querySelectorAll('h2, p, button')).map((each) => each.textContent); // eslint-disable-line testing-library/no-node-access
  const falls = !!document.querySelector('[data-tower-hint="fall"]'); // eslint-disable-line testing-library/no-node-access
  return [...texts.flatMap((text) => text.split(/(?<=[.!?])\s+(?=[„A-ZÄÖÜ])/)), ...(falls ? ['(the arm falls on the tower)'] : [])];
}

const always = () => true;
const stops = (w) => w.place === 'stop';
const closes = (w) => w.place === 'close';
// A stop on the Pi switches the motors off. The station's leaves them as they are, and nobody holds the arm any more.
const motorsOff = (w) => stops(w) && w.host === 'pi';
const letGo = (w) => w.host === 'windows' && (stops(w) || closes(w));
const back = (w) => w.falls === 'back';
const forward = (w) => w.falls === 'forward';
const notKnown = (w) => !w.falls || w.falls === 'unknown';
const TRUE_WHEN = {
  // „Stoppen" where it switches the motors off
  'Achtung: Beim Stoppen wird der Arm weich': motorsOff,
  'Beim Stoppen wird der Arm weich.': motorsOff,
  'Beim Stoppen wird der Arm weich und fällt.': motorsOff,
  'Beim Stoppen wird der Arm weich und fällt nach vorne.': (w) => motorsOff(w) && forward(w),
  'Aus dieser Lage würde er nach hinten zum Kameraturm fallen.': back,
  'Fahre ihn zuerst auf der Startseite mit „Grundstellung erneut anfahren“ in die Grundstellung oder halte ihn beim Stoppen fest.': (w) => motorsOff(w) && back(w),
  'Wohin, weiß EduBotics gerade nicht.': notKnown,
  'Halte ihn beim Stoppen fest, keine Hand darunter.': motorsOff,
  // „Stoppen" and the X where the arm stays as it is
  'Achtung: Der Arm kann weich werden': letGo,
  'Nach dem Stoppen hält niemand mehr den Arm.': (w) => letGo(w) && stops(w),
  'Steht er unter Strom, kann er jederzeit weich werden und würde aus dieser Lage nach hinten zum Kameraturm fallen.': (w) => letGo(w) && back(w),
  'Steht er unter Strom, kann er jederzeit weich werden und fallen.': letGo,
  'Steht er unter Strom, kann er jederzeit weich werden und nach vorne fallen.': (w) => letGo(w) && forward(w),
  'Bring ihn vorher auf der Startseite nach vorne oder halte ihn danach fest, bis er weich ist, keine Hand darunter.': (w) => letGo(w) && back(w),
  'Halte ihn danach fest, bis er weich ist, keine Hand darunter.': letGo,
  'Trotzdem stoppen': stops,
  'Eine hier gestartete Roboter-Umgebung wird beim Schließen beendet, eine laufende Aufnahme wird vorher noch gespeichert, wenn das noch geht.': closes,
  'Den Roboterarm hält danach niemand mehr.': closes,
  'Steht er unter Strom, können sich seine Motoren jederzeit abschalten, dann fällt er.': letGo,
  'Fass ihn erst an, wenn EduBotics beendet ist: Halte ihn dann fest oder lege ihn ab, keine Hand darunter.': closes,
  'Aus dieser Lage würde er nach hinten zum Kameraturm fallen: Bring ihn vorher auf der Startseite nach vorne oder halte ihn fest, sobald EduBotics beendet ist.': (w) => closes(w) && back(w),
  'Trotzdem schließen': closes,
  Abbrechen: always,
  '(the arm falls on the tower)': back,
  // „Roboter aktivieren", held back
  'Der Arm liegt so, dass er beim Aktivieren dem Kameraturm zu nahe käme.': (w) => w.way === 'refused' && w.arm !== 'limp',
  "Lockere ihn, lege ihn nach vorne und setze ihn wieder fest – dann geht's los.": (w) => w.way === 'refused' && w.arm !== 'limp',
  'Ob der Arm beim Aktivieren am Kameraturm vorbeikommt, lässt sich gerade nicht prüfen.': (w) => w.way === 'unjudgeable' && w.arm !== 'limp',
  'Prüfe sein USB-Kabel und sein Netzteil.': (w) => w.way === 'unjudgeable',
  'Hilft das nicht, lockere ihn, lege ihn nach vorne und setze ihn wieder fest.': (w) => w.way === 'unjudgeable' && w.arm !== 'limp',
  'Halte den Arm mit einer Hand – gleich wird er weich.': (w) => w.arm === 'about to be freed',
  'Der Arm ist jetzt weich.': (w) => w.arm === 'limp',
  'Lege ihn nach vorne und halte ihn dort – dann drücke „Arm festsetzen".': (w) => w.arm === 'limp',
  'Arm lockern': (w) => w.arm === 'stiff',
  'Ich halte ihn': (w) => w.arm === 'about to be freed',
  'Arm festsetzen': (w) => w.arm === 'limp',
};

const shown = new Set();

describe('every sentence about the arm and the camera tower is true where it stands', () => {
  afterEach(cleanup);

  it.each(WORLDS.map((world) => [JSON.stringify(world), world]))('%s', async (_name, world) => {
    const said = await sentencesOf(world);
    expect(said.length).toBeGreaterThan(2);
    said.forEach((sentence) => shown.add(sentence));
    expect({
      withoutACondition: said.filter((sentence) => !(sentence in TRUE_WHEN)),
      notTrueHere: said.filter((sentence) => TRUE_WHEN[sentence]?.(world) === false),
      keptFromTheStudent: back(world) && !/nach hinten zum Kameraturm/.test(said.join(' ')),
    }).toEqual({ withoutACondition: [], notTrueHere: [], keptFromTheStudent: false });
  });

  it('and every condition belongs to one that is shown', () => {
    expect(Object.keys(TRUE_WHEN).filter((sentence) => !shown.has(sentence))).toEqual([]);
  });

  it('a question that stands there follows the robot\'s word', () => {
    const at = (fall) => <TowerStopDialog open profile="v1_studio" station towerState={fall && { glide: 'clear', fall }} onCancel={nothing} onConfirm={nothing} />;
    const { rerender } = render(at(null));
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Wohin, weiß EduBotics gerade nicht.');
    rerender(at('back'));
    expect(screen.getByRole('alertdialog')).toHaveTextContent('nach hinten zum Kameraturm');
    expect(screen.getByRole('alertdialog')).not.toHaveTextContent('Wohin');
    rerender(at('forward'));
    expect(screen.getByRole('alertdialog')).not.toHaveTextContent(/Wohin|Kameraturm/);
  });
});
