"""hf_publish: publish, mirror, failed-log upload, leases, executor limits (spec §4.5, §4.6, R4, FR-4, TR-3, TR-8).

Against the FakeDB (049's lease functions), the in-memory R2 and a fake Hub
that stores what a commit carried and answers get_paths_info like the Hub
(LFS: sha256 + size; small files: the git blob sha1). Pinned: ONE commit with
the 8 root files, the 7 under checkpoints/<step_id>/pretrained_model/ and the
log; our only own file in the legacy byte format; the read-back; a refused
model → S7 at once; HF faults and read-back mismatches keep the row publishing
with back-off until 6 h → S8; the BOOT_ID lease, its renewal, and a lost
renewal writing nothing more; 2 publishes + 1 mirror; the failed-training log
surviving an API restart.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.tests.test_dataset_identity_routes import _ensure_stubs

_ensure_stubs()

from app.services import artifact_validation as AV  # noqa: E402
from app.services import hf_publish as P  # noqa: E402
from app.services import r2_client  # noqa: E402
from app.services import training_dispatch as D  # noqa: E402
from app.services import training_texts_de as T  # noqa: E402
from app.tests._managed_fakes import SHA, Clock, FakeDB, FakeR2, checkpoint_files, manifest_of  # noqa: E402
from app.tests.test_model_start import statistics  # noqa: E402
from app.tests.test_training_dispatch import settings  # noqa: E402

LFS_THRESHOLD = 10 * 1024


class Op:
    def __init__(self, path_in_repo, path_or_fileobj):
        self.path_in_repo = path_in_repo
        self.path_or_fileobj = path_or_fileobj


class FakeHub:
    def __init__(self):
        self.repos, self.commits, self.files = [], [], {}
        self.fail_commit = 0
        self.tamper = None
        self.deleted, self.fail_delete = [], []
        self.during_commit = self.during_read_back = lambda: None

    def make(self):
        hub = self

        class Api:
            def create_repo(self, repo_id, repo_type=None, exist_ok=False):
                hub.repos.append((repo_id, repo_type, exist_ok))

            def delete_repo(self, repo_id, repo_type=None, missing_ok=False):
                hub.deleted.append((repo_id, repo_type))
                if hub.fail_delete:
                    raise hub.fail_delete.pop(0)
                hub.files = {k: v for k, v in hub.files.items() if k[0] != repo_id}

            def create_commit(self, repo_id, operations, commit_message, repo_type=None):
                hub.during_commit()
                if hub.fail_commit:
                    hub.fail_commit -= 1
                    raise RuntimeError("hub 503")
                paths = []
                for op in operations:
                    data = op.path_or_fileobj
                    if isinstance(data, str):
                        with open(data, "rb") as fh:
                            data = fh.read()
                    hub.files[(repo_id, op.path_in_repo)] = data
                    paths.append(op.path_in_repo)
                hub.commits.append((repo_id, paths, commit_message))

            def get_paths_info(self, repo_id, paths, expand=False, repo_type=None):
                hub.during_read_back()
                out = []
                for p in paths:
                    data = hub.files.get((repo_id, p))
                    if data is None:
                        continue
                    if hub.tamper == p:
                        data = data + b"!"
                    if len(data) > LFS_THRESHOLD:
                        out.append(SimpleNamespace(path=p, blob_id="x", lfs=SimpleNamespace(
                            sha256=hashlib.sha256(data).hexdigest(), size=len(data))))
                    else:
                        out.append(SimpleNamespace(path=p, blob_id=P.git_blob_sha1(data), lfs=None))
                return out

        return Api(), Op


class PublishBase(unittest.TestCase):
    def setUp(self):
        D.reset_state_for_tests()
        P.reset_for_tests()
        self.clock = Clock()
        self.db = FakeDB(self.clock)
        self.r2 = FakeR2()
        self.hub = FakeHub()
        self.s = settings()
        self._cms = [patch.object(D, "_now", self.clock), patch.object(D, "_sb", lambda: self.db),
                     patch.object(D, "SETTINGS", self.s), patch.object(P, "_hf", self.hub.make),
                     patch.object(P, "_submit", lambda fn, *a: fn(*a)), self.r2.installed()]
        for cm in self._cms:
            cm.__enter__()
        params = {"steps": 50000, "save_freq": 2500, "mirror_every": 10000, "batch_size": 8, "dataset_revision": SHA}
        self.row = self.db.add_training(status="running", current_attempt=1, training_params=params,
                                        model_name="EduBotics-Solutions/m-act-ds-abc", dataset_name="u/ds",
                                        dataset_fps=30.0, status_note=T.S3)
        self.tid = self.row["id"]
        self.db.add_attempt(self.tid, 1, state="ended", end_reason="succeeded", backend="runpod_secure")
        self.files = checkpoint_files(self.row, 50000, final=True)
        self.r2.put_checkpoint(self.tid, 1, 50000, self.files)
        self.ckpt = self.db.add_checkpoint(self.tid, 1, 50000, state="ready", manifest=manifest_of(self.files))
        self.r2.objects[r2_client.log_key(self.tid, 1)] = b"step: 50000 loss: 0.01\n"

    def tearDown(self):
        for cm in reversed(self._cms):
            cm.__exit__(None, None, None)


class Publish(PublishBase):
    def test_one_commit_read_back_finish_janitor(self):
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        self.assertEqual(self.hub.repos, [("EduBotics-Solutions/m-act-ds-abc", "model", True)])
        (commit,) = self.hub.commits
        paths = set(commit[1])
        root = {r.split("/", 1)[1] for r in AV.FINAL_RELPATHS} | {"edubotics_model_meta.json"}
        ckpt = {f"checkpoints/050000/pretrained_model/{r.split('/', 1)[1]}" for r in AV.FINAL_RELPATHS}
        self.assertEqual(paths, root | ckpt | {"training_log.txt"})
        self.assertEqual(len(root), 8)
        meta = self.hub.files[("EduBotics-Solutions/m-act-ds-abc", "edubotics_model_meta.json")]
        self.assertEqual(meta, json.dumps({"dataset_repo_id": "u/ds", "dataset_fps": 30, "policy_type": "act"},
                                          indent=2).encode())
        for rel in AV.FINAL_RELPATHS:  # byte-identical (R4)
            self.assertEqual(self.hub.files[("EduBotics-Solutions/m-act-ds-abc", rel.split("/", 1)[1])], self.files[rel])
        r = self.db.row(self.tid)
        self.assertEqual((r["status"], r["current_step"], r["status_note"]), ("succeeded", 50000, None))
        self.assertEqual(r["log_url"], "https://huggingface.co/EduBotics-Solutions/m-act-ds-abc/blob/main/training_log.txt")
        self.assertEqual(self.db.attempt(self.tid, 1)["publish_owner"], D.BOOT_ID)
        self.assertEqual(self.db.checkpoint(self.tid, 1, 50000)["state"], "deleted")
        self.assertEqual(self.r2.objects, {}, "the janitor removed every object")

    def test_the_meta_names_the_model_s_robot_after_the_three_old_keys(self):
        """The first three keys are byte for byte what the legacy worker wrote (the test above: a row without a robot)."""
        robot = {"dataset_robot_type": "v1_studio", "dataset_joint_names": ["joint1", "RL_joint"]}
        self.row["training_params"].update(robot)
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        meta = self.hub.files[("EduBotics-Solutions/m-act-ds-abc", "edubotics_model_meta.json")]
        old = json.dumps({"dataset_repo_id": "u/ds", "dataset_fps": 30, "policy_type": "act"}, indent=2).encode()
        self.assertTrue(meta.startswith(old[:-2] + b","), meta)
        self.assertEqual({k: v for k, v in json.loads(meta).items() if k in robot}, robot)

    def test_the_meta_says_where_the_recordings_begin_after_the_three_old_keys(self):
        """The first three keys are byte for byte what the legacy worker wrote (the test above: a checkpoint without a start)."""
        rel = f"pretrained_model/{AV.PRE_STATE_FILE}"
        data = statistics({"episode_start_middle.joint1": 0.5, "episode_start_spread.joint1": 0.02})
        self.r2.objects[r2_client.ckpt_key(self.tid, 1, 50000, rel)] = data
        self.ckpt["manifest"][rel] = manifest_of({rel: data})[rel]
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        meta = self.hub.files[("EduBotics-Solutions/m-act-ds-abc", "edubotics_model_meta.json")]
        old = json.dumps({"dataset_repo_id": "u/ds", "dataset_fps": 30, "policy_type": "act"}, indent=2).encode()
        self.assertTrue(meta.startswith(old[:-2] + b","), meta)
        self.assertEqual({k: v for k, v in json.loads(meta).items() if k.startswith("dataset_start")},
                         {"dataset_start": {"joint1": 0.5}, "dataset_start_spread": {"joint1": 0.02}})

    def test_without_a_log(self):
        self.r2.objects.pop(r2_client.log_key(self.tid, 1))
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        self.assertNotIn("training_log.txt", self.hub.commits[0][1])
        self.assertIsNone(self.db.row(self.tid)["log_url"])

    def test_a_read_back_mismatch_keeps_it_publishing(self):
        self.hub.tamper = "model.safetensors"
        self.assertEqual(P.publish_sync(self.tid, 1), "retry")
        r = self.db.row(self.tid)
        self.assertEqual(r["status"], "running")
        self.assertEqual(self.db.attempt(self.tid, 1)["publish_tries"], 1)
        self.hub.tamper = "config.json"  # a small (non-LFS) file: the blob sha1
        self.assertEqual(P.publish_sync(self.tid, 1), "retry")
        self.assertEqual(self.db.attempt(self.tid, 1)["publish_tries"], 2)

    def test_an_hf_fault_keeps_it_publishing(self):
        self.hub.fail_commit = 1
        self.assertEqual(P.publish_sync(self.tid, 1), "retry")
        self.assertEqual(self.db.row(self.tid)["status"], "running")
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded", "our own lease is renewed by its owner")

    def test_a_changed_byte_in_r2_refuses_the_model(self):
        key = r2_client.ckpt_key(self.tid, 1, 50000, "pretrained_model/model.safetensors")
        self.r2.objects[key] = self.r2.objects[key][:-1] + b"\x00"
        self.assertEqual(P.publish_sync(self.tid, 1), "refused")
        r = self.db.row(self.tid)
        self.assertEqual((r["status"], r["error_message"]), ("failed", T.S7))
        self.assertEqual(self.hub.commits, [])

    def test_a_content_rule_refuses_the_model(self):
        doc = json.loads(self.files["pretrained_model/policy_preprocessor.json"])
        doc["steps"][0]["class"] = "os.system"
        data = json.dumps(doc).encode()
        self.r2.objects[r2_client.ckpt_key(self.tid, 1, 50000, "pretrained_model/policy_preprocessor.json")] = data
        self.ckpt["manifest"]["pretrained_model/policy_preprocessor.json"] = manifest_of({"x": data})["x"]
        self.assertEqual(P.publish_sync(self.tid, 1), "refused")
        self.assertEqual(self.db.row(self.tid)["error_message"], T.S7)

    def test_a_null_fps_is_read_again_at_the_pinned_revision(self):
        self.row["dataset_fps"] = None
        calls = []

        def _download(repo_id, filename, repo_type, revision, token):
            calls.append((repo_id, filename, revision, token))
            import os
            import tempfile

            path = os.path.join(tempfile.mkdtemp(), "info.json")
            with open(path, "w") as fh:
                json.dump({"fps": 15}, fh)
            return path

        with patch.object(sys.modules["huggingface_hub"], "hf_hub_download", _download, create=True):
            self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        self.assertEqual(calls, [("u/ds", "meta/info.json", SHA, False)])
        meta = json.loads(self.hub.files[("EduBotics-Solutions/m-act-ds-abc", "edubotics_model_meta.json")])
        self.assertEqual(meta["dataset_fps"], 15)

    def test_another_instances_lease_is_respected(self):
        self.db.attempt(self.tid, 1).update(publish_claimed_at=self.clock.iso(), publish_owner="other-boot")
        self.assertEqual(P.publish_sync(self.tid, 1), "not_claimed")
        self.assertEqual(self.hub.commits, [])
        out = asyncio.run(P.recover_publish(self.db.row(self.tid), self.db.attempt(self.tid, 1), self.clock.t))
        self.assertEqual(out, "other_instance")

    def test_a_lost_renewal_stops_before_any_further_write(self):
        claims = []
        real = self.db._rpc_claim_training_publish

        def claim(**kw):
            claims.append(kw)
            return real(**kw) if len(claims) == 1 else False

        self.db._rpc_claim_training_publish = claim
        slow = self.r2.stream_to_file

        def _slow(key, path, should_continue=None):
            time.sleep(0.15)
            if should_continue is not None and not should_continue():
                raise RuntimeError("stopped")
            return slow(key, path, should_continue)

        with patch.object(D, "PUBLISH_RENEW_S", 0.02), patch.object(r2_client, "stream_to_file", _slow):
            self.assertEqual(P.publish_sync(self.tid, 1), "lost")
        self.assertGreaterEqual(len(claims), 2)
        self.assertEqual((self.hub.repos, self.hub.commits), ([], []))
        self.assertEqual(self.db.row(self.tid)["status"], "running")
        self.assertEqual(self.db.attempt(self.tid, 1)["publish_tries"], 0, "no database write after the loss")

    def test_a_lease_lost_between_download_and_commit_makes_no_hf_call(self):
        # TR-8 n9 (V1-4 H04): the renewal answers false after every R2 read is
        # done (here: while the API reaches for the Hub client); not one HF call.
        leases = []

        class Recording(P._Lease):
            def __init__(self, claim):
                super().__init__(claim)
                leases.append(self)

        def _hf_after_the_loss():
            leases[-1]._lost.set()
            return self.hub.make()

        with patch.object(P, "_Lease", Recording), patch.object(P, "_hf", _hf_after_the_loss):
            self.assertEqual(P.publish_sync(self.tid, 1), "lost")
        self.assertEqual((self.hub.repos, self.hub.commits), ([], []))
        self.assertEqual(self.db.row(self.tid)["status"], "running")
        self.assertEqual(self.db.attempt(self.tid, 1)["publish_tries"], 0, "no database write after the loss")

    def test_a_row_that_is_no_longer_publishing_is_left_alone(self):
        self.db.row(self.tid)["status"] = "canceled"
        self.assertEqual(P.publish_sync(self.tid, 1), "not_claimed")


class Recovery(PublishBase):
    def _recover(self):
        return asyncio.run(P.recover_publish(self.db.row(self.tid), self.db.attempt(self.tid, 1), self.clock.t))

    def test_the_backoff_table(self):
        self.assertEqual([P.publish_backoff_s(n) for n in range(7)], [0, 60, 120, 300, 600, 900, 900])

    def test_retries_wait_their_backoff(self):
        with patch.object(P, "schedule_publish", lambda t, n: True):
            self.assertEqual(self._recover(), "scheduled")  # never claimed
            self.db.attempt(self.tid, 1).update(publish_claimed_at=self.clock.iso(self.clock.t - 30),
                                                publish_owner=D.BOOT_ID, publish_tries=1,
                                                publish_first_at=self.clock.iso(self.clock.t - 30))
            self.assertEqual(self._recover(), "backoff")
            self.clock.advance(31)
            self.assertEqual(self._recover(), "scheduled")

    def test_six_hours_end_with_s8(self):
        self.db.attempt(self.tid, 1).update(publish_claimed_at=self.clock.iso(self.clock.t - 1000),
                                            publish_owner=D.BOOT_ID, publish_tries=9,
                                            publish_first_at=self.clock.iso(self.clock.t - D.PUBLISH_RETRY_S - 1))
        self.assertEqual(self._recover(), "gave_up")
        self.assertEqual(self.db.row(self.tid)["error_message"], T.S8)

    def test_the_give_up_waits_for_a_live_foreign_lease(self):
        self.db.attempt(self.tid, 1).update(publish_claimed_at=self.clock.iso(), publish_owner="other",
                                            publish_first_at=self.clock.iso(self.clock.t - D.PUBLISH_RETRY_S - 1))
        self.assertEqual(self._recover(), "busy")
        self.assertEqual(self.db.row(self.tid)["status"], "running")


class Mirror(PublishBase):
    def setUp(self):
        super().setUp()
        self.mfiles = checkpoint_files(self.row, 10000)
        self.r2.put_checkpoint(self.tid, 1, 10000, self.mfiles)
        self.mck = self.db.add_checkpoint(self.tid, 1, 10000, state="ready", manifest=manifest_of(self.mfiles))

    def test_a_mirror_commits_the_seven_under_its_step(self):
        self.assertEqual(P.mirror_sync(self.tid, 1, 10000), "mirrored")
        (commit,) = self.hub.commits
        self.assertEqual(set(commit[1]), {f"checkpoints/010000/pretrained_model/{r.split('/', 1)[1]}"
                                          for r in AV.FINAL_RELPATHS})
        c = self.db.checkpoint(self.tid, 1, 10000)
        self.assertIsNotNone(c["mirrored_at"])
        self.assertEqual(c["mirror_owner"], D.BOOT_ID)
        self.assertEqual(P.mirror_sync(self.tid, 1, 10000), "not_claimed", "a mirrored checkpoint is done")

    def test_a_checkpoint_poisoned_after_ready_is_never_mirrored(self):
        # §4.5 (V1-4 H05): the mirror re-validates the whole model it downloads;
        # JSON changed in R2 after ckpt-done (manifest made to match) is refused.
        rel = "pretrained_model/policy_preprocessor.json"
        doc = json.loads(self.mfiles[rel])
        doc["steps"][0]["class"] = "os.system"
        data = json.dumps(doc).encode()
        self.r2.objects[r2_client.ckpt_key(self.tid, 1, 10000, rel)] = data
        self.mck["manifest"][rel] = manifest_of({"x": data})["x"]
        self.assertEqual(P.mirror_sync(self.tid, 1, 10000), "retry")
        self.assertEqual((self.hub.repos, self.hub.commits), ([], []))
        c = self.db.checkpoint(self.tid, 1, 10000)
        self.assertIsNone(c["mirrored_at"])
        self.assertEqual(c["mirror_tries"], 1)

    def test_a_failure_counts_a_try_and_the_claim_lapses(self):
        self.hub.fail_commit = 1
        self.assertEqual(P.mirror_sync(self.tid, 1, 10000), "retry")
        self.assertEqual(self.db.checkpoint(self.tid, 1, 10000)["mirror_tries"], 1)

    def test_a_foreign_live_claim(self):
        self.mck.update(mirror_claimed_at=self.clock.iso(), mirror_owner="other")
        self.assertEqual(P.mirror_sync(self.tid, 1, 10000), "not_claimed")
        self.assertFalse(P.mirror_due(self.row, self.mck, self.clock.t))
        self.clock.advance(D.MIRROR_LEASE_S + 1)
        self.assertTrue(P.mirror_due(self.row, self.mck, self.clock.t))

    def test_mirror_due(self):
        self.assertTrue(P.mirror_due(self.row, self.mck, self.clock.t))
        for change in ({"step": 12500}, {"step": 50000}, {"mirrored_at": "x"}, {"mirror_tries": 3}, {"state": "uploading"}):
            with self.subTest(change=change):
                self.assertFalse(P.mirror_due(self.row, dict(self.mck, **change), self.clock.t))


class ExecutorLimits(unittest.TestCase):
    def setUp(self):
        P.reset_for_tests()
        self.queued = []
        self._cm = patch.object(P, "_submit", lambda fn, *a: self.queued.append(fn))
        self._cm.__enter__()

    def tearDown(self):
        for fn in self.queued:  # release the semaphores
            with patch.object(P, "publish_sync", lambda *a: None), patch.object(P, "mirror_sync", lambda *a: None), \
                    patch.object(P, "upload_failed_log_sync", lambda *a: None):
                fn()
        self._cm.__exit__(None, None, None)

    def test_two_publishes_and_one_mirror(self):
        self.assertEqual([P.schedule_mirror(1, 1, s) for s in (10000, 20000, 30000)], [True, False, False])
        self.assertEqual([P.schedule_publish(t, 1) for t in (1, 2, 3)], [True, True, False])
        self.assertFalse(P.schedule_failed_log({"id": 4, "current_attempt": 1}), "a log upload takes a publish slot")
        self.assertFalse(P.schedule_publish(1, 1), "single flight per training")
        self.assertEqual(len(self.queued), 3)

    def test_the_executor(self):
        self.assertEqual(P._EXECUTOR._max_workers, 3)
        self.assertEqual(P._EXECUTOR._thread_name_prefix, "training-publish")


class FailedLog(PublishBase):
    def test_the_log_reaches_the_repo_and_log_url(self):
        self.db.row(self.tid).update(status="failed", terminated_at=self.clock.iso(), error_message=T.S19)
        self.assertEqual(P.upload_failed_log_sync(self.db.row(self.tid)), "uploaded")
        self.assertEqual(self.hub.commits[0][1], ["training_log.txt"])
        self.assertTrue(self.db.row(self.tid)["log_url"].endswith("/blob/main/training_log.txt"))

    def test_an_api_restart_between_finish_and_the_upload_still_sets_log_url(self):
        """TR-3: the in-memory task died with the old process; the next process's
        janitor finds the log in R2 with log_url NULL and uploads it."""
        self.db.row(self.tid).update(status="failed", terminated_at=self.clock.iso(), error_message=T.S19,
                                     log_url=None)
        D.reset_state_for_tests()
        P.reset_for_tests()  # a fresh process
        asyncio.run(D.janitor_tick(self.clock.t))
        self.assertTrue(self.db.row(self.tid)["log_url"])
        self.assertIn("training_log.txt", self.hub.commits[0][1])
        asyncio.run(D.janitor_tick(self.clock.t))
        self.assertNotIn(r2_client.log_key(self.tid, 1), self.r2.objects, "then the janitor removes it")

    def test_at_most_three_tries(self):
        self.db.row(self.tid).update(status="failed", terminated_at=self.clock.iso(), log_url=None)
        self.hub.fail_commit = 10
        for _ in range(5):
            P.schedule_failed_log(self.db.row(self.tid))
        self.assertEqual(P._LOG_TRIES[self.tid], 3)


REPO = "EduBotics-Solutions/m-act-ds-abc"


class TheStudentIsDeletedMeanwhile(PublishBase):
    """The erasure (``routes/teacher.py``) deletes a student's organisation models and then the account, whose
    cascade takes the training row. A run that commits after that delete wrote a model nobody deletes any more:
    it deletes the repository itself."""

    def setUp(self):
        super().setUp()
        self.student = self.row["user_id"] = "stu-1"
        self.db.tables.update(users=[{"id": self.student}], datasets=[])
        self.mfiles = checkpoint_files(self.row, 10000)
        self.r2.put_checkpoint(self.tid, 1, 10000, self.mfiles)
        self.db.add_checkpoint(self.tid, 1, 10000, state="ready", manifest=manifest_of(self.mfiles))
        self.hub.during_commit = self.delete_account
        from app.routes import teacher
        self.teacher = teacher
        for cm in (patch.object(teacher.time, "sleep", lambda s: self.on_sleep(s)),
                   patch.object(P, "janitor_row", lambda t: None)):
            cm.start()
            self.addCleanup(cm.stop)
        self.sleeps = []

    def on_sleep(self, seconds):
        self.sleeps.append(seconds)

    def delete_account(self):
        self.db.tables["users"].clear()
        self.delete_training()

    def delete_training(self):
        for name, key in (("trainings", "id"), ("training_attempts", "training_id"),
                          ("training_checkpoints", "training_id")):
            self.db.tables[name][:] = [r for r in self.db.tables[name] if r[key] != self.tid]

    def lose_the_lease(self):
        self.delete_account()
        self.leases[-1]._lost.set()

    def run_both(self, check, before=lambda: None):
        """``check(run)`` for the publish and the mirror, each on a fresh rig."""
        for name, run in (("publish", lambda: P.publish_sync(self.tid, 1)),
                          ("mirror", lambda: P.mirror_sync(self.tid, 1, 10000))):
            with self.subTest(name):
                self.doCleanups()
                self.tearDown()
                self.setUp()
                before()
                check(name, run)

    def test_every_way_out_deletes_the_model_this_run_wrote(self):
        leases = self.leases = []

        class Recording(P._Lease):
            def __init__(self, claim):
                super().__init__(claim)
                leases.append(self)
        ways = {
            "finished": lambda: None,
            "lease lost": lambda: setattr(self.hub, "during_commit", self.lose_the_lease),
            "transient error": lambda: setattr(self.hub, "fail_commit", 1),
            "read-back mismatch": lambda: setattr(self.hub, "tamper", "config.json"),
        }
        outcomes = {("publish", "finished"): "gone", ("mirror", "finished"): "mirrored",
                    ("mirror", "read-back mismatch"): "mirrored"}       # a mirror reads nothing back
        for way, arrange in ways.items():
            def check(name, run, way=way):
                with patch.object(P, "_Lease", Recording):
                    result = run()
                self.assertEqual(result, outcomes.get((name, way), "lost" if way == "lease lost" else "retry"))
                self.assertEqual(self.hub.deleted, [(REPO, "model")])
                self.assertEqual(self.hub.files, {})
            with self.subTest(way):
                self.run_both(check, arrange)

    def test_a_failed_trainings_log_goes_too(self):
        self.db.row(self.tid).update(status="failed", terminated_at=self.clock.iso(), log_url=None)
        asyncio.run(D.janitor_tick(self.clock.t))       # with the row the janitor reads
        self.assertEqual((self.hub.commits[0][1], self.hub.deleted), (["training_log.txt"], [(REPO, "model")]))

    def test_a_run_that_ends_while_the_account_is_being_erased_waits_for_the_erasure(self):
        """The model's delete is over and the account still there: the row exists, but not for long."""
        def check(_name, run):
            release, done = threading.Event(), threading.Event()

            def erasure(*_a):
                release.wait(20)
                self.delete_account()
                return {}

            def erase():
                self.teacher.erase_student_account(self.student)
                done.set()

            def start():
                threading.Thread(target=erase, daemon=True).start()
                while self.student not in self.teacher._ERASING:
                    pass

            def wait(_seconds):
                self.assertEqual(self.hub.deleted, [])
                release.set()
                self.assertTrue(done.wait(20))
            self.hub.during_commit = start
            with patch.object(self.teacher, "_erase_student_account", erasure), \
                    patch.object(self, "on_sleep", wait):
                self.assertIn(run(), ("succeeded", "mirrored"))
                release.set()
                self.assertTrue(done.wait(20))
            self.assertEqual(self.hub.deleted, [(REPO, "model")])
        self.run_both(check)

    def test_an_erasure_that_is_refused_leaves_the_model(self):
        self.hub.during_commit = lambda: self.teacher._ERASING.add(self.student)
        self.addCleanup(self.teacher._ERASING.discard, self.student)
        with patch.object(self, "on_sleep", lambda _s: self.teacher._ERASING.discard(self.student)):
            self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        self.assertEqual(self.hub.deleted, [])

    def test_what_the_erasure_keeps_this_check_keeps(self):
        def another_training():
            self.db.add_training(user_id="stu-2", model_name=REPO, dataset_name="u/ds")

        def another_dataset():
            self.db.tables["datasets"].append({"hf_repo_id": REPO})

        def a_groups_training():
            self.row["workgroup_id"] = "wg-1"

        def a_row_deleted_by_hand():
            self.hub.during_commit = self.delete_training

        def another_namespace():
            self.row["model_name"] = "somebody/m-act-ds-abc"
            for step in (10000, 50000):     # the files name their model
                files = checkpoint_files(self.row, step, final=step == 50000)
                self.r2.put_checkpoint(self.tid, 1, step, files)
                self.db.checkpoint(self.tid, 1, step)["manifest"] = manifest_of(files)
        for arrange in (another_training, another_dataset, a_groups_training, a_row_deleted_by_hand, another_namespace):
            def check(_name, run):
                self.assertIn(run(), ("gone", "mirrored"))
                self.assertEqual(len(self.hub.commits), 1)
                self.assertEqual(self.hub.deleted, [])
            with self.subTest(arrange.__name__):
                self.run_both(check, arrange)

    def test_a_read_that_fails_deletes_nothing(self):
        for table in ("trainings", "users", "datasets"):
            def check(_name, run, table=table):
                def commit():
                    self.delete_account()
                    self.db.failures[f"select:{table}"] = 1
                self.hub.during_commit = commit
                with self.assertLogs("app.services.hf_publish", level="WARNING") as logs:
                    self.assertIn(run(), ("gone", "mirrored"))
                self.assertEqual(self.hub.deleted, [])
                self.assertIn(f"training {self.tid}", logs.output[-1])
            with self.subTest(table):
                self.run_both(check)

    def test_an_answer_without_a_list_is_not_nobody_else(self):
        for table in ("trainings", "datasets"):
            answer = lambda name, table=table: SimpleNamespace(data=None if name == table else [])  # noqa: E731

            def query(name, answer=answer):
                chain = SimpleNamespace(execute=lambda: answer(name))
                chain.select = chain.in_ = lambda *_a: chain
                return chain
            with self.subTest(table), self.assertRaises(RuntimeError):
                self.teacher._models_named_elsewhere(SimpleNamespace(table=query), [REPO])

    def test_a_hub_that_is_down_is_asked_again_and_a_model_left_is_logged_without_its_name(self):
        from app.tests.test_gdpr_erasure_honesty import _use_the_real_hub
        for failures, level in ((2, "INFO"), (3, "ERROR")):
            def check(_name, run, failures=failures, level=level):
                _use_the_real_hub(self)
                self.hub.fail_delete = [ConnectionError(f"no route to {REPO}") for _ in range(failures)]
                with self.assertLogs("app.services.hf_publish", level="INFO") as logs:
                    self.assertIn(run(), ("gone", "mirrored"))
                self.assertEqual(self.sleeps, [2.0, 4.0])
                self.assertEqual(self.hub.deleted, [(REPO, "model")] * 3)
                last = logs.records[-1]
                self.assertEqual((last.levelname, REPO in logs.output[-1]), (level, False))
                self.assertIn(f"training {self.tid}", logs.output[-1])
            with self.subTest(failures=failures):
                self.run_both(check)

    def test_an_ordinary_run_costs_one_read_and_nothing_in_the_check_changes_its_outcome(self):
        def check(name, run):
            def ran():
                self.assertEqual(run(), "succeeded" if name == "publish" else "mirrored")
                self.assertEqual((self.hub.deleted, self.sleeps), ([], []))
                return [op[:2] for op in self.db.ops]
            self.hub.during_commit = lambda: None
            ops = ran()
            self.assertEqual(ops[-1], ("select", "trainings"))
            self.doCleanups()
            self.tearDown()
            self.setUp()
            self.hub.during_commit = lambda: None
            with patch.object(self.teacher, "erase_orphaned_model", side_effect=RuntimeError("kaputt"), create=True):
                self.assertEqual(ran(), ops[:-1])
        self.run_both(check)

    def test_a_run_that_never_reached_the_hub_does_not_ask(self):
        self.r2.objects.pop(r2_client.ckpt_key(self.tid, 1, 50000, "pretrained_model/config.json"))
        with patch.object(self.teacher, "erase_orphaned_model", side_effect=AssertionError, create=True) as asked:
            self.assertEqual(P.publish_sync(self.tid, 1), "refused")
        asked.assert_not_called()


