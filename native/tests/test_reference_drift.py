# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The reference re-check (spec C, C4-04; Appendix 1 A6): the checked-in fixtures still are what the pinned
reference image answers.

With ``EDUBOTICS_REFERENCE_CHECK=1`` (the Linux leg of ``native-proof.yml`` sets it when a change touched the
runtime, the shim, the rosbridge subset or the differential files, and on a dispatch) this pulls the image named
by digest in ``differential/REFERENCE_IMAGE`` with the runner's own Docker when it is not local, re-records every
scenario, ``rclpy_api.json`` and r20 into a temporary directory and fails when a property, the provenance (the
rclpy, rcl, rosbridge and web_video_server versions, ``dpkg --verify``), the sha256 of rclpy's four scheduler files
- which must also still equal the vendored copies (IDEA-C1 condition b) - or the API differs. Elsewhere it skips
with that reason and ``test_differential.py`` alone runs; the comparison itself is tested everywhere.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures" / "rclpy_reference"
SHIM = HERE.parent / "engine" / "compat_ros" / "rclpy"
sys.path.insert(0, str(HERE / "differential"))
sys.path.insert(0, str(HERE / "differential" / "scenarios"))
sys.path.insert(0, str(HERE / "tools"))
import properties  # noqa: E402
import recorder  # noqa: E402
import reference_pull  # noqa: E402

R20 = "r20_message_field_types"


def drift(fresh: dict, recorded: dict) -> list[str]:
    """What differs between a fresh recording and the checked-in fixtures, both ``{file name: fixture}``."""
    found = []
    if set(fresh) != set(recorded):
        found.append(f"fixtures: fresh {sorted(fresh)} != recorded {sorted(recorded)}")
    for name in sorted(set(fresh) & set(recorded)):
        new, old = fresh[name], recorded[name]
        if new["image"]["id"] != old["image"]["id"]:
            found.append(f"{name}: image {new['image']['id']} != {old['image']['id']}")
        for key in ("ros_packages", "dpkg_verify", "vendored_sha256", "python"):
            if key in old.get("provenance", {}) and new["provenance"].get(key) != old["provenance"][key]:
                found.append(f"{name}: provenance {key} {new['provenance'].get(key)!r} != {old['provenance'][key]!r}")
        scenario = name[:-len(".json")]
        if scenario in properties.PROPERTIES:
            new_properties = properties.PROPERTIES[scenario](new["observations"])
            old_properties = properties.PROPERTIES[scenario](old["observations"])
            if new_properties != old_properties:
                found.append(f"{name}: properties {new_properties!r} != {old_properties!r}")
        elif "api" in old and new["api"] != old["api"]:
            found.append(f"{name}: rclpy's public names changed")
        elif scenario == R20 and new["observations"] != old["observations"]:
            found.append(f"{name}: the message classes' observations changed")
    return found


def vendored_drift(fixtures: dict) -> list[str]:
    """Where the image's rclpy files (as a recording saw them) and the vendored copies part."""
    found = []
    for name, fixture in sorted(fixtures.items()):
        for file_name, digest in fixture.get("provenance", {}).get("vendored_sha256", {}).items():
            vendored = hashlib.sha256((SHIM / file_name).read_bytes()).hexdigest()
            if digest != vendored:
                found.append(f"{name}: the image's {file_name} is {digest}, the vendored copy {vendored}")
    return found


