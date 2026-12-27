// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The browser half of the robot contract (C4/C8). The robot half is
// cloud_contract.py; robotis_ai_setup/tests/test_cloud_inference_lockstep.py
// compares the two. Pinned here: the names, the key order, and that a malformed
// state is UNKNOWN (null), never a made-up fact.

import * as contract from '../robotContract';
import { parseCloudState, STATE_KEYS } from '../robotContract';
import fs from 'fs';
import path from 'path';

const good = (o = {}) => JSON.stringify({
  v: 1, seq: 7, active: true, phase: 'running', rtt_ms_p50: 110.5, plan_age_ms: 80, gpu_ms_p50: 23,
  hold_s: null, ends_in_s: 1500.2, stale_camera: null, end_text_de: null, ...o,
});

describe('robotContract', () => {
  it('names the services, the topic and the keys', () => {
    expect(contract.START_SERVICE).toBe('/edubotics/cloud_inference/start');
    expect(contract.START_SERVICE_TYPE).toBe('physical_ai_interfaces/srv/StartCloudInference');
    expect(contract.STOP_SERVICE).toBe('/edubotics/cloud_inference/stop');
    expect(contract.STOP_SERVICE_TYPE).toBe('std_srvs/srv/Trigger');
    expect(contract.STATE_TOPIC).toBe('/edubotics/cloud_inference_state');
    expect(contract.STATE_SCHEMA_VERSION).toBe(1);
    expect(contract.STATE_STALE_MS).toBe(6000);
    expect(STATE_KEYS).toEqual(['v', 'seq', 'active', 'phase', 'rtt_ms_p50', 'plan_age_ms', 'gpu_ms_p50', 'hold_s', 'ends_in_s', 'stale_camera', 'end_text_de']);
    expect(contract.PHASES).toEqual(['idle', 'loading', 'running', 'holding', 'ended']);
    expect(contract.START_REQUEST_KEYS).toEqual(['task_info', 'session_token', 'edge_token', 'model_robot_type', 'model_joint_names']);
    expect(Object.isFrozen(STATE_KEYS)).toBe(true);
  });

  it('keeps every constant a plain literal export (the lockstep test reads the text)', () => {
    const src = fs.readFileSync(path.join(__dirname, '..', 'robotContract.js'), 'utf8');
    for (const name of ['START_SERVICE', 'START_SERVICE_TYPE', 'STOP_SERVICE', 'STOP_SERVICE_TYPE', 'STATE_TOPIC']) {
      expect(src).toMatch(new RegExp(`export const ${name} = '[^']+';`));
    }
    expect(src).toMatch(/export const STATE_SCHEMA_VERSION = 1;/);
    expect(src).toMatch(/export const STATE_STALE_MS = 6000;/);
    expect(src).toMatch(/export const STATE_KEYS = Object\.freeze\(\[[^\]]+\]\);/);
  });

  it('parses a valid state into exactly the keys', () => {
    const s = parseCloudState(good());
    expect(Object.keys(s)).toEqual([...STATE_KEYS]);
    expect(s.rtt_ms_p50).toBe(110.5);
    expect(parseCloudState(good({ active: false, phase: 'ended', end_text_de: 'Cloud-Inferenz gestoppt.' })).end_text_de)
      .toBe('Cloud-Inferenz gestoppt.');
    expect(parseCloudState(good({ phase: 'holding', hold_s: 1.2, stale_camera: 'scene' })).stale_camera).toBe('scene');
  });

  it('returns null for anything malformed, never a made-up fact', () => {
    const bad = [
      undefined, null, '', 'not json', '[]', '7', 'null',
      good({ v: 2 }), good({ seq: '7' }), good({ active: 'yes' }), good({ phase: 'flying' }),
      good({ rtt_ms_p50: -1 }), good({ gpu_ms_p50: 'fast' }), good({ ends_in_s: 7 }).replace('"ends_in_s":7', '"ends_in_s":1e999'),
      good({ stale_camera: 3 }), good({ end_text_de: {} }), good({ hold_s: true }),
    ];
    for (const b of bad) expect(parseCloudState(b)).toBeNull();
    const missing = JSON.parse(good());
    delete missing.plan_age_ms;
    expect(parseCloudState(JSON.stringify(missing))).toBeNull();
    // NaN cannot be JSON; a hand-written payload with it fails JSON.parse
    expect(parseCloudState('{"v":1,"seq":1,"active":true,"phase":"running","rtt_ms_p50":NaN}')).toBeNull();
  });
});

describe('silentAtAStart', () => {
  const said = (uptime, ages) => ({ uptime_s: uptime, sources: Object.entries(ages).map(([name, age]) => ({
    kind: { follower: 'follower', leader: 'leader' }[name] || 'camera', name, age_s: age })) });
  it.each([
    ['everything sends', 500, { scene: 0.03, gripper: 0.02, follower: 0.01, leader: null }, null],
    ['a hiccup is no pulled plug', 500, { scene: 1.9, gripper: 0.02, follower: 0.01 }, null],
    ['a camera that stopped', 500, { scene: 2, gripper: 0.02, follower: 0.01 }, 'scene'],
    ['the one silent longest', 500, { scene: 10, gripper: 40, follower: 0.01 }, 'gripper'],
    ['the arm', 500, { scene: 0.03, gripper: 0.02, follower: 7 }, 'follower'],
    ['a camera that is still opening', contract.FIRST_MESSAGE_S - 1, { scene: null, gripper: 0.02, follower: 0.01 }, null],
    ['a camera that never came', contract.FIRST_MESSAGE_S, { scene: null, gripper: 0.02, follower: 0.01 }, 'scene'],
    ['a kit without a leader, or one that rests', 500, { scene: 0.03, follower: 0.01, leader: 90 }, null],
  ])('%s', (_name, uptime, ages, name) => {
    expect(contract.silentAtAStart(said(uptime, ages))?.name ?? null).toBe(name);
  });

  it('claims nothing without facts', () => {
    expect(contract.silentAtAStart(null)).toBeNull();
  });
});
