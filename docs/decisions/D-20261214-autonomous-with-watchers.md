---
id: D-20261214-autonomous-with-watchers
date: 2026-12-14
status: accepted
decided-by: owner
title: Work autonomously without stopping, woken by watchers
---

# Work autonomously without stopping, woken by watchers

## Context
Green pull requests and finished workflow runs waited for the owner's next message.

## Options
- Advance only when the owner writes.
- Keep working between messages, woken by watchers on the pull requests and runs.

## Decision
Owner, 2026-12-14: "Make sure you work autonomous without stopping. So create good watchers".

## Consequences
Every open pull request has a monitor, a workflow run that is not pull-request CI has a background
wait, and at every wake the conductor first merges what is verified and green, then continues the
roadmap. Ask-first items still ask. Suspended for new native work by `D-20261215-hold-until-bench`, in force again since `D-20261223-native-build-before-bench`.

## Source
`STATE-2026-12-12.md` (untracked, the main checkout's plan folder), 2026-12-14.
