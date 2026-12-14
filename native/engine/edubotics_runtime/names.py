# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Topic and service names (spec C, C4-04; Appendix 1 A1 rule 6, scenario ``r22_name_resolution``).

Every node's namespace is ``/``: a name without a leading ``/`` is resolved against it (``'heartbeat'`` IS
``/heartbeat``), a name with one is taken as it is. ``~`` names, ``rostopic://`` / ``rosservice://`` URLs and
remapping are not used by the package and are refused. A name breaking rcl's rules (empty, a token starting
with a digit, a character other than letters, digits, ``_`` and ``/``, ``//``, a trailing ``/``) raises like
rclpy.
"""

from __future__ import annotations

import re

_TOKENS = re.compile(r"(?:/[A-Za-z_][A-Za-z0-9_]*)+")


class InvalidTopicNameException(Exception):
    """rclpy's ``rclpy.exceptions.InvalidTopicNameException``."""


class InvalidServiceNameException(Exception):
    """rclpy's ``rclpy.exceptions.InvalidServiceNameException``."""


def resolve(name: str, *, is_service: bool = False) -> str:
    """The absolute name ``name`` has for a node in the namespace ``/``."""
    if not isinstance(name, str):
        raise TypeError(f"a topic or service name is a str, not {type(name).__name__}")
    if name.startswith("~") or "://" in name:
        raise NotImplementedError(f"the name {name!r} is not served by the EduBotics runtime (spec C, Appendix 1 "
                                  "A1 rule 6: no ~ names, no URLs)")
    absolute = name if name.startswith("/") else "/" + name
    if not _TOKENS.fullmatch(absolute):
        error = InvalidServiceNameException if is_service else InvalidTopicNameException
        raise error(f"{'service' if is_service else 'topic'} name is invalid: {name!r}")
    return absolute
