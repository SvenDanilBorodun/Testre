# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One part of a test root of the native proof: ``--proof-part=native-2`` (``.github/workflows/native-proof.yml``).

Both conftests take the option (``native/tests`` and the server suite's). Whole files are dealt out to the parts of
``native/tests/proof_times.json``, the longest first and each to the part that has the least so far, by the seconds GitHub's
machines took for them. **No file is left out**: one without a time counts as a short one and is dealt out like every other, and one
nobody here knows of runs in every part. A file named on the command line runs whatever the part, so a spike changes one word.

After a run whose parts drifted apart, its times go into the table (the worst of all the runs given):

    gh run download <run> -D runs/<run> -p 'native-proof-*'
    python3 native/tests/tools/proof_parts.py runs/*
"""

from __future__ import annotations

import fnmatch
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

TIMES = Path(__file__).resolve().parents[1] / "proof_times.json"
UNLISTED_S = 5.0                             # a file without a time: most take less, and a new one is not known yet
LEGS = {"linux": "linux", "windows": "win32"}


def table(leg: str = sys.platform) -> dict:
    """``{suite: {"parts", "files", "beside_the_first_s"}}`` of one leg. A workstation has Linux's, and Windows' of a suite that
    Linux runs whole."""
    legs = json.loads(TIMES.read_text(encoding="utf-8"))
    return legs.get(leg) or {**legs["win32"], **legs["linux"]}


def names(leg: str) -> list:
    """Every part of a leg's split suites, as the workflow's matrix has them."""
    return [f"{suite}-{number}" for suite, of in table(leg).items() for number in range(1, of["parts"] + 1)]


def files_of(root: Path, patterns=("test_*.py", "*_test.py")) -> list:
    """The files pytest would collect below ``root``."""
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*.py")
                  if any(fnmatch.fnmatch(path.name, pattern) for pattern in patterns))


def deal(files: list, of: dict) -> dict:
    """``{file: its part}``, the parts counted from 1."""
    seconds, full = of["files"], [of.get("beside_the_first_s", 0.0)] + [0.0] * (of["parts"] - 1)
    dealt = {}
    for file in sorted(files, key=lambda file: (-seconds.get(file, UNLISTED_S), file)):
        least = full.index(min(full))
        full[least] += seconds.get(file, UNLISTED_S)
        dealt[file] = least + 1
    return dealt


class Part:
    """The pytest plugin: what another part runs is not even imported."""

    def __init__(self, root: Path, suite: str, name: str) -> None:
        import pytest

        self._name, self._root = name, root
        its = [part for part in names(sys.platform) if part.startswith(f"{suite}-")]
        if name not in its:
            raise pytest.UsageError(f"--proof-part={name}: the parts of this root are {', '.join(its) or 'none'}")
        dealt = deal(files_of(root), table()[suite])
        self._others = {root / file for file, number in dealt.items() if name != f"{suite}-{number}"}
        self._all = len(dealt)

    def has(self, file: str) -> bool:
        return self._root / file not in self._others

    def pytest_ignore_collect(self, collection_path):
        return True if collection_path in self._others else None

    def pytest_report_header(self):
        return f"proof part {self._name}: {self._all - len(self._others)} of {self._all} files"


def times_of(run: Path) -> dict:
    """``{(leg, suite): {file: seconds}}`` of one run's downloaded artifacts."""
    found: dict = {}
    for report in sorted(run.glob("native-proof-*/*.xml")):
        _native, _proof, leg, *_part = report.parent.name.split("-")
        if report.stem not in ("native", "server"):
            continue
        files = found.setdefault((LEGS[leg], report.stem), {})
        for case in ET.parse(report).getroot().iter("testcase"):
            words = (case.get("classname") or case.get("name")).split(".")       # a module that skips itself has no class
            below = words[words.index("tests" if report.stem == "native" else "test") + 1:]
            module = next(at for at, word in enumerate(below) if word.startswith("test_") or word.endswith("_test"))
            file = "/".join(below[:module + 1]) + ".py"
            files[file] = files.get(file, 0.0) + float(case.get("time"))
    return found


def main(runs: list) -> int:
    legs, measured = json.loads(TIMES.read_text(encoding="utf-8")), [times_of(Path(run)) for run in runs]
    for leg, suites in legs.items():
        for suite, of in suites.items():
            its = [run[leg, suite] for run in measured if (leg, suite) in run]
            if its:
                worst = {file: max(run.get(file, 0.0) for run in its) for file in sorted(set().union(*its))}
                of["files"] = {file: round(seconds) for file, seconds in worst.items() if seconds >= UNLISTED_S}
            full = [of.get("beside_the_first_s", 0)] + [0] * (of["parts"] - 1)
            for file, number in deal(list(of["files"]), of).items():
                full[number - 1] += of["files"][file]
            print(f"{leg} {suite}: {', '.join(f'{seconds:.0f} s' for seconds in full)}")
    TIMES.write_text(json.dumps(legs, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
