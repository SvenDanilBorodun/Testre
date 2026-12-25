# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""„Nur Cloud-Training" is a choice for the NEXT start, never an answer to „what is running".

Ticked while a robot environment was up, it made „Stoppen" and the window's close button stop the web
container alone: the arm's container kept running with its torque on, behind „Alle Container gestoppt."
and without the V1's fall warning. The shipped methods of ``gui_app`` (which imports tkinter) run here
from their own source against a small model of the containers.
"""

import ast
import os
import pathlib
import secrets
import textwrap
import time
import threading
import types
import unittest
from unittest import mock

from gui.app import docker_manager, tower_stop_dialog
from gui.app.constants import ROBOT_PROFILES

_GUI_APP = pathlib.Path(__file__).resolve().parents[1] / "gui" / "app" / "gui_app.py"
_SOURCE = _GUI_APP.read_text(encoding="utf-8")
_APP = next(n for n in ast.parse(_SOURCE).body if isinstance(n, ast.ClassDef) and n.name == "EduBoticsApp")
ARM, WEB = "open_manipulator", "physical_ai_manager"
ROBOT = set(docker_manager.PROJECT_CONTAINERS)

SHIPPED = (
    "_start_environment", "_update_start_button", "_update_robot_type_combo_state", "_update_tower_camera_check",
    "_open_webview", "_stop_environment", "_stack_stays_up", "_stop_environment_after_tower_check", "_on_close", "_on_close_after_tower_check",
    "_ask_tower_fall_first", "_scan_arms", "_scan_arms_after_tower_check", "_scan_arms_after_stack_probe",
    "_confirm_arm_scan_closes_window", "_scan_blocked_reason", "_factory_reset",
)
WAYS_OUT = {"Stoppen": "_stop_environment_after_tower_check", "closing the window": "_on_close_after_tower_check",
            "Arme scannen": "_scan_arms_after_tower_check"}


class _Thread:
    def __init__(self, target=None, daemon=None):
        self.start = target


class _Docker:
    """The containers that are up, and what the program does to them."""

    def __init__(self):
        self.up, self.at_web_start, self.reads, self.stop_works, self.start_works = set(), None, 0, True, True
        self.answers = True                     # does `docker ps`?
        self.TOWER_FALL_NONE, self.TOWER_FALL_UNKNOWN = docker_manager.TOWER_FALL_NONE, "unknown"
        self.port_taken_de, self.StackStillUpError = docker_manager.port_taken_de, docker_manager.StackStillUpError

    def start_containers(self, gpu=False, log=None):
        self.up |= ROBOT if self.start_works else set()
        return self.start_works

    def start_cloud_only(self, log=None):       # `up --no-deps physical_ai_manager`: the others stay as they are
        self.at_web_start = set(self.up)
        self.up |= {WEB} if self.start_works else set()
        return self.start_works

    def stop_containers(self, gpu=False):       # `down`
        if self.stop_works:
            self.up.clear()
        return self.stop_works

    def ensure_environment_stopped(self, log=None):
        with mock.patch.object(docker_manager, "stop_containers", self.stop_containers), \
                mock.patch.object(docker_manager, "get_container_status",
                                  lambda: {n: "running" if n in self.up else "not found" for n in ROBOT}):
            return docker_manager.ensure_environment_stopped(log)

    def any_container_running(self, unanswered=False):
        return bool(self.up) if self.answers else unanswered

    def factory_reset(self, log=None):
        self.up.clear()
        return True, "gelöscht"

    def read_tower_fall(self):
        self.reads += 1
        return "back" if ARM in self.up else docker_manager.TOWER_FALL_NONE

    awake = True                                # the launch check started the keep-alive

    boots = True                                # does Docker come up in time?

    registered = True

    def start_keepalive(self):
        self.awake = self.registered
        return self.registered

    def wait_for_docker(self, callback=None):
        assert self.registered, "two minutes for a distro that is not there"
        return self.boots

    def stop_keepalive(self):
        self.awake = False


class _Window:
    """The program on a V1 under the camera tower, whose limp arm would fall towards the tower."""

    def __init__(self, ticked=False):
        self.ticked, self.profile, self.tower, self.hardware_fits = ticked, "v1_studio", True, True
        self.foreign = False                    # another program's page on port 80: the start fails
        self.docker, self.log, self.status, self.urls, self.asked, self.closed = _Docker(), [], [], [], [], False
        self.buttons, self.checkbox = {"start": "normal", "stop": "disabled", "reset": "normal",
                                        "scan": "normal"}, "normal"
        self.tower_box, self.scans, self.disk_works = "normal", 0, True
        self.behind_the_question = lambda: None

        def button(name):
            return types.SimpleNamespace(
                config=lambda state=None, **_k: state and self.buttons.__setitem__(name, state))
        nothing = lambda *a, **k: None          # noqa: E731
        self.owner = owner = types.SimpleNamespace(
            running=False, _stack_left_up=False, _stack_busy=False, _prerequisites_done=True, _tower_probe_running=False,
            _tower_check_running=False, _scanning=False, _scan_confirm_open=False,
            _rs_robot_type="v1_studio", _rs_scene_profile="tower_v1", _rs_cloud_only=False,
            cloud_only=types.SimpleNamespace(get=lambda: self.ticked),
            cloud_only_check=types.SimpleNamespace(state=self._checkbox_state),
            tower_camera_enabled=types.SimpleNamespace(get=lambda: self.tower),
            phone_camera_enabled=types.SimpleNamespace(get=lambda: False), gpu_available=False,
            hardware=types.SimpleNamespace(leader=None, follower=types.SimpleNamespace(
                serial_path="/dev/f", description="V1")),
            root=types.SimpleNamespace(after=lambda _d, fn=None, *a: fn(*a) if fn else None,
                                       destroy=lambda: setattr(self, "closed", True)),
            progress=types.SimpleNamespace(start=nothing, stop=nothing),
            status_var=types.SimpleNamespace(get=lambda: self.status[-1] if self.status else ""),
            btn_start=button("start"), btn_stop=button("stop"), btn_factory_reset=button("reset"),
            btn_open_browser=button("open"), btn_scan_leader=button("scan"), btn_scan_arm=button("scan"),
            robot_type_combo=button("type"), phone_cam_check=None, tower_camera_check=types.SimpleNamespace(
                winfo_manager=lambda: "pack", state=self._tower_box_state),
            leader_status_var=types.SimpleNamespace(set=nothing), follower_status_var=types.SimpleNamespace(set=nothing),
            _selected_robot_profile=lambda: self.profile, _hardware_ready=lambda *a: self.hardware_fits,
            _arms_conflict_with_family=lambda *a: True,
            _set_status=self.status.append, _log=self.log.append, _clear_arm_repair=nothing,
            _stop_camera_previews=nothing, _start_camera_bridge=nothing, _stop_camera_bridge=nothing,
            _stop_camera_health_poll=nothing, _stop_phone_server=nothing, _start_rs_control_server=nothing,
            _stop_rs_control_server=nothing, _check_webview_fallback=nothing)

        def opened(url, *a, **k):
            self.urls.append(url)
            return True
        self.ns = {
            "os": os, "secrets": secrets, "time": time, "__file__": str(_GUI_APP), "tk": types.SimpleNamespace(
                NORMAL="normal", DISABLED="disabled", TclError=RuntimeError),
            "threading": types.SimpleNamespace(Thread=_Thread), "ROBOT_PROFILES": ROBOT_PROFILES,
            "PROFILE_TOWER": "tower_v1", "PROFILE_LEGACY": "legacy", "ENV_FILE": "/fake/.env", "PORT_WEB_UI": 80,
            "IMAGE_TAG": "9.9.9", "IMAGE_OPEN_MANIPULATOR": "arm", "ARM_FAMILY_MISMATCH_DE": "Falscher Robotertyp",
            "docker_manager": self.docker, "tower_stop_dialog": tower_stop_dialog,
            "config_generator": types.SimpleNamespace(
                generate_env_file=self._written, generate_cloud_only_env=lambda *a, **k: ""),
            "wsl_bridge": types.SimpleNamespace(list_serial_devices=lambda: ["/dev/f"]),
            "device_manager": types.SimpleNamespace(scan_and_identify_arms=self._scanned),
            "webview_window": types.SimpleNamespace(
                destroy_all=nothing, has_live_window=lambda: False, open_student_window=opened),
            "health_checker": types.SimpleNamespace(
                wait_for_web_ui=lambda callback=None: not self.foreign, foreign_web_ui=lambda: self.foreign,
                full_health_check=lambda: {}),
            "messagebox": types.SimpleNamespace(showwarning=nothing, askyesno=self._yes, NO="no"),
            "_redact_secret_env_line": str,
        }
        lines = _SOURCE.splitlines()
        for node in _APP.body:
            if isinstance(node, ast.FunctionDef) and node.name in SHIPPED:
                code = textwrap.dedent("\n".join(lines[node.lineno - 1:node.end_lineno]))
                exec(compile(code, str(_GUI_APP), "exec"), self.ns)  # noqa: S102
                setattr(owner, node.name, types.MethodType(self.ns[node.name], owner))

    def _checkbox_state(self, flags):
        self.checkbox = "disabled" if flags == ["disabled"] else "normal"

    def _tower_box_state(self, flags):
        self.tower_box = "disabled" if flags == ["disabled"] else "normal"

    def _written(self, *_a, **_k):
        if not self.disk_works:
            raise OSError("disk full")
        return ""

    def _yes(self, *_a, **_k):
        self.behind_the_question()
        return True

    def _scanned(self, *_a, **_k):
        self.scans += 1
        return None, self.owner.hardware.follower

    def start(self, foreign=False):
        self.foreign = foreign
        self.owner._start_environment()
        return self

    def press(self, way, answer=True):
        def ask(_parent, title=None, text=None, **_k):
            self.asked.append(text if title else "the tower question")
            return answer
        with mock.patch.object(tower_stop_dialog, "ask", ask):
            getattr(self.owner, WAYS_OUT[way])()
        return self


class WhatRunsIsNotReadFromTheCheckbox(unittest.TestCase):
    def test_every_way_out_warns_and_stops_the_arm_whatever_is_ticked_since(self):
        for foreign in (False, True):           # a good start, and one that failed and left the containers up
            for way in WAYS_OUT:
                with self.subTest(way, failed_start=foreign):
                    window = _Window().start(foreign)
                    self.assertEqual(window.docker.up, ROBOT)
                    window.ticked = True
                    window.press(way, answer=False)
                    self.assertEqual((window.docker.up, window.asked), (ROBOT, ["the tower question"]))
                    window.press(way)
                    self.assertEqual((window.docker.up, len(window.asked)), (set(), 2))
                    self.assertIs(window.closed, way == "closing the window")

    def test_the_scans_own_question_still_says_that_the_arm_falls(self):
        """An arm without the tower question (every OMX): the scan's confirmation is the only warning."""
        for foreign in (False, True):
            with self.subTest(failed_start=foreign):
                window = _Window()
                window.profile = "omx_full"
                window.start(foreign).ticked = True
                window.press("Arme scannen", answer=False)
                self.assertEqual(window.asked, [tower_stop_dialog.SCAN_FALLS_DE])
                self.assertEqual(window.docker.up, ROBOT)

    def test_a_cloud_only_session_ends_whole_and_asks_nothing_about_an_arm(self):
        for foreign in (False, True):
            for ticked in (True, False):
                for way in WAYS_OUT:
                    with self.subTest(way, failed_start=foreign, still_ticked=ticked):
                        window = _Window(ticked=True).start(foreign)
                        self.assertEqual(window.docker.up, {WEB})
                        window.ticked = ticked
                        window.press(way)
                        self.assertEqual((window.docker.up, window.asked, window.docker.reads), (set(), [], 0))
                        self.assertIs(window.closed, way == "closing the window")

    def test_the_window_is_told_what_was_started(self):
        for started_cloud_only in (True, False):
            with self.subTest(started_cloud_only=started_cloud_only):
                window = _Window(ticked=started_cloud_only).start()
                window.ticked = not started_cloud_only
                window.owner._last_webview_click_ms = 0
                window.owner._open_webview()
                self.assertEqual(["cloud=1" in url for url in window.urls], [started_cloud_only] * 2)

    def test_a_refused_start_changes_nothing_about_what_runs(self):
        """Another robot type is picked over a V1 that a failed start left up; its arms are not there."""
        window = _Window().start(foreign=True)
        window.profile, window.hardware_fits = "omx_full", False
        window.start()
        window.press("Stoppen")
        self.assertEqual((window.asked, window.docker.up), (["the tower question"], set()))

    def test_only_a_choice_for_the_next_start_reads_the_checkbox(self):
        """A new reader is named here when it asks what the NEXT start shall be; what runs is
        ``_rs_cloud_only`` (or Docker's answer)."""
        readers = {n.name for n in _APP.body if isinstance(n, ast.FunctionDef)
                   and "self.cloud_only.get()" in ast.unparse(n)}
        self.assertEqual(readers, {
            "_start_environment",               # takes the snapshot
            "_update_start_button",             # may the next start go without arms?
            "_update_robot_type_combo_state", "_update_tower_camera_check",     # their choice plays no part in it
            "_on_mode_changed", "_finish_tower_probe",                          # grey the hardware sections
            "_on_robot_type_changed",           # which hint the status line gives
            "_try_rehydrate_arms",              # no arms wanted: do not look for the last ones
        })


