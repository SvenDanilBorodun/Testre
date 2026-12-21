---
id: D-20261221-tower-2-41-14-stage2-linear
date: 2026-12-21
status: accepted
decided-by: owner
title: Tower 2.41.14: stage 2 of the recorded tower picture is INTER_LINEAR, decided now; W-G1 no longer picks it
amends: D-20261220-tower-d30-build-spec-accepted
---

# Tower 2.41.14: stage 2 of the recorded tower picture is INTER_LINEAR, decided now; W-G1 no longer picks it

## Context
The build spec left the stage-2 interpolation of the tower camera's reduction (`scene_split.STAGE2_INTERP`, the 720 × 540 crop of the half-size image to 640 × 480) provisional at `'area'` (INTER_AREA) until W-G1, the owner's CPU measurement on an Orange Pi, kept it or switched to `'linear'`; D30 kept that gate. The window research (2026-12-21) measured INTER_AREA at about 9 × the stage-2 CPU of INTER_LINEAR (≈ 3.6 against ≈ 0.4 ms per frame on a Mac) for 0.14 dB (42.50 against 42.36 dB against the ideal 2.25 area mean), while the recording's h264 CRF 30 removes 4–6 dB.

## Options
- Switch to `'linear'` now (question Q1).
- Wait for W-G1 to decide it on CPU alone.

## Decision
Owner (2026-12-21, as relayed by the conductor: „Q1: switch `STAGE2_INTERP` to `'linear'` now. W-G1 no longer decides stage 2.“): both `scene_split` twins carry `STAGE2_INTERP = 'linear'`; the profile ids are q 80 `9ea91e4e21e0` (Windows) and q 95 `2596ef50c5e3` (Pi); `scene_provenance.FRAMING_TEMPLATES` appends the linear template under the same framing name as the area one, so the two never refuse each other.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). The area ids `1c54ab754981` / `6fd28036e598` never shipped. W-G1 still measures the Pi node's CPU for RG-6, and nothing switches on its number. INTER_LINEAR gives the same bytes on every build the product runs (measured: CI's x86_64 4.10.0.84, x86_64 Linux 5.0.0.93 — the GUI's pin, whose Windows wheel carries no KleidiCV —, the Pi arm image's apt 4.6.0 on aarch64), so Windows and Pi outside frames of one capture stay byte-equal. Only aarch64 wheels whose HAL is ARM's KleidiCV 26.x (OpenCV 5.0's aarch64 wheels, which no product build ships) round it at most one level apart in about half the pixels; the split test picks that second golden pair by the KleidiCV version. `'area'` stays the one alternative a single constant selects. Amends D30's W-G1 gate.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder): `RESEARCH-WINDOW-2.41.14.md` and its `research_window/` probes; the conductor's round-4 message of 2026-12-21.
