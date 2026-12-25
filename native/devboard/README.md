# native/devboard — development and CI doubles (never shipped)

`edubotics_devboard` simulates the hardware the native kit talks to, so the firmware kernel (B08),
the provisioning tool's board transport (B11) and the bench tools (B02) can be proven in CI. Stdlib only, but for the serial line, which has pyserial open it.

| Module | What |
|---|---|
| `feetech_sim.py` | The Feetech STS servo bus, byte by byte on an injected clock (B06; appendix protocol §9): `SimBus` (`send`/`recv` in the firmware HAL's shape), `FakeSerial` (pyserial-shaped, for the bus module's `FeetechBus`), `SimServo` (register file, EEPROM with `Lock`, power cycle, the window clamp, the naive position loop with the planner variants `vc` and `none`, load and overload), the fault rules and the arm builders `v1_arm` / `leader_arm`. `LateSerial`: the same port behind a PC that hands answers over late, in the line's order. |
| `arm_cases.py` | The 12 enumerated arms of the torque choke point (B02, B08): data, a script-only reply serial and a `SimBus` loader. |
| `driver_harness.py` | Today's V1 driver node and provisioning tool, unchanged and read-only (the files `native/protocol/reference_paths.py` names), on a simulated clock. |
| `softboard.py` | The soft board (B08; appendix protocol §9.3): the firmware core with the kernel (`libbpkernel`, a plain `-O1 -g` build, through ctypes) on a `SimBus` (or a real plain adapter through pyserial), on the bus's injected clock; a test host, a pyserial-shaped port, `socket://127.0.0.1:<port>`; injected IO0, flash durations, a hung bus task, a link task held up or without room, resets with a fresh `boot_id`, and a `core/` with a planted fault (`core=hostbuild.core_with(…)`); every scenario can record a `*.bptrace` that `native/firmware/host/trace_replay.c` replays in the sanitised build. For a host program under test (B13a's board client): the log of every frame the board received, ACKs delivered late or never (`answer_late`), an injected LOG frame, the host's clock on the board's time line and `ShiftedSoftBoardSerial` (the board as a firmware of another protocol range); none of them enters the trace. |
| `rig.py` | A test rig around the soft board: a host session, a heartbeat that runs by itself, commands with their ACKs, the goal and torque writes the bus saw, the trace replay. |
| `armlink_rig.py` | B13's rail on the soft board, and today's driver as its oracle (`DriverRail`). |
| `teleop_rig.py` | B14's world on one injected time line: the engine (the real `ArmLinkClient` without threads), the arm link's core (`ArmLink`, stepped), the soft board on the simulated V1 and a simulated leader whose bus runs on the board's clock (`BoardDrivenClock`); a port that can be pulled or that rewrites HELLO_ACK `features` (a firmware update). |
| `armlink_child.py` | The arm link's real `main` as a child process on a real pipe end, the soft board in it on a `PacedClock` (simulated time paced by the wall clock: a `RealClock` makes every tick look overrun) behind a thread-safe `WallPort`; reports its switch interval, open files and temp directory. B14's `RealProcess` tests. |
| `children.py` | A module of `native/` as a real child with ends of its parent's pipes, started as the station starts one, on POSIX and on Windows. |
| `serial_line.py`, `protocol_pipe.py` | A line the system carries with a simulated device at its far end, which any process opens by name and whose cable can be pulled and put back: a pseudo-terminal, on Windows a named pipe under pyserial's own Windows port. The docstring says what no line shows. |
| `long_run.py` | A day in the classroom on the simulated arms, by hand, hour after hour: memory, handles, threads and punctuality of the arm link's process and the app's client, judged by their trend. `--plant` proves that the run sees a leak. |

**On Windows** the soft board builds with MinGW-w64's GCC as `cc.exe` on PATH (`native/firmware/host/hostbuild.py`); the arm
link's tests run there in the native proof (`native/tests/test_arm_link_suites.py`).

Every simulator value the vendor does not document is marked ASSUMPTION where it is set; the bench
records (B1 bus timing, B7 the goal-write auto-torque, B9 the register dump, LEADER-LIMP) and the
motion gates X1, X2 and X10 replace them.

```bash
cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_feetech_sim*.py' -v
cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_kernel_*.py' -v
cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_armlink_board_*.py' -v
cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_armlink_*.py' -v
```
