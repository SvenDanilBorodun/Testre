# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Message and service classes built at import from the IDL text (spec C, C4-03; Appendix 1 R20).

A built class behaves like the one ``rosidl_generator_py`` generates for rclpy, the way the product runs it
(``ROS_PYTHON_CHECK_FIELDS`` unset, so no setter checks): ``__slots__`` (``_<field>`` and ``_check_fields``), so
a misspelt attribute raises ``AttributeError``; one property per field; a numeric sequence is stored as
``array.array(<type code>, value)`` and a fixed numeric array as ``numpy.array(value, dtype=…)``, every other
value as it was given; constants and ``<FIELD>__DEFAULT`` read-only on the class and readable on an instance;
rclpy's ``__init__`` (unknown keywords ignored), ``__repr__``, ``__eq__`` (so no ``__hash__``) and
``get_fields_and_field_types()``. Not served: ``SLOT_TYPES``, a service's ``Event``, the setter checks of
``check_fields=True`` (refused with ``NotImplementedError``) and the C type support. Scenario
``r20_message_field_types`` holds all of it against real rclpy.

``REGISTRY`` builds each type once per process, from ``std/`` (the standard definitions, copied as text) and
from the interface package ``edubotics_sources.INTERFACES`` names; ``export`` fills a shim package of
``compat_ros`` and registers each type's own module, as rclpy lays them out (``sensor_msgs.msg._joint_state``),
so ``__module__`` imports and pickle finds the class.
"""

from __future__ import annotations

import array
import os
from pathlib import Path
import re
import sys
import threading
import types

from edubotics_idl.parser import IdlError, MessageSpec, NUMERIC, ServiceSpec, parse_message, parse_service
import edubotics_sources

STD_DIR = Path(__file__).resolve().parent / "std"
INTERFACES_DIR = Path(edubotics_sources.abspath(edubotics_sources.INTERFACES))

# rosidl_generator_py's storage of a numeric sequence (array.array type code) and a fixed array (numpy dtype).
TYPE_CODES = {"float": "f", "double": "d", "int8": "b", "uint8": "B", "int16": "h", "uint16": "H",
              "int32": "i", "uint32": "I", "int64": "q", "uint64": "Q"}
DTYPES = {"float": "float32", "double": "float64", "int8": "int8", "uint8": "uint8", "int16": "int16",
          "uint16": "uint16", "int32": "int32", "uint32": "uint32", "int64": "int64", "uint64": "uint64"}
PYTHON_TYPES = {"boolean": bool, "string": str, "float": float, "double": float}
_ARRAY_REPR_PREFIX = "array('X', "

# Read once, as the generated modules do; rclpy's checks run only when it is '1'.
_CHECK_FIELDS = os.environ.get("ROS_PYTHON_CHECK_FIELDS", "") == "1"


class MessageMeta(type):
    """The base of every built message's metaclass: what ``convert`` knows a message by."""


def module_name(package: str, kind: str, name: str) -> str:
    """``sensor_msgs.msg._joint_state``: the module rosidl_generator_py writes the type into."""
    snake = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    snake = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", snake).lower()
    return f"{package}.{kind}._{snake}"


