/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// TeachOverlay — the Vormachen dialog. Most tests drive the overlay's side of
// its contract with the hook (the props it hands useTeachSession, and what it
// renders for a given snapshot) through a controllable hook; the „real hook"
// block wires both together over the actual keyboard path.
//
// Every overlay is ONE focused window (owner decision D1): `kind` 'recording'
// (the default here), 'pose' or 'ziel'.

import React from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import toast from 'react-hot-toast';
import TeachOverlay, {
  teachActionCells, teachListMeta, teachRenameEnabled, teachSlotsLine,
} from '../TeachOverlay';
import { DE, formatDe } from '../../blocks/messages_de';
import { compactTrajectoryPoints } from '../../../../utils/trajectoryCompact';
import { applyCleanup } from '../../../../utils/recordingCleanup';
import * as workflowApi from '../../../../services/workflowApi';
import { renamePlace, renameRecording } from '../../sammlung/assetCommands';
import { TEACH_KIND_LABEL_DE } from '../teachGates';

let mockState;
vi.mock('react-redux', () => ({
  __esModule: true,
  useSelector: (sel) => sel(mockState),
}));

vi.mock('react-hot-toast', () => {
  const t = vi.fn();
  t.success = vi.fn();
  t.error = vi.fn();
  return { __esModule: true, default: t };
});

const mockRos = vi.hoisted(() => ({
  handGuide: vi.fn(), recordControl: vi.fn(), capturePose: vi.fn(), replayMotion: vi.fn(),
}));
vi.mock('../../../../hooks/useRosServiceCaller', () => ({
  __esModule: true,
  useRosServiceCaller: () => mockRos,
}));

vi.mock('../../../../services/workflowApi', () => ({
  __esModule: true,
  createTrajectory: vi.fn(),
  renameTrajectory: vi.fn(),
  deleteTrajectory: vi.fn(),
}));

const mockGlide = vi.hoisted(() => ({ offer: vi.fn(), active: false, after: vi.fn((fn) => fn()) }));
vi.mock('../../HomeGlidePrompt', () => ({
  __esModule: true,
  useHomeGlide: () => ({
    offerHomeGlide: mockGlide.offer,
    homeGlideDialog: null,
    homeGlideActive: mockGlide.active,
    afterHomeGlide: mockGlide.after,
  }),
}));

vi.mock('../teachSounds', () => ({
  __esModule: true,
  createTeachSounds: () => ({ tick() {}, start() {}, stop() {}, capture() {}, dispose() {} }),
}));
vi.mock('../../../../utils/rosConnectionManager', () => ({ __esModule: true, default: { ros: null } }));
// R7: the unavailable-bridge notice names the Windows program or the Pi service.
const mockPi = vi.hoisted(() => ({ piMode: false }));
vi.mock('../../../../utils/piMode', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, usePiMode: () => ({ ...mockPi, piModeResolved: true }) };
});
vi.mock('roslib', () => ({
  __esModule: true,
  default: { Topic: function Topic() { this.subscribe = () => {}; this.unsubscribe = () => {}; } },
}));

// Leader mode renders LeaderActivationGate, whose hook reads s.ros — mocked
// here so no test needs that slice; `status` null = unknown (not blocked).
const mockActivation = vi.hoisted(() => ({ status: null }));
vi.mock('../../../../hooks/useRobotActivation', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    default: () => ({ status: mockActivation.status, activate: vi.fn(), calling: false, error: null }),
  };
});

const mockStore = vi.hoisted(() => ({ add: vi.fn(), getById: vi.fn(), taken: [] }));
vi.mock('../../sammlung/destinationStore', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getDestinationStore: () => mockStore,
    takenDestinationNames: () => mockStore.taken,
  };
});
const mockInsert = vi.hoisted(() => ({ fn: vi.fn() }));
vi.mock('../insertProgram', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, insertProgram: (...args) => mockInsert.fn(...args) };
});
vi.mock('../../sammlung/assetCommands', () => ({
  __esModule: true,
  renamePlace: vi.fn(),
  renameRecording: vi.fn(),
}));

// A controllable hook: with `snapshot` set, the overlay gets that snapshot and
// `actions`; otherwise the REAL useTeachSession runs. Never toggled mid-test.
const mockHook = vi.hoisted(() => ({
  snapshot: null, props: null, namer: null, actions: null, onKeyDown: null,
}));
vi.mock('../useTeachSession', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    default: (props) => {
      mockHook.props = props;
      if (!mockHook.snapshot) return actual.default(props);
      return {
        state: 'fest', countdownLeft: 0, elapsedS: 0, busy: false, take: null, relock: 'none',
        releasedOnce: false, previewNoMotionHint: false,
        ...mockHook.snapshot,
        actions: mockHook.actions,
        onKeyDown: (e) => { if (mockHook.onKeyDown) mockHook.onKeyDown(e); },
        setCaptureNamer: (fn) => { mockHook.namer = fn; },
      };
    },
  };
});

// The time column spans durationS: the kept duration and the review meta are
// derived from the cleaned rows (lead gap ≤ 300 ms, so nothing is trimmed here).
const TAKE = {
  points: [[0.1, 0.2, 0.3, 0.4, 0.5, 0.8, 0], [0.11, 0.21, 0.31, 0.41, 0.51, 0.8, 0.3],
    [0.123456789, 0.2, 0.3, 0.4, 0.5, 0.8, 1.2004]],
  fps: 25, sampleCount: 3, durationS: 1.2, relockOk: true,
};

function makeActions() {
  return {
    space: vi.fn(), toggleFree: vi.fn(), lock: vi.fn(), capturePose: vi.fn(), captureZiel: vi.fn(),
    keep: vi.fn(), again: vi.fn(), discard: vi.fn(), previewOnRobot: vi.fn(), stopPreview: vi.fn(),
    finish: vi.fn(), continueTeaching: vi.fn(), discardStaleLeaderTake: vi.fn(),
  };
}

function baseProps(over = {}) {
  return {
    mode: 'hand', kind: 'recording', onClose: vi.fn(), workspace: { id: 'ws' }, accessToken: 'jwt',
    workflowId: 'wf-1', robotType: 'omx_f', caps: null, heartbeatOk: true,
    rsBridge: { available: true, followerOnly: false, hasLeader: undefined, busy: false, leaderOn: false },
    saveWorkflowNow: vi.fn(), refetchTrajectories: vi.fn(), ...over,
  };
}

function setState({ collision = false, items = [], robotProfile = '' } = {}) {
  mockState = {
    tasks: { collision: { active: collision }, taskStatus: { robotProfile } },
    studioAssets: { trajectories: { workflowId: 'wf-1', status: 'ready', items, error: null, fetchedAt: 1 } },
  };
}

function withSnapshot(snapshot) {
  mockHook.snapshot = snapshot;
  mockHook.actions = makeActions();
  return mockHook.actions;
}

const flush = async () => {
  for (let i = 0; i < 20; i += 1) await Promise.resolve(); // eslint-disable-line no-await-in-loop
};

beforeEach(() => {
  setState();
  mockHook.snapshot = null;
  mockHook.props = null;
  mockHook.namer = null;
  mockHook.actions = null;
  mockHook.onKeyDown = null;
  mockGlide.offer.mockReset();
  // Idle by default: work waiting for the prompt runs at once.
  mockGlide.after.mockReset();
  mockGlide.after.mockImplementation((fn) => fn());
  mockActivation.status = null;
  mockPi.piMode = false;
  delete mockPi.systemHost;
  mockGlide.active = false;
  mockStore.add.mockReset();
  mockStore.getById.mockReset();
  mockStore.taken = [];
  mockInsert.fn.mockReset();
  Object.values(mockRos).forEach((fn) => fn.mockReset());
  workflowApi.createTrajectory.mockReset();
  renamePlace.mockReset();
  renameRecording.mockReset();
  toast.success.mockClear();
  toast.error.mockClear();
});

describe('TeachOverlay — dialog, focus and the CollisionModal', () => {
  test('is a labelled modal dialog that takes focus and gives it back on close', () => {
    withSnapshot({ state: 'fest' });
    const opener = document.createElement('button');
    document.body.appendChild(opener);
    opener.focus();
    const { unmount } = render(<TeachOverlay {...baseProps()} />);
    const dialog = screen.getByRole('dialog');
    expect(dialog.getAttribute('aria-modal')).toBe('true');
    // aria-labelledby resolves to the header title: the window's kind.
    expect(screen.getByRole('dialog', { name: DE.FLY_TEACH_RECORDING })).toBe(dialog);
    expect(screen.getByText(DE.TEACH_MODE_HAND)).toBeInTheDocument();
    expect(dialog).toHaveFocus();
    unmount();
    expect(opener).toHaveFocus();
    opener.remove();
  });

  test('a Tab while focus fell out of the dialog (unmounted or disabled control) comes back inside', () => {
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps()} />);
    const dialog = screen.getByRole('dialog');
    const outside = document.createElement('button');
    document.body.appendChild(outside);
    outside.focus();
    const enabled = () => within(dialog).getAllByRole('button').filter((b) => !b.disabled);
    fireEvent.keyDown(outside, { key: 'Tab' });
    expect(enabled()[0]).toHaveFocus();

    const inside = screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_REC) });
    inside.focus();
    inside.disabled = true;
    fireEvent.keyDown(inside, { key: 'Tab', shiftKey: true });
    const controls = enabled();
    expect(controls[controls.length - 1]).toHaveFocus();
    outside.remove();
  });

  test('only the state line is live; the recording clock is outside the live region', () => {
    withSnapshot({ state: 'aufnahme', elapsedS: 7 });
    render(<TeachOverlay {...baseProps()} />);
    const live = screen.getByTestId('teach-state-line');
    expect(live).toHaveAttribute('aria-live', 'assertive');
    expect(screen.getByTestId('teach-elapsed')).toHaveTextContent('00:07');
    expect(live).not.toContainElement(screen.getByTestId('teach-elapsed'));
    expect(screen.getByTestId('teach-elapsed')).not.toHaveAttribute('aria-live');
  });

  test('a pointerup on an action button hands focus back to the container', () => {
    vi.useFakeTimers();
    try {
      withSnapshot({ state: 'fest' });
      render(<TeachOverlay {...baseProps()} />);
      const btn = screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_REC) });
      btn.focus();
      expect(btn).toHaveFocus();
      fireEvent.pointerUp(btn);
      act(() => { vi.advanceTimersByTime(1); });
      expect(screen.getByRole('dialog')).toHaveFocus();
    } finally {
      vi.useRealTimers();
    }
  });

  test('while a collision is active the overlay is inert and the modal button has focus; then focus returns', () => {
    withSnapshot({ state: 'frei' });
    const modal = document.createElement('div');
    modal.setAttribute('role', 'alertdialog');
    modal.setAttribute('aria-label', 'Kollision erkannt');
    const modalButton = document.createElement('button');
    modalButton.textContent = 'X';
    modal.appendChild(modalButton);
    document.body.appendChild(modal);
    try {
      setState({ collision: true });
      const { rerender } = render(<TeachOverlay {...baseProps()} />);
      const root = screen.getByTestId('teach-overlay');
      expect(root.hasAttribute('inert')).toBe(true);
      expect(root.hasAttribute('aria-modal')).toBe(false);
      expect(modalButton).toHaveFocus();
      setState({ collision: false });
      rerender(<TeachOverlay {...baseProps()} />);
      expect(root.hasAttribute('inert')).toBe(false);
      expect(root.getAttribute('aria-modal')).toBe('true');
      expect(root).toHaveFocus();
    } finally {
      modal.remove();
    }
  });

  test('the collision flag reaches the hook (it ignores every key while the modal owns the keyboard)', () => {
    withSnapshot({ state: 'fest' });
    setState({ collision: true });
    render(<TeachOverlay {...baseProps()} />);
    expect(mockHook.props.collisionActive).toBe(true);
    expect(mockHook.props.leaderLive).toBe(false);
    expect(mockHook.props.heartbeatOk).toBe(true);
    expect(mockHook.props.mode).toBe('hand');
  });

  test('„Fertig (Esc)" in the header finishes', () => {
    const actions = withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps()} />);
    fireEvent.click(screen.getByRole('button', { name: `${DE.TEACH_DONE} (Esc)` }));
    expect(actions.finish).toHaveBeenCalledTimes(1);
  });
});

