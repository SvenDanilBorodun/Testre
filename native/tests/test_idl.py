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

import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import threading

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
# Definitions whose text moved on after the reference image was built: type key -> why (none today).
CHANGED_SINCE_REFERENCE: dict[str, str] = {}
CHILD_TIMEOUT_S = 120   # a child measured 0.1 s on a workstation: far above twice any runner's worst case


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
    assert "@sha256:" in fixture["image"]["ref"] and fixture["image"]["ref"] in fixture["image"]["repo_digests"]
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
int32\tx
float32[] samples     # unbounded
float64[36] grid
string[]  names
bool flag true
float64 w 1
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
        ("ON", "boolean", True), ("OFF", "boolean", False)]
    assert [(f.name, f.type.rosidl(), f.has_default, f.default) for f in spec.fields] == [
        ("x", "int32", False, None),
        ("samples", "sequence<float>", False, None),
        ("grid", "double[36]", False, None),
        ("names", "sequence<string>", False, None),
        ("flag", "boolean", True, True),
        ("w", "double", True, 1.0),
        ("inner", "pkg_a/Inner", False, None),
        ("header", "std_msgs/Header", False, None),
        ("inners", "sequence<pkg_a/Inner>", False, None),
    ]
    assert type(spec.fields[5].default) is float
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
def test_a_type_first_used_from_many_threads_is_one_class():
    """A second class object of one type would fail every ``isinstance`` against the first (the sensor, studio
    and executor threads all build messages)."""
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)   # hand the GIL over between bytecodes, so an unlocked build interleaves
    try:
        for _ in range(20):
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
                thread.join()
            assert len(seen) == 8 and len({id(cls) for cls in seen}) == 1
    finally:
        sys.setswitchinterval(interval)


@pytest.mark.stack
def test_every_shim_package_serves_its_definitions_and_nothing_else():
    shims = sorted(p.name for p in COMPAT.iterdir() if (p / "__init__.py").is_file())
    assert shims == sorted(SHIM_PACKAGES)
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
    return False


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
    assert not differences, "\n".join(f"{'/'.join(map(str, p))}: {r!r} != {e!r}"[:400] for p, r, e in differences[:20])
    assert used == set(REFERENCE_ONLY_PUBLIC) | set(CPYTHON_TEXTS), "a named difference is no longer needed"
    assert len(engine["types"]) == len(_definition_keys())
