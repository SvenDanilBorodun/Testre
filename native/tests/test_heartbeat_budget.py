# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A worker is free for the heartbeat whatever the node legitimately does, and none is when it does not (spec C, C4-09,
acceptance 14; SPEC-B §8.5). What a heartbeat proves is worth nothing if it flows from a tier that is stuck."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE / "tools"))
import product_path  # noqa: E402,F401  (the app's roots)
import reference_paths  # noqa: E402
from edubotics_robot import thread_budget as budget  # noqa: E402

SERVER = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))

LANES = json.loads((HERE / "fixtures" / "lane_table_step1.json").read_text("utf-8"))
CAP_S = 6.0                  # of a member's sleep: the bound is a second, and a longer one shows nothing more
GAP_S = 0.5                  # half of what the board waits
SENSORS = {"sensor_node", "node"}        # spun by a thread of their own, and none of the eight


def groups_of(entry: dict) -> set:
    """The groups an entry of the lane snapshot may run in, as the table names them."""
    if entry["node"] in SENSORS or entry["file"].endswith(("multi_subscriber.py", "studio_camera.py")):
        return set()
    group = entry["group"]
    found = set()
    for each in ([group["then"], group["else"]] if "if" in group else [group]):
        name = each["group"]
        if name.startswith("self._timer_group.get("):       # TimerManager's: its callers' entries say which
            continue
        found.add("own:" + entry["callback"].removeprefix("self.") if name == "own" else name.removeprefix("self."))
    return found


@pytest.mark.depsfree
def test_the_table_is_complete_and_no_scenario_takes_more_than_six_workers():
    snapshot = set().union(*(groups_of(entry) for entry in LANES["entries"]))
    bridge = {name for name in budget.GROUPS if name.startswith("bridge:")}
    assert snapshot | bridge == set(budget.GROUPS)
    for entry in LANES["entries"]:
        kinds = [each.get("kind") for each in ([entry["group"].get("then"), entry["group"].get("else")]
                                               if "if" in entry["group"] else [entry["group"]])]
        for name, kind in zip(sorted(groups_of(entry)), kinds) if len(kinds) == 1 else ():
            assert (kind or budget.EXCLUSIVE) == budget.GROUPS[name].kind, name
    assert all(group.why for group in budget.GROUPS.values())
    blocking = {name for name, group in budget.GROUPS.items() if group.worst_block_s >= 0.2}
    assert blocking == set().union(*budget.SCENARIOS.values())
    for scenario, members in budget.SCENARIOS.items():
        assert sum(members.values()) <= budget.MAY_BLOCK, scenario
        assert all(count == 1 or budget.GROUPS[name].kind == budget.REENTRANT for name, count in members.items()), scenario


@pytest.mark.depsfree
def test_the_numbers_are_the_code_s_own():
    """The waits the table adds up, read where they are written."""
    node = Path(reference_paths.abspath(reference_paths.SERVER_NODE)).read_text("utf-8")
    torque = node[node.index("    def _set_follower_torque("):]
    torque = torque[:torque.index("\n    def ", 10)]
    assert "wait_for_service(timeout_sec=2.0)" in torque and "time.monotonic() + 3.0" in torque
    assert budget._TORQUE_S == 5.0 and node.count("self._manual_lock.acquire(timeout=6.0)") == 3
    data = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE), "data_processing", "data_manager.py").read_text("utf-8")
    assert "HUB_CHECK_TIMEOUT_S = 15.0" in data and "result_queue.get(timeout=8.0)" in data
    from edubotics_robot.arm_bridge import link_iface

    bridge = REPO / "native" / "engine" / "edubotics_robot" / "arm_bridge"         # read: these two need the ROS names
    torque = (bridge / "torque.py").read_text("utf-8")
    assert link_iface.REQUEST_S == 2.0 and "\nBEFORE_S = 1.5 " in torque and "\nSEEN_S = 0.1 " in torque
    assert budget._POWER_S == 1.5 + link_iface.REQUEST_S + 0.1
    assert "\nNODE_BEFORE_S = 0.5 " in torque and 0.5 + link_iface.REQUEST_S + 0.1 < 3.0 - 0.3, "the node gives it 3.0 s"
    assert "\nREADING_S = 1.2 " in torque
    turn_and_stop = 1.2 + link_iface.REQUEST_S + link_iface.REQUEST_S
    rail = turn_and_stop + link_iface.REQUEST_S
    assert [budget.GROUPS[name].worst_block_s for name in ("bridge:rail", "bridge:svc", "bridge:tick")] == pytest.approx(
        [rail, budget._POWER_S + 1.2 + turn_and_stop, budget._POWER_S + rail + link_iface.REQUEST_S])