describe('TeachOverlay — keeping a take uploads it (and D5 saves the workflow first)', () => {
  test('a keep uploads the compacted take under the next free „Bewegung n" with the robot profile', async () => {
    withSnapshot({ state: 'pruefen', take: TAKE });
    setState({ items: [{ id: 't1', name: 'Bewegung 1' }] });
    workflowApi.createTrajectory.mockResolvedValue({ id: 't2' });
    const props = baseProps();
    render(<TeachOverlay {...props} />);
    await act(async () => { mockHook.props.onKeep(TAKE); await flush(); });
    expect(workflowApi.createTrajectory).toHaveBeenCalledTimes(1);
    expect(workflowApi.createTrajectory).toHaveBeenCalledWith('jwt', 'wf-1', {
      name: 'Bewegung 2',
      fps: 25,
      points: compactTrajectoryPoints(TAKE.points),
      duration_s: 1.2,
      robot_profile: 'omx_f',
    });
    expect(props.saveWorkflowNow).not.toHaveBeenCalled();
    expect(props.refetchTrajectories).toHaveBeenCalledTimes(1);
    expect(screen.getByText(formatDe(DE.TEACH_LIST_RECORDING_META, '1,2', DE.TEACH_LIST_SAVED))).toBeInTheDocument();
  });

  test('an empty robot type is omitted from the upload', async () => {
    withSnapshot({ state: 'pruefen', take: TAKE });
    workflowApi.createTrajectory.mockResolvedValue({ id: 't2' });
    render(<TeachOverlay {...baseProps({ robotType: '  ' })} />);
    await act(async () => { mockHook.props.onKeep(TAKE); await flush(); });
    expect(workflowApi.createTrajectory.mock.calls[0][2]).not.toHaveProperty('robot_profile');
  });

  test('D5: two quick keeps with no workflow create it ONCE, upload twice and toast once', async () => {
    withSnapshot({ state: 'fest' });
    const saveWorkflowNow = vi.fn()
      .mockResolvedValueOnce({ ok: true, workflowId: 'wf-new', created: true })
      .mockResolvedValueOnce({ ok: true, workflowId: 'wf-new', created: false });
    workflowApi.createTrajectory.mockResolvedValue({ id: 'x' });
    render(<TeachOverlay {...baseProps({ workflowId: null, saveWorkflowNow })} />);
    await act(async () => {
      mockHook.props.onKeep(TAKE);
      mockHook.props.onKeep({ ...TAKE, durationS: 2.5 });
      await flush();
    });
    expect(saveWorkflowNow).toHaveBeenCalledTimes(2);
    expect(saveWorkflowNow).toHaveBeenCalledWith({ toastOnSuccess: false });
    expect(workflowApi.createTrajectory).toHaveBeenCalledTimes(2);
    expect(workflowApi.createTrajectory.mock.calls.map((c) => c[1])).toEqual(['wf-new', 'wf-new']);
    expect(workflowApi.createTrajectory.mock.calls.map((c) => c[2].name)).toEqual(['Bewegung 1', 'Bewegung 2']);
    expect(toast.success.mock.calls.filter((c) => c[0] === DE.TEACH_AUTOSAVED_WORKFLOW)).toHaveLength(1);
  });

  test('a failed workflow save leaves the take „nicht gespeichert" and uploads nothing', async () => {
    withSnapshot({ state: 'fest' });
    const saveWorkflowNow = vi.fn().mockResolvedValue({ ok: false });
    render(<TeachOverlay {...baseProps({ workflowId: null, saveWorkflowNow })} />);
    await act(async () => { mockHook.props.onKeep(TAKE); await flush(); });
    expect(workflowApi.createTrajectory).not.toHaveBeenCalled();
    expect(screen.getByText(formatDe(DE.TEACH_LIST_RECORDING_META, '1,2', DE.TEACH_LIST_FAILED))).toBeInTheDocument();
    expect(toast.success).not.toHaveBeenCalled();
  });

  test('an upload failure shows „nicht gespeichert" with the reason, and „Erneut speichern" retries', async () => {
    withSnapshot({ state: 'fest' });
    workflowApi.createTrajectory
      .mockRejectedValueOnce(new Error('Netzwerkfehler'))
      .mockResolvedValueOnce({ id: 't9' });
    render(<TeachOverlay {...baseProps()} />);
    await act(async () => { mockHook.props.onKeep(TAKE); await flush(); });
    expect(screen.getByText(formatDe(DE.TEACH_LIST_RECORDING_META, '1,2', DE.TEACH_LIST_FAILED))).toBeInTheDocument();
    expect(screen.getByText('Netzwerkfehler')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: DE.TEACH_LIST_RETRY }));
    await act(async () => { await flush(); });
    expect(workflowApi.createTrajectory).toHaveBeenCalledTimes(2);
    expect(workflowApi.createTrajectory.mock.calls[1][2].name).toBe('Bewegung 1');
    expect(screen.getByText(formatDe(DE.TEACH_LIST_RECORDING_META, '1,2', DE.TEACH_LIST_SAVED))).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: DE.TEACH_LIST_RETRY })).toBeNull();
  });

  test('not signed in: the take fails locally with the German reason', async () => {
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps({ accessToken: null })} />);
    await act(async () => { mockHook.props.onKeep(TAKE); await flush(); });
    expect(workflowApi.createTrajectory).not.toHaveBeenCalled();
    expect(screen.getByText('Nicht angemeldet — Speichern nicht möglich.')).toBeInTheDocument();
  });
});

describe('TeachOverlay — captures go into the document store, named on the key press', () => {
  test('P stores a Position with source „capture" and the robot type; the list shows its height', () => {
    withSnapshot({ state: 'fest' });
    mockStore.add.mockImplementation((input) => ({
      ok: true, entry: { id: 'd_1', name: input.name, kind: input.kind, x: input.x, y: input.y, z: input.z },
    }));
    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    act(() => {
      mockHook.props.onCapture({
        kind: 'pose', name: 'Position 1', response: { success: true, world_x: 0.2, world_y: -0.05, world_z: 0.118 },
      });
    });
    expect(mockStore.add).toHaveBeenCalledWith({
      name: 'Position 1', kind: 'pose', source: 'capture', x: 0.2, y: -0.05, z: 0.118, robot_type: 'omx_f',
    });
    const row = screen.getByTestId('teach-item-pose');
    expect(within(row).getByText('Position 1')).toBeInTheDocument();
    expect(within(row).getByText('z 118 mm')).toBeInTheDocument();
    // The list is the feedback: a stored capture raises no toast.
    expect(toast.success).not.toHaveBeenCalled();
    expect(toast.error).not.toHaveBeenCalled();
  });

  test('Z stores a Ziel (kind pin) and the list names where it was touched', () => {
    withSnapshot({ state: 'frei' });
    mockStore.add.mockImplementation((input) => ({
      ok: true, entry: { id: 'd_2', name: input.name, kind: input.kind, x: input.x, y: input.y, z: input.z },
    }));
    render(<TeachOverlay {...baseProps({ kind: 'ziel' })} />);
    act(() => {
      mockHook.props.onCapture({
        kind: 'ziel', name: 'Ziel 1', response: { success: true, world_x: 0.182, world_y: -0.064, world_z: 0.01 },
      });
    });
    expect(mockStore.add.mock.calls[0][0]).toMatchObject({ kind: 'pin', source: 'capture' });
    const row = screen.getByTestId('teach-item-ziel');
    expect(within(row).getByText(`x 182 · y −64 mm · ${DE.CARD_SOURCE_TOUCH}`)).toBeInTheDocument();
  });

  test('S3: the capture\'s joint snapshot is stored when present and the list names the gripper', () => {
    withSnapshot({ state: 'fest' });
    mockStore.add.mockImplementation((input) => ({
      ok: true,
      entry: {
        id: 'd_1', name: input.name, kind: input.kind, x: input.x, y: input.y, z: input.z,
        joints: input.joints, joint_names: input.joint_names,
      },
    }));
    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    const names = ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1'];
    act(() => {
      mockHook.props.onCapture({
        kind: 'pose',
        name: 'Position 1',
        response: {
          success: true, world_x: 0.2, world_y: -0.05, world_z: 0.118,
          joint_positions: [0, -0.9, 1.1, 0.3, 0, -0.3], joint_names: names,
        },
      });
    });
    expect(mockStore.add).toHaveBeenCalledWith({
      name: 'Position 1', kind: 'pose', source: 'capture', x: 0.2, y: -0.05, z: 0.118, robot_type: 'omx_f',
      joints: [0, -0.9, 1.1, 0.3, 0, -0.3], joint_names: names,
    });
    const row = screen.getByTestId('teach-item-pose');
    expect(within(row).getByText(`z 118 mm · ${DE.TEACH_GRIPPER_CLOSED}`)).toBeInTheDocument();
  });

  test.each([
    ['absent (older server)', {}],
    ['empty arrays (a refusal default)', { joint_positions: [], joint_names: [] }],
    ['a length mismatch', { joint_positions: [0, 1], joint_names: ['joint1'] }],
  ])('S3: joints are omitted when %s', (_label, extra) => {
    withSnapshot({ state: 'fest' });
    mockStore.add.mockImplementation((input) => ({
      ok: true, entry: { id: 'd_1', name: input.name, kind: input.kind, x: input.x, y: input.y, z: input.z },
    }));
    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    act(() => {
      mockHook.props.onCapture({
        kind: 'pose', name: 'Position 1', response: { success: true, world_x: 0.2, world_y: -0.05, world_z: 0.118, ...extra },
      });
    });
    const input = mockStore.add.mock.calls[0][0];
    expect(input).not.toHaveProperty('joints');
    expect(input).not.toHaveProperty('joint_names');
    expect(within(screen.getByTestId('teach-item-pose')).getByText('z 118 mm')).toBeInTheDocument();
  });

  test('a store refusal is toasted and lists nothing', () => {
    withSnapshot({ state: 'fest' });
    mockStore.add.mockReturnValue({ ok: false, error: 'Der Name „Position 1" ist schon vergeben.' });
    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    act(() => {
      mockHook.props.onCapture({ kind: 'pose', name: 'Position 1', response: { success: true, world_x: 0, world_y: 0, world_z: 0 } });
    });
    expect(toast.error).toHaveBeenCalledWith('Der Name „Position 1" ist schon vergeben.');
    expect(screen.queryByTestId('teach-item-pose')).toBeNull();
  });

  test('the capture namer skips taken names and names still on their way to the server', () => {
    withSnapshot({ state: 'fest' });
    mockStore.taken = ['Position 1', 'Ziel 1'];
    render(<TeachOverlay {...baseProps()} />);
    expect(mockHook.namer('pose')).toBe('Position 2');
    expect(mockHook.namer('pose')).toBe('Position 3');
    expect(mockHook.namer('ziel')).toBe('Ziel 2');
  });

  // Defence in depth behind the engine's gate: a window's list takes only its
  // own kind.
  test('a Bewegung window stores no capture, and a Position window no take or Ziel', async () => {
    withSnapshot({ state: 'fest' });
    mockStore.add.mockImplementation((input) => ({ ok: true, entry: { id: 'x', name: input.name, kind: input.kind } }));
    const { unmount: unmountRec } = render(<TeachOverlay {...baseProps()} />);
    act(() => {
      mockHook.props.onCapture({ kind: 'pose', name: 'Position 1', response: { success: true, world_x: 0, world_y: 0, world_z: 0 } });
      mockHook.props.onCapture({ kind: 'ziel', name: 'Ziel 1', response: { success: true, world_x: 0, world_y: 0, world_z: 0 } });
    });
    expect(mockStore.add).not.toHaveBeenCalled();
    unmountRec();

    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    await act(async () => { mockHook.props.onKeep(TAKE); await flush(); });
    act(() => {
      mockHook.props.onCapture({ kind: 'ziel', name: 'Ziel 1', response: { success: true, world_x: 0, world_y: 0, world_z: 0 } });
    });
    expect(workflowApi.createTrajectory).not.toHaveBeenCalled();
    expect(mockStore.add).not.toHaveBeenCalled();
    expect(screen.getByText(DE.TEACH_LIST_EMPTY)).toBeInTheDocument();
  });
});

describe('TeachOverlay — D7: the home glide is offered once, at „Fertig"', () => {
  const cases = [
    ['a confirmed re-lock after a release', { releasedOnce: true, relockOk: true, offline: false }, 1],
    ['a failed re-lock', { releasedOnce: true, relockOk: false, offline: false }, 0],
    ['an offline close', { releasedOnce: true, relockOk: false, offline: true }, 0],
    ['offline even with relockOk', { releasedOnce: true, relockOk: true, offline: true }, 0],
    ['never releasing the arm', { releasedOnce: false, relockOk: true, offline: false }, 0],
  ];
  test.each(cases)('%s', (_label, payload, offers) => {
    withSnapshot({ state: 'fest' });
    const props = baseProps();
    render(<TeachOverlay {...props} />);
    act(() => { mockHook.props.onFinished(payload); });
    act(() => { mockHook.props.onFinished(payload); });
    expect(mockGlide.offer).toHaveBeenCalledTimes(offers);
    expect(props.onClose).toHaveBeenCalledTimes(1);
  });
});

