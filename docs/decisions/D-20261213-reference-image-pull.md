---
id: D-20261213-reference-image-pull
date: 2026-12-13
status: accepted
decided-by: owner
title: The one image pull allowed: spec C's A6 reference by digest
---

# The one image pull allowed: spec C's A6 reference by digest

## Context
Spec C's differential proof (Appendix A6) needs the released amd64 server image as its reference.

## Options
- No pull of any project-named image (before).
- One pull, by digest, of exactly the reference.

## Decision
Owner, verbatim: "I give permission to use the exact which is needed." The pull is `ghcr.io/svendanilborodun/physical-ai-server:2.41.11` by digest (linux/amd64 manifest `sha256:5efe0cc2caf63bf799ab0f12595098996cadfbc6a76bc463a65295a04c64308c`).

## Consequences
Every other image named after the project or a person stays unpulled.

## Source
`DECISIONS-R1.md` (untracked, the main checkout's plan folder), „Owner answers 2026-12-13 (evening)".