@pytest.fixture
def with_the_bridge():
    import bridge_rig                            # the shim, before a test names a callback group
    import fake_link

    return lambda: bridge_rig.Rig(fake_link.FakeLink())


@pytest.mark.stack
def test_the_bridge_has_the_four_groups_of_the_table(with_the_bridge):
    from rclpy.callback_groups import MutuallyExclusiveCallbackGroup

    with with_the_bridge() as rig:
        found = {}
        for entity in (*rig.bridge.node.timers, *rig.bridge.node.subscriptions, *rig.bridge.node.services):
            name = getattr(entity, "srv_name", None) or getattr(entity, "topic_name", None) or entity.callback.__qualname__
            found.setdefault(entity.callback_group, []).append(name)
        by_kind = sorted((isinstance(group, MutuallyExclusiveCallbackGroup), sorted(names)) for group, names in found.items())
        assert by_kind == [
            (False, ["/dynamixel_hardware_interface/set_dxl_torque", "/edubotics/activate", "/v1/set_torque"]),
            (True, ["/leader/joint_trajectory"]),
            (True, ["Activation.attach.<locals>.again", "ArmBridge._tick"]),
            (True, ["Heartbeat.beat"])]


def beats_beside(with_the_bridge, members: dict, seconds: float) -> list:
    """The moments of the heartbeats while each member sleeps in its kind of group, all begun together, and when it was over."""
    from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup

    with with_the_bridge() as rig:
        rig.ready()
        rig.until(lambda: rig.bridge.holds())
        inside, together = [], threading.Event()

        def member(sleeps: float):
            first = threading.Lock()

            def callback() -> None:
                if first.acquire(blocking=False):
                    together.wait(5)
                    inside.append(time.monotonic())
                    time.sleep(sleeps)
            return callback
        begun = time.monotonic()
        for name, count in members.items():
            group = budget.GROUPS[name]
            shared = (MutuallyExclusiveCallbackGroup if group.kind == budget.EXCLUSIVE else ReentrantCallbackGroup)()
            for _ in range(count):
                rig.server.create_timer(0.001, member(min(group.worst_block_s, seconds)), callback_group=shared)
        time.sleep(0.2)
        together.set()
        rig.until(lambda: len(inside) == sum(members.values()))
        time.sleep(seconds + 0.5)
        return [*(call.at for call in rig.link.calls if call.what == "heartbeat" and call.at >= begun), time.monotonic()]


@pytest.mark.stack
@pytest.mark.parametrize("scenario", budget.SCENARIOS)
def test_no_scenario_starves_the_heartbeat(with_the_bridge, scenario, record_property):
    beats = beats_beside(with_the_bridge, budget.SCENARIOS[scenario], CAP_S)
    gap = max(b - a for a, b in zip(beats, beats[1:]))
    record_property("largest_gap_s", round(gap, 3))
    assert gap <= GAP_S and len(beats) >= CAP_S * 15


@pytest.mark.stack
def test_a_saturated_executor_sends_no_heartbeat(with_the_bridge):
    """The proof is honest: with every worker stuck nothing goes out, and afterwards one, not the ones that are missing."""
    from rclpy.callback_groups import ReentrantCallbackGroup

    with with_the_bridge() as rig:
        rig.ready()
        rig.until(lambda: rig.bridge.holds())
        inside, over = [], threading.Event()

        def stuck() -> None:
            if len(inside) < budget.WORKERS:
                inside.append(threading.get_ident())
                over.wait(10)
        group = ReentrantCallbackGroup()
        for _ in range(budget.WORKERS):
            rig.server.create_timer(0.001, stuck, callback_group=group)
        rig.until(lambda: len(inside) == budget.WORKERS)
        time.sleep(0.05)
        begun = time.monotonic()
        time.sleep(1.5)
        ended = time.monotonic()
        over.set()
        time.sleep(0.3)
        beats = [call.at for call in rig.link.calls if call.what == "heartbeat" and call.at >= begun]
        assert not [at for at in beats if at < ended]
        # the vendored timer rule moves a late timer to its next period: one now, and then every 0.05 s
        assert ended <= beats[0] <= ended + 0.1 and len([at for at in beats if at <= ended + 0.04]) <= 2, beats


# ── how long the interpreter is held ─────────────────────────────────────────────────────────────────────────

