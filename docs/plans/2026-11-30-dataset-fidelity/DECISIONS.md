# Owner decisions — dataset fidelity (overrides PROPOSAL.md and REVIEW-CRITIC.md where they differ)

| # | Date | Decision | Owner's words |
|---|---|---|---|
| D1 | 2026-11-30 | **The identical rule.** Recording and inference pick observations by ONE rule, LeRobot's: at each decision instant the newest sample of every source at or before it (PROPOSAL.md option B1, `observation_at`, the "grid" rule of WP-3, plus WP-2 at inference). The critic's alternative "B3" (phase-locked images, arm data at the slot instant) is not taken. Accepted cost: the repeat/skip pairs the critic measured (≈ 5–15 % of frames, in bursts), which the running robot also sees. | „i want to take the identical rule idea" |
| D2 | 2026-11-30 | **The leader stays the newest reading at or before the slot instant** (§6 O2: unstamped → back-dated inside a delivery burst, as today; stamped natively → newest `t ≤ g`). A research conclusion the owner brought on 2026-11-30 proposed interpolating the leader between its readings before and after the instant (about 5 ms less average lag); it is **not** taken. The recorded action stays a real leader reading, as in LeRobot. The follower is unchanged too (the running robot also reads it 0–10 ms old). | „Keep last reading" |
| D3 | 2026-11-30 | **Resuming a dataset recorded under the other rule is refused in German, like D58** (WP-3 acceptance 10; closes open item 4). One rule stamp per dataset. Reason: students record real datasets only after the owner's go, so no real dataset ever spans both rules. | „Refuse, like D58" — „Student only start recording real dataset that they will use only after my go" |
| D4 | 2026-11-30 | **`grid` is the shipped default** (closes open item 1), but only after the no-rig sensitivity test (§9, run first) has run and its result is recorded. The rollback `EDUBOTICS_RECORD_RULE=phase` stays. | „On after quick no-rig test" |
| D5 | 2026-11-30 | **WP-2 (inference) and WP-3 (recording) ship in the same release.** This approves WP-2's reversal of owner decision C3 and WP-3's amendment of R5-1 (§12 items 1 and 2). WP-2 gets no rollback switch of its own: an image rollback undoes both. | „Same release" |
| D6 | 2026-11-30 | **Landing: hold the `release/2.41` cut.** This work ships from `main` as **2.41.6** through the normal pipeline, after Phase 0 (2.41.5); `release/2.41` is then cut from **`v2.41.6`** (closes open item 2; amends spec A's cut point, `SPEC-DECISIONS.md` Q1-D). Reconfirmed the same day, knowing it delays spec C's start (C4-00 waits for the cut) by one release while spec B is unaffected; when students start recording the real datasets they train on (today's app or the native app) is not decided yet. | „Hold the cut, ship 2.41.6" — „Today's app first (2.41.6)" |
| D7 | 2026-11-30 | **In this round:** WP-1 (the Windows camera clock) stays, and a critic re-checks PROPOSAL.md revision 3 before any code is written. The research conclusion's figures (20–67 ms today, 1–3 ms after, at most 7 ms) are not reproduced; this folder's own simulation (§4.1) stands. | „Keep WP-1 (Windows clock)", „Critic re-check before build" |
| D8 | 2026-11-30 | **Not this round:** WP-4 (`time_from_start = 0`) becomes its own safety-reviewed spec later (closes open item 3: not dropped, moved out); the research conclusion's "de-jittered variant" is not built, trigger: teachers find the Daten player's stutter from repeated/skipped frames disturbing. | „Record the two left-outs" |
| D9 | 2026-12-01 | **D3's consequence, confirmed (critic REVIEW-CRITIC-2 B1).** A dataset without the rule stamp counts as the old rule (`phase`), so after 2.41.6 no dataset recorded earlier can be continued under its old name; the student starts a new one. **Students are informed:** the German refusal says why and to choose a new dataset name, and the 2.41.6 release note tells teachers. | „confirm students will be informed" |

Applied in `PROPOSAL.md` revision 2 (D1, every required fix of `REVIEW-CRITIC.md`, WP-4 withdrawn) and
revision 3 (D2–D8). Carried into spec C as IDEA-C2. Re-judged with zero trust by `REVIEW-CRITIC-2.md`
(Opus 5.5, 2026-12-01): D1–D8 hold; one blocker (B1, which D9 answers in part), five majors, fourteen minors;
the rig measurements G3+ need not gate WP-3.

**Next (owner, 2026-12-01):** one final implementation spec, `SPEC-2.41.6.md` in this folder, folds
`REVIEW-CRITIC-2.md`'s fixes into the proposal; an independent end-to-end review verifies it; then the build,
shipping as 2.41.6 from `main` (2.41.5 is Phase 0's safe part, merged as `d8582b10`).

**Still open for the owner:** whether 2.41.6's hardware test before W6 includes the real-rig take check
`REVIEW-CRITIC-2.md` §3 recommends (one take on a Windows rig and one on a Pi, reading the `capture take` line).
