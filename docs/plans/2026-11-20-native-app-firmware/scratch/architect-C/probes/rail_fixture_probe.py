"""Scratch probe (architect C, 2026-11-25): can the rail-message fixture for spec B
(SPEC-B §8.6 schema) be generated from today's REAL producers without ROS?

It loads, without importing rclpy:
  * workflow/trajectory_builder.py (pure numpy) by path,
  * the node's `_trajectory_publisher` method by AST out of physical_ai_server.py,
  * the driver's `build_boot_home` and its constants by AST out of feetech_arm_node.py,
and drives them with stand-in message classes. Nothing is written into the repo;
the sample goes to stdout / the scratch directory.
"""
import ast
import importlib.util
import json
import os
import sys
import types

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 6))
PKG = os.path.join(REPO, 'physical_ai_tools', 'physical_ai_server', 'physical_ai_server')
NODE = os.path.join(PKG, 'physical_ai_server.py')
DRIVER = os.path.join(REPO, 'robotis_ai_setup', 'docker', 'open_manipulator', 'feetech_arm_node.py')
V1_NAMES = ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'RL_joint']


class _T:
    def __init__(self):
        self.sec = 0
        self.nanosec = 0


class JointTrajectoryPoint:
    def __init__(self):
        self.positions = []
        self.velocities = []
        self.time_from_start = _T()


class JointTrajectory:
    def __init__(self):
        self.joint_names = []
        self.points = []


def _load_by_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _function_source(path, name, cls=None):
    tree = ast.parse(open(path, encoding='utf-8').read())
    body = tree.body
    if cls:
        body = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls).body
    node = next(n for n in body if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.unparse(node)


def _module_constants(path, names):
    tree = ast.parse(open(path, encoding='utf-8').read())
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            if n.targets[0].id in names:
                out[n.targets[0].id] = ast.literal_eval(n.value)
    return out


def main():
    tb = _load_by_path('tb_probe', os.path.join(PKG, 'workflow', 'trajectory_builder.py'))

    # the node's real rail publisher, run against a capturing fake self
    fake_msgs = types.ModuleType('trajectory_msgs.msg')
    fake_msgs.JointTrajectory = JointTrajectory
    fake_msgs.JointTrajectoryPoint = JointTrajectoryPoint
    sys.modules['trajectory_msgs'] = types.ModuleType('trajectory_msgs')
    sys.modules['trajectory_msgs.msg'] = fake_msgs
    ns = {}
    exec(_function_source(NODE, '_trajectory_publisher', cls='PhysicalAIServer'), ns)
    captured = []

    class _Pub:
        def publish(self, msg):
            captured.append(msg)

    class _Self:
        total_joint_order = list(V1_NAMES)
        _workflow_traj_publisher = _Pub()

        def get_logger(self):
            raise AssertionError('no log expected')

    node = _Self()
    publish = lambda pts: ns['_trajectory_publisher'](node, pts)  # noqa: E731

    entries = []

    def flush(producer, measured):
        for m in captured:
            entries.append({
                'producer': producer,
                'joint_names': list(m.joint_names),
                'points': [{'positions': list(p.positions),
                            'time_from_start': {'sec': p.time_from_start.sec,
                                                'nanosec': p.time_from_start.nanosec}}
                           for p in m.points],
                'measured_q_at_receipt': list(measured),
                'torque_on': True,
            })
            measured = list(m.points[-1].positions)
        captured.clear()
        return measured

    home = [0.0, 0.64, 0.64, 0.0, 0.0, 0.90]
    hover = [0.4, 1.10, 1.30, -0.80, 0.2, 0.90]

    # 1. a workflow move: build_segment -> chunked_publish (no pacing: stop never, sleep patched)
    tb.time.sleep = lambda s: None
    seg = tb.build_segment(home, hover, 2.0)
    tb.chunked_publish(publish, seg, lambda: False)
    flush('workflow_chunk', home)

    # 2. a replay pair: build_linear_segment at 25 fps chunks
    lin = tb.build_linear_segment(hover, home, 1.6, fps=25)
    tb.chunked_publish(publish, lin, lambda: False, fps=25)
    flush('replay_chunk', hover)

    # 3. the inference single point at 1.5/fps (DataConverter.set_action_duration_from_fps rule)
    dur_ns = max(int(1.5 * 1e9 / 30), 1_000_000)
    entries.append({
        'producer': 'inference_point',
        'joint_names': list(V1_NAMES),
        'points': [{'positions': list(hover),
                    'time_from_start': {'sec': dur_ns // 1_000_000_000,
                                        'nanosec': dur_ns % 1_000_000_000}}],
        'measured_q_at_receipt': list(home), 'torque_on': True})

    # 4. the driver's own activation glide (build_boot_home), as the arm bridge will hand it to traj()
    consts = _module_constants(DRIVER, {'HOME_JOINTS_RAD', 'GRIPPER_OPEN_RAD', 'LOOP_HZ',
                                        'BOOT_HOME_DURATION_S'})
    dns = dict(consts)
    exec(_function_source(DRIVER, 'build_boot_home'), dns)
    limp = [0.3, 2.9, 0.2, -1.0, 0.5, 0.1]
    publish(dns['build_boot_home'](limp))
    flush('activation_home', limp)

    first_ts = {}
    for e in entries:
        p0 = e['points'][0]['time_from_start']
        first_ts.setdefault(e['producer'], []).append(
            (len(e['points']), p0['sec'] + p0['nanosec'] * 1e-9,
             e['points'][-1]['time_from_start']['sec']
             + e['points'][-1]['time_from_start']['nanosec'] * 1e-9))
    for k, v in first_ts.items():
        print(k, [(n, round(a, 9), round(b, 9)) for n, a, b in v])

    # strictly-increasing check on the truncated (sec, nanosec) times
    worst = None
    for e in entries:
        ts = [p['time_from_start']['sec'] * 10**9 + p['time_from_start']['nanosec'] for p in e['points']]
        d = [b - a for a, b in zip(ts, ts[1:])]
        if d:
            worst = min(d) if worst is None else min(worst, min(d))
    print('entries', len(entries), 'min step ns', worst)
    out = os.path.join(os.path.dirname(__file__), 'rail_fixture_sample.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(entries, f, indent=1)
    print('keys', sorted(entries[0]), 'bytes', os.path.getsize(out))


if __name__ == '__main__':
    main()
