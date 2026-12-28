# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``/api/system``: what the System page asks the station (spec C, C4-08a; Appendix 4 B4).

The page was written against the Pi agent, so every route answers its keys and types
(``fixtures/system_api_contract.json``, recorded from the agent; ``tests/system_contract_intentional.py`` names each
difference with its reason). The front has judged the request before it comes here; what is left is the zone. The window of
this PC may do everything; a page of another device (C7-03) may do what a lesson needs and nothing that sets the PC up
(owner R12, ``LOCAL``).

No answer waits on the front's loop, and none for longer than it says: the children answer through ``Supervisor.ask``,
whose every phase has a deadline, and files are read beside the loop, where ``settings.PATIENCE_S`` bounds each. A click
beside another operation waits ``BUSY_WAIT_S`` for it, as on the Pi, and is then told so.
"""

from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import threading
import time

from aiohttp import web

from edubotics_runtime.logger import Logger
import edubotics_sources
from edubotics_station import (arm_watch, camera_pictures, kit_state, legacy_product, netcheck, robot_env, settings, supervisor,
                               texts_de)
from edubotics_station.school_proxy import SCHOOL_PROXY

PUBLIC, SESSION, LOCAL = "public", "session", "local"
BUSY_WAIT_S = 3.0                # the Pi agent's _LIFECYCLE_LOCK_WAIT_S
BUSY_POLL_S = 0.1
START_ANSWER_S = 240.0           # a look, a preparation and a start that needs all of READY_S; then the page is told it goes on
STOP_ANSWER_S = supervisor.STATION_STOP_BUDGET_S
# Three tries, each at most 5 s for a leader that moves, two PREPAREs of 9 s and a way of 9 s; ordinarily five seconds in all.
LEADER_ANSWER_S = 120.0
# Neither is what ends a wait: a capture process that gives no sign of life for supervisor.CAPTURE_ANSWER_S is ended, and with
# it its previews. An open that takes its two minutes, tried three times, is an honest one.
CAPTURE_ANSWER_S = FIRST_PICTURE_S = 900.0
BODY_S = 10.0
BODY_BYTES = 256 * 1024
NET_CACHE_S = 20.0               # the Pi agent's _NETCHECK_CACHE_S
PING_S, TAIL_S = 15.0, 0.3       # the Protokoll's stream: how often it is looked at, and a sign of life
RESET_WORD = "ZURÜCKSETZEN"
RESET_SAID_S = 3600                      # then it is another class
KEPT_IN_RUN = ("station.lock", "host.lock")           # of the app that is running; host.lock is held open by it (C4-12)
KEY_BYTES = 4096
NOTICES_READ = "legacy_notice_ack"       # in the account's settings.json: which of texts_de.LEGACY_PRODUCT_DE somebody has read
ROBOT_PROFILES = edubotics_sources.load(edubotics_sources.ROBOT_PROFILES)
PROFILE = ROBOT_PROFILES.resolve(robot_env.ROBOT_TYPE)
_LOGGER = Logger("edubotics_station")


def _json(status: int, content: dict) -> web.Response:
    return web.json_response(content, status=status, headers={"Cache-Control": "no-store"})


def _refused(status: int, message: str, **more) -> web.Response:
    return _json(status, {"ok": False, "message": message, **more})


class SystemApi:
    """The routes, over the station's supervisor, the kit of this PC and this account's folder. ``close()`` asks the host to end
    the app."""

    def __init__(self, supervised: supervisor.Supervisor, kit: kit_state.KitState, policy, protokoll, version: str, close) -> None:
        self._supervisor, self._kit, self._policy = supervised, kit, policy
        self._protokoll, self._version = protokoll, version
        self._cameras: dict = {}                 # path: camera (kit_state), of the last scan: the only ones ever opened
        self._resetting = False
        self._reset_running = None               # its task, which nobody else keeps
        self._last_reset = None                  # (its answer, when): the page that asked may be gone by then
        self._no_tower = None                    # (the camera the probe refused for the tower's profile, its words)
        self._notices_read = None                # what this account has read of the earlier product; None: the file was not asked yet
        self._close_app, self._closing = close, None             # the task of the window's X
        self._leaves = False                     # the host was asked to end the app: nothing starts any more
        self._net = None                         # the check that runs, or the last one's answer
        self._net_at = float("-inf")
        self._routes = {
            ("GET", "/health"): (PUBLIC, self._health),
            ("GET", "/status"): (SESSION, self._status),
            ("GET", "/protokoll"): (SESSION, self._protokoll_stream),
            ("GET", "/netzwerk-check"): (PUBLIC, self._netzwerk_check),
            ("GET", "/robot-key"): (SESSION, self._robot_key),
            ("GET", "/roboter-studio/status"): (SESSION, self._studio_status),
            ("GET", "/cameras/scan"): (SESSION, self._cameras_scan),
            ("GET", "/cameras/preview"): (SESSION, self._cameras_preview),
            ("GET", "/update/check"): (PUBLIC, self._update_check),
            ("POST", "/scan-arms"): (SESSION, self._look_for_the_arms),
            ("POST", "/environment/start"): (SESSION, self._start),
            ("POST", "/environment/stop"): (SESSION, self._stop),
            ("POST", "/cameras/preview/stop"): (SESSION, self._cameras_preview_stop),
            ("POST", "/cameras/roles"): (SESSION, self._cameras_roles),
            ("POST", "/roboter-studio/leader-disable"): (SESSION, lambda body: self._leader("disable")),
            ("POST", "/roboter-studio/leader-enable"): (SESSION, lambda body: self._leader("enable")),
            ("POST", "/leader/check"): (SESSION, lambda body: self._leader("check")),
            ("POST", "/scene-camera-profile"): (LOCAL, self._scene_camera_profile),
            ("POST", "/wrist-camera"): (LOCAL, self._wrist_camera),
            ("POST", "/robot-type"): (LOCAL, self._robot_type),
            ("POST", "/update"): (LOCAL, self._update),
            ("POST", "/factory-reset"): (LOCAL, self._factory_reset),
            ("POST", "/legacy-product/ack"): (LOCAL, self._legacy_product_ack),
            ("POST", "/host/close"): (LOCAL, self._host_close),
        }

    async def answer(self, request: web.BaseRequest, path: str, zone: str) -> web.StreamResponse:
        """``path`` is the route's, without ``/api/system``; ``zone`` the accepting socket's, never the request's."""
        rule, handler = self._routes.get((request.method, path), (None, None))
        if request.method == "GET" and path.startswith("/update/status/"):
            return _refused(404, texts_de.NO_SUCH_JOB_DE)
        if handler is None:
            return _refused(404, texts_de.NOT_FOUND_DE)
        if rule == LOCAL and zone != LOCAL:
            return _refused(403, texts_de.MAINTENANCE_AT_PC_DE, code="local_only")
        try:
            if request.method == "GET":
                return await handler(request, zone)
            return await handler(await _body(request))
        except Exception as error:   # noqa: BLE001 - the last answer is German as well
            return _refused(*_failed(f"{request.method} {path}", error))

    # ── what is so ─────────────────────────────────────────────────────────

    async def _health(self, request, zone) -> web.Response:
        return _json(200, {"ok": True, "agent_ready": True})

    async def _status(self, request, zone: str) -> web.Response:
        kit, holder, left_s, robot, lan_ip, earlier = await _beside(
            lambda: (self._kit.last_read(), self._kit.holder(), self._kit.arm_left_s(), self._kit.robot(), _lan_ip(),
                     self._earlier_product()))
        # One moment: from here on nothing waits, and what the supervisor sets last is read first (``Supervisor._step``).
        phase, ended, stuck, looked = self._supervisor.phase, self._last_end(), self._supervisor.stuck, self._supervisor.verdict
        alone = self._supervisor.arm_is_alone if left_s is None else arm_watch.ALONE if left_s else ""
        verdict = looked or supervisor.Verdict("not_asked")
        ready, why_not = self._hardware(holder, looked)

        def state(child: str) -> str:
            return "running" if self._supervisor.runs(child) else "exited"
        capture_ok, capture_code, capture_says = self._capture()
        arm = {"follower": {"state": verdict.follower_state, "code": verdict.follower_code, "message": why_not},
               "leader": {"state": verdict.leader_state, "code": verdict.leader_code,
                          "message": "" if verdict.leader_code == "leader_absent" else verdict.leader_message},
               "torqued": verdict.torqued if robot is not None and robot == self._supervisor.robot else None,
               "partial_samples": verdict.partial_samples,
               # for whoever stands beside it, on every tab, while it is true
               "warning": texts_de.STUCK_DE if stuck else texts_de.ARM_DE.get(alone, "")}
        scene = next((camera["path"] for camera in kit.camera_roles if camera["role"] == "scene"), None)
        return _json(200, {
            "lan_ip": lan_ip, "hostname": socket.gethostname(), "agent_ready": True,
            "agent_version": self._version, "system_files_stale": False, "system_files_version": None, "manager_up": True,
            "robot_tier_up": phase == supervisor.UP, "gateway_bound": True,
            "container_status": {"physical_ai_manager": "running", "open_manipulator": state(supervisor.ARM_LINK),
                                 "physical_ai_server": state(supervisor.ROBOT_TIER), "code_runner": state(supervisor.SANDBOX)},
            "arms_identified": {"leader": verdict.leader_port, "follower": verdict.follower_port,
                                "both": verdict.leader_port is not None and verdict.follower_port is not None},
            "robot_type": robot_env.ROBOT_TYPE,
            "robot_profiles": [{"id": robot_env.ROBOT_TYPE, "display_de": PROFILE.display_name_de,
                                "scan_requires_leader": False, "camera_roles": _roles_of(kit)}],
            "hardware_ready": ready, "cameras": kit_state.shown(kit.camera_roles), "follower_only": verdict.follower_only, "images": None,
            "scene_camera_profile": kit.scene_camera_profile, "scene_camera_hint": self._no_tower[1] if self._no_tower and self._no_tower[0] == scene else None,
            # what the Pi does not say
            "host_kind": "windows", "zone": zone, "phone_supported": False, "wrist_camera": kit.wrist_camera, "arm": arm,
            "environment": phase, "proxy_notes": SCHOOL_PROXY.lines,
            "last_end": ended, "last_reset": self._reset_said(), "legacy_product": earlier,
            "lan_mode": {"enabled": self._policy.lan_mode, "url": None, "paired_clients": 0},
            "update_mode": self._policy.update_mode,
            "firmware": {"version": verdict.firmware_version, "protocol": verdict.firmware_protocol,
                         "update_available": False, "embedded": False},
            "kit": {"scope": "machine" if self._policy.for_machine else "user", "holder": holder,
                    "arm_check": self._kit.calibration_said(robot),
                    "untrusted_folders": self._kit.untrusted_folders},
            "capture": {"ok": capture_ok, "code": capture_code, "message": capture_says},
            "sandbox": {"ok": self._supervisor.sandbox.get("event") == "ready",
                        "message": self._supervisor.sandbox.get("message", "")}})

    def _last_end(self):
        """How the last start, or what it brought up, came to an end nobody asked for; ``None`` from the next start on."""
        if (ended := self._supervisor.last_end) is None:
            return None
        answer, at = ended
        # That something is stuck is ``arm.warning``'s, for as long as it is; what is left of it then is that nothing runs.
        message = {supervisor.STUCK: texts_de.START_FAILED_DE, supervisor.BROKE: texts_de.BROKE_DE}.get(answer.outcome)
        return _aged(({"code": answer.outcome.replace(" ", "_"), "message": message or _not_started(answer)[1]}, at))

    def _reset_said(self):
        """How the last reset ended: a success for ``RESET_SAID_S``, data that is still there until it is gone."""
        said = _aged(self._last_reset)
        return None if said is None or said["ok"] and said["age_s"] > RESET_SAID_S else said

    def _earlier_product(self) -> dict:
        """What the page tells of the product before this one, until somebody of this account has read it. Each of the notices is
        read by itself: whoever knew that it is still installed has to hear all the same that it is gone and data is left."""
        state, notice = legacy_product.now()
        if notice and self._notices_read is None:
            with contextlib.suppress(settings.Unreadable):       # the next question asks again
                self._notices_read = _notices_in(settings.read(self._policy.user_root / "settings.json"))
        return {"state": state, "acknowledged": notice in (self._notices_read or []),
                "message": texts_de.LEGACY_PRODUCT_DE.get(notice, "")}

    def _hardware(self, holder, verdict) -> tuple:
        """Whether a start can go on now, and the German reason why not: a follower that is found, set up and speaks this
        app's protocol, on a PC whose robot no other account has at this moment. Never a leader (owner R6)."""
        if holder is not None and not self._kit.holds:
            return False, texts_de.KIT_IN_USE_NOW_DE.format(name=holder)
        if verdict is None:
            return False, self._kit.refused or texts_de.ARMS_NOT_ASKED_DE
        return verdict.follower_code == "ok", "" if verdict.follower_code == "ok" else verdict.follower_message

    def _capture(self) -> tuple:
        """In the capture process's own words: the station holds no copy of them (Appendix 2 T3)."""
        said = self._supervisor.capture_state
        if not self._supervisor.runs(supervisor.CAPTURE):
            return False, "down", texts_de.CAPTURE_DOWN_DE
        if not self._supervisor.takes_pictures:
            return False, "no_ingest", texts_de.TIER_TAKES_NO_PICTURES_DE
        return said.get("ok", True) is True, str(said.get("code", "")), str(said.get("message", ""))

    async def _protokoll_stream(self, request: web.BaseRequest, zone) -> web.StreamResponse:
        """The German lines, the ones there were first, then each as it comes, as Server-Sent Events."""
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
        await response.prepare(request)
        last, quiet = 0, 0.0
        with contextlib.suppress(ConnectionError):
            while True:
                lines = self._protokoll.since(last)
                if lines:
                    last, quiet = lines[-1][0], 0.0
                    await response.write("".join(f"data: {line}\n\n" for _, line in lines).encode("utf-8"))
                elif quiet >= PING_S:
                    quiet = 0.0
                    await response.write(b": ping\n\n")
                await asyncio.sleep(TAIL_S)
                quiet += TAIL_S
        return response

    async def _netzwerk_check(self, request, zone) -> web.Response:
        """One check at a time, whoever asks, and its answer again for ``NET_CACHE_S``."""
        if self._net is None or (self._net.done() and time.monotonic() - self._net_at > NET_CACHE_S):
            async def check() -> dict:
                try:
                    return await _beside(netcheck.run)
                finally:
                    self._net_at = time.monotonic()
            self._net = asyncio.create_task(check())
        return _json(200, await asyncio.shield(self._net))

    async def _robot_key(self, request, zone) -> web.Response:
        return _json(200, {"ok": True, "key": await _beside(self._key_of_the_tier)})

    def _key_of_the_tier(self):
        """The public key a page of another device encrypts the student's token with, as the tier wrote it. The file of one
        that is gone is nobody's."""
        if not self._supervisor.runs(supervisor.ROBOT_TIER):
            return None
        try:
            with open(self._policy.user_root / "run" / "robot-key" / robot_env.KEY_FILE, "rb") as file:
                key = json.loads(file.read(KEY_BYTES))
            wanted = {name: key[name] for name in ("enc", "kid", "pub")}
            point = base64.urlsafe_b64decode(wanted["pub"] + "=" * (-len(wanted["pub"]) % 4))
            return wanted if hashlib.sha256(point).hexdigest()[:16] == wanted["kid"] else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    async def _studio_status(self, request, zone) -> web.Response:
        """``has_leader``: one is plugged in. Whether it is all right is another question: a broken one can be switched off."""
        phase, verdict = self._supervisor.phase, self._supervisor.verdict          # in this order, as in ``_status``
        verdict = verdict or supervisor.Verdict("not_asked")
        return _json(200, {"follower_only": verdict.follower_only, "ready": phase == supervisor.UP, "busy": verdict.leader_busy,
                           "has_leader": verdict.leader_state == "ok", "message": verdict.leader_says})

    async def _update_check(self, request, zone) -> web.Response:
        return _json(200, {"update_available": False, "current_version": self._version, "latest_version": ""})

    # ── the robot's environment ────────────────────────────────────────────

    async def _ask(self, what: str, within_s: float, for_the_reset: bool = False) -> supervisor.Answer:
        """The supervisor's answer; a busy one is asked again for ``BUSY_WAIT_S``. ``TimeoutError`` past ``within_s``: what
        was asked for goes on. While a reset runs, it alone asks."""
        if self._leaves:
            return supervisor.Answer(supervisor.CLOSING)
        end = time.monotonic() + BUSY_WAIT_S
        while True:
            busy = supervisor.Answer(supervisor.BUSY)
            answer = busy if self._resetting and not for_the_reset else await asyncio.wait_for(
                asyncio.wrap_future(self._supervisor.ask(what)), within_s)
            if answer.outcome != supervisor.BUSY or time.monotonic() >= end:
                return answer
            await asyncio.sleep(BUSY_POLL_S)

    async def _start(self, body: dict) -> web.Response:
        if body.get("cloud_only"):
            return _json(200, {"ok": True, "cloud_only": True, "message": texts_de.CLOUD_ONLY_DE})
        try:
            answer = await self._ask("start", START_ANSWER_S)
        except TimeoutError:
            return _refused(500, texts_de.START_SLOW_DE)
        if answer.outcome == supervisor.STARTED:
            sees, _, why_not = self._capture()               # it runs, and nobody shall think that a camera does that does not
            return _json(200, {"ok": True, "message": texts_de.STARTED_DE if sees else f"{texts_de.STARTED_DE} {why_not}"})
        if answer.outcome == supervisor.ALREADY_UP:
            return _json(200, {"ok": True, "already_running": True, "message": texts_de.ALREADY_UP_DE})
        return _refused(*_not_started(answer))

    async def _stop(self, body: dict) -> web.Response:
        return _json(*await self._stopped())

    async def _stopped(self) -> tuple:
        """How „Stoppen“ ended, ``(status, answer)``: the window's X ends the environment by it too."""
        status, message = {
            supervisor.STOPPED: (200, texts_de.STOPPED_DE), supervisor.NOTHING_RAN: (200, texts_de.NOTHING_RAN_DE),
            supervisor.STUCK: (500, texts_de.STUCK_DE), supervisor.BUSY: (503, texts_de.BUSY_DE),
            supervisor.CLOSING: (503, texts_de.CLOSING_DE)}[(await self._ask("stop", STOP_ANSWER_S)).outcome]
        return status, {"ok": status == 200, "message": message}

    async def _host_close(self, body: dict) -> web.Response:
        """The window's X, once the student has answered what it asks: the environment ends as „Stoppen“ ends it, and only then
        the host is asked to end the app. What did not end is said, and ``force`` is the student's word to close all the same: the
        end of the station then ends what is left (``STATION_PARENT_GONE_BUDGET_S``)."""
        if self._closing is None or self._closing.done():
            self._closing = asyncio.create_task(self._closed(body.get("force") is True))
        return _json(*await asyncio.shield(self._closing))       # a page that goes meanwhile takes nothing back

    async def _closed(self, force: bool) -> tuple:
        if not force and not self._leaves and (answer := await self._stopped())[0] != 200:
            return answer
        self._leaves = True
        self._close_app()
        return 200, {"ok": True, "message": texts_de.CLOSING_DE}

    async def _look_for_the_arms(self, body: dict) -> web.Response:
        """„Arme verbinden“; ``force`` looks again although the last look is a moment old."""
        answer = await self._ask("look anew" if body.get("force") else "look", START_ANSWER_S)
        if answer.outcome != supervisor.LOOKED:
            return _refused(*{supervisor.TIER_UP: (409, texts_de.SCAN_WHILE_RUNNING_DE),
                              supervisor.BUSY: (503, texts_de.BUSY_DE), supervisor.CLOSING: (503, texts_de.CLOSING_DE),
                              supervisor.LOOK_HUNG: (500, texts_de.LOOK_FAILED_DE)}[answer.outcome])
        verdict = self._supervisor.verdict
        if verdict is None:                      # another account has the robot
            return _refused(409, self._supervisor.why_not, leader=None, follower=None, notice="")
        found = {"leader": verdict.leader_port, "follower": verdict.follower_port}
        if verdict.follower_code == "no_board":
            return _refused(404, verdict.follower_message, notice="")
        if verdict.follower_code != "ok":
            return _refused(409, verdict.follower_message, notice="", **found)
        return _json(200, {"ok": True, "notice": "", **found, "message": {
            "ok": texts_de.ARMS_FOUND_DE, "leader_absent": texts_de.FOLLOWER_FOUND_DE}.get(
                verdict.leader_code, texts_de.LEADER_NOT_READY_DE.format(why=verdict.leader_message))})

    async def _leader(self, ask: str) -> web.Response:
        """„Leader verbinden“, „Leader abschalten“ and „Leader prüfen“: the tier's answer, once the arm does what it says. A page that
        is gone meanwhile finds how it is in the two statuses."""
        with contextlib.suppress(TimeoutError):
            answer = await asyncio.wait_for(asyncio.wrap_future(self._supervisor.ask_the_leader(ask)), LEADER_ANSWER_S)
            verdict = self._supervisor.verdict or supervisor.Verdict("not_asked")
            if answer is None:
                return _refused(409, texts_de.START_FIRST_DE, follower_only=verdict.follower_only)
            return _json(200 if answer["ok"] else 409, {"ok": answer["ok"], "message": answer["message"],
                                                         "follower_only": verdict.follower_only})
        return _refused(503, texts_de.BUSY_DE)

    # ── the cameras ────────────────────────────────────────────────────────

    async def _cameras_scan(self, request, zone) -> web.Response:
        answer = await self._ask_capture("scan", "scan_result")
        if not isinstance(answer, dict):
            return self._no_answer(answer)
        if answer.get("message"):                # Windows did not say, which is not „none"
            return _refused(503, answer["message"])
        cameras = _cameras_in(answer)
        self._cameras = {camera["path"]: camera for camera in cameras}
        return _json(200, {"ok": True, "cameras": [{"path": camera["path"], "name": camera["name"], "arrived": str(camera["arrived"])}
                                                 for camera in cameras]})

    async def _ask_capture(self, event: str, answered_by: str, **fields):
        """``None`` also from a process that can open no camera on this PC: ``_no_answer`` says its reason."""
        with contextlib.suppress(TimeoutError):
            answer = await asyncio.wait_for(asyncio.wrap_future(
                self._supervisor.ask_capture(event, answered_by, **fields)), CAPTURE_ANSWER_S)
            return answer if self._supervisor.capture_state.get("opens", True) else None
        return None

    def _no_answer(self, answer) -> web.Response:
        return _refused(503, texts_de.BUSY_DE if answer == supervisor.BUSY else self._capture()[2] or texts_de.CAPTURE_DOWN_DE)

    async def _cameras_preview(self, request: web.BaseRequest, zone) -> web.StreamResponse:
        """The camera's pictures as they come, until the page ends the connection or there are no more. The page shows its
        „no picture“ for an answer that is none, so nothing is said before the first one is there."""
        device = request.query.get("device", "")
        if not device:
            return _refused(400, texts_de.NO_CAMERA_NAMED_DE)
        if device not in self._cameras:
            return _refused(400, texts_de.UNKNOWN_CAMERA_DE)
        if self._is_a_lesson():
            return _refused(409, texts_de.STOP_FIRST_DE)              # the robot's environment has the cameras
        if not self._supervisor.runs(supervisor.CAPTURE):
            return _refused(503, texts_de.CAPTURE_DOWN_DE)
        view = self._supervisor.pictures.open(device, self._cameras[device]["arrived"])
        try:
            try:
                jpeg = await asyncio.wait_for(view.next(), FIRST_PICTURE_S)
            except TimeoutError:
                jpeg = None
            if jpeg is None:
                return _refused(503, self._capture()[2] or texts_de.NO_PICTURE_DE)
            response = web.StreamResponse(headers={"Content-Type": camera_pictures.CONTENT_TYPE, "Cache-Control": "no-store"})
            await response.prepare(request)
            await response.write(camera_pictures.BEGIN)
            with contextlib.suppress(ConnectionError):
                while jpeg is not None:
                    await response.write(camera_pictures.part(jpeg))
                    jpeg = await view.next()
            return response
        finally:
            self._supervisor.pictures.close(view)

    async def _cameras_preview_stop(self, body: dict) -> web.Response:
        self._supervisor.pictures.stop()
        return _json(200, {"ok": True})

    def _is_a_lesson(self) -> bool:
        return self._supervisor.phase not in (supervisor.DOWN, supervisor.LOOKING)

    async def _cameras_roles(self, body: dict) -> web.Response:
        """What the student chooses is a camera they saw: the plugging-in their page listed, by its link and its time, and never
        whatever is under that link by now. An entry without a time is of no list: the kit's own, which stays as it is, its role too. The
        newest choice is the one that counts, and none is taken while a lesson records with the one before."""
        given, kit = body.get("cameras"), await _beside(self._kit.read)
        if not isinstance(given, list) or not all(isinstance(entry, dict) for entry in given):
            return _refused(400, texts_de.CAMERA_ROLES_INVALID_DE)
        if self._is_a_lesson():
            return _refused(409, texts_de.STOP_FIRST_DE)
        kept = {camera["path"]: camera for camera in kit.camera_roles if camera["sure"] != "nobody"}
        picked = []                              # (role, link, the time its list gave or None)
        for entry in given:
            path, arrived, role = entry.get("path"), entry.get("arrived"), entry.get("role")
            if not isinstance(path, str) or not isinstance(arrived, str) and (
                    arrived is not None or path not in kept or kept[path]["role"] != role):
                return _refused(400, texts_de.UNKNOWN_CAMERA_DE)
            if role not in _roles_of(kit):
                return _refused(400, texts_de.CAMERA_ROLE_REFUSED_DE.format(
                    roles=" oder ".join(f"„{texts_de.CAMERA_ROLES_DE[name]}“" for name in _roles_of(kit))))
            picked.append((role, path, arrived))
        if len({path for _, path, _ in picked}) < len(picked) or len({role for role, _, _ in picked}) < len(picked):
            return _refused(400, texts_de.CAMERA_ROLES_TWICE_DE)
        now: dict = {}
        if any(arrived is not None for _, _, arrived in picked):
            answer = await self._ask_capture("scan", "scan_result")
            if not isinstance(answer, dict) or answer.get("message"):
                return self._no_answer(answer) if not isinstance(answer, dict) else _refused(503, answer["message"])
            now = {(camera["path"], str(camera["arrived"])): camera for camera in _cameras_in(answer)}
            if any(arrived is not None and (path, arrived) not in now for _, path, arrived in picked):
                return _refused(409, texts_de.CAMERAS_CHANGED_DE)              # another one may be there by now
        roles = [kept[path] if arrived is None else {**now[path, arrived], "role": role} for role, path, arrived in picked]
        # The wrist's camera while it is switched off: the page cannot name it, and whoever forgets it takes it for the scene's
        # one day (``robot_env.cameras_of``).
        unseen = [camera for camera in kit.camera_roles if camera["role"] not in _roles_of(kit)
                  and camera["path"] not in {path for _, path, _ in picked}]
        refusal = await self._judge_the_tower(kit, kit.scene_camera_profile, [*roles, *unseen], kit.camera_roles)
        if refusal is not None:
            return refusal
        if self._is_a_lesson():                  # it began while the cameras were asked
            return _refused(409, texts_de.STOP_FIRST_DE)
        if await _beside(lambda: self._kit.change(since=kit, camera_roles=[*roles, *unseen])) is None:
            return _refused(503, texts_de.BUSY_DE)
        self._supervisor.tell_the_cameras([camera for camera, (_, _, arrived) in zip(roles, picked) if arrived is not None])
        message = texts_de.CAMERAS_SET_DE.format(count=len(roles))
        if any(camera["sure"] == "twin" for camera in roles):
            message = f"{message} {texts_de.CAMERAS_ALIKE_DE}"
            _LOGGER.warning("[WARNUNG] " + texts_de.CAMERAS_ALIKE_DE)
        return _json(200, {"ok": True, "cameras": [{"path": camera["path"], "role": camera["role"]} for camera in roles],
                           "message": message})

    async def _judge_the_tower(self, kit: kit_state.Kit, profile: str, roles: list, before: list):
        """The tower's profile stands for one camera, so that camera is tried: when the profile is chosen, and when another
        camera takes the scene's place. The probe's own words are the answer, and a refused one is no tower. It takes seconds:
        whatever is written after it rests on ``kit``, and is written only while that is still the kit."""
        scene, was = (next(((camera["path"], camera["arrived"]) for camera in cameras
                            if camera["role"] == "scene" and camera["sure"] != "nobody"), None) for cameras in (roles, before))
        if profile != kit_state.TOWER or scene is None or scene == was:
            return None
        if self._is_a_lesson():                  # its bridge has the camera the probe would open
            return _refused(409, texts_de.STOP_FIRST_DE)
        answer = await self._ask_capture("probe", "probe_result", device=scene[0], arrived=scene[1])
        if not isinstance(answer, dict):
            return self._no_answer(answer)
        if line := answer.get("log_de"):
            _LOGGER.info(line if line.startswith("[") else f"[INFO] {line}")
        if not answer.get("reason_de"):
            return None
        if answer.get("stopped"):                # it was cut off, and judged nothing: everything stays as it is
            return _refused(409, answer["reason_de"], scene_camera_profile=self._kit.seen.scene_camera_profile)
        if await _beside(lambda: self._kit.change(since=kit, camera_roles=roles, scene_camera_profile=kit_state.LEGACY)) is None:
            return _refused(503, texts_de.BUSY_DE)
        self._no_tower = scene[0], answer["reason_de"]
        self._supervisor.tell_the_cameras()
        return _refused(409, answer["reason_de"], scene_camera_profile=kit_state.LEGACY)

    async def _scene_camera_profile(self, body: dict) -> web.Response:
        wanted = body.get("profile")
        if wanted not in (kit_state.TOWER, kit_state.LEGACY):
            return _refused(400, texts_de.CAMERA_PROFILE_INVALID_DE)
        kit = await _beside(self._kit.read) if wanted == kit_state.TOWER else None
        if kit is not None:
            if not any(camera["role"] == "scene" for camera in kit_state.shown(kit.camera_roles)):
                return _refused(400, texts_de.SCENE_CAMERA_FIRST_DE)
            refusal = await self._judge_the_tower(kit, wanted, kit.camera_roles, [])
            if refusal is not None:
                return refusal
        if await _beside(lambda: self._kit.change(since=kit, scene_camera_profile=wanted)) is None:
            return _refused(503, texts_de.BUSY_DE)
        self._no_tower = None
        self._supervisor.tell_the_cameras()
        return _json(200, {"ok": True, "scene_camera_profile": wanted,
                           "message": texts_de.TOWER_ON_DE if wanted == kit_state.TOWER else texts_de.TOWER_OFF_DE})

    async def _wrist_camera(self, body: dict) -> web.Response:
        enabled = body.get("enabled")
        if not isinstance(enabled, bool):
            return _refused(400, texts_de.WRIST_CAMERA_INVALID_DE)
        if self._is_a_lesson():
            return _refused(409, texts_de.STOP_FIRST_DE)
        await _beside(lambda: self._kit.change(wrist_camera=enabled))
        self._supervisor.tell_the_cameras()
        return _json(200, {"ok": True, "wrist_camera": enabled,
                           "message": texts_de.WRIST_CAMERA_ON_DE if enabled else texts_de.WRIST_CAMERA_OFF_DE})

    # ── maintenance ────────────────────────────────────────────────────────

    async def _robot_type(self, body: dict) -> web.Response:
        if body.get("robot_type") != robot_env.ROBOT_TYPE:
            return _refused(400, texts_de.ROBOT_TYPE_DE.format(name=PROFILE.display_name_de))
        return _json(200, {"ok": True, "robot_type": robot_env.ROBOT_TYPE, "display_de": PROFILE.display_name_de,
                           "scan_requires_leader": False, "hardware_ready": self._hardware(await _beside(self._kit.holder), self._supervisor.verdict)[0],
                           "message": texts_de.ROBOT_TYPE_SET_DE.format(name=PROFILE.display_name_de)})

    async def _update(self, body: dict) -> web.Response:
        return _refused(409, texts_de.UPDATE_MISSING_DE)

    async def _legacy_product_ack(self, body: dict) -> web.Response:
        """„Verstanden“: this notice of the earlier product is shown to this account no more, unless it resets its data."""
        await _beside(self._remember_the_notice)
        return _json(200, {"ok": True})

    def _remember_the_notice(self) -> None:
        file, notice = self._policy.user_root / "settings.json", legacy_product.now()[1]
        with settings.locked(file):
            content = settings.read(file)
            read = _notices_in(content, notice)
            settings.store(file, {**content, NOTICES_READ: read})
        self._notices_read = read

    async def _factory_reset(self, body: dict) -> web.Response:
        """This account's data and the kit's settings. The environment is stopped first and cannot start meanwhile."""
        if not (body.get("confirm") is True and body.get("confirm_again") is True):
            return _refused(400, texts_de.RESET_TWICE_DE)
        word = body.get("confirm_text")
        if not isinstance(word, str) or word.strip().casefold() != RESET_WORD.casefold():
            return _refused(400, texts_de.RESET_WORD_DE.format(word=RESET_WORD), code="confirm_text")
        if self._resetting:
            return _refused(503, texts_de.BUSY_DE)
        self._resetting = True                   # before anything is waited for: from here on nothing else starts
        self._reset_running = asyncio.create_task(self._reset())
        return _json(*await asyncio.shield(self._reset_running))     # a closed page cancels its answer, not the reset

    async def _reset(self) -> tuple:
        try:
            status, message, more = await self._emptied()
        except Exception as error:   # noqa: BLE001 - whoever asked may be gone, and the data is not
            (status, message), more = _failed("the reset", error), {}
        said = {"ok": status == 200, "message": message}
        self._last_reset = said, time.monotonic()
        return status, said | more

    async def _emptied(self) -> tuple:
        """It holds the robot itself: the environment lets go of it when it stops."""
        try:
            if (held := await _beside(lambda: self._kit.take("reset"))) is not None:
                return 409, held, {}
            answer = await self._ask("stop", STOP_ANSWER_S, for_the_reset=True)
            if answer.outcome not in (supervisor.STOPPED, supervisor.NOTHING_RAN):
                return (500, texts_de.STUCK_DE, {}) if answer.outcome == supervisor.STUCK else (503, texts_de.BUSY_DE, {})
            left, remains = await _beside(self._wipe)
            self._supervisor.tell_the_cameras()
        finally:
            self._resetting = False
            await _beside(lambda: self._kit.release("reset"))
        if left:
            _LOGGER.error(f"{len(left)} parts could not be deleted at the reset: {left[:5]}")
            return 500, texts_de.RESET_LEFT_DE, {}
        _LOGGER.info("[INFO] " + texts_de.RESET_DONE_DE)
        return 200, texts_de.RESET_DONE_DE + (" " + texts_de.RESET_REMAINS_DE if remains else ""), {
            "kit_arm_check_remains": remains}

    def _wipe(self) -> tuple:
        """``(what is still there, whether another account's arm check is)``. A link in a folder's place is taken away, and
        what it points at is not this app's to delete."""
        root, left = Path(self._policy.user_root), []

        def note(function, path, error) -> None:
            if not isinstance(error, FileNotFoundError):
                left.append(f"{Path(path).name} ({type(error).__name__})")
        run = root / "run"
        parts = [root / "datasets", root / "hf", root / robot_env.READ_CACHE]
        if _is_link(run):
            parts.append(run)
        elif run.is_dir():
            parts += [path for path in run.iterdir() if path.name not in KEPT_IN_RUN]
        for path in parts:
            if path.is_dir() and not _is_link(path):
                shutil.rmtree(_long(path), onexc=note)       # it removes a link inside as well, and never follows one
            else:
                try:
                    path.unlink()
                except OSError as error:
                    note(None, path, error)
        with settings.locked(root / "settings.json"):
            with contextlib.suppress(FileNotFoundError):
                (root / "settings.json").unlink()
            self._notices_read = None
        return left, self._kit.reset()


