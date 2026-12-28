# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Messages built from the IDL text at import (spec C, C4-03).

* Acceptance 1: every ``physical_ai_interfaces`` definition and every standard type builds from ``{}``; the
  standard set is exactly what the server package, the arm side (``edubotics_sources.py``) and React's wire
  name, with what those types nest, and at least Appendix 1 A1's list.
* Acceptance 2: ``TaskInfo().private_mode is True``.
* Acceptance 3: the wire constants equal what ``.github/scripts/enum_parity.py`` reads from the text.
* Acceptances 4-6 and the class surface: scenario r20 (``differential/scenarios/r20_message_field_types.py``)
  run under the engine equals the recording from real rclpy 7.1.4 / rosbridge 2.4.2 in the reference image,
  up to the named differences below; rows 3 and 4 of Appendix 1 A5 are also asserted word for word.
* The parser reads the repository's grammar as ``rosidl_adapter`` does and refuses the rest by name.

Tests that build a numpy-backed type or convert JSON need the native stack (numpy); the parser, the
registry and the plain classes are ``depsfree``.
"""

from __future__ import annotations

import array
import ast
import ctypes
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "protocol"))
sys.path.insert(0, str(REPO / "native" / "engine"))
from edubotics_idl import build, parser  # noqa: E402
from edubotics_idl.parser import IdlError  # noqa: E402
import edubotics_sources  # noqa: E402  (the arm-side files the native packages import)
import reference_paths  # noqa: E402  (the one place naming the server package)

ENGINE = REPO / "native" / "engine"
COMPAT = ENGINE / "compat_ros"
SCENARIOS = REPO / "native" / "tests" / "differential" / "scenarios"
FIXTURE = REPO / "native" / "tests" / "fixtures" / "rclpy_reference" / "r20_message_field_types.json"
ENUM_PARITY = REPO / ".github" / "scripts" / "enum_parity.py"
REACT_SRC = REPO / "physical_ai_tools" / "physical_ai_manager" / "src"
SHIM_PACKAGES = ("builtin_interfaces", "geometry_msgs", "nav_msgs", "physical_ai_interfaces", "sensor_msgs",
                 "std_msgs", "std_srvs", "trajectory_msgs")
# Appendix 1 A1 rule 2: the standard types the shim serves at least (Time: what Clock.now().to_msg() answers).
A1_TYPES = {
    "std_msgs/msg/Empty", "std_msgs/msg/String", "std_msgs/msg/Bool", "std_srvs/srv/Trigger", "std_srvs/srv/SetBool",
    "sensor_msgs/msg/CompressedImage", "sensor_msgs/msg/JointState", "trajectory_msgs/msg/JointTrajectory",
    "trajectory_msgs/msg/JointTrajectoryPoint", "builtin_interfaces/msg/Duration", "builtin_interfaces/msg/Time",
    "geometry_msgs/msg/Twist", "nav_msgs/msg/Odometry",
}
# Named differences from the reference; every entry must still be needed.
REFERENCE_ONLY_PUBLIC = {
    "SLOT_TYPES": "rosidl_parser objects; no caller in the server package, the arm side or the engine",
    "Event": "a service's introspection message (service_msgs); no caller either",
}
# A message CPython words differently on the engine's 3.13 than on the reference's 3.12: path -> 3.13's text.
CPYTHON_TEXTS = {
    ("attributes", "set_misspelt"):
        "'JointState' object has no attribute 'positon' and no __dict__ for setting new attributes",
}
# An overflow CPython's array module words by the width of C long (Modules/arraymodule.c, Python/getargs.c,
# Objects/longobject.c): a b, B, h, H or i item is converted through C long and an I item through C unsigned long
# before the type's own range check. A value that fits a 64-bit long but not a 32-bit one therefore reads the type's
# own text on the reference's Linux build (LP64) and "Python int too large to convert to C long" (or "... C unsigned
# long") on Windows (LLP64); every other value reads the same on both. The array is built by CPython, not by rosidl,
# so real rclpy on Windows words it the same way. EVERY OverflowError the reference records is classified here by its
# type code and value (test_every_recorded_overflow_is_classified_by_width): C_LONG_TEXTS holds the width-dependent
# ones, whose engine text where the long is 32 bits wide is this interpreter's own for that value; OVERFLOW_ANY_WIDTH
# the rest, which match word for word everywhere.
C_LONG_TEXTS = {
    ("assignments", "SensorSnapshot.visible_apriltag_ids <- too_big", "init"): ("i", 2 ** 31),
    ("assignments", "SensorSnapshot.visible_apriltag_ids <- too_big", "set"): ("i", 2 ** 31),
    ("conversion", "populate", "int32 list too big"): ("i", 2 ** 31),
}
OVERFLOW_ANY_WIDTH = {
    ("assignments", "CompressedImage.data <- out_of_range", "init"): ("B", 256),
    ("assignments", "CompressedImage.data <- out_of_range", "set"): ("B", 256),
    ("conversion", "populate", "byte out of range"): ("B", 256),
}
LONG_IS_32_BITS = ctypes.sizeof(ctypes.c_long) == 4
# Definitions whose text moved on after the reference image was built: type key -> why.
CHANGED_SINCE_REFERENCE = {
    "physical_ai_interfaces/srv/StartCloudInference": "the robot a model was trained for (C5-07)"}
# Appendix 1 A6's reference image by digest, one line for every recording (C4-04's record_reference.sh records r20 too).
CANONICAL_REFERENCE = (SCENARIOS.parent / "REFERENCE_IMAGE").read_text(encoding="utf-8").strip()
CHILD_TIMEOUT_S = 120   # a child measured 0.1 s on a workstation: far above twice any runner's worst case
BUILD_DELAY_S = 0.2     # far longer than eight threads take to leave a barrier, even on a loaded runner


@pytest.fixture(scope="module")
def convert():
    from edubotics_idl import convert as module   # imports numpy: the native stack
    return module


def _definition_keys() -> list[str]:
    return [f"{package}/{kind}/{name}" for package in build.REGISTRY.packages()
            for kind in build.REGISTRY.kinds(package) for name in build.REGISTRY.names(package, kind)]


def _definition_path(key: str) -> Path:
    return build.REGISTRY.definition(*key.split("/"))


def _spec(key: str):
    package, kind, name = key.split("/")
    text = _definition_path(key).read_text(encoding="utf-8")
    if kind == "msg":
        return [parser.parse_message(package, name, text)]
    service = parser.parse_service(package, name, text)
    return [service.request, service.response]


@pytest.mark.stack
def test_every_type_builds_from_empty(convert):
    built = 0
    for package in build.REGISTRY.packages():
        for kind in build.REGISTRY.kinds(package):
            for name, cls in build.REGISTRY.interfaces(package, kind).items():
                classes = (cls,) if kind == "msg" else (cls.Request, cls.Response)
                for message in classes:
                    filled = convert.populate_instance({}, message())
                    if convert.type_name(filled) == "std_msgs/Header":   # rosbridge stamps a Header it fills
                        assert filled.stamp.sec > 0
                        filled.stamp = message().stamp
                    assert filled == message(), (package, name)
                    built += 1
    assert built == sum(len(_spec(key)) for key in _definition_keys())
    assert built > len(_definition_keys()) > len(A1_TYPES)


@pytest.mark.depsfree
def test_the_engine_builds_what_colcon_builds():
    cmake = (build.INTERFACES_DIR / "CMakeLists.txt").read_text(encoding="utf-8")
    listed = sorted(re.findall(r'"((?:msg|srv)/\w+\.(?:msg|srv))"', cmake))
    on_disk = sorted(p.relative_to(build.INTERFACES_DIR).as_posix() for kind in ("msg", "srv")
                     for p in (build.INTERFACES_DIR / kind).glob(f"*.{kind}"))
    assert listed and listed == on_disk


@pytest.mark.depsfree
def test_the_interfaces_directory_comes_from_the_sources_table():
    """C7-06's move and the packaging change ``edubotics_sources.py`` alone (its docstring's rule)."""
    assert build.INTERFACES_DIR == Path(edubotics_sources.abspath(edubotics_sources.INTERFACES))
    assert (build.INTERFACES_DIR / "CMakeLists.txt").is_file()
    for module in (ENGINE / "edubotics_idl").glob("*.py"):
        assert "physical_ai_tools" not in module.read_text(encoding="utf-8"), module.name


def _imported_types() -> set[str]:
    """``pkg/kind/Name`` the server package and the arm side import from a shim package."""
    files = list(Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE)).rglob("*.py"))
    files += [Path(edubotics_sources.abspath(rel)) for rel in edubotics_sources.ARM_CONTAINER_FILES.values()]
    found = set()
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module:
                parts = node.module.split(".")
                if len(parts) == 2 and parts[0] in SHIM_PACKAGES and parts[1] in ("msg", "srv"):
                    found |= {f"{node.module.replace('.', '/')}/{alias.name}" for alias in node.names}
    return found


def _react_types() -> set[str]:
    """``pkg/kind/Name`` React names on the wire (``pkg/msg/Name`` or the old ``pkg/Name`` spelling)."""
    pattern = re.compile(r"""['"`]([a-z_]+)/(?:(msg|srv)/)?([A-Z][A-Za-z0-9]*)['"`]""")
    found = set()
    for path in REACT_SRC.rglob("*"):
        if path.suffix in (".js", ".jsx") and "__tests__" not in path.parts and ".test." not in path.name:
            for package, kind, name in pattern.findall(path.read_text(encoding="utf-8")):
                if package in SHIM_PACKAGES:
                    found.add(f"{package}/{kind or 'msg'}/{name}")
    return found


