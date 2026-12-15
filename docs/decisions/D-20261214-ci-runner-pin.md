---
id: D-20261214-ci-runner-pin
date: 2026-12-14
status: accepted
decided-by: owner
title: Every CI runner label is pinned; a weekly canary watches the newest images
---

# Every CI runner label is pinned; a weekly canary watches the newest images

## Context
`ubuntu-latest` moved every Linux job from Ubuntu 24.04 to 26.04 between 2026-11-12 and 2026-11-15 without a commit, the release builds and production deploys included.

## Options
- Keep the moving labels.
- Pin x86 Linux to `ubuntu-26.04`, the opi legs to `ubuntu-24.04-arm`, Windows to `windows-2025`, with a weekly canary on the newest images.

## Decision
Pin the labels (x86 Linux `ubuntu-26.04`, the 24.04-arm legs stay, Windows `windows-2025`); the weekly canary (`canary-latest-images.yml`) runs on the moving labels. `robotis_ai_setup/tests/test_ci_runner_labels.py` holds the set.

## Consequences
A later move is a deliberate pull request. `release/2.41` carries the same pins (PR #156).

## Source
`HANDOFF-2026-12-14.md` §5 (untracked, the main checkout's plan folder); PR #155.
