"""Probe (M14): does a B13-style DriverParity reader take spec C's fixture shape exactly?

Reads spec C's sample (read-only) and a few synthetic deviations, validates the shape the way
B13's reader will (strict, never lenient), then runs the driver's own _trajectory_cb (AST) on
every entry with _last_positions = measured_q_at_receipt and _torque_on = torque_on.
Usage: python3 rail_fixture_reader_probe.py <repo_root> <fixture.json>
"""
import ast
import copy
import json
import math
import os
import sys
import textwrap
import time
import types

repo, fixture = sys.argv[1], sys.argv[2]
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
JOINT_NAMES = list(ns['JOINT_NAMES'])
KEYS = {'producer', 'joint_names', 'points', 'measured_q_at_receipt', 'torque_on'}


def validate(doc):
    """B13's strict reader. Returns the list of entries or raises ValueError(reason)."""
    if not isinstance(doc, list) or not doc:
        raise ValueError('top level must be a non-empty JSON array')
    for i, e in enumerate(doc):
        if not isinstance(e, dict) or set(e) != KEYS:
            raise ValueError(f'entry {i}: keys {sorted(e) if isinstance(e, dict) else type(e).__name__} != {sorted(KEYS)}')
        if not isinstance(e['producer'], str) or not e['producer']:
            raise ValueError(f'entry {i}: producer')
        if not (isinstance(e['joint_names'], list) and all(isinstance(n, str) for n in e['joint_names'])):
            raise ValueError(f'entry {i}: joint_names')
        q = e['measured_q_at_receipt']
        if not (isinstance(q, list) and len(q) == 6 and all(type(v) in (int, float) and math.isfinite(v) for v in q)):
            raise ValueError(f'entry {i}: measured_q_at_receipt')
        if type(e['torque_on']) is not bool:
            raise ValueError(f'entry {i}: torque_on')
        if not isinstance(e['points'], list):
            raise ValueError(f'entry {i}: points')
        for j, p in enumerate(e['points']):
            if not isinstance(p, dict) or set(p) != {'positions', 'time_from_start'}:
                raise ValueError(f'entry {i} point {j}: keys')
            t = p['time_from_start']
            if not (isinstance(t, dict) and set(t) == {'sec', 'nanosec'} and type(t['sec']) is int
                    and type(t['nanosec']) is int and t['sec'] >= 0 and 0 <= t['nanosec'] < 10**9):
                raise ValueError(f'entry {i} point {j}: time_from_start')
            if not (isinstance(p['positions'], list) and all(type(v) in (int, float) for v in p['positions'])):
                raise ValueError(f'entry {i} point {j}: positions')
    return doc


class Log:
    def warning(self, m): self.last = m


class Stub:
    def __init__(self, q, torque_on):
        self._torque_on, self._bus_fault = torque_on, False
        self._last_positions = list(q)
        self._limp_log_last = self._fault_log_last = 0.0
        self.installed = None
        self.log = Log()
    def get_logger(self): return self.log
    def _replace_trajectory(self, pts, start=None): self.installed = pts


def to_msg(e):
    m = types.SimpleNamespace(joint_names=e['joint_names'], points=[])
    for p in e['points']:
        m.points.append(types.SimpleNamespace(
            positions=p['positions'],
            time_from_start=types.SimpleNamespace(sec=p['time_from_start']['sec'],
                                                  nanosec=p['time_from_start']['nanosec'])))
    return m


doc = json.load(open(fixture, encoding='utf-8'))
print('fixture top level:', type(doc).__name__, len(doc))
validate(doc)
print('strict shape: OK; driver JOINT_NAMES =', JOINT_NAMES)
for e in doc:
    s = Stub(e['measured_q_at_receipt'], e['torque_on'])
    s.installed = 'UNCHANGED'
    cb(s, to_msg(e))
    n = 'dropped' if s.installed == 'UNCHANGED' else f'installed {len(s.installed)} pts'
    print(f"  {e['producer']:<26} names={e['joint_names'] == JOINT_NAMES} pts={len(e['points']):>3} torque_on={e['torque_on']} -> {n}")

# the limp variant C adds
e = copy.deepcopy(doc[0]); e['torque_on'] = False; e['producer'] = 'workflow_chunk_while_limp'
s = Stub(e['measured_q_at_receipt'], False); s.installed = 'UNCHANGED'; cb(s, to_msg(e))
print('  workflow_chunk_while_limp ->', 'dropped' if s.installed == 'UNCHANGED' else 'INSTALLED')

# deviations the reader must refuse (never skip, never coerce)
bad = {
    'object instead of array': {'entries': doc},
    'sixth key (provenance inline)': [dict(doc[0], source='x')],
    'missing torque_on': [{k: v for k, v in doc[0].items() if k != 'torque_on'}],
    'time as float seconds': [dict(doc[0], points=[{'positions': doc[0]['points'][0]['positions'],
                                                  'time_from_start': 0.0333}])],
    'nanosec 1e9': [dict(doc[0], points=[{'positions': doc[0]['points'][0]['positions'],
                                         'time_from_start': {'sec': 0, 'nanosec': 10**9}}])],
    'five measured values': [dict(doc[0], measured_q_at_receipt=doc[0]['measured_q_at_receipt'][:5])],
    'torque_on as 1': [dict(doc[0], torque_on=1)],
}
for name, d in bad.items():
    try:
        validate(d)
        print('  NOT REFUSED:', name)
    except ValueError as ex:
        print(f'  refused: {name} ({ex})')