def _not_started(answer: supervisor.Answer) -> tuple:
    """Why no environment runs: the status and the sentence."""
    return {supervisor.NOT_READY: (400, answer.message or texts_de.ARMS_NOT_ASKED_DE),
            supervisor.NOT_PREPARED: (409, answer.message or texts_de.START_FAILED_DE),
            supervisor.LOST: (409, texts_de.NOT_BACK_DE.format(why=answer.message)),
            supervisor.CANCELLED: (409, texts_de.CANCELLED_DE), supervisor.BUSY: (503, texts_de.BUSY_DE),
            supervisor.CLOSING: (503, texts_de.CLOSING_DE), supervisor.STUCK: (500, texts_de.STUCK_DE),
            supervisor.LOOK_HUNG: (500, texts_de.LOOK_FAILED_DE),
            supervisor.NO_READY: (500, texts_de.TIER_NOT_READY_DE),
            supervisor.CRASHED: (500, texts_de.TIER_KEEPS_ENDING_DE)}[answer.outcome]


def _notices_in(content: dict, and_this: str = "") -> list:
    """The notices of the earlier product that the settings call read, whatever else stands there."""
    said = content.get(NOTICES_READ)
    return [notice for notice in texts_de.LEGACY_PRODUCT_DE if notice == and_this or isinstance(said, list) and notice in said]


