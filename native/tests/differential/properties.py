# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The properties each differential scenario is judged by (spec C, C4-04; Appendix 1 A3, A4).

``PROPERTIES[scenario](observations)`` reduces a run to what Appendix 1 A4 allows to compare: per-group maximum
concurrency, per-topic order and counts, timer calls as classes, latched replay yes/no, whether an exception
leaves ``spin``, whether a stopped entity fires again, whether a run ended by a shutdown - never exact
interleavings, thread ids, absolute timings below 5 ms or the default group's starvation count.
``test_differential.py`` holds the runtime's properties equal to the reference fixture's, and the fixture's to
``EXPECTED`` (what Appendix 1 A2/A3 measured on real rclpy, so a fixture that never showed a property fails);
``test_reference_drift.py`` holds a fresh recording to the fixture the same way. ``REPORTED`` values go into
the report and are never compared (IDEA-C1 condition e: no claim of identical behaviour under contention): the
default group's ``service_calls_done``, the timer jitter and ``load_distributions``' distributions.
"""

from __future__ import annotations

import math

GRID_TOLERANCE_S = 0.001     # the stamps' origin is taken a few microseconds before the timer exists
NOT_DELIVERED = "not delivered as published"


def _grid_after(t: float, period: float) -> float:
    """The first grid point strictly after ``t``."""
    return (math.floor(t / period + 1e-9) + 1) * period


def _percentile(values: list, fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def timer_jitter_ms(run: dict) -> dict:
    """Lateness of each call against the latest grid point at or before it (Appendix 1 A4), p50 and p99 in ms."""
    period = run["period_s"]
    late = [(t - math.floor(t / period + 1e-9) * period) * 1000.0 for t in run["calls_s"]]
    return {"p50_ms": round(_percentile(late, 0.5), 2), "p99_ms": round(_percentile(late, 0.99), 2),
            "calls": len(late)}


def _increasing(numbers: list) -> bool:
    return all(b > a for a, b in zip(numbers, numbers[1:]))


def r01_default_group(o):
    return {"max_concurrency": o["max_concurrency"]}


def r02_oneshot_vs_service(o):
    return {"max_concurrency": o["max_concurrency"], "every one-shot fired exactly once":
            o["fired"] == o["created"] == 15 and o["fired_once"] == [1]}


def r03_sampler_vs_service(o):
    return {"max_concurrency": o["max_concurrency"], "samples_inside_service": o["samples_inside_service"],
            "resumes within one period": o["resume_after_s"] is not None and o["resume_after_s"] <= o["period_s"]}


def r04_record_group(o):
    return {"max_by_group": o["max_by_group"], "max_across": o["max_across"]}


def r05_guard_and_timer_one_group(o):
    return {"max_concurrency": o["max_concurrency"], "both ran": o["guard_ran"] and o["timer_ran"]}


def r06_ticker_during_block(o):
    return {run: run_o["max_gap_s"] <= 0.150 for run, run_o in o.items()}


def r07_single_thread_order(o):
    received = o["received"]
    return {"each topic in order": all(_increasing(numbers) for numbers in received.values()),
            "both topics arrive": all(received.values()), "callback_threads": o["callback_threads"]}


def r08_on_demand_subscription(o):
    return {"first_phase": o["first_phase"] > 0, "while_gone": o["while_gone"], "third_phase": o["third_phase"] > 0}


def r09a_burst_after_stall(o):
    return {"thirty": o["thirty"], "forty": o["forty"]}


def r09b_latched_replay(o):
    return dict(o)


def r09e_reliable_keep_last(o):
    return {"all 200 in order": o["received"] == list(range(200))}


def r10_guard_from_foreign_thread(o):
    return {run: 1 <= len(names) <= 2 and "foreign" not in names for run, names in o.items()}


def r11_timer_grid(o):
    stall = o["stall"]
    period, calls, end = stall["period_s"], stall["calls_s"], stall["stall_end_s"]
    after = [t for t in calls if t >= end]
    catch_up = after[0]
    grid_indices = [math.floor(t / period + 1e-9) for t in after]
    coarse = o["coarse"]
    coarse_after = [t for t in coarse["calls_s"] if t >= coarse["stall_end_s"]]
    return {
        "no call during the own blocking callback": len([t for t in calls if calls[0] < t < end]) == 0,
        "one late call, then the next grid point": after[1] >= _grid_after(catch_up, period) - GRID_TOLERANCE_S,
        "the passed grid points are skipped": (math.floor(catch_up / period) - math.floor(calls[0] / period)) >= 10
        and len(after) <= math.floor((after[-1] - catch_up) / period) + 2,
        "every grid point is called at most once": _increasing(grid_indices),
        "back on the creation grid": coarse_after[1] - _grid_after(coarse_after[0], coarse["period_s"])
        < coarse["period_s"] / 2,
    }


def r11_timer_self_destroy(o):
    return {"before_reset": o["before_reset"], "destroyed stays quiet": o["after_reset"]["destroy"] == 1,
            "cancelled fires again after reset": o["after_reset"]["cancel"] > o["before_reset"]["cancel"],
            "is_canceled_before_reset": o["is_canceled_before_reset"]}


def r11_timer_recreate_same_group(o):
    return {"before_stop": o["before_stop"] > 0, "while_stopped": o["while_stopped"],
            "after_restart": o["after_restart"] > 0, "restarted_in_the_same_group": o["restarted_in_the_same_group"],
            "stopped_timer_still_in_node_timers": o["stopped_timer_still_in_node_timers"],
            "max_concurrency": o["max_concurrency"]}


def r12_node_names(o):
    return dict(o)


def r13_exception_propagates(o):
    return dict(o)


def _ended(outcome: str) -> bool:
    """A loop's end ``ros_shutdown.ended_by_shutdown`` takes as the stop: it returned, or the rule accepted it."""
    return outcome == "returned" or outcome.endswith(" accepted")


