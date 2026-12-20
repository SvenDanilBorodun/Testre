---
id: D-20261220-safety-poster-print-shop-a3
date: 2026-12-20
status: accepted
decided-by: conductor
title: The safety poster is printed A3 by the print shop, laminated, one per station, in the kit
amends: D-20261220-safety-poster-per-station
---

# The safety poster is printed A3 by the print shop, laminated, one per station, in the kit

## Context
The poster existed only as a file in the repository (re-verifier RV-PROD, RVP-7): nothing brought it
to a school, the app does not serve it, and the repository may become private. Its A4 body text
(x-height 2.5 mm) was legible only within about 0.75 m (RVP-6), and its Helvetica was named, not
embedded, which print shops commonly refuse.

## Options
- (a) The print shop prints it with the kit's other print files (the tower-kit spec's D26, kit-supplied prints), laminated, one per station.
- (b) The school prints it, from a copy the app serves like the Kamera-Tafel.
- (c) As built: the repository only.

## Decision
Conductor, 2026-12-20 (OQ-A of VERIFY-RV-PROD.md), derived from the owner's OQ-3 answer A („shipped
with each kit and posted at each station"): (a). Format A3 portrait: the rule heads readable at
1.5 m (x-height at least 0.2° of visual angle, about 5.3 mm), the explanations at the station; the
same PDF prints legibly on A4 for a replacement. The fonts are embedded (an OFL font, the output
byte-deterministic). Not served by the app (OQ-3's option C was not chosen). The owner may override.

## Consequences
`tools/generate_safety_page.py` renders A3 with two levels of type and embeds Inter Tight Regular and
Bold (`tools/fonts/`, derived from the teacher web's own OFL font); the kit guide lists the poster
with the print-shop files („fertig geliefert, laminiert, 1 pro Station“) and gives its order text.
The other print-shop PDFs still name Helvetica unembedded (KNOWN-ISSUES, with its trigger).

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked), „2026-12-20, conductor
decision (not the owner's): OQ-A of VERIFY-RV-PROD.md"; `VERIFY-RV-PROD.md` (untracked), RVP-6, RVP-7.
