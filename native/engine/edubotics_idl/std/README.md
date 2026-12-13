# Standard ROS 2 interface definitions (third-party, Apache-2.0)

The `.msg` and `.srv` files below this directory are copies of ROS 2 Jazzy's standard interface
definitions, taken unchanged (byte for byte) from `/opt/ros/jazzy/share/<package>/` of the reference
image of spec C, Appendix 1 A6 (the released amd64 server image 2.41.11,
`ghcr.io/svendanilborodun/physical-ai-server@sha256:5efe0cc2caf63bf799ab0f12595098996cadfbc6a76bc463a65295a04c64308c`):

| Package | Upstream | Version | Files |
|---|---|---|---|
| `builtin_interfaces` | ros2/rcl_interfaces | 2.0.2 | `msg/Duration.msg`, `msg/Time.msg` |
| `geometry_msgs` | ros2/common_interfaces | 5.3.6 | `msg/Point.msg`, `msg/Pose.msg`, `msg/PoseWithCovariance.msg`, `msg/Quaternion.msg`, `msg/Twist.msg`, `msg/TwistWithCovariance.msg`, `msg/Vector3.msg` |
| `nav_msgs` | ros2/common_interfaces | 5.3.6 | `msg/Odometry.msg` |
| `sensor_msgs` | ros2/common_interfaces | 5.3.6 | `msg/CompressedImage.msg`, `msg/JointState.msg` |
| `std_msgs` | ros2/common_interfaces | 5.3.6 | `msg/Bool.msg`, `msg/Empty.msg`, `msg/Header.msg`, `msg/String.msg` |
| `std_srvs` | ros2/common_interfaces | 5.3.6 | `srv/SetBool.srv`, `srv/Trigger.srv` |
| `trajectory_msgs` | ros2/common_interfaces | 5.3.6 | `msg/JointTrajectory.msg`, `msg/JointTrajectoryPoint.msg` |

Both upstream projects license these files under the Apache License, Version 2.0 (`LICENSE` in this
directory). The files carry no copyright header and the projects ship no `NOTICE` file. EduBotics has not
modified them: `native/tests/test_idl.py` holds each one equal, by its sha256, to the text the reference
image installs. The engine reads them to build its message classes (`edubotics_idl/build.py`); nothing is
generated from them into the repository.

The set is exactly the standard types the server package, the arm side and the web page use, plus the types
those contain. A type is added by copying its definition from the reference image, never by writing it.
