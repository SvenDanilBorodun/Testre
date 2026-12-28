# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``python -X utf8 -I -m edubotics_robot.self_test``: the robot tier's share of the app's self-test (spec C, C7-01): every compiled file of the
engine's packages, the node with all it imports, and one use of each part that loads more only when it is used. Nothing is started, no robot is
looked for and nothing is written. What it says is ``edubotics_proc/loaded.py``'s; an error is raised, and the last file it named says where."""

from __future__ import annotations

import io
import sys

from edubotics_proc import loaded, log_drain
from edubotics_robot import bootstrap


def use_it() -> None:
    loaded.say(at="the robot's node")
    bootstrap.install()
    from physical_ai_server import physical_ai_server  # noqa: F401 - with LeRobot, torch and everything below them
    import av
    import cv2
    import numpy
    import pupil_apriltags
    import pyarrow
    import pyarrow.parquet
    import torch
    import torchvision

    picture = numpy.linspace(0, 255, 96 * 128 * 3).astype(numpy.uint8).reshape(96, 128, 3)
    loaded.say(at="a film, written and read")
    film = io.BytesIO()
    with av.open(film, "w", format="mp4") as out:
        stream = out.add_stream("h264", rate=30)
        stream.width, stream.height, stream.pix_fmt = 128, 96, "yuv420p"
        for _ in range(3):
            out.mux(stream.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")))
        out.mux(stream.encode())
    film.seek(0)
    with av.open(film) as back:
        frames = [frame.to_ndarray(format="rgb24") for frame in back.decode(video=0)]
    _must(len(frames) == 3 and abs(frames[0].astype(int) - picture).mean() < 10, "the film is another one")
    loaded.say(at="a JPEG, written and read")
    read = cv2.imdecode(cv2.imencode(".jpg", picture)[1], cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    _must(abs(read.astype(int) - picture).mean() < 10, "the JPEG is another one")
    loaded.say(at="a pass through torch")
    given = torch.from_numpy(picture.copy()).permute(2, 0, 1)[None].float() / 255
    seen = torch.nn.functional.conv2d(torchvision.transforms.functional.resize(given, [48, 64]), torch.ones(8, 3, 3, 3))
    _must(tuple(seen.shape) == (1, 8, 46, 62) and bool(torch.isfinite(seen).all()), "the convolution is wrong")
    matrix = torch.eye(32) * 2
    _must(torch.allclose(torch.linalg.solve(matrix, matrix), torch.eye(32)), "the equation is solved wrong")
    boxes, scores = torch.tensor([[0.0, 0.0, 9.0, 9.0], [0.0, 0.0, 9.0, 8.0]]), torch.tensor([0.9, 0.8])
    _must(torchvision.ops.nms(boxes, scores, 0.5).tolist() == [0], "torchvision counts wrong")
    loaded.say(at="a table, written and read")
    table = pyarrow.table({"row": list(range(100))})
    pyarrow.parquet.write_table(table, file := io.BytesIO(), compression="zstd")
    _must(pyarrow.parquet.read_table(file).equals(table), "the table is another one")
    loaded.say(at="the tag detector")
    _must(pupil_apriltags.Detector(families="tag36h11").detect(numpy.zeros((96, 128), numpy.uint8)) == [], "it sees a tag in the dark")


def _must(holds: bool, else_: str) -> None:
    if not holds:
        raise AssertionError(else_)


if __name__ == "__main__":
    loaded.load_files("site", "python/DLLs")
    use_it()
    sys.stdout.flush()
    log_drain.end_now(0)                         # how these libraries end is no part of the question
