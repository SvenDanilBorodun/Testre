# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Records the differential scenarios under REAL rclpy in the reference image (spec C, C4-04; Appendix 1 A6).

    python native/tests/differential/recorder.py [--out DIR] [SCENARIO ...]

(``record_reference.sh`` is the one command.) The image is ``REFERENCE_IMAGE`` by digest and must be local:
the recorder never pulls. Every scenario runs in its own process inside ONE container (``--network none``,
the repository mounted read-only), and each writes ``fixtures/rclpy_reference/<id>.json``: the image's id and
digests, the reference's provenance (``rclpy``/``rcl``/rosbridge/web_video_server versions, ``dpkg --verify``
of rclpy and rcl, the sha256 of rclpy's ``executors.py``, ``callback_groups.py``, ``task.py`` and
``waitable.py``, the Python version), the host it ran on (``recorded_on``: whether the amd64 code ran emulated,
which is then what the reported timings measured) and the observations; and ``rclpy_api.json``, the public names
of rclpy's module, of ``rclpy.qos`` and of each class the runtime stands in for (``test_runtime_surface.py`` reads
it). Into the checked-in fixtures it records only from committed code: the tree may differ from its commit in the
fixtures alone. ``--out`` (the drift test's temp directory) skips that check.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
FIXTURES = REPO / "native" / "tests" / "fixtures"
REFERENCE_FIXTURES = FIXTURES / "rclpy_reference"
REFERENCE_IMAGE_FILE = HERE / "REFERENCE_IMAGE"
VENDORED = ("executors.py", "callback_groups.py", "task.py", "waitable.py")
ROS_PACKAGES = ("ros-jazzy-rclpy", "ros-jazzy-rcl", "ros-jazzy-rosbridge-server", "ros-jazzy-web-video-server")
# Every scenario together took 54 to 67 s on a workstation with the image's amd64 code emulated; each scenario
# gets 600 s, far above twice the whole recording, so a slow runner never decides.
SCENARIO_TIMEOUT_S = 600


def recorded_on() -> dict:
    """The host a recording ran on: on any other machine than x86-64 the image's amd64 code ran emulated, so the
    timings it reports (r11's jitter, ``load_distributions``) are an emulator's, not a runner's."""
    machine = platform.machine()
    return {"machine": machine, "system": platform.system(),
            "amd64_emulated": machine.lower() not in ("x86_64", "amd64")}


def reference_image() -> str:
    return REFERENCE_IMAGE_FILE.read_text(encoding="utf-8").strip()


def scenario_ids() -> list[str]:
    """Every scenario this recorder records: ``scenarios/*.py`` except C4-03's r20, which records itself
    (``record_reference.sh`` runs both)."""
    return sorted(p.stem for p in (HERE / "scenarios").glob("*.py") if not p.stem.startswith("r20_"))


def dirty_outside_fixtures() -> list[str]:
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=REPO,
                            capture_output=True, text=True, check=True)
    fixtures = FIXTURES.relative_to(REPO).as_posix() + "/"
    return sorted(line[3:] for line in status.stdout.splitlines() if not line[3:].startswith(fixtures))


def _rclpy_api() -> dict:
    """In the image: ``dir()`` of rclpy's module (fresh), of ``rclpy.qos`` and of an instance of each class."""
    import rclpy
    import rclpy.qos
    from rclpy.clock import Clock
    from rclpy.duration import Duration
    from rclpy.parameter import Parameter
    from std_msgs.msg import String
    from std_srvs.srv import Trigger

    def public(thing):
        return sorted(name for name in dir(thing) if not name.startswith("_"))
    fresh = subprocess.run([sys.executable, "-c", "import json, rclpy; print(json.dumps(sorted(n for n in dir(rclpy) "
                            "if not n.startswith('_'))))"], capture_output=True, text=True, check=True)
    rclpy.init()
    node = rclpy.create_node("rclpy_api")
    api = {
        "rclpy": json.loads(fresh.stdout), "rclpy.qos": public(rclpy.qos), "Node": public(node),
        "Publisher": public(node.create_publisher(String, "/rclpy_api", 1)),
        "Subscription": public(node.create_subscription(String, "/rclpy_api", lambda m: None, 1)),
        "Service": public(node.create_service(Trigger, "/rclpy_api/s", lambda a, b: b)),
        "Client": public(node.create_client(Trigger, "/rclpy_api/s")),
        "Timer": public(node.create_timer(1.0, lambda: None)),
        "GuardCondition": public(node.create_guard_condition(lambda: None)),
        "Logger": public(node.get_logger()), "Clock": public(Clock()), "Time": public(node.get_clock().now()),
        "Duration": public(Duration()), "Parameter": public(Parameter("p", value=1)),
        "QoSProfile": public(rclpy.qos.QoSProfile(depth=1)), "Context": public(rclpy.get_default_context()),
    }
    node.destroy_node()
    rclpy.try_shutdown()
    return api