class TheCheckboxIsFrozenWhileSomethingRuns(unittest.TestCase):
    def test_from_the_start_until_nothing_is_left_up(self):
        for ticked in (False, True):
            for foreign in (False, True):
                for way in ("Stoppen", "Arme scannen"):
                    with self.subTest(way, ticked=ticked, failed_start=foreign):
                        window = _Window(ticked).start(foreign)
                        self.assertEqual(window.checkbox, "disabled")
                        window.press(way)
                        self.assertEqual((window.docker.up, window.checkbox), (set(), "normal"))

    def test_a_start_that_left_nothing_up_frees_it(self):
        window = _Window()
        window.docker.start_works = False
        window.start()
        self.assertEqual((window.status[-1], window.checkbox), ("Start fehlgeschlagen", "normal"))

    def test_what_the_stop_has_to_know_stays_frozen_with_it(self):
        """Another arm, or a V1 without its tower, picked over containers that are up: a second start that
        fails would take that over, and „Stoppen" would drop the V1 without its question."""
        window = _Window().start(foreign=True)
        self.assertEqual((window.buttons["type"], window.tower_box), ("disabled", "disabled"))
        window.press("Stoppen")
        self.assertEqual((window.buttons["type"], window.tower_box), ("readonly", "normal"))

    def test_no_reset_while_a_session_runs(self):
        for ticked in (False, True):
            with self.subTest(ticked=ticked):
                window = _Window(ticked).start()
                self.assertEqual((window.status[-1], window.buttons["reset"]),
                                 ("Aktiv — Umgebung läuft", "disabled"))
                window.press("Stoppen")
                self.assertEqual(window.buttons["reset"], "normal")

    def test_no_reset_beside_containers_a_failed_start_left_up(self):
        """It stops them first, so the arm would fall without the question „Stoppen" asks."""
        window = _Window().start(foreign=True)
        self.assertEqual((window.buttons["start"], window.buttons["stop"], window.buttons["reset"]),
                         ("normal", "normal", "disabled"))
        window.press("Stoppen")
        self.assertEqual((window.buttons["stop"], window.buttons["reset"]), ("disabled", "normal"))


