/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The Blockly canvas never loses the student's edits when it mounts again
// (release 2.41.12, verification B1). It unmounts whenever the real robot's
// calibration state leaves `ok`, the calibration panel is opened or the
// gallery is shown, and it used to mount again from the JSON the document
// OPENED with: the canvas showed X while the store held the edit Y, and the
// next edit saved over Y. A new robot link no longer clears the calibration
// state at all, and every remount starts from the document's latest content.
// The verifier's probe harness: a react-redux stand-in whose dispatch applies
// the two actions that matter here, and the REAL connection manager over a
// roslib double.

import React from 'react';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import WorkshopPage from '../WorkshopPage';
import rosConnectionManager from '../../utils/rosConnectionManager';
import { fakeRoslib } from '../../utils/__tests__/fakeRoslib';

let mockState;
const mockDispatch = vi.fn();
const mockListeners = vi.hoisted(() => new Set());
vi.mock('react-redux', async () => {
  const R = await import('react');
  return {
    __esModule: true,
    useSelector: (sel) => {
      const [, force] = R.useReducer((x) => x + 1, 0);
      R.useEffect(() => { mockListeners.add(force); return () => mockListeners.delete(force); }, []);
      return sel(mockState);
    },
    useDispatch: () => mockDispatch,
  };
});

const mockMounts = vi.hoisted(() => ({ list: [], props: null }));
vi.mock('../../components/Workshop/BlocklyWorkspace', async () => {
  const R = await import('react');
  // Records the JSON each MOUNT of the canvas starts from.
  function MockBlocklyWorkspace(props) {
    mockMounts.props = props;
    R.useEffect(() => { mockMounts.list.push(props.initialJson); }, []);
    return <div data-testid="blockly-workspace" />;
  }
  return { __esModule: true, default: MockBlocklyWorkspace };
});
// The dock renders its 3D tab, so the twin's props can be read.
vi.mock('../../components/Workshop/RightDock', () => ({
  __esModule: true,
  default: ({ tabs }) => (
    <div data-testid="right-dock">
      {(tabs || []).filter((t) => t.id === '3d').map((t) => <div key={t.id}>{t.render()}</div>)}
    </div>
  ),
}));
const mockTwin = vi.hoisted(() => ({ props: null }));
vi.mock('../../components/UrdfTwin', () => ({
  __esModule: true,
  default: (props) => {
    mockTwin.props = props;
    return <div data-testid="urdf-twin" />;
  },
}));
vi.mock('../../components/Workshop/SimStage', () => ({ __esModule: true, default: () => <div data-testid="sim-stage" /> }));
const mockPanel = vi.hoisted(() => ({ props: null }));
vi.mock('../../components/Workshop/calibration/CalibrationPanel', () => ({
  __esModule: true,
  default: (props) => {
    mockPanel.props = props;
    return <div data-testid="calib-panel" />;
  },
}));
vi.mock('../../components/Workshop/LeaderToggle', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../components/Workshop/RunControls', () => ({ __esModule: true, default: () => <div data-testid="run-controls" /> }));
vi.mock('../../components/Workshop/CameraFeedOverlay', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../components/Workshop/TemplatePicker', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../components/Workshop/ToolbarButtons', () => ({
  __esModule: true,
  default: ({ leading, extra }) => <div data-testid="toolbar-buttons">{leading}{extra}</div>,
}));
vi.mock('../../components/Workshop/DebugPanel', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../components/Workshop/GalleryTab', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../components/Workshop/SkillmapPlayer', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../components/Workshop/VersionHistoryDropdown', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../components/Workshop/teach/TeachHost', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('../../hooks/useRsBridgeStatus', () => ({
  __esModule: true,
  default: () => ({ available: false, followerOnly: false, hasLeader: undefined, busy: false, leaderOn: false }),
}));
vi.mock('../../components/Workshop/JogPanel', () => ({ __esModule: true, default: () => <div /> }));
vi.mock('blockly/core', () => ({ __esModule: true, svgResize: vi.fn(), Events: { SELECTED: 'selected' } }));
vi.mock('../../components/Workshop/blocks/destinations', () => ({
  __esModule: true,
  setDriveToHandler: vi.fn(),
  applyPinnedCoordinates: vi.fn(),
}));
vi.mock('../../components/Workshop/blocks/perception', () => ({
  __esModule: true,
  setObjectCatalogOptions: vi.fn(),
  setWorkspaceAccessor: vi.fn(),
}));

const mockRos = vi.hoisted(() => ({
  startCalibration: vi.fn(() => Promise.resolve({ success: true, message: '' })),
  getObjectCatalog: vi.fn(() => Promise.resolve({ success: false })),
  capturePose: vi.fn(),
  jogArm: vi.fn(),
}));
vi.mock('../../hooks/useRosServiceCaller', () => ({
  __esModule: true,
  useRosServiceCaller: () => mockRos,
}));
// One object for every render, like the real hook's memoized answer: an effect
// keyed on it re-runs only when something it reads changes.
const mockSubscriptions = vi.hoisted(() => ({
  subscribeToWorkflowStatus: vi.fn(),
  subscribeToWorkflowSensors: vi.fn(),
  connected: true,
}));
vi.mock('../../hooks/useRosTopicSubscription', () => ({
  __esModule: true,
  useRosTopicSubscription: () => mockSubscriptions,
}));
// The robot link: the REAL connection manager over a roslib double.
vi.mock('roslib', async () => (await import('../../utils/__tests__/fakeRoslib')).fakeRoslib.module);
vi.mock('../../components/Workshop/useAutosave', () => ({ __esModule: true, useAutosave: () => ({ lastSavedAt: null }) }));
vi.mock('../../services/workflowApi', () => ({
  __esModule: true,
  getWorkflow: vi.fn(() => Promise.resolve(null)),
  createWorkflow: vi.fn(),
  updateWorkflow: vi.fn(),
}));
vi.mock('react-hot-toast', () => ({
  __esModule: true,
  default: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), dismiss: vi.fn() }),
  useToasterStore: () => ({ toasts: [] }),
}));

