# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The ``.msg`` / ``.srv`` grammar the repository's interfaces use (spec C, C4-03).

What ROS builds from a definition is decided by ``rosidl_adapter``'s parser (Jazzy, the reference image's
release); this module reads the same lines the same way and keeps its refusals for the features it serves:
the primitive types, unbounded sequences ``T[]``, fixed numeric arrays ``T[N]``, nested types (``pkg/Name``,
or ``Name`` of the definition's own package), constants ``TYPE NAME=VALUE`` and a scalar default
``TYPE name VALUE``. A definition that uses anything else (``byte``, ``char``, ``wstring``, a bounded string or
sequence, a string or array default, a fixed array of a non-numeric type) is refused with ``IdlError``, never
built half-right. Types are kept in the IDL names ``rosidl_generator_py`` reports (``boolean``, ``float``,
``double``, ``sequence<…>``).
"""

from __future__ import annotations

from dataclasses import dataclass
import re

# .msg primitive -> its IDL name (rosidl_adapter's msg-to-IDL mapping) for the primitives served here.
PRIMITIVES = {
    "bool": "boolean",
    "float32": "float",
    "float64": "double",
    "int8": "int8", "uint8": "uint8",
    "int16": "int16", "uint16": "uint16",
    "int32": "int32", "uint32": "uint32",
    "int64": "int64", "uint64": "uint64",
    "string": "string",
}
# rosidl_adapter's primitives that the engine refuses.
UNSERVED_PRIMITIVES = ("byte", "char", "wstring", "duration", "time")
NUMERIC = frozenset({"float", "double", "int8", "uint8", "int16", "uint16", "int32", "uint32", "int64", "uint64"})

# rosidl_adapter's name rules.
_PACKAGE_NAME = re.compile(r"(?!.*__)(?!.*_$)[a-z][a-z0-9_]*")
_FIELD_NAME = _PACKAGE_NAME
_MESSAGE_NAME = re.compile(r"[A-Z][A-Za-z0-9]*")
_CONSTANT_NAME = re.compile(r"[A-Z]([A-Z0-9_]?[A-Z0-9]+)*")

SERVICE_SEPARATOR = "---"
REQUEST_SUFFIX = "_Request"
RESPONSE_SUFFIX = "_Response"


class IdlError(ValueError):
    """A definition the engine does not build: what ROS refuses, or what this grammar does not serve."""


@dataclass(frozen=True)
class FieldType:
    """``base`` is a primitive's IDL name or a message ``pkg/Name``; ``sequence`` marks ``T[]``, ``size`` ``T[N]``."""

    base: str
    sequence: bool = False
    size: int | None = None

    @property
    def is_message(self) -> bool:
        return "/" in self.base

    def rosidl(self) -> str:
        """The type text of ``get_fields_and_field_types()``."""
        if self.sequence:
            return f"sequence<{self.base}>"
        if self.size is not None:
            return f"{self.base}[{self.size}]"
        return self.base


@dataclass(frozen=True)
class Field:
    name: str
    type: FieldType
    has_default: bool = False
    default: object = None


@dataclass(frozen=True)
class Constant:
    name: str
    type: str
    value: object


@dataclass(frozen=True)
class MessageSpec:
    package: str
    name: str
    fields: tuple[Field, ...]
    constants: tuple[Constant, ...]


@dataclass(frozen=True)
class ServiceSpec:
    package: str
    name: str
    request: MessageSpec
    response: MessageSpec


def parse_message(package: str, name: str, text: str) -> MessageSpec:
    """The message ``package/name`` defined by ``text``."""
    if not _PACKAGE_NAME.fullmatch(package):
        raise IdlError(f"{package!r} is not a valid package name")
    bare = name
    for suffix in (REQUEST_SUFFIX, RESPONSE_SUFFIX):
        if bare.endswith(suffix):
            bare = bare[:-len(suffix)]
            break
    if not _MESSAGE_NAME.fullmatch(bare):
        raise IdlError(f"{package}/{name}: {name!r} is not a valid message name")
    fields: list[Field] = []
    constants: list[Constant] = []
    for number, raw in enumerate(text.replace("\t", " ").splitlines(), start=1):
        line = raw.split("#", 1)[0].rstrip()
        if not line:
            continue
        where = f"{package}/{name} line {number}"
        if line[0] == " ":
            raise IdlError(f"{where}: a definition line starts in the first column")
        type_text, _, rest = line.partition(" ")
        rest = rest.lstrip()
        if not rest:
            raise IdlError(f"{where}: {line!r} names no field")
        if "=" in rest:
            constant_name, _, value_text = rest.partition("=")
            constants.append(_constant(where, type_text, constant_name.rstrip(), value_text.lstrip()))
        else:
            field_name, _, default_text = rest.partition(" ")
            fields.append(_field(where, package, type_text, field_name, default_text.lstrip()))
    for kind, names in (("field", [f.name for f in fields]), ("constant", [c.name for c in constants])):
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise IdlError(f"{package}/{name}: duplicate {kind} names {', '.join(duplicates)}")
    return MessageSpec(package, name, tuple(fields), tuple(constants))


def parse_service(package: str, name: str, text: str) -> ServiceSpec:
    """The service ``package/name`` defined by ``text``: request and response around one ``---`` line."""
    lines = text.splitlines()
    separators = [i for i, line in enumerate(lines) if line == SERVICE_SEPARATOR]
    if len(separators) != 1:
        raise IdlError(f"{package}/{name}: a service needs exactly one {SERVICE_SEPARATOR!r} line, "
                       f"found {len(separators)}")
    split = separators[0]
    return ServiceSpec(
        package, name,
        parse_message(package, name + REQUEST_SUFFIX, "\n".join(lines[:split])),
        parse_message(package, name + RESPONSE_SUFFIX, "\n".join(lines[split + 1:])))


def _field(where: str, package: str, type_text: str, name: str, default_text: str) -> Field:
    if not _FIELD_NAME.fullmatch(name):
        raise IdlError(f"{where}: {name!r} is not a valid field name")
    field_type = _field_type(where, package, type_text)
    if not default_text:
        return Field(name, field_type)
    if field_type.is_message or field_type.sequence or field_type.size is not None:
        raise IdlError(f"{where}: a default is served for a scalar primitive only")
    if field_type.base == "string":
        raise IdlError(f"{where}: string defaults are not served")
    return Field(name, field_type, True, _value(where, field_type.base, default_text))


def _field_type(where: str, package: str, text: str) -> FieldType:
    sequence, size = False, None
    if text.endswith("]"):
        base, bracket, bound = text[:-1].rpartition("[")
        if not bracket:
            raise IdlError(f"{where}: {text!r} ends with ']' without '['")
        if bound == "":
            sequence = True
        elif bound.startswith("<="):
            raise IdlError(f"{where}: bounded sequences ({text}) are not served")
        elif bound.isdigit() and int(bound) > 0:
            size = int(bound)
        else:
            raise IdlError(f"{where}: {text!r} has no valid array size")
        text = base
    if "<=" in text:
        raise IdlError(f"{where}: bounded strings ({text}) are not served")
    if text in UNSERVED_PRIMITIVES:
        raise IdlError(f"{where}: the type {text!r} is not served")
    if text in PRIMITIVES:
        base = PRIMITIVES[text]
    else:
        parts = text.split("/")
        if len(parts) == 1:
            parts = [package, text]
        if len(parts) != 2 or not _PACKAGE_NAME.fullmatch(parts[0]) or not _MESSAGE_NAME.fullmatch(parts[1]):
            raise IdlError(f"{where}: {text!r} is not a type")
        base = "/".join(parts)
    if size is not None and base not in NUMERIC:
        raise IdlError(f"{where}: fixed-size arrays are served for numeric types only, not {text}[{size}]")
    return FieldType(base, sequence, size)


def _constant(where: str, type_text: str, name: str, value_text: str) -> Constant:
    if type_text not in PRIMITIVES:
        raise IdlError(f"{where}: a constant's type must be a primitive, not {type_text!r}")
    if not _CONSTANT_NAME.fullmatch(name):
        raise IdlError(f"{where}: {name!r} is not a valid constant name")
    base = PRIMITIVES[type_text]
    if base == "string":
        raise IdlError(f"{where}: string constants are not served")
    return Constant(name, base, _value(where, base, value_text))


def _value(where: str, base: str, text: str) -> object:
    """A literal by rosidl_adapter's rules: bool ``true``/``1``/``false``/``0``, a ranged integer, a float."""
    if base == "boolean":
        if text.lower() not in ("true", "1", "false", "0"):
            raise IdlError(f"{where}: {text!r} is not a bool ('true' / '1' or 'false' / '0')")
        return text.lower() in ("true", "1")
    if base in ("float", "double"):
        try:
            return float(text)
        except ValueError:
            raise IdlError(f"{where}: {text!r} is not a floating point number") from None
    unsigned = base.startswith("u")
    bits = int(base[4 if unsigned else 3:])
    low, high = (0, 2 ** bits - 1) if unsigned else (-(2 ** (bits - 1)), 2 ** (bits - 1) - 1)
    try:
        value = int(text)
    except ValueError:
        try:
            value = int(text, 0)
        except ValueError:
            raise IdlError(f"{where}: {text!r} is not an integer") from None
    if not low <= value <= high:
        raise IdlError(f"{where}: {value} is outside {base}'s range [{low}, {high}]")
    return value