class ACloudOnlyStartRunsNoArm(unittest.TestCase):
    """A robot environment this program did not stop (its stop at launch failed) is still up."""

    def _window(self):
        window = _Window(ticked=True)
        window.docker.up = set(ROBOT)
        return window

    def test_what_is_still_up_is_stopped_first(self):
        for probe_fails in (False, True):       # it then answers that nothing runs
            with self.subTest(probe_fails=probe_fails):
                window = self._window()
                if probe_fails:
                    window.docker.answers = False
                window.start()
                self.assertEqual((window.docker.at_web_start, window.docker.up), (set(), {WEB}))
                self.assertEqual(window.status[-1], "Aktiv — Umgebung läuft")

    def test_when_that_fails_nothing_starts_and_the_arm_still_counts(self):
        window = self._window()
        window.docker.stop_works = False
        window.start()
        self.assertEqual((window.docker.at_web_start, window.status[-1]), (None, "Start fehlgeschlagen"))
        self.assertIn("konnte nicht gestoppt werden", "\n".join(window.log))
        self.assertEqual((window.buttons["stop"], window.checkbox), ("normal", "disabled"))
        window.docker.stop_works = True
        window.press("Stoppen")
        self.assertEqual((window.asked, window.docker.up), (["the tower question"], set()))


