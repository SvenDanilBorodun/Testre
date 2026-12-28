# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The cloud says which robot a model was trained for (spec C, C5-07).

The start keeps the dataset's robot type and joint names in the training's row, and the reserve answers them from there: with no
request of any kind, so a dataset that is private or gone since changes nothing, and with no wait that could run out. Only a row
from before that is looked up at its pinned revision, anonymously, beside the GPU start and within the scene camera's wait.
"""

from __future__ import annotations

import asyncio
import json
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from app.tests.test_inference_routes import STUDENT, _body_request
from app.tests.test_inference_scene_profile import DATASET, REV, URL, _answer, _code, _Hub, _RouteCase, _row
from app.tests.test_managed_start import SHA, StartBase, info, request
from app.routes import inference as route
from app.services import inference_sessions as svc
from app.services import model_robot

V1 = {"dataset_robot_type": "v1_studio",
      "dataset_joint_names": ["joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint"]}
OMX = {"dataset_robot_type": "omx_f",
       "dataset_joint_names": ["joint1", "joint2", "joint3", "joint4", "joint5", "gripper_joint_1"]}
NOBODY_KNOWS = {"dataset_robot_type": None, "dataset_joint_names": None}
INFO_URL = f"https://huggingface.co/datasets/{DATASET}/resolve/{REV}/meta/info.json"
RECORDED = Path(__file__).resolve().parents[4] / "native" / "tests" / "fixtures" / "v1_dataset_061" / "meta" / "info.json"


def info_of(robot) -> dict:
    names = robot["dataset_joint_names"]
    joints = {"dtype": "float32", "shape": [len(names)], "names": names}
    return dict(info(dict(info()["features"], **{"observation.state": joints, "action": joints})),
                robot_type=robot["dataset_robot_type"])


class WhatADatasetSays(unittest.TestCase):
    def test_what_the_native_recorder_wrote(self) -> None:
        self.assertEqual(model_robot.of_info(json.loads(RECORDED.read_text(encoding="utf-8"))), V1)

    def test_only_what_can_be_read_is_known(self) -> None:
        self.assertEqual(model_robot.of_info(info_of(OMX)), OMX)
        good = info_of(V1)
        for bad in (None, "", 7, ["v1_studio"], "x" * 65, "v1\ud83d"):
            self.assertEqual(model_robot.of_info(dict(good, robot_type=bad)), {"dataset_joint_names": V1["dataset_joint_names"]})
        for bad in (None, [], "joint1", {"0": "joint1"}, ["joint1", 2], ["joint1", ""], ["x" * 65], ["j"] * 21, ["joint\ud83d"]):
            self.assertEqual(model_robot.of_info(dict(good, features={"action": {"names": bad}})), {"dataset_robot_type": "v1_studio"})
        for bad in (None, [], "info", {}, {"features": None}, {"features": {"action": None}}):
            self.assertEqual(model_robot.of_info(bad), {})
        for bad in (None, "{}", 7, {"steps": 1}):
            self.assertEqual(model_robot.of_params(bad), {})


class TheStartKeepsIt(StartBase):
    async def test_the_row_knows_the_robot_and_nothing_else_changes(self) -> None:
        self.preflight_result = info_of(V1)
        first = await self.start()
        params = self.db.row(first.training_id)["training_params"]
        self.assertEqual({k: params[k] for k in V1}, V1)
        self.assertEqual(params["dataset_revision"], SHA)
        self.preflight_result = dict(info(), robot_type=None)
        self.db.row(first.training_id)["status"] = "failed"      # else the next start is the same one
        without = self.db.row((await self.start()).training_id)["training_params"]
        self.assertNotIn("dataset_robot_type", without)
        self.assertEqual({k: v for k, v in params.items() if k not in V1}, {k: v for k, v in without.items() if k not in V1})

    async def test_a_second_click_is_the_first_start(self) -> None:
        """The compare runs before the dataset check, on a request that knows no robot: were the two kept in it, each
        double click would reserve the hours twice."""
        self.preflight_result = info_of(V1)
        first, second = await self.start(), await self.start()
        self.assertEqual((second.training_id, second.replay), (first.training_id, True))
        self.assertEqual(len(self.db.calls("start_training_safe")), 1)
        other = await self.start(request(steps=50001))
        self.assertNotEqual(other.training_id, first.training_id)


class TheReserveAnswersIt(_RouteCase):
    def reserve(self, robot_type="omx_f", **more):
        """As the page of that robot asks."""
        return super().reserve(raw=json.dumps({"training_id": 7, "robot_type": robot_type}).encode(), **more)

    def robot_in(self, body) -> dict:
        return {k: body[k] for k in NOBODY_KNOWS}

    def test_from_the_row_without_any_request(self) -> None:
        def no_network(asked):
            raise AssertionError(f"asked {asked.url}")

        scene = patch.object(svc, "dataset_scene_profile", return_value="tower_v1")
        never = patch.object(svc, "dataset_robot", side_effect=AssertionError("looked up"))
        for robot in (V1, OMX):
            self.visible = _row(**robot)
            with _Hub(no_network) as hub, scene, never:
                body = self.assertAnswer(self.reserve(robot["dataset_robot_type"]), 200)
            self.assertEqual((self.robot_in(body), hub.requests), (robot, []))

    def test_from_the_row_however_late_everything_else_is(self) -> None:
        """A V1 refuses what the answer does not name: its own model must never miss a deadline."""
        self.visible = _row(**V1)
        with patch.object(route, "SCENE_LOOKUP_WAIT_S", 0.0), patch.object(
                svc, "dataset_scene_profile", side_effect=lambda row: time.sleep(0.3)):
            body = self.assertAnswer(self.reserve("v1_studio"), 200)
        self.assertEqual((self.robot_in(body), body["scene_camera_profile"]), (V1, None))

    def test_what_the_row_half_knows_is_answered_as_it_is(self) -> None:
        self.visible = _row(dataset_joint_names=V1["dataset_joint_names"])
        with patch.object(svc, "dataset_robot", side_effect=AssertionError("the dataset had no more to say at the start")):
            body = self.assertAnswer(self.reserve(), 200)
        self.assertEqual(self.robot_in(body), dict(V1, dataset_robot_type=None))

    def test_an_older_row_is_looked_up_once_and_without_a_name(self) -> None:
        def answers(asked):
            if str(asked.url) == INFO_URL:
                return httpx.Response(200, content=json.dumps(info_of(OMX)).encode())
            return httpx.Response(404, headers={"X-Error-Code": "EntryNotFound"})

        self.visible = _row()
        with _Hub(answers) as hub, patch.dict("os.environ", {"HF_TOKEN": "hf_" + "a" * 34}):
            first, second = (self.assertAnswer(self.reserve(), 200) for _ in range(2))
        self.assertEqual([self.robot_in(first), self.robot_in(second)], [OMX, OMX])
        self.assertEqual(first["scene_camera_profile"], "legacy")
        self.assertEqual([str(r.url) for r in hub.requests].count(INFO_URL), 1)
        for asked in hub.requests:
            self.assertEqual({"authorization", "cookie"} & {k.lower() for k in asked.headers}, set())

    def test_an_older_row_whose_dataset_nobody_can_read_is_null(self) -> None:
        for answer in (_code(401, "RepoNotFound"), _code(404, "EntryNotFound"), _answer(503), _answer(200, b"<html>"),
                       _answer(200, b"{}"), _answer(200, json.dumps(info_of(OMX)).encode() + b" " * svc.CONFIG_MAX_BYTES)):
            svc._reset_dataset_cache_for_tests()
            self.visible = _row()
            with _Hub(answer):
                body = self.assertAnswer(self.reserve(), 200)
            self.assertEqual(self.robot_in(body), NOBODY_KNOWS)

    def test_an_info_file_is_read_whole_beyond_the_stamp_s_cap(self) -> None:
        body = json.dumps(dict(info_of(V1), note="x" * 60_000)).encode()
        self.assertGreater(len(body), svc.SCENE_STAMP_MAX_BYTES * 10)
        with _Hub(_answer(200, body)):
            self.assertEqual(svc.dataset_robot(_row()), V1)

    def test_a_slow_lookup_holds_the_reserve_no_longer_than_the_scene_camera_s(self) -> None:
        self.visible = _row()
        slow = {"side_effect": lambda row: time.sleep(1.5)}
        with patch.object(route, "SCENE_LOOKUP_WAIT_S", 0.5), patch.object(svc, "dataset_scene_profile", **slow), patch.object(
                svc, "dataset_robot", **slow):
            async def reserves():
                begun = time.monotonic()
                answer = await route.reserve_session(_body_request(7), profile=STUDENT)
                took = time.monotonic() - begun
                await self.settle()
                return answer, took
            answer, took = asyncio.run(reserves())
        self.assertEqual(self.robot_in(self.assertAnswer(answer, 200)), NOBODY_KNOWS)
        self.assertLess(took, 1.2, "one wait for both, not one after the other")


class WhatAV1Gets(_RouteCase):
    """Its own model alone, and that is settled before a GPU is rented."""

    OTHER_DE = model_robot.REFUSED_DE["other_robot"]
    UNKNOWN_DE = model_robot.REFUSED_DE["unknown_robot"]

    def asks(self):
        return self.reserve(raw=json.dumps({"training_id": 7, "robot_type": "v1_studio"}).encode())

    def refused(self, says) -> None:
        self.assertEqual(self.assertAnswer(self.asks(), 409), {"detail": says})
        self.assertEqual((self.store.calls, set(self.events), self.server.started), ([], {"visible"}, []), "nothing is reserved or started")

    def test_another_robot_s_model_from_the_row(self) -> None:
        self.visible = _row(**OMX)
        with _Hub(_answer(503)):
            self.refused(self.OTHER_DE)

    def test_a_model_from_before_is_asked_of_its_dataset_first(self) -> None:
        for says, answer in ((self.OTHER_DE, _answer(200, json.dumps(info_of(OMX)).encode())), (self.UNKNOWN_DE, _answer(200, b"{}")),
                             (self.UNKNOWN_DE, _code(401, "RepoNotFound")), (self.UNKNOWN_DE, _answer(503)),
                             (self.UNKNOWN_DE, _answer(200, json.dumps({"robot_type": "v1_studio"}).encode()))):
            svc._reset_dataset_cache_for_tests()
            self.visible = _row()
            with self.subTest(says=says), _Hub(answer):
                self.refused(says)
        svc._reset_dataset_cache_for_tests()
        with _Hub(_answer(200, json.dumps(info_of(V1)).encode())):
            body = self.assertAnswer(self.asks(), 200)
        self.assertEqual({k: body[k] for k in V1}, V1)

    def test_a_dataset_that_does_not_answer_is_waited_for_no_longer_than_the_scene_camera_s(self) -> None:
        self.visible = _row()

        async def asks():
            begun = time.monotonic()
            answer = await route.reserve_session(
                _body_request(raw=json.dumps({"training_id": 7, "robot_type": "v1_studio"}).encode()), profile=STUDENT)
            took = time.monotonic() - begun
            await self.settle()
            return answer, took
        with patch.object(route, "SCENE_LOOKUP_WAIT_S", 0.3), patch.object(
                svc, "dataset_scene_profile", return_value=None), patch.object(svc, "dataset_robot", side_effect=lambda row: time.sleep(1.5)):
            answer, took = asyncio.run(asks())
        self.assertEqual((self.assertAnswer(answer, 409), self.server.started), ({"detail": self.UNKNOWN_DE}, []))
        self.assertLess(took, 1.2)


class WhoGetsAV1sModel(_RouteCase):
    """A 2.41.x page names no robot, and neither it nor its robot can tell a V1's model from an OMX's."""

    REFUSAL_DE = "Dieses Modell wurde mit dem Roboter V1 trainiert und läuft nur auf einem V1 in der neuen EduBotics-App."

    def asks(self, **body):
        return self.reserve(raw=json.dumps({"training_id": 7, **body}).encode())

    def test_nobody_but_a_v1_and_before_anything_is_reserved_or_asked(self) -> None:
        self.visible = _row(**V1)
        for named in ({}, *({"robot_type": other} for other in ("omx_f", "", None, 7, ["v1_studio"], {"v1_studio": 1}))):
            with self.subTest(named=named), _Hub(_answer(500)) as hub:
                self.assertEqual(self.assertAnswer(self.asks(**named), 409), {"detail": self.REFUSAL_DE})
                self.assertEqual((self.store.calls, set(self.events), self.server.started, hub.requests), ([], {"visible"}, [], []))
        self.assertEqual(self.robot_named(self.assertAnswer(self.asks(robot_type="v1_studio"), 200)), "v1_studio")

    def test_every_other_model_answers_a_2_41_page_as_it_did(self) -> None:
        for row, named in ((_row(**OMX), "omx_f"), (_row(), None), (_row(dataset_joint_names=V1["dataset_joint_names"]), None)):
            self.visible = row
            with _Hub(_answer(503)):
                self.assertEqual(self.robot_named(self.assertAnswer(self.asks(), 200)), named)

    def test_a_2_41_page_asks_hugging_face_nothing_new(self) -> None:
        """It ignores the answer, and thirty starts at once would wait for it, each in a thread the database calls need too."""
        def answers(asked):
            return httpx.Response(200, content=json.dumps(info_of(OMX) if str(asked.url) == INFO_URL else {}).encode())

        self.visible = _row()
        for named, status, asked, robot in (({}, 200, {URL}, None), ({"robot_type": None}, 200, {URL}, None),
                                            ({"robot_type": "omx_f"}, 200, {URL, INFO_URL}, "omx_f"),
                                            ({"robot_type": "v1_studio"}, 409, {URL, INFO_URL}, None)):
            svc._reset_dataset_cache_for_tests()
            with self.subTest(named=named), _Hub(answers) as hub:
                body = self.assertAnswer(self.asks(**named), status)
                self.assertEqual((sorted(str(r.url) for r in hub.requests), body.get("dataset_robot_type")), (sorted(asked), robot))

    def robot_named(self, body):
        return body["dataset_robot_type"]


if __name__ == "__main__":
    unittest.main()
