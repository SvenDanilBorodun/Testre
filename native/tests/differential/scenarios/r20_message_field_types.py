# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Scenario r20 (spec C, Appendix 1 R20; C4-03): message classes behave like the generated ones.

The same observations come from both sides: under REAL rclpy in the reference image (``--observe-reference``,
with rosbridge 2.4.2's converter) and under the engine (``native/tests/test_idl.py`` calls ``observe`` with
``edubotics_idl.convert`` and ``native/engine/compat_ros`` on the path). The message packages are the only ROS
names it imports; the types are the standard definitions of ``native/engine/edubotics_idl/std`` and every
``physical_ai_interfaces`` definition, read from the repository on both sides. Observed: per type its class
surface, defaults, ``repr``, ``==`` and ``hash``; the stored Python type after assigning a list, a tuple, a
numpy array or ``bytes`` (and more) to a field; what a misspelt or read-only attribute does; and rosbridge's
JSON conversion both ways, its refusals word for word. No timing is recorded.

Re-recording is one command and never pulls (the image must be local):

    python native/tests/differential/scenarios/r20_message_field_types.py --record <image by digest>

It writes ``native/tests/fixtures/rclpy_reference/r20_message_field_types.json`` with the image's id and
digests, its ROS package versions and a check that no later layer changed the ROS message packages.
"""

from __future__ import annotations

import argparse
import array
import copy
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import pickle
import re
import struct
import subprocess

import numpy

REPO = Path(__file__).resolve().parents[4]
STD = REPO / "native" / "engine" / "edubotics_idl" / "std"
FIXTURES = REPO / "native" / "tests" / "fixtures"
FIXTURE = FIXTURES / "rclpy_reference" / "r20_message_field_types.json"


def _sources():
    """``native/engine/edubotics_sources.py``, the table of repo paths, loaded by path (both sides)."""
    spec = importlib.util.spec_from_file_location(
        "edubotics_sources", REPO / "native" / "engine" / "edubotics_sources.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_SOURCES = _sources()
INTERFACES = Path(_SOURCES.abspath(_SOURCES.INTERFACES))
_CONSTANT = re.compile(r"[A-Z][A-Z0-9_]*")
_WALL_CLOCK_S = 1_000_000_000   # a stamp after 2001-09-09 is a reading of the wall clock


def type_keys() -> list[str]:
    """``pkg/kind/Name`` of every standard and interfaces definition in the repository."""
    keys = [f"{p.parent.parent.name}/{p.parent.name}/{p.stem}" for p in sorted(STD.glob("*/*/*.*"))]
    for kind in ("msg", "srv"):
        keys += [f"physical_ai_interfaces/{kind}/{p.stem}" for p in sorted((INTERFACES / kind).glob(f"*.{kind}"))]
    return keys


def load(key: str):
    package, kind, name = key.split("/")
    return getattr(importlib.import_module(f"{package}.{kind}"), name, None)


def describe(value):
    """``value`` as JSON: its exact Python type and contents (floats by ``repr``)."""
    kind = type(value)
    if hasattr(kind, "get_fields_and_field_types"):
        return {"message": f"{kind.__module__.split('.')[0]}/{kind.__name__}",
                "fields": {name: describe(getattr(value, name)) for name in kind.get_fields_and_field_types()}}
    if isinstance(value, array.array):
        return {"array.array": value.typecode, "items": [describe(item) for item in value]}
    if isinstance(value, numpy.ndarray):
        return {"numpy.ndarray": str(value.dtype), "shape": list(value.shape),
                "items": [describe(item) for item in value.tolist()]}
    if isinstance(value, numpy.generic):
        return {"numpy": kind.__name__, "value": describe(value.item())}
    if kind in (list, tuple):
        return {kind.__name__: [describe(item) for item in value]}
    if kind is dict:
        return {"dict": {key: describe(item) for key, item in value.items()}}
    if kind in (bytes, bytearray):
        return {kind.__name__: value.hex()}
    if kind is float:
        return {"float": repr(value)}
    if kind in (bool, int, str) or value is None:
        return {kind.__name__: value}
    return {"type": f"{kind.__module__}.{kind.__qualname__}"}


def attempt(action):
    """``{"value": …}`` of what ``action()`` answers, or ``{"raises": <exception class>, "text": …}``."""
    try:
        return {"value": describe(action())}
    except Exception as error:  # noqa: BLE001 — the exception IS the observation
        return {"raises": type(error).__name__, "text": str(error)}


def _module_holds(cls) -> bool:
    """rclpy's layout: ``<pkg>.<kind>._<snake_name>`` imports, is bound on ``<pkg>.<kind>`` and holds the class."""
    parent, _, own = cls.__module__.rpartition(".")
    module = importlib.import_module(cls.__module__)
    return getattr(module, cls.__name__) is cls and getattr(importlib.import_module(parent), own) is module