def _load(directory: Path) -> dict:
    return {p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.json"))}


@pytest.mark.depsfree
def test_the_comparison_sees_every_kind_of_drift():
    recorded = _load(FIXTURES)
    assert drift(recorded, recorded) == [] and vendored_drift(recorded) == []
    cases = {
        "a property": ("r19_subscription_count.json", lambda f: f["observations"].update(counts=[0, 0, 0])),
        "a package version": ("r01_default_group.json",
                              lambda f: f["provenance"]["ros_packages"].__setitem__(1, "ros-jazzy-rclpy 7.1.13-1")),
        "a scheduler file": ("ready_order.json", lambda f: f["provenance"]["vendored_sha256"].update(task_py="0")),
        "the image": ("r12_node_names.json", lambda f: f["image"].update(id="sha256:other")),
        "the API": ("rclpy_api.json", lambda f: f["api"]["Node"].append("new_method")),
        "r20": (f"{R20}.json", lambda f: f["observations"]["types"].clear()),
    }
    for label, (name, change) in cases.items():
        fresh = json.loads(json.dumps(recorded))
        change(fresh[name])
        assert len(drift(fresh, recorded)) == 1, label
    fresh = json.loads(json.dumps(recorded))
    fresh["r01_default_group.json"]["provenance"]["vendored_sha256"]["executors.py"] = "0" * 64
    assert len(vendored_drift(fresh)) == 1
    del fresh["publish_copy.json"]
    assert drift(fresh, recorded)[0].startswith("fixtures: ")


@pytest.mark.depsfree
def test_a_pull_the_registry_drops_is_tried_again(monkeypatch):
    """One dropped connection turned a proof run red (2026-12-23)."""
    monkeypatch.setattr(reference_pull.time, "sleep", lambda _s: None)
    for answers, ends in (([0], None), ([1, 1, 0], None), ([1, 1, 1, 0], None), ([1, 1, 1, 1], RuntimeError)):
        left = list(answers)                             # the look whether it is here, then each pull
        monkeypatch.setattr(reference_pull.subprocess, "run",
                            lambda argv, **_: subprocess.CompletedProcess(argv, left.pop(0)))
        if ends:
            with pytest.raises(ends):
                reference_pull.have("image@sha256:0")
        else:
            reference_pull.have("image@sha256:0")
        assert left == []


def recheck(out: Path) -> list[str]:
    """Re-record everything from the reference image into ``out`` and answer the drift. Never asks git: the
    Windows leg's standard user cannot read the checkout's repository, and a re-check judges recordings, not
    the tree (``test_the_recheck_never_calls_git``)."""
    image = recorder.reference_image()
    reference_pull.have(image)
    digests = json.loads(subprocess.run(["docker", "image", "inspect", image], capture_output=True, text=True,
                                        check=True).stdout)[0]["RepoDigests"]
    assert image in digests
    recorder.record(image, recorder.scenario_ids(), out, require_clean=False)
    import r20_message_field_types as r20
    r20.record(image, out / f"{R20}.json", require_clean=False)
    fresh, recorded = _load(out), _load(FIXTURES)
    return drift(fresh, recorded) + vendored_drift(fresh)


@pytest.mark.depsfree
def test_the_recheck_never_calls_git(tmp_path, monkeypatch):
    """The re-check's every command, with Docker answered from the checked-in fixtures: none is git, the fixtures
    answer themselves without drift, and every fresh recording names the host it ran on."""
    recorded = _load(FIXTURES)
    any_fixture = recorded["r01_default_group.json"]
    commands = []

    def fake_run(command, *args, **kwargs):
        commands.append(list(command))
        if command[0] != "docker":
            raise AssertionError(f"the re-check ran {command[0]}: {command}")
        if command[1:3] == ["image", "inspect"]:
            meta = [{"Id": any_fixture["image"]["id"], "RepoDigests": any_fixture["image"]["repo_digests"],
                     "Architecture": "amd64", "Created": recorded[f"{R20}.json"]["image"].get("created")}]
            return subprocess.CompletedProcess(command, 0, json.dumps(meta), "")
        script = command[-1]
        if "--inside" in script:
            answer = {"provenance": any_fixture["provenance"], "rclpy_api": recorded["rclpy_api.json"]["api"],
                      "observations": {name[:-len(".json")]: fixture["observations"]
                                       for name, fixture in recorded.items() if "observations" in fixture}}
        else:
            answer = {key: recorded[f"{R20}.json"][key] for key in ("provenance", "observations")}
        return subprocess.CompletedProcess(command, 0, json.dumps(answer) + "\n", "")
    monkeypatch.setattr(subprocess, "run", fake_run)
    assert recheck(tmp_path) == []
    assert [command[:3] for command in commands if command[1] == "run"] == [["docker", "run", "--rm"]] * 2
    fresh = _load(tmp_path)
    assert all("recorded_on" in fixture for name, fixture in fresh.items() if name != f"{R20}.json")


@pytest.mark.stack
@pytest.mark.skipif(os.environ.get("EDUBOTICS_REFERENCE_CHECK") != "1",
                    reason="the reference re-check runs only with EDUBOTICS_REFERENCE_CHECK=1 (Appendix 1 A6)")
def test_the_reference_image_still_answers_the_fixtures(tmp_path):
    found = recheck(tmp_path)
    assert not found, "\n".join(found)