class CappedPublish(PublishBase):
    """A capped / wall-capped publish (owner E32–E37): the newest ready checkpoint is
    published, its 11 files are kept under keep/, the row ends succeeded + continuable."""

    def setUp(self):
        super().setUp()
        self.db.attempt(self.tid, 1).update(end_reason="capped")
        self.db.row(self.tid).update(capped_step=42500, status_note=T.S22)
        self.cfiles = checkpoint_files(self.row, 42500, final=False)
        self.r2.put_checkpoint(self.tid, 1, 42500, self.cfiles)
        self.cck = self.db.add_checkpoint(self.tid, 1, 42500, state="ready", manifest=manifest_of(self.cfiles))

    def _keep_keys(self):
        return [r2_client.keep_key(self.tid, 42500, rel) for rel in AV.CHECKPOINT_RELPATHS]

    def test_capped_publish_keeps_the_copy_and_finishes_continuable(self):
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        (commit,) = self.hub.commits
        self.assertIn("time cap", commit[2])
        self.assertIn("step 42500 of 50000", commit[2])
        for key in self._keep_keys():
            self.assertIn(key, self.r2.objects)
        for rel in AV.CHECKPOINT_RELPATHS:
            self.assertEqual(self.r2.objects[r2_client.keep_key(self.tid, 42500, rel)], self.cfiles[rel])
        kept = self.db.kept(self.tid)
        self.assertEqual((kept["state"], kept["step"]), ("kept", 42500))
        r = self.db.row(self.tid)
        self.assertEqual((r["status"], r["current_step"]), ("succeeded", 42500))
        self.assertEqual(r["status_note"], T.s23(12600, 42500, 50000))
        self.assertEqual(r["continuable_until"], kept["expires_at"])
        # train/ gone, keep/ kept
        for key in self._keep_keys():
            self.assertIn(key, self.r2.objects)
        self.assertNotIn(r2_client.ckpt_key(self.tid, 1, 42500, "pretrained_model/config.json"), self.r2.objects)

    def test_a_copy_failure_retries_without_an_hf_call(self):
        self.r2.fail["copy"] = 1
        self.assertEqual(P.publish_sync(self.tid, 1), "retry")
        self.assertEqual(self.hub.commits, [])
        self.assertEqual(self.db.attempt(self.tid, 1)["publish_tries"], 1)
        self.assertIsNone(self.db.kept(self.tid))

    def test_a_head_fault_after_the_copy_retries_counted(self):
        # (4b)'s size check: a transport fault is Transient, counted and backed off (verifier m1).
        self.r2.fail["head"] = 1
        self.assertEqual(P.publish_sync(self.tid, 1), "retry")
        self.assertEqual(self.hub.commits, [])
        self.assertEqual(self.db.attempt(self.tid, 1)["publish_tries"], 1)
        self.assertIsNone(self.db.kept(self.tid))
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")

    def test_a_copy_that_wrote_nothing_retries_counted(self):
        # The copy answered but wrote nothing: (4b) sees R2Missing → Transient, no kept row (m1).
        with patch.object(r2_client, "copy_object", lambda src, dst: None):
            self.assertEqual(P.publish_sync(self.tid, 1), "retry")
        self.assertEqual(self.hub.commits, [])
        self.assertEqual(self.db.attempt(self.tid, 1)["publish_tries"], 1)
        self.assertIsNone(self.db.kept(self.tid))

    def test_a_head_fault_in_the_retry_precheck_retries_counted(self):
        # A retried publish re-checks the kept copy; a fault there is Transient too (m1).
        self.hub.fail_commit = 1
        self.assertEqual(P.publish_sync(self.tid, 1), "retry")
        self.assertIsNotNone(self.db.kept(self.tid))
        self.r2.fail["head"] = 1
        self.assertEqual(P.publish_sync(self.tid, 1), "retry")
        self.assertEqual(self.db.attempt(self.tid, 1)["publish_tries"], 2)
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")

    def test_a_retried_publish_never_moves_the_window(self):
        # The HF commit fails after the kept copy is made → retry; the kept row is
        # already inserted, so a retry with the clock advanced must not move expires_at.
        self.hub.fail_commit = 1
        self.assertEqual(P.publish_sync(self.tid, 1), "retry")
        first = self.db.kept(self.tid)["expires_at"]
        self.assertIsNotNone(first)
        self.clock.advance(3600)
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        self.assertEqual(self.db.kept(self.tid)["expires_at"], first)
        self.assertEqual(len(self.db.tables["training_kept_checkpoints"]), 1)

    def test_a_missing_capped_checkpoint_retries(self):
        self.cck["state"] = "deleted"
        self.assertEqual(P.publish_sync(self.tid, 1), "retry")
        self.assertEqual(self.hub.commits, [])

    def test_sweep_recovers_a_capped_row(self):
        self.db.attempt(self.tid, 1).update(publish_claimed_at=None)
        out = asyncio.run(P.recover_publish(self.db.row(self.tid), self.db.attempt(self.tid, 1), self.clock.t))
        self.assertEqual(out, "scheduled")
        self.assertEqual(self.db.row(self.tid)["status"], "succeeded")

    def test_wall_capped_note_and_message(self):
        self.db.attempt(self.tid, 1).update(end_reason="wall_capped")
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        self.assertIn("12 h limit", self.hub.commits[0][2])
        self.assertEqual(self.db.row(self.tid)["status_note"], T.s29(42500, 50000))

    def test_copy_unsupported_streams_through_a_presigned_put(self):
        self.r2.copy_unsupported = True
        with self.assertLogs("app.services.hf_publish", level="WARNING") as logs:
            self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        self.assertTrue(any("CopyObject unsupported" in m for m in logs.output))
        for rel in AV.CHECKPOINT_RELPATHS:
            self.assertEqual(self.r2.objects[r2_client.keep_key(self.tid, 42500, rel)], self.cfiles[rel])
        self.assertEqual(self.db.row(self.tid)["status"], "succeeded")

    def test_a_continuation_publishes_into_the_same_repo(self):
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")  # the parent, a capped commit
        # the child: a normal final publish into the SAME repo (one more commit)
        child = self.db.add_training(status="running", current_attempt=1, continued_from=self.tid,
                                     model_name=self.row["model_name"], dataset_name="u/ds", dataset_fps=30.0,
                                     training_params=self.row["training_params"])
        self.db.add_attempt(child["id"], 1, state="ended", end_reason="succeeded", backend="runpod_secure")
        files = checkpoint_files(child, 50000, final=True)
        self.r2.put_checkpoint(child["id"], 1, 50000, files)
        self.db.add_checkpoint(child["id"], 1, 50000, state="ready", manifest=manifest_of(files))
        self.assertEqual(P.publish_sync(child["id"], 1), "succeeded")
        self.assertEqual(len(self.hub.commits), 2)
        self.assertEqual({c[0] for c in self.hub.commits}, {self.row["model_name"]})

    def test_the_uncapped_path_is_unchanged(self):
        # a fence: a non-capped (final) publish never touches keep/ or the kept table.
        self.db.attempt(self.tid, 1).update(end_reason="succeeded")
        self.db.row(self.tid).update(capped_step=None)
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        self.assertIsNone(self.db.kept(self.tid))
        self.assertEqual(self.r2.copies, [])
        self.assertIn("trained model", self.hub.commits[0][2])