describe('TeachOverlay — banners and the review', () => {
  test('the relock banner shows in frei and pruefen, and „Arm festsetzen" calls actions.lock', () => {
    const actions = withSnapshot({ state: 'frei', relock: 'failed' });
    const { unmount } = render(<TeachOverlay {...baseProps()} />);
    const banner = screen.getByRole('alert');
    expect(within(banner).getByText(DE.TEACH_RELOCK_FAILED)).toBeInTheDocument();
    fireEvent.click(within(banner).getByRole('button', { name: DE.TEACH_KEY_LOCK }));
    expect(actions.lock).toHaveBeenCalledTimes(1);
    unmount();
    withSnapshot({ state: 'pruefen', relock: 'failed', take: TAKE });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.getByText(DE.TEACH_RELOCK_FAILED)).toBeInTheDocument();
  });

  test.each(['aufnahme', 'countdown', 'vorschau', 'fest'])('no relock banner in %s', (state) => {
    withSnapshot({ state, relock: 'failed', take: state === 'vorschau' ? TAKE : null, countdownLeft: 2 });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.queryByText(DE.TEACH_RELOCK_FAILED)).toBeNull();
  });

  test('„Auf dem Roboter ansehen" asks first and only then starts the preview', () => {
    const actions = withSnapshot({ state: 'pruefen', relock: 'ok', take: TAKE });
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    try {
      render(<TeachOverlay {...baseProps()} />);
      const btn = screen.getByRole('button', { name: DE.TEACH_REVIEW_ON_ROBOT });
      expect(btn).toBeEnabled();
      fireEvent.click(btn);
      expect(confirmSpy).toHaveBeenCalledWith(DE.TEACH_REVIEW_ON_ROBOT_CONFIRM);
      expect(actions.previewOnRobot).not.toHaveBeenCalled();
      fireEvent.click(btn);
      expect(actions.previewOnRobot).toHaveBeenCalledTimes(1);
    } finally {
      confirmSpy.mockRestore();
    }
  });

  test.each([
    ['the re-lock failed', { relock: 'failed' }, {}],
    ['a service call is in flight', { busy: true }, {}],
    ['offline', {}, { heartbeatOk: false }],
  ])('„Auf dem Roboter ansehen" is disabled while %s', (_l, snap, props) => {
    withSnapshot({ state: 'pruefen', relock: 'ok', take: TAKE, ...snap });
    render(<TeachOverlay {...baseProps(props)} />);
    expect(screen.getByRole('button', { name: DE.TEACH_REVIEW_ON_ROBOT })).toBeDisabled();
  });

  test('„Auf dem Roboter ansehen" is disabled during a home glide', () => {
    mockGlide.active = true;
    withSnapshot({ state: 'pruefen', relock: 'ok', take: TAKE });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.getByRole('button', { name: DE.TEACH_REVIEW_ON_ROBOT })).toBeDisabled();
  });

  test('the review names the take and its size, and Enter/R/Entf map to keep/again/discard', () => {
    const actions = withSnapshot({ state: 'pruefen', relock: 'ok', take: TAKE });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.getByText(formatDe(DE.TEACH_REVIEW_META, 'Bewegung 1', '1,2'))).toBeInTheDocument();
    expect(within(screen.getByTestId('teach-list-reviewing')).getByText(DE.TEACH_LIST_REVIEWING)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: new RegExp(DE.TEACH_REVIEW_KEEP) }));
    fireEvent.click(screen.getByRole('button', { name: new RegExp(DE.TEACH_REVIEW_AGAIN) }));
    fireEvent.click(screen.getByRole('button', { name: new RegExp(DE.TEACH_REVIEW_DISCARD) }));
    expect(actions.keep).toHaveBeenCalledTimes(1);
    expect(actions.again).toHaveBeenCalledTimes(1);
    expect(actions.discard).toHaveBeenCalledTimes(1);
  });

  test('vorschau shows the running banner, the no-motion hint when reported, and „Stopp" stops', () => {
    const actions = withSnapshot({ state: 'vorschau', relock: 'ok', take: TAKE, previewNoMotionHint: true });
    render(<TeachOverlay {...baseProps()} />);
    const status = screen.getByRole('status');
    expect(within(status).getByText(DE.TEACH_ROBOT_PREVIEW_RUNNING)).toBeInTheDocument();
    expect(within(status).getByText(DE.TEACH_ROBOT_PREVIEW_NO_MOTION)).toBeInTheDocument();
    fireEvent.click(within(status).getByRole('button', { name: DE.TEACH_ROBOT_PREVIEW_STOP }));
    expect(actions.stopPreview).toHaveBeenCalledTimes(1);
  });

  test('vorschau without the hint shows only the running line', () => {
    withSnapshot({ state: 'vorschau', relock: 'ok', take: TAKE, previewNoMotionHint: false });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.queryByText(DE.TEACH_ROBOT_PREVIEW_NO_MOTION)).toBeNull();
    expect(screen.getByText(DE.TEACH_ROBOT_PREVIEW_RUNNING)).toBeInTheDocument();
  });

  test('offline and leader-on banners', () => {
    withSnapshot({ state: 'fest' });
    const { rerender } = render(<TeachOverlay {...baseProps({ heartbeatOk: false })} />);
    expect(screen.getByText(DE.TEACH_OFFLINE)).toBeInTheDocument();
    const leaderOn = { available: true, followerOnly: false, busy: false, leaderOn: true };
    rerender(<TeachOverlay {...baseProps({ rsBridge: leaderOn })} />);
    expect(screen.getByText(DE.TEACH_LEADER_TURNED_ON)).toBeInTheDocument();
    expect(mockHook.props.leaderLive).toBe(true);
  });
});

function addPose(name = 'Position 1') {
  mockStore.add.mockImplementation((input) => ({
    ok: true, entry: { id: `id-${input.name.replace(' ', '')}`, name: input.name, kind: input.kind, x: 0.1, y: 0, z: 0.118 },
  }));
  act(() => {
    mockHook.props.onCapture({ kind: 'pose', name, response: { success: true, world_x: 0.1, world_y: 0, world_z: 0.118 } });
  });
}

describe('TeachOverlay — the summary and renaming (never while the arm is limp)', () => {
  test('abschluss shows the list with ✎ enabled and „Weiter vormachen" / „Schließen" — no action buttons', () => {
    const actions = withSnapshot({ state: 'abschluss' });
    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    addPose();
    expect(screen.getByText(DE.TEACH_STATE_DONE)).toBeInTheDocument();
    expect(screen.getByText(DE.TEACH_HINT_DONE)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: `${DE.DRAWER_RENAME}: Position 1` })).toBeEnabled();
    expect(screen.queryByRole('button', { name: new RegExp(DE.TEACH_KEY_POSE) })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: DE.TEACH_CONTINUE }));
    fireEvent.click(screen.getByRole('button', { name: new RegExp(DE.TEACH_CLOSE) }));
    expect(actions.continueTeaching).toHaveBeenCalledTimes(1);
    expect(actions.finish).toHaveBeenCalledTimes(1);
  });

  // A kept, saved take in a Bewegung window (renamable once saved).
  async function keepSaved() {
    workflowApi.createTrajectory.mockResolvedValue({ id: 't1' });
    await act(async () => { mockHook.props.onKeep(TAKE); await flush(); });
  }

  test.each([
    ['pose', 'frei', 'Position 1'], ['pose', 'countdown', 'Position 1'],
    ['recording', 'aufnahme', 'Bewegung 1'], ['recording', 'vorschau', 'Bewegung 1'],
  ])('%s window: ✎ is disabled in %s with the „locked" title', async (kind, state, name) => {
    withSnapshot({ state, take: state === 'vorschau' ? TAKE : null, countdownLeft: 2 });
    render(<TeachOverlay {...baseProps({ kind })} />);
    if (kind === 'pose') addPose();
    else await keepSaved();
    const pencil = screen.getByRole('button', { name: `${DE.DRAWER_RENAME}: ${name}` });
    expect(pencil).toBeDisabled();
    expect(pencil.getAttribute('title')).toBe(DE.TEACH_RENAME_LOCKED);
  });

  test('✎ is disabled in pruefen while the re-lock failed, enabled once it is ok', async () => {
    withSnapshot({ state: 'pruefen', relock: 'failed', take: TAKE });
    const { unmount } = render(<TeachOverlay {...baseProps()} />);
    await keepSaved();
    expect(screen.getByRole('button', { name: `${DE.DRAWER_RENAME}: Bewegung 1` })).toBeDisabled();
    unmount();
    withSnapshot({ state: 'pruefen', relock: 'ok', take: TAKE });
    render(<TeachOverlay {...baseProps()} />);
    await keepSaved();
    expect(screen.getByRole('button', { name: `${DE.DRAWER_RENAME}: Bewegung 1` })).toBeEnabled();
  });

  test('renaming a Position goes through renamePlace and relabels the row', async () => {
    withSnapshot({ state: 'fest' });
    renamePlace.mockReturnValue({ ok: true, oldName: 'Position 1', entry: { id: 'id-Position1', name: 'Kiste' } });
    const props = baseProps({ kind: 'pose' });
    render(<TeachOverlay {...props} />);
    addPose();
    fireEvent.click(screen.getByRole('button', { name: `${DE.DRAWER_RENAME}: Position 1` }));
    fireEvent.change(screen.getByRole('textbox', { name: DE.DRAWER_NAME }), { target: { value: 'Kiste!' } });
    fireEvent.click(screen.getByRole('button', { name: DE.DRAWER_SAVE_NAME }));
    await act(async () => { await flush(); });
    // The Ziel/Position alphabet is enforced while typing.
    expect(renamePlace).toHaveBeenCalledWith({ workspace: props.workspace, entryId: 'id-Position1', toName: 'Kiste' });
    expect(within(screen.getByTestId('teach-item-pose')).getByText('Kiste')).toBeInTheDocument();
  });

  test('a recording is renamable only once saved, through renameRecording', async () => {
    withSnapshot({ state: 'fest' });
    let resolveUpload;
    workflowApi.createTrajectory.mockImplementation(() => new Promise((r) => { resolveUpload = r; }));
    renameRecording.mockResolvedValue({ ok: true });
    const props = baseProps();
    render(<TeachOverlay {...props} />);
    await act(async () => { mockHook.props.onKeep(TAKE); await flush(); });
    expect(screen.getByRole('button', { name: `${DE.DRAWER_RENAME}: Bewegung 1` })).toBeDisabled();
    await act(async () => { resolveUpload({ id: 't1' }); await flush(); });
    fireEvent.click(screen.getByRole('button', { name: `${DE.DRAWER_RENAME}: Bewegung 1` }));
    fireEvent.change(screen.getByRole('textbox', { name: DE.DRAWER_NAME }), { target: { value: 'Winken' } });
    fireEvent.click(screen.getByRole('button', { name: DE.DRAWER_SAVE_NAME }));
    await act(async () => { await flush(); });
    expect(renameRecording).toHaveBeenCalledTimes(1);
    expect(renameRecording.mock.calls[0][0]).toMatchObject({
      workspace: props.workspace, api: workflowApi, accessToken: 'jwt', workflowId: 'wf-1',
      fromName: 'Bewegung 1', toName: 'Winken', saveWorkflowNow: props.saveWorkflowNow,
    });
    expect(screen.getByText('Winken')).toBeInTheDocument();
  });

  test('a refused rename is toasted and keeps the field open', async () => {
    withSnapshot({ state: 'fest' });
    renamePlace.mockReturnValue({ ok: false, error: 'Der Name „Kiste" ist schon vergeben.' });
    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    addPose();
    fireEvent.click(screen.getByRole('button', { name: `${DE.DRAWER_RENAME}: Position 1` }));
    fireEvent.change(screen.getByRole('textbox', { name: DE.DRAWER_NAME }), { target: { value: 'Kiste' } });
    fireEvent.click(screen.getByRole('button', { name: DE.DRAWER_SAVE_NAME }));
    await act(async () => { await flush(); });
    expect(toast.error).toHaveBeenCalledWith('Der Name „Kiste" ist schon vergeben.');
    expect(screen.getByRole('textbox', { name: DE.DRAWER_NAME })).toBeInTheDocument();
  });
});

describe('TeachOverlay — list meta and slot lines', () => {
  test('list meta strings per kind, verbatim', () => {
    expect(teachListMeta({ kind: 'recording', durationS: 3.1, status: 'saving' })).toBe('3,1 s · wird gespeichert …');
    expect(teachListMeta({ kind: 'recording', durationS: 3.1, status: 'saved' })).toBe('3,1 s · gespeichert');
    expect(teachListMeta({ kind: 'recording', durationS: 3.1, status: 'failed' })).toBe('3,1 s · nicht gespeichert');
    expect(teachListMeta({ kind: 'pose', z: 0.118 })).toBe('z 118 mm');
    expect(teachListMeta({ kind: 'pose', z: 0.118, gripper: 'open' })).toBe('z 118 mm · Greifer offen');
    expect(teachListMeta({ kind: 'pose', z: 0.118, gripper: 'closed' })).toBe('z 118 mm · Greifer zu');
    expect(teachListMeta({ kind: 'pose', z: 0.118, gripper: null })).toBe('z 118 mm');
    expect(teachListMeta({ kind: 'ziel', x: 0.182, y: -0.064, z: 0 })).toBe('x 182 · y −64 mm · am Tisch');
  });

  test('slot line: nothing below 14, „noch n" at 14 and 15, full at 16', () => {
    expect(teachSlotsLine(13)).toBeNull();
    expect(teachSlotsLine(14)).toBe('Noch 2 Plätze für Bewegungen frei.');
    expect(teachSlotsLine(15)).toBe('Noch 1 Plätze für Bewegungen frei.');
    expect(teachSlotsLine(16)).toBe(DE.TEACH_SLOTS_FULL);
  });

  test.each([[14, 'Noch 2 Plätze für Bewegungen frei.'], [16, DE.TEACH_SLOTS_FULL]])(
    'the review shows the slot line with %i rows in the cloud',
    (n, text) => {
      withSnapshot({ state: 'pruefen', relock: 'ok', take: TAKE });
      setState({ items: Array.from({ length: n }, (_, i) => ({ id: `t${i}`, name: `Alt ${i}` })) });
      render(<TeachOverlay {...baseProps()} />);
      expect(within(screen.getByTestId('teach-review')).getByText(text)).toBeInTheDocument();
    },
  );

  test('a pending upload counts toward the slots', async () => {
    workflowApi.createTrajectory.mockImplementation(() => new Promise(() => {}));
    withSnapshot({ state: 'pruefen', relock: 'ok', take: TAKE });
    setState({ items: Array.from({ length: 13 }, (_, i) => ({ id: `t${i}`, name: `Alt ${i}` })) });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.queryByText(/Plätze für Bewegungen/)).toBeNull();
    await act(async () => { mockHook.props.onKeep(TAKE); await flush(); });
    expect(screen.getByText('Noch 2 Plätze für Bewegungen frei.')).toBeInTheDocument();
  });
});

