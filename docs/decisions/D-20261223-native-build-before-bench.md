---
id: D-20261223-native-build-before-bench
date: 2026-12-23
status: accepted
decided-by: owner
title: Everything left of the native app is built now; the bench tests come after it
supersedes: D-20261215-hold-until-bench
amends: D-20261222-native-parts-without-bench-start
---

# Everything left of the native app is built now; the bench tests come after it

## Context
Since 2026-12-15 every native package waited for the owner's bench results; five were released on 2026-12-22 and are merged. 24 app packages, 5 board packages and the bench programs are left before the pilot. No missing measurement stops their coding: most outside gates of the specs are approvals, and a value a bench measures has a design value today. The owner was told the risk of testing last: a failed 2-hour hold changes the home position, the tower distances and the arm check (days of rework), and a bus slower than 100 cycles per second changes the timing of the board and the arm link (medium).

## Options
- Keep the hold until the first bench results.
- Build everything that is left now, bench at the end, then correct with the results.

## Decision
Owner, asked „Can we do the end-to-end coding, so implementing everything what is left to the final end, starting now without the bench results, and when everything is done, I do the bench results and we add, change or improve with the bench results.“ and, after the plan, the risk table and the order: „Start now.“

## Consequences
- A gate that is a bench or a Rule §2 sign-off no longer holds a merge of a native package; it holds the first release that reaches a school. `main` cannot ship the native app meanwhile (`.github/release-mode` is `cloud-only`).
- A value a bench measures is built with today's or a careful design value and is listed as not measured. The release signing of the board image and the build of the installer refuse while the list has an entry.
- A new safety stop (the board's collision stop, the stop for a blocked joint, the runaway stop) stays an unmerged, held pull request until the owner signs it after its bench.
- Not before the bench: the freeze of the board protocol (B18), the first signed board image, every sign-off. Not before the school trial: the removal of the WSL product from `main` (C7-06 and after).
- Tags, W1, W6, Modal deploys, Railway variables, secrets, rulesets, cloud API deploys of these packages and changes to the release workflows are still asked one by one. The tower release 2.41.14 is not part of this decision.