class WslStaysAwakeFromTheLaunchToTheClose(unittest.TestCase):
    def test_docker_stays_reachable_until_the_window_closes(self):
        """Without the keep-alive WSL puts an idle distro to sleep, and Docker, every container
        and the attached arms go with it. Only the launch check started it and „Stoppen“ ended
        it, so every start after a „Stoppen“ ran without it."""
        for cloud_only in (False, True):
            with self.subTest(cloud_only=cloud_only):
                window = _Window(ticked=cloud_only).start()
                window.docker.stop_works = False
                window.press("Stoppen")
                self.assertIs(window.docker.awake, True)
                window.docker.stop_works = True
                window.press("Stoppen")
                self.assertEqual((window.docker.up, window.docker.awake), (set(), True))
                window.start()
                self.assertTrue(window.docker.up)
                self.assertIs(window.docker.awake, True)
                window.press("closing the window")
                self.assertIs(window.docker.awake, False)

    def test_a_start_asks_for_the_keep_alive_before_it_touches_docker(self):
        """The launch check's own attempt can fail (Windows refuses it a thread), and the
        process can end later."""
        for cloud_only in (False, True):
            with self.subTest(cloud_only=cloud_only):
                window, seen = _Window(ticked=cloud_only), []
                window.docker.awake = False
                for name in ("start_containers", "start_cloud_only", "stop_containers"):
                    def noted(*a, _was=getattr(window.docker, name), **k):
                        seen.append(window.docker.awake)
                        return _was(*a, **k)
                    setattr(window.docker, name, noted)
                window.start()
                self.assertTrue(seen)
                self.assertEqual(set(seen), {True})

    def test_a_start_touches_no_container_while_docker_still_boots(self):
        for cloud_only in (False, True):
            with self.subTest(cloud_only=cloud_only):
                window = _Window(ticked=cloud_only)
                window.docker.boots = False
                window.docker.start_containers = window.docker.start_cloud_only = \
                    window.docker.stop_containers = lambda *a, **k: self.fail("Docker is not there yet")
                window.start()
                self.assertEqual(window.status[-1], "Start fehlgeschlagen")
                self.assertIn("[FEHLER] EduBotics-Umgebung konnte nicht gestartet werden.", window.log)
                self.assertEqual((window.buttons["start"], window.owner.running, window.owner._stack_busy),
                                 ("normal", False, False))

    def test_a_start_that_never_reached_docker_forgets_nothing_about_the_arm_left_up(self):
        """The launch could not stop a V1 under the tower, and the next start is chosen differently."""
        def raises(**_kwargs):
            raise RuntimeError("wsl")
        for reason, broken in (("Docker does not come up", {"boots": False}), ("no distro", {"registered": False}),
                               ("the wait raises", {"wait_for_docker": raises}), ("the stop raises", {"stop_containers": raises}),
                               ("another robot type", {"boots": False, "ticked": False, "profile": "omx_full"}),
                               ("the tower box unticked", {"boots": False, "ticked": False, "tower": False}),
                               ("an `up` that replaced nothing", {"start_works": False, "ticked": False, "tower": False})):
            with self.subTest(reason):
                window = _Window(ticked=True)
                window.docker.up, window.owner._stack_left_up = set(ROBOT), True
                stop = window.docker.stop_containers
                for name, value in broken.items():
                    setattr(window if hasattr(window, name) else window.docker, name, value)
                window.start()
                self.assertEqual((window.owner._rs_cloud_only, window.buttons["stop"]), (False, "normal"))
                if not ("raises" in reason or "`up`" in reason):
                    self.assertEqual(window.status[-1], "Start fehlgeschlagen")
                    self.assertIn("Bitte zuerst „Stoppen“ klicken.", window.log[-1])
                window.docker.stop_containers = stop
                window.press("Stoppen")
                self.assertEqual((len(window.asked), window.docker.up), (1, set()))

    def test_an_up_that_failed_counts_as_the_new_arm_unless_the_old_one_stands_under_the_tower(self):
        """It can have run out of time after it started the V1 under the tower."""
        for before in ({"_rs_cloud_only": True}, {"_rs_scene_profile": "legacy"}):
            with self.subTest(before):
                window = _Window()
                window.docker.up, window.owner._stack_left_up = {WEB}, True
                for name, value in before.items():
                    setattr(window.owner, name, value)

                def runs_out_of_time(gpu=False, log=None):
                    window.docker.up = set(ROBOT)
                    return False
                window.docker.start_containers = runs_out_of_time
                window.start()
                window.press("Stoppen")
                self.assertEqual((len(window.asked), window.docker.up), (1, set()))

    def test_closing_while_the_child_starts_ends_it(self):
        starting, go_on, ended = threading.Event(), threading.Event(), []

        def popen(_cmd, **_kwargs):
            starting.set()
            go_on.wait(10)
            return types.SimpleNamespace(poll=lambda: None, terminate=lambda: ended.append(True), wait=lambda timeout: 0)
        with mock.patch.object(docker_manager, "_keepalive_proc", None), \
                mock.patch.object(docker_manager, "distro_registration", lambda: "registered"), \
                mock.patch.object(docker_manager.subprocess, "Popen", popen):
            start = threading.Thread(target=docker_manager.start_keepalive)
            start.start()
            self.assertTrue(starting.wait(10))
            close = threading.Thread(target=docker_manager.stop_keepalive)
            close.start()
            close.join(0.2)
            go_on.set()
            start.join(10)
            close.join(10)
        self.assertEqual(ended, [True])

    def _started(self, registration, callers=1):
        """The children `start_keepalive` starts when `callers` ask at the same moment."""
        started, all_asked = [], threading.Barrier(callers)

        def registered():
            all_asked.wait(10)
            return registration

        def popen(cmd, **_kwargs):
            started.append(cmd)
            return types.SimpleNamespace(poll=lambda: None)
        with mock.patch.object(docker_manager, "_keepalive_proc", None), \
                mock.patch.object(docker_manager, "distro_registration", registered), \
                mock.patch.object(docker_manager.subprocess, "Popen", popen):
            askers = [threading.Thread(target=docker_manager.start_keepalive) for _ in range(callers)]
            for asker in askers:
                asker.start()
            for asker in askers:
                asker.join(10)
        return len(started)

    def test_two_callers_at_once_start_one_child(self):
        self.assertEqual({self._started("registered", callers=8) for _ in range(20)}, {1})

    def test_only_a_distro_proven_absent_gets_no_child(self):
        """The child needs no thread and no answer; a refused thread reads as „unresponsive"."""
        self.assertEqual({r: self._started(r) for r in ("registered", "unresponsive", "absent")},
                         {"registered": 1, "unresponsive": 1, "absent": 0})


