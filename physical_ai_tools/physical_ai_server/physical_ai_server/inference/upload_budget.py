#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a camera's picture may weigh on its way to the cloud (spec C, C5-07; owner N8).

The V1's cameras hand over quality 95, 100 to 150 kB a picture, and a class shares one line to the internet. A picture within the
budget goes as the camera made it. A heavier one is encoded once more, and that one goes only when it is smaller: encoding all of
them would cost every picture a loss and make a light one heavier. ``cloud_client`` calls this on its own thread right before it
sends, never the tick: the arm's next action does not wait for an encoder.
"""

import cv2
import numpy as np

from physical_ai_server.inference import cloud_protocol

UPLOAD_JPEG_MAX_BYTES = 96_000
_SMALLER = [cv2.IMWRITE_JPEG_QUALITY, 90, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_420]


def fit_jpeg(data):
    """``data`` itself, or the same picture in fewer bytes. What cannot be read is the server's to refuse."""
    if len(data) <= UPLOAD_JPEG_MAX_BYTES:
        return data
    # As the recorder and the server decode: an orientation in the EXIF turns nothing.
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if image is None:
        return data
    ok, smaller = cv2.imencode('.jpg', image, _SMALLER)
    return smaller.tobytes() if ok and len(smaller) < len(data) else data


def fit_frame(frame):
    """``(the observation with every picture fitted, how many were made smaller)``; ``frame`` itself when none was."""
    seq, obs_e, pictures, state, task = cloud_protocol.parse_obs(*cloud_protocol.decode(frame))
    fitted = {name: fit_jpeg(data) for name, data in pictures.items()}
    made_smaller = sum(fitted[name] is not data for name, data in pictures.items())
    return (cloud_protocol.build_obs(seq, obs_e, fitted, state, task) if made_smaller else frame), made_smaller