def _nested_closure(keys: set[str]) -> set[str]:
    closure, todo = set(), list(keys)
    while todo:
        key = todo.pop()
        if key in closure:
            continue
        closure.add(key)
        for spec in _spec(key):
            todo += [f"{f.type.base.split('/')[0]}/msg/{f.type.base.split('/')[1]}" for f in spec.fields
                     if f.type.is_message]
    return closure


@pytest.mark.depsfree
def test_the_standard_set_is_what_the_code_names_and_what_it_nests():
    served = set(_definition_keys())
    imported, react = _imported_types(), _react_types()
    assert "sensor_msgs/msg/JointState" in imported and "std_srvs/srv/Trigger" in react   # the scans see the tree
    assert imported | react | A1_TYPES <= served
    interfaces = {key for key in served if key.startswith("physical_ai_interfaces/")}
    assert served - interfaces == _nested_closure(imported | react | A1_TYPES | interfaces) - interfaces


@pytest.mark.depsfree
def test_every_standard_definition_is_the_reference_text():
    recorded = json.loads(FIXTURE.read_text(encoding="utf-8"))["provenance"]["definitions_sha256"]
    differing = {}
    for key in _definition_keys():
        digest = hashlib.sha256(_definition_path(key).read_text(encoding="utf-8").encode("utf-8")).hexdigest()
        if recorded.get(key) != digest:
            differing[key] = digest
    assert set(differing) == set(CHANGED_SINCE_REFERENCE), differing
    assert not {k for k in differing if not k.startswith("physical_ai_interfaces/")}, "std/ is a verbatim copy"


