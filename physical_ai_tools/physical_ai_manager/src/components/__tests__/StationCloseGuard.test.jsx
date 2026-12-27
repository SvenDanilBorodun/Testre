// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The X of the native app's window (spec C, C4-12, RC-8). The host raises the
// event and reads from it whether somebody took it; everything else is the
// page's: which question is true for the arm, and the one request that ends the
// environment. The station's answers are the recorded ones
// (pages/__tests__/stationAnswers.fixtures.json).

import React from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { configureStore } from '@reduxjs/toolkit';
import { Provider } from 'react-redux';

import StationCloseGuard, { CLOSE_DE } from '../StationCloseGuard';
import { STATION_ARM_DE, STATION_ARM_TITLE_DE } from '../ArmFalls/armFallsCopy';
import { STATION_DE } from '../System/stationModel';
import ANSWERS from '../../pages/__tests__/stationAnswers.fixtures.json';

let mockPi;
vi.mock('../../utils/piMode', async () => {
  const actual = await vi.importActual('../../utils/piMode');
  return { ...actual, __esModule: true, usePiMode: () => mockPi };
});
vi.mock('../../utils/rosConnectionManager', () => ({
  __esModule: true,
  default: { getConnection: vi.fn(() => Promise.resolve({ isConnected: true })) },
}));
const mockTopics = [];
vi.mock('roslib', () => ({
  __esModule: true,
  default: {
    Topic: function TopicMock(opts) {
      this.opts = opts;
      this.subscribe = (cb) => { this.cb = cb; };
      this.unsubscribe = () => { this.unsubscribed = true; };
      mockTopics.push(this);
    },
  },
}));

const statusOf = (name, changes = {}) => {
  const { body } = ANSWERS[`status: ${name}`];
  return { ...body, ...changes, arm: { ...body.arm, ...changes.arm }, kit: { ...body.kit, ...changes.kit } };
};
const LIMP = { torqued: false };
const HELD = { torqued: true };
const UNKNOWN = { torqued: null };

let status; // what the station answers when it is asked now; null: nothing
let posts; // the bodies of POST /host/close
let answers; // what each of them is answered: {status, body}, 'nothing' or 'pending'
let finish; // ends the pending one

function open({ known = status, reachable = true } = {}) {
  mockPi = {
    stationMode: true, systemHost: true, piMode: false, agentStatus: known, agentReachable: reachable,
    refreshAgentStatus: vi.fn(async () => status),
  };
  const store = configureStore({ reducer: { ros: () => ({ rosbridgeUrl: 'ws://127.0.0.1:29184/rosbridge' }) } });
  const page = () => <Provider store={store}><button type="button">Seite</button><StationCloseGuard /></Provider>;
  const { rerender } = render(page());
  return { again: () => rerender(page()) };
}

/** The host's press: whether the page has taken it. */
async function press() {
  const event = new CustomEvent('edubotics:close-requested', { cancelable: true });
  await act(async () => { window.dispatchEvent(event); });
  return event.defaultPrevented;
}
async function driverSays(fall) {
  const heard = () => mockTopics.find((topic) => topic.opts.name === '/edubotics/tower_state' && topic.cb && !topic.unsubscribed);
  await waitFor(() => expect(heard()).toBeTruthy());
  await act(async () => { heard().cb({ data: JSON.stringify({ v: 1, glide: 'clear', fall, part: null, gen: 1 }) }); });
}
const dialog = () => screen.queryByRole('alertdialog');
const settled = () => act(async () => { await Promise.resolve(); });
const click = async (name) => { userEvent.click(screen.getByRole('button', { name })); await settled(); };

beforeEach(() => {
  status = statusOf('follower only', { arm: LIMP });
  posts = [];
  answers = [];
  mockTopics.length = 0;
  global.fetch = vi.fn((url, options) => {
    expect([url, options.method, options.headers['Content-Type']]).toEqual(['/api/system/host/close', 'POST', 'application/json']);
    posts.push(JSON.parse(options.body));
    const answer = answers.shift() ?? { status: 200, body: { ok: true } };
    if (answer === 'nothing') return Promise.reject(new TypeError('Failed to fetch'));
    if (answer === 'pending') {
      return new Promise((resolve, reject) => {
        finish = resolve;
        options.signal.addEventListener('abort', () => reject(options.signal.reason));
      });
    }
    return Promise.resolve({ ok: answer.status < 400, status: answer.status, json: async () => answer.body });
  });
});