def _class(cls) -> dict:
    names = sorted(name for name in vars(cls) if _CONSTANT.fullmatch(name) and name != "SLOT_TYPES")
    instance = cls()
    return {
        "module": cls.__module__, "name": cls.__name__, "qualname": cls.__qualname__,
        "metaclass": type(cls).__name__,
        "slots": list(cls.__slots__),
        "fields": [[name, ros_type] for name, ros_type in cls.get_fields_and_field_types().items()],
        "public": sorted(name for name in dir(cls) if not name.startswith("_")),
        "constants": {name: describe(getattr(cls, name)) for name in names},
        "constants_on_instance": {name: describe(getattr(instance, name)) for name in names},
        "set_constant_on_class": {name: attempt(lambda name=name: setattr(cls, name, 0)) for name in names},
        "set_constant_on_instance": {name: attempt(lambda name=name: setattr(cls(), name, 0)) for name in names},
        "default": describe(instance),
        "repr": repr(instance),
        "eq_fresh": instance == cls(), "ne_fresh": instance != cls(), "eq_object": instance == object(),
        "hash": attempt(lambda: hash(instance)),
        "module_holds_class": attempt(lambda: _module_holds(cls)),
    }


def observe_types() -> dict:
    out = {}
    for key in type_keys():
        cls = load(key)
        if cls is None:
            out[key] = {"missing": True}
        elif key.split("/")[1] == "msg":
            out[key] = _class(cls)
        else:
            out[key] = {"module": cls.__module__, "name": cls.__name__, "qualname": cls.__qualname__,
                        "metaclass": type(cls).__name__,
                        "public": sorted(name for name in dir(cls) if not name.startswith("_")),
                        "instantiate": attempt(cls),
                        "module_holds_class": attempt(lambda: _module_holds(cls)),
                        "request": _class(cls.Request), "response": _class(cls.Response)}
    return out


