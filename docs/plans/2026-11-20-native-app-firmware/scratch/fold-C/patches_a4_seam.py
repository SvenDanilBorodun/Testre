import pathlib
p = pathlib.Path('SPEC-C-appendix-system-api.md')
t = p.read_text(encoding='utf-8')
def rep(old, new, count=1):
    global t
    assert t.count(old) == count, (t.count(old), old[:80])
    t = t.replace(old, new)

rep("""- **Secrets on stdin, never in `argv` or the environment**: the first stdin lines carry the internal
  secret, the one-time key, the capture preamble, the arm link's IPC credentials.""",
"""- **Secrets on stdin, never in `argv` or the environment**: the first stdin lines carry the internal
  secret, the one-time key, the capture preamble. (The arm link needs none: its IPC is a pre-connected
  pipe, below.)
- **The arm link's IPC is spec B's, exactly (seam, `scratch/fold-seam.md` §1 = SPEC-B §8.2 rev. 4).** The
  station creates ONE `multiprocessing.Pipe(duplex=True)` per arm-link process, starts the ARM LINK first
  with one end (`python -I -m edubotics_armlink --ipc-handle <int> …`), then the ROBOT TIER with the other
  end (its number in the tier's `argv`; the tier builds `ArmLinkClient.from_handle(<int>)`), and then
  **closes both of its own copies** — with them open a dead peer is never seen (spec B's probe). Each end
  is handed over as an inheritable handle in the child's explicit handle list
  (`STARTUPINFO(lpAttributeList={'handle_list': [h]})`, `close_fds=True`; POSIX `pass_fds`). No pipe
  name, no listener, no authkey. One client per arm-link process: the station restarts the arm link and
  the robot tier AS A PAIR, and its own short-lived client (`ArmLinkClient.from_connection(conn)`) always
  gets a NEW arm-link process.""")

rep("""| „Stoppen" / window close, robot tier **dead or hung** (owner **R7**, Rule §2) | after `ROBOT_TIER_STOP_BUDGET_S` (40 s) the station kills the tier and ends the arm-link process (the board latches and holds); it then starts a SHORT-LIVED arm-link process of which the station itself is the one client, reads one follower sample, computes the fall direction""",
"""| „Stoppen" / window close, robot tier **dead or hung** (owner **R7**, Rule §2) | after `ROBOT_TIER_STOP_BUDGET_S` (40 s) the station kills the tier and FIRST ends the running arm-link process (it holds both COM ports exclusively; the board holds the arm and latches by mode 1.0 s later, an idle HOLD latches nothing — seam §1); it then starts a SHORT-LIVED arm-link process paired with the station itself, reads one follower sample, computes the fall direction""")

rep("""heartbeats stop, **no torque change**. The board's watchdog latches and holds within 1.0 s, and spec B's rule switches torque off after 5 minutes without a heartbeat (owner R5; the arm then falls limp where it is) | `test_session_end.py` |""",
"""heartbeats stop, **no torque change**. The board's watchdog latches and holds within 1.0 s, and spec B's rule switches torque off `T_IDLE_TORQUE_OFF_S` = 300 s after the last heartbeat (owner R5; latch `IDLE_TORQUE_OFF`, event `idle_torque_off`; the arm then falls limp where it is — the user guide says so, and that a V1 may fall back toward the tower) | `test_session_end.py` |""")

rep("""`arm: {follower: {state, code, message}, leader: {state: "found" \\| "missing" \\| "refused", code, message}, torqued: bool \\| null}` (spec B's verdict sentences, unchanged)""",
"""`arm: {follower: {state, code, message}, leader: {state, code, message}, torqued: bool \\| null, partial_samples: int}` (`state` and `code` are spec B's `on_link_state` values as they are — `ok`, `absent`, `lost`, …; a kit without a leader reads `leader: {state: "absent", code: "leader_absent"}`, which is NOT an error; `message` is spec B's sentence for a displayed code, unchanged, else empty; `partial_samples` is the arm link's count of half-failed reads, seam §3)""")

rep("""without a leader `leader-enable` answers 409 with spec B's sentence for the missing leader | session |""",
"""without a leader `leader-enable` answers 409 with spec B's sentence for `leader_absent` | session |""")

rep("""The same path serves `POST /environment/stop` when no tier runs and the arm is still torqued. Nothing is glided: no planner runs without the node""",
"""The same path serves `POST /environment/stop` when no tier runs and the arm is still torqued (within the five minutes before the board's own `idle_torque_off`). Nothing is glided: no planner runs without the node""")
p.write_text(t, encoding='utf-8')
print('ok')