def _inside(scenarios: list[str]) -> None:
    """In the image: the provenance and every scenario's observations as one JSON object on stdout."""
    import rclpy
    sys.path.insert(0, str(HERE))
    import harness
    rclpy_dir = Path(rclpy.__file__).parent

    def run(*command):
        return subprocess.run(command, capture_output=True, text=True, check=False)

    observed = {}
    for scenario in scenarios:
        child = run(sys.executable, str(HERE / "harness.py"), "--side", "reference", scenario)
        try:
            observed[scenario] = harness.parse(child.stdout)
        except ValueError as error:
            raise SystemExit(f"{scenario} failed in the reference (exit {child.returncode}):\n{error}\n"
                             f"{child.stderr[-4000:]}")
    verify = run("dpkg", "--verify", "ros-jazzy-rclpy", "ros-jazzy-rcl")
    provenance = {
        "ros_packages": run("dpkg-query", "-W", "-f", "${Package} ${Version}\\n", *ROS_PACKAGES).stdout.splitlines(),
        "dpkg_verify": {"exit": verify.returncode, "lines": verify.stdout.splitlines()},
        "vendored_sha256": {name: hashlib.sha256((rclpy_dir / name).read_bytes()).hexdigest() for name in VENDORED},
        "python": platform.python_version(),
    }
    print(json.dumps({"provenance": provenance, "observations": observed, "rclpy_api": _rclpy_api()}))


def record(image: str, scenarios: list[str], out: Path, require_clean: bool = True) -> None:
    if require_clean:
        dirty = dirty_outside_fixtures()
        if dirty:
            raise SystemExit("commit first: the tree differs outside the fixtures in " + ", ".join(dirty))
    inspected = subprocess.run(["docker", "image", "inspect", image], capture_output=True, text=True, check=False)
    if inspected.returncode != 0:
        raise SystemExit(f"{image} is not a local image: this recorder never pulls ({inspected.stderr.strip()})")
    meta = json.loads(inspected.stdout)[0]
    script = "/repo/" + Path(__file__).resolve().relative_to(REPO).as_posix()
    command = ["docker", "run", "--rm", "--pull", "never", "--platform", "linux/amd64", "--network", "none",
               "-v", f"{REPO}:/repo:ro", "--entrypoint", "/bin/bash", image, "-c",
               f"source /opt/ros/jazzy/setup.bash && source \"$COLCON_WS/install/setup.bash\" && cd /tmp && "
               f"exec python3 {script} --inside {' '.join(scenarios)}"]
    result = subprocess.run(command, capture_output=True, text=True, check=False,
                            timeout=SCENARIO_TIMEOUT_S * max(1, len(scenarios)))
    if result.returncode != 0:
        raise SystemExit(f"the reference run failed in {image}:\n{result.stdout[-2000:]}\n{result.stderr[-4000:]}")
    recorded = json.loads(result.stdout.strip().splitlines()[-1])
    out.mkdir(parents=True, exist_ok=True)
    head = {"image": {"ref": image, "id": meta["Id"], "repo_digests": meta.get("RepoDigests", []),
                      "architecture": meta.get("Architecture")},
            "recorded_by": "native/tests/differential/record_reference.sh", "provenance": recorded["provenance"],
            "recorded_on": recorded_on()}
    files = {f"{scenario}.json": {"scenario": scenario, **head, "observations": recorded["observations"][scenario]}
             for scenario in scenarios}
    files["rclpy_api.json"] = {**head, "api": recorded["rclpy_api"]}
    for name, fixture in files.items():
        (out / name).write_text(json.dumps(fixture, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--inside", action="store_true", help="(inside the image) run the scenarios")
    parser.add_argument("--out", type=Path, help="write here instead of the checked-in fixtures (no clean-tree check)")
    parser.add_argument("scenarios", nargs="*")
    args = parser.parse_args()
    scenarios = args.scenarios or scenario_ids()
    if args.inside:
        _inside(scenarios)
        return
    record(reference_image(), scenarios, args.out or REFERENCE_FIXTURES, require_clean=args.out is None)


if __name__ == "__main__":
    main()