NUMBERS = (1.0, 2.5, -3.25)
DOUBLES = {
    "list": lambda: list(NUMBERS),
    "tuple": lambda: tuple(NUMBERS),
    "numpy_float64": lambda: numpy.array(NUMBERS, dtype=numpy.float64),
    "numpy_float32": lambda: numpy.array(NUMBERS, dtype=numpy.float32),
    "bytes": lambda: struct.pack("<3d", *NUMBERS),
    "bytes_not_a_multiple_of_8": lambda: bytes(7),
    "int_list": lambda: [1, 2, 3],
    "array_d": lambda: array.array("d", NUMBERS),
    "array_f": lambda: array.array("f", NUMBERS),
    "numpy_scalar_items": lambda: [numpy.float64(1.5), numpy.float32(0.5)],
    "str_item": lambda: [1.0, "x"],
    "none": lambda: None,
}
BYTES = {
    "list": lambda: [1, 2, 255],
    "tuple": lambda: (1, 2, 255),
    "numpy_uint8": lambda: numpy.array([1, 2, 255], dtype=numpy.uint8),
    "numpy_float64": lambda: numpy.array([1.0, 2.0]),
    "bytes": lambda: bytes([1, 2, 255]),
    "bytearray": lambda: bytearray([1, 2, 255]),
    "out_of_range": lambda: [256],
    "str": lambda: "abc",
}
# (label, type, field, inputs): acceptance 4 first, then the other kinds of field the package and the arm side set.
ASSIGNMENTS = [
    *[(f"JointState.{f}", "sensor_msgs/msg/JointState", f, DOUBLES) for f in ("position", "velocity", "effort")],
    ("JointTrajectoryPoint.positions", "trajectory_msgs/msg/JointTrajectoryPoint", "positions", DOUBLES),
    ("CompressedImage.data", "sensor_msgs/msg/CompressedImage", "data", BYTES),
    ("JointState.name", "sensor_msgs/msg/JointState", "name", {
        "list": lambda: ["a", "b"], "tuple": lambda: ("a", "b"), "bytes": lambda: b"ab",
        "numpy_str": lambda: numpy.array(["a", "b"])}),
    ("SensorSnapshot.follower_joints", "physical_ai_interfaces/msg/SensorSnapshot", "follower_joints", {
        "list": lambda: [0.1, 2.0], "numpy_float64": lambda: numpy.array([0.1, 2.0]), "int_list": lambda: [1]}),
    ("SensorSnapshot.visible_apriltag_ids", "physical_ai_interfaces/msg/SensorSnapshot", "visible_apriltag_ids", {
        "list": lambda: [1, 2], "numpy_int64": lambda: numpy.array([1, 2], dtype=numpy.int64),
        "too_big": lambda: [2 ** 31], "float_item": lambda: [1.5]}),
    ("GetObjectCatalog_Response.object_height_m", "physical_ai_interfaces/srv/GetObjectCatalog.Response",
     "object_height_m", {"list": lambda: [0.1, 0.25], "tuple": lambda: (0.1, )}),
    ("PoseWithCovariance.covariance", "geometry_msgs/msg/PoseWithCovariance", "covariance", {
        "list_36": lambda: [float(i) for i in range(36)], "tuple_36": lambda: tuple(range(36)),
        "list_35": lambda: [0.0] * 35, "numpy_float32": lambda: numpy.ones(36, dtype=numpy.float32),
        "numpy_float64": lambda: numpy.arange(36.0)}),
    ("JointTrajectory.points", "trajectory_msgs/msg/JointTrajectory", "points", {
        "list": lambda: [load("trajectory_msgs/msg/JointTrajectoryPoint")(positions=[1.0])],
        "tuple": lambda: (load("trajectory_msgs/msg/JointTrajectoryPoint")(), )}),
    ("WorkflowStatus.active_detections", "physical_ai_interfaces/msg/WorkflowStatus", "active_detections", {
        "list": lambda: [load("physical_ai_interfaces/msg/Detection")(label="rot")]}),
    ("Vector3.x", "geometry_msgs/msg/Vector3", "x", {
        "int": lambda: 1, "numpy_float32": lambda: numpy.float32(0.5), "str": lambda: "1.5"}),
    ("Bool.data", "std_msgs/msg/Bool", "data", {"int": lambda: 1, "str": lambda: "yes"}),
    ("String.data", "std_msgs/msg/String", "data", {"bytes": lambda: b"x", "int": lambda: 5}),
    ("TaskInfo.fps", "physical_ai_interfaces/msg/TaskInfo", "fps", {"too_big": lambda: 300, "float": lambda: 2.5}),
    ("Detection.confidence", "physical_ai_interfaces/msg/Detection", "confidence", {
        "float": lambda: 0.1, "int": lambda: 1, "bool": lambda: True, "numpy_float32": lambda: numpy.float32(0.5)}),
    ("TaskInfo.warmup_time_s", "physical_ai_interfaces/msg/TaskInfo", "warmup_time_s", {
        "too_big": lambda: 1_000_000, "negative": lambda: -1, "float": lambda: 2.5,
        "numpy_int64": lambda: numpy.int64(5)}),
    ("WorkshopRecordControl_Response.sample_count", "physical_ai_interfaces/srv/WorkshopRecordControl.Response",
     "sample_count", {"too_big": lambda: 2 ** 32, "negative": lambda: -1, "numpy_uint32": lambda: numpy.uint32(7)}),
    ("Time.sec", "builtin_interfaces/msg/Time", "sec", {"float": lambda: 1.5}),
    ("Header.stamp", "std_msgs/msg/Header", "stamp", {"int": lambda: 5}),
]


def _message_type(key: str):
    key, _, part = key.partition(".")
    cls = load(key)
    return getattr(cls, part) if part else cls


