// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The System tab of the native app (spec C, C4-08b, RC-6): the page the Orange Pi
// has, in the words of a Windows PC and over what the station says about itself.
// Its answers are recorded from the real station (its front, supervisor and kit
// with stand-in children); the Pi's page is held to its snapshot, which was
// written by the page as it was before station mode existed.

import fs from 'node:fs';
import path from 'node:path';
import React from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import SystemPage, { MAINTENANCE_ONLY_DE } from '../SystemPage';
import { resetPiAuthForTests, setPiAccessToken, startPiAuth } from '../../features/piAuth/piAuth';
import { ENVIRONMENT_DE, STATION_DE } from '../../components/System/stationModel';
import {
  ARM_FALLS_CANCEL_DE, STATION_ARM_DE, STATION_ARM_TITLE_DE, STATION_RESET_DE,
} from '../../components/ArmFalls/armFallsCopy';
import { STATION_STOP_UNKNOWN_DE } from '../../components/TowerHint/towerHintCopy';
import ANSWERS from './stationAnswers.fixtures.json';
import CALIBRATIONS from './stationCalibrations.fixtures.json';

let mockPi;
vi.mock('../../utils/piMode', () => ({ __esModule: true, usePiMode: () => mockPi }));
const mockToast = vi.hoisted(() => { const t = vi.fn(); t.success = vi.fn(); t.error = vi.fn(); return t; });
vi.mock('react-hot-toast', () => ({ __esModule: true, default: mockToast }));

const statusOf = (name) => structuredClone(ANSWERS[`status: ${name}`].body);
const FOLLOWER_ONLY = 'Follower erkannt, kein Leader';
const WITHOUT_LEADER =
  'Ohne Leader-Arm funktionieren Programme, Steuern und Cloud-Inferenz. Zum Aufnehmen brauchst du einen Leader-Arm.';
const FOLLOWER_FIRST = 'Bitte zuerst den Follower-Arm verbinden (oder Cloud-Modus wählen).';

let answers;                    // {'POST /scan-arms': a recorded answer's name, a [status, body], or a promise of one}
function mount(status, more = {}) {
  mockPi = {
    piMode: false, stationMode: true, systemHost: true, piModeResolved: true, agentReachable: true, agentStatus: status,
    refreshAgentStatus: vi.fn(() => Promise.resolve(null)), ...more,
  };
  return render(<SystemPage />);
}
/** Over a station that answers what it knows when it is asked again. */
const begin = (status) => {
  const view = mount(status);
  mockPi.refreshAgentStatus.mockImplementation(async () => mockPi.agentStatus);
  return view;
};
const become = (view, status) => { mockPi = { ...mockPi, agentStatus: status }; view.rerender(<SystemPage />); };
const button = (name) => screen.getByRole('button', { name });
const settled = () => act(async () => { await Promise.resolve(); });
const press = async (name) => { fireEvent.click(button(name)); await settled(); };
const sent = (route) => global.fetch.mock.calls.filter(([url, options]) => url === `/api/system${route}` && options.method === 'POST')
  .map(([, options]) => JSON.parse(options.body ?? 'null'));
// eslint-disable-next-line testing-library/no-node-access -- a card has no role of its own
const card = (title) => screen.getByRole('heading', { name: title }).closest('section');
const refusal = () => screen.queryByRole('alert');

beforeEach(() => {
  mockToast.mockClear();
  mockToast.success.mockClear();
  mockToast.error.mockClear();
  answers = {};
  global.fetch = vi.fn(async (url, { method = 'GET' } = {}) => {
    const route = String(url).replace('/api/system', '').split('?')[0];
    const given = await answers[`${method} ${route}`];
    const [code, body] = typeof given === 'string' ? [ANSWERS[given].status, ANSWERS[given].body] : given ?? [200, { ok: true }];
    return { ok: code < 400, status: code, json: async () => body };
  });
});

// ── the words of the host ────────────────────────────────────────────────────

describe('the page per host and zone', () => {
  const PI = {
    lan_ip: '192.168.1.7', hostname: 'edubotics-07', agent_ready: true, agent_version: '2.41.13', system_files_stale: true,
    system_files_version: '2.41.0', manager_up: true, robot_tier_up: false,
    container_status: { open_manipulator: 'exited', physical_ai_server: 'exited', physical_ai_manager: 'running' },
    arms_identified: { leader: '/dev/serial/by-id/l', follower: '/dev/serial/by-id/f', both: true }, robot_type: 'omx_full',
    robot_profiles: [
      { id: 'omx_full', display_de: 'OMX – Voll', scan_requires_leader: true, camera_roles: ['gripper', 'scene'] },
      { id: 'v1_studio', display_de: 'V1 – Roboter Studio', scan_requires_leader: false, camera_roles: ['scene'] },
    ],
    hardware_ready: true, cameras: [], follower_only: false, images: { age_days: null }, scene_camera_profile: 'legacy',
    scene_camera_hint: 'Hinweis zur Kamera.',
  };

  it.each([['as its agent answers', PI], ['with the word for it', { ...PI, host_kind: 'pi' }]])('an Orange Pi, %s', (_, status) => {
    const { container } = mount(status, { piMode: true, stationMode: false });
    expect(container.innerHTML).toMatchSnapshot('orange pi');
  });

  it('an Orange Pi with everything open, each piece of text by itself', async () => {
    // Serialised HTML joins neighbouring pieces of text; a browser places each by itself (N1 of the first check).
    answers['POST /scan-arms'] = [409, { ok: false, message: 'Der Agent sagt Nein.' }];
    const { container } = mount(PI, { piMode: true, stationMode: false });
    await press('Arme scannen');
    await press('Daten zurücksetzen');
    expect(container).toMatchSnapshot('orange pi, first question');
    await press('Fortfahren');
    expect(container).toMatchSnapshot('orange pi, last question');
  });

  it.each([['local', false], ['lan', true]])('a Windows PC, zone %s', (zone, piMode) => {
    const { container } = mount({ ...statusOf('both arms'), zone }, { piMode, stationMode: !piMode });
    expect(container).toMatchSnapshot();
  });

  it('a Windows PC before its station has answered is no Orange Pi either, and claims nothing', () => {
    const view = mount(null, { agentReachable: null });
    expect(screen.getByText('Windows-PC')).toBeInTheDocument();
    expect(screen.queryByText('Orange Pi')).toBeNull();
    expect(document.body.textContent).not.toMatch(/antwortet|gestoppt|läuft\./);
    mockPi = { ...mockPi, agentReachable: false };
    view.rerender(<SystemPage />);
    expect(screen.getByRole('status')).toHaveTextContent(STATION_DE.silent);
  });
});

describe('what is not said on a Windows PC', () => {
  it('no label on a device, no Linux groups, no setup code, no container images, no Pi', async () => {
    answers['POST /scan-arms'] = 'scan: no arm';
    mount({ ...statusOf('no arm'), system_files_stale: true });
    await press('Arme verbinden');
    await press('Daten zurücksetzen');
    await press('Fortfahren');
    for (const words of [/Etikett/, /\.local/, /dialout|video/, /Einrichtungscode/, /Container|Registry/, /\bPi\b/, /Agent/, /Noch nie/]) {
      expect(document.body.textContent).not.toMatch(words);
    }
    expect(screen.getByText('USB-Kabel und 12-V-Netzteil des Follower-Arms prüfen.')).toBeInTheDocument();
    expect(within(card('Daten zurücksetzen')).getByText(/alle EduBotics-Daten dieses Windows-Kontos\. Danach müssen die Kameras/)).toBeInTheDocument();
    expect(within(card('Aktualisierung')).getByText('Version 3.1.0')).toBeInTheDocument();
  });

  it('one robot type is no choice, two would be', () => {
    const view = mount(statusOf('both arms'));
    expect(screen.queryByLabelText('Robotertyp')).toBeNull();
    const two = statusOf('both arms');
    two.robot_profiles.push({ ...two.robot_profiles[0], id: 'v2', display_de: 'V2' });
    become(view, two);
    expect(screen.getByLabelText('Robotertyp')).toBeInTheDocument();
    expect(document.body.textContent).toContain('an diesem PC angeschlossen');
  });

  it.each([['managed', STATION_DE.managed], ['self', STATION_DE.unmanaged], [undefined, STATION_DE.unmanaged], [7, STATION_DE.unmanaged]])(
    'an update is offered by nothing here, and never as an image: update_mode %s', (mode, says) => {
      mount({ ...statusOf('both arms'), update_mode: mode });
      expect(within(card('Aktualisierung')).getByText(says)).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Jetzt aktualisieren' })).toBeNull();
    });
});