def _aged(noted):
    """``(what was said, when)`` as a page reads it: its clock may be another one."""
    return None if noted is None else {**noted[0], "age_s": int(time.monotonic() - noted[1])}


def _failed(what: str, error: Exception) -> tuple:
    """The status and the German sentence for a request that raised."""
    if isinstance(error, kit_state.Untrusted):
        return 409, str(error)
    if isinstance(error, (settings.Unreadable, OSError)):
        _LOGGER.error(f"{what} failed on a file ({type(error).__name__})")
        return 500, texts_de.FILE_FAILED_DE
    _LOGGER.error(f"{what} failed ({type(error).__name__}: {error})")
    return 500, texts_de.UNFORESEEN_DE


def _beside(function) -> asyncio.Future:
    """What ``function`` returns, from a daemon thread. Not ``asyncio.to_thread``: a process waits for its threads before it
    ends, and a network check in a network that swallows everything would hold a logoff."""
    answer: concurrent.futures.Future = concurrent.futures.Future()
    answer.set_running_or_notify_cancel()                       # a request that is gone cancels nothing that runs

    def run() -> None:
        try:
            answer.set_result(function())
        except Exception as error:   # noqa: BLE001 - whoever asked is told
            answer.set_exception(error)
    threading.Thread(target=run, daemon=True, name="system-api").start()
    return asyncio.wrap_future(answer)


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _long(path: Path) -> str:
    """A dataset's files lie deeper than the 260 characters Windows' ordinary paths have."""
    return f"\\\\?\\{path}" if sys.platform == "win32" else os.fspath(path)


def _cameras_in(answer: dict) -> list:
    """The cameras of a scan that the page can show and the kit can keep."""
    return list(filter(None, (kit_state.camera_of(camera["path"], camera["name"], camera["arrived"], camera["sure"])
                              for camera in answer["cameras"])))


def _roles_of(kit: kit_state.Kit) -> list:
    """What a camera of this kit can be, by the rule the robot tier leaves a camera out by (F-25)."""
    return list(ROBOT_PROFILES.of_this_kit(PROFILE, robot_env.wrist_camera(kit)).camera_roles)


def _lan_ip() -> str:
    """This PC's address on the way out, ``""`` without a network. Nothing is sent."""
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))          # an address of documentation (RFC 5737)
        return probe.getsockname()[0]
    return ""


async def _body(request: web.BaseRequest) -> dict:
    """The JSON object of a POST, ``{}`` for anything else, as the Pi reads it."""
    if (request.content_length or 0) > BODY_BYTES:
        return {}
    try:
        content = json.loads(await asyncio.wait_for(request.read(), BODY_S))
    except (ValueError, TimeoutError, web.HTTPException, RecursionError):
        return {}
    return content if isinstance(content, dict) else {}