def _assign(cls, field, make, through_init):
    def action():
        value = make()
        message = cls(**{field: value}) if through_init else cls()
        if not through_init:
            setattr(message, field, value)
        stored = getattr(message, field)
        out = {"stored": describe(stored), "is_input": stored is value}
        if not isinstance(stored, numpy.generic):   # numpy 2 writes a scalar's repr as np.float32(…)
            out["repr"] = repr(message)
        return out
    return action


def observe_assignments() -> dict:
    out = {}
    for label, key, field, inputs in ASSIGNMENTS:
        cls = _message_type(key)
        for name, make in inputs.items():
            out[f"{label} <- {name}"] = {
                "set": _attempt_raw(_assign(cls, field, make, False)),
                "init": _attempt_raw(_assign(cls, field, make, True)),
            }
    return out


def _attempt_raw(action):
    try:
        return action()
    except Exception as error:  # noqa: BLE001 — the exception IS the observation
        return {"raises": type(error).__name__, "text": str(error)}


def observe_attributes() -> dict:
    joint_state = load("sensor_msgs/msg/JointState")
    task_status = load("physical_ai_interfaces/msg/TaskStatus")
    task_info = load("physical_ai_interfaces/msg/TaskInfo")
    send_command = load("physical_ai_interfaces/srv/SendCommand")
    covariance = load("geometry_msgs/msg/PoseWithCovariance")

    def deepcopy():
        original = joint_state(position=[1.0], name=["a"])
        clone = copy.deepcopy(original)
        return {"equal": clone == original, "position_shared": clone.position is original.position,
                "name_shared": clone.name is original.name, "header_shared": clone.header is original.header}

    def covariance_one_element():
        changed = covariance()
        changed.covariance[3] = 1.0
        return changed == covariance()

    def fresh_defaults_shared():
        a, b = joint_state(), joint_state()
        return {"header": a.header is b.header, "name": a.name is b.name, "position": a.position is b.position}

    def fields_dict_is_a_copy():
        fields = joint_state.get_fields_and_field_types()
        fields.clear()
        return {"fresh": fields is not joint_state.get_fields_and_field_types(),
                "after_clear": len(joint_state.get_fields_and_field_types())}

    return {
        "set_misspelt": attempt(lambda: setattr(joint_state(), "positon", [1.0])),
        "get_misspelt": attempt(lambda: getattr(joint_state(), "positon")),
        "init_misspelt": attempt(lambda: joint_state(positon=[1.0])),
        "delete_field": attempt(lambda: delattr(joint_state(), "position")),
        "instance_dict": attempt(lambda: joint_state().__dict__),
        "check_fields_slot": attempt(lambda: joint_state()._check_fields),
        "hasattr_field": hasattr(task_status(), "robot_profile"),
        "hasattr_missing": hasattr(task_status(), "robot_profil"),
        "private_mode": attempt(lambda: task_info().private_mode),
        "private_mode_given_false": attempt(lambda: task_info(private_mode=False).private_mode),
        "nested_private_mode": attempt(lambda: send_command.Request().task_info.private_mode),
        "deepcopy": attempt(deepcopy),
        "eq_same_values": attempt(lambda: joint_state(position=[1.0]) == joint_state(position=(1.0, ))),
        "eq_list_vs_tuple_name": attempt(lambda: joint_state(name=["a"]) == joint_state(name=("a", ))),
        "eq_other_type": attempt(lambda: joint_state() == task_status()),
        "eq_covariance_one_element": attempt(covariance_one_element),
        "fresh_defaults_shared": attempt(fresh_defaults_shared),
        "fields_dict_is_a_copy": attempt(fields_dict_is_a_copy),
    }