class AStopThatFailsIsNeverReportedAsDone(unittest.TestCase):
    """`compose down` failed or ran out of its time: the arm may still hold its torque."""

    def _failed(self, way, cloud_only=False):
        window = _Window(ticked=cloud_only).start()
        window.docker.stop_works, warned = False, []
        window.ns["messagebox"].showwarning = lambda title, text: warned.append(text)
        window.press(way)
        return window, warned

    def test_the_button_says_so_and_can_be_pressed_again(self):
        for cloud_only in (False, True):
            with self.subTest(cloud_only=cloud_only):
                window, _ = self._failed("Stoppen", cloud_only)
                self.assertNotIn("Alle Container gestoppt.", window.log)
                self.assertEqual(window.status[-1], "Stoppen fehlgeschlagen — siehe Protokoll")
                self.assertIn(tower_stop_dialog.STOP_FAILED_DE, window.log[-1])
                self.assertEqual(tower_stop_dialog.ARM_STILL_ON_DE in window.log[-1], not cloud_only)
                self.assertEqual((window.buttons["stop"], window.buttons["reset"], window.checkbox),
                                 ("normal", "disabled", "disabled"))
                window.docker.stop_works = True
                window.press("Stoppen")
                self.assertEqual((window.docker.up, window.log[-1]), (set(), "Alle Container gestoppt."))
                self.assertEqual((window.buttons["stop"], window.buttons["reset"], window.checkbox),
                                 ("disabled", "normal", "normal"))

    def test_a_stop_that_raises_leaves_the_button_live_too(self):
        window = _Window().start()
        works = window.docker.stop_containers

        def broken(gpu=False):
            raise RuntimeError("wsl")
        window.docker.stop_containers = broken
        window.press("Stoppen")
        self.assertEqual((window.buttons["stop"], window.owner.running), ("normal", False))
        window.docker.stop_containers = works
        window.press("Stoppen")
        self.assertEqual((window.docker.up, window.buttons["stop"]), (set(), "disabled"))

    def test_the_window_says_so_and_closes_all_the_same(self):
        for cloud_only in (False, True):
            with self.subTest(cloud_only=cloud_only):
                window, warned = self._failed("closing the window", cloud_only)
                self.assertIs(window.closed, True)
                self.assertEqual(len(warned), 1)
                self.assertIn(tower_stop_dialog.STOP_FAILED_DE, warned[0])
                self.assertEqual(tower_stop_dialog.ARM_STILL_ON_DE in warned[0], not cloud_only)

    def test_a_scan_that_cannot_stop_it_says_so_and_scans_nothing(self):
        for foreign in (False, True):
            with self.subTest(failed_start=foreign):
                window = _Window().start(foreign)
                window.docker.stop_works = False
                window.press("Arme scannen")
                self.assertEqual((window.scans, window.docker.up), (0, ROBOT))
                self.assertNotIn("Laufende Umgebung wurde für den Scan gestoppt.", window.log)
                self.assertIn(tower_stop_dialog.ARM_STILL_ON_DE, window.log[-1])
                self.assertEqual(window.status[-1], "Scannen abgebrochen — siehe Protokoll")
                self.assertEqual((window.buttons["stop"], window.buttons["reset"], window.checkbox,
                                  window.buttons["scan"]), ("normal", "disabled", "disabled", "normal"))
                window.docker.stop_works = True
                window.press("Arme scannen")
                self.assertEqual((window.scans, window.docker.up, window.buttons["stop"]), (1, set(), "disabled"))

    def test_a_stop_that_finished_behind_its_time_thaws_at_the_next_scan(self):
        """`down` ran out of its time and compose finished after it: nothing is up, and Docker says so."""
        window = _Window().start()

        def late(gpu=False):
            window.docker.up.clear()
            return False
        works, window.docker.stop_containers = window.docker.stop_containers, late
        window.press("Arme scannen")
        self.assertEqual((window.buttons["stop"], window.buttons["reset"], window.scans), ("normal", "disabled", 0))
        window.docker.stop_containers = works
        window.press("Arme scannen")
        self.assertEqual((window.buttons["stop"], window.buttons["reset"], window.buttons["type"], window.tower_box,
                          window.checkbox, window.scans), ("disabled", "normal", "readonly", "normal", "normal", 1))
        asked = len(window.asked)
        window.press("Arme scannen")
        self.assertEqual(len(window.asked), asked)

    def test_a_cloud_only_session_that_cannot_be_stopped_never_speaks_of_an_arm(self):
        window = _Window(ticked=True).start()
        window.docker.stop_works = False
        window.press("Stoppen")
        window.start()                      # refused: it could not stop what is up
        self.assertEqual(window.status[-1], "Start fehlgeschlagen")
        window.press("Stoppen")
        self.assertIn(tower_stop_dialog.STOP_FAILED_DE, window.log[-1])
        self.assertNotIn(tower_stop_dialog.ARM_STILL_ON_DE, "\n".join(window.log))

    def test_only_docker_says_that_a_container_is_not_there(self):
        for stderr, status in (("Error: No such object: open_manipulator", "not found"),
                               ("error: no such object: open_manipulator", "not found"),       # 29.10.1
                               ("Cannot connect to the Docker daemon at unix:///x.", "error"), ("", "error")):
            answer = types.SimpleNamespace(returncode=1, stdout="", stderr=stderr)
            with self.subTest(stderr), mock.patch.object(docker_manager.subprocess, "run", lambda *a, **k: answer):
                self.assertEqual(set(docker_manager.get_container_status().values()), {status})
        log = []
        with mock.patch.object(docker_manager.subprocess, "run", lambda *a, **k: answer):
            self.assertRaises(docker_manager.StackStillUpError, docker_manager.ensure_environment_stopped, log.append)
        self.assertIn("vorsorglich gestoppt", log[0])

    def test_the_teardown_of_launch_and_scan_cannot_fail_unnoticed(self):
        status = dict.fromkeys(docker_manager.PROJECT_CONTAINERS, "not found")
        with mock.patch.object(docker_manager, "get_container_status", lambda: status), \
                mock.patch.object(docker_manager.subprocess, "run") as run:
            self.assertIs(docker_manager.ensure_environment_stopped(), False)
            run.assert_not_called()
            status[ARM] = "error"               # no answer about it: `down` settles it
            run.return_value = types.SimpleNamespace(returncode=0)
            self.assertIs(docker_manager.ensure_environment_stopped(), True)
            status[ARM] = "running"
            run.return_value = types.SimpleNamespace(returncode=0)
            self.assertIs(docker_manager.ensure_environment_stopped(), True)
            run.return_value = types.SimpleNamespace(returncode=1)
            self.assertRaises(docker_manager.StackStillUpError, docker_manager.ensure_environment_stopped)
            for error in (docker_manager.subprocess.TimeoutExpired("docker", 120), OSError(1455, "paging file")):
                run.side_effect = error
                self.assertRaises(docker_manager.StackStillUpError, docker_manager.ensure_environment_stopped)

    def test_a_window_whose_stop_raises_closes_and_says_so(self):
        window, warned = _Window().start(), []
        window.ns["messagebox"].showwarning = lambda title, text: warned.append(text)

        def broken(gpu=False):
            raise RuntimeError("wsl")
        window.docker.stop_containers = broken
        window.press("closing the window")
        self.assertIs(window.closed, True)
        self.assertEqual(warned, [tower_stop_dialog.stop_failed_de(False)])

    def test_a_stop_that_works_warns_about_nothing(self):
        window, warned = _Window().start(), []
        window.ns["messagebox"].showwarning = lambda title, text: warned.append(text)
        window.press("closing the window")
        self.assertEqual((window.closed, warned, window.docker.up), (True, [], set()))


