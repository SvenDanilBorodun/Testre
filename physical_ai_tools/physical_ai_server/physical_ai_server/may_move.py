#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whether the arm may move at all now, for a start that costs something before the first movement (spec C, C5-07).

In the native app nothing moves before a student has pressed „Roboter aktivieren“ (owner Q-C6), and nothing after an
interrupted motion until the next press. The arm bridge refuses every movement by itself then; a cloud run would claim the
arm and rent a GPU first. So the bridge answers here (``answered_by``), and the node asks before that.

In the older products nobody answers, and nothing is refused: what the arm container does before an activation is its own
(``robot-activation-collision.md``).
"""

_answers = None


def answered_by(refusal_de) -> None:
    """``refusal_de()``: the German reason why nothing may be sent to the arm now, or an empty string."""
    global _answers
    _answers = refusal_de


def refusal_de() -> str:
    return '' if _answers is None else _answers()
