## 1. Verdict

Spec B's architecture is right and most of it is carefully proven: a small safety kernel next to the servos, a
portable C core held to today's driver by full-domain vectors and mutants, a heartbeat that proves the deciding
process (not a pipe), stop-and-hold on link loss, the arm link as its own process. Every number I recomputed holds
(golden PROBE, CRC, layout sizes, bus time, T_stop, gravity at HOME, partitions, the ClockMap backlog result), and
today's driver suite still passes (`Ran 324 … OK`).

It is **not ready to code as written**. Round 1 found the two blockers (the joint-4 runaway false trip, F-01; the
passthrough that cannot be unlocked on an unprovisioned arm, F-02) and I confirm both independently. This round adds
**five update- and recovery-path defects round 1 did not see**, each of which would ship a firmware that cannot be
fixed in the field or resumes motion by itself: the DFU resume field cannot express its own resume point (N3, a
frozen layout), the bus monitor resets the board 200 ms after a passthrough unlock (N5), a firmware two protocol
versions behind can never be updated (N6), a board reset adopts a held arm without a latch so the next chunk moves it
(N7), and no DFU is possible in `PROVISION_FAULT`/`BUS_SILENT`, which breaks the roll-forward D-B10 relies on (N1,
extending F-02); plus the link-loss bench that cannot run on `prod` (N12). Of round 1's 32 findings I confirm 28,
correct 4 (none refuted). The consolidated list (§5) has 54 fixes: 2 blockers, 15 majors, 32 minors, 5 nits; 13 of
them must change a frozen-at-B01 layout or rule and so come first. Three should go to the owner (§5.0).

---