def observe_pickle() -> dict:
    """A pickle round trip: a message, a nested message, a message list, a service request and response, and
    fixed arrays."""
    task_info = load("physical_ai_interfaces/msg/TaskInfo")
    point = load("trajectory_msgs/msg/JointTrajectoryPoint")
    cases = {
        "message": lambda: load("sensor_msgs/msg/JointState")(name=["a"], position=[1.0, 2.5]),
        "nested message": lambda: load("physical_ai_interfaces/msg/TaskStatus")(task_info=task_info(fps=30)),
        "message list": lambda: load("trajectory_msgs/msg/JointTrajectory")(points=[point(positions=[1.0])]),
        "service request": lambda: load("physical_ai_interfaces/srv/SendCommand").Request(
            command=1, task_info=task_info(private_mode=False)),
        "service response": lambda: load("physical_ai_interfaces/srv/GetObjectCatalog").Response(
            type_names=["a"], object_height_m=[0.1]),
        "fixed arrays": lambda: load("nav_msgs/msg/Odometry")(),
    }

    def round_trip(make):
        original = make()
        restored = pickle.loads(pickle.dumps(original))
        return {"equal": restored == original, "same_type": type(restored) is type(original),
                "restored": restored}
    return {label: attempt(lambda make=make: round_trip(make)) for label, make in cases.items()}


def _mask_wall_clock(described):
    """A ``builtin_interfaces/Time`` stamped from the wall clock is replaced by ``{"now": true}``."""
    if isinstance(described, dict):
        sec = described.get("fields", {}).get("sec", {}).get("int") if described.get("message") else None
        if described.get("message") == "builtin_interfaces/Time" and sec is not None and sec > _WALL_CLOCK_S:
            return {"message": "builtin_interfaces/Time", "now": True}
        return {key: _mask_wall_clock(value) for key, value in described.items()}
    if isinstance(described, list):
        return [_mask_wall_clock(value) for value in described]
    return described


