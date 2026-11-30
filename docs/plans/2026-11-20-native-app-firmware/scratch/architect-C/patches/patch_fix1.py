from _p import Doc

a5 = Doc('SPEC-C-appendix-wp-phase4-5.md')
a5.rep(
    r'''  LeRobot). It loads `PKG/workflow/trajectory_builder.py` and `PKG/workflow/handlers/trajectory.py` by
  path; the node's `_trajectory_publisher`, `_hold_follower_at_measured_pose` and''',
    r'''  LeRobot). It imports `physical_ai_server.workflow.trajectory_builder` and
  `physical_ai_server.workflow.handlers.trajectory` from the checkout (both import and run without ROS
  and without LeRobot — CONFIRMED); it loads the node's `_trajectory_publisher`, `_hold_follower_at_measured_pose` and''')
a5.rep(
    r'''  | `replay_lead_in`, `replay_chunk` | `handlers/trajectory.resegment_trajectory` on a 25 fps Contract-B take built in the tool → `chunked_publish(fps=25)` | a quintic lead-in, then 25-point chunks from 0.04 s to 1.0 s and a shorter tail (shape CONFIRMED with `build_linear_segment`) |''',
    r'''  | `replay_lead_in`, `replay_chunk` | `handlers/trajectory.resegment_trajectory` on a 25 fps Contract-B take built in the tool, then `chunked_publish` with exactly the arguments `handlers/trajectory.replay_trajectory` passes | the quintic lead-in and the linearly joined take, chunked as a real replay is (the function runs here: a 40-point take with a lead-in gives 84 waypoints, the first at 0.0333 s — CONFIRMED; the chunk sizes are whatever the real call produces, not a number of this spec) |''')
a5.save()

m = Doc('SPEC-C-native-app.md')
m.rep(
    r'''| A locked-down school PC (AppLocker, frozen PCs, device policies) | C4-12, C6-03, C7-01, C7-05 → `SCHOOL-PC` |''',
    r'''| A locked-down school PC (AppLocker, frozen PCs, device policies) | C4-12, C6-03, C7-01, C7-05 → `SCHOOL-PC` |
| A PC that has the WSL product installed: the detector's registry keys and file, both products side by side, what `wsl.exe` does where WSL is absent | C7-05, C7-01 → `SCHOOL-PC` |
| A real board's behaviour on `mode('hold')` from SETPOINT, and a heartbeat under a slow laptop's load | C4-09 → spec B's soft board (CI), then `RIG-V1-HAT` and `SCHOOL-PC` |
| The pilot firmware image (owner-signed, after `OWNER-FW-CI`) | C7-01, C7-02 → it does not exist yet |''')
m.rep(
    r'''workflow chunks 30 points 0.033333333 … 1.0 s; replay chunks 25 points from 0.04 s; inference point 0.05 s; activation home 150 points 0.02 … 3.0 s; smallest step 19 999 999 ns |''',
    r'''workflow chunks 30 points 0.033333333 … 1.0 s; a 25 fps `build_linear_segment` chunked at 25 points from 0.04 s; inference point 0.05 s; activation home 150 points 0.02 … 3.0 s; smallest step 19 999 999 ns. Separately: `physical_ai_server.workflow.handlers.trajectory.resegment_trajectory` imports and runs with neither rclpy nor LeRobot loaded (84 waypoints for a 40-point take with a lead-in) |''')
m.save()