// ── the arms (owner R6) ──────────────────────────────────────────────────────

describe('the arms', () => {
  const arms = () => card(/Schritt A/);

  it('a kit without a leader is whole: the pill, its line, no fault, and „Umgebung starten“', () => {
    mount(statusOf('follower only'));
    expect(within(arms()).getByText(FOLLOWER_ONLY)).toHaveClass('eb-pill--success');
    expect(within(arms()).getByText(WITHOUT_LEADER)).toBeInTheDocument();
    expect(arms().textContent).not.toMatch(/nicht gefunden|prüfen/);
    expect(button('Umgebung starten')).toBeEnabled();
    expect(document.body.textContent).not.toMatch(/beide Arme/i);
  });

  it('both arms', () => {
    mount(statusOf('both arms'));
    expect(within(arms()).getByText('Beide Arme erkannt')).toHaveClass('eb-pill--success');
    expect(within(arms()).getByText('COM7')).toBeInTheDocument();
    expect(within(arms()).getByText('COM9')).toBeInTheDocument();
    expect(arms().textContent).not.toContain(WITHOUT_LEADER);
  });

  it('no arm: the arm link\'s own sentence, and both lines say what comes first', () => {
    const status = statusOf('no arm');
    mount(status);
    expect(within(arms()).getByText('Nicht erkannt')).toHaveClass('eb-pill--neutral');
    expect(within(arms()).getByText(status.arm.follower.message)).toBeInTheDocument();
    expect(button('Umgebung starten')).toBeDisabled();
    expect(button('Umgebung starten')).toHaveAttribute('title', FOLLOWER_FIRST);
    expect(screen.getByText(FOLLOWER_FIRST)).toBeInTheDocument();
    expect(arms().textContent).not.toContain(WITHOUT_LEADER);
  });

  it('no leader is no fault, whatever sentence comes with it', () => {
    const status = statusOf('follower only');
    status.arm.leader.message = 'Der Leader-Arm wurde nicht gefunden. Bitte sein USB-Kabel und sein eigenes 6-V-Netzteil (runder Stecker) prüfen.';
    mount(status);
    expect(arms().textContent).not.toContain('nicht gefunden');
    expect(within(arms()).getByText(WITHOUT_LEADER)).toBeInTheDocument();
  });

  // Said to whoever plugs one in, for as long as none works: beside a V1 without a leader that is for ever.
  it.each([['no arm', 1], ['follower only', 1], ['both arms', 0]])(
    '%s: which supply is the leader\'s is said until one works', (name, times) => {
      mount(statusOf(name));
      expect(within(arms()).queryAllByText(STATION_DE.leaderSupply)).toHaveLength(times);
      expect(document.body.textContent.split('6-V-Netzteil (runder Stecker)')).toHaveLength(times + 1);
    });

  const SWAPPED = 'Leader- und Follower-Arm sind vertauscht angeschlossen. Bitte zuerst den Follower-Arm festhalten.';
  const swapped = (follower, leader) => {
    const status = statusOf('no arm');
    status.arm.follower = { state: 'absent', code: follower, message: SWAPPED };
    status.arm.leader = { state: 'absent', code: leader, message: leader === 'leader_absent' ? '' : SWAPPED };
    return status;
  };

  it.each([['leader_on_follower_bus', 'follower_on_leader_port'], ['leader_ids_present', 'leader_absent']])(
    'swapped arms (%s, %s): once, in red, and the start says what comes first', async (follower, leader) => {
      answers['POST /scan-arms'] = [409, { ok: false, message: SWAPPED }];
      mount(swapped(follower, leader));
      expect(within(arms()).getByRole('alert')).toHaveTextContent(SWAPPED);
      expect(document.body.textContent.split(SWAPPED)).toHaveLength(2);
      // At rest nobody looks again by himself: whoever has put it right must not take right plugs out for this box.
      expect(within(arms()).getByRole('alert')).toHaveTextContent('„Arme verbinden“ klicken');
      expect(button('Umgebung starten')).toHaveAttribute('title', STATION_DE.swappedFirst);
      await press('Arme verbinden');
      if (screen.queryByRole('alertdialog')) await press('Trotzdem verbinden');
      expect(sent('/scan-arms')).toHaveLength(1);
      expect(within(arms()).getByRole('alert')).toHaveTextContent(SWAPPED);
      expect(within(arms()).getByRole('alert')).toHaveTextContent('„Arme verbinden“ klicken');
      expect(document.body.textContent.split(SWAPPED)).toHaveLength(2);
    });

  it('swapped arms while the environment runs: the board looks again by itself, and the button would be refused', () => {
    mount({ ...swapped('leader_ids_present', 'leader_absent'), environment: 'up', robot_tier_up: true });
    expect(within(arms()).getByRole('alert').textContent).toBe(SWAPPED);
  });

  // Plugged in, with a port, and not usable: nothing on the page may be built on the first (N3, N4 of the first check).
  it.each([['is another arm', 'leader_fingerprint', 'COM9'], ['has no name for its port', 'leader_torqued', null]])(
    'a leader that %s is no leader to record with, and says why', (_, code, port) => {
      const status = statusOf('up, no leader');
      status.arms_identified = { follower: 'COM7', leader: port, both: port !== null };
      status.arm.leader = { state: 'fault', code, message: 'An der Leader-Buchse steckt ein anderer Arm.' };
      mount(status);
      expect(within(arms()).getByText('Follower erkannt, Leader nicht bereit')).toHaveClass('eb-pill--success');
      expect(within(arms()).getByText(status.arm.leader.message)).toBeInTheDocument();
      expect(within(arms()).getByText(WITHOUT_LEADER)).toBeInTheDocument();
      expect(document.body.textContent).not.toMatch(/Beide Arme|wechsle zur Aufnahme/);
    });

  it.each([['not set up', 'provision_fault', 'COM7'], ['newer than the app', 'app_too_old', 'COM7'],
    ['of a code nobody knows', 'something_new', null]])(
    'a follower that is %s: its own sentence, where the start is as well, and no word on cables', async (_, code, port) => {
      const status = statusOf('no arm');
      const says = 'Eine Zeile.\nNoch eine.';
      status.arms_identified.follower = port;
      status.arm.follower = { state: 'absent', code, message: says };
      answers['POST /scan-arms'] = [409, { ok: false, message: says }];
      mount(status);
      expect(within(arms()).getByText('Nicht bereit')).toHaveClass('eb-pill--neutral');
      expect(within(arms()).getByText(/Eine Zeile\.\s*Noch eine\./)).toHaveClass('whitespace-pre-line');
      expect(button('Umgebung starten')).toHaveAttribute('title', says);
      expect(within(card('Roboter-Umgebung')).getByText(/Noch eine\./)).toBeInTheDocument();
      expect(document.body.textContent).not.toMatch(/Bitte zuerst den Follower-Arm|Ohne Leader-Arm/);
      if (screen.queryByRole('alertdialog')) await press(ARM_FALLS_CANCEL_DE);
      await press('Arme verbinden');
      if (screen.queryByRole('alertdialog')) await press('Trotzdem verbinden');
      expect(refusal()).toHaveTextContent('Noch eine.');
      expect(screen.queryByText('Hilfe bei Problemen')).toBeNull();
    });

  it('an arm that is known without a name of its port is known all the same', () => {
    const status = statusOf('follower only');
    status.arms_identified = { leader: null, follower: null, both: false };
    mount(status);
    expect(within(arms()).getByText(FOLLOWER_ONLY)).toBeInTheDocument();
    expect(within(arms()).getByText('erkannt')).toBeInTheDocument();
  });

  it('while the arms are looked for, the page says so instead of asking for it', () => {
    const status = { ...statusOf('no arm'), environment: 'looking' };
    status.arm.follower = { state: 'absent', code: 'not_asked', message: 'Bitte zuerst den Follower-Arm verbinden: „Arme verbinden“ klicken.' };
    mount(status);
    expect(within(arms()).getByText(STATION_DE.looking)).toBeInTheDocument();
    expect(arms().textContent).not.toContain('klicken');
  });

  it('„Arme verbinden“ sends the Pi\'s request, „Vollständig neu suchen“ with its force', async () => {
    answers['POST /scan-arms'] = 'scan: follower only';
    mount(statusOf('no arm'));
    await press('Arme verbinden');
    await press('Vollständig neu suchen');
    expect(sent('/scan-arms')).toEqual([{}, { force: true }]);
    expect(mockToast.success).toHaveBeenCalledWith(ANSWERS['scan: follower only'].body.message);
  });
});