def _tower_legs():
    import test_fixture_guard as cases

    sets = [(cases.guard(arm, calibrated), cases.q20_legs(arm)) for arm in ("v1", "omx") for calibrated in (True, False)]
    assert sum(len(legs) for _, legs in sets) == 800
    return lambda: [guard.dense_leg(a, b, grip, grip) for guard, legs in sets for _, a, b, grip in legs]


def _arm_check():
    import autocal_sim
    import numpy as np
    from physical_ai_server.workflow.autocal import arm_check

    draws = np.random.default_rng([7, 1])
    kit = autocal_sim.sample_kit("v1", draws, autocal_sim.Options())
    given = autocal_sim.arm_check_inputs(kit, draws, autocal_sim.Options())
    prepared = arm_check.prepare("v1", given.records, given.looks)
    return lambda: autocal_sim.solve_arm_check(kit, prepared)


def _program():
    from physical_ai_server.workflow.interpreter import Interpreter
    from physical_ai_server.workflow.v1_ik import V1IKSolver
    from physical_ai_server.workflow.workflow_manager import WorkflowManager

    def block(number: int, following=None) -> dict:
        pin = {"type": "edubotics_destination_pin", "id": f"pin{number}",
               "fields": {"X": str(0.15 + number % 10 / 100), "Y": "0.0", "Z": "0.05"}}
        made = {"type": "edubotics_move_to", "id": f"m{number}", "inputs": {"DESTINATION": {"block": pin}}}
        return made if following is None else {**made, "next": {"block": following}}
    chain = None
    for number in range(150):                    # a chain this long is what a program of blocks is
        chain = block(number, chain)
    text = json.dumps({"blocks": {"blocks": [chain]}, "padding": ""})
    text = text[:-2] + "x" * (256 * 1024 - len(text)) + text[-2:]
    manager = WorkflowManager(publisher=lambda points: None, ik_factory=V1IKSolver)

    def check() -> None:
        json.loads(text)
        manager._ik_precheck(Interpreter.from_json(text), V1IKSolver())
    return check


def _picture():
    from edubotics_idl import convert
    from sensor_msgs.msg import CompressedImage

    message = CompressedImage(format="jpeg", data=os.urandom(1280 * 960 // 4))
    return lambda: json.dumps(convert.extract_values(message))


@pytest.mark.stack
@pytest.mark.parametrize("operation", [_tower_legs, _arm_check, _program, _picture], ids=lambda made: made.__name__[1:])
def test_no_gil_hold_reaches_the_bound(operation, record_property):
    """Each heavy thing the tier computes, beside a thread that only wants to wake up: how late it is."""
    import bridge_rig  # noqa: F401  (the shim first)

    if str(SERVER / "test") not in sys.path:
        sys.path.append(str(SERVER / "test"))
    run = operation()
    late, over = [0.0], threading.Event()

    def probe() -> None:
        while not over.is_set():
            asleep = time.perf_counter()
            time.sleep(0.01)
            late.append(time.perf_counter() - asleep - 0.01)
    thread = threading.Thread(target=probe)
    thread.start()
    begun = time.perf_counter()
    try:
        run()
    finally:
        took = time.perf_counter() - begun
        over.set()
        thread.join()
    record_property("took_s", round(took, 3))
    record_property("largest_overshoot_s", round(max(late), 4))
    if sys.platform != "win32":                  # there it is measured: the slow PC's number is the school gate's
        assert max(late) < 0.3, late


@pytest.mark.stack
def test_the_hugging_face_helper_costs_a_worker_what_the_table_says(record_property):
    """Its start and its end, with the real process and nobody waiting for it: what is left is what the system takes to make one."""
    import bridge_rig  # noqa: F401  (the shim first)

    if str(SERVER) not in sys.path:
        sys.path.append(str(SERVER))
    from physical_ai_server.data_processing.hf_api_worker import HfApiWorker

    took = {"start": [], "end": []}
    for _ in range(6):
        helper = HfApiWorker()
        for what, does in (("start", helper.start), ("end", helper.stop)):
            begun = time.perf_counter()
            does()
            took[what].append(time.perf_counter() - begun)
    for what, seconds in took.items():
        record_property(f"{what}_s", " ".join(f"{s:.4f}" for s in seconds))
    if sys.platform != "win32":                  # there it is measured: the slow PC's number is the school gate's
        assert sorted(took["start"])[3] + sorted(took["end"])[3] < budget.GROUPS["_hf_worker_cb_group"].worst_block_s, took