# (label, type, the JSON a client sends): A5 rows 2-4, rows 17 and 20, and every path of the conversion.
POPULATE = [
    ("row 3: string for a bool", "std_srvs/srv/SetBool.Request", '{"data": "yes"}'),
    ("row 4: unknown field", "std_srvs/srv/SetBool.Request", '{"data": true, "extra": 1}'),
    ("row 4: unknown field first", "std_srvs/srv/SetBool.Request", '{"extra": 1, "data": "yes"}'),
    ("null for a bool", "std_srvs/srv/SetBool.Request", '{"data": null}'),
    ("list for a bool", "std_srvs/srv/SetBool.Request", '{"data": [true]}'),
    ("int for a bool", "std_srvs/srv/SetBool.Request", '{"data": 1}'),
    ("row 2: task info from empty", "physical_ai_interfaces/msg/TaskInfo", "{}"),
    ("float for a uint8", "physical_ai_interfaces/msg/TaskInfo", '{"fps": 1.5}'),
    ("bool for a uint8", "physical_ai_interfaces/msg/TaskInfo", '{"fps": true}'),
    ("uint8 out of range", "physical_ai_interfaces/msg/TaskInfo", '{"fps": 300}'),
    ("int for a uint16", "physical_ai_interfaces/msg/TaskInfo", '{"warmup_time_s": 5}'),
    ("string list", "physical_ai_interfaces/msg/TaskInfo", '{"tags": ["a", "b"]}'),
    ("int in a string list", "physical_ai_interfaces/msg/TaskInfo", '{"task_instruction": ["x", 2]}'),
    ("int for a float32", "physical_ai_interfaces/srv/WorkshopJog.Request", '{"delta": 1}'),
    ("bool for a float32", "physical_ai_interfaces/srv/WorkshopJog.Request", '{"delta": true}'),
    ("string for a float32", "physical_ai_interfaces/srv/WorkshopJog.Request", '{"delta": "1"}'),
    ("float for an int32", "physical_ai_interfaces/srv/WorkshopJog.Request", '{"index": 1.0}'),
    ("nested fields", "physical_ai_interfaces/srv/SendCommand.Request",
     '{"command": 1, "task_info": {"fps": 30, "private_mode": false, "tags": ["t"]}}'),
    ("nested unknown field", "physical_ai_interfaces/srv/SendCommand.Request", '{"task_info": {"nope": 1}}'),
    ("nested wrong type", "physical_ai_interfaces/srv/SendCommand.Request", '{"task_info": {"fps": "x"}}'),
    ("int for a nested message", "physical_ai_interfaces/srv/SendCommand.Request", '{"task_info": 5}'),
    ("string for a string list", "physical_ai_interfaces/srv/WorkflowSetBreakpoints.Request", '{"block_ids": "abc"}'),
    ("dict for a string list", "physical_ai_interfaces/srv/WorkflowSetBreakpoints.Request", '{"block_ids": {}}'),
    ("float64 list with ints", "sensor_msgs/msg/JointState", '{"position": [1, 2.5]}'),
    ("string in a float64 list", "sensor_msgs/msg/JointState", '{"position": ["a"]}'),
    ("null in a float64 list", "sensor_msgs/msg/JointState", '{"position": [null]}'),
    ("empty float64 list", "sensor_msgs/msg/JointState", '{"position": []}'),
    ("header given", "sensor_msgs/msg/JointState", '{"header": {"frame_id": "f"}}'),
    ("header with stamp", "sensor_msgs/msg/JointState", '{"header": {"stamp": {"sec": 3, "nanosec": 4}}}'),
    ("float32 list", "physical_ai_interfaces/msg/SensorSnapshot", '{"follower_joints": [0.1, 1]}'),
    ("int32 list with a float", "physical_ai_interfaces/msg/SensorSnapshot", '{"visible_apriltag_ids": [1.5]}'),
    ("int32 list too big", "physical_ai_interfaces/msg/SensorSnapshot", '{"visible_apriltag_ids": [2147483648]}'),
    ("row 20: base64 bytes", "sensor_msgs/msg/CompressedImage", '{"data": "AQL/"}'),
    ("byte list", "sensor_msgs/msg/CompressedImage", '{"data": [1, 2, 3]}'),
    ("byte out of range", "sensor_msgs/msg/CompressedImage", '{"data": [256]}'),
    ("int for bytes", "sensor_msgs/msg/CompressedImage", '{"data": 5}'),
    ("dict for bytes", "sensor_msgs/msg/CompressedImage", '{"data": {}}'),
    ("bad base64 padding", "sensor_msgs/msg/CompressedImage", '{"data": "AQ"}'),
    ("non-alphabet base64", "sensor_msgs/msg/CompressedImage", '{"data": "!!"}'),
    ("url-safe base64 characters", "sensor_msgs/msg/CompressedImage", '{"data": "AQL_"}'),
    ("only url-safe base64 characters", "sensor_msgs/msg/CompressedImage", '{"data": "-_-_"}'),
    ("duration", "trajectory_msgs/msg/JointTrajectoryPoint", '{"time_from_start": {"sec": 1, "nanosec": 5}}'),
    ("duration ros1 keys", "trajectory_msgs/msg/JointTrajectoryPoint", '{"time_from_start": {"secs": 2, "nsecs": 6}}'),
    ("duration unknown key", "trajectory_msgs/msg/JointTrajectoryPoint", '{"time_from_start": {"x": 1}}'),
    ("duration string sec", "trajectory_msgs/msg/JointTrajectoryPoint", '{"time_from_start": {"sec": "x"}}'),
    ("duration now", "trajectory_msgs/msg/JointTrajectoryPoint", '{"time_from_start": "now"}'),
    ("duration int", "trajectory_msgs/msg/JointTrajectoryPoint", '{"time_from_start": 5}'),
    ("time now", "std_msgs/msg/Header", '{"stamp": "now"}'),
    ("header from empty", "std_msgs/msg/Header", "{}"),
    ("message list", "trajectory_msgs/msg/JointTrajectory", '{"points": [{"positions": [1, 2]}, {}]}'),
    ("int in a message list", "trajectory_msgs/msg/JointTrajectory", '{"points": [5]}'),
    ("detection list", "physical_ai_interfaces/msg/WorkflowStatus",
     '{"active_detections": [{"label": "rot", "confidence": 1}]}'),
    ("fixed array", "geometry_msgs/msg/PoseWithCovariance", '{"covariance": [1, 2]}'),
    ("fixed array full", "geometry_msgs/msg/PoseWithCovariance", '{"covariance": ' + json.dumps(list(range(36))) + "}"),
    ("quaternion default", "geometry_msgs/msg/Pose", '{"orientation": {"x": 1}}'),
    ("list for the root", "std_srvs/srv/SetBool.Request", "[true]"),
    ("string for the root", "std_srvs/srv/SetBool.Request", '"x"'),
]


