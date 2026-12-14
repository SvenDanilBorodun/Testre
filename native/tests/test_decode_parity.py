# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The engine decodes a camera JPEG to exactly the pixels the fleet's robot records (spec C, C4-05 acceptance 5;
Appendix 1 R21; owner N8, reviewer D's Q19 and MINOR-3).

The recorder's decode is ``DataConverter.compressed_image2cvmat(msg, 'rgb8')``. In the fleet's image it is
``cv_bridge``'s rgb8 decode; there is no ``cv_bridge`` in the engine, so the engine decodes as
``inference/chunk_engine.decode_jpeg_rgb`` does for the cloud (``IMREAD_COLOR | IMREAD_IGNORE_ORIENTATION``, then
BGR to RGB) without its size check. Q19 recorded, once, the sha256 and shape of the RGB array ``cv_bridge``'s rgb8
decode makes of seven frozen product JPEGs (``SRV/test/fixtures/decode_goldens/goldens.json``); the engine's decode,
run in a child through the robot tier's own ``bootstrap.install()``, must reproduce every one EXACTLY - on the Linux
leg and on the Windows leg. Reviewer D measured bit-equality across libjpeg-turbo 2.1.5 and 3.0.3 on aarch64 and
x86-64, so no tolerance exists: one comes back only for a platform proven to differ, named in
``native/tests/platform_skips.json`` with its measurement. Scenario ``r21_decode_parity`` holds the same decode to
``cv_bridge`` in the A6 reference image on Q19's JPEGs and on its own cases (``test_differential.py``).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "native" / "engine"
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

SERVER = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
GOLDENS_DIR = SERVER / "test" / "fixtures" / "decode_goldens"
GOLDENS = json.loads((GOLDENS_DIR / "goldens.json").read_text(encoding="utf-8"))
R21_FIXTURE = REPO / "native" / "tests" / "fixtures" / "rclpy_reference" / "r21_decode_parity.json"
EXIF = "bridge_q80_exif_orientation_3"
CHILD_TIMEOUT_S = 300   # the child (torch and OpenCV imports, nine decodes) took 1.6 s on a workstation

DECODE_CHILD = """
    import base64, hashlib, json, sys
    sys.path.insert(0, sys.argv[1])
    from edubotics_robot import bootstrap
    bootstrap.install()
    import numpy as np
    from physical_ai_server.data_processing.data_converter import DataConverter
    from sensor_msgs.msg import CompressedImage
    converter = DataConverter()
    out = {}
    for name, data in json.loads(sys.stdin.read()).items():
        msg = CompressedImage()
        msg.format = "jpeg"
        msg.data = base64.b64decode(data)
        try:
            image = converter.compressed_image2cvmat(msg, "rgb8")
        except Exception as error:
            out[name] = {"raised": f"{type(error).__name__}: {error}"}
            continue
        out[name] = {"shape": list(image.shape), "dtype": str(image.dtype),
                     "rgb_sha256": hashlib.sha256(np.ascontiguousarray(image).tobytes()).hexdigest()}
    print(json.dumps(out), flush=True)
"""


def decode_in_engine(jpegs: dict) -> dict:
    """``{name: {shape, dtype, rgb_sha256} or {raised}}`` of the engine's rgb8 decode of each JPEG, in a child."""
    import base64

    payload = json.dumps({name: base64.b64encode(data).decode("ascii") for name, data in jpegs.items()})
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", textwrap.dedent(DECODE_CHILD), str(ENGINE)],
                            input=payload.encode("ascii"), capture_output=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")[-4000:]
    return json.loads(result.stdout.decode("utf-8").strip().splitlines()[-1])