describe('TeachOverlay — with the real session hook', () => {
  function deferred() {
    let resolve;
    const promise = new Promise((res) => { resolve = res; });
    return { promise, resolve };
  }
  function queueResponses(fn) {
    const pending = [];
    fn.mockImplementation(() => {
      const d = deferred();
      pending.push(d);
      return d.promise;
    });
    return pending;
  }
  const key = (k, over = {}) => {
    const dialog = screen.getByRole('dialog');
    const ev = new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...over });
    act(() => { dialog.dispatchEvent(ev); });
    return ev;
  };

  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  test('F frees the arm after the countdown, Esc locks it, and „Fertig" offers the glide once and closes', async () => {
    const hand = queueResponses(mockRos.handGuide);
    const props = baseProps();
    render(<TeachOverlay {...props} />);
    expect(screen.getByText(DE.TEACH_STATE_LOCKED)).toBeInTheDocument();
    expect(key('f').defaultPrevented).toBe(true);
    expect(screen.getByText(formatDe(DE.TEACH_COUNTDOWN, 3))).toBeInTheDocument();
    await act(async () => { vi.advanceTimersByTime(3000); await flush(); });
    expect(mockRos.handGuide).toHaveBeenCalledWith(true);
    await act(async () => { hand[0].resolve({ success: true }); await flush(); });
    expect(screen.getByText(DE.TEACH_STATE_FREE)).toBeInTheDocument();
    key('Escape');
    await act(async () => { await flush(); });
    expect(mockRos.handGuide).toHaveBeenLastCalledWith(false);
    expect(props.onClose).not.toHaveBeenCalled();
    await act(async () => { hand[1].resolve({ success: true }); await flush(); });
    expect(mockGlide.offer).toHaveBeenCalledTimes(1);
    expect(props.onClose).toHaveBeenCalledTimes(1);
  });

  test('P captures under the overlay\'s automatic name and the list shows it', async () => {
    const caps = queueResponses(mockRos.capturePose);
    mockStore.taken = ['Position 1'];
    mockStore.add.mockImplementation((input) => ({
      ok: true, entry: { id: 'd_9', name: input.name, kind: input.kind, x: input.x, y: input.y, z: input.z },
    }));
    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    key('p');
    await act(async () => { await flush(); });
    expect(mockRos.capturePose).toHaveBeenCalledWith('Position 2');
    await act(async () => {
      caps[0].resolve({ success: true, world_x: 0.1, world_y: 0.02, world_z: 0.05, message: 'ok' });
      await flush();
    });
    expect(mockStore.add.mock.calls[0][0]).toMatchObject({ name: 'Position 2', kind: 'pose', source: 'capture' });
    expect(within(screen.getByTestId('teach-item-pose')).getByText('z 50 mm')).toBeInTheDocument();
  });

  test('during a collision the overlay passes keys through untouched', () => {
    setState({ collision: true });
    render(<TeachOverlay {...baseProps()} />);
    const ev = new KeyboardEvent('keydown', { key: ' ', bubbles: true, cancelable: true });
    act(() => { document.body.dispatchEvent(ev); });
    expect(ev.defaultPrevented).toBe(false);
    expect(mockRos.recordControl).not.toHaveBeenCalled();
    expect(mockRos.handGuide).not.toHaveBeenCalled();
  });

  test('the Bewegung window ignores P and Z; the Position window ignores Space (real keys)', async () => {
    const { unmount: unmountRec } = render(<TeachOverlay {...baseProps()} />);
    expect(key('p').defaultPrevented).toBe(true);
    expect(key('z').defaultPrevented).toBe(true);
    await act(async () => { vi.advanceTimersByTime(4000); await flush(); });
    expect(mockRos.capturePose).not.toHaveBeenCalled();
    unmountRec();
    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    expect(key(' ').defaultPrevented).toBe(true);
    await act(async () => { vi.advanceTimersByTime(4000); await flush(); });
    expect(mockRos.recordControl).not.toHaveBeenCalled();
    expect(mockRos.handGuide).not.toHaveBeenCalled();
    expect(screen.getByText(DE.TEACH_STATE_LOCKED)).toBeInTheDocument();
  });

  test('closing the overlay removes its keyboard listener', () => {
    const { unmount } = render(<TeachOverlay {...baseProps()} />);
    unmount();
    const ev = new KeyboardEvent('keydown', { key: 'f', bubbles: true, cancelable: true });
    document.body.dispatchEvent(ev);
    expect(ev.defaultPrevented).toBe(false);
  });
});

describe('TeachOverlay — review clean-up (trims with undo, cleaned rows kept and previewed)', () => {
  // A 2.346 s wait before the first move, then a release: the last 280 ms
  // joint2 falls at −5 rad/s.
  function cleanupTake() {
    const points = [[0, 0.5, -0.5, 0, 0, 0.8, 0]];
    for (let ms = 2346; ms <= 3346; ms += 40) points.push([0.001 * (ms - 2346), 0.5, -0.5, 0, 0, 0.8, ms / 1000]);
    const onset = points.length - 1;
    let q2 = 0.5;
    for (let i = 1; i <= 7; i += 1) {
      q2 -= 0.2;
      points.push([1, q2, -0.5, 0, 0, 0.8, (3346 + 40 * i) / 1000]);
    }
    return { take: { points, fps: 25, sampleCount: points.length, durationS: 3.626, relockOk: true }, onset };
  }

  test('the notes name both trims; „Kürzung zurücknehmen" restores the end and a keep then stores it all', async () => {
    const { take, onset } = cleanupTake();
    withSnapshot({ state: 'pruefen', relock: 'ok', take });
    workflowApi.createTrajectory.mockResolvedValue({ id: 't' });
    render(<TeachOverlay {...baseProps()} />);
    const review = screen.getByTestId('teach-review');
    expect(within(review).getByText(DE.TEACH_TRIM_START)).toBeInTheDocument();
    expect(within(review).getByText(DE.TEACH_TRIM_END)).toBeInTheDocument();
    expect(within(review).getByRole('slider', { name: DE.TEACH_HANDLE_END })).toHaveAttribute('aria-valuenow', String(onset));
    expect(within(review).getByText(formatDe(DE.TEACH_REVIEW_META, 'Bewegung 1', '1,3'))).toBeInTheDocument();
    fireEvent.click(within(review).getByRole('button', { name: DE.TEACH_TRIM_UNDO }));
    expect(within(review).queryByText(DE.TEACH_TRIM_END)).toBeNull();
    expect(within(review).getByText(DE.TEACH_TRIM_START)).toBeInTheDocument();
    expect(within(review).getByRole('slider', { name: DE.TEACH_HANDLE_END }))
      .toHaveAttribute('aria-valuenow', String(take.points.length - 1));
    await act(async () => { mockHook.props.onKeep(take); await flush(); });
    const sent = workflowApi.createTrajectory.mock.calls[0][2];
    expect(sent.points).toHaveLength(take.points.length);
    expect(sent.duration_s).toBe(1.58);
  });

  test('a take with a 2.346 s leading gap keeps with duration_s = the cleaned rows\' last time', async () => {
    const { take, onset } = cleanupTake();
    withSnapshot({ state: 'pruefen', relock: 'ok', take });
    workflowApi.createTrajectory.mockResolvedValue({ id: 't' });
    render(<TeachOverlay {...baseProps()} />);
    await act(async () => { mockHook.props.onKeep(take); await flush(); });
    const expected = compactTrajectoryPoints(applyCleanup(take.points, { endIndex: onset }));
    const sent = workflowApi.createTrajectory.mock.calls[0][2];
    expect(sent.points).toEqual(expected);
    expect(sent.points[1][6]).toBe(0.3);
    expect(sent.duration_s).toBe(expected[expected.length - 1][6]);
    expect(sent.duration_s).toBe(1.3);
    expect(sent.duration_s).not.toBe(take.durationS);
    expect(screen.getByText(formatDe(DE.TEACH_LIST_RECORDING_META, '1,3', DE.TEACH_LIST_SAVED))).toBeInTheDocument();
  });

  test('a start handle moved with the arrow key reaches the upload: points start there, duration_s is their span', async () => {
    const { take, onset } = cleanupTake();
    withSnapshot({ state: 'pruefen', relock: 'ok', take });
    workflowApi.createTrajectory.mockResolvedValue({ id: 't' });
    render(<TeachOverlay {...baseProps()} />);
    const start = within(screen.getByTestId('teach-review')).getByRole('slider', { name: DE.TEACH_HANDLE_START });
    fireEvent.keyDown(start, { key: 'ArrowRight' });
    fireEvent.keyDown(start, { key: 'ArrowRight' });
    expect(start).toHaveAttribute('aria-valuenow', '2');
    await act(async () => { mockHook.props.onKeep(take); await flush(); });
    const expected = compactTrajectoryPoints(applyCleanup(take.points, { startIndex: 2, endIndex: onset }));
    const sent = workflowApi.createTrajectory.mock.calls[0][2];
    expect(sent.points).toEqual(expected);
    expect(sent.points).toHaveLength(onset - 1);
    expect(sent.points[0][6]).toBe(0);
    expect(sent.duration_s).toBe(expected[expected.length - 1][6]);
  });

  test('„Auf dem Roboter ansehen" previews exactly the cleaned rows', () => {
    const { take, onset } = cleanupTake();
    const actions = withSnapshot({ state: 'pruefen', relock: 'ok', take });
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    try {
      render(<TeachOverlay {...baseProps()} />);
      fireEvent.click(screen.getByRole('button', { name: DE.TEACH_REVIEW_ON_ROBOT }));
      expect(actions.previewOnRobot).toHaveBeenCalledWith(
        compactTrajectoryPoints(applyCleanup(take.points, { endIndex: onset })),
      );
    } finally {
      confirm.mockRestore();
    }
  });

  test('„Pausen kürzen" shows only when the take has a pause, and changes what a keep stores', async () => {
    const points = [[0, 0, 0, 0, 0, 0.8, 0], [0.1, 0, 0, 0, 0, 0.8, 0.2], [0.2, 0, 0, 0, 0, 0.8, 2.2],
      [0.3, 0, 0, 0, 0, 0.8, 2.4]];
    const take = { points, fps: 25, sampleCount: 4, durationS: 2.4, relockOk: true };
    withSnapshot({ state: 'pruefen', relock: 'ok', take });
    workflowApi.createTrajectory.mockResolvedValue({ id: 't' });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.queryByText(DE.TEACH_TRIM_START)).toBeNull();
    const box = screen.getByRole('checkbox', { name: DE.TEACH_PAUSES });
    expect(box).not.toBeChecked();
    fireEvent.click(box);
    await act(async () => { mockHook.props.onKeep(take); await flush(); });
    expect(workflowApi.createTrajectory.mock.calls[0][2].duration_s).toBe(0.9);
  });

  test('no pause → no checkbox; the clean-up controls are locked while the robot preview runs', () => {
    const { take } = cleanupTake();
    withSnapshot({ state: 'vorschau', relock: 'ok', take });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.queryByRole('checkbox', { name: DE.TEACH_PAUSES })).toBeNull();
    expect(screen.getByRole('button', { name: DE.TEACH_TRIM_UNDO })).toBeDisabled();
    expect(screen.getByRole('slider', { name: DE.TEACH_HANDLE_END })).toHaveAttribute('tabindex', '-1');
  });
});