@pytest.mark.depsfree
def test_the_reference_recording_is_clean():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    provenance = fixture["provenance"]
    assert fixture["image"]["architecture"] == "amd64"
    assert fixture["image"]["ref"] == CANONICAL_REFERENCE and CANONICAL_REFERENCE in fixture["image"]["repo_digests"]
    assert "ros-jazzy-rclpy 7.1.4-1noble.20250623.172252" in provenance["ros_packages"]
    assert provenance["dpkg_verify"] == {"exit": 0, "lines": []}, "a later layer changed a ROS message package"
    assert provenance["apt_ros_package_changes"] == []
    assert provenance["ROS_PYTHON_CHECK_FIELDS"] is None


@pytest.mark.depsfree
def test_task_info_private_mode_defaults_to_true():
    task_info = build.REGISTRY.message("physical_ai_interfaces", "TaskInfo")
    assert task_info().private_mode is True
    assert task_info.PRIVATE_MODE__DEFAULT is True
    assert task_info(private_mode=False).private_mode is False
    for service in ("SendCommand", "StartCloudInference"):
        assert build.REGISTRY.service("physical_ai_interfaces", service).Request().task_info.private_mode is True


def _enum_parity():
    spec = importlib.util.spec_from_file_location("enum_parity", ENUM_PARITY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _constants(cls) -> dict:
    return {name: value for name, value in vars(cls).items() if re.fullmatch(r"[A-Z][A-Z0-9_]*", name)
            and not name.endswith("__DEFAULT")}


@pytest.mark.depsfree
def test_the_wire_constants_equal_what_enum_parity_reads():
    enum_parity = _enum_parity()
    command = build.REGISTRY.service("physical_ai_interfaces", "SendCommand").Request
    status = build.REGISTRY.message("physical_ai_interfaces", "TaskStatus")
    for cls, path in ((command, enum_parity.SRV), (status, enum_parity.MSG)):
        read = enum_parity.parse_ros_constants(path)
        assert len(read) >= 11 and _constants(cls) == read
        assert {name: getattr(cls, name) for name in read} == read
        assert {name: getattr(cls(), name) for name in read} == read
        with pytest.raises(AttributeError):
            setattr(cls, next(iter(read)), 99)


@pytest.mark.depsfree
def test_a_misspelt_field_raises_like_rclpy():
    joint_state = build.REGISTRY.message("sensor_msgs", "JointState")
    task_status = build.REGISTRY.message("physical_ai_interfaces", "TaskStatus")
    message = joint_state()
    with pytest.raises(AttributeError):
        message.positon = [1.0]
    with pytest.raises(AttributeError):
        message.positon   # noqa: B018
    with pytest.raises(AttributeError):
        task_status().READY = 3
    assert joint_state(positon=[1.0]).position.tolist() == []   # rclpy ignores an unknown keyword too
    assert hasattr(task_status(), "capabilities_json") and not hasattr(task_status(), "capabilities")


@pytest.mark.depsfree
def test_setter_checks_are_refused_not_ignored():
    joint_state = build.REGISTRY.message("sensor_msgs", "JointState")
    with pytest.raises(NotImplementedError, match="check_fields"):
        joint_state(check_fields=True)
    assert joint_state(check_fields=False)._check_fields is False


@pytest.mark.stack
def test_json_refusals_carry_rosbridges_texts(convert):
    set_bool = build.REGISTRY.service("std_srvs", "SetBool").Request
    with pytest.raises(convert.FieldTypeMismatchException) as row_3:
        convert.populate_instance({"data": "yes"}, set_bool())
    assert str(row_3.value) == (
        "std_srvs/SetBool_Request message requires a boolean for field data, but got a <class 'str'>")
    with pytest.raises(convert.NonexistentFieldException) as row_4:
        convert.populate_instance({"data": True, "extra": 1}, set_bool())
    assert str(row_4.value) == "Message type std_srvs/SetBool_Request does not have a field extra"


GRAMMAR = """\
# a comment line
uint8 READY = 0
uint8 BUSY=7          # a trailing comment
uint8 TOP = 255
int8 LOW = -128
bool ON = 1
bool OFF = FALSE
uint16 HEX = 0x10
int32\tx
float32[] samples     # unbounded
float64[36] grid
string[]  names
bool flag true
float64 w 1
float32 wild nan
float64 far -inf
Inner inner
std_msgs/Header header
Inner[] inners
   # an indented comment
"""


@pytest.mark.depsfree
def test_the_parser_reads_the_grammar_the_repo_uses():
    spec = parser.parse_message("pkg_a", "Thing", GRAMMAR)
    assert [(c.name, c.type, c.value) for c in spec.constants] == [
        ("READY", "uint8", 0), ("BUSY", "uint8", 7), ("TOP", "uint8", 255), ("LOW", "int8", -128),
        ("ON", "boolean", True), ("OFF", "boolean", False), ("HEX", "uint16", 16)]
    assert [(f.name, f.type.rosidl(), f.has_default, f.default) for f in spec.fields] == [
        ("x", "int32", False, None),
        ("samples", "sequence<float>", False, None),
        ("grid", "double[36]", False, None),
        ("names", "sequence<string>", False, None),
        ("flag", "boolean", True, True),
        ("w", "double", True, 1.0),
        ("wild", "float", True, spec.fields[6].default),
        ("far", "double", True, float("-inf")),
        ("inner", "pkg_a/Inner", False, None),
        ("header", "std_msgs/Header", False, None),
        ("inners", "sequence<pkg_a/Inner>", False, None),
    ]
    assert type(spec.fields[5].default) is float and math.isnan(spec.fields[6].default)
    service = parser.parse_service("pkg_a", "Do", "int32 a\n---\nbool ok\n")
    assert (service.request.name, service.response.name) == ("Do_Request", "Do_Response")
    assert [f.name for f in service.request.fields] == ["a"] and [f.name for f in service.response.fields] == ["ok"]
    assert parser.parse_message("pkg_a", "Empty", "").fields == ()


@pytest.mark.depsfree
@pytest.mark.parametrize("text, refusal", [
    ("  int32 x", "first column"),
    ("int32", "names no field"),
    ("int32 Bad", "not a valid field name"),
    ("int32 double__under", "not a valid field name"),
    ("uint8 lower = 1", "not a valid constant name"),
    ("uint8 BIG = 256", "outside uint8's range"),
    ("int8 LOW = -129", "outside int8's range"),
    ("bool flag maybe", "not a bool"),
    ("float64 w x", "not a floating point number"),
    ("int32 a\nint32 a", "duplicate field names a"),
    ("uint8 A = 1\nuint8 A = 2", "duplicate constant names A"),
    ("string<=5 s", "bounded strings"),
    ("int32[<=3] s", "bounded sequences"),
    ("wstring s", "'wstring' is not served"),
    ("byte b", "'byte' is not served"),
    ("char c", "'char' is not served"),
    ("string s 'x'", "string defaults are not served"),
    ("string S = x", "string constants are not served"),
    ("int32[] s [1]", "scalar primitive only"),
    ("string[3] s", "numeric types only"),
    ("int32[0] s", "no valid array size"),
    ("Inner X = 1", "must be a primitive"),
    ("bad/Name/x y", "is not a type"),
    ("pkg/lower y", "is not a type"),
])
def test_the_parser_refuses_by_name(text, refusal):
    with pytest.raises(IdlError, match=re.escape(refusal)):
        parser.parse_message("pkg_a", "Thing", text)


@pytest.mark.depsfree
@pytest.mark.parametrize("text, refusal", [
    ("int32 a\n", "exactly one '---' line, found 0"),
    ("int32 a\n---\nint32 b\n---\n", "exactly one '---' line, found 2"),
    ("int32 a\n--- \nint32 b\n", "exactly one '---' line, found 0"),
])
def test_a_service_needs_exactly_one_separator(text, refusal):
    with pytest.raises(IdlError, match=re.escape(refusal)):
        parser.parse_service("pkg_a", "Do", text)


@pytest.mark.depsfree
def test_names_are_checked_like_rosidl():
    with pytest.raises(IdlError, match="not a valid message name"):
        parser.parse_message("pkg_a", "thing", "int32 x")
    with pytest.raises(IdlError, match="not a valid package name"):
        parser.parse_message("Pkg", "Thing", "int32 x")
    assert parser.parse_message("pkg_a", "Do_Request", "int32 x").name == "Do_Request"


@pytest.mark.depsfree
def test_the_registry_refuses_a_missing_nested_type(tmp_path):
    (tmp_path / "msg").mkdir()
    (tmp_path / "msg" / "Outer.msg").write_text("Missing inner\n", encoding="utf-8")
    registry = build.Registry({"pkg_a": tmp_path})
    with pytest.raises(IdlError, match="unknown type pkg_a/msg/Missing"):
        registry.interfaces("pkg_a", "msg")
    with pytest.raises(IdlError, match="no interface package 'pkg_b'"):
        registry.message("pkg_b", "Outer")


@pytest.mark.depsfree
def test_a_type_missing_two_packages_down_is_refused_too(tmp_path):
    """``pkg_a/Outer`` nests ``pkg_b/Middle``, which exists and nests the missing ``pkg_b/Missing``."""
    for package, name, text in (("pkg_a", "Outer", "pkg_b/Middle middle\n"), ("pkg_b", "Middle", "Missing inner\n")):
        (tmp_path / package / "msg").mkdir(parents=True)
        (tmp_path / package / "msg" / f"{name}.msg").write_text(text, encoding="utf-8")
    registry = build.Registry({"pkg_a": tmp_path / "pkg_a", "pkg_b": tmp_path / "pkg_b"})
    with pytest.raises(IdlError, match="unknown type pkg_b/msg/Missing"):
        registry.interfaces("pkg_a", "msg")


@pytest.mark.depsfree
def test_a_type_first_used_from_many_threads_is_one_class(monkeypatch):
    """A second class object of one type would fail every ``isinstance`` against the first (the sensor, studio
    and executor threads all build messages). Each build is slowed to BUILD_DELAY_S, so eight threads released
    together overlap it on any runner: with the lock one builds and seven wait."""
    build_class = build.message_class

    def slow_build(*args):
        time.sleep(BUILD_DELAY_S)
        return build_class(*args)
    monkeypatch.setattr(build, "message_class", slow_build)
    registry = build.Registry({"std_msgs": build.STD_DIR / "std_msgs"})
    barrier = threading.Barrier(8)
    seen = []

    def first_use():
        barrier.wait()
        seen.append(registry.message("std_msgs", "String"))
    threads = [threading.Thread(target=first_use) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=CHILD_TIMEOUT_S)
    assert len(seen) == 8 and len({id(cls) for cls in seen}) == 1


@pytest.mark.stack
def test_every_shim_package_serves_its_definitions_and_nothing_else():
    shims = sorted(p.name for p in COMPAT.iterdir() if (p / "__init__.py").is_file())
    assert shims == sorted([*SHIM_PACKAGES, "rclpy"])   # rclpy: C4-04's runtime under rclpy's name
    child = ("import json, sys\n"
             "sys.path[:0] = sys.argv[1:3]\n"
             "import importlib\n"
             "out = {}\n"
             "for name in sys.argv[3:]:\n"
             "    module = importlib.import_module(name)\n"
             "    out[name] = sorted(k for k, v in vars(module).items() if isinstance(v, type))\n"
             "print(json.dumps(out))\n")
    modules = [f"{package}.{kind}" for package in SHIM_PACKAGES for kind in build.REGISTRY.kinds(package)]
    result = subprocess.run([sys.executable, "-c", child, str(COMPAT), str(ENGINE), *modules],
                            capture_output=True, text=True, timeout=CHILD_TIMEOUT_S, check=False)
    assert result.returncode == 0, result.stderr
    served = json.loads(result.stdout)
    for module in modules:
        assert served[module] == build.REGISTRY.names(*module.split("."))


PICKLE_CHILD = """\
import importlib, json, pickle, sys
sys.path[:0] = sys.argv[1:3]
from nav_msgs.msg import Odometry
from physical_ai_interfaces.msg import TaskInfo, TaskStatus
from physical_ai_interfaces.srv import GetObjectCatalog, SendCommand
from sensor_msgs.msg import JointState
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
messages = {
    "message": JointState(name=["a"], position=[1.0, 2.5]),
    "nested message": TaskStatus(task_info=TaskInfo(fps=30, tags=["t"])),
    "message list": JointTrajectory(points=[JointTrajectoryPoint(positions=[1.0])]),
    "service request": SendCommand.Request(command=1, task_info=TaskInfo(private_mode=False)),
    "service response": GetObjectCatalog.Response(type_names=["a"], object_height_m=[0.1]),
    "fixed arrays": Odometry(),
}
out = {}
for label, message in messages.items():
    restored = pickle.loads(pickle.dumps(message))
    module = importlib.import_module(type(message).__module__)
    out[label] = [restored == message, type(restored) is type(message),
                  getattr(module, type(message).__name__) is type(message)]
print(json.dumps(out))
"""


@pytest.mark.stack
def test_messages_pickle_and_their_modules_import_like_rclpy():
    """rclpy's classes live in ``<pkg>.<kind>._<snake_name>``: pickle finds them there, so the engine's must too
    (the server package pickles no message today; its workers pass dicts and JSON)."""
    result = subprocess.run([sys.executable, "-c", PICKLE_CHILD, str(COMPAT), str(ENGINE)],
                            capture_output=True, text=True, timeout=CHILD_TIMEOUT_S, check=False)
    assert result.returncode == 0, result.stderr[-2000:]
    assert json.loads(result.stdout) == {label: [True, True, True] for label in (
        "message", "nested message", "message list", "service request", "service response", "fixed arrays")}


@pytest.mark.depsfree
def test_the_type_codes_and_dtypes_are_rosidls():
    """``rosidl_generator_py``'s table, recorded in the reference image (on Windows 'l' would be 32 bits)."""
    table = json.loads(FIXTURE.read_text(encoding="utf-8"))["provenance"]["special_nested_basic_types"]
    assert build.TYPE_CODES == {name: entry["type_code"] for name, entry in table.items()}
    assert {name: f"numpy.{dtype}" for name, dtype in build.DTYPES.items()} == {
        name: entry["dtype"] for name, entry in table.items()}


@pytest.mark.stack
def test_record_refuses_a_dirty_tree_outside_the_fixtures(tmp_path):
    """Appendix 1 A6: a recording comes from committed code; only the fixtures may differ."""
    sys.path.insert(0, str(SCENARIOS))
    try:
        import r20_message_field_types as r20
    finally:
        sys.path.remove(str(SCENARIOS))

    def git(*args):
        subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args], cwd=tmp_path,
                       check=True, capture_output=True, timeout=CHILD_TIMEOUT_S)
    fixtures = tmp_path / "native" / "tests" / "fixtures"
    fixtures.mkdir(parents=True)
    (fixtures / "old.json").write_text("{}", encoding="utf-8")
    (tmp_path / "code.py").write_text("", encoding="utf-8")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    assert r20.dirty_outside_fixtures(tmp_path) == []
    (fixtures / "old.json").write_text("[]", encoding="utf-8")
    (fixtures / "new.json").write_text("{}", encoding="utf-8")
    assert r20.dirty_outside_fixtures(tmp_path) == []
    (tmp_path / "code.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "stray.txt").write_text("", encoding="utf-8")
    assert r20.dirty_outside_fixtures(tmp_path) == ["code.py", "stray.txt"]


def _engine_observations() -> dict:
    child = ("import json, sys\n"
             "sys.path[:0] = sys.argv[1:4]\n"
             "import r20_message_field_types as r20\n"
             "from edubotics_idl import convert\n"
             "print(json.dumps(r20.observe(convert)))\n")
    result = subprocess.run([sys.executable, "-c", child, str(COMPAT), str(ENGINE), str(SCENARIOS)],
                            capture_output=True, text=True, timeout=CHILD_TIMEOUT_S, check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _differences(reference, engine, path=()):
    if type(reference) is not type(engine):
        yield path, reference, engine
    elif isinstance(reference, dict):
        for key in sorted(set(reference) | set(engine)):
            yield from _differences(reference.get(key, "<absent>"), engine.get(key, "<absent>"), (*path, key))
    elif isinstance(reference, list) and len(reference) == len(engine):
        for index, (a, b) in enumerate(zip(reference, engine)):
            yield from _differences(a, b, (*path, index))
    elif reference != engine:
        yield path, reference, engine


def _allowed(path, reference, engine, used) -> bool:
    if path[-1] == "public" and isinstance(reference, list):
        extra = set(reference) - set(engine)
        if set(engine) <= set(reference) and extra <= set(REFERENCE_ONLY_PUBLIC):
            used.update(extra)
            return True
    if path[-1] == "text" and CPYTHON_TEXTS.get(path[:-1]) == engine:
        used.add(path[:-1])
        return True
    if (path[-1] == "text" and path[:-1] in C_LONG_TEXTS and LONG_IS_32_BITS
            and engine == _array_overflow_text(*C_LONG_TEXTS[path[:-1]])):
        used.add(path[:-1])
        return True
    return False


def _array_overflow_text(typecode: str, value: int) -> str:
    try:
        array.array(typecode, [value])
    except OverflowError as error:
        return str(error)
    raise AssertionError(f"array.array({typecode!r}, [{value}]) did not overflow")


def _width_dependent(typecode: str, value: int) -> bool:
    # True where a 32-bit C long fails the conversion and a 64-bit one passes it on to the type's own range check.
    if typecode in "bBhHi":
        return not -2 ** 31 <= value < 2 ** 31 and -2 ** 63 <= value < 2 ** 63
    if typecode == "I":   # a negative value fails the unsigned conversion the same way on both widths
        return 2 ** 32 <= value < 2 ** 64
    raise AssertionError(f"type code {typecode!r}: classify its overflow by width from CPython's source first")


def _recorded_overflows(observation, path=()):
    if isinstance(observation, dict):
        if observation.get("raises") == "OverflowError":
            yield path, observation["text"]
        for key, value in observation.items():
            yield from _recorded_overflows(value, (*path, key))
    elif isinstance(observation, list):
        for index, value in enumerate(observation):
            yield from _recorded_overflows(value, (*path, index))


@pytest.mark.depsfree
def test_every_recorded_overflow_is_classified_by_width():
    # Every OverflowError the reference records is named in exactly one table, so a scenario edit that adds one
    # fails on Linux too, not only after a Windows run. The split follows the value, and on the reference's width
    # (LP64, like this host on Linux and macOS) every named (type code, value) words the recorded text itself.
    recorded = dict(_recorded_overflows(json.loads(FIXTURE.read_text(encoding="utf-8"))["observations"]))
    assert not set(C_LONG_TEXTS) & set(OVERFLOW_ANY_WIDTH)
    named = {**C_LONG_TEXTS, **OVERFLOW_ANY_WIDTH}
    assert set(recorded) == set(named), (sorted(set(recorded) - set(named)), sorted(set(named) - set(recorded)))
    for path, (typecode, value) in named.items():
        assert (path in C_LONG_TEXTS) == _width_dependent(typecode, value), path
        if not LONG_IS_32_BITS or path in OVERFLOW_ANY_WIDTH:
            assert _array_overflow_text(typecode, value) == recorded[path], path


# Run in a child like r20 itself, so the shim packages the scenario imports never enter this process.
_OVERFLOW_SOURCE_CHILD = r'''
import array, json, re, sys
sys.path[:0] = sys.argv[1:4]
import r20_message_field_types as r20
from edubotics_idl import build

def code(key, field):
    ros_type = r20._message_type(key).get_fields_and_field_types()[field]
    match = re.fullmatch(r"sequence<(\w+)>|(\w+)\[\d+\]", ros_type)
    return build.TYPE_CODES[match.group(1) or match.group(2)] if match else None

def first_rejected(typecode, value):
    # CPython builds the array item by item and stops at the first item that fails, so the item named is the
    # first one that overflows, in the order the scenario sends them; an item that fails otherwise comes first.
    if typecode is None:
        return None
    value = value.tolist() if hasattr(value, "tolist") else value
    for item in value if isinstance(value, (list, tuple)) else [value]:
        try:
            array.array(typecode, [item])
        except OverflowError:
            return item
        except Exception:
            return None
    return None

sources = {}
for path in json.loads(sys.argv[4]):
    if path[0] == "assignments":
        label, name = path[1].split(" <- ")
        (key, field, inputs), = [(k, f, i) for l, k, f, i in r20.ASSIGNMENTS if l == label]
        typecode = code(key, field)
        sources[json.dumps(path)] = [typecode, first_rejected(typecode, inputs[name]())]
    elif path[:2] == ["conversion", "populate"]:
        (key, text), = [(k, x) for l, k, x in r20.POPULATE if l == path[2]]
        (field, sent), = json.loads(text).items()
        typecode = code(key, field)
        sources[json.dumps(path)] = [typecode, first_rejected(typecode, sent)]
print(json.dumps(sources))
'''


@pytest.mark.stack
def test_every_classified_overflow_is_its_scenario_input():
    # A (type code, value) copied from a neighbouring entry, or taken from a later item of the same input, can word
    # the same text on Linux and still be wrong on Windows; so each named entry must be the scenario's own input for
    # that path: the field's type code and the FIRST item CPython rejects there, in the order sent (one field per
    # populate entry, else no source is found). A value overflows at both widths or at neither, so the first is the
    # same on every platform.
    named = {**C_LONG_TEXTS, **OVERFLOW_ANY_WIDTH}
    result = subprocess.run([sys.executable, "-c", _OVERFLOW_SOURCE_CHILD, str(COMPAT), str(ENGINE), str(SCENARIOS),
                             json.dumps([list(path) for path in named])],
                            capture_output=True, text=True, timeout=CHILD_TIMEOUT_S, check=False)
    assert result.returncode == 0, result.stderr
    sources = {tuple(json.loads(path)): source for path, source in json.loads(result.stdout).items()}
    assert set(sources) == set(named), sorted(set(named) - set(sources))
    for path, (typecode, value) in named.items():
        assert sources[path] == [typecode, value], (path, sources[path])


@pytest.mark.stack
def test_r20_message_field_types_matches_the_reference():
    reference = json.loads(FIXTURE.read_text(encoding="utf-8"))["observations"]
    engine = _engine_observations()
    for key in CHANGED_SINCE_REFERENCE:
        for section in (reference, engine):
            section["types"].pop(key)
            for part in ("from_empty", "to_json"):
                for label in [k for k in section["conversion"][part] if k.split(".")[0] == key]:
                    section["conversion"][part].pop(label)
    used = set()
    differences = [(path, ref, eng) for path, ref, eng in _differences(reference, engine)
                   if not _allowed(path, ref, eng, used)]
    assert not differences, f"{len(differences)} unnamed difference(s), all listed:\n" + "\n".join(
        f"{'/'.join(map(str, p))}: {r!r} != {e!r}"[:400] for p, r, e in differences)
    platform_texts = set(C_LONG_TEXTS) if LONG_IS_32_BITS else set()
    assert used == set(REFERENCE_ONLY_PUBLIC) | set(CPYTHON_TEXTS) | platform_texts, \
        "a named difference is no longer needed"
    assert len(engine["types"]) == len(_definition_keys()) - len(CHANGED_SINCE_REFERENCE)
