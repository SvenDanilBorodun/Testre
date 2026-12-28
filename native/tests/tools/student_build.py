# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The student build of the page, made as ``physical_ai_manager/Dockerfile`` makes it, with a cloud that is nowhere (RFC 2606's
``.invalid`` names resolve on no computer): whoever opens it answers for that cloud in the browser (``e2e/lesson.mjs``). And the
``web-manifest.json`` the station serves it by, which is C7-01's build's to write.

    python student_build.py <folder>
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import own_computer  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
MANAGER = REPO / "physical_ai_tools" / "physical_ai_manager"
CLOUD = {"REACT_APP_SUPABASE_URL": "https://supabase.lesson.invalid", "REACT_APP_SUPABASE_ANON_KEY": "lesson-anon-key",
         "REACT_APP_CLOUD_API_URL": "https://api.lesson.invalid"}
STUDENT = {"REACT_APP_MODE": "student", "REACT_APP_ALLOWED_POLICIES": "act", "REACT_APP_BUILD_ID": "lesson", "PUBLIC_URL": ""}
INSTALL_S, BUILD_S = 900, 600            # 10 s and 2 s on a workstation


def packages_for(sources: Path, work: Path) -> Path:
    """``sources``, an npm package of this repository, with its locked packages in it: as it lies there where somebody has installed them, else a
    copy below ``work``, since a checkout may be nobody's to write in."""
    if (sources / "node_modules").is_dir():
        return sources
    copy = work / sources.name
    shutil.copytree(sources, copy)
    # ``--ignore-scripts``: nothing of them runs here but what the tests start.
    made = subprocess.run([shutil.which("npm") or "npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"], cwd=copy, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=own_computer.way_out(), timeout=INSTALL_S)
    if made.returncode != 0:
        raise RuntimeError(f"{sources.name}: npm ci: {made.stdout[-2000:]}{made.stderr[-2000:]}")
    return copy


def build(folder: Path, manager: Path = MANAGER) -> Path:
    """``folder``: new or empty. ``manager``: ``physical_ai_manager`` with its packages (``npm ci``)."""
    environment = {name: value for name, value in os.environ.items() if not name.startswith("REACT_APP_")}
    vite = manager / "node_modules" / "vite" / "bin" / "vite.js"
    made = subprocess.run([shutil.which("node") or "node", str(vite), "build", "--outDir", str(folder), "--emptyOutDir"], cwd=manager,
                          env={**environment, **STUDENT, **CLOUD}, capture_output=True, text=True, encoding="utf-8", timeout=BUILD_S)
    if made.returncode != 0:
        raise RuntimeError(f"the page was not built: {made.stdout[-2000:]}{made.stderr[-2000:]}")
    (folder / "version.json").write_text(json.dumps({"buildId": STUDENT["REACT_APP_BUILD_ID"]}), "utf-8")
    files = sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())
    (folder / "web-manifest.json").write_text(json.dumps({"files": files}), "utf-8")
    return folder


if __name__ == "__main__":
    print(build(Path(sys.argv[1]).resolve()))
