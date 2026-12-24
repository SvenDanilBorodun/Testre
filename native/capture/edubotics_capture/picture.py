# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a picture has to be before it leaves for the recorder, and how a camera's becomes it (spec C, C4-10b (c)).

A camera that sends JPEGs of the recorded size is passed on byte for byte: two lossy steps to a training picture (the
camera's own and the video), as LeRobot has. Everything else is decoded, cut to 4:3 and encoded once. What goes out is a
JPEG that every reader takes: whole, of its one size, with its Huffman tables, and turned by nobody.

* **Tables.** Many webcams leave the Huffman tables out, as motion JPEG allows. OpenCV and today's Chromium put the
  standard's in; a reader that does not shows nothing. They are put in here, where the picture leaves: no other bit changes.
* **Orientation.** The recorder and the cloud ignore an EXIF orientation, a browser follows it: the page would show another
  picture than the dataset holds. Such a JPEG is not passed on but encoded anew, which drops the tag.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

from edubotics_capture.today import camera_bridge, constants, scene_split

SIZE = (constants.CAMERA_WIDTH, constants.CAMERA_HEIGHT)
STUDIO_SIZE = (scene_split.CAPTURE_W, scene_split.CAPTURE_H)
_TABLES, _APP1 = frozenset((0xC4,)), frozenset((0xE1,))
# ITU-T T.81, Annex K.3: the four tables motion JPEG means when it names none, as one segment.
STANDARD_TABLES = bytes.fromhex(
    "ffc401a20000010501010101010100000000000000000102030405060708090a0b100002010303020403050504040000017d010203000411"
    "05122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a4344454647"
    "48494a535455565758595a636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4"
    "b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9fa010003010101010101010101"
    "0000000000000102030405060708090a0b110002010204040304070504040001027700010203110405213106124151076171132232810814"
    "4291a1b1c109233352f0156272d10a162434e125f11718191a262728292a35363738393a434445464748494a535455565758595a63646566"
    "6768696a737475767778797a82838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9"
    "cad2d3d4d5d6d7d8d9dae2e3e4e5e6e7e8e9eaf2f3f4f5f6f7f8f9fa")


class Picture(NamedTuple):
    """What one read of a camera gave: its own JPEG, or the picture Windows decoded."""

    jpeg: Optional[bytes]
    bgr: object = None


def is_whole(jpeg: bytes, size: tuple) -> bool:
    return scene_split.jpeg_complete(jpeg) and scene_split.jpeg_size(jpeg) == size


def with_tables(jpeg: bytes) -> bytes:
    """``jpeg`` itself, or with the standard's tables in front of its first scan when it has none."""
    found = scene_split._header_segment(jpeg, _TABLES)
    if found is None or found[0] in _TABLES:
        return jpeg
    scan = found[1] - 2
    return jpeg[:scan] + STANDARD_TABLES + jpeg[scan:]


def _is_turned(jpeg: bytes) -> bool:
    """Whether it carries an EXIF block, where an orientation would stand. No webcam we know writes one."""
    found = scene_split._header_segment(jpeg, _APP1)
    return found is not None and found[0] in _APP1 and jpeg[found[1] + 2:found[1] + 6] == b"Exif"


def recorded(picture: Picture, quality: int) -> Optional[bytes]:
    """The JPEG of ``SIZE`` a role sends for ``picture``; ``None`` for one no decoder takes."""
    jpeg, image = picture
    if jpeg is not None:
        if scene_split.jpeg_size(jpeg) == SIZE and not _is_turned(jpeg):
            return with_tables(jpeg)
        image = _decoded(jpeg)
    if image is None:
        return None
    if (image.shape[1], image.shape[0]) != SIZE:
        import cv2

        image = cv2.resize(camera_bridge.crop_to_target_aspect(image), SIZE)
    return encoded(image, quality)


def encoded(image, quality: int) -> Optional[bytes]:
    import cv2

    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return data.tobytes() if ok else None


def _decoded(jpeg: bytes, how: str = "IMREAD_COLOR"):
    import cv2
    import numpy

    return cv2.imdecode(numpy.frombuffer(jpeg, numpy.uint8), getattr(cv2, how) | cv2.IMREAD_IGNORE_ORIENTATION)


def brightness(picture: Picture) -> Optional[float]:
    """The mean of ``picture`` in grey, 0 to 255, from every eighth point: less than a millisecond."""
    if picture.jpeg is not None:
        small = _decoded(picture.jpeg, "IMREAD_REDUCED_GRAYSCALE_8")
    elif picture.bgr is not None:
        import cv2

        small = cv2.cvtColor(picture.bgr[::8, ::8], cv2.COLOR_BGR2GRAY)
    else:
        return None
    return None if small is None else float(small.mean())