describe('what is asked before the app closes', () => {
  const { running } = CLOSE_DE;
  it.each([
    ['no arm', UNKNOWN], // „es wurde keiner gefunden": there is none that could fall
    ["today's product", UNKNOWN],
    ['follower only', LIMP],
    ['starting', LIMP],
    ['up, no leader', LIMP],
    // The robot is another account's: this app never held its arm, and closing it changes nothing there.
    ['kit in use', UNKNOWN],
    ['kit in use', HELD],
  ])('%s, the arm %o: nothing', async (name, arm) => {
    status = statusOf(name, { arm, scene_camera_profile: 'legacy' });
    open();
    expect(await press()).toBe(true);
    expect(dialog()).toBeNull();
    expect(posts).toEqual([{}]);
    expect(screen.getByTestId('station-closing')).toBeInTheDocument();
  });

  it.each([
    ['follower only', UNKNOWN, STATION_ARM_DE],
    ['follower only', HELD, STATION_ARM_DE],
    ['after a stop', UNKNOWN, STATION_ARM_DE],
    ['starting', UNKNOWN, running],
    ['up, no leader', UNKNOWN, running],
    ['up, torqued, proxy', HELD, running],
    ['stopping', HELD, running],
    ['comes back', UNKNOWN, running],
    ['stuck', HELD, running],
  ])('%s, the arm %o: %s', async (name, arm, question) => {
    status = statusOf(name, { arm, scene_camera_profile: 'legacy' });
    open();
    expect(await press()).toBe(true);
    expect(dialog()).toHaveTextContent(STATION_ARM_TITLE_DE);
    expect(dialog()).toHaveTextContent(question);
    expect(posts).toEqual([]);
    expect(screen.getByRole('button', { name: 'Abbrechen' })).toHaveFocus();
    await click('Trotzdem schließen');
    expect(posts).toEqual([{}]);
    expect(screen.getByTestId('station-closing')).toHaveTextContent(CLOSE_DE.closing);
  });

  it('is decided by what the station says now, not by what it said a quarter of a minute ago', async () => {
    status = statusOf('up, torqued, proxy', { arm: HELD, scene_camera_profile: 'legacy' });
    open({ known: statusOf('follower only', { arm: LIMP }) });
    await press();
    expect(dialog()).toHaveTextContent(running);
    expect(posts).toEqual([]);
  });

  it('a station that says nothing now: the arm counts as held', async () => {
    const known = statusOf('follower only', { arm: LIMP });
    status = null;
    open({ known });
    expect(await press()).toBe(true);
    expect(dialog()).toHaveTextContent(running);
  });

  describe('under the camera tower', () => {
    const tower = (arm = HELD) => statusOf('up, torqued, proxy', { arm, robot_type: 'v1_studio', scene_camera_profile: 'tower_v1' });
    it('an arm that would fall back: the question says so, beside what it says of every arm', async () => {
      status = tower();
      open();
      await driverSays('back');
      await press();
      expect(dialog()).toHaveTextContent(`${running} ${CLOSE_DE.back}`);
      expect(document.querySelector('[data-tower-hint="fall"]')).not.toBeNull(); // eslint-disable-line testing-library/no-node-access
      await click(CLOSE_DE.anyway);
      expect(posts).toEqual([{}]);
    });

    it.each([['forward'], ['unknown'], [null]])('the robot says %j: no word of the tower', async (fall) => {
      status = tower();
      open();
      if (fall) await driverSays(fall);
      await press();
      expect(dialog()).toHaveTextContent(running);
      expect(dialog()).not.toHaveTextContent(/Kameraturm/);
      await driverSays('back');                                        // while the question stands there
      expect(dialog()).toHaveTextContent(CLOSE_DE.back);
    });

    it('a limp one falls nowhere', async () => {
      status = tower(LIMP);
      open();
      await driverSays('back');
      await press();
      expect(dialog()).toBeNull();
      expect(posts).toEqual([{}]);
    });
  });
});