def message_class(spec: MessageSpec, module: str, resolve) -> type:
    """The class of ``spec``; ``resolve('pkg/Name')`` answers a nested message's class."""
    fields = spec.fields
    constants = {c.name: c.value for c in spec.constants}
    defaults = {f"{f.name.upper()}__DEFAULT": f.default for f in fields if f.has_default}
    numpy = None
    if any(f.type.size is not None for f in fields):
        import numpy

    def init(self, **kwargs):
        if kwargs.pop("check_fields", _CHECK_FIELDS):
            raise NotImplementedError("check_fields: rclpy's setter checks are not served by the engine")
        self._check_fields = False
        for field in fields:
            name, ftype = field.name, field.type
            if field.has_default:
                value = kwargs.get(name, field.default)
            elif ftype.size is not None:
                if name not in kwargs:
                    value = numpy.zeros(ftype.size, dtype=DTYPES[ftype.base])
                else:
                    value = numpy.array(kwargs[name], dtype=DTYPES[ftype.base])
                    assert value.shape == (ftype.size, )
            elif ftype.sequence:
                value = kwargs.get(name, [])
                if ftype.base in NUMERIC:
                    value = array.array(TYPE_CODES[ftype.base], value)
            elif name in kwargs:
                value = kwargs[name]
            elif ftype.is_message:
                value = resolve(ftype.base)()
            else:
                value = PYTHON_TYPES.get(ftype.base, int)()
            setattr(self, name, value)

    stripped = tuple((f.name, f.type.sequence and f.type.base in NUMERIC) for f in fields)

    def __repr__(self):
        typename = self.__class__.__module__.split(".")
        typename.pop()
        typename.append(self.__class__.__name__)
        args = []
        for name, strip in stripped:
            field = getattr(self, name)
            text = repr(field)
            if strip:
                text = "[]" if len(field) == 0 else text[len(_ARRAY_REPR_PREFIX):-1]
            args.append(name + "=" + text)
        return "%s(%s)" % (".".join(typename), ", ".join(args))

    compared = tuple((f.name, f.type.size is not None) for f in fields)

    def __eq__(self, other):
        if not isinstance(other, self.__class__):
            return False
        for name, fixed in compared:
            if fixed:
                if any(getattr(self, name) != getattr(other, name)):
                    return False
            elif getattr(self, name) != getattr(other, name):
                return False
        return True

    def get_fields_and_field_types(cls):
        return dict(cls._fields_and_field_types)

    namespace = {
        "__module__": module,
        "__qualname__": spec.name,
        "__slots__": [f"_{f.name}" for f in fields] + ["_check_fields"],
        "_fields_and_field_types": {f.name: f.type.rosidl() for f in fields},
        "__init__": init,
        "__repr__": __repr__,
        "__eq__": __eq__,
        "get_fields_and_field_types": classmethod(get_fields_and_field_types),
        **constants,
        **defaults,
    }
    for field in fields:
        namespace[field.name] = property(_getter(field.name), _setter(field, numpy))
    meta = MessageMeta(f"Metaclass_{spec.name}", (MessageMeta, ), {
        "__module__": module,
        **{name: property(lambda cls, value=value: value) for name, value in {**constants, **defaults}.items()},
    })
    return meta(spec.name, (), namespace)


def service_class(spec: ServiceSpec, module: str, request: type, response: type) -> type:
    """The service class: ``Request`` and ``Response``; it is never instantiated."""

    def init(self):
        raise NotImplementedError("Service classes can not be instantiated")

    meta = type(f"Metaclass_{spec.name}", (type, ), {"__module__": module})
    return meta(spec.name, (), {"__module__": module, "__qualname__": spec.name, "Request": request,
                                "Response": response, "__init__": init})


def _getter(name: str):
    slot = "_" + name

    def get(self):
        return getattr(self, slot)
    return get


def _setter(field, numpy):
    slot, ftype = "_" + field.name, field.type
    if ftype.size is not None:
        dtype = DTYPES[ftype.base]

        def set_fixed(self, value):
            setattr(self, slot, numpy.array(value, dtype=dtype))
        return set_fixed
    if ftype.sequence and ftype.base in NUMERIC:
        code = TYPE_CODES[ftype.base]

        def set_sequence(self, value):
            setattr(self, slot, array.array(code, value))
        return set_sequence

    def set_value(self, value):
        setattr(self, slot, value)
    return set_value


