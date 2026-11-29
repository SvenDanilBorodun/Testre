"""Probe (M2): what does today's V1 driver accept on /leader/joint_trajectory?

Extracts FeetechArmNode._trajectory_cb and interpolate_trajectory from the driver by
AST (read-only, like tests/test_feetech_bus.py) and runs them on stub messages.
Usage: python3 rail_acceptance_probe.py <repo_root>
"""
import ast
import math
import os
import sys
import textwrap
import time
import types

repo = sys.argv[1]
drv = os.path.join(repo, 'robotis_ai_setup', 'docker', 'open_manipulator', 'feetech_arm_node.py')
src = open(drv, encoding='utf-8').read()
tree = ast.parse(src)
ns = {'math': math, 'time': time, 'JointTrajectory': object}
for node in tree.body:
    if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) in
                                            ('JOINT_NAMES', 'HOME_JOINTS_RAD', 'GRIPPER_OPEN_RAD')
                                            for t in node.targets):
        exec(compile(ast.Module([node], []), drv, 'exec'), ns)
    if isinstance(node, ast.FunctionDef) and node.name == 'interpolate_trajectory':
        exec(textwrap.dedent(ast.get_source_segment(src, node)), ns)
    if isinstance(node, ast.ClassDef) and node.name == 'FeetechArmNode':
        for sub in node.body:
            if isinstance(sub, ast.FunctionDef) and sub.name == '_trajectory_cb':
                exec(textwrap.dedent(ast.get_source_segment(src, sub)), ns)
cb = ns['_trajectory_cb']
interp = ns['interpolate_trajectory']


class Log:
    def warning(self, m): self.last = m


class Stub:
    def __init__(self):
        self._torque_on, self._bus_fault = True, False
        self._last_positions = [0.1, 0.7, 0.7, 0.0, 0.0, 0.9]
        self._limp_log_last = self._fault_log_last = 0.0
        self.installed = None
        self.log = Log()
    def get_logger(self): return self.log
    def _replace_trajectory(self, pts, start=None): self.installed = pts


def msg(names, pts):
    m = types.SimpleNamespace(joint_names=names, points=[])
    for q, t in pts:
        sec = math.floor(t) if math.isfinite(t) else 0
        nsec = int(round((t - sec) * 1e9)) if math.isfinite(t) else 0
        p = types.SimpleNamespace(positions=q, time_from_start=types.SimpleNamespace(sec=sec, nanosec=nsec))
        if not math.isfinite(t):
            p.time_from_start = types.SimpleNamespace(sec=float('nan'), nanosec=0)
        m.points.append(p)
    return m


V1 = list(ns['JOINT_NAMES'])
cases = {
    'first point t>0 (build_segment chunk)': msg(V1, [([0.2] * 6, 0.0333), ([0.3] * 6, 0.0667)]),
    'single point t=1.5/30 (inference)':     msg(V1, [([0.2] * 6, 0.05)]),
    'first point t=0':                       msg(V1, [([0.2] * 6, 0.0), ([0.3] * 6, 0.5)]),
    'negative first time':                   msg(V1, [([0.2] * 6, -0.5), ([0.3] * 6, 0.5)]),
    'equal times':                           msg(V1, [([0.2] * 6, 0.1), ([0.3] * 6, 0.1), ([0.4] * 6, 0.2)]),
    'decreasing times':                      msg(V1, [([0.2] * 6, 0.3), ([0.3] * 6, 0.1), ([0.4] * 6, 0.5)]),
    'NaN position':                          msg(V1, [([0.2, float('nan')] + [0.2] * 4, 0.1)]),
    'NaN time':                              msg(V1, [([0.2] * 6, float('nan'))]),
    'empty points':                          msg(V1, []),
    'unknown names only':                    msg(['a', 'b'], [([0.2, 0.2], 0.1)]),
    'OMX names (claw unmatched)':            msg(V1[:5] + ['gripper_joint_1'], [([0.2] * 6, 0.1)]),
    'positions shorter than names':          msg(V1, [([0.2, 0.2], 0.1)]),
    'subset of joints, reordered':           msg(['joint3', 'joint1'], [([0.5, -0.5], 0.1)]),
}
for name, m in cases.items():
    s = Stub()
    s.installed = 'UNCHANGED'
    cb(s, m)
    inst = s.installed
    if inst == 'UNCHANGED':
        verdict = 'no install (current trajectory kept)'
    else:
        g = [round(v, 3) for v in interp(inst, 0.0)]
        ts = [round(t, 4) for _, t in inst]
        verdict = f'installed {len(inst)} pts t={ts}; goal at receipt {g}'
    print(f'{name:40s} -> {verdict}' + (f' | log: {s.log.last[:60]}' if hasattr(s.log, 'last') else ''))

# evaluator semantics for non-monotone times
pts = [([0.2], 0.3), ([0.3], 0.1), ([0.4], 0.5)]
print('decreasing-times evaluator:', [(tau, round(interp(pts, tau)[0], 4)) for tau in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5)])
s = Stub(); s._torque_on = False; s.installed = 'UNCHANGED'; cb(s, cases['first point t>0 (build_segment chunk)'])
print('limp: ', s.installed, '|', s.log.last[:50])
