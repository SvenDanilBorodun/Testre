# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a message is after the wire: the typed copy every subscriber and every service peer receives (spec C,
C4-04; the C4-03 verification's publish contract, owner decision 3 of the C4-04 dispatch).

Real ROS hands every subscriber a message deserialised from what ``rosidl_generator_py``'s C conversion
(0.22.1, ``_msg_support.c.em``) took out of the published object, never the object itself. ``copy`` is that
round trip in Python, field by field, so an in-process subscriber sees what a ROS subscriber sees and never the
publisher's live object (``/task/status``'s ``_task_info``, the rail's ``joint_names``):

* a ``float`` field holds a ``float`` (a ``numpy.float64`` is one) and arrives as a plain ``float``, rounded to
  32 bits for ``float32``; an ``int`` field holds an ``int`` (``bool`` is one) and arrives as an ``int`` cut to
  its width as the C conversion cuts it (``PyLong_AsLong`` / ``AsUnsignedLong`` of a 64-bit ``long``, then a
  cast: uint16 ``1_000_000`` arrives as ``16960``, today's observable behaviour); a ``bool`` field holds a
  ``bool``; a ``string`` arrives up to its first NUL (``rosidl_runtime_c__String__assign`` copies a C string);
* a numeric sequence arrives as a new ``array.array``, a fixed array as a new numpy array, a string sequence
  (any sequence, as ``PySequence_Fast`` takes it) as a ``list`` of ``str``, a message sequence as a ``list`` of
  copies.

What real ROS aborts on (an asserting apt-built type), corrupts (a colcon-built ``physical_ai_interfaces``
type reads a float out of an ``int`` object, or a bool that is not ``True`` as ``False``) or fails on later
(``SystemError``) is REFUSED here with a ``TypeError`` or ``OverflowError`` naming the field: a non-``float`` in
a float field (``int``, ``bool``, ``numpy.float32``), a non-``bool`` in a bool field, a non-``int`` in an
integer field, an integer outside the C conversion's range, a non-``str`` or unencodable string, an item of
another type in a message sequence. One value of another type real ROS does deliver, and so does this: a signed
integer field of a type built WITHOUT assertions (``COLCON_BUILT``) takes any object with ``__index__`` (a numpy
integer), because ``PyLong_AsLong`` / ``AsLongLong`` call it (measured: ``Detection.cx`` holding
``numpy.int64(5)`` arrives as ``5``); an asserting standard type aborts on it, and an unsigned field raises
(``PyLong_AsUnsignedLong`` takes only ``int``). Scenario ``publish_copy`` holds every one of these against the
reference.
"""

from __future__ import annotations

import array
import ctypes
import operator
import re
import threading

_SIGNED_LONG = (-2 ** 63, 2 ** 63 - 1)        # PyLong_AsLong on the fleet's Linux (LP64)
_UNSIGNED_LONG = (0, 2 ** 64 - 1)             # PyLong_AsUnsignedLong / AsUnsignedLongLong
# type -> (bits, signed, the C conversion's accepted range)
INTEGERS = {
    "int8": (8, True, _SIGNED_LONG), "int16": (16, True, _SIGNED_LONG), "int32": (32, True, _SIGNED_LONG),
    "int64": (64, True, _SIGNED_LONG),
    "uint8": (8, False, _UNSIGNED_LONG), "uint16": (16, False, _UNSIGNED_LONG), "uint32": (32, False, _UNSIGNED_LONG),
    "uint64": (64, False, _UNSIGNED_LONG),
}
# Packages built by colcon without assertions in their C conversion (every other one is an apt package of ROS,
# built with them): the reference image's builds, measured in scenario publish_copy.
COLCON_BUILT = frozenset({"physical_ai_interfaces"})
_SEQUENCE = re.compile(r"^sequence<(.+)>$")
_FIXED = re.compile(r"^(.+)\[(\d+)\]$")
_plans: dict = {}
_plans_lock = threading.Lock()


def _refuse(where: str, kind: str, value, error=TypeError):
    return error(f"{where} is a {kind} field and cannot carry {value!r} ({type(value).__name__}): real ROS "
                 "would abort, corrupt it or fail later (spec C, C4-04)")


def _float(value, where: str, kind: str):
    if not isinstance(value, float):
        raise _refuse(where, kind, value)
    return ctypes.c_float(value).value if kind == "float" else float(value)


def _integer(value, where: str, kind: str, indexable: bool = False):
    bits, signed, (low, high) = INTEGERS[kind]
    if not isinstance(value, int):
        if not (indexable and signed and hasattr(type(value), "__index__")):
            raise _refuse(where, kind, value)
        value = operator.index(value)
    if not low <= value <= high:
        raise _refuse(where, kind, value, OverflowError)
    cut = int(value) & ((1 << bits) - 1)
    return cut - (1 << bits) if signed and cut >= 1 << (bits - 1) else cut


def _string(value, where: str, kind: str = "string"):
    if not isinstance(value, str):
        raise _refuse(where, kind, value)
    try:
        text = value.encode("utf-8").decode("utf-8")
    except UnicodeEncodeError as error:
        raise _refuse(where, kind, value, ValueError) from error
    return text.split("\0", 1)[0]


def _boolean(value, where: str, kind: str = "boolean"):
    if not isinstance(value, bool):
        raise _refuse(where, kind, value)
    return value


def _scalar(kind: str):
    if kind in ("float", "double"):
        return _float
    if kind == "string":
        return _string
    if kind == "boolean":
        return _boolean
    return None


def _field_copier(rosidl: str, resolve, indexable: bool):
    """``copy(value, where)`` for one field of type text ``rosidl``; ``indexable``: the type is ``COLCON_BUILT``."""
    sequence = _SEQUENCE.match(rosidl)
    fixed = _FIXED.match(rosidl)
    if sequence:
        base = sequence.group(1)
        if "/" in base:
            nested = resolve(base)

            def copy_messages(value, where):
                items = _as_sequence(value, where, rosidl)
                return [_message(item, f"{where}[{i}]", nested) for i, item in enumerate(items)]
            return copy_messages
        if base == "string":
            def copy_strings(value, where):
                return [_string(item, f"{where}[{i}]") for i, item in enumerate(_as_sequence(value, where, rosidl))]
            return copy_strings
        from edubotics_idl.build import TYPE_CODES
        code = TYPE_CODES[base]

        def copy_numbers(value, where):
            if not isinstance(value, array.array) or value.typecode != code:
                raise _refuse(where, rosidl, value)
            return array.array(code, value)
        return copy_numbers
    if fixed:
        from edubotics_idl.build import DTYPES
        dtype, size = DTYPES[fixed.group(1)], int(fixed.group(2))

        def copy_fixed(value, where):
            if type(value).__name__ != "ndarray" or str(value.dtype) != dtype or value.shape != (size,):
                raise _refuse(where, rosidl, value)
            return value.copy()
        return copy_fixed
    if "/" in rosidl:
        nested = resolve(rosidl)
        return lambda value, where: _message(value, where, nested)
    if rosidl in INTEGERS:
        return lambda value, where: _integer(value, where, rosidl, indexable)
    scalar = _scalar(rosidl)
    return lambda value, where: scalar(value, where, rosidl)


def _as_sequence(value, where: str, kind: str):
    if isinstance(value, (list, tuple)):
        return value
    try:
        return list(value)
    except TypeError:
        raise _refuse(where, kind, value) from None


def _plan(cls):
    plan = _plans.get(cls)
    if plan is None:
        from edubotics_idl.build import REGISTRY
        with _plans_lock:
            plan = _plans.get(cls)
            if plan is None:
                indexable = cls.__module__.split(".")[0] in COLCON_BUILT
                plan = tuple((name, "_" + name, _field_copier(rosidl, REGISTRY.resolve, indexable))
                             for name, rosidl in cls._fields_and_field_types.items())
                _plans[cls] = plan
    return plan


def _message(value, where: str, cls):
    if type(value) is not cls:
        raise _refuse(where, f"{cls.__module__.split('.')[0]}/{cls.__name__}", value)
    copied = cls.__new__(cls)
    copied._check_fields = False
    for name, slot, copier in _plan(cls):
        setattr(copied, slot, copier(getattr(value, slot), f"{where}.{name}"))
    return copied


def copy(message):
    """The message a subscriber receives for ``message`` (raises where real ROS would not deliver it)."""
    cls = type(message)
    return _message(message, f"{cls.__module__.split('.')[0]}/{cls.__name__}", cls)
