# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""JSON to message and back with the rules and error texts of rosbridge 2.4.2 (spec C, C4-03; Appendix 1 A5).

The reference is the Windows product's rosbridge (``rosbridge_library/internal/message_conversion.py`` 2.4.2
in the amd64 server image); scenario ``r20_message_field_types`` runs the same cases through both. What a
client sees: an unknown field is refused with ``Message type <root> does not have a field <path>`` (row 4),
a wrong primitive with ``<root> message requires a <type> for field <path>, but got a <class '…'>`` (row 3),
an int is taken for a float field (as ``float(value)``, so ``true`` too), a ``null`` or a list in a primitive
field reads ``msg is not a primitive type, but a <class '…'>``, a byte array arrives as base64 text, a
``Header`` that is given gets the wall-clock stamp before its own fields, a missing field keeps its IDL
default. Back to JSON, NaN and infinity become ``None`` except in a fixed-size numeric array, and a float
field holding anything but a ``float`` is refused (``inst is not a float``). ``<root>`` is ``pkg/Name``
(``pkg/Name_Request`` for a service request) and ``<path>`` the dotted field path.
"""

from __future__ import annotations

import array
from base64 import standard_b64decode, standard_b64encode
from collections.abc import Sequence
import math
import re
import time

import numpy

from edubotics_idl.build import REGISTRY, MessageMeta

_INT_TYPES = ("int8", "octet", "uint8", "char", "int16", "uint16", "int32", "uint32", "int64", "uint64")
_FLOAT_TYPES = ("float32", "float64", "double", "float")
_ACCEPTED = {bool: ("bool", "boolean"), int: _INT_TYPES, float: _FLOAT_TYPES, str: ("string", )}
_PRIMITIVE_TYPES = ("bool", "boolean", *_INT_TYPES, *_FLOAT_TYPES, "string")
_JSON_PRIMITIVES = (bool, int, float, str)
_LIST_TYPES = (list, tuple, numpy.ndarray, array.array)
_TIME_TYPES = ("builtin_interfaces/Time", "builtin_interfaces/Duration")
_HEADER_TYPES = ("Header", "std_msgs/Header", "roslib/Header")
_BINARY_TYPES = ("uint8[]", "char[]", "sequence<uint8>", "sequence<char>")
_BINARY_BRACES = (("uint8[]", re.compile(r"uint8\[[^\]]*\]")), ("char[]", re.compile(r"char\[[^\]]*\]")))
_ELEMENT = (re.compile(r"<(.+?)(, \d+)?>"), re.compile(r"(.+)\[.*\]"))


class FieldTypeMismatchException(Exception):
    def __init__(self, root: str, path: list[str], expected: str, found: type):
        if root == expected:
            super().__init__(f"Expected a JSON object for type {root} but received a {found}")
        else:
            super().__init__(f"{root} message requires a {expected} for field {'.'.join(path)}, but got a {found}")


class NonexistentFieldException(Exception):
    def __init__(self, root: str, path: list[str]):
        super().__init__(f"Message type {root} does not have a field {'.'.join(path)}")


def type_name(message) -> str:
    """``pkg/Name``: rosbridge's name of a message's type."""
    cls = type(message)
    return f"{cls.__module__.split('.')[0]}/{cls.__name__}"


def populate_instance(values, message):
    """Set ``message``'s fields from the decoded JSON ``values`` and answer it; raise on the first bad field."""
    root = type_name(message)
    return _to_message(values, root, root, message, [])


def extract_values(message) -> dict:
    """The JSON-ready dict of ``message``."""
    return _from_message(message)


def _to_message(values, ros_type, root, message, path):
    if not isinstance(values, dict):
        raise FieldTypeMismatchException(root, path, ros_type, type(values))
    if ros_type in _HEADER_TYPES:
        message.stamp = _now()
    fields = message.get_fields_and_field_types()
    for name, value in values.items():
        field_path = [*path, name]
        if name not in fields:
            raise NonexistentFieldException(root, field_path)
        setattr(message, name, _to_value(value, fields[name], root, getattr(message, name), field_path))
    return message