describe('TeachOverlay — Ziel by touch: too high asks „Als Position speichern?"', () => {
  // OMX: 157 mm above the mat's touch height (zielTouch: mat 0.45 mm + fingertip 2.6 mm).
  const HIGH = { success: true, world_x: 0.18, world_y: -0.06, world_z: 0.16 };

  function storeEchoes() {
    mockStore.add.mockImplementation((input) => ({
      ok: true, entry: { id: `d_${input.name}`, name: input.name, kind: input.kind, x: input.x, y: input.y, z: input.z },
    }));
  }

  function captureHigh() {
    act(() => { mockHook.props.onCapture({ kind: 'ziel', name: 'Ziel 1', response: HIGH }); });
  }

  test('the question names the height in cm, stores nothing yet, and focuses „Als Position speichern"', () => {
    withSnapshot({ state: 'frei' });
    storeEchoes();
    render(<TeachOverlay {...baseProps({ kind: 'ziel' })} />);
    captureHigh();
    const dialog = screen.getByRole('alertdialog');
    expect(within(dialog).getByText(formatDe(DE.TEACH_ZIEL_TOO_HIGH, '15,7'))).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: new RegExp(DE.TEACH_ZIEL_AS_POSE) })).toHaveFocus();
    expect(mockStore.add).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_ZIEL) })).toBeDisabled();
  });

  test.each([['Enter'], ['Escape']])('%s stores a Position (measured z kept, named as a Position) — in the Ziel window\'s list (D3)', (key) => {
    withSnapshot({ state: 'frei' });
    storeEchoes();
    render(<TeachOverlay {...baseProps({ kind: 'ziel' })} />);
    captureHigh();
    fireEvent.keyDown(screen.getByRole('dialog'), { key });
    expect(mockStore.add).toHaveBeenCalledTimes(1);
    expect(mockStore.add).toHaveBeenCalledWith({
      name: 'Position 1', kind: 'pose', source: 'capture', x: 0.18, y: -0.06, z: 0.16, robot_type: 'omx_f',
    });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(within(screen.getByTestId('teach-item-pose')).getByText('Position 1')).toBeInTheDocument();
  });

  test('Z is swallowed while the question is open (no second capture); other keys still reach the session', () => {
    withSnapshot({ state: 'frei' });
    storeEchoes();
    mockHook.onKeyDown = vi.fn();
    render(<TeachOverlay {...baseProps({ kind: 'ziel' })} />);
    captureHigh();
    const z = new KeyboardEvent('keydown', { key: 'z', bubbles: true, cancelable: true });
    act(() => { document.body.dispatchEvent(z); });
    expect(z.defaultPrevented).toBe(true);
    expect(mockHook.onKeyDown).not.toHaveBeenCalled();
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();
    expect(mockStore.add).not.toHaveBeenCalled();
    const p = new KeyboardEvent('keydown', { key: 'p', bubbles: true, cancelable: true });
    act(() => { document.body.dispatchEvent(p); });
    expect(mockHook.onKeyDown).toHaveBeenCalledTimes(1);
  });

  test('„Trotzdem als Ziel" stores a Ziel under its own name', () => {
    withSnapshot({ state: 'frei' });
    storeEchoes();
    render(<TeachOverlay {...baseProps({ kind: 'ziel' })} />);
    captureHigh();
    fireEvent.click(screen.getByRole('button', { name: DE.TEACH_ZIEL_AS_PIN }));
    expect(mockStore.add).toHaveBeenCalledWith(expect.objectContaining({ name: 'Ziel 1', kind: 'pin', source: 'capture', z: 0.16 }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(screen.getByTestId('teach-item-ziel')).toBeInTheDocument();
  });

  test('a touch within 30 mm of the table is a Ziel without a question; the threshold is per arm', () => {
    withSnapshot({ state: 'frei' });
    storeEchoes();
    const { unmount } = render(<TeachOverlay {...baseProps({ kind: 'ziel' })} />);
    act(() => { mockHook.props.onCapture({ kind: 'ziel', name: 'Ziel 1', response: { ...HIGH, world_z: 0.0325 } }); });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(mockStore.add.mock.calls[0][0]).toMatchObject({ kind: 'pin', z: 0.0325 });
    unmount();
    // V1: the TCP is the closed fingertip, 2.6 mm lower than the OMX's EE point
    // at its touch, so the same 0.0325 m is 32 mm up.
    render(<TeachOverlay {...baseProps({ kind: 'ziel', caps: { urdf_asset_id: 'v1', arm_joints: 5 } })} />);
    act(() => { mockHook.props.onCapture({ kind: 'ziel', name: 'Ziel 2', response: { ...HIGH, world_z: 0.0325 } }); });
    expect(within(screen.getByRole('alertdialog')).getByText(formatDe(DE.TEACH_ZIEL_TOO_HIGH, '3,2'))).toBeInTheDocument();
  });

  test('P is never questioned; closing with a question open keeps the capture as a Position', () => {
    withSnapshot({ state: 'frei' });
    storeEchoes();
    const { unmount: unmountPose } = render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    act(() => { mockHook.props.onCapture({ kind: 'pose', name: 'Position 1', response: HIGH }); });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    unmountPose();
    mockStore.taken = ['Position 1'];
    const { unmount } = render(<TeachOverlay {...baseProps({ kind: 'ziel' })} />);
    captureHigh();
    unmount();
    expect(mockStore.add.mock.calls.map((c) => [c[0].name, c[0].kind])).toEqual([
      ['Position 1', 'pose'], ['Position 2', 'pose'],
    ]);
  });
});

describe('TeachOverlay — „Als Programm einfügen"', () => {
  // One kind per window: a round is two takes, or two captures.
  async function fillTakes() {
    workflowApi.createTrajectory.mockResolvedValue({ id: 't' });
    await act(async () => {
      mockHook.props.onKeep(TAKE);
      mockHook.props.onKeep(TAKE);
      await flush();
    });
  }

  function fillPoses() {
    mockStore.add.mockImplementation((input) => ({
      ok: true, entry: { id: `d_${input.name}`, name: input.name, kind: input.kind, x: input.x, y: input.y, z: input.z },
    }));
    mockStore.getById.mockImplementation((id) => (id.startsWith('d_') ? { id, name: id.slice(2) } : null));
    act(() => {
      for (const name of ['Position 1', 'Position 2']) {
        mockHook.props.onCapture({ kind: 'pose', name, response: { success: true, world_x: 0.1, world_y: 0, world_z: 0.1 } });
      }
    });
  }

  test.each(['fest', 'abschluss'])('Bewegung window in %s: the button counts the kept takes and inserts them with a toast', async (state) => {
    withSnapshot({ state });
    const props = baseProps();
    render(<TeachOverlay {...props} />);
    expect(screen.getByRole('button', { name: formatDe(DE.TEACH_INSERT, 0) })).toBeDisabled();
    await fillTakes();
    const button = screen.getByRole('button', { name: formatDe(DE.TEACH_INSERT, 2) });
    expect(button).toBeEnabled();
    mockInsert.fn.mockReturnValue({ blockId: 'b1', count: 2 });
    fireEvent.click(button);
    expect(mockInsert.fn).toHaveBeenCalledTimes(1);
    const [ws, items] = mockInsert.fn.mock.calls[0];
    expect(ws).toBe(props.workspace);
    expect(items.map((it) => it.name)).toEqual(['Bewegung 1', 'Bewegung 2']);
    // The overlay awaits the result (a code document's insertion is async).
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith(formatDe(DE.TEACH_INSERT_DONE, 2)));
  });

  test('Position window: the captures are inserted by their CURRENT store names', async () => {
    withSnapshot({ state: 'fest' });
    const props = baseProps({ kind: 'pose' });
    render(<TeachOverlay {...props} />);
    fillPoses();
    const button = screen.getByRole('button', { name: formatDe(DE.TEACH_INSERT, 2) });
    mockInsert.fn.mockReturnValue({ blockId: 'b1', count: 2 });
    fireEvent.click(button);
    const [, items, opts] = mockInsert.fn.mock.calls[0];
    expect(items.map((it) => it.name)).toEqual(['Position 1', 'Position 2']);
    expect(opts.placeNameOf(items[1])).toBe('Position 2');
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith(formatDe(DE.TEACH_INSERT_DONE, 2)));
  });

  test('a place no longer in the store does not count', async () => {
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    fillPoses();
    mockStore.getById.mockImplementation((id) => (id === 'd_Position 1' ? { id, name: 'Position 1' } : null));
    act(() => { mockHook.props.onCapture({ kind: 'pose', name: 'Position 3', response: { success: true, world_x: 0.1, world_y: 0, world_z: 0.1 } }); });
    // One block is „1 Block", never „1 Blöcke".
    expect(screen.getByRole('button', { name: DE.TEACH_INSERT_ONE })).toBeInTheDocument();
    expect(DE.TEACH_INSERT_ONE).toBe('Als Programm einfügen (1 Block)');
    expect(DE.TEACH_INSERT_DONE_ONE).toBe('1 Block eingefügt.');
  });

  test('„Greifer merken": a changed captured gripper state adds a gripper block to the count and the insert', () => {
    withSnapshot({ state: 'fest' });
    const props = baseProps({ kind: 'pose' });
    render(<TeachOverlay {...props} />);
    const names = ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1'];
    const entries = {};
    let seq = 0;
    mockStore.add.mockImplementation((input) => {
      seq += 1;
      const entry = { id: `d_${seq}`, ...input };
      entries[entry.id] = entry;
      return { ok: true, entry };
    });
    mockStore.getById.mockImplementation((id) => entries[id] || null);
    const capture = (name, grip) => act(() => {
      mockHook.props.onCapture({
        kind: 'pose',
        name,
        response: {
          success: true, world_x: 0.1, world_y: 0, world_z: 0.1,
          joint_positions: [0, 0, 0, 0, 0, grip], joint_names: names,
        },
      });
    });
    capture('Position 1', 0.8);
    capture('Position 2', -0.3);
    // two moves + „schließe Greifer" after the second.
    const button = screen.getByRole('button', { name: formatDe(DE.TEACH_INSERT, 3) });
    mockInsert.fn.mockReturnValue({ blockId: 'b1', count: 3 });
    fireEvent.click(button);
    const [, items, opts] = mockInsert.fn.mock.calls[0];
    expect(opts.gripperStateOf(items[0])).toEqual({ state: 'open' });
    expect(opts.gripperStateOf(items[1])).toEqual({ state: 'closed' });
  });
});

