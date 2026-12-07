# native/devboard — development and CI doubles (never shipped)

`edubotics_devboard` simulates the hardware the native kit talks to, so the firmware kernel (B08),
the provisioning tool's board transport (B11) and the bench tools (B02) can be proven in CI. Stdlib only.

| Module | What |
|---|---|
| `feetech_sim.py` | The Feetech STS servo bus, byte by byte on an injected clock (B06; appendix protocol §9): `SimBus` (`send`/`recv` in the firmware HAL's shape), `FakeSerial` (pyserial-shaped, for the bus module's `FeetechBus`), `SimServo` (register file, EEPROM with `Lock`, power cycle, the window clamp, the naive position loop with the planner variants `vc` and `none`, load and overload), the fault rules and the arm builders `v1_arm` / `leader_arm`. |
| `arm_cases.py` | The 12 enumerated arms of the torque choke point (B02, B08): data, a script-only reply serial and a `SimBus` loader. |
| `driver_harness.py` | Today's V1 driver node and provisioning tool, unchanged and read-only (the files `native/protocol/reference_paths.py` names), on a simulated clock. |

Every simulator value the vendor does not document is marked ASSUMPTION where it is set; the bench
records (B1 bus timing, B7 the goal-write auto-torque, B9 the register dump, LEADER-LIMP) and the
motion gates X1, X2 and X10 replace them.

```bash
cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_feetech_sim*.py' -v
```