def _extract_cases() -> dict:
    joint_state = load("sensor_msgs/msg/JointState")
    image = load("sensor_msgs/msg/CompressedImage")
    vector = load("geometry_msgs/msg/Vector3")
    covariance = load("geometry_msgs/msg/PoseWithCovariance")
    task_info = load("physical_ai_interfaces/msg/TaskInfo")
    nan, inf = float("nan"), float("inf")
    special = covariance()
    special.covariance[0] = nan
    return {
        "row 17: NaN and infinity in a float64 list": lambda: joint_state(position=[1.0, nan, -inf]),
        "row 17: NaN in a fixed array": lambda: special,
        "NaN in a float scalar": lambda: vector(x=nan),
        "int in a float field": lambda: vector(x=1),
        "numpy float32 in a float field": lambda: vector(x=numpy.float32(0.5)),
        "numpy float64 in a float field": lambda: vector(x=numpy.float64(0.5)),
        "bytes as image data": lambda: image(data=b"\x01\x02\xff", format="jpeg"),
        "tuple in a string list": lambda: task_info(tags=("a", "b")),
        "int in a string field": lambda: task_info(task_name=5),
        "string list with an int": lambda: task_info(tags=["a", 2]),
        "string list with a None": lambda: task_info(tags=["a", None]),
    }


def observe_conversion(convert) -> dict:
    """rosbridge's JSON conversion through ``convert`` (``populate_instance``, ``extract_values``)."""
    from_empty, to_json = {}, {}
    for key in type_keys():
        cls = load(key)
        if cls is None:
            continue
        classes = {key: cls} if key.split("/")[1] == "msg" else {
            f"{key}.Request": cls.Request, f"{key}.Response": cls.Response}
        for label, message in classes.items():
            from_empty[label] = _mask_wall_clock(
                attempt(lambda message=message: convert.populate_instance({}, message())))
            to_json[label] = attempt(lambda message=message: convert.extract_values(message()))
    populate = {}
    for label, key, text in POPULATE:
        cls = _message_type(key)
        populate[label] = _mask_wall_clock(attempt(lambda cls=cls, text=text: convert.populate_instance(
            json.loads(text), cls())))
    joint_state = load("sensor_msgs/msg/JointState")
    populate["into a filled message"] = attempt(lambda: convert.populate_instance(
        {"position": [1.0], "name": ["n"]}, joint_state(position=[5.0, 6.0], name=["a", "b"])))
    task_info = load("physical_ai_interfaces/msg/TaskInfo")
    populate["a list into a string field holding a list"] = attempt(lambda: convert.populate_instance(
        {"task_name": ["x"]}, task_info(task_name=["a"])))
    extract = {label: attempt(lambda make=make: convert.extract_values(make()))
               for label, make in _extract_cases().items()}
    return {"from_empty": from_empty, "to_json": to_json, "populate": populate, "extract": extract}


def observe(convert) -> dict:
    return {"types": observe_types(), "assignments": observe_assignments(), "attributes": observe_attributes(),
            "pickle": observe_pickle(), "conversion": observe_conversion(convert)}


# The ROS packages whose files decide a message class's behaviour, and rosbridge's converter.
ROS_PACKAGES = ("ros-jazzy-rclpy", "ros-jazzy-rcl", "ros-jazzy-rosidl-generator-py", "ros-jazzy-rosidl-parser",
                "ros-jazzy-rosidl-adapter", "ros-jazzy-rosidl-pycommon", "ros-jazzy-builtin-interfaces",
                "ros-jazzy-std-msgs", "ros-jazzy-std-srvs", "ros-jazzy-sensor-msgs", "ros-jazzy-trajectory-msgs",
                "ros-jazzy-geometry-msgs", "ros-jazzy-nav-msgs", "ros-jazzy-rosbridge-library")