class WhatIsKnownToBeUpNeedsNoProbe(unittest.TestCase):
    """`docker ps` that gets no answer says that nothing runs; a failed start has already said otherwise."""

    def _window(self, tower=True):
        window = _Window()
        window.profile = "v1_studio" if tower else "omx_full"
        window.start(foreign=True)
        window.docker.answers = False
        return window

    def test_every_way_out_still_asks_and_stops_it(self):
        for way in WAYS_OUT:
            with self.subTest(way):
                window = self._window()
                window.press(way, answer=False)
                self.assertEqual((window.asked, window.docker.up), (["the tower question"], ROBOT))
                window.press(way)
                self.assertEqual(window.docker.up, set())

    def test_the_scans_own_question_too(self):
        window = self._window(tower=False)
        window.press("Arme scannen", answer=False)
        self.assertEqual((window.asked, window.docker.up), ([tower_stop_dialog.SCAN_FALLS_DE], ROBOT))

    def test_a_second_start_that_fails_keeps_the_stop_live(self):
        for fails in ("docker", "disk"):        # `up` was issued, or the start never got that far
            with self.subTest(fails):
                window = self._window()
                window.docker.start_works, window.disk_works = fails != "docker", fails != "disk"
                window.start()
                self.assertEqual((window.owner.running, window.buttons["stop"], window.buttons["reset"]),
                                 (False, "normal", "disabled"))
                window.press("Stoppen")
                self.assertEqual((window.docker.up, window.buttons["stop"]), (set(), "disabled"))

    def test_a_start_that_ran_out_of_time_counts_as_up_until_docker_says_otherwise(self):
        for answers in (False, True):
            with self.subTest(answers=answers):
                window = _Window()
                window.docker.answers = answers

                def late(gpu=False, log=None):  # `up` started the arm, then its time ran out
                    window.docker.up |= ROBOT
                    return False
                window.docker.start_containers = late
                window.start()
                self.assertEqual((window.buttons["stop"], window.checkbox), ("normal", "disabled"))

    def test_only_an_answer_says_that_nothing_runs(self):
        run = types.SimpleNamespace(returncode=0, stdout="")
        silent = types.SimpleNamespace(returncode=1, stdout="")
        for unanswered in (False, True):
            with mock.patch.object(docker_manager.subprocess, "run", lambda *a, **k: run):
                self.assertIs(docker_manager.any_container_running(unanswered=unanswered), False)
            with mock.patch.object(docker_manager.subprocess, "run", lambda *a, **k: silent):
                self.assertIs(docker_manager.any_container_running(unanswered=unanswered), unanswered)
            for error in (docker_manager.subprocess.TimeoutExpired("docker", 10), OSError(),
                          RuntimeError("can't start new thread")):
                with mock.patch.object(docker_manager.subprocess, "run", side_effect=error):
                    self.assertIs(docker_manager.any_container_running(unanswered=unanswered), unanswered)

    def test_a_stop_needs_no_thread_and_a_status_without_one_is_no_answer(self):
        """On Windows `subprocess.run` starts one thread per pipe, and Windows may refuse it."""
        ran = []

        def run(cmd, capture_output=False, stdout=None, stderr=None, **_kwargs):
            if capture_output or docker_manager.subprocess.PIPE in (stdout, stderr):
                raise RuntimeError("can't start new thread")
            ran.append(cmd)
            return types.SimpleNamespace(returncode=0)
        with mock.patch.object(docker_manager.subprocess, "run", run):
            self.assertIs(docker_manager.stop_containers(), True)
            self.assertEqual(set(docker_manager.get_container_status().values()), {"error"})
        self.assertEqual([cmd[-1] for cmd in ran], ["down"])

    def test_the_launch_reaches_its_clean_up_when_an_answer_could_not_be_read(self):
        """Everything asked before the clean-up: an arm an earlier session left up would stay powered."""
        clock = iter(range(0, 100, 8))
        with mock.patch.object(docker_manager.subprocess, "run", side_effect=RuntimeError("can't start new thread")), \
                mock.patch.object(docker_manager, "time",
                                  types.SimpleNamespace(time=lambda: next(clock), sleep=lambda _s: None)), \
                mock.patch.object(docker_manager.wsl_bridge, "_lxss_distro_names", lambda: (True, ["EduBotics"])):
            self.assertEqual(docker_manager.distro_registration(), "unresponsive")      # so the launch asks again
            self.assertIs(docker_manager.is_docker_running(), False)
            self.assertEqual(docker_manager.probe_distro_start(), (False, ""))
            self.assertIs(docker_manager.wait_for_docker(timeout=40), False)