describe('TeachOverlay — leader mode (D8)', () => {
  const LEADER_BRIDGE = { available: true, followerOnly: false, hasLeader: true, busy: false, leaderOn: true };
  const leaderProps = (over = {}) => baseProps({ mode: 'leader', caps: { has_leader: true }, rsBridge: LEADER_BRIDGE, ...over });

  test('bereit, Bewegung window: leader header, state and hint lines, only the record button', () => {
    withSnapshot({ state: 'bereit' });
    render(<TeachOverlay {...leaderProps()} />);
    expect(screen.getByText(DE.TEACH_MODE_LEADER)).toBeInTheDocument();
    expect(screen.queryByText(DE.TEACH_MODE_HAND)).toBeNull();
    expect(screen.getByText(DE.TEACH_STATE_LEADER_READY)).toBeInTheDocument();
    expect(screen.getByText(DE.TEACH_HINT_LEADER)).toBeInTheDocument();
    expect(screen.queryByText(DE.TEACH_KEY_FREE)).toBeNull();
    expect(screen.queryByText(DE.TEACH_KEY_LOCK)).toBeNull();
    expect(screen.queryByRole('button', { name: new RegExp(DE.TEACH_KEY_ZIEL) })).toBeNull();
    expect(screen.queryByRole('button', { name: new RegExp(DE.TEACH_KEY_POSE) })).toBeNull();
    expect(screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_REC) })).toBeEnabled();
    expect(mockHook.props).toMatchObject({ mode: 'leader', kind: 'recording', leaderGone: false, activationBlocked: false });
  });

  test('bereit, Ziel window: only Z, with the light-touch hint; the Position window only P', () => {
    withSnapshot({ state: 'bereit' });
    const { unmount: unmountZiel } = render(<TeachOverlay {...leaderProps({ kind: 'ziel' })} />);
    const z = screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_ZIEL) });
    expect(z).toBeEnabled();
    expect(screen.getByText(DE.TEACH_HINT_LEADER_ZIEL)).toBeInTheDocument();
    // Review round 1 (A6): the light touch is said ONCE — by the hint line,
    // not again under the Z button.
    expect(screen.getAllByText(/leicht an/)).toHaveLength(1);
    expect(within(z).queryByText(/leicht an/)).toBeNull();
    expect(within(screen.getByTestId('teach-actions')).getAllByRole('button')).toHaveLength(1);
    unmountZiel();
    render(<TeachOverlay {...leaderProps({ kind: 'pose' })} />);
    expect(screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_POSE) })).toBeEnabled();
    expect(screen.getByText(DE.TEACH_HINT_LEADER_POSE)).toBeInTheDocument();
    expect(within(screen.getByTestId('teach-actions')).getAllByRole('button')).toHaveLength(1);
  });

  test('aufnahme: the leader recording hint and Stop; no P or Z during a take (D4)', () => {
    withSnapshot({ state: 'aufnahme', elapsedS: 3 });
    render(<TeachOverlay {...leaderProps()} />);
    expect(screen.getByText(DE.TEACH_STATE_REC)).toBeInTheDocument();
    expect(screen.getByText(DE.TEACH_HINT_LEADER_REC)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_STOP) })).toBeEnabled();
    expect(screen.queryByRole('button', { name: new RegExp(DE.TEACH_KEY_ZIEL) })).toBeNull();
    expect(screen.queryByRole('button', { name: new RegExp(DE.TEACH_KEY_POSE) })).toBeNull();
  });

  test('the review never offers a real-arm replay, and keep waits out the grace window', () => {
    const actions = withSnapshot({ state: 'pruefen', take: TAKE, keepHeld: true });
    const { rerender } = render(<TeachOverlay {...leaderProps()} />);
    const review = screen.getByTestId('teach-review');
    expect(within(review).queryByRole('button', { name: DE.TEACH_REVIEW_ON_ROBOT })).toBeNull();
    expect(within(review).getByTestId('teach-review-on-robot-leader'))
      .toHaveTextContent(DE.TEACH_REVIEW_ON_ROBOT_LEADER);
    const held = within(review).getByRole('button', { name: new RegExp(DE.TEACH_LIST_REVIEWING) });
    expect(held).toBeDisabled();
    expect(within(review).queryByRole('button', { name: new RegExp(DE.TEACH_REVIEW_KEEP) })).toBeNull();
    withSnapshot({ state: 'pruefen', take: TAKE, keepHeld: false });
    mockHook.actions = actions;
    rerender(<TeachOverlay {...leaderProps()} />);
    const keepBtn = screen.getByRole('button', { name: new RegExp(DE.TEACH_REVIEW_KEEP) });
    expect(keepBtn).toBeEnabled();
    fireEvent.click(keepBtn);
    expect(actions.keep).toHaveBeenCalledTimes(1);
    expect(actions.previewOnRobot).not.toHaveBeenCalled();
  });

  test.each(['idle', 'activating', 'failed'])('activation %s: the blocked panel replaces the teaching content', (state) => {
    mockActivation.status = { state, step: '', message: '', robotType: 'omx_full', hasLeader: true, required: true };
    withSnapshot({ state: 'bereit' });
    render(<TeachOverlay {...leaderProps()} />);
    expect(screen.getByText(DE.TEACH_BLOCK_NOT_ACTIVE)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: new RegExp(DE.TEACH_KEY_REC) })).toBeNull();
    expect(mockHook.props.activationBlocked).toBe(true);
    // „Fertig (Esc)" stays.
    expect(screen.getByRole('button', { name: `${DE.TEACH_DONE} (Esc)` })).toBeInTheDocument();
  });

  test('activation active or unknown: teaching content, not blocked', () => {
    mockActivation.status = { state: 'active', step: '', message: '', robotType: 'omx_full', hasLeader: true, required: true };
    withSnapshot({ state: 'bereit' });
    render(<TeachOverlay {...leaderProps()} />);
    expect(screen.queryByText(DE.TEACH_BLOCK_NOT_ACTIVE)).toBeNull();
    expect(mockHook.props.activationBlocked).toBe(false);
  });

  test('hand mode never renders the activation gate', () => {
    mockActivation.status = { state: 'idle', step: '', message: '', robotType: 'omx_full', hasLeader: true, required: true };
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.queryByText(DE.TEACH_BLOCK_NOT_ACTIVE)).toBeNull();
    expect(mockHook.props.activationBlocked).toBe(false);
    expect(mockHook.props.leaderGone).toBe(false);
  });

  test('leaderGone needs a POSITIVE follower-only answer; a failed probe is not leader-gone', () => {
    withSnapshot({ state: 'aufnahme' });
    const { rerender } = render(<TeachOverlay {...leaderProps({ rsBridge: { available: false, followerOnly: false, leaderOn: false } })} />);
    expect(mockHook.props.leaderGone).toBe(false);
    expect(screen.queryByText(DE.TEACH_LEADER_GONE)).toBeNull();
    expect(screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_STOP) })).toBeEnabled();
    rerender(<TeachOverlay {...leaderProps({ rsBridge: { available: true, followerOnly: true, leaderOn: false } })} />);
    expect(mockHook.props.leaderGone).toBe(true);
    expect(screen.getByText(DE.TEACH_LEADER_GONE)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_STOP) })).toBeDisabled();
    // Never the hand-mode lock-out banner in leader mode.
    expect(screen.queryByText(DE.TEACH_LEADER_TURNED_ON)).toBeNull();
  });

  test('a take already running: „Alte Aufnahme verwerfen" calls discardStaleLeaderTake', () => {
    const actions = withSnapshot({ state: 'bereit', staleLeaderTake: true });
    render(<TeachOverlay {...leaderProps()} />);
    fireEvent.click(screen.getByRole('button', { name: DE.TEACH_LEADER_DISCARD_OLD }));
    expect(actions.discardStaleLeaderTake).toHaveBeenCalledTimes(1);
  });

  test('✎ rename: every state but aufnahme in leader mode (the follower stays torqued)', () => {
    ['bereit', 'pruefen', 'abschluss'].forEach((st) => expect(teachRenameEnabled(st, 'none', 'leader')).toBe(true));
    expect(teachRenameEnabled('aufnahme', 'none', 'leader')).toBe(false);
    expect(teachRenameEnabled('aufnahme', 'none')).toBe(false);
    expect(teachRenameEnabled('fest', 'none')).toBe(true);
  });
});

describe('TeachOverlay — leader mode with the real session hook (D8)', () => {
  const LEADER_BRIDGE = { available: true, followerOnly: false, hasLeader: true, busy: false, leaderOn: true };
  const leaderProps = (over = {}) => baseProps({ mode: 'leader', caps: { has_leader: true }, rsBridge: LEADER_BRIDGE, ...over });
  function pendingOf(fn) {
    const pending = [];
    fn.mockImplementation(() => new Promise((resolve) => { pending.push(resolve); }));
    return pending;
  }
  const key = (k) => {
    const ev = new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true });
    act(() => { screen.getByRole('dialog').dispatchEvent(ev); });
    return ev;
  };

  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  test('a collision during a take toasts TEACH_COLLISION_DISCARDED and cancels it', async () => {
    const rec = pendingOf(mockRos.recordControl);
    const props = leaderProps();
    const { rerender } = render(<TeachOverlay {...props} />);
    key(' ');
    await act(async () => { await flush(); });
    expect(mockRos.recordControl).toHaveBeenCalledWith('start_leader');
    await act(async () => { rec[0]({ success: true }); await flush(); });
    expect(screen.getByText(DE.TEACH_HINT_LEADER_REC)).toBeInTheDocument();
    setState({ collision: true });
    rerender(<TeachOverlay {...props} />);
    await act(async () => { await flush(); });
    expect(toast.error).toHaveBeenCalledWith(DE.TEACH_COLLISION_DISCARDED);
    expect(mockRos.recordControl).toHaveBeenLastCalledWith('cancel_leader');
    expect(mockRos.handGuide).not.toHaveBeenCalled();
  });

  test('„Fertig" never offers the home glide in leader mode', async () => {
    const props = leaderProps();
    render(<TeachOverlay {...props} />);
    key('Escape');
    await act(async () => { await flush(); });
    expect(props.onClose).toHaveBeenCalledTimes(1);
    expect(mockGlide.offer).not.toHaveBeenCalled();
    expect(mockRos.handGuide).not.toHaveBeenCalled();
  });

  test('not activated: Space sends nothing behind the panel, Esc still closes', async () => {
    mockActivation.status = { state: 'idle', step: '', message: '', robotType: 'omx_full', hasLeader: true, required: true };
    const props = leaderProps();
    render(<TeachOverlay {...props} />);
    await act(async () => { await flush(); });
    key(' ');
    key('p');
    key('z');
    await act(async () => { await flush(); });
    expect(mockRos.recordControl).not.toHaveBeenCalled();
    expect(mockRos.capturePose).not.toHaveBeenCalled();
    key('Escape');
    await act(async () => { await flush(); });
    expect(props.onClose).toHaveBeenCalledTimes(1);
  });
});

// R7 (fixed 2026-09-15): a rig that may have a leader, with a bridge that cannot
// report the leader state, gets a German notice and no NEW teaching until it
// answers; exits and an in-flight take stay available.
describe('TeachOverlay — leader status unknown (R7)', () => {
  const PENDING = { available: false, followerOnly: false, hasLeader: undefined, busy: false, leaderOn: false, probed: false };
  const DOWN = { ...PENDING, probed: true };
  const FOLLOWER = { available: true, followerOnly: true, hasLeader: true, busy: false, leaderOn: false, probed: true };
  const OMX_FULL = { has_leader: true };
  const btn = (label) => screen.getByRole('button', { name: new RegExp(label) });
  const notice = () => screen.queryByTestId('teach-leader-status');

  test.each([
    ['recording', DE.TEACH_KEY_REC], ['pose', DE.TEACH_KEY_POSE], ['ziel', DE.TEACH_KEY_ZIEL],
  ])('pending %s window: „Roboterstatus wird geprüft …", no mode, its one button disabled, no F, Fertig works', (kind, own) => {
    const actions = withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps({ kind, mode: 'pending', caps: OMX_FULL, rsBridge: PENDING })} />);
    expect(screen.getByRole('dialog', { name: TEACH_KIND_LABEL_DE[kind] })).toBeInTheDocument();
    expect(notice()).toHaveTextContent('Roboterstatus wird geprüft …');
    expect(notice()).toHaveAttribute('role', 'status');
    expect(screen.queryByText(DE.TEACH_MODE_HAND)).toBeNull();
    expect(screen.queryByText(DE.TEACH_MODE_LEADER)).toBeNull();
    expect(screen.getByTestId('teach-state-line')).toHaveTextContent('');
    expect(screen.queryByText(DE.TEACH_HINT_LOCKED)).toBeNull();
    const buttons = within(screen.getByTestId('teach-actions')).getAllByRole('button');
    expect(buttons).toHaveLength(1);
    expect(buttons[0]).toHaveAccessibleName(new RegExp(own));
    expect(buttons[0]).toBeDisabled();
    expect(screen.queryByText(DE.TEACH_KEY_FREE)).toBeNull();
    expect(mockHook.props).toMatchObject({ mode: 'pending', leaderStatusUnknown: true });
    const done = screen.getByRole('button', { name: `${DE.TEACH_DONE} (Esc)` });
    expect(done).toBeEnabled();
    fireEvent.click(done);
    expect(actions.finish).toHaveBeenCalledTimes(1);
  });

  test.each([
    ['recording', DE.TEACH_KEY_REC], ['pose', DE.TEACH_KEY_POSE], ['ziel', DE.TEACH_KEY_ZIEL],
  ])('hand mode, %s window, bridge answered unavailable (Windows): the EduBotics-program notice, new teaching disabled', (kind, own) => {
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps({ kind, caps: OMX_FULL, rsBridge: DOWN })} />);
    expect(notice()).toHaveTextContent(
      'Leader-Status unbekannt — das EduBotics-Programm auf diesem PC antwortet nicht. '
      + 'Vormachen ist gesperrt, bis es wieder antwortet.');
    expect(notice()).toHaveAttribute('role', 'alert');
    for (const label of [own, DE.TEACH_KEY_FREE]) {
      expect(btn(label)).toBeDisabled();
    }
    expect(mockHook.props.leaderStatusUnknown).toBe(true);
  });

  test.each([
    ['Pi mode', { piMode: true }], ['the native app\'s window', { piMode: false, systemHost: true }],
  ])('%s: the Roboter-Dienst / System-Seite notice', (_, host) => {
    Object.assign(mockPi, host);
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps({ caps: OMX_FULL, rsBridge: DOWN })} />);
    expect(notice()).toHaveTextContent(
      'Leader-Status unbekannt — der Roboter-Dienst antwortet nicht. Bitte die System-Seite prüfen. '
      + 'Vormachen ist gesperrt, bis er wieder antwortet.');
    expect(notice()).not.toHaveTextContent('EduBotics-Programm');
  });

  test('the notice follows the live polls: pending → unavailable → answered (notice gone, teaching enabled)', () => {
    withSnapshot({ state: 'fest' });
    const { rerender } = render(<TeachOverlay {...baseProps({ caps: OMX_FULL, rsBridge: PENDING })} />);
    expect(notice()).toHaveTextContent(DE.TEACH_LEADER_STATUS_PENDING);
    rerender(<TeachOverlay {...baseProps({ caps: OMX_FULL, rsBridge: DOWN })} />);
    expect(notice()).toHaveTextContent(DE.TEACH_LEADER_STATUS_UNKNOWN);
    rerender(<TeachOverlay {...baseProps({ caps: OMX_FULL, rsBridge: FOLLOWER })} />);
    expect(notice()).toBeNull();
    expect(btn(DE.TEACH_KEY_REC)).toBeEnabled();
    expect(btn(DE.TEACH_KEY_FREE)).toBeEnabled();
    expect(mockHook.props.leaderStatusUnknown).toBe(false);
  });

  test.each(['omx_follower', 'v1_studio'])('%s (has_leader false): never blocked, no notice', () => {
    withSnapshot({ state: 'fest' });
    const { unmount: unmountRec } = render(<TeachOverlay {...baseProps({ caps: { has_leader: false }, rsBridge: PENDING })} />);
    expect(notice()).toBeNull();
    expect(btn(DE.TEACH_KEY_REC)).toBeEnabled();
    expect(mockHook.props.leaderStatusUnknown).toBe(false);
    unmountRec();
    render(<TeachOverlay {...baseProps({ kind: 'pose', caps: { has_leader: false }, rsBridge: PENDING })} />);
    expect(btn(DE.TEACH_KEY_POSE)).toBeEnabled();
  });

  test('an in-flight hand take is not interrupted: Stop and F stay enabled, review keep/discard stay', () => {
    withSnapshot({ state: 'aufnahme', elapsedS: 4 });
    const { rerender } = render(<TeachOverlay {...baseProps({ caps: OMX_FULL, rsBridge: DOWN })} />);
    expect(btn(DE.TEACH_KEY_STOP)).toBeEnabled();
    expect(screen.queryByRole('button', { name: new RegExp(DE.TEACH_KEY_POSE) })).toBeNull();
    expect(screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_LOCK) })).toBeEnabled();
    withSnapshot({ state: 'pruefen', take: TAKE, relock: 'ok' });
    rerender(<TeachOverlay {...baseProps({ caps: OMX_FULL, rsBridge: DOWN })} />);
    const review = screen.getByTestId('teach-review');
    expect(within(review).getByRole('button', { name: new RegExp(DE.TEACH_REVIEW_KEEP) })).toBeEnabled();
    expect(within(review).getByRole('button', { name: new RegExp(DE.TEACH_REVIEW_DISCARD) })).toBeEnabled();
    expect(within(review).getByRole('button', { name: new RegExp(DE.TEACH_REVIEW_AGAIN) })).toBeDisabled();
    expect(within(review).getByRole('button', { name: DE.TEACH_REVIEW_ON_ROBOT })).toBeDisabled();
  });

  test('an in-flight leader take is not interrupted: Stop enabled, no leader-gone', () => {
    withSnapshot({ state: 'aufnahme', elapsedS: 2 });
    render(<TeachOverlay {...baseProps({ mode: 'leader', caps: OMX_FULL, rsBridge: DOWN })} />);
    expect(notice()).toHaveTextContent(DE.TEACH_LEADER_STATUS_UNKNOWN);
    expect(btn(DE.TEACH_KEY_STOP)).toBeEnabled();
    expect(within(screen.getByTestId('teach-actions')).getAllByRole('button')).toHaveLength(1);
    expect(mockHook.props).toMatchObject({ leaderGone: false, leaderStatusUnknown: true });
    expect(screen.queryByText(DE.TEACH_LEADER_GONE)).toBeNull();
  });
});