// ── a refusal is read as long as it takes ────────────────────────────────────

describe('a refusal of the station', () => {
  const LONG = 'Der Name des Ordners für die Daten dieses Windows-Kontos ist zu lang: „C:\\Users\\ein.sehr.langer.name\\AppData“. '
    + 'Windows könnte darin keine Aufnahme speichern. Bitte die IT bitten, in Windows lange Pfade einzuschalten.';

  it.each([
    ['Arme verbinden', 'POST /scan-arms', /Schritt A/],
    ['Kameras suchen', 'GET /cameras/scan', /Schritt B/],
    ['Umgebung starten', 'POST /environment/start', 'Roboter-Umgebung'],
    ['Stoppen', 'POST /environment/stop', 'Roboter-Umgebung'],
    ['Netzwerk prüfen', 'GET /netzwerk-check', 'Netzwerk-Check'],
  ])('to „%s“ stands whole in its own card until the next press, and in no toast', async (name, request, title) => {
    answers[request] = [409, { ok: false, message: LONG }];
    mount({ ...statusOf('follower only'), robot_tier_up: name === 'Stoppen', environment: name === 'Stoppen' ? 'up' : 'down', robot_type: 'x' });
    await press(name);
    expect(within(card(title)).getByRole('alert')).toHaveTextContent(LONG);
    expect(mockToast.error).not.toHaveBeenCalled();
    vi.useFakeTimers();
    act(() => { vi.advanceTimersByTime(600000); });
    vi.useRealTimers();
    expect(refusal()).toHaveTextContent(LONG);
    answers[request] = new Promise(() => {});
    await press(name);
    expect(refusal()).toBeNull();
  });

  it('to the tower camera, to the cameras\' places and to a reset too', async () => {
    answers['GET /cameras/scan'] = 'cameras: scan';
    answers['POST /cameras/roles'] = [409, { ok: false, message: LONG }];
    answers['POST /scene-camera-profile'] = 'tower: no scene camera';
    answers['POST /factory-reset'] = [409, { ok: false, message: LONG }];
    begin(statusOf('follower only'));
    await press('Kameras suchen');
    await press('Zuordnung speichern');
    expect(within(card(/Schritt B/)).getByRole('alert')).toHaveTextContent(LONG);
    fireEvent.click(screen.getByRole('checkbox', { name: /Turm-Kamera/ }));
    expect(refusal()).toBeNull();
    await waitFor(() => expect(refusal()).toHaveTextContent(ANSWERS['tower: no scene camera'].body.message));
    await press('Daten zurücksetzen');
    await press('Fortfahren');
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'zurücksetzen' } });
    fireEvent.click(button('Endgültig löschen'));
    expect(refusal()).toBeNull();
    await settled();
    expect(within(card('Daten zurücksetzen')).getByRole('alert')).toHaveTextContent(LONG);
    fireEvent.click(button('Zuordnung speichern'));
    expect(refusal()).toBeNull();
    await settled();
    expect(mockToast.error).not.toHaveBeenCalled();
  });

  it('a station that does not answer is said in the same place', async () => {
    global.fetch = vi.fn(() => Promise.reject(new TypeError('Failed to fetch')));
    mount(statusOf('follower only'));
    for (const name of ['Arme verbinden', 'Kameras suchen', 'Umgebung starten', 'Netzwerk prüfen']) {
      await press(name); // eslint-disable-line no-await-in-loop
      expect(refusal()).toHaveTextContent(STATION_DE.unreachable);
    }
  });

  it('that is no sentence breaks nothing', async () => {
    answers['POST /environment/start'] = [500, { ok: false, message: { text: 'x' } }];
    mount(statusOf('follower only'));
    await press('Umgebung starten');
    expect(refusal()).toHaveTextContent(STATION_DE.unreachable);
  });

  it('the sentence of a scan is not said twice, and the help is for an arm that is not found', async () => {
    const status = statusOf('no arm');
    answers['POST /scan-arms'] = 'scan: no arm';
    const view = mount(status);
    await press('Arme verbinden');
    expect(screen.getAllByText(status.arm.follower.message)).toHaveLength(1);
    expect(screen.getByText('Hilfe bei Problemen')).toBeInTheDocument();
    answers['POST /scan-arms'] = 'scan: kit in use';
    become(view, statusOf('kit in use'));
    await press('Arme verbinden');
    expect(screen.queryByText('Hilfe bei Problemen')).toBeNull();
  });

  it('an answer without a text breaks nothing either', async () => {
    for (const [name, request] of [['Umgebung starten', 'POST /environment/start'], ['Arme verbinden', 'POST /scan-arms']]) {
      answers[request] = [200, { ok: true, message: { text: 'x' } }];
      const view = mount(statusOf('follower only'));
      await press(name); // eslint-disable-line no-await-in-loop
      view.unmount();
    }
    expect(mockToast.success.mock.calls.map(([text]) => text)).toEqual(['Roboter-Umgebung gestartet.', 'Roboterarm erkannt.']);
  });

  it('of a start that takes long goes once the environment runs', async () => {
    answers['POST /environment/start'] = [500, { ok: false, message: 'Der Start dauert ungewöhnlich lange und läuft weiter.' }];
    const view = mount(statusOf('follower only'));
    await press('Umgebung starten');
    become(view, statusOf('starting'));
    expect(refusal()).toHaveTextContent(/läuft weiter/);
    become(view, statusOf('up, no leader'));
    expect(refusal()).toBeNull();
  });
});

// ── how something ended is the station's to say, not this page's ───────────────