const OMX_CAPS = { urdf_asset_id: 'omx_f', arm_joints: 5, reach_inner_m: 0.1, reach_outer_m: 0.25 };

function baseState({ calibration = { state: 'ok' }, workshop = {}, tasks = {} } = {}) {
  return {
    workshop: {
      calibration,
      // The old status flags say „calibrated": they no longer unlock anything.
      hasIntrinsicScene: true,
      hasHandeyeScene: true,
      hasTableTouch: true,
      sceneCameraProfile: null,
      selectedWorkflowId: null,
      unsavedBlocklyJson: null,
      restrictedBlocks: null,
      activeTutorialId: null,
      runState: 'idle',
      paused: false,
      log: [],
      debuggerWarnings: [],
      ...workshop,
    },
    auth: { session: { access_token: 'jwt', user: { id: 'u1' } } },
    // The calibration state is subscribed only with a robot link URL.
    ros: { rosbridgeUrl: 'ws://localhost/rosbridge' },
    tasks: { heartbeatStatus: 'connected', taskStatus: { capabilities: OMX_CAPS }, ...tasks },
  };
}

beforeEach(() => {
  mockState = baseState();
  mockDispatch.mockClear();
  mockRos.startCalibration.mockClear();
  mockSubscriptions.subscribeToWorkflowStatus.mockClear();
  mockSubscriptions.subscribeToWorkflowSensors.mockClear();
  mockTwin.props = null;
  mockPanel.props = null;
  rosConnectionManager.disconnect();
  fakeRoslib.reset();
});

afterEach(() => {
  rosConnectionManager.disconnect();
});

const LINK_URL = 'ws://localhost/rosbridge';

// The robot link comes up (rosbridge accepts the socket the manager opens).
async function openLink() {
  const pending = rosConnectionManager.getConnection(LINK_URL);
  await act(async () => { fakeRoslib.open(); await pending; });
}

// The link drops and comes back: the manager opens a NEW socket (what its own
// reconnect timer runs), which rosbridge accepts.
async function relink() {
  await act(async () => { fakeRoslib.drop(); });
  const pending = rosConnectionManager.getConnection(LINK_URL);
  await act(async () => { fakeRoslib.open(); await pending; });
}

