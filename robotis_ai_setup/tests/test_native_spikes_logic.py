# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Windows spikes' own logic, wherever it can run off Windows (spec B, B04).

What only Windows answers (timer jitter, the inherited HANDLE, ``SO_EXCLUSIVEADDRUSE``, junctions,
MSMF, the CH343 driver, the token) is the spikes' job on a runner and a school PC. Here: the
judgements (which timer configuration is chosen, the mailbox client's contract, the path verdicts,
the cookie gate, the probe registry, the ``fcntl`` stand-in's surface) and, in ONE real-process
class with loose bounds (FX-E3), the POSIX leg of the IPC cases, the bracket test, the full-pipe
heartbeat, the dataset swap loop and the FSM-smoke import walk.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest


def _read(path, encoding="utf-8"):
    with open(path, encoding=encoding) as fh:
        return fh.read()


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_WIN = os.path.join(_REPO, "native", "spikes", "windows")
sys.path.insert(0, _WIN)

import s09_paths  # noqa: E402
import s11_timers  # noqa: E402
import s12_session_cookie  # noqa: E402
import s16_msmf  # noqa: E402
import spike_common as sc  # noqa: E402

HAVE_STACK_BITS = all(importlib.util.find_spec(m) for m in ("av", "pyarrow", "numpy"))


class TimerChoice(unittest.TestCase):
    def rows(self, p99):
        return [{"primitive": prim, "state": state, "period_ms": per, "p99_us": p99(prim, state, per)}
                for prim in s11_timers.PRIMITIVES for state in s11_timers.STATES for per in s11_timers.PERIODS_MS]

    def test_the_product_configuration_wins_when_it_passes(self):
        chosen = s11_timers.choose(self.rows(lambda *_: 900.0))
        self.assertEqual(chosen[:2], ("sleep", "optout_timer_1ms"))

    def test_a_configuration_must_pass_both_periods(self):
        def p99(prim, state, per):
            if prim == "sleep":
                return 900.0 if per > 20 else 2500.0            # 30 Hz fine, 100 Hz not
            return 1500.0 if (prim, state) == ("waitable_timer_hr", "default") else 5000.0
        self.assertEqual(s11_timers.choose(self.rows(p99))[:2], ("waitable_timer_hr", "default"))

    def test_nothing_passes(self):
        self.assertIsNone(s11_timers.choose(self.rows(lambda *_: 2001.0)))
        self.assertIsNone(s11_timers.choose([{"primitive": "sleep", "state": "default", "error": "x"}]))

    def test_lateness_summary_and_percentile(self):
        summary = s11_timers.lateness_summary([-100.0] + [10.0] * 98 + [5000.0])
        self.assertEqual(summary["n"], 100)
        self.assertEqual(summary["max_us"], 5000.0)
        self.assertEqual(summary["p99_us"], 100.0)
        self.assertEqual(sc.percentile([1, 2, 3, 4], 50), 2)
        self.assertEqual(sc.percentile([5], 99), 5)
        with self.assertRaises(ValueError):
            sc.percentile([], 50)


class _BlockingConn:
    """A connection whose send blocks until released, then fails (the peer died)."""

    def __init__(self):
        self.release = threading.Event()
        self.sent = 0

    def send_bytes(self, frame):
        self.release.wait()
        raise BrokenPipeError("peer gone")


class MailboxContract(unittest.TestCase):
    def test_heartbeat_never_blocks_and_coalesces_while_the_writer_is_stuck(self):
        conn = _BlockingConn()
        client = s11_timers.MailboxClient(conn)
        results = [client.heartbeat(0.01) for _ in range(500)]
        self.assertTrue(all(results))
        self.assertGreaterEqual(client.coalesced, 498)
        conn.release.set()
        deadline = time.monotonic() + 5
        while client.heartbeat(0.01) and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertFalse(client.heartbeat(0.01))

    def test_heartbeat_swallows_its_own_errors(self):
        client = s11_timers.MailboxClient(_BlockingConn())
        self.assertFalse(client.heartbeat(float("nan")))         # int(nan) raises inside; answered False


class PathVerdicts(unittest.TestCase):
    def test_the_dangerous_direction_fails_and_only_it(self):
        class FakePaths:
            class DatasetPathError(Exception):
                pass

            def __init__(self, accept):
                self.accept = accept

            def confine(self, candidate, root):
                if self.accept:
                    return candidate
                raise self.DatasetPathError("refused")

        self.assertFalse(s09_paths.judge(FakePaths(True), "/r", "x", "/o", "outside")["ok"])
        self.assertTrue(s09_paths.judge(FakePaths(False), "/r", "x", "/o", "outside")["ok"])
        self.assertTrue(s09_paths.judge(FakePaths(False), "/r", "x", "/r/a", "inside")["ok"])
        self.assertTrue(s09_paths.judge(FakePaths(True), "/r", "x", "/r/a", "inside")["ok"])

    def test_the_real_confine_on_this_platforms_cases(self):
        work = tempfile.mkdtemp()
        try:
            dp = s09_paths.load_dataset_paths()
            base, root, outside = s09_paths.make_tree(work)
            rows = [s09_paths.judge(dp, root, *c) for c in s09_paths.cases(base, root, outside)]
            self.assertGreaterEqual(len(rows), 3)
            self.assertTrue(all(r["ok"] for r in rows), rows)
            self.assertTrue(any(r["accepted"] for r in rows if r["lands"] == "inside"))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_the_long_root_is_250_characters(self):
        self.assertEqual(len(s09_paths.long_root(os.path.join("C:", "ebspike", "work", "s9"))), 250)
        with self.assertRaises(ValueError):
            s09_paths.long_root("x" * 245)


class CookieGate(unittest.TestCase):
    def test_only_the_cookie_gets_data(self):
        server, port, token, marker = s12_session_cookie.start_server()
        try:
            status, data = s12_session_cookie.http_get(port, "/data", cookie=token)
            self.assertEqual(status, 200)
            self.assertIn(marker.encode(), data)
            status, data = s12_session_cookie.http_get(port, "/ws", cookie=token, ws=True)
            self.assertEqual(status, 101)
            self.assertIn(marker.encode(), data)
            for name, got in s12_session_cookie.client_attempts(port, marker).items():
                with self.subTest(attempt=name):
                    self.assertEqual(got["status"], 401)
                    self.assertIs(got["marker"], False)
                    self.assertEqual(got["body_bytes"], 0)
            binds = s12_session_cookie.bind_attempts(port)
            self.assertTrue(binds["loopback_plain"].startswith("refused"))
        finally:
            server.shutdown()
            server.server_close()

    def test_only_the_loopback_binds_are_judged(self):
        # The first GitHub run (2026-12-11) measured 0.0.0.0:P and [::]:P bind on Windows beside an
        # exclusive 127.0.0.1:P: they are recorded; taking the loopback address is what is judged.
        judge = s12_session_cookie._loopback_refused
        self.assertTrue(judge({"loopback_plain": "refused 10048", "loopback_reuseaddr": "refused 10013",
                               "any_v4": "bound", "any_v6": "bound"}))
        self.assertFalse(judge({"loopback_plain": "bound", "loopback_reuseaddr": "refused 10013"}))
        self.assertFalse(judge({"loopback_plain": "refused 48"}))
        self.assertFalse(judge({}))

    def test_requests_to_the_literal_reach_the_server_while_wildcards_are_held(self):
        server, port, token, marker = s12_session_cookie.start_server()
        work = tempfile.mkdtemp()
        try:
            rv = sc.Rendezvous(work)
            # On Linux and macOS the wildcard binds are refused beside a bound 127.0.0.1:P; on
            # Windows they succeed. Either way the literal must land on the server.
            listeners, bound = s12_session_cookie.hold_wildcards(port)
            self.assertEqual(set(bound), {"any_v4", "any_v6"})
            landing = s12_session_cookie.landing_probe(port, token, marker, n=5)
            rv.post("done", {})
            accepted = s12_session_cookie.accept_until(rv, "done", listeners, 5.0)
            self.assertEqual(landing["ipv4_literal"]["reached_server"], 5)
            self.assertEqual(accepted.get("any_v4", 0), 0)
            self.assertIn("localhost", landing)
            self.assertEqual(s12_session_cookie._request_lands(port, "x" * 43, marker, "127.0.0.1"), "other 401")
        finally:
            server.shutdown()
            server.server_close()
            shutil.rmtree(work, ignore_errors=True)


class CameraProbeRegistry(unittest.TestCase):
    def test_every_probe_names_a_function_of_the_camera_probe(self):
        tree = ast.parse(_read(os.path.join(_WIN, "probes", "camera_probe.py")))
        functions = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
        for spike, probes in s16_msmf.PROBES.items():
            for p in probes:
                with self.subTest(spike=spike, probe=p.name):
                    self.assertIn(f"probe_{p.probe}", functions)
                    self.assertIn(p.site, ("venv", "capture"))
                    self.assertTrue(set(p.contexts) <= {"github", "schoolpc", "dev"})

    def test_the_judges_answer_a_check(self):
        cases = {"backends_engine_headless": {"cv2": "4.13", "msmf_camera": False, "camera_backends": []},
                 "msmf_in_capture_site": {"cv2": "5.0", "msmf_camera": True, "camera_backends": ["MSMF"]},
                 "camera_privacy": {"camera_privacy_blocked": None},
                 "capture_today": {"runs": [{"index": 0, "capture": {"frames": 150, "fps": 29.9}}]}}
        for p in s16_msmf.PROBES["S16"]:
            expected, observed, ok = p.judge(cases[p.name])
            self.assertIsInstance(expected, str)
            self.assertIsInstance(observed, str)
            self.assertIn(ok, (True, False, None))
        capture = {p.name: p for p in s16_msmf.PROBES["S16"]}
        self.assertTrue(capture["msmf_in_capture_site"].judge(cases["msmf_in_capture_site"])[2])
        self.assertFalse(capture["msmf_in_capture_site"].judge({"error": "x"})[2])
        self.assertFalse(capture["capture_today"].judge({"runs": [{"capture": {"frames": 5, "fps": 2}}]})[2])
        self.assertIsNone(capture["backends_engine_headless"].judge(cases["backends_engine_headless"])[2])


class FcntlStandIn(unittest.TestCase):
    def test_it_offers_what_the_daten_code_calls_with_posix_values(self):
        spec = importlib.util.spec_from_file_location("eb_spike_fcntl", os.path.join(_WIN, "probes", "shims", "fcntl.py"))
        shim = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(shim)
        self.assertEqual((shim.LOCK_SH, shim.LOCK_EX, shim.LOCK_NB, shim.LOCK_UN), (1, 2, 4, 8))
        self.assertTrue(callable(shim.flock))
        if sys.platform != "win32":
            import fcntl
            self.assertEqual((fcntl.LOCK_SH, fcntl.LOCK_EX, fcntl.LOCK_NB, fcntl.LOCK_UN), (1, 2, 4, 8))

    def test_s10_puts_it_on_the_path_on_windows_only(self):
        import s10_daten_concurrency as s10
        env = s10.stack_env(tempfile.gettempdir())
        shim_dir = os.path.join(_WIN, "probes", "shims")
        self.assertEqual(shim_dir in env["PYTHONPATH"].split(os.pathsep), sys.platform == "win32")


class ImportTimeParser(unittest.TestCase):
    def test_top_level_total_and_listed_modules(self):
        import s07_stack_imports as s07
        stderr = ("import time: self [us] | cumulative | imported package\n"
                  "import time:       100 |        100 |   _frozen\n"
                  "import time:      2000 |       5000 | numpy\n"
                  "import time:       300 |        300 |     numpy.core\n"
                  "import time:      1000 |       1500 | av\n")

        class R:
            ok, err, seconds = True, stderr, 0.1
        old = sc.run
        sc.run = lambda *a, **k: R()
        try:
            got = s07.importtime("py", ["numpy", "av"])
        finally:
            sc.run = old
        self.assertEqual(got["cumulative_ms"], {"numpy": 5.0, "av": 1.5})
        self.assertEqual(got["total_top_level_ms"], 6.5)


class SpikeProcessesRealProcess(unittest.TestCase):
    """The one real-process class of this module (FX-E3): loose bounds, p99 never a max."""

    def test_ipc_cases_posix_leg(self):
        out = s11_timers.ipc_cases(handshake_s=0.5, third=s11_timers.third_process_probe)
        self.assertEqual(out["talk"]["ack"], "ACK:v1")
        self.assertEqual(out["talk"]["echoes"], 50)
        self.assertEqual(out["talk"]["codes"], [0, 0])
        self.assertEqual(out["silent"]["code"], 4)
        self.assertLess(abs(out["silent"]["timeout_s"] - 0.5), 0.2)      # the deadline, on its own clock
        self.assertIsNotNone(out["eof_after_exit_ms"])
        self.assertIsNotNone(out["eof_after_kill_ms"])
        self.assertTrue(out["copies_kept"]["blocked_after_peer_exit"])
        self.assertEqual(out["third_same_user"]["opened"], 0)

    def test_bracket_finds_one_clock(self):
        got = s11_timers.bracket(300)
        self.assertEqual(got["outside"], 0)
        self.assertEqual(got["round_trips"], 300)

    def test_full_pipe_heartbeat(self):
        got = s11_timers.heartbeat_full_pipe(200)
        self.assertTrue(got["all_true"])
        self.assertIsNotNone(got["false_after_kill_ms"])
        self.assertGreater(got["frames_before_block"], 0)
        self.assertTrue(got["link_up_when_full"])

    def test_fsm_attempt_walks_blocking_imports(self):
        import s07_stack_imports as s07
        work = tempfile.mkdtemp()
        script = os.path.join(work, "fake_smoke.py")
        _write(script, "import eb_missing_alpha\nfrom eb_missing_beta.sub import Thing\nraise SystemExit(7)\n")
        old_ref = sc.reference
        sc.reference = lambda name: script if name == "RECORD_FSM_SMOKE" else old_ref(name)
        try:
            got = s07.fsm_attempt(sys.executable, work, timeout_s=60)
        finally:
            sc.reference = old_ref
            shutil.rmtree(work, ignore_errors=True)
        self.assertEqual(got["blocking_imports"], ["eb_missing_alpha", "eb_missing_beta"])
        self.assertEqual(got["final"]["outcome"], "exit 7")

    @unittest.skipUnless(HAVE_STACK_BITS, "PyAV, pyarrow and numpy (CI's native-tests job installs them)")
    def test_swap_loop_counts_a_loss_in_both_shapes(self):
        sys.path.insert(0, os.path.join(_WIN, "probes"))
        try:
            import swap_loop
        finally:
            sys.path.pop(0)
        victim = "videos/observation.images.scene/chunk-000/file-000.mp4".split("/")
        base = tempfile.mkdtemp()

        class LossyHubSync:                       # a swap that drops one file of the new copy
            @staticmethod
            def swap_in(tmp, target, rec, tmp_suffix, bak_suffix):
                os.remove(os.path.join(tmp, *victim))
                shutil.rmtree(target)
                os.rename(tmp, target)

            @staticmethod
            def recover(target):
                return None

        names = ("physical_ai_server", "physical_ai_server.data_processing",
                 "physical_ai_server.data_processing.hub_sync")
        saved = {n: sys.modules.get(n) for n in names}
        pkg = type(sys)("physical_ai_server")
        sub = type(sys)("physical_ai_server.data_processing")
        pkg.data_processing, sub.hub_sync = sub, LossyHubSync
        sys.modules.update(dict(zip(names, (pkg, sub, LossyHubSync))))
        real_copy = swap_loop.fresh_copy
        try:
            got = swap_loop.run_rename(os.path.join(base, "rename"), 3)
            self.assertEqual(got["data_loss"], 3, got)

            def lossy_copy(template, dst, gen):
                real_copy(template, dst, gen)
                if gen > 0:
                    os.remove(os.path.join(dst, *victim))
            swap_loop.fresh_copy = lossy_copy
            got = swap_loop.run_generation(os.path.join(base, "generation"), 3)
            self.assertEqual(got["data_loss"], 3, got)
        finally:
            swap_loop.fresh_copy = real_copy
            for n, m in saved.items():
                if m is None:
                    sys.modules.pop(n, None)
                else:
                    sys.modules[n] = m
            shutil.rmtree(base, ignore_errors=True)

    @unittest.skipUnless(HAVE_STACK_BITS, "PyAV, pyarrow and numpy (CI's native-tests job installs them)")
    def test_swap_loop_both_shapes_lose_nothing(self):
        import subprocess
        base = tempfile.mkdtemp()
        env = sc.child_env({"PYTHONPATH": sc.reference("SERVER_PACKAGE_PARENT")})
        try:
            for mode in ("rename", "generation"):
                res = subprocess.run([sys.executable, os.path.join(_WIN, "probes", "swap_loop.py"), "--base",
                                      os.path.join(base, mode), "--mode", mode, "--swaps", "5"],
                                     capture_output=True, text=True, env=env, timeout=240)
                got = sc.last_json_line(res.stdout)
                with self.subTest(mode=mode):
                    self.assertIsNotNone(got, res.stderr[-2000:])
                    self.assertNotIn("error", got, json.dumps(got)[:2000])
                    self.assertEqual(got["data_loss"], 0)
                    self.assertEqual(got["ok_swaps"], 5)               # POSIX renames under open files
                    self.assertEqual(len(got["holder"]["opened"]), 4)
        finally:
            shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
