#!/usr/bin/env python3
#
# Copyright 2025 ROBOTIS CO., LTD.
# Modifications copyright 2026 Sven Danil Borodun (EduBotics)
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Author: Dongyun Kim

import os
from typing import Any, Dict, List

from builtin_interfaces.msg import Duration
import cv2
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
import numpy as np
from sensor_msgs.msg import CompressedImage, JointState
import torch
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

# The inference rail message (F9): ``0`` is the one-variable rollback to the message before
# (one point at 1.5 frame periods); unset, blank or anything else sends the plan's next row.
NEXT_ROW_ENV = 'EDUBOTICS_INFERENCE_NEXT_ROW'


def next_row_enabled() -> bool:
    """``EDUBOTICS_INFERENCE_NEXT_ROW`` without the blanks and quotes a ``.env`` line may carry."""
    return os.environ.get(NEXT_ROW_ENV, '').strip(' \t\r\n"\'') != '0'


class DataConverter:

    def __init__(self):
        self._joint_converter = None  # Joint data converter
        # The inference rail message (F9, see tensor_array2joint_msgs): one
        # frame period between an action and the plan's next row, set from
        # task_info.fps by `set_action_duration_from_fps(fps)`; 30 Hz until
        # then. Read per START (one DataManager per START).
        self._action_period_ns: int = 33_333_333
        self._next_row: bool = next_row_enabled()
        # The rollback's single point: 1.5 frame periods, 50 ms at 30 Hz.
        self._action_duration_ns: int = 50_000_000
        # Tracks which "extra joints in trajectory" warnings have already
        # fired so we don't log at 30 Hz.
        self._warned_extra_joints: set = set()

    def set_action_duration_from_fps(self, fps: float) -> None:
        """Configure time_from_start on published action messages: the next
        row one frame period after the action, and the rollback's single
        point at 1.5 periods."""
        if fps and fps > 0:
            self._action_period_ns = max(
                int(1e9 / fps),
                1_000_000,  # 1 ms floor
            )
            self._action_duration_ns = max(
                int(1.5 * 1e9 / fps),
                1_000_000,  # 1 ms floor
            )

    def compressed_image2cvmat(
            self,
            msg: CompressedImage,
            desired_encoding: str = 'bgr8') -> np.ndarray:
        # Audit F5: 'passthrough' returned whatever the decoder made, then
        # callers (data_manager.convert_msgs_to_raw_datas) ran an
        # unconditional BGR2RGB swap on the result; the colour order is
        # always named, and any other encoding is refused.
        #
        # Spec C, C4-05 (Appendix 1 R21): the decode of
        # inference/chunk_engine.decode_jpeg_rgb (the cloud's), without its
        # size check, in place of cv_bridge's rgb8 (no cv_bridge in the native
        # engine). IMREAD_IGNORE_ORIENTATION: cv_bridge decoded with
        # IMREAD_UNCHANGED, which ignores an EXIF orientation, so a tag never
        # turns or mirrors a recorded picture (question 19's goldens, held
        # bit for bit by native/tests/test_decode_parity.py).
        #
        # Bit-equal to cv_bridge for a COMPLETE JPEG. One cut short or
        # without its EOI is refused here (OpenCV 4.13) where the fleet's
        # OpenCV 4.10 decodes part of it. No producer hands the recorder such
        # a frame: in the fleet every recorded camera frame is a fresh
        # cv2.imencode output (camera_bridge._SenderWorker), sent with its
        # length (the >BIQ header), and the ingest publishes a frame only once
        # it has read all of it (camera_ingest_node._recv_exact); the native
        # app sends the camera's own JPEG, and its ingest drops one that is
        # not whole or that this OpenCV cannot read
        # (edubotics_robot.capture_ingest); the phone camera, which
        # forwarded an upload verbatim, is retired in the native app.
        try:
            if desired_encoding not in ('bgr8', 'rgb8'):
                raise ValueError(f'unsupported encoding {desired_encoding!r}')
            cv_image = cv2.imdecode(
                    np.frombuffer(msg.data, dtype=np.uint8),
                    cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
            if cv_image is None:
                raise RuntimeError('the image could not be decoded')
            if desired_encoding == 'rgb8':
                cv_image = cv2.cvtColor(cv_image, cv2.COLOR_BGR2RGB)
            # Kept as it was: IMREAD_COLOR always yields 8-bit, so no frame a
            # producer sends reaches this branch.
            if cv_image.dtype == np.uint16:
                cv_image = cv2.normalize(
                        cv_image,
                        None,
                        0,
                        255,
                        cv2.NORM_MINMAX,
                        dtype=cv2.CV_8U)
            return cv_image
        except Exception as e:
            raise RuntimeError(f'Failed to convert compressed image: {str(e)}')

    def joint_trajectory2tensor_array(
            self,
            msg: JointTrajectory,
            joint_order: List[str],
            target_format: str = 'numpy') -> Any:

        try:
            joint_pos_map = dict(zip(
                msg.joint_names,
                msg.points[0].positions
            ))

            # Surface joints that the incoming message has but we're about
            # to drop — a reconfigured robot (7th actuator) would silently
            # lose that joint from every recorded action without this.
            extras = set(msg.joint_names) - set(joint_order)
            if extras:
                key = tuple(sorted(extras))
                if key not in self._warned_extra_joints:
                    self._warned_extra_joints.add(key)
                    import sys
                    print(
                        f'[WARNUNG] JointTrajectory enthält zusätzliche '
                        f'Gelenke {sorted(extras)}, die nicht in joint_order '
                        f'{joint_order} stehen. Diese werden verworfen. '
                        f'Bitte robot-config prüfen, falls der Roboter '
                        f'umgebaut wurde.',
                        file=sys.stderr, flush=True,
                    )

            ordered_positions = [
                joint_pos_map[name]
                for name in joint_order
            ]
            if target_format == 'numpy':
                return np.array(ordered_positions, dtype=np.float32)
            elif target_format == 'torch':
                return torch.tensor(ordered_positions, dtype=torch.float32)
            else:
                raise ValueError(f'Unsupported target format: {target_format}')
        except Exception as e:
            raise RuntimeError(f'Failed to convert joint trajectory: {str(e)}')

    def joint_state2tensor_array(
            self,
            msg: JointState,
            joint_order: List[str],
            target_format: str = 'numpy') -> Any:

        try:
            joint_pos_map = dict(zip(
                msg.name,
                msg.position
            ))
            ordered_positions = [
                joint_pos_map[name] for name in joint_order
            ]
            if target_format == 'numpy':
                return np.array(ordered_positions, dtype=np.float32)
            elif target_format == 'torch':
                return torch.tensor(ordered_positions, dtype=torch.float32)
            else:
                raise ValueError(f'Unsupported target format: {target_format}')
        except Exception as e:
            raise RuntimeError(f'Failed to convert joint state: {str(e)}')

    def twist2tensor_array(
            self,
            msg: Twist,
            target_format: str = 'numpy') -> Any:

        try:
            linear = np.array([
                msg.linear.x,
                msg.linear.y
            ], dtype=np.float32)
            angular = np.array([
                msg.angular.z
            ], dtype=np.float32)

            if target_format == 'numpy':
                return np.concatenate((linear, angular))
            elif target_format == 'torch':
                return torch.tensor(
                    np.concatenate((linear, angular)), dtype=torch.float32)
            else:
                raise ValueError(
                    f'Unsupported target format: {target_format}')
        except Exception as e:
            raise RuntimeError(
                f'Failed to convert twist message: {str(e)}')

    def odometry2tensor_array(
            self,
            msg: Odometry,
            target_format: str = 'numpy') -> Any:

        try:
            position = np.array([
                msg.twist.twist.linear.x,
                msg.twist.twist.linear.y
            ], dtype=np.float32)
            orientation = np.array([
                msg.twist.twist.angular.z
            ], dtype=np.float32)

            if target_format == 'numpy':
                return np.concatenate((position, orientation))
            elif target_format == 'torch':
                return torch.tensor(
                    np.concatenate((position, orientation)), dtype=torch.float32)
            else:
                raise ValueError(
                    f'Unsupported target format: {target_format}')
        except Exception as e:
            raise RuntimeError(
                f'Failed to convert odometry message: {str(e)}')

    def tensor_array2joint_msgs(
            self,
            action,
            leader_topic_types: Dict[str, Any],
            leader_joint_orders: Dict[str, List[str]],
            next_action=None):

        start_idx = 0
        joint_pub_msgs = {}

        for key, value in leader_joint_orders.items():
            count = len(value)
            action_slice = action[start_idx:start_idx + count]
            next_slice = (None if next_action is None
                          else next_action[start_idx:start_idx + count])
            start_idx += count
            if key.startswith('joint_order.'):
                key = key.replace('joint_order.', '')
            if leader_topic_types[key] == JointTrajectory:
                # F9 (owner decision 2026-12-11): the follower is driven
                # during inference the way teleop drove it while the data was
                # recorded, the leader at time_from_start 0 at 100 Hz. So the
                # action goes at time 0 and, when the caller has it, the
                # plan's next row one frame period later: the
                # JointTrajectoryController interpolates between the two at
                # its own rate. (A single point in the future it ramps from
                # the MEASURED pose, interpolate_from_desired_state being
                # false, and the next message cut that ramp off.) Without a
                # next row the action goes alone at time 0.
                # EDUBOTICS_INFERENCE_NEXT_ROW=0 is the rollback: one point at
                # 1.5 frame periods, the message before.
                dur_ns = 0 if self._next_row else self._action_duration_ns
                points = [JointTrajectoryPoint(
                    positions=action_slice.astype(float).tolist(),
                    time_from_start=Duration(
                        sec=dur_ns // 1_000_000_000,
                        nanosec=dur_ns % 1_000_000_000,
                    ),
                )]
                if self._next_row and next_slice is not None:
                    period_ns = self._action_period_ns
                    points.append(JointTrajectoryPoint(
                        positions=next_slice.astype(float).tolist(),
                        time_from_start=Duration(
                            sec=period_ns // 1_000_000_000,
                            nanosec=period_ns % 1_000_000_000,
                        ),
                    ))
                joint_pub_msgs[key] = JointTrajectory(
                    joint_names=value, points=points)
            elif leader_topic_types[key] == Twist:
                tmp_twist = Twist()
                tmp_twist.linear.x = float(action_slice[0])
                tmp_twist.linear.y = float(action_slice[1])
                tmp_twist.angular.z = float(action_slice[2])
                joint_pub_msgs[key] = tmp_twist
            else:
                raise ValueError(
                    f'Unsupported leader topic type: {leader_topic_types[key]}')

        return joint_pub_msgs
