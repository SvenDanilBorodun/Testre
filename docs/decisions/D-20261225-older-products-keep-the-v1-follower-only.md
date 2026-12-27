---
id: D-20261225-older-products-keep-the-v1-follower-only
date: 2026-12-25
status: accepted
decided-by: conductor
title: The WSL product's and the Pi's own V1 rows stay follower-only while the native app's V1 records
supersedes:
superseded-by:
amends:
amended-by:
---

# The WSL product's and the Pi's own V1 rows stay follower-only while the native app's V1 records

## Context
Spec C's C5-01 lets the V1 family record, edit and train, and asks for the same values in the three copies of the robot registry (the server's, `gui/app/constants.py`, `pi_agent/constants.py`). In the two older products `scan_requires_leader` is `not follower_only`, and their generators refuse a start without a leader for every robot that needs one: with the flag turned round, each V1 kit without a leader, which is every kit that exists, could not start any more. Neither of the two has the arm bridge that reads and dates a leader.

## Options
- The spec's: all three rows alike, and a leader-less V1 refused by the older products.
- The server's row alone; the two others stay, and the lockstep test names every difference.

## Decision
The conductor's (2026-12-25), on the builder's proposal: the second. `main`'s server is the native app's since 3.0.0, the WSL product ships from `release/2.41` with its own server row.

## Consequences
- `robotis_ai_setup/tests/test_robot_profile_lockstep.py::NATIVE_ONLY` lists the V1's differing fields with both values; any other difference fails.
- The Pi's page and the Windows setup look as before for a V1.
- Goes when the older products' rows go, or when one of them learns to read a V1's leader.