def r14_spin_ends_on_shutdown(o):
    trials = o["trials"]
    return {"every trial spun": all(t["ready"] for t in trials),
            "main ended by the shutdown": all(_ended(t.get("main", "")) for t in trials),
            "the sensor loop ended by the shutdown": all(_ended(t.get("sensor", "")) for t in trials),
            "finally ran once": all(t.get("finally_runs") == 1 for t in trials),
            "exit 0": all(t["exit"] == 0 for t in trials), "trials": len(trials)}


def r16_parameters(o):
    return dict(o)


def r17_clock_is_wall(o):
    return dict(o)


def r18_subscribe_before_publish(o):
    return dict(o)


def r19_subscription_count(o):
    return dict(o)


def r22_name_resolution(o):
    return dict(o)


def count_publishers(o):
    return dict(o)


def r21_decode_parity(o):
    return dict(o)


def rcl_timer_rules(o):
    return dict(o)


def ready_order(o):
    return dict(o)


def published(case: dict, reference: bool) -> str:
    """What reached the subscriber: the value; ``NOT_DELIVERED`` when the process aborted or ``publish`` raised,
    and - on the reference only - when the value arrived corrupted (not what the value converted to the field's
    type would be), which the runtime must REFUSE instead; or that ``publish`` returned with nobody subscribed."""
    if case["exit"] != 0 or "raised" in case:
        return NOT_DELIVERED
    if case["count"] == 0:
        return "published to nobody"
    if case["delivered"] != case["intended"]:
        return NOT_DELIVERED if reference else f"corrupts to {case['delivered']}"
    return f"delivers {case['delivered']}"


def outcome(case: dict) -> str:
    """How real ROS ended a mistyped publish (the reference): aborts, raises, corrupts or delivers."""
    if case["exit"] < 0:
        return "aborts"
    if "raised" in case:
        return "raises"
    if case["count"] == 0:
        return "published to nobody"
    return "delivers" if case["delivered"] == case["intended"] else "corrupts"


def publish_copy(o):
    reference = o["side"] == "reference"
    return {"identity": o["identity"],
            "delivered": [(c["case"], c["delivered"], c["type"]) for c in o["delivered"]],
            "mistyped": [(c["case"], published(c, reference)) for c in o["mistyped"]]}


def after_shutdown(o):
    return dict(o)


def topic_type_mismatch(o):
    return dict(o)


def service_routing(o):
    return dict(o)


def untimed_wakes(o):
    return dict(o)


def load_distributions(o):
    """Only that everything ran: the distributions themselves are REPORTED (IDEA-C1 condition e)."""
    return {"the record tick ran": o["record_tick_lateness_ms"]["n"] > 0,
            "the status ticker ran": o["status_gaps_ms"]["n"] > 0,
            "both cameras delivered": all(count > 0 for count in o["frames"].values())}