def _jpeg(name: str) -> bytes:
    data = (GOLDENS_DIR / GOLDENS["fixtures"][name]["file"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == GOLDENS["fixtures"][name]["file_sha256"], name
    return data


def _with_orientation(value: int) -> bytes:
    """Q19's EXIF fixture with its Orientation tag set to ``value`` (in memory; the tag's place read from the file)."""
    data = bytearray(_jpeg(EXIF))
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
    raise AssertionError("the EXIF fixture has no Orientation tag")


@pytest.mark.stack
def test_the_engine_decode_makes_q19s_golden_pixels_and_ignores_exif_orientation():
    """Every one of Q19's seven product JPEGs decodes to its golden RGB array, bit for bit; and, as ``cv_bridge``
    (``IMREAD_UNCHANGED``) does, an EXIF orientation never turns or mirrors the recorded picture: orientations 1
    to 8 all decode to the plain frame's golden (applied, 2 to 4 would turn or mirror it and 5 to 8 swap its axes)."""
    names = sorted(GOLDENS["fixtures"])
    assert len(names) == 7
    jpegs = {name: _jpeg(name) for name in names}
    jpegs.update({f"{EXIF}@{value}": _with_orientation(value) for value in range(1, 9)})
    decoded = decode_in_engine(jpegs)
    differ = []
    for name in jpegs:
        want = GOLDENS["fixtures"][name.split("@")[0]]
        got = decoded[name]
        if got != {"shape": want["shape"], "dtype": "uint8", "rgb_sha256": want["rgb_sha256"]}:
            differ.append((name, got))
    assert differ == []


@pytest.mark.stack
def test_a_frame_that_is_no_picture_is_refused_with_the_recorders_error():
    """An undecodable frame raises the converter's ``RuntimeError`` (``Failed to convert compressed image``), as a
    ``cv_bridge`` failure did: the recorder's error path is unchanged. So does an incomplete JPEG, cut short or
    without its EOI, under the engine's OpenCV 4.13 - where the fleet's 4.10 decodes part of it (the verifier's
    measurement): bit-equality with ``cv_bridge`` holds for complete JPEGs, the only kind a native producer sends
    (``data_converter.DataConverter.compressed_image2cvmat``'s comment cites the producers)."""
    good = _jpeg("windows_bridge_q80")
    decoded = decode_in_engine({"empty": b"", "garbage": b"\x00" * 64, "cut": good[:200],
                                "cut_at_90_percent": good[:len(good) * 9 // 10], "no_eoi": good[:-2]})
    for name in ("empty", "garbage", "cut", "cut_at_90_percent", "no_eoi"):
        assert decoded[name].get("raised", "").startswith("RuntimeError: Failed to convert compressed image"), \
            (name, decoded[name])


FORMS_CHILD = """
    import base64, hashlib, json, sys
    sys.path.insert(0, sys.argv[1])
    from edubotics_robot import bootstrap
    bootstrap.install()
    import cv2
    import numpy as np
    from physical_ai_server.data_processing.data_converter import DataConverter
    from physical_ai_server.inference import chunk_engine
    from sensor_msgs.msg import CompressedImage
    def sha(array):
        return hashlib.sha256(np.ascontiguousarray(array).tobytes()).hexdigest()
    converter = DataConverter()
    def decode(data, encoding):
        msg = CompressedImage()
        msg.format = "jpeg"
        msg.data = data
        try:
            return converter.compressed_image2cvmat(msg, encoding)
        except Exception as error:
            return f"{type(error).__name__}: {error}"
    color = base64.b64decode(sys.stdin.read())
    gray = cv2.imencode(".jpg", (np.arange(480 * 640) % 251).astype(np.uint8).reshape(480, 640),
                        [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
    rgb, bgr, plain = decode(color, "rgb8"), decode(color, "bgr8"), decode(gray, "rgb8")
    print(json.dumps({"bgr8_is_rgb8_reversed": sha(bgr) == sha(rgb[..., ::-1]),
                      "passthrough": decode(color, "passthrough"), "gray_shape": list(plain.shape),
                      "gray_is_the_clouds": sha(plain) == sha(chunk_engine.decode_jpeg_rgb(gray, 640, 480))}))
"""


@pytest.mark.stack
def test_the_decode_names_its_colour_order_and_is_the_clouds_for_every_jpeg():
    """``bgr8`` is ``rgb8`` in the other order, any other encoding is refused (``cv_bridge`` would hand back what
    it decoded), and a JPEG no camera of the product sends - a grayscale one - decodes to exactly what the cloud's
    ``decode_jpeg_rgb`` makes of it: three channels, as ``cv_bridge``'s rgb8 makes too (measured in the A6
    reference image, OpenCV 4.10.0: its (480, 640, 3) array equals this decode bit for bit)."""
    import base64

    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", textwrap.dedent(FORMS_CHILD), str(ENGINE)],
                            input=base64.b64encode(_jpeg("windows_bridge_q80")), capture_output=True,
                            timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")[-4000:]
    assert json.loads(result.stdout.decode("utf-8").strip().splitlines()[-1]) == {
        "bgr8_is_rgb8_reversed": True,
        "passthrough": "RuntimeError: Failed to convert compressed image: unsupported encoding 'passthrough'",
        "gray_shape": [480, 640, 3], "gray_is_the_clouds": True}


@pytest.mark.depsfree
def test_the_reference_images_cv_bridge_made_q19s_goldens():
    """Scenario r21's reference run, ``cv_bridge``'s rgb8 decode in the A6 reference image, reproduced each of Q19's
    goldens, and each EXIF orientation 1-8 decoded to the plain frame's: the goldens recorded once in the 2.41.2 Pi
    image are the fleet's decode on the image the runtime is proven against too."""
    recorded = json.loads(R21_FIXTURE.read_text(encoding="utf-8"))["observations"]
    for name, golden in GOLDENS["fixtures"].items():
        want = {"shape": golden["shape"], "dtype": "uint8", "rgb_sha256": golden["rgb_sha256"]}
        assert recorded[name] == want, name
    for value in range(1, 9):
        assert recorded[f"{EXIF}@{value}"] == recorded[EXIF], value