def provenance() -> dict:
    """In the reference image: package versions, ``dpkg --verify`` and no ROS upgrade after the base."""
    import os
    import platform
    from ament_index_python.packages import get_package_share_directory
    from rosidl_generator_py.generate_py_impl import SPECIAL_NESTED_BASIC_TYPES

    def run(*command):
        return subprocess.run(command, capture_output=True, text=True, check=False)

    versions = run("dpkg-query", "-W", "-f", "${Package} ${Version}\\n", *ROS_PACKAGES).stdout.splitlines()
    verify = run("dpkg", "--verify", *ROS_PACKAGES)
    history = Path("/var/log/apt/history.log")
    upgrades = [line for line in history.read_text(encoding="utf-8").splitlines()
                if line.startswith(("Upgrade:", "Downgrade:", "Remove:", "Purge:")) and "ros-jazzy-" in line]
    definitions = {}
    for key in type_keys():
        package, kind, name = key.split("/")
        path = Path(get_package_share_directory(package)) / kind / f"{name}.{kind}"
        if path.is_file():
            definitions[key] = hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    return {
        "ros_packages": versions,
        "dpkg_verify": {"exit": verify.returncode, "lines": verify.stdout.splitlines()},
        "apt_ros_package_changes": upgrades,
        "python": platform.python_version(),
        "numpy": numpy.__version__,
        "ROS_PYTHON_CHECK_FIELDS": os.environ.get("ROS_PYTHON_CHECK_FIELDS"),
        "special_nested_basic_types": SPECIAL_NESTED_BASIC_TYPES,
        "definitions_sha256": definitions,
    }


def _observe_reference() -> None:
    from rosbridge_library.internal import message_conversion
    message_conversion.configure()
    print(json.dumps({"provenance": provenance(), "observations": observe(message_conversion)}))


def dirty_outside_fixtures(repo: Path) -> list[str]:
    """What ``git status`` reports changed or untracked in ``repo`` outside ``native/tests/fixtures/``."""
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=repo,
                            capture_output=True, text=True, check=True)
    fixtures = FIXTURES.relative_to(REPO).as_posix() + "/"
    return sorted(line[3:] for line in status.stdout.splitlines() if not line[3:].startswith(fixtures))


def record(image: str, out: Path, require_clean: bool = True) -> None:
    """Run the scenario in the local ``image`` (never pulled) and write the fixture, from committed code only
    (Appendix 1 A6: the tree may differ from its commit in the fixtures alone). ``require_clean=False`` (the
    reference re-check, which writes to a temporary directory) skips that check and so never asks git."""
    if require_clean:
        dirty = dirty_outside_fixtures(REPO)
        if dirty:
            raise SystemExit("commit first: the tree differs outside the fixtures in " + ", ".join(dirty))
    inspected = subprocess.run(["docker", "image", "inspect", image], capture_output=True, text=True, check=False)
    if inspected.returncode != 0:
        raise SystemExit(f"{image} is not a local image: this recorder never pulls ({inspected.stderr.strip()})")
    meta = json.loads(inspected.stdout)[0]
    script = "/repo/" + Path(__file__).resolve().relative_to(REPO).as_posix()
    command = ["docker", "run", "--rm", "--pull", "never", "--platform", "linux/amd64", "--network", "none",
               "-v", f"{REPO}:/repo:ro", "--entrypoint", "/bin/bash", image, "-c",
               'source /opt/ros/jazzy/setup.bash && source "$COLCON_WS/install/setup.bash" && '
               f"exec python3 {script} --observe-reference"]
    result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=1800)
    if result.returncode != 0:
        raise SystemExit(f"the scenario failed in {image}:\n{result.stderr[-4000:]}")
    fixture = {
        "scenario": "r20_message_field_types",
        "image": {"ref": image, "id": meta["Id"], "repo_digests": meta.get("RepoDigests", []),
                  "architecture": meta.get("Architecture"), "created": meta.get("Created")},
        "recorded_by": f"python {Path(__file__).resolve().relative_to(REPO).as_posix()} --record {image}",
        **json.loads(result.stdout),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--record", metavar="IMAGE", help="record the fixture from this local reference image")
    group.add_argument("--observe-reference", action="store_true", help="(inside the image) print the observations")
    parser.add_argument("--out", type=Path, default=FIXTURE)
    args = parser.parse_args()
    if args.observe_reference:
        _observe_reference()
    else:
        record(args.record, args.out)


if __name__ == "__main__":
    main()
