# rclpy's scheduler, vendored (third-party, Apache-2.0)

Four files of this directory are copies of ROS 2 Jazzy's `rclpy` **7.1.4** (`ros-jazzy-rclpy 7.1.4-1noble.20250623.172252`),
taken unchanged (byte for byte) from `/opt/ros/jazzy/lib/python3.12/site-packages/rclpy/` of the reference image of
spec C, Appendix 1 A6 (`native/tests/differential/REFERENCE_IMAGE`, the released amd64 server image 2.41.11). Spec C
adopted this as IDEA-C1 (owner, 2026-12-06): the robot tier's executors, callback groups and futures are rclpy's own
code, and `edubotics_runtime` provides only what lies beneath them.

| File | sha256 |
|---|---|
| `executors.py` | `ea8ae986d2d3a76069f8085769ffd3feeab5f34d8ba7ed4f9de8af9cd045af7e` |
| `callback_groups.py` | `da1314ac295f427aa8191ae8a86425bbfe62e512fa3678d3d401375b369cf557` |
| `task.py` | `7749870334f1ed148307b4c79558ca712fa60c89c433cb356342593f6442db12` |
| `waitable.py` | `10fc380ccbb63e3e3635bdb993e81027c46a50646316fe7bb003724f9a933613` |

The rclpy project licenses them under the Apache License, Version 2.0 (`LICENSE` in this directory); each keeps its
own copyright notice, and EduBotics has not modified them, so none carries a modification line
(`robotis_ai_setup/tests/test_native_protocol_headers.py::THIRD_PARTY` exempts exactly these four from the
proprietary header every other `native/` source carries). The native app's third-party notices must name them when
it ships (its packaging, spec C phase 7). They are checked out with LF line endings on every platform
(`.gitattributes`). `native/tests/test_vendored_scheduler.py` holds each one
equal to these digests, to what every reference fixture recorded from the image, and to what the image ships
(`native/tests/test_reference_drift.py`), and proves the runtime never patches them at run time.

Every other module of this directory is EduBotics' own: it serves `edubotics_runtime` under rclpy's import name.

A newer rclpy is a deliberate re-vendor, never automatic: move `REFERENCE_IMAGE`, copy the four files from it,
record the fixtures again (`native/tests/differential/record_reference.sh`) and update this table.