# Appendix 1 A3's differential rows, IDEA-C1 step 3 (rcl_timer_rules) and step 4 (load_distributions, reported only),
# A4's ready order, the publish contract, what rcl refuses after a shutdown, for a second type on a topic and
# for a response's routing, and (C4-05) a node's count of a topic's publishers and the recorder's decode (R21).
SCENARIOS = (
    "r01_default_group", "r02_oneshot_vs_service", "r03_sampler_vs_service", "r04_record_group",
    "r05_guard_and_timer_one_group", "r06_ticker_during_block", "r07_single_thread_order",
    "r08_on_demand_subscription", "r09a_burst_after_stall", "r09b_latched_replay", "r09e_reliable_keep_last",
    "r10_guard_from_foreign_thread", "r11_timer_grid", "r11_timer_self_destroy", "r11_timer_recreate_same_group",
    "r12_node_names", "r13_exception_propagates", "r14_spin_ends_on_shutdown", "r16_parameters",
    "r17_clock_is_wall", "r18_subscribe_before_publish", "r19_subscription_count", "r22_name_resolution",
    "rcl_timer_rules", "ready_order", "publish_copy", "after_shutdown", "topic_type_mismatch", "service_routing",
    "untimed_wakes", "load_distributions", "count_publishers", "r21_decode_parity",
)
PROPERTIES = {name: globals()[name] for name in SCENARIOS}

# What real rclpy showed in Appendix 1 A2/A3 and in the measurements of C4-03 / C4-04: the reference fixture
# must show it too (a scenario absent here is compared to the fixture only).
EXPECTED = {
    "r01_default_group": {"max_concurrency": 1},
    "r02_oneshot_vs_service": {"max_concurrency": 1, "every one-shot fired exactly once": True},
    "r03_sampler_vs_service": {"max_concurrency": 1, "samples_inside_service": 0, "resumes within one period": True},
    "r04_record_group": {"max_by_group": {"record": 1, "service": 1}, "max_across": 2},
    "r05_guard_and_timer_one_group": {"max_concurrency": 1, "both ran": True},
    "r06_ticker_during_block": {"one_default_block": True, "seven_workers_blocked": True},
    "r07_single_thread_order": {"each topic in order": True, "both topics arrive": True, "callback_threads": 1},
    "r08_on_demand_subscription": {"first_phase": True, "while_gone": 0, "third_phase": True},
    "r09a_burst_after_stall": {"thirty": list(range(30)), "forty": list(range(8, 40))},
    "r09b_latched_replay": {
        "latched1_to_latched_reader": ["latched1:0"], "latched1_to_volatile_reader": [],
        "latched5_to_reader_depth10": [f"latched5:{n}" for n in range(2, 7)],
        "latched5_to_reader_depth2": ["latched5:5", "latched5:6"],
        "volatile_to_volatile_reader": ["volatile:live"], "volatile_to_latched_reader": [], "collision_flag": [False],
        "best_effort_to_reliable_reader": [], "best_effort_to_best_effort_reader": ["best_effort:live"],
        "default_qos_to_reliable_reader": ["default_qos:live"],
        "latched_to_best_effort_latched_reader": ["latched_be:live"]},
    "r09e_reliable_keep_last": {"all 200 in order": True},
    "r10_guard_from_foreign_thread": {"single": True, "multi": True},
    "r11_timer_grid": {name: True for name in (
        "no call during the own blocking callback", "one late call, then the next grid point",
        "the passed grid points are skipped", "every grid point is called at most once",
        "back on the creation grid")},
    "r11_timer_self_destroy": {"before_reset": {"cancel": 1, "destroy": 1}, "destroyed stays quiet": True,
                               "cancelled fires again after reset": True, "is_canceled_before_reset": True},
    "r11_timer_recreate_same_group": {"before_stop": True, "while_stopped": 0, "after_restart": True,
                                      "restarted_in_the_same_group": True, "stopped_timer_still_in_node_timers": True,
                                      "max_concurrency": 1},
    "r12_node_names": {"names": ["physical_ai_server", "physical_ai_server_sensors", "physical_ai_server_studio"]},
    "r13_exception_propagates": {"multi": "propagates: RuntimeError: callback failed",
                                 "single": "propagates: RuntimeError: callback failed"},
    "r14_spin_ends_on_shutdown": {"every trial spun": True, "main ended by the shutdown": True,
                                  "the sensor loop ended by the shutdown": True, "finally ran once": True,
                                  "exit 0": True},
    "r16_parameters": {"undeclared_is_absent": True},
    "r17_clock_is_wall": {"within_50_ms": True, "to_msg": "builtin_interfaces/Time", "to_msg_is_the_instant": True},
    "r18_subscribe_before_publish": {"matched": True, "received": ["after"]},
    "r19_subscription_count": {"counts": [0, 1, 0], "best_effort_writer_counts": [0, 1]},
    "count_publishers": {"counts": [0, 1, 2, 1, 0], "relative_name": 2, "other_topic": 0},
    "r22_name_resolution": {"received": {"relative_to_absolute": ["tick"], "absolute_to_relative": ["tick"]},
                            "topic_names": {"relative": "/r22_heartbeat", "absolute": "/r22_beat"}},
    "ready_order": {"order": ["tmr1", "tmr2", "sub1", "sub2", "gc1", "srv1", "srv2"]},
    "publish_copy": {"identity": {"is_the_published_object": False, "task_name": "before", "tags": ["a"],
                                  "two subscribers share one object": False,
                                  "a late latched reader gets": ["before", ["a"]],
                                  "mutated in place after publish": {
                                      "JointState": {reader: {"position[0]": 1.0} for reader in
                                                     ("first", "second", "late latched reader")},
                                      "Odometry": {reader: {"pose.covariance[0]": 1.0, "pose.pose.position.x": 1.0}
                                                   for reader in ("first", "second", "late latched reader")}}}},
    "after_shutdown": {"ok": "returned False", "publish": "RCLError: Failed to publish: publisher's context is invalid",
                       "create_timer": "RCLError: failed to create timer: the given context is not valid, either "
                                       "rcl_init() was not called or rcl_shutdown() was called."},
    "topic_type_mismatch": {"received": {"bool": [], "string": ["'text'"]}},
    "service_routing": {"answers": {"0": ["no", "no", "no"], "1": ["yes", "yes", "yes"]},
                        "served": {"first": 6, "second": 6}},
    "untimed_wakes": {"a waiting executor saw the timer fire": False, "reset of a cancelled timer ends the wait": True,
                      "the reset timer fired": True, "a subscription created while waiting ends the wait": True,
                      "it received": ["late subscription"]},
    "load_distributions": {"the record tick ran": True, "the status ticker ran": True, "both cameras delivered": True},
}