describe('TeachOverlay — leader status unknown with the real session hook (R7)', () => {
  const PENDING = { available: false, followerOnly: false, hasLeader: undefined, busy: false, leaderOn: false, probed: false };
  const DOWN = { ...PENDING, probed: true };
  const key = (k) => {
    const ev = new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true });
    act(() => { screen.getByRole('dialog').dispatchEvent(ev); });
    return ev;
  };

  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  test('pending: keys send nothing, a live-leader answer shows no lock-out banner, Esc closes without a glide', async () => {
    const props = baseProps({ mode: 'pending', caps: { has_leader: true }, rsBridge: PENDING });
    const { rerender } = render(<TeachOverlay {...props} />);
    for (const k of [' ', 'f', 'p', 'z']) key(k);
    await act(async () => { vi.advanceTimersByTime(4000); await flush(); });
    expect(mockRos.handGuide).not.toHaveBeenCalled();
    expect(mockRos.recordControl).not.toHaveBeenCalled();
    expect(mockRos.capturePose).not.toHaveBeenCalled();
    rerender(<TeachOverlay {...props} rsBridge={{ ...PENDING, available: true, leaderOn: true, probed: true }} />);
    await act(async () => { await flush(); });
    expect(screen.queryByText(DE.TEACH_LEADER_TURNED_ON)).toBeNull();
    expect(toast.error).not.toHaveBeenCalledWith(DE.TEACH_LEADER_TURNED_ON);
    key('Escape');
    await act(async () => { await flush(); });
    expect(props.onClose).toHaveBeenCalledTimes(1);
    expect(mockGlide.offer).not.toHaveBeenCalled();
  });

  test('hand mode, bridge gone mid-take: Space still stops the take; the next Space starts nothing', async () => {
    mockRos.recordControl.mockResolvedValueOnce({ success: true, message: 'Aufnahme läuft.' });
    const props = baseProps({ caps: { has_leader: true } });
    const { rerender } = render(<TeachOverlay {...props} />);
    key(' ');
    await act(async () => { vi.advanceTimersByTime(3000); await flush(); });
    expect(mockRos.recordControl).toHaveBeenCalledWith('start');
    expect(screen.getByText(DE.TEACH_STATE_REC)).toBeInTheDocument();
    rerender(<TeachOverlay {...props} rsBridge={DOWN} />);
    await act(async () => { vi.advanceTimersByTime(1000); await flush(); });
    expect(screen.getByTestId('teach-leader-status')).toHaveTextContent(DE.TEACH_LEADER_STATUS_UNKNOWN);
    expect(mockRos.recordControl).toHaveBeenCalledTimes(1);
    mockRos.recordControl.mockResolvedValueOnce({ success: false, message: '', points_json: '' });
    mockRos.handGuide.mockResolvedValueOnce({ success: true });
    key(' ');
    await act(async () => { await flush(); });
    expect(mockRos.recordControl).toHaveBeenLastCalledWith('stop');
    await act(async () => { vi.advanceTimersByTime(500); await flush(); });
    key(' ');
    await act(async () => { vi.advanceTimersByTime(4000); await flush(); });
    expect(mockRos.recordControl).toHaveBeenCalledTimes(2);
  });
});


// The kind contract on screen (owner decision D1, D10): each window renders
// only its own buttons, its own title with its kind icon, and hints that name
// only its own keys.
describe('TeachOverlay — one focused window per kind', () => {
  const LEADER_BRIDGE = { available: true, followerOnly: false, hasLeader: true, busy: false, leaderOn: true };
  const actionNames = () => within(screen.getByTestId('teach-actions')).getAllByRole('button')
    .map((b) => b.textContent);

  test.each([
    ['recording', 'hand', 'fest', [DE.TEACH_KEY_REC, DE.TEACH_KEY_FREE]],
    ['pose', 'hand', 'fest', [DE.TEACH_KEY_POSE, DE.TEACH_KEY_FREE]],
    ['ziel', 'hand', 'fest', [DE.TEACH_KEY_ZIEL, DE.TEACH_KEY_FREE]],
    ['pose', 'hand', 'frei', [DE.TEACH_KEY_POSE, DE.TEACH_KEY_LOCK]],
    ['ziel', 'hand', 'frei', [DE.TEACH_KEY_ZIEL, DE.TEACH_KEY_LOCK]],
    ['recording', 'leader', 'bereit', [DE.TEACH_KEY_REC]],
    ['pose', 'leader', 'bereit', [DE.TEACH_KEY_POSE]],
    ['ziel', 'leader', 'bereit', [DE.TEACH_KEY_ZIEL]],
  ])('%s window, %s mode, %s: exactly %j', (kind, mode, state, labels) => {
    withSnapshot({ state });
    const over = mode === 'leader' ? { mode, caps: { has_leader: true }, rsBridge: LEADER_BRIDGE } : {};
    render(<TeachOverlay {...baseProps({ kind, ...over })} />);
    const names = actionNames();
    expect(names).toHaveLength(labels.length);
    labels.forEach((label, i) => expect(names[i]).toContain(label));
    for (const b of within(screen.getByTestId('teach-actions')).getAllByRole('button')) {
      expect(b).toBeEnabled();
    }
  });

  test.each([['recording', 'record'], ['pose', 'pose'], ['ziel', 'ziel']])(
    'the %s window is titled with its kind and carries the %s icon',
    (kind, icon) => {
      withSnapshot({ state: 'fest' });
      render(<TeachOverlay {...baseProps({ kind })} />);
      const dialog = screen.getByRole('dialog', { name: TEACH_KIND_LABEL_DE[kind] });
      const title = within(dialog).getByRole('heading', { level: 2 });
      // eslint-disable-next-line testing-library/no-node-access
      expect(title.querySelector(`svg[data-icon="${icon}"]`)).not.toBeNull();
      expect(title).toHaveTextContent(TEACH_KIND_LABEL_DE[kind]);
    },
  );

  test.each([
    ['recording', 'fest', DE.TEACH_HINT_LOCKED], ['recording', 'frei', DE.TEACH_HINT_FREE],
    ['pose', 'fest', DE.TEACH_HINT_LOCKED_POSE], ['pose', 'frei', DE.TEACH_HINT_FREE_POSE],
    ['ziel', 'fest', DE.TEACH_HINT_LOCKED_ZIEL], ['ziel', 'frei', DE.TEACH_HINT_FREE_ZIEL],
  ])('%s window, %s: the hint %j', (kind, state, hint) => {
    withSnapshot({ state });
    render(<TeachOverlay {...baseProps({ kind })} />);
    expect(screen.getByText(hint)).toBeInTheDocument();
  });

  test('every hint of a window names only its own keys', () => {
    const noOther = {
      recording: [/\bP\b/, /\bZ\b/],
      pose: [/Leertaste/, /\bZ\b/],
      ziel: [/Leertaste/, /\bP\b/],
    };
    const hints = {
      recording: [DE.TEACH_HINT_LOCKED, DE.TEACH_HINT_FREE, DE.TEACH_HINT_REC, DE.TEACH_HINT_LEADER, DE.TEACH_HINT_LEADER_REC],
      pose: [DE.TEACH_HINT_LOCKED_POSE, DE.TEACH_HINT_FREE_POSE, DE.TEACH_HINT_LEADER_POSE],
      ziel: [DE.TEACH_HINT_LOCKED_ZIEL, DE.TEACH_HINT_FREE_ZIEL, DE.TEACH_HINT_LEADER_ZIEL],
    };
    for (const [kind, list] of Object.entries(hints)) {
      for (const hint of list) {
        expect(hint).toMatch(/\S/);
        for (const re of noOther[kind]) expect(hint).not.toMatch(re);
      }
    }
    expect(DE.TEACH_HINT_DONE).not.toMatch(/✎/);
  });

  // Review round 1 (A3): the kind AND inside the cells is defence in depth
  // (the grid renders only offered buttons), so it is pinned on its own.
  describe('teachActionCells: a key the window does not offer is never enabled', () => {
    const LIVE = { online: true, canStartNew: true, relock: 'none' };
    test.each([
      ['recording', 'hand', 'fest', { space: true, f: true, p: false, z: false }],
      ['pose', 'hand', 'fest', { space: false, f: true, p: true, z: false }],
      ['ziel', 'hand', 'frei', { space: false, f: true, p: false, z: true }],
      ['recording', 'leader', 'bereit', { space: true, f: false, p: false, z: false }],
      ['pose', 'leader', 'bereit', { space: false, f: false, p: true, z: false }],
      ['ziel', 'leader', 'bereit', { space: false, f: false, p: false, z: true }],
      ['recording', 'pending', 'fest', { space: false, f: false, p: false, z: false }],
      [undefined, 'hand', 'fest', { space: false, f: false, p: false, z: false }],
    ])('%s window, %s mode, %s', (kind, mode, state, expected) => {
      expect(teachActionCells({
        kind, mode, state, ...LIVE, canStartNew: mode === 'pending' ? false : LIVE.canStartNew,
      })).toEqual(expected);
    });

    test('offline: only the stop-like cells may stay enabled, and never for a foreign key', () => {
      expect(teachActionCells({
        kind: 'pose', mode: 'hand', state: 'frei', relock: 'none', online: false, canStartNew: false,
      })).toEqual({ space: false, f: false, p: false, z: false });
      expect(teachActionCells({
        kind: 'pose', mode: 'hand', state: 'aufnahme', relock: 'none', online: true, canStartNew: true,
      })).toEqual({ space: false, f: true, p: false, z: false });
    });
  });

  // Review round 1 (B2): the Stopp during a take is a SOLID square, like the
  // run bar's and the ControlPanel's.
  test('during a take the Stopp button draws the filled stop icon', () => {
    withSnapshot({ state: 'aufnahme', elapsedS: 2 });
    render(<TeachOverlay {...baseProps()} />);
    const stop = screen.getByRole('button', { name: new RegExp(DE.TEACH_KEY_STOP) });
    // eslint-disable-next-line testing-library/no-node-access
    const svg = stop.querySelector('svg[data-icon="stop"]');
    expect(svg).not.toBeNull();
    expect(svg.getAttribute('fill')).toBe('currentColor');
  });

  // Review round 1 (B4): at 910 CSS px „Aufnahme" + „Leertaste" overflowed the
  // button; the label may shrink and wrap, the key hint never.
  test('an action button\'s label can shrink and its key hint cannot', () => {
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps()} />);
    for (const b of within(screen.getByTestId('teach-actions')).getAllByRole('button')) {
      expect(b.className).toMatch(/\bmin-w-0\b/);
      const label = within(b).getByTestId('teach-action-label');
      expect(label.className).toMatch(/\bmin-w-0\b/);
      expect(label.className).toMatch(/\bbreak-words\b/);
      // eslint-disable-next-line testing-library/no-node-access
      expect(b.querySelector('kbd').className).toMatch(/\bshrink-0\b/);
    }
  });

  test('no highlight ring: the retired `focus` cue is gone', () => {
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps({ kind: 'pose' })} />);
    for (const b of screen.getAllByRole('button')) {
      expect(b.className).not.toMatch(/ring-4/);
    }
  });

  test('the mode chip carries the hand, or the REAL leader arm of the robot the student started with', () => {
    setState({ robotProfile: 'omx_full' });
    withSnapshot({ state: 'fest' });
    const { unmount: unmountHand } = render(<TeachOverlay {...baseProps()} />);
    const badge = screen.getByText(DE.TEACH_MODE_HAND).parentElement; // eslint-disable-line testing-library/no-node-access
    expect(badge.querySelector('svg[data-icon="hand"]')).not.toBeNull(); // eslint-disable-line testing-library/no-node-access
    unmountHand();
    withSnapshot({ state: 'bereit' });
    render(<TeachOverlay {...baseProps({ mode: 'leader', caps: { has_leader: true }, rsBridge: LEADER_BRIDGE })} />);
    const leader = screen.getByText(DE.TEACH_MODE_LEADER).parentElement; // eslint-disable-line testing-library/no-node-access
    expect(leader.querySelector('[data-robot-glyph="omx_l"]')).not.toBeNull(); // eslint-disable-line testing-library/no-node-access
    // The „ECHTER ROBOTER" badge beside it draws the follower arm of the same robot.
    expect(screen.getByTestId('mode-badge').querySelector('[data-robot-glyph="omx_f"]')).not.toBeNull(); // eslint-disable-line testing-library/no-node-access
  });

  test('an unknown profile draws no robot at all: the chip and the badge keep their words', () => {
    setState({ robotProfile: '' });
    withSnapshot({ state: 'bereit' });
    render(<TeachOverlay {...baseProps({ mode: 'leader', caps: { has_leader: true }, rsBridge: LEADER_BRIDGE })} />);
    expect(document.querySelector('[data-robot-glyph]')).toBeNull(); // eslint-disable-line testing-library/no-node-access
    expect(screen.getByText(DE.TEACH_MODE_LEADER)).toBeInTheDocument();
    expect(screen.getByTestId('mode-badge')).toBeInTheDocument();
  });
});

