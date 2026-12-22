# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""„Umgebung starten" with an occupied port says what to do, in German.

`docker compose up` then fails with an English daemon error, and the GUI
printed that text as it came. The start functions run here for real; only the
subprocess behind them is a double, answering with the engine's own words.
"""

import subprocess
import unittest
from unittest import mock

from gui.app import docker_manager

# The daemon's words. The first two are what the shipped engine 27.5.1 builds
# (moby v27.5.1: port_mapping_linux.go and portallocator.go), the last two were
# captured from `docker compose up` with engine 29.10.1.
ENDPOINT = ("Error response from daemon: driver failed programming external connectivity on endpoint "
            "physical_ai_manager (6d003982f9c70e29d05f06422963cdf189d044cf52f836af91d0b48a73402f2a): ")
PROGRESS = " Container open_manipulator Started \n Container physical_ai_manager Starting \n"
PORT_80_TAKEN = (
    PROGRESS + ENDPOINT + "failed to bind port 127.0.0.1:80/tcp: Error starting userland proxy: "
    "listen tcp4 127.0.0.1:80: bind: address already in use",
    PROGRESS + ENDPOINT + "Bind for 127.0.0.1:80 failed: port is already allocated",
    PROGRESS + "Error response from daemon: failed to set up container networking: driver failed programming "
    "external connectivity on endpoint physical_ai_manager (6d003982f9c7): Bind for 127.0.0.1:80 failed: "
    "port is already allocated",
    PROGRESS + "Error response from daemon: ports are not available: exposing port TCP 127.0.0.1:80 -> "
    "127.0.0.1:0: listen tcp4 127.0.0.1:80: bind: address already in use",
)


class AnOccupiedPort(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(docker_manager, "_compose_pull", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _start(self, start, stderr):
        lines = []
        failed = subprocess.CompletedProcess([], 1, stdout="", stderr=stderr)
        with mock.patch.object(docker_manager.subprocess, "run", return_value=failed):
            self.assertFalse(start(log=lines.append))
        return "\n".join(lines)

    def test_port_80_names_the_cause_and_the_way_out_in_german(self):
        for start in (docker_manager.start_containers, docker_manager.start_cloud_only):
            for stderr in PORT_80_TAKEN:
                with self.subTest(start=start.__name__, stderr=stderr[-60:]):
                    shown = self._start(start, stderr)
                    self.assertIn("[FEHLER] Port 80 ist schon belegt", shown)
                    self.assertIn("Beende dieses Programm", shown)
                    self.assertIn("„Umgebung starten“", shown)
                    for english in ("daemon", "address already in use", "already allocated", "failed"):
                        self.assertNotIn(english, shown)

    def test_the_camera_port_is_named_by_its_own_number(self):
        shown = self._start(docker_manager.start_containers,
                            PORT_80_TAKEN[0].replace("127.0.0.1:80", "127.0.0.1:5557"))
        self.assertIn("Port 5557 ist schon belegt", shown)

    def test_any_other_failure_keeps_dockers_own_text(self):
        stderr = "Error response from daemon: No such image: ghcr.io/example/physical-ai-manager:2.41.13"
        for start in (docker_manager.start_containers, docker_manager.start_cloud_only):
            with self.subTest(start=start.__name__):
                self.assertEqual(self._start(start, stderr), "Docker Compose Fehler: " + stderr)


if __name__ == "__main__":
    unittest.main()
