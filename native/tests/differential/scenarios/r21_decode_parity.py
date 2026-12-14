# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r21_decode_parity (Appendix 1 R21; spec C, C4-05 acceptance 5): the recorder's rgb8 decode of a camera JPEG.

The fleet's recorder decodes with ``cv_bridge``'s ``compressed_imgmsg_to_cv2(msg, 'rgb8')``
(``DataConverter.compressed_image2cvmat`` in the reference image). The engine has no ``cv_bridge``: its
``DataConverter`` decodes as the cloud does (``chunk_engine.decode_jpeg_rgb``: ``IMREAD_COLOR |
IMREAD_IGNORE_ORIENTATION``, then BGR to RGB). The reference side calls ``cv_bridge`` itself (the checkout's
converter on its path is already the engine's), the runtime side the checkout's ``DataConverter``.

The JPEGs, each pinned by its file's sha256: question 19's seven frozen product JPEGs, read where Q19 commits them
(``SRV/test/fixtures/decode_goldens/``), its EXIF fixture with the Orientation tag set to each of 1-8 (cv_bridge
decodes with ``IMREAD_UNCHANGED``, which ignores it); the tower camera's 1920 x 1080 frame
(``RAS/tests/fixtures/scene_split_1080p.jpg``, 4:2:2); and two 640 x 480 frames of kinds question 19 lacks, made
once with the reference image's OpenCV 4.10.0 and frozen in ``native/tests/fixtures/decode/``: 4:4:4 at q80, and
4:2:0 at q80 with a restart interval of 4 MCUs (UVC cameras send restart markers). Compared: per JPEG the sha256 of
the decoded RGB uint8 array, its shape and its dtype - bit-equal (reviewer D measured libjpeg-turbo 2.1.5 and 3.0.3
equal; ``test_decode_parity.py`` also holds the reference's run to Q19's goldens).
"""

import json

EXIF = "bridge_q80_exif_orientation_3"
OWN_CASES = {
    "scene_split_1080p": ("robotis_ai_setup/tests/fixtures/scene_split_1080p.jpg",
                          "8fe7cf36784e7dd092ade1e66bd7f156907fa532ddc973fb9c57454862cb97df"),
    "r21_q80_444": ("native/tests/fixtures/decode/r21_q80_444.jpg",
                    "e8db1c76213fbc9c77364c4a1b8fba75f9c2d56f764cdab3d8871a313b5fdabf"),
    "r21_q80_420_restart": ("native/tests/fixtures/decode/r21_q80_420_restart.jpg",
                            "7774031e0b9e83e88ce3693b15b7b97c1a5b8edacae8d14af4ae2470c32d5f90"),
}


def _with_orientation(data: bytes, value: int) -> bytes:
    """``data`` with its EXIF Orientation tag set to ``value`` (the tag's place read from the file)."""
    data = bytearray(data)
    i = 2
    while data[i + 1] != 0xDA:
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if data[i + 1] == 0xE1 and data[i + 4:i + 10] == b"Exif\x00\x00":
            tiff = i + 10
            order = {b"II": "little", b"MM": "big"}[bytes(data[tiff:tiff + 2])]
            ifd = tiff + int.from_bytes(data[tiff + 4:tiff + 8], order)
            for k in range(int.from_bytes(data[ifd:ifd + 2], order)):
                entry = ifd + 2 + 12 * k
                if int.from_bytes(data[entry:entry + 2], order) == 0x0112:
                    data[entry + 8:entry + 10] = value.to_bytes(2, order)
                    return bytes(data)
        i += 2 + length
    raise ValueError("no EXIF Orientation tag")


def cases() -> dict:
    """``name -> JPEG bytes``, every file checked against its pinned sha256."""
    import hashlib
    import harness

    folder = harness.SERVER_PACKAGE_PARENT / "test" / "fixtures" / "decode_goldens"
    goldens = json.loads((folder / "goldens.json").read_text(encoding="utf-8"))["fixtures"]
    files = {name: (folder / entry["file"], entry["file_sha256"]) for name, entry in goldens.items()}
    files.update({name: (harness.REPO / relative, sha256) for name, (relative, sha256) in OWN_CASES.items()})
    jpegs = {}
    for name, (path, sha256) in sorted(files.items()):
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise ValueError(f"{path.name} is not the frozen file")
        jpegs[name] = data
    for value in range(1, 9):
        jpegs[f"{EXIF}@{value}"] = _with_orientation(jpegs[EXIF], value)
    return jpegs


def run(side):
    import hashlib
    import numpy as np
    from sensor_msgs.msg import CompressedImage

    if side.name == "reference":
        from cv_bridge import CvBridge
        bridge = CvBridge()

        def decode(msg):
            return bridge.compressed_imgmsg_to_cv2(msg, "rgb8")
    else:
        from physical_ai_server.data_processing.data_converter import DataConverter
        converter = DataConverter()

        def decode(msg):
            return converter.compressed_image2cvmat(msg, "rgb8")
    out = {}
    for name, data in cases().items():
        msg = CompressedImage()
        msg.format = "jpeg"
        msg.data = data
        image = decode(msg)
        out[name] = {"shape": list(image.shape), "dtype": str(image.dtype),
                     "rgb_sha256": hashlib.sha256(np.ascontiguousarray(image).tobytes()).hexdigest()}
    return out
