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

REPO = Path(__file__).resolve().parents[3]
MANAGER = REPO / "physical_ai_tools" / "physical_ai_manager"
CLOUD = {"REACT_APP_SUPABASE_URL": "https://supabase.lesson.invalid", "REACT_APP_SUPABASE_ANON_KEY": "lesson-anon-key",
         "REACT_APP_CLOUD_API_URL": "https://api.lesson.invalid"}
STUDENT = {"REACT_APP_MODE": "student", "REACT_APP_ALLOWED_POLICIES": "act", "REACT_APP_BUILD_ID": "lesson", "PUBLIC_URL": ""}
BUILD_S = 600                            # 2 s on a workstation


def build(folder: Path) -> Path:
    """``folder``: new or empty. Needs the page's own packages (``npm ci`` in ``physical_ai_manager``)."""
    environment = {name: value for name, value in os.environ.items() if not name.startswith("REACT_APP_")}
    vite = MANAGER / "node_modules" / "vite" / "bin" / "vite.js"
    made = subprocess.run([shutil.which("node") or "node", str(vite), "build", "--outDir", str(folder), "--emptyOutDir"], cwd=MANAGER,
                          env={**environment, **STUDENT, **CLOUD}, capture_output=True, text=True, encoding="utf-8", timeout=BUILD_S)
    if made.returncode != 0:
        raise RuntimeError(f"the page was not built: {made.stdout[-2000:]}{made.stderr[-2000:]}")
    (folder / "version.json").write_text(json.dumps({"buildId": STUDENT["REACT_APP_BUILD_ID"]}), "utf-8")
    files = sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())
    (folder / "web-manifest.json").write_text(json.dumps({"files": files}), "utf-8")
    return folder


if __name__ == "__main__":
    print(build(Path(sys.argv[1]).resolve()))
