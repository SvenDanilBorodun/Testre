# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r16_parameters (Appendix 1 R16): the parameters ``init_ros_params`` builds from the launch's YAML files.

``rclpy.init(args=["--ros-args", "--params-file", ...])`` with every ``config/*.yaml`` of the server package,
sorted (the launch's list), a node named ``physical_ai_server``, and the package's own
``parameter_utils.declare_parameters`` / ``load_parameters`` in ``init_ros_params``'s two passes (the four names,
then ``joint_order.<entry of joint_list>``), for ``v1_studio`` and ``omx_f``. And how rcl reads a YAML scalar a
configuration may hold one day (YAML 1.1's ``yes``/``on``/``y``, a quoted ``"yes"``, numbers in several
spellings, lists, a nested key) and which of two files wins, in a context of their own; what ``declare_parameter``
raises when the override's type is not the declared default's; and what ``rclpy.init`` raises for a file holding a
list of mixed kinds (rcl's parser refuses it). Compared: the dicts, the Python type of every value and the errors'
type and text (the temporary file's path and rcl's source location left out).
"""

import tempfile

EDGE_FILES = [
    "r16_edges:\n  ros__parameters:\n    plain_yes: yes\n    plain_on: on\n    plain_y: y\n    plain_no: no\n"
    "    title_true: True\n    quoted_yes: \"yes\"\n    int_value: 7\n    float_value: 1.5\n    exp_value: 1e3\n"
    "    hex_value: 0x10\n    int_list: [1, 2]\n    bool_list: [true, false]\n    str_list: [a, b]\n"
    "    overridden: first\n    nested:\n      leaf: 3\n    plain_off: off\n    plain_n: n\n    octal_value: 010\n"
    "    leading_zero_eight: 08\n    underscore_value: 1_000\n    inf_value: .inf\n    nan_value: nan\n"
    "    huge_value: 1e400\n    plus_value: +5\n    o_prefix: 0o17\n    tagged_str: !!str 5\n    single_quoted: 'on'\n",
    "/**:\n  ros__parameters:\n    overridden: second\n    wildcard_only: 5\n",
    "r16_edges:\n  ros__parameters:\n    typed_int_vs_str: 7\n    typed_int_vs_float: 7\n    typed_float_vs_int: 1.5\n"
    "    typed_str_vs_bool: abc\n    typed_bool_vs_int: true\n    typed_int_vs_int: 7\n",
]
# name -> the default declared for it (each override above is of another type, but the last)
TYPED_DEFAULTS = {"typed_int_vs_str": "text", "typed_int_vs_float": 2.5, "typed_float_vs_int": 3,
                  "typed_str_vs_bool": False, "typed_bool_vs_int": 1, "typed_int_vs_int": 3}
MIXED_FILES = {
    "int_then_string": "r16_mixed:\n  ros__parameters:\n    ok: 1\n    mixed: [1, 'a']\n",
    "int_then_double": "r16_mixed:\n  ros__parameters:\n    mixed:\n      - 1\n      - 1.5\n",
    "bool_then_int": "r16_mixed:\n  ros__parameters:\n    mixed: [true, 2]\n",
}
EDGE_NAMES = ["plain_yes", "plain_on", "plain_y", "plain_no", "title_true", "quoted_yes", "int_value", "float_value",
              "exp_value", "hex_value", "int_list", "bool_list", "str_list", "overridden", "nested.leaf",
              "wildcard_only", "plain_off", "plain_n", "octal_value", "leading_zero_eight", "underscore_value",
              "inf_value", "nan_value", "huge_value", "plus_value", "o_prefix", "tagged_str", "single_quoted"]

# The first pass of init_ros_params (test_differential.py holds this list to the node file).
PARAM_NAMES = ["camera_topic_list", "joint_topic_list", "observation_list", "joint_list"]


def _built(node, robot_type):
    from physical_ai_server.utils.parameter_utils import declare_parameters, load_parameters
    declare_parameters(node=node, robot_type=robot_type, param_names=PARAM_NAMES, default_value=[""])
    params = load_parameters(node=node, robot_type=robot_type, param_names=PARAM_NAMES)
    joint_order_list = [f"joint_order.{joint}" for joint in params["joint_list"]]
    declare_parameters(node=node, robot_type=robot_type, param_names=joint_order_list, default_value=[""])
    joint_order = load_parameters(node=node, robot_type=robot_type, param_names=joint_order_list)
    return {"params": params, "joint_order": joint_order,
            "types": {name: type(value).__name__ for name, value in {**params, **joint_order}.items()}}


def _edges():
    """The YAML scalars as rcl reads them: each name declared without a default, its override's type and value."""
    import os
    import rclpy
    from rclpy.context import Context

    with tempfile.TemporaryDirectory() as directory:
        args = ["r16_edges", "--ros-args"]
        for index, text in enumerate(EDGE_FILES):
            path = os.path.join(directory, f"edge{index}.yaml")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            args += ["--params-file", path]
        context = Context()
        rclpy.init(args=args, context=context)
        node = rclpy.create_node("r16_edges", context=context)
        found = {}
        for name in EDGE_NAMES:
            value = node.declare_parameter(name).value
            found[name] = [type(value).__name__, repr(list(value) if type(value).__name__ == "array" else value)]
        for name, default in TYPED_DEFAULTS.items():
            found[f"{name} (default {default!r})"] = _attempt(lambda: node.declare_parameter(name, default).value)
        node.destroy_node()
        context.try_shutdown()
    return found


def _attempt(call) -> str:
    try:
        return "returned " + repr(call())
    except Exception as error:  # noqa: BLE001 - the outcome under test
        return f"{type(error).__name__}: {str(error).split(', at ')[0]}"


def _mixed():
    """``rclpy.init`` with one file holding a list of mixed kinds, each in a context of its own."""
    import os
    import rclpy
    from rclpy.context import Context

    found = {}
    with tempfile.TemporaryDirectory() as directory:
        for label, text in MIXED_FILES.items():
            path = os.path.join(directory, f"{label}.yaml")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            context = Context()
            found[label] = _attempt(lambda: rclpy.init(args=["r16_mixed", "--ros-args", "--params-file", path],
                                                       context=context)).replace(path, "<file>")
            context.try_shutdown()
    return found


def run(side):
    import rclpy
    import harness

    files = sorted(str(path) for path in (harness.SERVER_PACKAGE_PARENT / "config").glob("*.yaml"))
    args = ["r16_parameters", "--ros-args"]
    for path in files:
        args += ["--params-file", path]
    rclpy.init(args=args)
    node = rclpy.create_node("physical_ai_server")
    observed = {robot_type: _built(node, robot_type) for robot_type in ("v1_studio", "omx_f")}
    undeclared = node.has_parameter("v1_studio.not_declared")
    node.destroy_node()
    rclpy.try_shutdown()
    return {"robot_types": observed, "files": [path.replace("\\", "/").rsplit("/", 1)[-1] for path in files],
            "undeclared_is_absent": not undeclared, "edges": _edges(), "mixed_lists": _mixed()}
