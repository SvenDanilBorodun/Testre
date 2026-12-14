# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The compatibility runtime against real rclpy, scenario by scenario (spec C, C4-04; Appendix 1 A3, A4).

Each ``test_<id>`` runs ``native/tests/differential/scenarios/<id>.py`` under the runtime in a child
interpreter (``-X utf8 -I``, its import path set in its own code) and holds the PROPERTIES
``differential/properties.py`` extracts from that run equal to those of the reference fixture
``fixtures/rclpy_reference/<id>.json``, which ``differential/record_reference.sh`` recorded from real rclpy 7.1.4
in the reference image; the fixture itself must show what Appendix 1 A2/A3 measured (``properties.EXPECTED``).
Values that are reported, never compared (the default group's ``service_calls_done``, the timer jitter, which
error ended a stopped ``spin``, ``load_distributions``' distributions), go into the JUnit file as properties, with
the host the reference was recorded on (an emulated amd64 says its timings are an emulator's); on the Windows leg
the timer-grid jitter is also printed as a workflow notice, so the run's page shows it (its pass bar is spec B's
S11, not a number here).
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
DIFFERENTIAL = HERE / "differential"
FIXTURES = HERE / "fixtures" / "rclpy_reference"
sys.path.insert(0, str(DIFFERENTIAL))
import harness  # noqa: E402
import properties  # noqa: E402
import recorder  # noqa: E402

# The longest scenario child took 4.3 s on a workstation (load_distributions, r06, r11, publish_copy's 15 children);
# a 2-vCPU Windows runner as a standard user gets 30 times that.
SCENARIO_TIMEOUT_S = 128
REFERENCE_VERSIONS = {"ros-jazzy-rclpy": "7.1.4", "ros-jazzy-rcl": "9.2.7", "ros-jazzy-rosbridge-server": "2.4.2",
                      "ros-jazzy-web-video-server": "2.1.1"}


def run_runtime(scenario: str) -> dict:
    """The observations of ``scenario`` under the runtime, in a fresh child interpreter."""
    child = subprocess.run([sys.executable, "-X", "utf8", "-I", str(DIFFERENTIAL / "harness.py"), "--side", "runtime",
                            scenario], capture_output=True, text=True, timeout=SCENARIO_TIMEOUT_S,
                           stdin=subprocess.DEVNULL)
    assert child.returncode == 0, f"{scenario} exited {child.returncode}:\n{child.stderr[-4000:]}"
    return harness.parse(child.stdout)


def reference(scenario: str) -> dict:
    return json.loads((FIXTURES / f"{scenario}.json").read_text(encoding="utf-8"))


def judge(scenario: str, record_property) -> dict:
    """Hold the runtime's properties of ``scenario`` to the reference's; answer the runtime's observations."""
    recorded = reference(scenario)
    expected = properties.PROPERTIES[scenario](recorded["observations"])
    for name, value in properties.EXPECTED.get(scenario, {}).items():
        assert expected[name] == value, f"the reference fixture does not show {name!r}: {expected[name]!r}"
    observed = run_runtime(scenario)
    if scenario in properties.REPORTED:
        for side, observations in (("reference", recorded["observations"]), ("runtime", observed)):
            record_property(f"{scenario}.{side}", json.dumps(properties.REPORTED[scenario](observations)))
        record_property(f"{scenario}.reference_recorded_on", json.dumps(recorded["recorded_on"]))
    assert properties.PROPERTIES[scenario](observed) == expected
    return observed


@pytest.mark.depsfree
def test_every_scenario_is_judged_and_recorded():
    assert set(properties.SCENARIOS) == set(recorder.scenario_ids())
    assert set(properties.EXPECTED) <= set(properties.SCENARIOS)
    assert set(properties.REPORTED) <= set(properties.SCENARIOS)
    tests = {name[len("test_"):] for name in globals() if name.startswith("test_")}
    assert set(properties.SCENARIOS) <= tests, "every scenario has its test_<id>"
    assert sorted(p.stem for p in FIXTURES.glob("*.json")) == sorted([*properties.SCENARIOS, "r20_message_field_types",
                                                                   "rclpy_api"])


@pytest.mark.depsfree
def test_every_fixture_comes_from_the_reference_image():
    """Appendix 1 A6: the digest, the rclpy/rcl/rosbridge/web_video_server versions, a clean ``dpkg --verify``,
    the sha256 of the four scheduler files and the host it was recorded on (emulated or not), in every fixture."""
    image = recorder.reference_image()
    assert image.startswith("ghcr.io/svendanilborodun/physical-ai-server@sha256:")
    for scenario in properties.SCENARIOS:
        fixture = reference(scenario)
        assert fixture["scenario"] == scenario
        assert fixture["image"]["ref"] == image and image in fixture["image"]["repo_digests"]
        assert fixture["image"]["architecture"] == "amd64"
        provenance = fixture["provenance"]
        versions = dict(line.split(" ", 1) for line in provenance["ros_packages"])
        for package, version in REFERENCE_VERSIONS.items():
            assert versions[package].split("-")[0] == version, (scenario, package, versions[package])
        assert provenance["dpkg_verify"] == {"exit": 0, "lines": []}
        assert sorted(provenance["vendored_sha256"]) == sorted(recorder.VENDORED)
        assert set(fixture["recorded_on"]) == {"machine", "system", "amd64_emulated"}, scenario


def _test(scenario):
    @pytest.mark.stack
    def test(record_property):
        judge(scenario, record_property)
    test.__name__ = f"test_{scenario}"
    test.__doc__ = f"Scenario {scenario}: the runtime's properties equal real rclpy's."
    return test


for _scenario in properties.SCENARIOS:
    if _scenario not in ("r11_timer_grid", "publish_copy"):
        globals()[f"test_{_scenario}"] = _test(_scenario)


@pytest.mark.stack
def test_r11_timer_grid(record_property, capsys):
    observed = judge("r11_timer_grid", record_property)
    if sys.platform == "win32":
        jitter = properties.timer_jitter_ms(observed["idle"])
        with capsys.disabled():
            print(f"\n::notice title=r11_timer_grid timer-grid jitter (Windows, idle 20 ms timer)::"
                  f"p50 {jitter['p50_ms']} ms, p99 {jitter['p99_ms']} ms over {jitter['calls']} calls")


@pytest.mark.stack
def test_publish_copy(record_property):
    """The publish contract: the runtime delivers what the wire delivers and refuses where real ROS aborts,
    corrupts or raises; the fixture shows which real ROS did, case by case."""
    recorded = reference("publish_copy")["observations"]
    assert [properties.outcome(case) for case in recorded["mistyped"]] == properties.MISTYPED_OUTCOMES
    assert [case["delivered"] for case in recorded["delivered"]][:len(properties.DELIVERED_REPRS)] == \
        properties.DELIVERED_REPRS
    observed = judge("publish_copy", record_property)
    refused = [case for case in observed["mistyped"] if "raised" in case]
    assert {case["raised"] for case in refused} <= {"TypeError", "OverflowError"}
    assert all(case["exit"] == 0 for case in observed["mistyped"])
    # The INTENTIONAL difference: what real ROS delivers corrupted, the runtime refuses with an OverflowError.
    for name, cases in (("reference", recorded["mistyped"]), ("runtime", observed["mistyped"])):
        present = [case["case"] for case in cases]
        assert all(case in present for case in properties.REFUSED_WHERE_ROS_CORRUPTS), name
    for case in recorded["mistyped"]:
        if case["case"] in properties.REFUSED_WHERE_ROS_CORRUPTS:
            assert properties.outcome(case) == "corrupts", case
    for case in observed["mistyped"]:
        if case["case"] in properties.REFUSED_WHERE_ROS_CORRUPTS:
            assert case.get("raised") == "OverflowError", case
