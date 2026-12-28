// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The browser half of the Cloud-Inferenz contract with the robot (spec §5.2,
// frozen contract C4/C8). The robot half is
// physical_ai_server/inference/cloud_contract.py;
// robotis_ai_setup/tests/test_cloud_inference_lockstep.py reads both, so every
// constant stays a plain `export const NAME = <literal>;`.
//
//   START  /edubotics/cloud_inference/start   physical_ai_interfaces/srv/StartCloudInference
//          request: task_info, session_token, edge_token (the two one-time
//          credentials of this run; nothing else ever carries them),
//          model_robot_type, model_joint_names (the robot the model was trained for)
//   STOP   /edubotics/cloud_inference/stop    std_srvs/srv/Trigger (ends only a cloud run)
//   STATE  /edubotics/cloud_inference_state   std_msgs/String JSON, latched + 1 Hz, facts only

import { STALLED_AFTER_S } from '../../utils/signalStatus';

export const START_SERVICE = '/edubotics/cloud_inference/start';
export const START_SERVICE_TYPE = 'physical_ai_interfaces/srv/StartCloudInference';
export const STOP_SERVICE = '/edubotics/cloud_inference/stop';
export const STOP_SERVICE_TYPE = 'std_srvs/srv/Trigger';
export const STATE_TOPIC = '/edubotics/cloud_inference_state';
export const STATE_SCHEMA_VERSION = 1;
export const STATE_KEYS = Object.freeze(['v', 'seq', 'active', 'phase', 'rtt_ms_p50', 'plan_age_ms', 'gpu_ms_p50', 'hold_s', 'ends_in_s', 'stale_camera', 'end_text_de']);
export const PHASES = Object.freeze(['idle', 'loading', 'running', 'holding', 'ended']);
// The robot publishes at 1 Hz; a state older than this is no state at all.
export const STATE_STALE_MS = 6000;
// The request keys of StartCloudInference.srv, in its field order.
export const START_REQUEST_KEYS = Object.freeze(['task_info', 'session_token', 'edge_token', 'model_robot_type', 'model_joint_names']);
// Trainings from before spec C's C5-07 do not say which robot they are of, and only an OMX could record then.
export const ROBOT_OF_OLD_MODELS = 'omx_f';

const NUMBER_KEYS = ['rtt_ms_p50', 'plan_age_ms', 'gpu_ms_p50', 'hold_s', 'ends_in_s'];

function numberOrNull(value) {
  if (value === null) return { ok: true, value: null };
  if (typeof value === 'number' && Number.isFinite(value) && value >= 0) return { ok: true, value };
  return { ok: false };
}

/**
 * The robot a model was trained for, from whatever carries the two keys of a training's row: the reserve's
 * answer or a job's `training_params`. What is missing or not readable is empty: nobody knows.
 *
 * @returns {{type: string, joints: string[]}}
 */
export function modelRobotOf(row) {
  const { dataset_robot_type: type, dataset_joint_names: joints } = row || {};
  return {
    type: typeof type === 'string' ? type : '',
    joints: Array.isArray(joints) && joints.every((name) => typeof name === 'string') ? joints : [],
  };
}

const sameNames = (a, b) => a.length === b.length && a.every((name, i) => name === b[i]);

/**
 * Why this model may not move this robot, or null: cloud_contract.py's `model_robot_refusal`, which the robot asks at
 * a start. Both are held to one table (__tests__/modelRobotCases.json).
 *
 * @param {{type: string, joints: string[]}} robot
 * @param {{type: string, joints: string[]}} model
 * @returns {null|'other_robot'|'unknown_robot'}
 */
export function modelRobotRefusal(robot, model) {
  if ((model.type && model.type !== robot.type)
    || (model.joints.length > 0 && !sameNames(model.joints, robot.joints))) return 'other_robot';
  if (robot.type !== ROBOT_OF_OLD_MODELS && !(model.type && model.joints.length > 0)) return 'unknown_robot';
  return null;
}

// How long after the robot's boot a source that never sent may still be on its way (cloud_schedule.py).
export const FIRST_MESSAGE_S = 80;

/**
 * The camera or the follower a start would wait for in vain, or null: cloud_schedule.py's `silent_at_a_start`, which the
 * robot asks at a start, from the facts it publishes (utils/signalStatus). Without fresh facts nothing is claimed.
 *
 * @param {?object} payload   parseSignalStatus' answer
 * @returns {null|{kind: string, name: string}}
 */
export function silentAtAStart(payload) {
  const silence = ({ age_s: age }) => (age === null ? payload.uptime_s : age);
  const silent = (payload?.sources || []).filter((s) => s.kind !== 'leader'
    && silence(s) >= (s.age_s === null ? FIRST_MESSAGE_S : STALLED_AFTER_S));
  return silent.reduce((worst, s) => (worst === null || silence(s) > silence(worst) ? s : worst), null);
}

/**
 * The cameras and the follower that send nothing just now: what the robot waits for while a run is loading, from the
 * same facts. One that is still opening is among them.
 *
 * @param {?object} payload   parseSignalStatus' answer
 * @returns {Array<{kind: string, name: string}>}
 */
export function notSending(payload) {
  return (payload?.sources || []).filter((s) => s.kind !== 'leader' && (s.age_s === null || s.age_s >= STALLED_AFTER_S));
}

/**
 * Parse one /edubotics/cloud_inference_state payload.
 *
 * Returns null for anything malformed (not JSON, not an object, another schema
 * version, a missing key, a value of the wrong type): an unknown state shows no
 * facts, it never shows a made-up one.
 *
 * @param {string} data raw std_msgs/String payload
 * @returns {null|object}
 */
export function parseCloudState(data) {
  if (typeof data !== 'string' || !data) return null;
  let raw;
  try {
    raw = JSON.parse(data);
  } catch {
    return null;
  }
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  for (const key of STATE_KEYS) {
    if (!Object.prototype.hasOwnProperty.call(raw, key)) return null;
  }
  if (raw.v !== STATE_SCHEMA_VERSION) return null;
  if (typeof raw.seq !== 'number' || !Number.isFinite(raw.seq)) return null;
  if (typeof raw.active !== 'boolean') return null;
  if (typeof raw.phase !== 'string' || !PHASES.includes(raw.phase)) return null;
  const out = { v: raw.v, seq: raw.seq, active: raw.active, phase: raw.phase };
  for (const key of NUMBER_KEYS) {
    const n = numberOrNull(raw[key]);
    if (!n.ok) return null;
    out[key] = n.value;
  }
  if (raw.stale_camera !== null && typeof raw.stale_camera !== 'string') return null;
  if (raw.end_text_de !== null && typeof raw.end_text_de !== 'string') return null;
  out.stale_camera = raw.stale_camera;
  out.end_text_de = raw.end_text_de;
  return out;
}