class OneAtATimeWorksOnTheContainers(unittest.TestCase):
    """Start, „Stoppen", „Arme scannen" and „Daten zurücksetzen" each end by saying what is up. A scan
    pressed while a start still loaded its images freed every field, and the arm came up behind them."""

    BUTTON = {"start": "start", "Stoppen": "stop", "Arme scannen": "scan", "Daten zurücksetzen": "reset"}
    AT_WORK = {"start": ("start_containers",), "Stoppen": ("stop_containers",), "Daten zurücksetzen": ("factory_reset",),
               "Arme scannen": ("ensure_environment_stopped", "identify")}

    def _press(self, window, action):
        """What the student can do: only a live button answers."""
        if window.buttons[self.BUTTON[action]] != "normal":
            return
        if action in WAYS_OUT:
            window.press(action)
        else:
            {"start": window.owner._start_environment, "Daten zurücksetzen": window.owner._factory_reset}[action]()

    def _seen(self, window):
        owner = window.owner
        return (window.docker.up, owner.running, owner._stack_left_up, owner._stack_busy, window.scans, window.checkbox,
                window.tower_box, {k: v for k, v in window.buttons.items() if k != "open"})

    def _run(self, work, moment, meanwhile, session, profile="v1_studio"):
        window = _Window()
        window.profile = window.owner._rs_robot_type = profile
        if session:
            window.start()
        place, name = ((window.ns["device_manager"], "scan_and_identify_arms") if moment == "identify" else
                       (window.docker, moment))
        real, met = getattr(place, name), []

        def at_work(*a, **k):
            setattr(place, name, real)
            for action in meanwhile:
                before = self._seen(window)
                self._press(window, action)
                met.append((action, before == self._seen(window)))
            return real(*a, **k)
        setattr(place, name, at_work)
        self._press(window, work)
        return window, met

    def test_no_other_gets_in_between(self):
        for work, moments in self.AT_WORK.items():
            for moment in moments:
                for session in ((True,) if work == "Stoppen" else (True, False) if work == "Arme scannen" else (False,)):
                    for profile in ("v1_studio", "omx_full"):       # with the tower question, and without
                        with self.subTest(work, moment=moment, over_a_session=session, profile=profile):
                            alone, _ = self._run(work, moment, (), session, profile)
                            window, met = self._run(work, moment, tuple(self.BUTTON), session, profile)
                            self.assertEqual(met, [(action, True) for action in self.BUTTON])
                            self.assertEqual(self._seen(window), self._seen(alone))
                            up = work == "start"
                            self.assertEqual((window.docker.up, window.owner.running, window.buttons["stop"]),
                                             (ROBOT, True, "normal") if up else (set(), False, "disabled"))

    def test_without_a_thread_the_work_is_done_all_the_same(self):
        """Windows can refuse a new thread: a lock nobody clears would have killed „Stoppen" over an arm."""
        def refused(target=None, daemon=None):
            def start():
                raise RuntimeError("can't start new thread")
            return types.SimpleNamespace(start=start)
        for work, handler, up in (("start", "_start_environment", ROBOT), ("Stoppen", "_stop_environment", set()),
                                  ("Arme scannen", "_scan_arms", set()), ("reset", "_factory_reset", set())):
            with self.subTest(work):
                window = _Window()
                if work in WAYS_OUT:
                    window.start()
                with mock.patch.object(tower_stop_dialog, "ask", lambda *a, **k: True), \
                        mock.patch.dict(self._threads(window), Thread=refused):
                    getattr(window.owner, handler)()
                self.assertEqual((window.docker.up, window.owner._stack_busy, window.buttons["stop"]),
                                 (up, False, "normal" if up else "disabled"))

    def test_without_a_thread_the_questions_before_it_are_asked_all_the_same(self):
        """The tower question and the scan's question to Docker have threads of their own."""
        def refused_once(target=None, daemon=None):
            def start():
                self._threads(window)["Thread"] = _Thread
                raise RuntimeError("can't start new thread")
            return types.SimpleNamespace(start=start)
        for way in WAYS_OUT:
            for profile in ("v1_studio", "omx_full"):
                with self.subTest(way, profile=profile):
                    window = _Window()
                    window.profile = window.owner._rs_robot_type = profile
                    window.start()
                    window.owner.running, window.owner._stack_left_up = way != "Arme scannen", False
                    self._threads(window)["Thread"] = refused_once
                    window.press(way)
                    self.assertEqual((window.docker.up, window.owner._tower_check_running,
                                      window.owner._scan_confirm_open), (set(), False, False))

    def _threads(self, window):
        return vars(window.ns["threading"])

    def test_a_scan_whose_question_outlasted_the_lock_does_not_begin(self):
        window = _Window().start()

        def answered(*_a, **_k):
            window.owner._stack_busy = True     # a repeated system check cleans up
            return True
        with mock.patch.object(tower_stop_dialog, "ask", answered):
            window.owner._scan_arms()
        self.assertEqual((window.docker.up, window.scans, window.buttons["scan"]), (ROBOT, 0, "normal"))

    def test_a_click_before_its_button_was_grey_does_nothing(self):
        """Tk greys a button after the clicks that wait already; the closing window asks what falls meanwhile."""
        for busy in ("_stack_busy", "_tower_check_running"):
            for handler in ("_start_environment", "_stop_environment"):
                if (busy, handler) == ("_tower_check_running", "_stop_environment"):
                    continue                    # what runs once the question is answered
                with self.subTest(busy=busy, handler=handler):
                    window = _Window()
                    setattr(window.owner, busy, True)
                    before = self._seen(window)
                    getattr(window.owner, handler)()
                    self.assertEqual((self._seen(window), window.log), (before, []))

    def test_the_refused_scan_says_why(self):
        for work in ("start", "Stoppen", "Daten zurücksetzen"):
            with self.subTest(work):
                window, _ = self._run(work, self.AT_WORK[work][0], ("Arme scannen",), work == "Stoppen")
                self.assertTrue(any("ist erst danach möglich" in line for line in window.log))

    def test_a_scan_that_broke_off_gives_stoppen_back(self):
        window = _Window().start()

        def broken(log=None):
            raise RuntimeError("wsl")
        window.docker.ensure_environment_stopped = broken
        window.press("Arme scannen")
        self.assertEqual((window.docker.up, window.owner._stack_busy, window.buttons["stop"], window.buttons["reset"]),
                         (ROBOT, False, "normal", "disabled"))

    def test_a_scan_that_began_behind_the_reset_question_keeps_the_data(self):
        window = _Window()
        window.behind_the_question = lambda: setattr(window.owner, "_stack_busy", True)
        window.docker.factory_reset = lambda log=None: self.fail("deleted during a scan")
        window.owner._factory_reset()
        self.assertIn("nichts gelöscht", window.log[-1])


if __name__ == "__main__":
    unittest.main()