describe('how it ended', () => {
  const CRASHED = statusOf('three crashes, twelve minutes ago');
  const MANY = statusOf('cancelled, tower refused, reset left something');
  const STUCK = statusOf('stuck');
  const env = () => card('Roboter-Umgebung');

  it('stands in the card for whoever opens the page, with its age, whoever clicked and wherever', async () => {
    const view = mount(CRASHED);
    expect(env()).toHaveTextContent(`Vor 12 Minuten: ${CRASHED.last_end.message}`);
    view.unmount();                                                     // another tab, a reload, a second window
    mount(CRASHED);
    expect(within(env()).getByRole('alert')).toHaveTextContent(CRASHED.last_end.message);
    for (const name of ['Netzwerk prüfen', 'Kameras suchen', 'Stoppen']) {
      await press(name); // eslint-disable-line no-await-in-loop
      expect(within(env()).getByRole('alert')).toHaveTextContent(CRASHED.last_end.message);
    }
  });

  it('goes with the next start, from the click on, and with the station\'s word', async () => {
    answers['POST /environment/start'] = new Promise(() => {});
    const view = mount({ ...CRASHED, arm: { ...CRASHED.arm, torqued: false } });
    await press('Umgebung starten');
    expect(within(env()).queryByRole('alert')).toBeNull();
    become(view, statusOf('up, no leader'));
    expect(within(env()).queryByRole('alert')).toBeNull();
  });

  it.each([[0, ''], [59, ''], [60, 'Vor einer Minute: '], [3599, 'Vor 59 Minuten: '], [3600, 'Vor einer Stunde: '], [9000, 'Vor 2 Stunden: '],
    [undefined, ''], ['alt', ''], [-5, '']])('%s s old: „%s“', (age, before) => {
    mount({ ...CRASHED, last_end: { ...CRASHED.last_end, age_s: age } });
    const said = within(env()).getByRole('alert');                     // the age is no news every minute
    expect(said.textContent).toBe(CRASHED.last_end.message);
    // eslint-disable-next-line testing-library/no-node-access -- the sentence as it is read
    expect(said.parentElement.textContent).toBe(before + CRASHED.last_end.message);
  });

  it('a start that somebody cancelled is no fault, and is not said twice', async () => {
    let refuse;
    answers['POST /environment/start'] = new Promise((resolve) => { refuse = resolve; });
    const view = mount(statusOf('follower only'), { refreshAgentStatus: async () => MANY });
    await press('Umgebung starten');
    become(view, { ...MANY, last_reset: null });
    await act(async () => { refuse([ANSWERS['start: cancelled'].status, ANSWERS['start: cancelled'].body]); });
    expect(screen.getAllByText(MANY.last_end.message)).toHaveLength(1);
    expect(screen.getByText(MANY.last_end.message)).toHaveAttribute('role', 'status');
    expect(refusal()).toBeNull();
  });

  it.each([
    ['a start', 'Umgebung starten', 'POST /environment/start', 'start: three crashes', CRASHED, CRASHED.last_end.message],
    ['a stop', 'Stoppen', 'POST /environment/stop', 'stop: stuck', STUCK, STUCK.arm.warning],
  ])('%s that ended in what the station says keeps no copy here', async (_, name, request, answer, after, message) => {
    answers[request] = answer;
    const before = name === 'Stoppen' ? { ...statusOf('up, no leader'), robot_type: 'x' } : statusOf('follower only');
    const view = mount(before, { refreshAgentStatus: async () => after });
    expect(ANSWERS[answer].body.message).toBe(message);
    await press(name);
    await settled();
    become(view, { ...after, last_end: null });                          // another window started it again
    expect(refusal()).toBeNull();
  });

  it('a refusal that is no end is said here: „Ein anderer Vorgang läuft gerade“', async () => {
    answers['POST /environment/start'] = [503, { ok: false, message: 'Ein anderer Vorgang läuft gerade.' }];
    mount({ ...CRASHED, arm: { ...CRASHED.arm, torqued: false } }, { refreshAgentStatus: async () => CRASHED });
    await press('Umgebung starten');
    await settled();
    expect(screen.getAllByRole('alert').map((box) => box.textContent)).toContain('Ein anderer Vorgang läuft gerade.');
  });

  it('of a reset that left something, and why the tower\'s switch is off', () => {
    const view = mount(MANY);
    expect(within(card('Daten zurücksetzen')).getByRole('alert')).toHaveTextContent(MANY.last_reset.message);
    expect(screen.getByTestId('scene-camera-hint')).toHaveTextContent(MANY.scene_camera_hint);
    become(view, { ...MANY, last_reset: { ok: true, message: 'Gelöscht.', age_s: 300 } });
    expect(card('Daten zurücksetzen')).toHaveTextContent('Vor 5 Minuten: Gelöscht.');
    expect(within(card('Daten zurücksetzen')).getByRole('status')).toHaveTextContent('Gelöscht.');
    expect(within(card('Daten zurücksetzen')).queryByRole('alert')).toBeNull();
  });

  it('nor how a reset ended', async () => {
    answers['POST /factory-reset'] = 'reset: something is left';
    const view = mount(statusOf('follower only'), { refreshAgentStatus: async () => MANY });
    await press('Daten zurücksetzen');
    await press('Fortfahren');
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'zurücksetzen' } });
    fireEvent.click(button('Endgültig löschen'));
    await settled();
    become(view, { ...MANY, last_end: null, scene_camera_hint: null });
    await settled();
    expect(ANSWERS['reset: something is left'].body.message).toBe(MANY.last_reset.message);
    expect(screen.getAllByText(MANY.last_reset.message)).toHaveLength(1);
  });

  it('and the tower\'s own refusal is not said twice', async () => {
    answers['POST /scene-camera-profile'] = 'tower: refused';
    const view = mount(statusOf('both arms'), { refreshAgentStatus: async () => MANY });
    fireEvent.click(screen.getByRole('checkbox', { name: /Turm-Kamera/ }));
    await settled();
    become(view, { ...MANY, last_end: null, last_reset: null });
    await settled();
    expect(screen.getAllByText(MANY.scene_camera_hint)).toHaveLength(1);
  });
});

// ── the camera on the wrist (spec C, C5-01) ──────────────────────────────────

describe('the switch of the wrist\'s camera', () => {
  const wrist = () => screen.queryByRole('checkbox', { name: /Handgelenk-Kamera/ });
  const off = () => statusOf('both arms');
  const on = () => {
    const status = { ...off(), wrist_camera: true };
    status.robot_profiles[0].camera_roles = ['scene', 'gripper'];
    return status;
  };
  const roles = () => within(screen.getAllByRole('combobox')[0]).getAllByRole('option').map((option) => option.textContent);

  it('shows what the kit has, and the role comes and goes with it', async () => {
    answers['GET /cameras/scan'] = 'cameras: scan';
    answers['POST /wrist-camera'] = [200, { ok: true, wrist_camera: true, message: 'Handgelenk-Kamera eingeschaltet.' }];
    const view = begin(off());
    await press('Kameras suchen');
    expect(wrist()).not.toBeChecked();
    expect(roles()).toEqual(['— Rolle —', 'Szene']);
    fireEvent.click(wrist());
    await settled();
    expect(sent('/wrist-camera')).toEqual([{ enabled: true }]);
    expect(mockToast.success).toHaveBeenCalledWith('Handgelenk-Kamera eingeschaltet.');
    become(view, on());
    expect(wrist()).toBeChecked();
    expect(roles()).toEqual(['— Rolle —', 'Greifer', 'Szene']);
  });

  it('a refusal stands in the card, and the switch shows what is stored', async () => {
    const says = 'Bitte zuerst die Umgebung stoppen.';
    answers['POST /wrist-camera'] = [409, { ok: false, message: says }];
    begin(on());
    fireEvent.click(wrist());
    await settled();
    expect(refusal()).toHaveTextContent(says);
    expect(wrist()).toBeChecked();
  });

  it('is frozen for a student who signed in from another device, like the tower\'s', async () => {
    const said = { ok: true, auth: 1, claimed: true, session: true, role: 'student', expires_in: 900, pi_id: 'q8V0f2Lr3nC1sZtA9xY7wB' };
    setPiAccessToken('jwt-s');
    startPiAuth({ fetch: vi.fn(async () => ({ ok: true, status: 200, json: async () => said })), cloudApiUrl: 'https://cloud.test' });
    try {
      mount({ ...on(), zone: 'lan' }, { piMode: true, stationMode: false });
      await waitFor(() => expect(wrist()).toBeDisabled());
      expect(wrist()).toBeChecked();
      expect(wrist()).toHaveAttribute('title', MAINTENANCE_ONLY_DE);
    } finally {
      resetPiAuthForTests();
    }
  });

  it('an older station does not name it, and then there is none', () => {
    const { wrist_camera: _, ...older } = off();
    mount(older);
    expect(wrist()).toBeNull();
    expect(screen.getByRole('checkbox', { name: /Turm-Kamera/ })).toBeInTheDocument();
  });
});

// ── a station that does not answer ───────────────────────────────────────────

