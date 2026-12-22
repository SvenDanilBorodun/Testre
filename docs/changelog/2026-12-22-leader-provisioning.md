# 2026-12-22 — The provisioning tool sets up the leader (spec B's B11, the leader half)

The owner released the leader half of B11 while the board half still waits for B10, and asked that one servo
each of the C001, C044 and C046 be measured before a set is ordered. `tools/feetech_provision.py` now takes
`--role leader` (the follower's sequence with `Max_Torque_Limit` 0), and two one-servo subcommands for the
samples and for assigning ids before assembly, `assign-id` and `limp-loose`; `native/bench/leader_limp_check.py`
is bench LEADER-LIMP. Every provision of either role now reads every provisioned register once more after the
re-lock. The follower's write bytes did not change: the stream of the tool before the change is recorded in
`robotis_ai_setup/tests/fixtures/provision_follower_stream.json`, and the new one must equal it plus READs.

What the build found, that the rules now say:

- The follower and the leader of one kit would share the record's key (`arm_serial`, the table's primary key):
  a leader provisioned under the kit's sticker serial would have replaced the follower's record. A leader is
  stored as `<serial>-leader`.
- `limp-loose` on a provisioned follower spare would leave `Max_Torque_Limit` 0 in a servo whose windows pass
  the driver's boot probe, which does not read register 16. It writes only a servo with the factory window.
- The arm spec's `LEADER_ACCEPTED_MODELS` narrows to 777 (the O4 leader is C001 on every joint), so the bus
  simulator's `leader_arm` is now that leader on 6 V, not the V1's mix of models.

The independent check of the first commit found two ways to a wrong result, both fixed before the merge:

- `assign-id` could give a limp leader servo a follower id; the driver's boot probe does not read register 16,
  so the arm booted with a joint that had no torque. Such a servo gets no follower id now.
- The limp bench passed a servo that was not limp when its torque was never switched on (the write acknowledged
  but not applied, or a supply dip). Every reading of the move must now show the torque on.

Also from it: a lost reply in the new read-back ended a follower run the old tool finished (it is asked again
now); a supply dip that lost no packet left later writes in RAM only, which no read can see (a re-lock that finds
Lock already 1 stops for a power cycle); a slow EEPROM commit left a late acknowledgement on the wire, so every
later request read the reply to the one before it.
