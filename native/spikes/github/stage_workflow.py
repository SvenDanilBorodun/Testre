# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Stage the Windows spike workflow onto a spike branch with the repository's CURRENT action pins
(review CI-R2, decision Q18).

Dependabot updates the actions of ``.github/workflows/`` only, never the draft
``native/spikes/github/windows-spikes.yml``, so the draft's own SHAs go stale every week. They never
run as written: this script copies the draft to OUT and replaces every ``uses: <action>@<ref>  # vX``
with the repository's one pin for that action and its version comment, read from
``.github/workflows/*.yml`` (a ``windows-spikes.yml`` there, an earlier staged copy, is not a source).
Every other line is copied as it is.

    python3 native/spikes/github/stage_workflow.py .github/workflows/windows-spikes.yml

Refused (exit 1, nothing written): an action the repository does not pin to a 40-hex commit, an action
it pins with more than one commit, a ``uses:`` the line rule cannot read, OUT being the draft itself.
Stdlib only.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DRAFT = os.path.join(HERE, "windows-spikes.yml")
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
STAGED_NAME = os.path.basename(DRAFT)

# ``uses: owner/repo[/path]@<ref>`` on a line of its own (optionally a list item), an optional comment.
USES = re.compile(r"^(?P<lead>\s*(?:-\s+)?uses:\s*)(?P<action>[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)@(?P<ref>[^\s#]+)"
                  r"(?P<gap>\s*)(?P<comment>#.*)?$")
SHA = re.compile(r"^[0-9a-f]{40}$")


class StageError(Exception):
    pass


def repo_pins(repo=REPO):
    """action -> {sha: version comment} over the repository's workflows (never a staged copy)."""
    pins = {}
    for path in sorted(glob.glob(os.path.join(repo, ".github", "workflows", "*.yml"))):
        if os.path.basename(path) == STAGED_NAME:
            continue
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                m = USES.match(line.rstrip("\r\n"))
                if m and SHA.match(m.group("ref")):
                    pins.setdefault(m.group("action"), {}).setdefault(m.group("ref"), m.group("comment") or "")
    return pins


def stage_text(draft_text, pins):
    """The draft with every ``uses:`` re-pinned; (text, [(action, old ref, new sha)])."""
    out, changes = [], []
    for line in draft_text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        end = line[len(body):]
        if re.match(r"^\s*(?:-\s+)?uses:", body):
            m = USES.match(body)
            if not m:
                raise StageError(f"a uses: line the stage rule cannot read: {body.strip()!r}")
            action = m.group("action")
            if action not in pins:
                raise StageError(f"{action} is not pinned to a commit in .github/workflows/*.yml")
            if len(pins[action]) != 1:
                raise StageError(f"{action} is pinned with {len(pins[action])} commits in .github/workflows/*.yml; "
                                 "the repository must agree on one first")
            sha, comment = next(iter(pins[action].items()))
            body = f"{m.group('lead')}{action}@{sha}" + (f"  {comment}" if comment else "")
            changes.append((action, m.group("ref"), sha))
        elif "uses:" in body.split("#", 1)[0]:
            raise StageError(f"a uses: the stage rule cannot read: {body.strip()!r}")
        out.append(body + end)
    return "".join(out), changes


def stage(out_path, repo=REPO, draft=DRAFT):
    if os.path.abspath(out_path) == os.path.abspath(draft):
        raise StageError("OUT is the draft itself")
    with open(draft, encoding="utf-8") as fh:
        text, changes = stage_text(fh.read(), repo_pins(repo))
    folder = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".stage-", suffix=".yml", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp, out_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return changes


def main(argv=None):
    p = argparse.ArgumentParser(description="Copy the spike workflow draft with the repository's current action pins.")
    p.add_argument("out", help="where to write the staged workflow, e.g. .github/workflows/windows-spikes.yml")
    p.add_argument("--repo", default=REPO, help="the repository root whose .github/workflows/ hold the pins")
    a = p.parse_args(argv)
    try:
        changes = stage(a.out, a.repo)
    except (StageError, OSError) as exc:
        print(f"stage_workflow.py: {exc}", file=sys.stderr)
        return 1
    for action, old, new in sorted(set(changes)):
        print(f"{action}: {'unchanged' if old == new else old[:12] + ' -> ' + new[:12]}")
    print(f"staged {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
