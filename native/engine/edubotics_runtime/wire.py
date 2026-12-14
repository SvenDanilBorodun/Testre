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
  32 bits for ``float32``; an ``int`` field holds an ``int`` (``bool`` is one) within its width and arrives as an
  ``int``; a ``bool`` field holds a ``bool``; a ``string`` arrives up to its first NUL
  (``rosidl_runtime_c__String__assign`` copies a C string);
* a numeric sequence arrives as a new ``array.array``, a fixed array as a new numpy array, a string sequence
  (any sequence, as ``PySequence_Fast`` takes it) as a ``list`` of ``str``, a message sequence as a ``list`` of
  copies.

What real ROS aborts on (an asserting apt-built type), corrupts (a colcon-built ``physical_ai_interfaces``
type reads a float out of an ``int`` object, or a bool that is not ``True`` as ``False``) or fails on later
(``SystemError``) is REFUSED here with a ``TypeError`` or ``OverflowError`` naming the field: a non-``float`` in
a float field (``int``, ``bool``, ``numpy.float32``), a non-``bool`` in a bool field, a non-``int`` in an
integer field, an integer outside its field's width, a non-``str`` or unencodable string, an item of another type
in a message sequence. INTENTIONAL difference (the owner's copy-and-refuse contract, the conductor's ruling of
2026-12-14): an ``int`` of the right type but outside its field's width is refused, where real ROS cuts it as the
C cast does and delivers the corruption (uint16 ``1_000_000`` as ``16960``, uint8 ``300`` as ``44``, int32
``2 ** 31`` as ``-2 ** 31``). One value of another type real ROS does deliver, and so does this: a signed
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

# type -> (bits, signed)
INTEGERS = {"int8": (8, True), "int16": (16, True), "int32": (32, True), "int64": (64, True),
            "uint8": (8, False), "uint16": (16, False), "uint32": (32, False), "uint64": (64, False)}
# Packages built by colcon without assertions in their C conversion (every other one is an apt package of ROS,
# built with them): the reference image's builds, measured in scenario publish_copy.
COLCON_BUILT = frozenset({"physical_ai_interfaces"})
_SEQUENCE = re.compile(r"^sequence<(.+)>$")
_FIXED = re.compile(r"^(.+)\[(\d+)\]$")
_plans: dict = {}
_plans_lock = threading.Lock()


def _refuse(where: str, kind: str, value, error=TypeError):
    article = "an" if kind[0] in "aeio" else "a"
    return error(f"{where} is {article} {kind} field and cannot carry {value!r} ({type(value).__name__}): real ROS "
                 "would abort, corrupt it or fail later (spec C, C4-04)")


def _float(value, where: str, kind: str):
    if not isinstance(value, float):
        raise _refuse(where, kind, value)
    return ctypes.c_float(value).value if kind == "float" else float(value)


def _integer(value, where: str, kind: str, indexable: bool = False):
    bits, signed = INTEGERS[kind]
    if not isinstance(value, int):
        if not (indexable and signed and hasattr(type(value), "__index__")):
            raise _refuse(where, kind, value)
        value = operator.index(value)
    low, high = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)
    if not low <= value <= high:
        raise OverflowError(f"{where} ({kind}: {low} to {high}) cannot carry {value!r}: real ROS would corrupt it "
                            "or fail later (spec C, C4-04)")
    return int(value)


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
