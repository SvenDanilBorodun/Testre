/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The leader's switch in the native app's window (spec C, C5-02, RC-13): the press is announced and counted down, because it
// moves the arm; the overlay lasts exactly as long as the station says; a refusal is read, not flashed. And the other hosts'
// switch is what it was, held to a snapshot the component before this one wrote (LeaderToggle.hosts.test.jsx).

import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import toast from 'react-hot-toast';
import LeaderToggle from '../LeaderToggle';
import useRsBridgeStatus from '../../../hooks/useRsBridgeStatus';
import { COUNTDOWN_S, STATION_LEADER_DE as DE } from '../StationLeaderToggle';

const HOLD_STILL = 'Bitte den Leader-Arm ruhig halten und noch einmal „Leader verbinden“ drücken.';
const FOLLOWS = 'Der Roboter ist aktiv. Der Follower-Arm folgt jetzt dem Leader-Arm.';

vi.mock('react-hot-toast', () => {
  const t = vi.fn();
  t.success = vi.fn();
  t.error = vi.fn();
  return { __esModule: true, default: t };
});
const redux = vi.hoisted(() => ({ state: {} }));
vi.mock('react-redux', () => ({ __esModule: true, useSelector: (sel) => sel(redux.state) }));
vi.mock('../../../utils/piMode', async (importOriginal) => ({
  ...(await importOriginal()),
  usePiMode: () => ({ piMode: false, stationMode: true, systemHost: true, piModeResolved: true }),
}));

/** A station: `status` is what it says, `press` answers a POST once the test lets it. */
let station;
function newStation(status) {
  station = { status: { follower_only: true, ready: true, busy: false, has_leader: true, message: '', ...status }, posts: [], open: [] };
  global.fetch = vi.fn((url, options = {}) => {
    const answers = (code, body) => ({ ok: code === 200, status: code, json: () => Promise.resolve(body) });
    if (options.method !== 'POST') return station.silent ? Promise.reject(new Error('no answer')) : Promise.resolve(answers(200, { ...station.status }));
    station.posts.push(url);
    return new Promise((resolve) => { station.open.push((code, body) => resolve(answers(code, body))); });
  });
}
const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });
const seconds = (n) => act(async () => { await vi.advanceTimersByTimeAsync(n * 1000); });
const button = (name) => screen.queryByRole('button', { name });
const answers = (code, body) => act(async () => {
  station.open.shift()(code, body);
  await vi.advanceTimersByTimeAsync(0);
});

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  redux.state = { tasks: { taskStatus: { phase: 0, capabilities: { has_leader: true } } } };
});
afterEach(() => vi.useRealTimers());

async function opens(status) {
  newStation(status);
  const view = render(<LeaderToggle isActive />);
  await settle();
  return view;
}