describe('„Leader prüfen“', () => {
  const HOLDER = /Lege den Leader-Arm in seine Halterung und drücke dann „Leader prüfen“\./;
  const up = (leader = {}) => {
    const status = statusOf('both arms');
    return { ...status, robot_tier_up: true, environment: 'up', arm: { ...status.arm, leader: { ...status.arm.leader, ...leader } } };
  };

  it('asks the station once, and says that the leader is right', async () => {
    answers['POST /leader/check'] = [200, { ok: true, message: 'Der Leader-Arm ist richtig eingestellt.' }];
    begin(up());
    expect(within(card(/Schritt A/)).getByText(HOLDER)).toBeInTheDocument();
    await press('Leader prüfen');
    expect(sent('/leader/check')).toHaveLength(1);
    expect(mockToast.success).toHaveBeenCalledWith('Der Leader-Arm ist richtig eingestellt.');
    expect(refusal()).toBeNull();
  });

  it('what is wrong stands in the arms\' card until the next press', async () => {
    const wrong = 'Der Leader-Arm weicht an Gelenk 2 um 12 Grad ab. Bitte wende dich an deine Lehrkraft.';
    answers['POST /leader/check'] = [409, { ok: false, message: wrong }];
    begin(up());
    await press('Leader prüfen');
    expect(within(card(/Schritt A/)).getByRole('alert')).toHaveTextContent(wrong);
    answers['POST /leader/check'] = new Promise(() => {});
    await press('Leader prüfen');
    expect(refusal()).toBeNull();
    expect(button('Wird geprüft …')).toBeDisabled();
  });

  it('a leader whose servos are not right is looked at again here, and its sentence is not said twice', async () => {
    const torqued = 'Ein Servo des Leader-Arms ist bestromt.';
    answers['POST /leader/check'] = [409, { ok: false, message: torqued }];
    begin(up({ code: 'leader_torqued', message: torqued }));
    await press('Leader prüfen');
    expect(within(card(/Schritt A/)).getAllByText(torqued)).toHaveLength(1);
  });

  it('needs the environment, and a leader', () => {
    const view = mount({ ...up(), robot_tier_up: false, environment: 'down' });
    expect(button('Leader prüfen')).toBeDisabled();
    expect(within(card(/Schritt A/)).getByText(/Dafür muss die Umgebung laufen\./)).toBeInTheDocument();
    view.unmount();
    mount(statusOf('follower only'));
    expect(screen.queryByRole('button', { name: 'Leader prüfen' })).toBeNull();
  });
});

describe('while the station is silent', () => {
  const env = () => card('Roboter-Umgebung');
  const silent = (name) => mount(statusOf(name), { agentReachable: false });

  it.each([['up, torqued, proxy'], ['starting'], ['follower only']])('the page claims no state, last seen: %s', (name) => {
    silent(name);
    const word = within(env()).getByText('keine Antwort');
    // eslint-disable-next-line testing-library/no-node-access -- the light beside the word has no text
    expect(word.parentElement.querySelector('.su-led')).toHaveClass('su-led--off');
    expect(env().textContent).not.toMatch(/Umgebung läuft\.|gestoppt|startet|zur Aufnahme/i);
    expect(within(card(/Schritt A/)).getByText('Unbekannt')).toHaveClass('eb-pill--neutral');
    expect(screen.getByText(STATION_DE.silent)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/versucht es/);
  });

  it('„Stoppen“ stays open over what ran, and a second start stays shut', () => {
    silent('up, torqued, proxy');
    expect(button('Stoppen')).toBeEnabled();
    expect(button('Umgebung starten')).toBeDisabled();
  });
});

describe('a refusal of the Pi\'s agent', () => {
  const says = async (request, name) => {
    answers[request] = [409, { ok: false, message: 'Der Agent sagt Nein.' }];
    mount({ ...statusOf('both arms'), host_kind: undefined, arm: undefined }, { piMode: true, stationMode: false });
    await press(name);
    expect(refusal()).toBeNull();
    return mockToast.error.mock.calls.map(([text]) => text);
  };

  it('is the toast it has always been, with its own words for a camera scan and a network check', async () => {
    expect(await says('POST /scan-arms', 'Arm scannen')).toEqual(['Der Agent sagt Nein.']);
  });
  it.each([['GET /cameras/scan', 'Kameras suchen', 'Kameras konnten nicht gesucht werden.'],
    ['GET /netzwerk-check', 'Netzwerk prüfen', 'Netzwerk-Check fehlgeschlagen.']])('%s', async (request, name, text) => {
    expect(await says(request, name)).toEqual([text]);
  });

  it('is said of a start also when „Stoppen“ was pressed meanwhile', async () => {
    let refuse;
    answers['POST /environment/start'] = new Promise((resolve) => { refuse = resolve; });
    mount({ ...statusOf('both arms'), host_kind: undefined, arm: undefined }, { piMode: true, stationMode: false });
    fireEvent.click(screen.getByRole('checkbox', { name: /Cloud-Modus/ }));
    await press('Umgebung starten');
    await press('Stoppen');
    await act(async () => { refuse([503, { ok: false, message: 'Der Agent sagt Nein.' }]); });
    expect(mockToast.error).toHaveBeenCalledWith('Der Agent sagt Nein.');
  });
});

// ── what the environment is doing just now ───────────────────────────────────

describe('the environment', () => {
  const env = () => card('Roboter-Umgebung');

  it('the page knows every phase the station has', () => {
    const source = fs.readFileSync(
      path.resolve(__dirname, '../../../../../native/engine/edubotics_station/supervisor.py'), 'utf8');
    const [, names] = /DOWN, LOOKING, [A-Z, ]+ = \(\s*([^)]+)\)/.exec(source);
    expect(Object.keys(ENVIRONMENT_DE).sort()).toEqual(names.match(/[a-z]+/g).sort());
  });

  it.each([
    ['preparing', 'startet', /vorbereitet/], ['starting', 'startet', /zwei Minuten/], ['stopping', 'stoppt', /beendet/],
    ['ending', 'stoppt', /beendet/], ['waiting', 'startet neu', /unerwartet beendet/], ['leaving', 'gestoppt', /EduBotics wird gerade beendet/],
  ])('%s: „%s“, a line that says so, no second start and a way to stop it', (phase, word, line) => {
    mount({ ...statusOf('starting'), environment: phase });
    expect(within(env()).getByText(word)).toBeInTheDocument();
    expect(within(env()).getByText(line)).toBeInTheDocument();
    expect(within(env()).getAllByRole('button')[0]).toBeDisabled();
    expect(button('Stoppen')).toBeEnabled();
  });

  it('from the click on, before the station\'s next word', async () => {
    answers['POST /environment/start'] = new Promise(() => {});
    const view = mount(statusOf('follower only'));
    await press('Umgebung starten');
    expect(within(env()).getByText('startet')).toBeInTheDocument();
    expect(within(env()).getByText(ENVIRONMENT_DE.preparing.line)).toBeInTheDocument();
    expect(button('Wird gestartet …')).toBeDisabled();
    fireEvent.click(button('Wird gestartet …'));
    expect(sent('/environment/start')).toEqual([{ cloud_only: false }]);
    become(view, statusOf('starting'));
    expect(within(env()).getByText(ENVIRONMENT_DE.starting.line)).toBeInTheDocument();
  });

  it('and after a reload in the middle, when no click is known', () => {
    mount(statusOf('starting'));
    expect(button('Wird gestartet …')).toBeDisabled();
  });

  it('the keyboard goes on where the state is said, not at the page\'s top', async () => {
    answers['POST /environment/start'] = new Promise(() => {});
    mount(statusOf('follower only'));
    button('Umgebung starten').focus();
    await press('Umgebung starten');
    expect(within(env()).getByText(ENVIRONMENT_DE.preparing.line)).toHaveFocus();
  });

  it('„Stoppen“ too', async () => {
    answers['POST /environment/stop'] = new Promise(() => {});
    mount({ ...statusOf('up, no leader'), robot_type: 'x' });
    await press('Stoppen');
    expect(within(env()).getByText('stoppt')).toBeInTheDocument();
    expect(button('Wird gestoppt …')).toBeDisabled();
  });

  it('runs: the Aufnahme is named to whoever can record', () => {
    const view = mount(statusOf('up, torqued, proxy'));
    expect(within(env()).getByText('läuft')).toBeInTheDocument();
    expect(env().textContent).toContain('Zum Aufnehmen wechsle zur Aufnahme.');
    become(view, statusOf('up, no leader'));
    expect(env().textContent).not.toContain('Zum Aufnehmen');
  });

  it.each(['dreaming', undefined, 7, null, ['up']])('a phase nobody knows (%s) promises nothing', (phase) => {
    const view = mount({ ...statusOf('follower only'), environment: phase });
    expect(within(env()).getByText('gestoppt')).toBeInTheDocument();
    expect(button('Umgebung starten')).toBeEnabled();
    become(view, { ...statusOf('up, no leader'), environment: phase });
    expect(within(env()).getByText('läuft')).toBeInTheDocument();
    expect(button('Umgebung starten')).toBeDisabled();
  });

  it('the school\'s proxy: every line of the last look-up, until the next one', () => {
    const status = statusOf('up, torqued, proxy');
    expect(status.proxy_notes).toHaveLength(2);
    const view = mount(status);
    status.proxy_notes.forEach((line) => expect(within(env()).getByText(line)).toBeInTheDocument());
    become(view, { ...status, proxy_notes: [] });
    expect(env().textContent).not.toContain('Proxy');
  });

  it('why own programs do not run', () => {
    const why = 'Diese Programme laufen auf diesem PC nicht. Bitte die IT ansprechen.';
    const up = statusOf('up, no leader');
    const runner = (is) => ({ ...up.container_status, code_runner: is });
    const view = mount({ ...statusOf('follower only'), sandbox: { ok: false, message: why } });
    expect(within(env()).getByText(why)).toBeInTheDocument();
    become(view, { ...up, sandbox: { ok: false }, container_status: runner('exited') });
    expect(within(env()).getByText(STATION_DE.sandbox)).toBeInTheDocument();
    // They come with the environment: nothing is wrong while none runs, nor before the first word of a new one.
    for (const status of [statusOf('follower only'), statusOf('starting'), up,
      { ...up, sandbox: { ok: false, message: '' }, container_status: runner('running') }]) {
      become(view, status);
      expect(env().textContent).not.toMatch(/Python/);
    }
  });

  it('„Cloud-Modus“ needs no arm and starts nothing', async () => {
    answers['POST /environment/start'] = [200, { ok: true, cloud_only: true, message: 'Cloud-Modus aktiv.' }];
    mount(statusOf('no arm'));
    fireEvent.click(screen.getByRole('checkbox', { name: /Cloud-Modus/ }));
    await press('Umgebung starten');
    expect(sent('/environment/start')).toEqual([{ cloud_only: true }]);
  });
});