def _to_value(value, ros_type, root, current, path):
    if _is_binary(ros_type):
        if not isinstance(value, Sequence):
            raise TypeError(f"msg is not a Sequence, but a {type(value)}")
        return _to_binary(value)
    if ros_type in _TIME_TYPES:
        if not isinstance(value, (dict, str)):
            raise TypeError(f"msg is not dict or str, but a {type(value)}")
        return _to_time(value, ros_type, current)
    if ros_type in _PRIMITIVE_TYPES:
        if not isinstance(value, _JSON_PRIMITIVES):
            raise TypeError(f"msg is not a primitive type, but a {type(value)}")
        return _to_primitive(value, ros_type, root, path)
    if current is not None and isinstance(current, _LIST_TYPES):
        if not isinstance(value, _LIST_TYPES):
            raise TypeError(f"msg is not a list type, but a {type(value)}")
        return _to_list(value, ros_type, root, current, path)
    if current is None:
        current = REGISTRY.resolve(ros_type)()
    if not isinstance(value, dict):
        raise TypeError(f"msg is not a dict, but a {type(value)}")
    return _to_message(value, ros_type, root, current, path)


def _to_binary(value):
    if isinstance(value, str):
        return list(standard_b64decode(value))
    if isinstance(value, list):
        return value
    if isinstance(value, bytes):
        data = array.array("B")
        data.frombytes(memoryview(value))
        return data
    return bytes(bytearray(value))


def _to_time(value, ros_type, current):
    if isinstance(value, str):
        if ros_type == "builtin_interfaces/Time" and value == "now":
            return _now()
        raise ValueError(f"Invalid string for {ros_type}: {value}")
    stamp = current if current is not None else REGISTRY.resolve(ros_type)()
    for key in ("sec", "secs"):
        if key in value:
            stamp.sec = value[key]
            break
    for key in ("nanosec", "nsecs"):
        if key in value:
            stamp.nanosec = value[key]
            break
    return stamp


def _to_primitive(value, ros_type, root, path):
    if isinstance(value, int) and ros_type in _FLOAT_TYPES:
        value = float(value)
    kind = type(value)
    if ros_type in _ACCEPTED.get(kind, ()):
        return value
    raise FieldTypeMismatchException(root, path, ros_type, kind)


def _to_list(value, ros_type, root, current, path):
    if len(value) == 0:
        return []
    if isinstance(current, array.array):
        del current[:]
        current.extend(value)
        return current
    if isinstance(current, numpy.ndarray):
        current[:] = value
        return current
    element = _element_type(ros_type)
    return [_to_value(item, element, root, None, path) for item in value]


def _from_message(message) -> dict:
    return {name: _from_value(getattr(message, name), ros_type)
            for name, ros_type in message.get_fields_and_field_types().items()}


def _from_value(value, ros_type):
    if _is_binary(ros_type):
        if not isinstance(value, _LIST_TYPES):
            raise TypeError(f"inst is not a list type, but a {type(value)}")
        return standard_b64encode(value).decode("ascii")
    if ros_type in _TIME_TYPES:
        if not isinstance(value, (REGISTRY.resolve(_TIME_TYPES[0]), REGISTRY.resolve(_TIME_TYPES[1]))):
            raise TypeError(f"inst is not TimeMsg or DurationMsg, but a {type(value)}")
        return {"sec": value.sec, "nanosec": value.nanosec}
    if ros_type in _PRIMITIVE_TYPES:
        if not isinstance(value, (*_JSON_PRIMITIVES, bytes)):
            raise TypeError(f"inst is not a primitive type or bytes, but a {type(value)}")
        return _from_primitive(value, ros_type)
    if isinstance(value, _LIST_TYPES):
        return _from_list(value, ros_type)
    if not isinstance(type(value), MessageMeta):
        raise TypeError(f"inst is not a ROS Message, but a {type(value)}")
    return _from_message(value)


def _from_primitive(value, ros_type):
    if ros_type in _FLOAT_TYPES:
        if not isinstance(value, float):
            raise TypeError(f"inst is not a float, but a {type(value)}")
        if math.isnan(value) or math.isinf(value):
            return None
    return value


def _from_list(value, ros_type):
    if len(value) == 0:
        return []
    element = _element_type(ros_type)
    if element in _PRIMITIVE_TYPES:
        if isinstance(value, numpy.ndarray) and (element in _INT_TYPES or element in _FLOAT_TYPES):
            return value.tolist()
        if element not in _FLOAT_TYPES:
            return list(value)
    return [_from_value(item, element) for item in value]


def _is_binary(ros_type: str) -> bool:
    return any(pattern.sub(binary, ros_type) in _BINARY_TYPES for binary, pattern in _BINARY_BRACES)


def _element_type(ros_type: str) -> str:
    for pattern in _ELEMENT:
        match = pattern.search(ros_type)
        if match:
            return match.group(1)
    raise ValueError(f"Invalid rostype for list: {ros_type}")


def _now():
    nanoseconds = time.time_ns()
    return REGISTRY.resolve("builtin_interfaces/Time")(sec=nanoseconds // 10**9, nanosec=nanoseconds % 10**9)
