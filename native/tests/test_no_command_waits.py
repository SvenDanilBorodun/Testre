# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The group of ``/task/command`` as the booted node has it (spec C, C5-05).

``SRV/test/test_no_command_waits_for_a_file.py`` proves that no callback of the node's default group can wait for a
dataset's file. It reads the callbacks off the code; two that are registered in other files were missing there. Here
today's node boots on the compatibility runtime, and every callback its real group holds must be on that list.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

SERVER = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
BOOT_S = 180.0

BOOT = """
import functools, json, os, sys
root, engine, server = sys.argv[1:]
os.environ.update(EDUBOTICS_ROBOT_TYPE="edubotics_v1", EDUBOTICS_CALIB_DIR=root + "/calib",
                  EDUBOTICS_DATA_ROOT=root + "/datasets", HF_HOME=root + "/hf", HF_HUB_OFFLINE="1")
sys.path.insert(0, engine)
from edubotics_robot import bootstrap
bootstrap.install()
sys.path[:0] = [server, server + "/test"]
sys.argv = ["node", *bootstrap.ros_arguments(bootstrap.parameter_files())]
from physical_ai_server.daten import link_tokens
link_tokens.use_process_secret(b"x" * 32)
from physical_ai_server import physical_ai_server
import rclpy
class Worker:                                   # no process of its own: it would outlive this one
    def start(self):
        return True
physical_ai_server.HfApiWorker = Worker
rclpy.init(args=sys.argv)
node = physical_ai_server.PhysicalAIServer()
node._init_hf_api_worker()                      # its status timer comes with the worker, some time after the boot
def name_of(callback):
    while isinstance(callback, functools.partial):
        callback = callback.func
    return getattr(callback, "__name__", None)
held = {name_of(getattr(entity, "callback", None)) for kind in ("timers", "services", "subscriptions", "guards")
        for entity in getattr(node, kind) if entity.callback_group is node.default_callback_group}
import test_no_command_waits_for_a_file as fence
print("@@" + json.dumps([sorted(held - {None}), sorted(fence._default_group())]), flush=True)
os._exit(0)
"""


@pytest.mark.stack
def test_every_callback_of_the_real_group_is_walked(tmp_path):
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", BOOT, tmp_path.as_posix(), str(REPO / "native" / "engine"),
                           str(SERVER)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=BOOT_S, stdin=subprocess.DEVNULL)
    said = [line[2:] for line in done.stdout.splitlines() if line.startswith("@@")]
    assert said, done.stdout[-1500:] + done.stderr[-3000:]
    held, walked = json.loads(said[-1])
    assert len(held) >= 15 and {"user_interaction_callback", "cloud_inference_stop_callback", "get_image_topic_list_callback"} <= set(held)
    assert not {"_hf_status_timer_callback", "control_hf_server_callback"} & set(held), "they wait for a process to end"
    assert set(held) <= set(walked), "a callback of /task/command's group that nobody checks for a wait"
