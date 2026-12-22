#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The dataset README (Aufnahme 2.0 round 5, spec §7.3, owner decisions O5 + D6).

LeRobot's own card (``lerobot.datasets.utils.create_lerobot_dataset_card``,
the template shipped inside the lerobot wheel), rebuilt on EVERY upload so a
resumed dataset's README matches its ``meta/info.json``. It names the repo_id;
a PUBLIC dataset's card carries an explicit ``license: apache-2.0`` (LeRobot's
default card has no license line, and a private dataset gets none).

The README's YAML front matter is load-bearing: ``huggingface_hub`` validates
it (``POST /api/validate-yaml``) before the commit, and an invalid one made
``upload_large_folder`` retry the commit forever.
"""

from __future__ import annotations

from typing import Iterable, Optional

PUBLIC_LICENSE = 'apache-2.0'


def card_tags(tags: Optional[Iterable]) -> list:
    """Non-empty string tags, first occurrence wins (LeRobot adds ``LeRobot``)."""
    out = []
    for tag in tags or ():
        if tag is None:
            continue
        text = str(tag).strip()
        if text and text not in out:
            out.append(text)
    return out


def build_dataset_card(repo_id: str, info: dict, tags: Optional[Iterable], public: bool) -> str:
    """The README.md text for ``repo_id`` (``info`` = the dataset's meta/info.json)."""
    from lerobot.datasets.utils import create_lerobot_dataset_card
    try:                                    # LeRobot >= 0.6 takes its DatasetInfo
        from lerobot.datasets.utils import DatasetInfo
        info = DatasetInfo.from_dict(info)
    except ImportError:                     # LeRobot 0.5.1 takes the dict
        pass

    kwargs = {'license': PUBLIC_LICENSE} if public else {}
    card = create_lerobot_dataset_card(
        tags=card_tags(tags), dataset_info=info, repo_id=repo_id, **kwargs)
    return str(card)
