// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// A model of another robot does not start (spec C, C5-07; RC-10): the rule, held to the table the robot's own test
// reads, and what the controller does with a reservation whose model is another robot's.

import { cloudCopy } from '../../../components/CloudInference/cloudCopy';
import { modelRobotOf, modelRobotRefusal } from '../robotContract';
import table from './modelRobotCases.json';

const SID = '0a1b2c3d-0000-4000-8000-00000000abcd';
const SUMMARY = { type: 'act', expected_cameras: ['gripper', 'scene'], trained_fps: 30, model_repo: 'EduBotics-Solutions/m' };
const { v1, omx } = table.robots;

const api = vi.hoisted(() => ({
  reserveInferenceSession: vi.fn(),
  armInferenceSession: vi.fn(),
  heartbeatInferenceSession: vi.fn(),
  endInferenceSession: vi.fn(),
  endInferenceSessionKeepalive: vi.fn(),
}));
vi.mock('../../../services/cloudInferenceApi', () => ({ __esModule: true, ...api }));

const robotCalls = vi.hoisted(() => ({ startCloudInference: vi.fn(), stopCloudInference: vi.fn() }));
vi.mock('../robotCalls', () => ({ __esModule: true, ...robotCalls }));

// eslint-disable-next-line import/first
import * as controller from '../controller';

const token = () => 'jwt-student';

function answers(robot) {
  api.reserveInferenceSession.mockResolvedValue({
    session_id: SID, summary: SUMMARY, session_s: 1800,
    ...(robot && { dataset_robot_type: robot.type, dataset_joint_names: robot.joints }),
  });
}

async function chooses(robot, trainingId = 7) {
  controller.selectModel(token, trainingId, () => false, () => robot);
  await vi.advanceTimersByTimeAsync(controller.SELECT_DEBOUNCE_MS);
}

beforeEach(() => {
  vi.useFakeTimers();
  controller._resetForTests();
  Object.values({ ...api, ...robotCalls }).forEach((f) => f.mockReset());
  api.armInferenceSession.mockResolvedValue({ token: 'T'.repeat(43), edge_token: 'E'.repeat(30), session_s: 1800 });
  api.endInferenceSession.mockResolvedValue({ status: 'ended' });
  robotCalls.startCloudInference.mockResolvedValue({ success: true, message: '' });
});

afterEach(() => {
  controller._resetForTests();
  vi.useRealTimers();
});

describe('which model may move this robot', () => {
  it.each(table.cases.map((c) => [`${c.robot}: ${c.why}`, c]))('%s', (_name, { robot, model, refusal }) => {
    expect(modelRobotRefusal(table.robots[robot], model)).toBe(refusal);
  });

  it('what a row does not say, or says unreadably, is not known', () => {
    expect(modelRobotOf({ dataset_robot_type: v1.type, dataset_joint_names: v1.joints, steps: 1 })).toEqual(v1);
    for (const row of [undefined, null, {}, { dataset_robot_type: null, dataset_joint_names: null },
      { dataset_robot_type: 7, dataset_joint_names: 'joint1' }, { dataset_joint_names: ['joint1', 2] }]) {
      expect(modelRobotOf(row)).toEqual({ type: '', joints: [] });
    }
  });
});

describe('a reservation whose model is another robot\'s', () => {
  it.each([
    ['an OMX\'s model on a V1', v1, omx, 'other_robot'],
    ['a model nobody knows the robot of, on a V1', v1, null, 'unknown_robot'],
    ['a V1\'s model on an OMX', omx, v1, 'other_robot'],
  ])('%s: the GPU is let go, the reason stands there, and Start does nothing', async (_name, robot, model, refusal) => {
    answers(model);
    await chooses(robot);
    expect(controller.getSnapshot()).toMatchObject({
      phase: 'idle', trainingId: 7, sessionId: null, summary: null, message: cloudCopy.modelRobot[refusal], modelRefused: true,
    });
    expect(api.endInferenceSession.mock.calls).toEqual([['jwt-student', SID]]);
    await vi.advanceTimersByTimeAsync(controller.HEARTBEAT_MS * 2);
    expect(api.heartbeatInferenceSession).not.toHaveBeenCalled();
  });

  it('a Start that was quicker than the reservation does not get past it', async () => {
    answers(omx);
    controller.selectModel(token, 7, () => false, () => v1);
    await controller.start({ getAccessToken: token, getTaskInfo: () => ({}), trainingId: 7 });
    expect(api.reserveInferenceSession).toHaveBeenCalledTimes(1);
    expect(api.armInferenceSession).not.toHaveBeenCalled();
    expect(robotCalls.startCloudInference).not.toHaveBeenCalled();
    expect(controller.getSnapshot().message).toBe(cloudCopy.modelRobot.other_robot);
  });

  it('the next model is judged by itself', async () => {
    answers(omx);
    await chooses(v1);
    answers(v1);
    await chooses(v1, 8);
    expect(controller.getSnapshot()).toMatchObject({ phase: 'reserved', trainingId: 8, message: '', modelRefused: false, modelRobot: v1 });
  });
});

describe('a model this robot runs', () => {
  it('the reserve says which robot asks: the API keeps a V1\'s model from whoever does not', async () => {
    answers(v1);
    await chooses(v1);
    expect(api.reserveInferenceSession.mock.calls).toEqual([['jwt-student', 7, 'v1_studio']]);
  });

  it.each([['a V1\'s own', v1, v1], ['an OMX\'s own', omx, omx], ['an old one on an OMX', omx, { type: '', joints: [] }]])(
    '%s: the start tells the robot what the row said', async (_name, robot, model) => {
      answers(model.type ? model : null);
      await chooses(robot);
      await controller.start({ getAccessToken: token, getTaskInfo: () => ({}), trainingId: 7 });
      expect(robotCalls.startCloudInference.mock.calls[0][0]).toMatchObject({
        model_robot_type: model.type, model_joint_names: model.joints,
      });
      expect(controller.getSnapshot().phase).toBe('running');
    });

  it('a robot that has not said what it is judges for itself at the start', async () => {
    answers(omx);
    await chooses(null);
    expect(controller.getSnapshot().phase).toBe('reserved');
    robotCalls.startCloudInference.mockResolvedValue({ success: false, message: cloudCopy.modelRobot.other_robot });
    await controller.start({ getAccessToken: token, getTaskInfo: () => ({}), trainingId: 7 });
    expect(controller.getSnapshot()).toMatchObject({ phase: 'reserved', message: cloudCopy.modelRobot.other_robot });
  });

  it('letting the reservation go forgets the model\'s robot', async () => {
    answers(v1);
    await chooses(v1);
    controller.release();
    expect(controller.getSnapshot().modelRobot).toBeNull();
  });
});

describe('the page asks again by itself', () => {
  it('and says each time which robot it stands beside: unnamed, a V1 would be refused its own model', async () => {
    const noGpu = Object.assign(new Error('503'), { status: 503, code: controller.GPU_NOT_STARTED_CODE });
    answers(v1);
    api.reserveInferenceSession.mockRejectedValueOnce(noGpu).mockRejectedValueOnce(noGpu);
    await chooses(v1);
    await vi.advanceTimersByTimeAsync(2 * controller.RESERVE_RETRY_DELAY_MS);
    expect(api.reserveInferenceSession.mock.calls).toEqual(Array(3).fill([token(), 7, v1.type]));
    expect(controller.getSnapshot()).toMatchObject({ phase: 'reserved', sessionId: SID });
  });
});