// R0-5: the window redesign. What exists and what is enabled is still decided
// by teachKeyOffered + teachActionCells (the kind-contract tests above); these
// pin how it looks per state.
describe('TeachOverlay — the redesigned window (R0-5)', () => {
  const variantOf = (label) => screen.getByRole('button', { name: new RegExp(label) }).getAttribute('data-variant');

  test('the card is content-sized and framed orange, and carries the static real-robot mode badge', () => {
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps()} />);
    const card = screen.getByTestId('teach-card');
    expect(card.className).toContain('border-4');
    expect(card.className).toContain('border-[#EA580C]');
    expect(card.className).toContain('my-auto');
    expect(card.className.split(/\s+/)).not.toContain('h-full');
    const badge = within(card).getByTestId('mode-badge');
    expect(badge).toHaveTextContent(/^ECHTER ROBOTER$/);
    // Static: no run state, whatever runs.
    // eslint-disable-next-line testing-library/no-node-access
    expect(badge.querySelector('[data-icon="dot"]')).toBeNull();
    // The root keeps its attributes.
    const root = screen.getByTestId('teach-overlay');
    expect(root).toHaveAttribute('role', 'dialog');
    expect(root).toHaveAttribute('aria-labelledby', 'teach-title');
    expect(root.className).toBe('fixed inset-0 z-[55] flex bg-slate-900/70 p-2 outline-none sm:p-6');
  });

  test.each(['fest', 'frei', 'aufnahme'])('Bewegung window, %s: the record button is red, F an outline', (state) => {
    withSnapshot({ state, elapsedS: 3 });
    render(<TeachOverlay {...baseProps()} />);
    const space = within(screen.getByTestId('teach-actions')).getAllByRole('button')[0];
    expect(space).toHaveAttribute('data-variant', 'record');
    expect(space.className).toContain('bg-red-600');
    expect(space.className).toContain('text-white');
    expect(variantOf(state === 'fest' ? DE.TEACH_KEY_FREE : DE.TEACH_KEY_LOCK)).toBe('secondary');
  });

  test('countdown: the red button stays', () => {
    withSnapshot({ state: 'countdown', countdownLeft: 2 });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.getByText(formatDe(DE.TEACH_COUNTDOWN, 2))).toBeInTheDocument();
    expect(variantOf(DE.TEACH_KEY_REC)).toBe('record');
  });

  test.each([['pose', DE.TEACH_KEY_POSE], ['ziel', DE.TEACH_KEY_ZIEL]])(
    '%s window: its capture button is the filled accent one, F an outline',
    (kind, label) => {
      withSnapshot({ state: 'fest' });
      render(<TeachOverlay {...baseProps({ kind })} />);
      expect(variantOf(label)).toBe('primary');
      expect(screen.getByRole('button', { name: new RegExp(label) }).className).toContain('bg-[var(--accent)]');
      expect(variantOf(DE.TEACH_KEY_FREE)).toBe('secondary');
    },
  );

  test('a pending window\'s one disabled button is plain', () => {
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps({
      mode: 'pending',
      caps: { has_leader: true },
      rsBridge: {
        available: false, followerOnly: false, hasLeader: undefined, busy: false, leaderOn: false, probed: false,
      },
    })}
    />);
    const [only] = within(screen.getByTestId('teach-actions')).getAllByRole('button');
    expect(only).toBeDisabled();
    expect(only).toHaveAttribute('data-variant', 'secondary');
  });

  test('leader bereit: the Bewegung window\'s button is red, no F', () => {
    withSnapshot({ state: 'bereit' });
    render(<TeachOverlay {...baseProps({
      mode: 'leader',
      caps: { has_leader: true },
      rsBridge: {
        available: true, followerOnly: false, hasLeader: true, busy: false, leaderOn: true,
      },
    })}
    />);
    expect(variantOf(DE.TEACH_KEY_REC)).toBe('record');
    expect(screen.queryByRole('button', { name: new RegExp(DE.TEACH_KEY_FREE) })).toBeNull();
  });

  test('aufnahme: a REC pill, „mm:ss / 02:00" and a progressbar to the limit', () => {
    withSnapshot({ state: 'aufnahme', elapsedS: 7.8 });
    render(<TeachOverlay {...baseProps()} />);
    const pill = screen.getByRole('status');
    expect(pill).toHaveTextContent(DE.TEACH_REC_BADGE);
    // eslint-disable-next-line testing-library/no-node-access
    expect(pill.querySelector('svg[data-icon="liveRecording"]')).not.toBeNull();
    expect(screen.getByTestId('teach-rec-progress')).toHaveTextContent('00:07 / 02:00');
    expect(screen.getByTestId('teach-rec-progress')).not.toHaveAttribute('aria-live');
    const bar = screen.getByRole('progressbar', { name: DE.TEACH_REC_PROGRESS_ARIA });
    expect(bar).toHaveAttribute('aria-valuemin', '0');
    expect(bar).toHaveAttribute('aria-valuemax', '120');
    expect(bar).toHaveAttribute('aria-valuenow', '7');
    // eslint-disable-next-line testing-library/no-node-access
    expect(bar.firstChild.style.width).toBe(`${(7.8 / 120) * 100}%`);
    expect(variantOf(DE.TEACH_KEY_STOP)).toBe('record');
  });

  test('no REC row outside a take', () => {
    withSnapshot({ state: 'fest' });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.queryByTestId('teach-rec')).toBeNull();
    expect(screen.queryByRole('progressbar')).toBeNull();
  });

  test.each(['pruefen', 'vorschau'])('%s: „Bewegung prüfen", no action row, „Behalten" filled, no point count', (state) => {
    withSnapshot({ state, relock: 'ok', take: TAKE });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.getByTestId('teach-state-line')).toHaveTextContent('Bewegung prüfen');
    expect(screen.queryByTestId('teach-actions')).toBeNull();
    expect(variantOf(DE.TEACH_REVIEW_KEEP)).toBe('primary');
    for (const label of [DE.TEACH_REVIEW_AGAIN, DE.TEACH_REVIEW_DISCARD]) {
      expect(variantOf(label)).toBe('secondary');
    }
    expect(screen.getByText(formatDe(DE.TEACH_REVIEW_META, 'Bewegung 1', '1,2'))).toBeInTheDocument();
    expect(screen.queryByText(/Punkte/)).toBeNull();
  });

  test('pruefen with a failed re-lock: the banner carries the F path', () => {
    const actions = withSnapshot({ state: 'pruefen', relock: 'failed', take: TAKE });
    render(<TeachOverlay {...baseProps()} />);
    expect(screen.queryByTestId('teach-actions')).toBeNull();
    const banner = screen.getByRole('alert');
    fireEvent.click(within(banner).getByRole('button', { name: DE.TEACH_KEY_LOCK }));
    expect(actions.lock).toHaveBeenCalledTimes(1);
  });

  test('abschluss: „Schließen" is no longer the filled button; „Als Programm einfügen" is', () => {
    withSnapshot({ state: 'abschluss' });
    render(<TeachOverlay {...baseProps()} />);
    expect(variantOf(DE.TEACH_CLOSE)).toBe('secondary');
    expect(variantOf(DE.TEACH_CONTINUE)).toBe('secondary');
    const insert = screen.getByRole('button', { name: formatDe(DE.TEACH_INSERT, 0) });
    expect(insert).toHaveAttribute('data-variant', 'primary');
    expect(insert.className).toContain('bg-[var(--accent)]');
    expect(insert.className).toContain('text-white');
    expect(insert).toBeDisabled();
  });
});

// R0-5: what „Als Programm einfügen" wrote is highlighted once the window has
// closed (the editor is hidden behind it before).
describe('TeachOverlay — the insert flash after closing', () => {
  function fakeDoc(result) {
    return {
      kind: 'blockly',
      language: '',
      workspace: null,
      getStore: () => mockStore,
      takenPlaceNames: () => [],
      insertProgram: vi.fn(async () => result),
      flashInserted: vi.fn(() => true),
    };
  }
  async function keepTwo() {
    workflowApi.createTrajectory.mockResolvedValue({ id: 't' });
    await act(async () => {
      mockHook.props.onKeep(TAKE);
      mockHook.props.onKeep(TAKE);
      await flush();
    });
  }

  test('a successful insert is flashed on unmount, not before', async () => {
    withSnapshot({ state: 'abschluss' });
    const result = { blockId: 'b1', count: 2, blockIds: ['b1', 'r1', 'b2'] };
    const doc = fakeDoc(result);
    const { unmount } = render(<TeachOverlay {...baseProps({ assetDoc: doc })} />);
    await keepTwo();
    fireEvent.click(screen.getByRole('button', { name: formatDe(DE.TEACH_INSERT, 2) }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith(formatDe(DE.TEACH_INSERT_DONE, 2)));
    expect(doc.flashInserted).not.toHaveBeenCalled();
    unmount();
    expect(doc.flashInserted).toHaveBeenCalledTimes(1);
    expect(doc.flashInserted).toHaveBeenCalledWith(result);
  });

  // F2 (verification round 1): in hand mode „Fertig" offers the home glide,
  // whose blurred warning and glide cover the editor for longer than the
  // flash lasts — so the flash waits until the prompt is gone.
  test('a home-glide prompt on screen holds the flash until it has gone', async () => {
    withSnapshot({ state: 'abschluss' });
    const queued = [];
    mockGlide.after.mockImplementation((fn) => { queued.push(fn); });
    const result = { blockId: 'b1', count: 2, blockIds: ['b1', 'r1', 'b2'] };
    const doc = fakeDoc(result);
    const { unmount } = render(<TeachOverlay {...baseProps({ assetDoc: doc })} />);
    await keepTwo();
    fireEvent.click(screen.getByRole('button', { name: formatDe(DE.TEACH_INSERT, 2) }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith(formatDe(DE.TEACH_INSERT_DONE, 2)));
    unmount();
    expect(mockGlide.after).toHaveBeenCalledTimes(1);
    expect(doc.flashInserted).not.toHaveBeenCalled();
    // The prompt resolved: now the student sees it.
    queued.forEach((fn) => fn());
    expect(doc.flashInserted).toHaveBeenCalledTimes(1);
    expect(doc.flashInserted).toHaveBeenCalledWith(result);
  });

  test('nothing inserted, a refused insert, or a document without flashInserted: nothing is flashed, nothing throws', async () => {
    withSnapshot({ state: 'abschluss' });
    const idle = fakeDoc({ count: 2 });
    const { unmount: unmountIdle } = render(<TeachOverlay {...baseProps({ assetDoc: idle })} />);
    unmountIdle();
    expect(idle.flashInserted).not.toHaveBeenCalled();

    const refused = fakeDoc({ count: 0, error: 'Hier nicht.' });
    const { unmount: unmountRefused } = render(<TeachOverlay {...baseProps({ assetDoc: refused })} />);
    await keepTwo();
    fireEvent.click(screen.getByRole('button', { name: formatDe(DE.TEACH_INSERT, 2) }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Hier nicht.'));
    unmountRefused();
    expect(refused.flashInserted).not.toHaveBeenCalled();

    const old = { ...fakeDoc({ blockId: 'b1', count: 2, blockIds: ['b1'] }), flashInserted: undefined };
    const { unmount: unmountOld } = render(<TeachOverlay {...baseProps({ assetDoc: old })} />);
    await keepTwo();
    fireEvent.click(screen.getByRole('button', { name: formatDe(DE.TEACH_INSERT, 2) }));
    await waitFor(() => expect(old.insertProgram).toHaveBeenCalled());
    expect(() => unmountOld()).not.toThrow();
  });
});