class CapLikePublishes(PublishBase):
    """052 (§9.3, owner Q-A, R3-1): every cap-like end publishes the newest ready checkpoint
    with its own note and commit message; S23 names the row's own limit with hours_de."""

    def setUp(self):
        super().setUp()
        self.db.row(self.tid).update(capped_step=42500, status_note=T.S34)
        files = checkpoint_files(self.row, 42500, final=False)
        self.r2.put_checkpoint(self.tid, 1, 42500, files)
        self.db.add_checkpoint(self.tid, 1, 42500, state="ready", manifest=manifest_of(files))

    def publish(self, end_reason, **row):
        self.db.attempt(self.tid, 1).update(end_reason=end_reason)
        self.db.row(self.tid).update(**row)
        self.assertEqual(P.publish_sync(self.tid, 1), "succeeded")
        (commit,) = self.hub.commits
        r = self.db.row(self.tid)
        self.assertEqual((r["status"], r["current_step"]), ("succeeded", 42500))
        self.assertIsNotNone(r["continuable_until"])
        return r["status_note"], commit[2]

    def why(self, text):
        return f"EduBotics: model at step 42500 of 50000 (training {self.tid}, {text})"

    def test_a_students_stop(self):
        self.assertEqual(self.publish("stopped", stop_requested_by_role="student"),
                         (T.s31(42500, 50000), self.why("stopped")))

    def test_a_teachers_stop(self):
        self.assertEqual(self.publish("stopped", stop_requested_by_role="teacher"),
                         (T.s33(42500, 50000), self.why("stopped")))

    def test_four_attempts(self):
        self.assertEqual(self.publish("attempts_out"), (T.s35(42500, 50000), self.why("4 attempts")))

    def test_no_gpu(self):
        self.assertEqual(self.publish("no_gpu"), (T.s36(42500, 50000), self.why("no GPU")))

    def test_a_later_checkpoint_refused(self):
        self.assertEqual(self.publish("content_refused"),
                         (T.s38(42500, 50000), self.why("later checkpoint refused")))

    def test_the_cap_names_the_rows_own_limit(self):
        note, msg = self.publish("capped", reserved_hours=1)
        self.assertEqual((note, msg), (T.s23(3600, 42500, 50000), self.why("time cap")))
        self.assertIn("Nach 1 Stunde bei Schritt", note)
        self.assertNotIn("1 Stunden", note)

    def test_a_pre_ledger_row_keeps_three_and_a_half_hours(self):
        note, _ = self.publish("capped", reserved_hours=None)
        self.assertIn("3,5 Stunden", note)


class Hashes(unittest.TestCase):
    def test_git_blob_sha1(self):
        self.assertEqual(P.git_blob_sha1(b"hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")
        self.assertEqual(P.git_blob_sha1(b""), "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")


if __name__ == "__main__":
    unittest.main()
