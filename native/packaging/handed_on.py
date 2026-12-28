# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Hands the launcher and the installer the names and the sentences that have their one home in the app (spec C, C7-01).

    <Python> -I handed_on.py --version <x.y.z> <a folder>

``<a folder>\\handed_on.h`` for the C compiler and ``handed_on.iss`` for Inno Setup, each with the same definitions: the app's name, its
number in the taskbar, the version and the German of ``edubotics_host/texts_de.py``."""

from __future__ import annotations

import argparse
import ast
from pathlib import Path
import re
import sys

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / "host"), str(NATIVE / "engine")]
from edubotics_host import texts_de  # noqa: E402
from edubotics_station import policy  # noqa: E402


def app_id() -> str:
    """``app_window.APP_ID``, read and not imported: that module loads Windows' libraries."""
    for node in ast.parse((NATIVE / "host" / "edubotics_host" / "app_window.py").read_text("utf-8")).body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "APP_ID":
            return ast.literal_eval(node.value)
    raise LookupError("app_window.py has no APP_ID")


def definitions(version: str) -> dict[str, str]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"{version!r} is no version")
    return {
        "APP_NAME": texts_de.APP_DE, "APP_ID": app_id(), "APP_VERSION": version, "APP_VERSION_NUMBERS": version.replace(".", ",") + ",0",
        "DATA_FOLDER": policy.STATION, "POLICY_KEY": policy.KEY,
        **{name: getattr(texts_de, name) for name in ("VANISHED_DE", "APP_GONE_DE", "CHECK_BEGINS_DE", "POLICY_BLOCK_DE", "SAC_BLOCKS_PILOT_DE",
                                                      "NOT_STARTED_DE")},
        **{name.upper().replace(" ", "_") + "_DE": text for name, text in texts_de.INSTALLER_DE.items()},
    }


def for_c(given: dict[str, str]) -> str:
    """``L"…"`` for the program; the resource compiler takes the two it needs without the letter."""
    lines = [f'#define {name} L"{_plain(text)}"' for name, text in given.items() if name != "APP_VERSION_NUMBERS"]
    return "\n".join(["#pragma once", *lines, f'#define APP_VERSION_NUMBERS {given["APP_VERSION_NUMBERS"]}', ""])


def for_inno(given: dict[str, str]) -> str:
    return "\n".join([f'#define {name} "{_plain(text)}"' for name, text in given.items()] + [""])


def _plain(text: str) -> str:
    """Neither language gets a character it reads as its own: a straight quote, an apostrophe (Pascal's), or in C a backslash alone."""
    if any(character in text for character in "\"'\n%{}"):
        raise ValueError(f"not to be handed on as it is: {text}")
    return text


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", required=True)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    given = definitions(args.version)
    (args.folder / "handed_on.h").write_text(for_c({name: text.replace("\\", "\\\\") for name, text in given.items()}), encoding="utf-8")
    (args.folder / "handed_on.iss").write_text(for_inno(given), encoding="utf-8-sig")
    return 0


if __name__ == "__main__":
    sys.exit(main())
