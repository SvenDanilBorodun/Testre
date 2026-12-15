---
id: D-20261220-durable-specs-in-docs-specs
date: 2026-12-20
status: accepted
decided-by: owner
title: Durable specs live in a tracked docs/specs/; docs/plans/ tracks nothing
---

# Durable specs live in a tracked docs/specs/; docs/plans/ tracks nothing

## Context
Three spec folders (the native app and firmware, smooth motion, dataset fidelity; 96 files) were
force-added inside the gitignored `docs/plans/`. A force-add there also tracks every session file
lying beside the spec (876 ignored files sat in the native folder of the main checkout), and the
fence against it named only two directory names (verifier finding VM-4).

## Options
- A: keep them where they are, with an allowlist fixture of the tracked paths.
- B: move them to a tracked `docs/specs/`; `docs/plans/` tracks nothing (a test holds it).
- C: keep the two-name denylist.

## Decision
Owner, 2026-12-20, Q-VM1: B. The three folders move to `docs/specs/` with every reference to them
(the owner's OK for this cross-layer rename); `docs/plans/` is throwaway again and tracks nothing.

## Consequences
`robotis_ai_setup/tests/test_docs_decisions.py` holds `git ls-files docs/plans` empty and no
scratch or simulator output under `docs/specs/`. A checkout that fast-forwards over the move deletes
the tracked copies under `docs/plans/<folder>/` and writes them under `docs/specs/`; its untracked
session files stay where they are. A spec cited at its old path resolves only in history.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked), „2026-12-20, answers after the
four verifiers"; `VERIFY-V-MEM.md` (untracked), Q-VM1.