describe('„Leader verbinden" moves the arm, so it is announced', () => {
  it('names the glide, counts down, and then presses once', async () => {
    await opens();
    fireEvent.click(button(DE.on));
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Der Follower-Arm fährt gleich langsam in die Stellung des Leader-Arms.');
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Halte den Leader-Arm ruhig und halte Abstand zum Follower.');
    for (let left = COUNTDOWN_S; left > 0; left -= 1) {
      expect(screen.getByRole('timer')).toHaveTextContent(left === 1 ? 'Start in 1 Sekunde' : `Start in ${left} Sekunden`);
      expect(station.posts).toEqual([]);
      await seconds(1);
    }
    expect(station.posts).toEqual(['/api/system/roboter-studio/leader-enable']);
    await seconds(3);
    expect(station.posts).toHaveLength(1);
  });

  it('„Abbrechen" sends nothing, then and later', async () => {
    await opens();
    fireEvent.click(button(DE.on));
    await seconds(2);
    fireEvent.click(button(DE.cancel));
    await seconds(60);
    expect(station.posts).toEqual([]);
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('the focus is on what moves nothing', async () => {
    await opens();
    fireEvent.click(button(DE.on));
    expect(button(DE.cancel)).toHaveFocus();
  });

  it('a recording that begins under the countdown ends it', async () => {
    const view = await opens();
    fireEvent.click(button(DE.on));
    redux.state = { tasks: { taskStatus: { phase: 1, running: true, capabilities: { has_leader: true } } } };
    view.rerender(<LeaderToggle isActive />);
    await seconds(60);
    expect(station.posts).toEqual([]);
  });
});

describe('the overlay is the station\'s', () => {
  it('goes the moment the arm follows, with no second of the page\'s own, and sends nobody to the Startseite', async () => {
    await opens();
    fireEvent.click(button(DE.on));
    fireEvent.click(button(DE.go));
    await settle();
    station.status = { ...station.status, busy: true, message: 'Der Follower-Arm gleicht sich an den Leader-Arm an …' };
    await seconds(1);
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Der Follower-Arm gleicht sich an den Leader-Arm an …');
    station.status = { ...station.status, message: 'Bitte den Leader-Arm ruhig halten.' };
    await seconds(1);
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Bitte den Leader-Arm ruhig halten.');
    station.status = { ...station.status, busy: false, follower_only: false, message: '' };
    await answers(200, { ok: true, message: FOLLOWS });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(button(DE.off)).toBeInTheDocument();
    expect(toast.success.mock.calls).toEqual([[FOLLOWS]]);
    expect(toast.mock.calls).toEqual([]);
  });

  it('a page loaded in the middle of it shows it as well, and it ends without a press of its own', async () => {
    await opens({ busy: true, message: 'Der Follower-Arm gleicht sich an den Leader-Arm an …' });
    expect(screen.getByRole('alertdialog')).toHaveTextContent('gleicht sich an den Leader-Arm an');
    station.status = { ...station.status, busy: false, follower_only: false };
    await seconds(1);
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(button(DE.off)).toBeInTheDocument();
  });

  it('a refusal stays in the station\'s words until it is read', async () => {
    await opens();
    fireEvent.click(button(DE.on));
    fireEvent.click(button(DE.go));
    await settle();
    await answers(409, { ok: false, message: HOLD_STILL });
    await seconds(60);
    expect(screen.getByRole('alertdialog')).toHaveTextContent(HOLD_STILL);
    fireEvent.click(button(DE.close));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(button(DE.on)).toBeEnabled();
  });

  it('„Stopp" is on the screen while the arm is on its way, and the start it ended is no fault', async () => {
    await opens();
    fireEvent.click(button(DE.on));
    fireEvent.click(button(DE.go));
    await settle();
    fireEvent.click(button(DE.stop));
    await settle();
    expect(station.posts).toEqual(['/api/system/roboter-studio/leader-enable', '/api/system/roboter-studio/leader-disable']);
    await answers(409, { ok: false, message: 'Der Arm wurde inzwischen angehalten.' });
    await answers(200, { ok: true, message: 'Der Leader-Arm ist abgeschaltet.' });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(toast.success.mock.calls).toEqual([['Der Leader-Arm ist abgeschaltet.']]);
  });

  it('„Stopp" has the keyboard, and a station that misses a question takes it from nobody', async () => {
    await opens();
    fireEvent.click(button(DE.on));
    fireEvent.click(button(DE.go));
    await settle();
    expect(button(DE.stop)).toHaveFocus();
    station.silent = true;
    await seconds(3);
    expect(button(DE.stop)).toHaveFocus();
    fireEvent.click(button(DE.stop));
    expect(station.posts.at(-1)).toBe('/api/system/roboter-studio/leader-disable');
  });

  it('seen from another window it is not lost with one question either', async () => {
    await opens({ busy: true, message: 'Unterwegs' });
    expect(button(DE.stop)).toBeInTheDocument();
    station.silent = true;
    await seconds(2);
    expect(button(DE.stop)).toBeInTheDocument();
  });

  it('why there was no start is said also when the leader is gone by then', async () => {
    await opens();
    fireEvent.click(button(DE.on));
    fireEvent.click(button(DE.go));
    await settle();
    station.status = { ...station.status, has_leader: false };
    await answers(409, { ok: false, message: 'Der Leader-Arm antwortet nicht mehr.' });
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Der Leader-Arm antwortet nicht mehr.');
    expect(button(DE.on)).toBeNull();
    fireEvent.click(button(DE.close));
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('a leader that goes under the countdown ends it', async () => {
    await opens();
    fireEvent.click(button(DE.on));
    station.status = { ...station.status, has_leader: false };
    await seconds(8);
    fireEvent.click(button(DE.close) ?? document.body);
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('a stop nobody has seen the arm obey is said, and stays', async () => {
    await opens({ follower_only: false });
    fireEvent.click(button(DE.off));
    await settle();
    await answers(409, { ok: false, message: 'Der Roboterarm hat das Abschalten noch nicht bestätigt. Bitte halte Abstand.' });
    await seconds(30);
    expect(screen.getByRole('alertdialog')).toHaveTextContent('noch nicht bestätigt');
    expect(screen.getByRole('alertdialog')).not.toHaveTextContent(DE.refused);
  });
});

describe('„Leader abschalten" lets the arm hold', () => {
  it('asks nothing and says nothing of a fall, for the arm does not fall here', async () => {
    const { container } = await opens({ follower_only: false });
    expect(container.textContent).not.toMatch(/fällt|festhalten|startet neu/);
    fireEvent.click(button(DE.off));
    await settle();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(station.posts).toEqual(['/api/system/roboter-studio/leader-disable']);
  });

  it('whoever else asks hears of it at once: a program may start then', async () => {
    newStation({ follower_only: false });
    const Run = () => <p data-testid="run">{useRsBridgeStatus().leaderOn ? 'gesperrt' : 'frei'}</p>;
    render(<><Run /><LeaderToggle isActive /></>);
    await settle();
    expect(screen.getByTestId('run')).toHaveTextContent('gesperrt');
    fireEvent.click(button(DE.off));
    await settle();
    station.status = { ...station.status, follower_only: true };
    await answers(200, { ok: true, message: 'Der Leader-Arm ist abgeschaltet.' });
    await settle();
    expect(screen.getByTestId('run')).toHaveTextContent('frei');
  });
});

describe('when there is no switch', () => {
  it.each([
    ['a kit without a leader', { has_leader: false }],
    ['an environment that is not up', { ready: false }],
  ])('%s', async (_what, status) => {
    const { container } = await opens(status);
    expect(container).toBeEmptyDOMElement();
  });

  it('a leader that is plugged in later has one, without a new start', async () => {
    const { container } = await opens({ has_leader: false });
    station.status = { ...station.status, has_leader: true };
    await seconds(8);
    expect(container).not.toBeEmptyDOMElement();
    expect(button(DE.on)).toBeEnabled();
  });

  it.each([
    ['a recording between two takes', { phase: 2, running: true }],
    ['a take', { phase: 3, running: true }],
    ['a cloud run that loads', { phase: 10, running: false }],
  ])('%s holds it', async (_what, taskStatus) => {
    redux.state = { tasks: { taskStatus: { ...taskStatus, capabilities: { has_leader: true } } } };
    await opens();
    expect(button(DE.on)).toBeDisabled();
  });
});