# How real ROS ended each mistyped publish of publish_copy (measured in the reference image, C4-03 and C4-04): the
# runtime refuses every one that does not deliver, and delivers the one that does.
MISTYPED_OUTCOMES = (["aborts"] * 6 + ["corrupts"] * 2 + ["raises"] * 3 + ["delivers"] + ["raises"] * 3
                     + ["corrupts"] * 4 + ["aborts"] * 2 + ["corrupts"] * 2)
# INTENTIONAL difference (owner's copy-and-refuse contract, conductor's ruling 2026-12-14): an int outside its
# field's width, which real ROS cuts and delivers corrupted, is refused by the runtime with an OverflowError.
REFUSED_WHERE_ROS_CORRUPTS = [
    ["physical_ai_interfaces", "TaskInfo", "num_episodes", "1_000_000"],
    ["physical_ai_interfaces", "TaskInfo", "episode_time_s", "65_536 + 7"],
    ["physical_ai_interfaces", "TaskInfo", "fps", "300"],
    ["physical_ai_interfaces", "Detection", "cx", "2 ** 31"],
    ["physical_ai_interfaces", "TaskInfo", "num_episodes", "65_536"],
    ["physical_ai_interfaces", "Detection", "cx", "-2 ** 31 - 1"],
]
# The values the wire delivers for publish_copy's well-typed cases (measured there too): float32 rounding, True as
# 1, NUL truncation, a str in a string sequence as its characters.
DELIVERED_REPRS = ["0.10000000149011612", "1", "0.5", "'a'", "['a', 'b']", "['a', 'b']", "array('d', [1.0, 2.5])",
                   "array('B', [255, 216])"]

REPORTED = {
    "r01_default_group": lambda o: {"service_calls_done": o["service_calls_done"], "calls": o["calls"]},
    "r11_timer_grid": lambda o: {"idle_20ms_jitter": timer_jitter_ms(o["idle"])},
    "r14_spin_ends_on_shutdown": lambda o: {"ends": sorted({f"main {t.get('main')}, sensor {t.get('sensor')}"
                                                            for t in o["trials"]})},
    "publish_copy": lambda o: {"mistyped": [(c["case"][1:], c.get("raised") or c.get("delivered") or c["exit"])
                                            for c in o["mistyped"]]},
    "load_distributions": dict,
}
