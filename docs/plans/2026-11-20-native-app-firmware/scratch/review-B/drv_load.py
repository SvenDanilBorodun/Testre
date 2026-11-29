"""Review-B helper: load today's V1 driver pure functions/constants by AST (read-only)."""
import ast, os, sys, textwrap, math, time
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', '..'))
DOCKER = os.path.join(REPO, 'robotis_ai_setup', 'docker', 'open_manipulator')
sys.path.insert(0, DOCKER)
import feetech_bus as fb  # noqa
for k in list(os.environ):
    if k.startswith('EDUBOTICS_FEETECH_'):
        os.environ.pop(k)
PATH = os.path.join(DOCKER, 'feetech_arm_node.py')
SRC = open(PATH, encoding='utf-8').read()
TREE = ast.parse(SRC)
def load(names_f, names_c):
    ns = {'math': math, 'os': os, 'fb': fb, 'time': time}
    for node in TREE.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names_c for t in node.targets):
            exec(compile(ast.Module([node], []), PATH, 'exec'), ns)
        if isinstance(node, ast.FunctionDef) and node.name in names_f:
            exec(compile(textwrap.dedent(ast.get_source_segment(SRC, node)), PATH, 'exec'), ns)
    return ns
F = {'edge_parked_joints', 'wrong_way_joints', 'rad_to_tick', 'tick_to_rad', 'rad_to_command_tick',
     'interpolate_trajectory', '_parse_signs', '_parse_edge_margin', '_parse_torque_abort_ticks',
     '_parse_goal_edge_margin', '_parse_boot_pos_tolerance'}
C = {'SERVO_IDS', 'JOINT_NAMES', 'TICKS_PER_REV', 'CENTER_TICK', 'RAD_PER_TICK', '_DEFAULT_SIGNS', 'JOINT_SIGNS',
     '_DEFAULT_BOOT_POSITION_TOLERANCE_TICKS', 'BOOT_POSITION_TOLERANCE_TICKS', '_DEFAULT_EDGE_REFUSE_MARGIN_TICKS',
     '_EDGE_MARGIN_MAX_TICKS', 'EDGE_REFUSE_MARGIN_TICKS', '_DEFAULT_TORQUE_ABORT_ERROR_TICKS',
     '_TORQUE_ABORT_MIN_TICKS', '_TORQUE_ABORT_MAX_TICKS', 'TORQUE_ABORT_ERROR_TICKS',
     '_DEFAULT_GOAL_EDGE_MARGIN_TICKS', '_GOAL_EDGE_MARGIN_MAX_TICKS', 'GOAL_EDGE_MARGIN_TICKS',
     'JOINT_LIMITS_RAD', 'HOME_JOINTS_RAD', 'GRIPPER_OPEN_RAD', 'LOOP_HZ', 'WRITE_ACCELERATION',
     'GOAL_SPEED_CAP_STEPS', 'SEED_SPEED_STEPS', 'READ_FAIL_STOP_S', 'POST_ENERGISE_READ_ATTEMPTS'}
NS = load(F, C)