function applyAction(action) {
  if (!action || typeof action !== 'object') return;
  const w = mockState.workshop;
  if (action.type === 'workshop/setCalibrationState') mockState = { ...mockState, workshop: { ...w, calibration: action.payload } };
  else if (action.type === 'workshop/setUnsavedBlocklyJson') mockState = { ...mockState, workshop: { ...w, unsavedBlocklyJson: action.payload } };
  else return;
  mockListeners.forEach((f) => f());
}


const X = { blocks: { languageVersion: 0, blocks: [{ type: 'X_AT_OPEN' }] } };
const Y = { blocks: { languageVersion: 0, blocks: [{ type: 'X_AT_OPEN' }, { type: 'Y_EDITED_SINCE' }] } };
const OK = JSON.stringify({ v: 1, state: 'ok', code: 'ok', message_de: 'Bereit.', notes: [], camera: { state: 'streaming' } });
const types = (json) => (json ? json.blocks.blocks.map((b) => b.type) : null);

// The page with document X open, its state `ok`, and the student's edit Y on the canvas.
async function editedY() {
  mockDispatch.mockImplementation(applyAction);
  mockMounts.list.length = 0;
  mockState = baseState({ workshop: { unsavedBlocklyJson: X } });
  await openLink();
  render(<WorkshopPage isActive />);
  await screen.findByTestId('blockly-workspace');
  act(() => { fakeRoslib.publish('/edubotics/calibration_state', { data: OK }); });
  act(() => { mockMounts.props.onChange(Y, { isUiEvent: false }); });
  expect(mockState.workshop.unsavedBlocklyJson).toBe(Y);
  return mockMounts.list.length;
}

test('a new robot link leaves the editor mounted: the calibration state is not cleared by a reconnect', async () => {
  const before = await editedY();
  await relink();
  expect(screen.getByTestId('blockly-workspace')).toBeInTheDocument();
  act(() => { fakeRoslib.publish('/edubotics/calibration_state', { data: OK }); });
  expect(mockMounts.list.length).toBe(before);
  expect(types(mockState.workshop.unsavedBlocklyJson)).toEqual(['X_AT_OPEN', 'Y_EDITED_SINCE']);
});

test('the canvas mounts again with the latest edit when the calibration panel was opened and closed', async () => {
  const before = await editedY();
  await userEvent.click(screen.getByRole('button', { name: 'Kalibrierung' }));
  expect(await screen.findByTestId('calib-panel')).toBeInTheDocument();
  expect(screen.queryByTestId('blockly-workspace')).toBeNull();
  act(() => { mockPanel.props.onClose(); });
  await screen.findByTestId('blockly-workspace');
  expect(mockMounts.list.slice(before).map(types)).toEqual([['X_AT_OPEN', 'Y_EDITED_SINCE']]);
});

test('the canvas mounts again with the latest edit after the gallery', async () => {
  const before = await editedY();
  await userEvent.click(screen.getByRole('button', { name: 'Galerie' }));
  expect(screen.queryByTestId('blockly-workspace')).toBeNull();
  await userEvent.click(screen.getByRole('button', { name: 'Editor' }));
  await screen.findByTestId('blockly-workspace');
  expect(mockMounts.list.slice(before).map(types)).toEqual([['X_AT_OPEN', 'Y_EDITED_SINCE']]);
});

test('the canvas mounts again with the latest edit when the robot\'s state left ok and came back', async () => {
  const before = await editedY();
  const blocked = JSON.stringify({ v: 1, state: 'blocked', code: 'tags_hidden', message_de: 'x', notes: [], camera: null });
  act(() => { fakeRoslib.publish('/edubotics/calibration_state', { data: blocked }); });
  expect(await screen.findByTestId('calib-panel')).toBeInTheDocument();
  act(() => { fakeRoslib.publish('/edubotics/calibration_state', { data: OK }); });
  await screen.findByTestId('blockly-workspace');
  expect(mockMounts.list.slice(before).map(types)).toEqual([['X_AT_OPEN', 'Y_EDITED_SINCE']]);
});
