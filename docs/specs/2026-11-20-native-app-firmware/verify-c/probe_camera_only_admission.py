#!/usr/bin/env python3
"""Probe (spec C revision 7, owner answers 2026-12-06, OQ-C4): which gates of ``camera_only.run`` can an
admission re-check from the STORED camera-only record without ever refusing a real one?

Runs the real ``camera_only.run`` on ``autocal_sim`` kits (as ``test_autocal_camera_only.py`` does) and compares,
for every accepted record, what the record stores with the readings the gates judged:
  (a) the lens gates on ``kb`` (arm_check's constants, which handheld.py uses too);
  (b) ``tower_fit_rms_m`` against the ``fixture_layout`` gate's ``fixture_fit_m``;
  (c) the mat's shift at the zone centre and its turn, rebuilt from ``mat_pose`` with ``mat_check.w_from_m``,
      against the ``mat_misplaced`` gate's readings;
  (d) ``print_scale`` and ``tilt`` exactly as ``camera_only.record`` holds them.
Usage: python3 probe_camera_only_admission.py <path to physical_ai_tools/physical_ai_server> [trials]
"""
import math
import sys

import numpy as np

root = sys.argv[1]
trials = int(sys.argv[2]) if len(sys.argv) > 2 else 40
sys.path[:0] = [root, root + '/test']

import autocal_sim as S  # noqa: E402
from physical_ai_server.workflow import scene_fixture as SF  # noqa: E402
from physical_ai_server.workflow.autocal import arm_check as AC  # noqa: E402
from physical_ai_server.workflow.autocal import camera_only as CO  # noqa: E402
from physical_ai_server.workflow.autocal import mat_check as MC  # noqa: E402
from physical_ai_server.workflow.autocal.camera_model import LENS_FIELD_MIN_RAD, valid_theta  # noqa: E402
from physical_ai_server.workflow.autocal.chain import BASE_AXIS_X  # noqa: E402


def lens_gates(kb):
    band = SF.LENS_BAND['f_px']
    return (band[0] <= kb['f'] <= band[1]
            and math.hypot(kb['cx'] - SF.LENS_NOMINAL['cx'], kb['cy'] - SF.LENS_NOMINAL['cy']) <= AC.PP_MAX_PX
            and abs(kb['aspect'] - 1.0) <= AC.ASPECT_TOL
            and max(abs(kb['k1']), abs(kb['k2'])) <= AC.K_MAX
            and valid_theta(kb['k1'], kb['k2']) >= LENS_FIELD_MIN_RAD)


def shift_turn(arm_key, mat_pose):
    spec = SF.ARMS[arm_key]
    ax = BASE_AXIS_X[arm_key]
    T0 = MC.w_from_m(ax, (0.0, 0.0, 0.0))
    T = MC.w_from_m(ax, mat_pose)
    G = np.linalg.inv(T0) @ T
    zc = np.array([0.5 * (spec['zone_inner_m'] + spec['zone_outer_m']), 0.0])
    return float(np.linalg.norm(G[:2, :2] @ zc + G[:2, 3] - zc)), abs(math.atan2(G[1, 0], G[0, 0]))


def main():
    worst = {'fit': 0.0, 'shift': 0.0, 'turn': 0.0}
    counts = {'ok': 0, 'refused': 0, 'lens_fail': 0}
    for kind in ('v1', 'omx'):
        arm_key = SF.arm_key(S.PROFILE[kind])
        for trial in range(trials):
            for mat_dx in (None, 0.008, 0.013):
                opt = S.Options()
                kit = S.sample_kit(kind, np.random.default_rng([11, trial]), opt)
                if mat_dx is not None:
                    kit.mat['dxy'] = np.array([mat_dx, 0.004])
                frames = S.mat_check_frames(kit, kit.cam, kit.mat, np.random.default_rng([11, trial, 3]), opt,
                                            n=CO.SKIP_FRAMES)
                cam = kit.cam
                kb = {'f': cam.f, 'aspect': cam.a, 'cx': cam.cx, 'cy': cam.cy, 'k1': cam.k1, 'k2': cam.k2}
                r = CO.run(frames, kb, profile_id=S.PROFILE[kind], profile='tower_v1', camera_streaming=True,
                           camera_profile_id='0123456789ab', lens_source='handheld', created_utc='2026-12-06T00:00:00Z')
                if not r.ok:
                    counts['refused'] += 1
                    continue
                counts['ok'] += 1
                rec = r.record
                if not lens_gates(rec['kb']):
                    counts['lens_fail'] += 1
                assert rec['print_scale'] == 1.0 and rec['tilt'] == [0.0, 0.0]
                assert rec['tower_fit_rms_m'] <= SF.TOWER_FIT_MAX_M + 1e-12, rec['tower_fit_rms_m']
                worst['fit'] = max(worst['fit'], abs(rec['tower_fit_rms_m'] - r.readings['fixture_fit_mm'] / 1000.0))
                s, t = shift_turn(arm_key, rec['mat_pose'])
                worst['shift'] = max(worst['shift'], abs(s - r.readings['mat_shift_mm'] / 1000.0))
                worst['turn'] = max(worst['turn'], abs(math.degrees(t) - r.readings['mat_turn_deg']))
                assert s <= MC.MAT_MISPLACED_M + 1e-9 and t <= math.radians(MC.MAT_MISPLACED_DEG) + 1e-12
    print('counts', counts)
    print('worst |stored - judged|: fit %.3e m, shift %.3e m, turn %.3e deg' % (worst['fit'], worst['shift'],
                                                                                worst['turn']))


if __name__ == '__main__':
    main()
