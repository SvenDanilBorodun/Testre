# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ROS parameters from the launch's YAML files (spec C, C4-04; Appendix 1 R16, scenario ``r16_parameters``).

``rclpy.init(args=['--ros-args', '--params-file', f, ...])`` names the files, as the launch does for the
server node (every ``config/*.yaml``, sorted). Each file maps a node name (``name``, ``/name``, ``/**`` or
``**``) to ``ros__parameters``, whose nested keys join with ``.``; a later file wins. A scalar is read as rcl's
``rcl_yaml_param_parser`` (``parse.c::get_value``) reads it: an explicit ``!!str`` or a quoted scalar is a string;
otherwise ``y``/``yes``/``true``/``on`` and ``n``/``no``/``false``/``off`` (in their three spellings) are booleans,
then what ``strtoll(…, 0)`` takes whole is an integer (``0x10``, ``010`` octal), then what ``strtod`` takes whole is
a float (``1e3``, ``.inf``, ``nan``; a value out of range stays a string), else a string; a list holds one kind,
and ``rclpy.init`` refuses a file whose list mixes them (``check_files``, rcl's ``RCLError`` and words). Scenario
``r16_parameters`` holds these rules to rcl itself. ``declare_parameter`` takes the override when one
exists, refuses a second declaration and an override of another type than the declared default;
``get_parameter`` refuses an undeclared name, as rclpy 7.1.4 does.
"""

from __future__ import annotations

import enum
import math
import re

from edubotics_runtime.errors import (
    ParameterAlreadyDeclaredException, ParameterException, ParameterNotDeclaredException, RCLError)


class InvalidParameterTypeException(ParameterException):
    """rclpy's ``rclpy.exceptions.InvalidParameterTypeException``."""

    def __init__(self, parameter, expected_type):
        ParameterException.__init__(
            self, f"Trying to set parameter '{parameter.name}' to '{parameter.value}' of type "
                  f"'{parameter.type_.name}', expecting type '{expected_type}'", parameter.name)


class Parameter:
    """rclpy's ``rclpy.parameter.Parameter``: ``name``, ``value``, ``type_``."""

    class Type(enum.IntEnum):
        NOT_SET = 0
        BOOL = 1
        INTEGER = 2
        DOUBLE = 3
        STRING = 4
        BYTE_ARRAY = 5
        BOOL_ARRAY = 6
        INTEGER_ARRAY = 7
        DOUBLE_ARRAY = 8
        STRING_ARRAY = 9

        @classmethod
        def from_parameter_value(cls, value) -> "Parameter.Type":
            if value is None:
                return cls.NOT_SET
            for kind, scalar in ((cls.BOOL, bool), (cls.INTEGER, int), (cls.DOUBLE, float), (cls.STRING, str)):
                if isinstance(value, scalar) and (scalar is bool or not isinstance(value, bool)):
                    return kind
            if isinstance(value, (list, tuple)):
                for kind, scalar in ((cls.BYTE_ARRAY, bytes), (cls.BOOL_ARRAY, bool), (cls.INTEGER_ARRAY, int),
                                     (cls.DOUBLE_ARRAY, float), (cls.STRING_ARRAY, str)):
                    if all(isinstance(v, scalar) for v in value):
                        return kind
                raise TypeError(f"The given value is not a list of one of the allowed types '{value}'.")
            raise TypeError(f"The given value is not one of the allowed types '{value}'.")

    def __init__(self, name: str, type_=None, value=None) -> None:
        self._name = name
        self._type_ = Parameter.Type.from_parameter_value(value) if type_ is None else Parameter.Type(type_)
        self._value = value

    @property
    def name(self) -> str:
        return self._name

    @property
    def type_(self) -> "Parameter.Type":
        return self._type_

    @property
    def value(self):
        return self._value


class ParamsFileError(ValueError):
    """What rcl's YAML parser refuses in a parameters file (its own words)."""


_KIND = {bool: "bool", int: "integer", float: "double", str: "string"}
_TRUE = frozenset({"Y", "y", "yes", "Yes", "YES", "true", "True", "TRUE", "on", "On", "ON"})
_FALSE = frozenset({"N", "n", "no", "No", "NO", "false", "False", "FALSE", "off", "Off", "OFF"})
_SPECIAL_FLOATS = {f"{sign}.{name}": text for sign in ("", "+", "-") for name, text in (
    ("inf", "inf"), ("Inf", "inf"), ("INF", "inf"), ("nan", "nan"), ("NaN", "nan"), ("NAN", "nan"))}
_STRTOLL = re.compile(r"\s*([+-]?)(?:0[xX]([0-9a-fA-F]+)|(0[0-7]*)|([1-9][0-9]*))")
_STRTOD = re.compile(r"\s*[+-]?(?:(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|inf(?:inity)?|nan)", re.IGNORECASE)
_STRTOD_HEX = re.compile(r"\s*[+-]?0[xX](?:[0-9a-fA-F]+\.?[0-9a-fA-F]*|\.[0-9a-fA-F]+)(?:[pP][+-]?[0-9]+)?")


def _strtoll(text: str):
    """C ``strtoll(text, &end, 0)`` when it takes the whole text without overflow, else None."""
    match = _STRTOLL.fullmatch(text)
    if not match:
        return None
    sign, hex_digits, octal, decimal = match.groups()
    value = int(hex_digits, 16) if hex_digits else int(octal, 8) if octal else int(decimal)
    value = -value if sign == "-" else value
    return value if -2 ** 63 <= value < 2 ** 63 else None    # ERANGE


def _strtod(text: str):
    """C ``strtod(text, &end)`` when it takes the whole text without a range error, else None."""
    if text in _SPECIAL_FLOATS:
        value = float(_SPECIAL_FLOATS[text])
        return -value if text.startswith("-") else value
    if _STRTOD_HEX.fullmatch(text):
        value = float.fromhex(text.strip())
    elif _STRTOD.fullmatch(text):
        value = float(text)
    else:
        return None
    mantissa = re.sub(r"[eEpP].*", "", text)
    if math.isinf(value) and "inf" not in text.lower():
        return None                                          # ERANGE: overflow
    if value == 0.0 and re.search(r"[1-9a-fA-F]", mantissa.replace("0x", "").replace("0X", "")):
        return None                                          # ERANGE: underflow to zero
    return value


def rcl_scalar(text: str, style, explicit_string: bool = False):
    """One YAML scalar as rcl's ``get_value`` reads it (``style``: PyYAML's, ``'``/``"`` for quoted)."""
    if explicit_string or style in ("'", '"'):
        return text
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    integer = _strtoll(text)
    if integer is not None:
        return integer
    number = _strtod(text)
    return text if number is None else number


def _rcl_yaml_loader():
    """PyYAML's safe loader with no implicit typing: every untagged scalar is read by ``rcl_scalar``."""
    import yaml

    plain = "tag:edubotics.native,2026:rcl-scalar"

    class Loader(yaml.SafeLoader):
        DEFAULT_SCALAR_TAG = plain
        yaml_implicit_resolvers: dict = {}

    def scalar(loader, node):
        return rcl_scalar(node.value, node.style)

    def string(loader, node):
        return rcl_scalar(node.value, node.style, explicit_string=True)

    def sequence(loader, node):
        """A list holds one kind, as rcl's ``parse_value`` demands (the first item decides)."""
        items = [loader.construct_object(child, deep=True) for child in node.value]
        for child, item in zip(node.value[1:], items[1:]):
            if _KIND.get(type(item)) != _KIND.get(type(items[0])):
                raise ParamsFileError(f"Sequence should be of same type. Value type '{_KIND.get(type(item))}' do not "
                                      f"belong at line_num {child.start_mark.line + 1}")
        return items
    Loader.add_constructor(plain, scalar)
    Loader.add_constructor("tag:yaml.org,2002:str", string)
    Loader.add_constructor("tag:yaml.org,2002:seq", sequence)
    return Loader


def check_files(files) -> None:
    """Read every file now, as ``rcl_init`` parses them (``rclpy.init`` raises ``RCLError`` on what rcl refuses)."""
    if not files:
        return
    import yaml
    loader = _rcl_yaml_loader()
    for path in files:
        with open(path, encoding="utf-8") as fh:
            try:
                yaml.load(fh, Loader=loader)
            except ParamsFileError as error:
                raise RCLError(f"failed to initialize rcl: Couldn't parse params file: '--params-file {path}'. "
                               f"Error: {error}") from None


def _flatten(prefix: str, tree: dict, into: dict) -> None:
    for key, value in tree.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            _flatten(name, value, into)
        else:
            into[name] = value


def overrides(files, node_name: str) -> dict:
    """The parameter values ``files`` give the node ``node_name`` (a later file wins)."""
    if not files:
        return {}
    import yaml
    loader = _rcl_yaml_loader()
    keys = (node_name, "/" + node_name, "/**", "**")
    found: dict = {}
    for path in files:
        with open(path, encoding="utf-8") as fh:
            document = yaml.load(fh, Loader=loader) or {}
        for key in keys:
            block = document.get(key)
            if isinstance(block, dict) and isinstance(block.get("ros__parameters"), dict):
                _flatten("", block["ros__parameters"], found)
    return found


class Parameters:
    """The declared parameters of one node."""

    def __init__(self, overrides_by_name: dict) -> None:
        self._overrides = dict(overrides_by_name)
        self._declared: dict[str, Parameter] = {}

    def declare(self, name: str, value=None, ignore_override: bool = False) -> Parameter:
        if name in self._declared:
            raise ParameterAlreadyDeclaredException([name])
        declared = Parameter(name, value=value)
        if not ignore_override and name in self._overrides:
            overridden = Parameter(name, value=self._overrides[name])
            if value is not None and overridden.type_ != declared.type_:
                raise InvalidParameterTypeException(overridden, declared.type_.name)
            declared = overridden
        self._declared[name] = declared
        return declared

    def has(self, name: str) -> bool:
        return name in self._declared

    def get(self, name: str) -> Parameter:
        if name not in self._declared:
            raise ParameterNotDeclaredException(name)
        return self._declared[name]
