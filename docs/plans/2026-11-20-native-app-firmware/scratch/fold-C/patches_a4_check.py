"""Independent-check findings and the final seam terms in Appendix 4."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-appendix-system-api.md')

d.rep("         │    ├─ python -I -m physical_ai_server.daten.http_server --host 127.0.0.1 --port 0\n",
      "         │    ├─ python -I -m physical_ai_server.daten.http_server --host 127.0.0.1 --port 0 --native\n")
d.rep("""  A station that survives its host and hangs is found by the next start: `<user root>\\run\\station.lock`
  holds its pid and creation time, and a new host ends exactly that process (pid AND creation time AND
  image path must match) before it starts its own.""",
"""  A station that survives its host and hangs is found by the next start: `<user root>\\run\\station.lock`
  (written by the station at its start, C4-08a) holds its pid, creation time and image path, and a
  new HOST ends exactly that process (all three must match) before it starts its own. One owner of
  that step (C4-12) and one test (`test_host_supervisor.py`); a station never ends another process.
- **Budgets (named once, C4-08a's `supervisor.py`, held in order by `test_stop_budget.py`):** the
  node's finalize 30 s < `ROBOT_TIER_STOP_BUDGET_S` 40 s < `STATION_STOP_BUDGET_S` 120 s <
  `STATION_PARENT_GONE_BUDGET_S` 130 s.""")
d.rep("""  name, no listener, no authkey. One client per arm-link process: the station restarts the arm link and""",
"""  name, no listener, no authkey. The arm link waits `IPC_HELLO_WAIT_S` = 120 s for the robot tier's
  FIRST `I_HELLO` (spec B's final value; a begun frame has 2 s) and exits with code 4 otherwise, so the
  tier connects from its `bootstrap`, before it imports the node (C4-09), and an exit 4 is a failed
  start of the pair. One client per arm-link process: the station restarts the arm link and""")
d.rep("""`state` and `code` are spec B's `on_link_state` values as they are — `ok`, `absent`, `lost`, …; a kit without a leader reads `leader: {state: "absent", code: "leader_absent"}`, which is NOT an error; `message` is spec B's sentence for a displayed code, unchanged, else empty;""",
"""`state` and `code` are spec B's `on_link_state` values as they are — `ok`, `absent`, `lost`, …; `message` is spec B's sentence for a displayed code, unchanged, else empty — with ONE exception (owner R6): a kit without a leader reads `leader: {state: "absent", code: "leader_absent", message: ""}`, which is NOT an error, although `leader_absent` is a displayed code: its spec-B sentence („… wurde nicht gefunden …") is shown only where the student ASKED for the leader (`leader-enable`, a refused `teleop_on`), never as a standing row;""")
d.rep("""`kit: {scope: "machine" \\| "user", holder: <account or null>, arm_check: {present, created_utc, account} \\| null}` (B6)""",
"""`kit: {scope: "machine" \\| "user", holder: <account or null>, arm_check: {present, created_utc, account} \\| null}` (B6; `account` is the file's owner as the file system records it — who created the file —, `null` where it cannot be resolved; C4-11)""")
d.rep("""store in the kit state; `tower_v1` first runs the probe in the capture process and, on a refusal, stores `legacy` and answers the probe's returned reason UNCHANGED as `message` (Appendix 2 T3); the probe's one Protokoll line goes into the ring | **local** |""",
"""store in the kit state; `tower_v1` first runs the probe in the capture process and, on a refusal, stores `legacy` and answers the probe's returned reason UNCHANGED as `message` (Appendix 2 T3); the probe's one Protokoll line goes into the ring. Selecting `tower_v1` while the robot tier is up answers 409 („Bitte zuerst die Umgebung stoppen."): the bridge holds the camera the probe would open (C4-10 acceptance 4); `legacy` is stored for the next start at any time | **local** |""")
d.rep("""refused while anything runs, without both confirmations, or when the board's build number is not lower; progress by job id like `/update` | **local** |""",
"""refused while anything runs, without both confirmations, or when the board's build number is not lower; the station calls `torque_off()` first and starts the update only with torque mask 0 (spec B's final rule: a held arm, an idle HOLD included, is refused `dfu_state`); progress by job id like `/update` | **local** |""")
d.rep("""the arm rows show the arm link's verdict sentence unchanged (`agentStatus.arm`, C4-09);""",
"""the arm rows show `agentStatus.arm` (the data is C4-09's; this page change is C4-08b's): a row's `message` — the arm link's sentence, unchanged — when it is not empty, and for the leader state `absent` NO fault text but the R6 line below;""")
d.rep("""and when the reserve answers `"unknown_legacy"` on a V1 |""",
"""and — on `v1_studio` — when the reserve answers `dataset_robot_type: null` (an older training whose robot cannot be read, C5-07: the page disables Start with `OTHER_ROBOT_UNKNOWN_DE`'s wording, and the node refuses the same start anyway) |""")
d.save()