// ── the arm under power ──────────────────────────────────────────────────────

describe('an arm that may be under power', () => {
  const at = (name, torqued, more = {}) => {
    const status = { ...statusOf(name), ...more };
    status.arm.torqued = torqued;
    return status;
  };

  it.each([[true], [null], [undefined], ['yes']])(
    '„Stoppen“ without a running environment, torqued %s: enabled, and again after a refusal', async (torqued) => {
      answers['POST /environment/stop'] = [409, { ok: false, code: 'tier_dead', fall: 'back', message: 'Der Arm steht unter Strom.' }];
      mount(at('follower only', torqued));
      await press('Stoppen');
      expect(refusal()).toHaveTextContent('Der Arm steht unter Strom.');
      expect(button('Stoppen')).toBeEnabled();
    });

  it('„Stoppen“ over a limp arm and no environment has nothing to stop', () => {
    mount(at('follower only', false));
    expect(button('Stoppen')).toBeDisabled();
  });

  describe.each([['Umgebung starten', '/environment/start', { cloud_only: false }, 'Trotzdem starten'],
    ['Arme verbinden', '/scan-arms', {}, 'Trotzdem verbinden']])('„%s“', (name, route, body, anyway) => {
    it.each([[true], [null], [undefined]])('asks first at rest, torqued %s, and claims nothing that is not so', async (torqued) => {
      mount(at('after a stop', torqued));
      await press(name);
      const dialog = screen.getByRole('alertdialog');
      expect(dialog).toHaveAccessibleName(STATION_ARM_TITLE_DE);
      expect(dialog).toHaveAccessibleDescription(STATION_ARM_DE);
      expect(dialog.textContent).not.toMatch(/gestoppt|startet dafür neu/);
      await press(ARM_FALLS_CANCEL_DE);
      expect(sent(route)).toEqual([]);
      await press(name);
      await press(anyway);
      expect(sent(route)).toEqual([body]);
    });

    it('does not ask over an arm that lies limp, nor where no arm is', async () => {
      mount(at('follower only', false, { container_status: { open_manipulator: 'running' } }));
      await press(name);
      expect(screen.queryByRole('alertdialog')).toBeNull();
      expect(sent(route)).toEqual([body]);
    });
  });

  it('„Arme verbinden“ with no arm in sight asks nothing', async () => {
    mount(statusOf('no arm'));
    await press('Arme verbinden');
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('„Arme verbinden“ while the environment runs stops nothing: no question, the station\'s own answer', async () => {
    answers['POST /scan-arms'] = 'scan: while it runs';
    mount(statusOf('up, torqued, proxy'));
    await press('Arme verbinden');
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(refusal()).toHaveTextContent(ANSWERS['scan: while it runs'].body.message);
  });

  it('a reset stops the environment: said while the arm is, or may be, under power', async () => {
    const view = mount(at('up, no leader', true));
    await press('Daten zurücksetzen');
    expect(screen.getByTestId('reset-arm-falls')).toHaveTextContent(STATION_RESET_DE);
    become(view, at('up, no leader', null));
    expect(screen.getByTestId('reset-arm-falls')).toBeInTheDocument();
    become(view, at('up, no leader', false));
    expect(screen.queryByTestId('reset-arm-falls')).toBeNull();
  });

  it('„Stoppen“ under the tower asks in the station\'s words, but not over an arm that lies limp', async () => {
    const tower = { scene_camera_profile: 'tower_v1' };
    const view = mount(at('up, no leader', true, tower));
    await press('Stoppen');
    expect(screen.getByRole('alertdialog')).toHaveTextContent(STATION_STOP_UNKNOWN_DE);
    await press(ARM_FALLS_CANCEL_DE);
    expect(sent('/environment/stop')).toEqual([]);
    become(view, at('up, no leader', false, tower));
    await press('Stoppen');
    expect(global.fetch).toHaveBeenCalledWith('/api/system/environment/stop', expect.anything());
  });
});

// ── the kit ──────────────────────────────────────────────────────────────────

describe('the kit', () => {
  it('another account has the robot: named where the start is, whole in the arm\'s row', () => {
    const status = statusOf('kit in use');
    mount(status);
    const says = status.arm.follower.message;
    expect(says).toContain(status.kit.holder);
    expect(within(card(/Schritt A/)).getByText(says)).toBeInTheDocument();
    expect(within(card('Roboter-Umgebung')).getByText(says)).toBeInTheDocument();
    expect(button('Umgebung starten')).toHaveAttribute('title', says);
    expect(document.body.textContent).not.toContain(FOLLOWER_FIRST);
  });

  it('and still after „Arme verbinden“ came to nothing because of it', () => {
    const status = statusOf('kit in use');
    const says = status.arm.follower.message;
    status.arm.follower = { state: 'absent', code: 'not_asked', message: says };
    mount(status);
    expect(button('Umgebung starten')).toHaveAttribute('title', says);
  });

  it('our own account has it: nothing to say', () => {
    mount(statusOf('starting'));
    expect(document.body.textContent).not.toContain('SCHULE');
  });

  const lineOf = (check) => {
    mount({ ...statusOf('both arms'), kit: { scope: 'machine', holder: null, arm_check: check, untrusted_folders: 0 } });
    return screen.queryByTestId('kit-line');
  };
  const CHECK = { present: true, kind: 'arm_check', created_utc: '2026-12-01T10:00:00Z', account: 'SCHULE\\eva', own: false };
  it.each([
    ['our own', { own: true }, 'Arm-Check vom 01.12.2026 (dein Konto)'],
    ['another\'s', {}, 'Arm-Check vom 01.12.2026, erstellt von SCHULE\\eva'],
    ['nobody says whose', { account: undefined, own: 'ja' }, 'Arm-Check vom 01.12.2026, erstellt von einem unbekannten Konto'],
    ['nobody\'s any more', { account: null, sid_tail: '1001' }, 'Arm-Check vom 01.12.2026, erstellt von einem unbekannten Konto'],
    ['skipped by us', { kind: 'camera_only', own: true }, 'Ohne Arm-Check seit 01.12.2026: nur die Kamera ist eingemessen (dein Konto).'],
    ['skipped by another', { kind: 'camera_only' }, 'Ohne Arm-Check seit 01.12.2026: nur die Kamera ist eingemessen, übersprungen von SCHULE\\eva.'],
    ['skipped by nobody', { kind: 'camera_only', account: null }, 'Ohne Arm-Check seit 01.12.2026: nur die Kamera ist eingemessen, übersprungen von einem unbekannten Konto.'],
    ['of a kind nobody knows', { kind: 'laser' }, 'Für diesen Roboter ist eine Kalibrierung vom 01.12.2026 gespeichert.'],
    ['without a date', { own: true, created_utc: 'gestern' }, 'Arm-Check (dein Konto)'],
  ])('the arm check is %s', (_, more, line) => {
    const shown = lineOf({ ...CHECK, ...more });
    expect(shown).toHaveTextContent(line);
    expect(/amber/.test(shown.className)).toBe(more.kind === 'camera_only');
  });

  // The station's own answers, one for each code of its CALIBRATION_DE (native/tests/test_station_calibration.py writes them
  // and holds them to the station).
  it.each(Object.keys(CALIBRATIONS))('what the station says of the calibration is on the page: %s', (name) => {
    const { code, message, present, kind } = CALIBRATIONS[name];
    const shown = lineOf(CALIBRATIONS[name]);
    // Whose own it is stands in no sentence of the station's: the line stays, and the sentence is a second one.
    const own = kind === 'camera_only' ? 'Ohne Arm-Check seit 24.12.2026: nur die Kamera ist eingemessen (dein Konto).'
      : 'Arm-Check vom 24.12.2026 (dein Konto)';
    const lines = { none: [undefined, ''], own: [own, message] }[code] ?? [message, ''];
    expect([shown?.textContent, screen.queryByTestId('kit-more')?.textContent ?? '']).toEqual(lines);
    expect(/amber/.test(shown?.className ?? '')).toBe(code !== 'none' && (!present || kind === 'camera_only'));
    expect(document.body.textContent).not.toContain('einem unbekannten Konto');
  });

  it('every state in which programs do not start says so, or what to do', () => {
    const none = Object.entries(CALIBRATIONS).filter(([, answer]) => !answer.present && answer.code !== 'none');
    expect(none.map(([name]) => name).sort()).toEqual(
      ['arm_changed', 'behind', 'contract_changed', 'gone', 'missing', 'other_arm', 'shut', 'unfit']);
    for (const [, { message }] of none) expect(message).toMatch(/Bitte |Ein neuer Arm-Check/);
  });

  it.each([[null], [undefined], [{ ...CHECK, present: false }], ['x'], [[]]])('no arm check: no line (%s)', (check) => {
    expect(lineOf(check)).toBeNull();
  });

  it.each([[1, '1 Kalibrier-Ordner auf diesem PC wird nicht verwendet. Bitte die IT ansprechen.'],
    [3, '3 Kalibrier-Ordner auf diesem PC werden nicht verwendet. Bitte die IT ansprechen.'], [0, null], ['2', null], [-1, null]])(
    'folders that are not used: %s', (count, line) => {
      mount({ ...statusOf('both arms'), kit: { untrusted_folders: count } });
      const shown = screen.queryByText(/Kalibrier-Ordner/);
      expect(shown?.textContent ?? null).toBe(line);
      expect(/amber/.test(shown?.className ?? '')).toBe(line !== null);
    });
});

describe('the cameras', () => {
  it('why none opens, in the station\'s words or in a neutral one', () => {
    const status = statusOf('today\'s product');
    const view = mount(status);
    const cameras = () => card(/Schritt B/);
    expect(within(cameras()).getByText(status.capture.message)).toBeInTheDocument();
    become(view, { ...status, capture: { ok: false, code: 'something_new', message: '' } });
    expect(within(cameras()).getByText(STATION_DE.capture)).toBeInTheDocument();
    for (const fine of [{ ok: true, code: '', message: '' }, {}, undefined]) {
      become(view, { ...status, capture: fine });
      expect(within(cameras()).queryByText(STATION_DE.capture)).toBeNull();
    }
  });

  it('a warning about a camera that works is said too, and an answer that says the same is not said twice', async () => {
    const says = 'Die Szenen-Kamera sieht zu wenig Licht. Bitte den Raum heller machen.';
    const status = { ...statusOf('follower only'), capture: { ok: true, code: 'streaming', message: says } };
    answers['GET /cameras/scan'] = [503, { ok: false, message: says }];
    mount(status);
    expect(within(card(/Schritt B/)).getByText(says)).toBeInTheDocument();
    await press('Kameras suchen');
    expect(screen.getAllByText(says)).toHaveLength(1);
    expect(refusal()).toHaveTextContent(says);
    answers['GET /cameras/scan'] = [503, { ok: false, message: 'Etwas anderes.' }];
    await press('Kameras suchen');
    expect(refusal()).toHaveTextContent('Etwas anderes.');
    expect(screen.getByText(says)).toBeInTheDocument();
  });

  it('a role is offered for the kit\'s cameras only', async () => {
    answers['GET /cameras/scan'] = 'cameras: scan';
    begin(statusOf('follower only'));
    await press('Kameras suchen');
    const [first] = screen.getAllByRole('combobox');
    expect(within(first).getAllByRole('option').map((option) => option.textContent)).toEqual(['— Rolle —', 'Szene']);
  });

  // The two windows of a class, a cable in another socket, a camera that was replaced: what the page showed before is old then.
  const TOWER = { path: 'usb-1', name: 'Turm', arrived: '134123456789012345' };
  const WRIST = { path: 'usb-2', name: 'Handgelenk', arrived: '134123456789012346' };
  const lessonOf = (...cameras) => {
    const status = { ...statusOf('follower only'), cameras };
    status.robot_profiles[0].camera_roles = ['scene', 'gripper'];
    return status;
  };
  const list = (...cameras) => { answers['GET /cameras/scan'] = [200, { ok: true, cameras }]; };
  const roleOf = (camera) => screen.getByRole('combobox', { name: `Rolle für ${camera.name}` });
  const give = (camera, role) => fireEvent.change(roleOf(camera), { target: { value: role } });
  const chosen = (camera, role) => ({ path: camera.path, role, arrived: camera.arrived });
  const saved = async () => { await press('Zuordnung speichern'); return sent('/cameras/roles').at(-1).cameras; };

  it('a camera that was moved has its new link, and the old one is not sent again', async () => {
    list(TOWER, WRIST);
    const view = begin(lessonOf({ ...TOWER, role: 'scene' }, { ...WRIST, role: 'gripper' }));
    await press('Kameras suchen');
    expect(roleOf(TOWER)).toHaveValue('scene');
    const moved = { path: 'usb-4', name: 'Turm', arrived: '134123456999999999' };
    list(moved, WRIST);
    mockPi.refreshAgentStatus.mockResolvedValue(lessonOf({ ...moved, role: 'scene' }, { ...WRIST, role: 'gripper' }));
    await press('Kameras suchen');             // the page's own status is from before
    expect(view.container.textContent).not.toContain(TOWER.path);
    expect(roleOf(moved)).toHaveValue('scene');
    expect(await saved()).toEqual([chosen(moved, 'scene'), chosen(WRIST, 'gripper')]);
  });

  it('a camera that was replaced gives its role away', async () => {
    const NEW = { path: 'usb-3', name: 'Neue', arrived: '134123456789012347' };
    list(TOWER, NEW);
    begin(lessonOf({ ...TOWER, role: 'scene' }, { ...WRIST, role: 'gripper' }));
    await press('Kameras suchen');
    give(NEW, 'gripper');
    expect(await saved()).toEqual([chosen(TOWER, 'scene'), chosen(NEW, 'gripper')]);
  });

  it('one that is unplugged just now keeps its role', async () => {
    list(TOWER);
    begin(lessonOf({ ...TOWER, role: 'scene' }, { ...WRIST, role: 'gripper' }));
    await press('Kameras suchen');
    expect(await saved()).toEqual([chosen(TOWER, 'scene'), { path: 'usb-2', role: 'gripper' }]);      // of no list
    give(TOWER, '');
    expect(await saved()).toEqual([{ path: 'usb-2', role: 'gripper' }]);
  });

  it('a list that is looked up anew shows no role the station is not sure of', async () => {
    // Two of one model, swapped: under each link is the other one, and „Szene“ from before would be saved without a look.
    list(TOWER, WRIST);
    begin(lessonOf());
    await press('Kameras suchen');
    give(TOWER, 'scene');
    await saved();
    await press('Kameras suchen');
    expect(roleOf(TOWER)).toHaveValue('');
    expect(await saved()).toEqual([]);
  });

  it('a search whose second half fails is a search that failed: no list, or the one before with its own cameras', async () => {
    list(TOWER);
    begin(lessonOf({ ...TOWER, role: 'scene' }));
    mockPi.refreshAgentStatus.mockResolvedValueOnce(null);
    await press('Kameras suchen');
    expect(screen.queryByRole('combobox')).toBeNull();
    expect(refusal()).toHaveTextContent(STATION_DE.unreachable);
    await press('Kameras suchen');
    list({ ...TOWER, arrived: '134123456999999999' });       // another one of its model, in its socket
    mockPi.refreshAgentStatus.mockResolvedValueOnce(null);
    await press('Kameras suchen');
    expect(refusal()).toHaveTextContent(STATION_DE.unreachable);
    expect(await saved()).toEqual([chosen(TOWER, 'scene')]);                 // the station refuses the one that is gone
  });

  it('while a list is looked up nothing is picked or saved, and while a choice is saved none is looked up', async () => {
    list(TOWER, WRIST);
    begin(lessonOf({ ...TOWER, role: 'gripper' }, { ...WRIST, role: 'scene' }));
    await press('Kameras suchen');
    let answer;
    mockPi.refreshAgentStatus.mockImplementationOnce(() => new Promise((resolve) => { answer = resolve; }));
    await press('Kameras suchen');
    expect(button('Zuordnung speichern')).toBeDisabled();
    for (const box of screen.getAllByRole('combobox')) expect(box).toBeDisabled();
    await act(async () => { answer(mockPi.agentStatus); });
    expect(roleOf(TOWER)).toBeEnabled();
    answers['POST /cameras/roles'] = new Promise((resolve) => { answer = resolve; });
    await press('Zuordnung speichern');
    expect(button('Kameras suchen')).toBeDisabled();
    await act(async () => { answer([200, { ok: true, message: 'x' }]); });
    expect(button('Kameras suchen')).toBeEnabled();
  });

  it('a preview that does not come is no broken picture', async () => {
    answers['GET /cameras/scan'] = 'cameras: scan';
    begin(statusOf('follower only'));
    await press('Kameras suchen');
    fireEvent.click(screen.getAllByRole('button', { name: 'Vorschau' })[0]);
    fireEvent.error(screen.getByAltText('Kameravorschau'));
    expect(screen.queryByAltText('Kameravorschau')).toBeNull();
    expect(screen.getByText(STATION_DE.noPreview)).toBeInTheDocument();
  });
});

// ── the earlier product (C7-05) ──────────────────────────────────────────────

describe('the earlier EduBotics on this PC', () => {
  const there = () => statusOf('the earlier product');
  const notice = () => (screen.queryByRole('heading', { name: STATION_DE.earlierTitle }) ? card(STATION_DE.earlierTitle) : null);

  it('is told of above everything else, in the station\'s words, until „Verstanden“', async () => {
    const view = begin(there());
    const lines = there().legacy_product.message.split('\n');
    expect(lines).toHaveLength(3);
    for (const line of lines) expect(within(notice()).getByText(line)).toBeInTheDocument();
    expect(notice().compareDocumentPosition(card('Modus')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    answers['POST /legacy-product/ack'] = 'earlier product: read';
    mockPi.refreshAgentStatus.mockImplementation(async () => {
      become(view, { ...there(), legacy_product: { ...there().legacy_product, acknowledged: true } });
      return mockPi.agentStatus;
    });
    await press('Verstanden');
    expect(sent('/legacy-product/ack')).toEqual([{}]);
    expect(notice()).toBeNull();
  });

  it('a word the station could not keep: the card stays and says why, and the button takes another press', async () => {
    answers['POST /legacy-product/ack'] = [500, { ok: false, message: 'Eine Datei lässt sich gerade nicht schreiben.' }];
    begin(there());
    await press('Verstanden');
    expect(within(notice()).getByRole('alert')).toHaveTextContent('Eine Datei lässt sich gerade nicht schreiben.');
    expect(button('Verstanden')).toBeEnabled();
    global.fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    await press('Verstanden');
    expect(within(notice()).getByRole('alert')).toHaveTextContent(STATION_DE.unreachable);
  });

  it.each([
    ['none on this PC', { legacy_product: { state: 'absent', acknowledged: false, message: '' } }],
    ['already read', { legacy_product: { state: 'present', acknowledged: true, message: 'Ein Satz.' } }],
    ['a station that does not know the key', { legacy_product: undefined }],
    ['a page of another device, which is not this PC\'s account', { zone: 'lan' }],
  ])('no card: %s', (_, more) => {
    mount({ ...there(), ...more });
    expect(notice()).toBeNull();
    expect(screen.queryByRole('button', { name: 'Verstanden' })).toBeNull();
  });

  it('nobody knows: the station\'s words are shown all the same', () => {
    mount({ ...there(), legacy_product: { state: 'unknown', acknowledged: false, message: 'Falls auf diesem PC …' } });
    expect(notice()).toHaveTextContent('Falls auf diesem PC …');
  });
});

// ── whatever it says ─────────────────────────────────────────────────────────

describe('a status of an older, a newer or a broken station', () => {
  const KEYS = ['last_end', 'last_reset', 'scene_camera_hint', 'arm', 'kit', 'capture', 'sandbox', 'firmware', 'wrist_camera', 'lan_mode', 'environment', 'proxy_notes', 'zone',
    'legacy_product', 'update_mode', 'images', 'arms_identified', 'agent_version', 'robot_profiles', 'container_status', 'phone_supported', 'cameras'];
  const JUNK = [undefined, null, true, false, 0, NaN, -7, '', 'was?', [], [null], [{}], {}, { ok: false }, { ok: 'ja', message: { a: 1 } },
    { follower: null, leader: 7 }, { follower: { code: {}, message: [], state: 1 }, leader: 'x', torqued: {} },
    { code: {}, message: 'Ein Satz.', age_s: 'x', ok: {} }, { code: 'cancelled', message: { a: 1 }, age_s: NaN },
    { warning: { a: 1 } }, { arm_check: { present: true, kind: {}, created_utc: 5, account: {}, own: 'x' }, holder: {}, untrusted_folders: 1.5 }];

  it.each(KEYS)('%s can be anything: the page stands and shows no raw value', (key) => {
    for (const junk of JUNK) {
      const status = statusOf('up, torqued, proxy');
      if (junk === undefined) delete status[key];
      else status[key] = junk;
      const view = mount(status);
      expect(screen.getByRole('heading', { name: 'Roboter-Umgebung' })).toBeInTheDocument();
      expect(document.body.textContent).not.toMatch(/\[object|undefined|NaN|null|Invalid Date/);
      view.unmount();
    }
  });

  it('the answers these tests were given are the ones the station gives today', () => {
    // Whoever adds a key to /status sees it here: it goes into stationAnswers.fixtures.json, and onto the page or not.
    const source = fs.readFileSync(path.resolve(__dirname, '../../../../../native/engine/edubotics_station/system_api.py'), 'utf8');
    const answer = source.slice(source.indexOf('async def _status('), source.indexOf('def _hardware('));
    const keysOf = (value) => (Array.isArray(value) ? value.flatMap(keysOf)
      : value && typeof value === 'object' ? Object.entries(value).flatMap(([key, inner]) => [key, ...keysOf(inner)]) : []);
    const inSource = new Set([...answer.matchAll(/"([a-z_]+)":/g)].map(([, key]) => key));
    const recorded = new Set(keysOf({ ...statusOf('both arms'), cameras: [] }));
    expect([...recorded].sort()).toEqual([...inSource].sort());
    // Without the time of its list the station takes no camera for chosen.
    const listed = source.slice(source.indexOf('async def _cameras_scan('), source.indexOf('async def _ask_capture('));
    const [camera] = ANSWERS['cameras: scan'].body.cameras;
    expect([...listed.matchAll(/"([a-z_]+)": (?:str\()?camera\["\1"\]/g)].map(([, key]) => key)).toEqual(Object.keys(camera));
  });

  it('a station that says nothing but its kind', () => {
    mount({ host_kind: 'windows' });
    expect(button('Umgebung starten')).toBeDisabled();
    expect(button('Arme verbinden')).toBeEnabled();
  });
});
