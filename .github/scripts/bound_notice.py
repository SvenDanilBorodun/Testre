#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The last step of ci.yml's long jobs: a job that took over half of its bound says so at the run.

    python3 -I .github/scripts/bound_notice.py      # GITHUB_JOB is GitHub's own

A bound is at least twice the worst measured time (owner rule 2026-12-13). The bound is read from ci.yml, the job's
age from its checkout, the first step of each and the only one that writes ``.git/HEAD``. A long job never fails for it.
"""

import os
import re
import time


def bound_s(workflow: str, job: str) -> int:
    body = re.search(rf"^  {re.escape(job)}:\n((?:    .*\n|\n)*)", workflow, re.M).group(1)
    return 60 * int(re.search(r"^    timeout-minutes: (\d+)", body, re.M).group(1))


def main() -> None:
    job = os.environ["GITHUB_JOB"]
    with open(".github/workflows/ci.yml", encoding="utf-8") as fh:
        bound = bound_s(fh.read(), job)
    took = time.time() - os.stat(".git/HEAD").st_mtime
    print(f"{job}: {took:.0f} s of its bound of {bound} s")
    if 2 * took > bound:
        print(f"::notice title=Raise a bound::{job} took {took:.0f} s of its bound of {bound} s, over half: raise the "
              "bound, with this time and run in the comment beside it (.github/workflows/ci.yml)")


if __name__ == "__main__":
    main()