describe('the X more than once', () => {
  it('„Abbrechen“ and Escape change nothing, and the next X asks again', async () => {
    status = statusOf('up, torqued, proxy', { arm: HELD, scene_camera_profile: 'legacy' });
    open();
    screen.getByRole('button', { name: 'Seite' }).focus();
    await press();
    await click('Abbrechen');
    expect(dialog()).toBeNull();
    expect(screen.getByRole('button', { name: 'Seite' })).toHaveFocus();
    await press();
    userEvent.keyboard('{esc}');
    expect(dialog()).toBeNull();
    await press();
    expect(dialog()).not.toBeNull();
    expect(posts).toEqual([]);
  });

  it('on the question it is no answer to it', async () => {
    status = statusOf('up, torqued, proxy', { arm: HELD, scene_camera_profile: 'legacy' });
    open();
    await press();
    expect(await press()).toBe(true);
    expect(await press()).toBe(true);
    expect(screen.getAllByRole('alertdialog')).toHaveLength(1);
    expect(posts).toEqual([]);
  });

  it('while the environment ends it is taken and sends nothing more', async () => {
    answers = ['pending'];
    open();
    await press();
    expect(screen.getByTestId('station-closing')).toHaveTextContent(CLOSE_DE.closing);
    expect(await press()).toBe(true);
    expect(posts).toEqual([{}]);
    await act(async () => { finish({ ok: true, status: 200, json: async () => ({ ok: true }) }); });
    expect(screen.getByTestId('station-closing')).toBeInTheDocument(); // until the host takes the window away
    expect(await press()).toBe(true);
    expect(posts).toEqual([{}]);
  });

  it('two at once before the station has answered are one question', async () => {
    status = statusOf('up, torqued, proxy', { arm: HELD, scene_camera_profile: 'legacy' });
    open();
    await act(async () => {
      window.dispatchEvent(new CustomEvent('edubotics:close-requested', { cancelable: true }));
      window.dispatchEvent(new CustomEvent('edubotics:close-requested', { cancelable: true }));
    });
    expect(screen.getAllByRole('alertdialog')).toHaveLength(1);
    expect(mockPi.refreshAgentStatus).toHaveBeenCalledTimes(1);
  });
});

describe('a station that does not end', () => {
  const stuck = { status: 500, body: ANSWERS['stop: stuck'].body };
  it('says why, and closes on the student\'s word', async () => {
    answers = [stuck];
    open();
    await press();
    expect(dialog()).toHaveTextContent(stuck.body.message);
    expect(screen.queryByTestId('station-closing')).toBeNull();
    await click('Trotzdem schließen');
    expect(posts).toEqual([{}, { force: true }]);
    expect(screen.getByTestId('station-closing')).toBeInTheDocument();
  });

  it('or stays, and the next X begins anew', async () => {
    answers = [stuck];
    open();
    await press();
    await click('Abbrechen');
    expect(dialog()).toBeNull();
    await press();
    expect(posts).toEqual([{}, {}]);
  });

  it('a request nobody answers', async () => {
    answers = ['nothing'];
    open();
    await press();
    expect(dialog()).toHaveTextContent(STATION_DE.unreachable);
  });

  it('one that hangs is not waited for longer than the student was told', async () => {
    const bound = new AbortController();
    const timeout = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(bound.signal);
    answers = ['pending'];
    open();
    await press();
    expect(screen.getByTestId('station-closing')).toHaveTextContent('bis zu drei Minuten');
    expect(timeout).toHaveBeenCalledWith(3 * 60 * 1000);
    await act(async () => { bound.abort(new DOMException('', 'TimeoutError')); });
    expect(dialog()).toHaveTextContent(STATION_DE.unreachable);
    timeout.mockRestore();
  });

  it('an answer without words', async () => {
    answers = [{ status: 502, body: null }];
    open();
    await press();
    expect(dialog()).toHaveTextContent(CLOSE_DE.refused);
  });
});

describe('what the page leaves to the host', () => {
  it('a station that is known to be silent: it does not take the X, whatever is on the screen', async () => {
    status = statusOf('up, torqued, proxy', { arm: HELD, scene_camera_profile: 'legacy' });
    const { again } = open();
    await press();
    expect(dialog()).not.toBeNull();
    mockPi = { ...mockPi, agentReachable: false };
    again();
    expect(await press()).toBe(false);
    expect(dialog()).toBeNull();
    expect(posts).toEqual([]);
  });

  it('also while the environment ends', async () => {
    answers = ['pending'];
    const { again } = open();
    await press();
    mockPi = { ...mockPi, agentReachable: false };
    again();
    expect(await press()).toBe(false);
    expect(screen.getByTestId('station-closing')).toBeInTheDocument();
  });

  it('before the station\'s first answer the page takes it and asks', async () => {
    status = statusOf('up, torqued, proxy', { arm: HELD, scene_camera_profile: 'legacy' });
    open({ known: null, reachable: null });
    expect(await press()).toBe(true);
    expect(dialog()).toHaveTextContent(CLOSE_DE.running);
  });

  it('a page without the guard takes nothing', async () => {
    const { unmount } = render(<i />);
    unmount();
    expect(await press()).toBe(false);
  });
});

it('keys do not reach the page while the app closes', async () => {
  const heard = vi.fn();
  window.addEventListener('keydown', heard);
  answers = ['pending'];
  open();
  await press();
  userEvent.keyboard(' a');
  userEvent.tab();
  window.removeEventListener('keydown', heard);
  expect(heard).not.toHaveBeenCalled();
  expect(screen.getByTestId('station-closing')).toHaveFocus();
});
