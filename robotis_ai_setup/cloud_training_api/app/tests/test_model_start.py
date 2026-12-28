# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""model_start: where the recordings begin, out of a checkpoint's statistics file. What LeRobot really writes there is read by
``native/tests/fence/test_start_of_a_run.py``; here are the rule and a stranger's bytes."""

from __future__ import annotations

import json
import os
import struct
import tempfile
import unittest

from app.services import model_start

JOINTS = ("joint1", "gripper_joint_1")


def statistics(numbers: dict, **header) -> bytes:
    """A safetensors file as LeRobot's normalizer saves one: these scalars after the state's own statistics."""
    said = {"observation.state.std": {"dtype": "F32", "shape": [2], "data_offsets": [0, 8]}}
    body = struct.pack("<2f", 0.1, 0.01)
    for name, value in numbers.items():
        said[name] = {"dtype": "F32", "shape": [], "data_offsets": [len(body), len(body) + 4]}
        body += struct.pack("<f", value)
    head = json.dumps(said | header).encode()
    return len(head).to_bytes(8, "little") + head + body


def begins(middle, spread) -> dict:
    return {f"{model_start.MIDDLE}.{j}": m for j, m in zip(JOINTS, middle)} | {f"{model_start.SPREAD}.{j}": s for j, s in zip(JOINTS, spread)}


class OfStatistics(unittest.TestCase):
    def read(self, data: bytes) -> dict:
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "statistics.safetensors")
            with open(path, "wb") as file:
                file.write(data)
            return model_start.of_statistics(path)

    def test_the_middle_and_how_far_apart(self):
        self.assertEqual(self.read(statistics(begins((0.6473, 0.9), (0.0184, 0.3)))),
                         {"dataset_start": {"joint1": 0.6473, "gripper_joint_1": 0.9},
                          "dataset_start_spread": {"joint1": 0.0184, "gripper_joint_1": 0.3}})

    def test_a_joint_whose_starts_lie_apart_has_no_number(self):
        said = self.read(statistics(begins((0.6473, 0.45), (0.0184, 0.31))))
        self.assertEqual(said, {"dataset_start": {"joint1": 0.6473, "gripper_joint_1": None},
                                "dataset_start_spread": {"joint1": 0.0184, "gripper_joint_1": 0.31}})

    def test_a_model_from_before_this_says_nothing(self):
        self.assertEqual(self.read(statistics({})), {})

    def test_a_stranger_s_bytes_say_nothing_and_raise_nothing(self):
        whole = statistics(begins((0.6, 0.9), (0.01, 0.01)))
        many = {f"{s}.joint{n}": 0.1 for s in (model_start.MIDDLE, model_start.SPREAD) for n in range(21)}
        name = f"{model_start.MIDDLE}.joint1"

        def said(**about):
            return statistics({f"{model_start.SPREAD}.joint1": 0.1}, **{name: {"dtype": "F32", "shape": [], "data_offsets": [0, 4]} | about})
        self.assertEqual(self.read(said())["dataset_start_spread"], {"joint1": 0.1}, "the file the ones below are spoiled from")
        for what, data in {
            "nothing at all": b"", "no file of this kind": os.urandom(256), "cut off": whole[:-6], "a list": (2).to_bytes(8, "little") + b"[]",
            "deeply nested": (200_000).to_bytes(8, "little") + b"[" * 200_000, "a header longer than the file": b"\xff" * 8 + whole[8:],
            "not a number": statistics(begins((float("nan"), 0.9), (0.01, 0.01))), "no end": statistics(begins((0.6, 0.9), (float("inf"), 0.01))),
            "a joint without its spread": statistics({name: 0.6}), "too many joints": statistics(many),
            "a name without an end": statistics({f"{s}.{'j' * 65}": 0.1 for s in (model_start.MIDDLE, model_start.SPREAD)}),
            "a place outside the file": said(data_offsets=[10 ** 30, 4]), "a place that is a word": said(data_offsets="here"),
            "no places": said(data_offsets=[]), "another kind of number": said(dtype="F64"), "a whole row": said(shape=[6]),
            "an entry that is none": statistics({}, **{name: 7}),
        }.items():
            with self.subTest(what):
                self.assertEqual(self.read(data), {})


if __name__ == "__main__":
    unittest.main()
