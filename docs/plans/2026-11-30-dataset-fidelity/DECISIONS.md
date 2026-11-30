# Owner decisions — dataset fidelity (overrides PROPOSAL.md and REVIEW-CRITIC.md where they differ)

| # | Date | Decision | Owner's words |
|---|---|---|---|
| D1 | 2026-11-30 | **The identical rule.** Recording and inference pick observations by ONE rule, LeRobot's: at each decision instant the newest sample of every source at or before it (PROPOSAL.md option B1, `observation_at`, the "grid" rule of WP-3, plus WP-2 at inference). The critic's alternative "B3" (phase-locked images, arm data at the slot instant) is not taken. Accepted cost: the repeat/skip pairs the critic measured (≈ 5–15 % of frames, in bursts), which the running robot also sees. | „i want to take the identical rule idea" |

Applied in `PROPOSAL.md` revision 2 (2026-11-30): every required fix of `REVIEW-CRITIC.md`, WP-4 withdrawn
from this round. Carried into spec C as IDEA-C2 (local commit on `docs/native-specs-ideas`).

Still open for the owner (PROPOSAL.md revision 2, "Still open"):
1. WP-3's default: `grid` on from the start, or `phase` until the evidence is in (the critic requires `phase`).
2. Landing: before the `release/2.41` cut (in 2.41.4), or a later 2.41.x on `release/2.41` plus `main`.
3. WP-4 (`time_from_start = 0`): redo it (Drive Mode 4 model, discontinuity cases, 100 Hz interpolation
   weighed, safety review), or drop it.
4. A resumed dataset recorded under the other rule: refuse (proposed) or warn.