class Registry:
    """Every type built once, from ``roots`` (package -> directory holding ``msg/`` and ``srv/``)."""

    def __init__(self, roots: dict[str, Path]):
        self._roots = dict(roots)
        self._built: dict[tuple[str, str, str], type] = {}
        self._lock = threading.Lock()

    def packages(self) -> list[str]:
        return sorted(self._roots)

    def kinds(self, package: str) -> list[str]:
        """The kinds (``msg``, ``srv``) ``package`` has definitions of."""
        return [kind for kind in ("msg", "srv") if (self._directory(package) / kind).is_dir()]

    def names(self, package: str, kind: str) -> list[str]:
        """The names of ``package/kind``'s definitions, nothing built."""
        return sorted(p.stem for p in (self._directory(package) / kind).glob(f"*.{kind}"))

    def definition(self, package: str, kind: str, name: str) -> Path:
        """The file that defines ``package/kind/name``."""
        return self._directory(package) / kind / f"{name}.{kind}"

    def message(self, package: str, name: str) -> type:
        return self._get(package, "msg", name)

    def service(self, package: str, name: str) -> type:
        return self._get(package, "srv", name)

    def resolve(self, ros_type: str) -> type:
        """``pkg/Name`` or ``pkg/msg/Name`` (a message), ``pkg/srv/Name`` (a service)."""
        parts = ros_type.split("/")
        if len(parts) == 2:
            parts.insert(1, "msg")
        if len(parts) != 3 or parts[1] not in ("msg", "srv"):
            raise IdlError(f"{ros_type!r} is not a type name")
        return self._get(*parts)

    def interfaces(self, package: str, kind: str) -> dict[str, type]:
        """Every definition of ``package/kind`` by name, each nested type checked to exist."""
        names = self.names(package, kind)
        if not names:
            raise IdlError(f"no {kind} definitions in {self._directory(package) / kind}")
        classes = {name: self._get(package, kind, name) for name in names}
        for cls in classes.values():
            for message in (cls, ) if kind == "msg" else (cls.Request, cls.Response):
                self._check_nested(message, set())
        return classes

    def _check_nested(self, cls: type, seen: set) -> None:
        for ftype in cls._fields_and_field_types.values():
            base = re.sub(r"^sequence<(.*)>$|\[\d+\]$", r"\1", ftype)
            if "/" in base and base not in seen:
                seen.add(base)
                self._check_nested(self.resolve(base), seen)

    def _directory(self, package: str) -> Path:
        try:
            return self._roots[package]
        except KeyError:
            raise IdlError(f"no interface package {package!r}") from None

    def _get(self, package: str, kind: str, name: str) -> type:
        key = (package, kind, name)
        cls = self._built.get(key)
        if cls is None:
            with self._lock:
                cls = self._built.get(key)
                if cls is None:
                    cls = self._build(package, kind, name)
                    self._built[key] = cls
        return cls

    def _build(self, package: str, kind: str, name: str) -> type:
        path = self.definition(package, kind, name)
        if not path.is_file():
            raise IdlError(f"unknown type {package}/{kind}/{name}: no {path}")
        text = path.read_text(encoding="utf-8")
        module = module_name(package, kind, name)
        if kind == "msg":
            return message_class(parse_message(package, name, text), module, self.resolve)
        spec = parse_service(package, name, text)
        request = message_class(spec.request, module, self.resolve)
        response = message_class(spec.response, module, self.resolve)
        return service_class(spec, module, request, response)


REGISTRY = Registry({**{p.name: p for p in STD_DIR.iterdir() if p.is_dir()},
                     "physical_ai_interfaces": INTERFACES_DIR})


def export(namespace: dict) -> None:
    """Fill the shim module ``<package>.<kind>`` whose globals are ``namespace`` with every type it defines, and
    register each type's own module ``<package>.<kind>._<snake_name>`` (holding the class, and a service's
    request and response), bound on the shim as an import binds a submodule."""
    package, kind = namespace["__name__"].split(".")
    for name, cls in REGISTRY.interfaces(package, kind).items():
        module = types.ModuleType(cls.__module__)
        for member in (cls, ) if kind == "msg" else (cls, cls.Request, cls.Response):
            setattr(module, member.__name__, member)
        sys.modules[cls.__module__] = module
        namespace[cls.__module__.rpartition(".")[2]] = module
        namespace[name] = cls
