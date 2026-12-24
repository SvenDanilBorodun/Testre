# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What gravity asks of joints 2 to 4 of the V1, and which masses that is said with. There are three sets, and each question has its own:

- ``feetech_geometry.TOWER_DROOP_LINK_MASSES_V1`` (0.63 kg): the tower guard's. „How far does this arm hang, against what the guard counts on"
  (``hat_bars``, and with it X1, X2, X10 and the stops of X5) is asked with these alone: the guard's compliance was worked out with them.
- ``CAD_MASSES`` (0.71 kg): the weight calculation, the best word there is for a real arm until it lies on the scale (C0). „How many N·m" (RG-H1's
  estimate, PF-1, the shoulder's load) is asked with these.
- ``feetech_geometry.V1_LINK_MASSES`` (1.52 kg): the URDF's, every servo at the density of steel. The driver asks them for the SIGN of a fall
  (``tower_fall``); no size may come from them. They are not used here.
"""

from __future__ import annotations

from . import announce

GRAVITY_M_S2 = 9.81                 # feetech_geometry.limp_gravity_torques' g
KGF_CM_NM = 0.0980665
# The servos holding against gravity, their rated and their stall torque at 12 V in kgf·cm: Feetech's figures as Waveshare's ST3215 page
# and the STS3250's retail listings give them (the arm mixes the two models: the driver's SERVO_IDS comment). A hold is judged against the
# rated torque, the servo's continuous duty: the stall torque is a locked-rotor peak above the ≈ 2.0 A over-current trip provisioning writes
# (tools/feetech_provision.py, PROTECTION_CURRENT).
HOLD_SERVOS = ((2, "STS3250", 16.0), (3, "STS3250", 16.0), (4, "STS3215", 10.0))
STALL_KGF_CM = {"STS3250": 50.0, "STS3215": 30.0}
# Their stall current at 12 V: the shops' figures too (docs/specs/2026-11-20-native-app-firmware/research/02-firmware-board-transports.md).
STALL_A = {"STS3250": 4.2, "STS3215": 2.7}
# The moving links by the V1 weight calculation of 2026-12-14 (the CAD with the owner's slicer profile): (guard frame, kg central, kg
# outer-high, centre of mass in the link's URDF frame at q = 0, m). Link 5 is as modelled, the claw closed (at its 0.90 opening
# the blades sit nearer the wrist), and the forearm's profile as modelled, 150 mm (the real one is shorter, CAD
# problem P2): either correction lowers the stretched pose's torques, by at most 0.004 N·m.
CAD_LINKS = (
    (1, 0.0970, 0.1096, (0.00119, 0.0, 0.02441)),
    (2, 0.2203, 0.2710, (0.10486, -0.00717, -0.00018)),
    (3, 0.1834, 0.2211, (0.0, 0.11458, -0.00517)),
    (4, 0.0792, 0.0961, (0.00948, 0.04356, 0.00018)),
    (5, 0.1254, 0.1606, (0.00434, 0.00181, 0.02866)),
)
CAD_MASSES = tuple((frame, kg, com) for frame, kg, _high, com in CAD_LINKS)
CAD_MASSES_HIGH = tuple((frame, high, com) for frame, _kg, high, com in CAD_LINKS)
# The payload hangs from the closed fingertip, the solver's TCP (0.1086 m out along frame 5). The claw keeps its 0.90
# opening, where the blade tips lie 23 mm nearer the wrist (v1_ik.V1IKSolver.tool_tip_rise_m): with the claw level,
# as at both presets, no point of a blade has a longer lever, so a bag taped to one is judged a little heavy.
FINGERTIP_IN_FRAME5_M = announce.FINGERTIP_IN_FRAME5_M


def rotated(rot, vec):
    return tuple(rot[i][0] * vec[0] + rot[i][1] * vec[1] + rot[i][2] * vec[2] for i in range(3))


def holding_torques(geometry, arm_rad, payload_g=0.0, masses=CAD_MASSES):
    """Gravity's torque on joints 2, 3 and 4 (N·m) with the arm at ``arm_rad`` and ``payload_g`` grams at the
    fingertip: ``feetech_geometry.limp_gravity_torques`` on ``masses`` ((guard frame, kg, centre of mass in that
    frame), the driver's ``V1_LINK_MASSES`` shape) plus the payload. ``None`` for a pose the geometry cannot place."""
    frames = geometry.link_frames(arm_rad)
    if frames is None:
        return None
    loads = tuple(masses) + ((5, payload_g / 1000.0, FINGERTIP_IN_FRAME5_M),)
    out = []
    for j in (2, 3, 4):
        rot_j, origin = frames[j]
        u = rotated(rot_j, geometry.V1.axes[j - 1])
        tau = 0.0
        for frame, kg, com in loads:
            if frame >= j:
                rot, pos = frames[frame]
                c = rotated(rot, com)
                w0, w1 = c[0] + pos[0] - origin[0], c[1] + pos[1] - origin[1]
                tau -= GRAVITY_M_S2 * kg * (u[0] * w1 - u[1] * w0)
        out.append(tau)
    return tuple(out)


def torque_budget(geometry, arm_rad, payload_g, masses=CAD_MASSES):
    """``[(joint, servo model, its rated torque N·m, gravity's torque N·m, % of the rated)]`` for joints 2–4."""
    out = []
    for (joint, model, kgf_cm), tau in zip(HOLD_SERVOS, holding_torques(geometry, arm_rad, payload_g, masses)):
        rated = kgf_cm * KGF_CM_NM
        out.append((joint, model, rated, tau, 100.0 * abs(tau) / rated))
    return out
