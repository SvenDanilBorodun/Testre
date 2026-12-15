# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The deletion of a student who asked for it also erases, in the student's own Hugging Face account, what EduBotics
recorded for that student (G.2; owner Q9, scope OQ-1/OQ-2).

Since SA-08 the platform token never acts outside the organisation, so a deletion reported every repo in the
student's own namespace and left it there. The owner decided on 2026-12-15 (Q9) that a confirmed deletion also deletes
the student's own datasets with the stored token, then the token, and on 2026-12-20 how far that reaches (OQ-1): only
datasets EduBotics recorded for THIS student (the recorder's `<account>/<robot type>_<task>` name), named by no other
EduBotics account's `datasets` or `trainings` rows, registered no later than the request; in an account another
EduBotics account also stores, nothing at all, and the teacher is told why. OQ-2: while the request is open, the
teacher's direct deletion acts there too. This holds:

- only while the student's own request is open, through any of the deletion routes; without one nothing acts there;
- the reach above, each kept repo with its German reason, and the two scenarios of verifier finding VP-1 (a classmate
  on a shared class account, a dataset that is not an EduBotics recording) as regressions;
- the deletes run BEFORE the account delete, bounded and classified (VP-3): 401/403 a refusal reported per repo,
  404 settled, 429/5xx/timeout/network retried, and a Hub that still does not answer leaves the account (and the
  token, for the retry) in place with a German 503;
- the comparisons are case-insensitive, an already-gone dataset is settled, and a student whose only repos are own
  datasets is told the erasure is complete (VP-4);
- the plaintext token reaches no log record, no answer and no failure reason;
- the request (`/me/delete`) keeps the token, and names it only when one is stored (VP-2).
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from app.tests.test_dataset_identity_routes import _ensure_stubs
from app.tests.test_gdpr_erasure_honesty import ORG, _Supabase, _t, _Table

REPO = Path(__file__).resolve().parents[4]
PROFILES = REPO / "physical_ai_tools" / "physical_ai_server" / "physical_ai_server" / "robot_profiles.py"
NAME_CASES = REPO / "physical_ai_tools" / "physical_ai_manager" / "src" / "utils" / "__tests__" / "datasetName.cases.json"
STUDENT_TOKEN = "hf_" + "Q" * 34          # the student's own token (a synthetic one of the right shape)
PLATFORM = "hf_platform_for_tests"
KEY_ENV = {"EDUBOTICS_HF_TOKEN_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=", "HF_TOKEN": PLATFORM}
REQUESTED = "2026-12-10T08:00:00+00:00"
BEFORE = "2026-12-01T08:00:00+00:00"
AFTER = "2026-12-12T08:00:00+00:00"


def _d(repo, owner="stu1", workgroup=None, created=BEFORE):
    """A datasets (registry) row with its registration time."""
    return {"hf_repo_id": repo, "owner_user_id": owner, "workgroup_id": workgroup, "created_at": created}


class _LikeTable(_Table):
    """The shared table double plus PostgREST's ``ilike`` (``%`` and ``_`` as SQL wildcards, case-insensitive)."""

    def __init__(self, store, name):
        super().__init__(store, name)
        self._like = {}

    def ilike(self, col, pattern):
        rx = "".join(".*" if c == "%" else "." if c == "_" else re.escape(c) for c in pattern)
        self._like[col] = re.compile(rx, re.I | re.S)
        return self

    def execute(self):
        out = super().execute()
        rows = [r for r in out.data if all(isinstance(r.get(c), str) and rx.fullmatch(r[c])
                                           for c, rx in self._like.items())]
        return SimpleNamespace(data=rows)


class _LikeSupabase(_Supabase):
    def table(self, name):
        return _LikeTable(self._store, name)


class _HubError(Exception):
    """An HTTP error of the Hub's shape (huggingface_hub's HfHubHTTPError carries ``.response``)."""

    def __init__(self, status):
        super().__init__("HTTP %d for url: https://huggingface.co/api/repos/delete" % status)
        self.response = SimpleNamespace(status_code=status)


class _Recorder:
    """An HfApi class that records ``(token, repo_id, repo_type)`` for every delete. ``answers`` maps a repo to the
    list of exceptions its successive calls raise (``None`` = success; the last one repeats); ``block`` makes a call
    of that repo wait on an event."""

    def __init__(self, answers=None, block=None):
        self.deleted = []
        self.calls = []
        answers = {k: list(v) for k, v in (answers or {}).items()}
        rec = self

        class _HfApi:
            def __init__(self, *a, token=None, **k):
                self._token = token

            def delete_repo(self, repo_id=None, repo_type=None, **k):
                rec.calls.append((self._token, repo_id, repo_type))
                if block is not None and repo_id in block[0]:
                    block[1].wait(10)
                    raise RuntimeError("no answer")
                queue = answers.get(repo_id)
                exc = (queue.pop(0) if len(queue) > 1 else queue[0]) if queue else None
                if exc is not None:
                    raise exc
                rec.deleted.append((self._token, repo_id, repo_type))

        self.HfApi = _HfApi


class OwnNamespaceErasure(unittest.TestCase):
    def setUp(self):
        _ensure_stubs()
        self.env = patch.dict(os.environ, KEY_ENV)
        self.env.start()
        self.addCleanup(self.env.stop)
        from app.routes import teacher
        from app.services import hf_credentials
        hf_credentials._reset_for_tests()
        self.addCleanup(hf_credentials._reset_for_tests)
        self.teacher = teacher
        self.cred = hf_credentials
        fast = patch.object(teacher, "_OWN_DELETE_RETRY_S", (0.0, 0.0))
        fast.start()
        self.addCleanup(fast.stop)

    def _cred_row(self, name="alice", token=STUDENT_TOKEN, user="stu1"):
        return {"user_id": user, "hf_username": name, "token_ciphertext": self.cred.encrypt(user, token),
                "token_fp": self.cred.fingerprint(token)}

    def _store(self, requested=True, cred=None, datasets=None, trainings=None, others=(), users=()):
        return {
            "users": [{"id": "stu1", "hf_username": "alice",
                       "deletion_requested_at": REQUESTED if requested else None}, *users],
            "user_hf_credentials": [cred if cred is not None else self._cred_row(), *others],
            "datasets": datasets if datasets is not None else [
                _d("alice/omx_f_a"), _d("alice/shared", workgroup="wg1"), _d("bob/x"), _d("bob/omx_f_x"),
                _d(f"{ORG}/org-ds")],
            "trainings": trainings if trainings is not None else [_t(f"{ORG}/act-stu1", "alice/only_trained")],
        }

    def _erase(self, store, answers=None, fail_account=False, block=None, route=None):
        rec = _Recorder(answers, block)
        sb = _LikeSupabase(store)
        if fail_account:
            def failing(uid):
                raise RuntimeError("auth down")
            sb.auth.admin.delete_user = failing
        with patch.object(self.teacher, "get_supabase", lambda: sb), \
                patch.object(self.teacher, "HfApi", rec.HfApi), \
                patch.object(self.teacher, "_assert_student_owned", lambda *a: None), \
                self.assertLogs(level="DEBUG") as logs:
            try:
                out = (route or self.teacher.erase_student_account)("stu1")
            except Exception as exc:          # noqa: BLE001 - the answer the caller gets
                out = exc
            self.teacher.logger.info("end of the erasure")
        self.sb = sb
        return out, rec, "\n".join(logs.output)

    def _direct(self, student_id):
        """The teacher's own „Schüler löschen" (DELETE /teacher/students/{id}), ownership asserted."""
        return self.teacher.delete_student(student_id, teacher={"id": "t1"})

    def _own(self, rec):
        return [r for tok, r, _ in rec.deleted if tok == STUDENT_TOKEN]

    def _reasons(self, out):
        return {f["repo_id"]: f["reason"] for f in out.get("hf_failures", [])}

    def test_a_requested_deletion_erases_the_own_recorded_datasets_with_the_students_token(self):
        out, rec, _ = self._erase(self._store())
        self.assertEqual([(r, t) for tok, r, t in rec.deleted if tok == STUDENT_TOKEN], [("alice/omx_f_a", "dataset")])
        self.assertEqual([(tok, r) for tok, r, _ in rec.deleted if tok != STUDENT_TOKEN],
                         [(PLATFORM, f"{ORG}/act-stu1")])
        reasons = self._reasons(out)
        self.assertNotIn("alice/omx_f_a", reasons)
        self.assertNotIn("alice/shared", reasons)                       # workgroup-shared: skipped, as before
        self.assertEqual(reasons["bob/x"], self.teacher._KEEP_NOT_PROVEN_DE)        # another namespace: untouched
        self.assertEqual(reasons["bob/omx_f_x"], self.teacher._KEEP_NOT_PROVEN_DE)  # even of the recorder's shape
        self.assertEqual(reasons["alice/only_trained"], self.teacher._KEEP_OWN_NAMESPACE_DE)  # not a registry row

    def test_the_own_datasets_go_before_the_account(self):
        order = []
        store = self._store()
        rec = _Recorder()
        sb = _LikeSupabase(store)
        sb.auth.admin.delete_user = lambda uid: order.append("account")
        real = rec.HfApi

        class _Ordered(real):
            def delete_repo(self, repo_id=None, **k):
                order.append(repo_id)
                return super().delete_repo(repo_id=repo_id, **k)

        with patch.object(self.teacher, "get_supabase", lambda: sb), patch.object(self.teacher, "HfApi", _Ordered):
            self.teacher.erase_student_account("stu1")
        self.assertEqual(order, ["alice/omx_f_a", "account", f"{ORG}/act-stu1"])

    def test_a_direct_deletion_without_a_request_never_acts_in_the_students_account(self):
        out, rec, _ = self._erase(self._store(requested=False), route=self._direct)
        self.assertEqual(self._own(rec), [])
        self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._KEEP_OWN_NAMESPACE_DE)

    def test_a_direct_deletion_while_the_request_is_open_acts_there_with_the_same_scope(self):
        """OQ-2: the open request is the student's instruction, whichever button carries it out."""
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/my-music-lyrics")])
        out, rec, _ = self._erase(store, route=self._direct)
        self.assertEqual(self._own(rec), ["alice/omx_f_a"])
        self.assertEqual(self._reasons(out)["alice/my-music-lyrics"], self.teacher._OWN_NOT_RECORDED_DE)

    def test_a_classmate_on_a_shared_class_account_loses_nothing(self):
        """VP-1, scenario 1: stu1 and stu2 both stored a token of the class account „klasse7"; the sweep registered
        stu2's recording for stu1 too. Nothing is deleted in that account, and the teacher is told why."""
        store = self._store(
            cred=self._cred_row(name="klasse7"),
            others=[{"user_id": "stu2", "hf_username": "Klasse7"}],
            datasets=[_d("klasse7/omx_f_stu1-turm"), _d("klasse7/omx_f_stu2-greifen"),
                      _d("klasse7/omx_f_stu2-greifen", owner="stu2")],
            trainings=[_t(dataset="klasse7/omx_f_stu2-greifen", user="stu2")])
        out, rec, _ = self._erase(store)
        self.assertEqual(rec.calls and [r for tok, r, _ in rec.calls if tok == STUDENT_TOKEN], [])
        reasons = self._reasons(out)
        self.assertEqual(reasons["klasse7/omx_f_stu1-turm"], self.teacher._OWN_SHARED_ACCOUNT_DE)
        self.assertEqual(reasons["klasse7/omx_f_stu2-greifen"], self.teacher._OWN_SHARED_ACCOUNT_DE)
        self.assertIs(out["hf_erasure_complete"], False)

    def test_an_account_another_users_profile_still_names_is_shared_too(self):
        store = self._store(users=[{"id": "stu9", "hf_username": "ALICE", "deletion_requested_at": None}])
        out, rec, _ = self._erase(store)
        self.assertEqual(self._own(rec), [])
        self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._OWN_SHARED_ACCOUNT_DE)

    def test_a_dataset_that_is_not_an_edubotics_recording_is_never_deleted(self):
        """VP-1, scenario 2: the sweep registered every PUBLIC dataset of the account."""
        store = self._store(datasets=[_d("alice/omx_f_turm"), _d("alice/my-music-lyrics"), _d("alice/so100_x"),
                                      _d("alice/omx_f_a--b"), _d("alice/omx_f_")])
        out, rec, _ = self._erase(store)
        self.assertEqual(self._own(rec), ["alice/omx_f_turm"])
        reasons = self._reasons(out)
        for repo in ("alice/my-music-lyrics", "alice/so100_x", "alice/omx_f_a--b", "alice/omx_f_"):
            with self.subTest(repo=repo):
                self.assertEqual(reasons[repo], self.teacher._OWN_NOT_RECORDED_DE)

    def test_a_dataset_registered_after_the_request_stays(self):
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_later", created=AFTER),
                                      _d("alice/omx_f_unknown", created=None)])
        out, rec, _ = self._erase(store)
        self.assertEqual(self._own(rec), ["alice/omx_f_a"])
        reasons = self._reasons(out)
        self.assertEqual(reasons["alice/omx_f_later"], self.teacher._OWN_AFTER_REQUEST_DE)
        self.assertEqual(reasons["alice/omx_f_unknown"], self.teacher._OWN_AFTER_REQUEST_DE)

    def test_a_dataset_another_account_names_stays(self):
        store = self._store(
            datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_group"), _d("alice/omx_f_reg"),
                      _d("Alice/OMX_F_REG", owner="stu5")],
            trainings=[_t(dataset="ALICE/omx_f_group", user="stu4"), _t(dataset="alice/omx_f_a", user="stu1")])
        out, rec, _ = self._erase(store)
        self.assertEqual(self._own(rec), ["alice/omx_f_a"])
        reasons = self._reasons(out)
        self.assertEqual(reasons["alice/omx_f_group"], self.teacher._OWN_USED_BY_OTHERS_DE)
        self.assertEqual(reasons["alice/omx_f_reg"], self.teacher._OWN_USED_BY_OTHERS_DE)

    def test_a_cross_reference_read_that_may_be_cut_short_proves_nothing(self):
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b", owner="stu5")])
        with patch.object(self.teacher, "_OWN_XREF_LIMIT", 1):
            out, rec, _ = self._erase(store)
        self.assertEqual(self._own(rec), [])
        self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._KEEP_NOT_PROVEN_DE)

    def test_an_unreadable_table_refuses_retryably_before_anything_is_deleted(self):
        class _Broken(_LikeTable):
            def ilike(self, col, pattern):
                raise RuntimeError("PostgREST down")

        class _BrokenSupabase(_LikeSupabase):
            def table(self, name):
                return _Broken(self._store, name)

        rec = _Recorder()
        sb = _BrokenSupabase(self._store())
        with patch.object(self.teacher, "get_supabase", lambda: sb), patch.object(self.teacher, "HfApi", rec.HfApi):
            with self.assertRaises(Exception) as caught, self.assertLogs(level="ERROR"):
                self.teacher.erase_student_account("stu1")
        self.assertEqual(getattr(caught.exception, "status_code", None), 503)
        self.assertEqual((rec.calls, sb.deleted_user), ([], None))

    def test_a_denied_account_is_never_acted_in(self):
        store = self._store(cred=self._cred_row(name="lerobot"), datasets=[_d("lerobot/omx_f_a")])
        out, rec, _ = self._erase(store)
        self.assertEqual(self._own(rec), [])

    def test_the_names_compare_case_insensitively(self):
        store = self._store(cred=self._cred_row(name="Alice"), datasets=[_d("aLiCe/omx_f_a")])
        out, rec, _ = self._erase(store)
        self.assertEqual(self._own(rec), ["aLiCe/omx_f_a"])

    def test_a_token_that_does_not_decrypt_erases_nothing_there_and_says_why(self):
        bad = self._cred_row()
        bad["token_fp"] = "0" * 16
        out, rec, _ = self._erase(self._store(cred=bad))
        self.assertEqual([r for tok, r, _ in rec.calls if tok != PLATFORM], [])
        self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._OWN_TOKEN_UNUSABLE_DE)
        self.assertIs(out["hf_erasure_complete"], False)

    def test_a_refused_delete_is_reported_and_the_account_deletion_stands(self):
        for status in (401, 403):
            with self.subTest(status=status):
                out, rec, _ = self._erase(self._store(), answers={"alice/omx_f_a": [_HubError(status)]})
                self.assertIs(out["ok"], True)
                self.assertEqual(self.sb.deleted_user, "stu1")
                self.assertIs(out["hf_erasure_complete"], False)
                self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._OWN_DELETE_REFUSED_DE)
                self.assertEqual(len([c for c in rec.calls if c[0] == STUDENT_TOKEN]), 1, "never retried")

    def test_another_refusal_is_reported_without_blaming_the_token(self):
        out, rec, _ = self._erase(self._store(), answers={"alice/omx_f_a": [_HubError(400)]})
        self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._OWN_DELETE_FAILED_DE)
        self.assertEqual(self.sb.deleted_user, "stu1")

    def test_an_already_gone_dataset_is_settled(self):
        out, rec, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[_t(f"{ORG}/act-stu1")]),
                                  answers={"alice/omx_f_a": [_HubError(404)]})
        self.assertEqual(out, {"ok": True, "hf_erasure_complete": True})

    def test_a_student_whose_only_repos_are_own_datasets_is_told_it_is_complete(self):
        out, rec, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]))
        self.assertEqual(out, {"ok": True, "hf_erasure_complete": True})
        self.assertEqual(self._own(rec), ["alice/omx_f_a"])

    def test_a_transient_answer_is_asked_again(self):
        for first in (_HubError(429), _HubError(502), httpx.ConnectError("down"), OSError("reset")):
            with self.subTest(first=type(first).__name__):
                out, rec, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                          answers={"alice/omx_f_a": [first, None]})
                self.assertEqual(out, {"ok": True, "hf_erasure_complete": True})
                self.assertEqual(len([c for c in rec.calls if c[0] == STUDENT_TOKEN]), 2)

    def test_a_hub_that_never_answers_leaves_the_account_and_the_token_for_the_retry(self):
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b")], trainings=[])
        out, rec, logs = self._erase(store, answers={"alice/omx_f_a": [None], "alice/omx_f_b": [_HubError(503)]})
        self.assertEqual(getattr(out, "status_code", None), 503)
        self.assertIn("NICHT gelöscht", out.detail)
        self.assertIn("1 von 2", out.detail)
        self.assertIsNone(self.sb.deleted_user, "the account stays")
        self.assertEqual(len([c for c in rec.calls if c[1] == "alice/omx_f_b"]), 3, "one try and two retries")
        self.assertTrue(store["user_hf_credentials"], "the token stays for the retry")
        # The retry: the first dataset is gone by now, the Hub answers again.
        out, rec, _ = self._erase(store, answers={"alice/omx_f_a": [_HubError(404)]})
        self.assertEqual(out, {"ok": True, "hf_erasure_complete": True})

    def test_a_delete_that_hangs_is_bounded(self):
        release = threading.Event()
        self.addCleanup(release.set)
        with patch.object(self.teacher, "_OWN_DELETE_TIMEOUT_S", 0.05):
            out, rec, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                      block=({"alice/omx_f_a"}, release))
        self.assertEqual(getattr(out, "status_code", None), 503)
        self.assertIsNone(self.sb.deleted_user)

    def test_the_retries_wait_their_delays(self):
        waits = []
        with patch.object(self.teacher, "_OWN_DELETE_RETRY_S", (2.0, 4.0)), \
                patch.object(self.teacher.time, "sleep", waits.append), self.assertLogs(level="WARNING"):
            outcome = self.teacher._own_delete_outcome(_Recorder({"r": [_HubError(500)]}).HfApi(), "r")
        self.assertEqual((outcome, waits), ("unreachable", [2.0, 4.0]))

    def test_no_hub_call_with_the_students_token_after_the_account_deletion_fails(self):
        out, rec, _ = self._erase(self._store(), fail_account=True)
        self.assertEqual(getattr(out, "status_code", None), 500)
        self.assertEqual([r for tok, r, _ in rec.calls if tok == PLATFORM], [], "the organisation's models wait")

    def test_a_complete_erasure_says_so(self):
        store = self._store(datasets=[_d("alice/omx_f_a")], trainings=[_t(f"{ORG}/act-stu1")])
        out, rec, _ = self._erase(store)
        self.assertEqual(out, {"ok": True, "hf_erasure_complete": True})
        self.assertIn((STUDENT_TOKEN, "alice/omx_f_a", "dataset"), rec.deleted)

    def test_the_plaintext_token_is_in_no_log_answer_or_reason(self):
        for answers in ({}, {"alice/omx_f_a": [_HubError(403)]}, {"alice/omx_f_a": [_HubError(503)]}):
            with self.subTest(answers=answers):
                out, _, logs = self._erase(self._store(), answers=answers)
                answer = repr(out) + repr(getattr(out, "detail", ""))
                self.assertNotIn(STUDENT_TOKEN, logs)
                self.assertNotIn(STUDENT_TOKEN, answer)
                self.assertNotIn(STUDENT_TOKEN[:12], logs + answer)


class TheRecorderNameRule(unittest.TestCase):
    """``teacher._is_recorded_name`` is the recorder's own naming rule (``DataManager.__init__``'s
    ``f'{safe_user_id}/{robot_type}_{safe_task_name}'``), never an invented one: its robot types are the arm profiles'
    ``data_robot_type`` and every task name the recorder's sanitiser writes (the shared fixture both the server and
    the page are held to) passes it."""

    @classmethod
    def setUpClass(cls):
        _ensure_stubs()
        from app.routes import teacher
        cls.teacher = teacher

    def test_the_robot_types_are_the_profiles_data_robot_types(self):
        spec = importlib.util.spec_from_file_location("robot_profiles_for_the_name_rule", PROFILES)
        profiles = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {spec.name: profiles}):     # its dataclasses resolve their own module
            spec.loader.exec_module(profiles)
        self.assertEqual(sorted(self.teacher.RECORDER_ROBOT_TYPES),
                         sorted({p.data_robot_type for p in profiles.ROBOT_PROFILES.values()}))

    def test_every_name_the_recorder_writes_passes(self):
        cases = json.loads(NAME_CASES.read_text(encoding="utf-8"))["cases"]
        tasks = [c["task"] for c in cases if c["task"]]
        self.assertGreater(len(tasks), 30)
        for robot_type in self.teacher.RECORDER_ROBOT_TYPES:
            for task in tasks:
                with self.subTest(name=f"{robot_type}_{task}"):
                    self.assertTrue(self.teacher._is_recorded_name(f"alice/{robot_type}_{task}"))


class TheSweepAndTheSyncLeaveAStudentWithAnOpenRequestAlone(unittest.TestCase):
    """The erasure deletes what was registered before the request, so nothing is registered for that student
    meanwhile (owner OQ-1)."""

    def setUp(self):
        _ensure_stubs()

    def test_the_sweep_skips_the_student(self):
        from app.services import dataset_sweep

        class _Users:
            def __init__(self, rows):
                self.rows = rows

            def table(self, _name):
                return self

            def select(self, *_a, **_k):
                return self

            @property
            def not_(self):
                return self

            def is_(self, *_a, **_k):
                return self

            def limit(self, *_a, **_k):
                return self

            def execute(self):
                return SimpleNamespace(data=self.rows)

        rows = [{"id": "u1", "hf_username": "alice", "workgroup_id": None, "deletion_requested_at": REQUESTED},
                {"id": "u2", "hf_username": "bob", "workgroup_id": None, "deletion_requested_at": None}]
        self.assertEqual([r["id"] for r in dataset_sweep._students_with_hf_username(_Users(rows))], ["u2"])

    def test_synchronisieren_answers_409_in_german(self):
        from app.routes import datasets

        with patch.object(datasets, "get_user_profile",
                          lambda _uid: {"id": "u1", "deletion_requested_at": REQUESTED}), \
                patch.object(datasets, "get_supabase", lambda: self.fail("nothing is read")):
            with self.assertRaises(Exception) as caught:
                datasets.sync_datasets(user=SimpleNamespace(id="u1"))
        self.assertEqual(getattr(caught.exception, "status_code", None), 409)
        self.assertIn("Löschanfrage", caught.exception.detail)


class TheRequestKeepsTheToken(unittest.TestCase):
    """`/me/delete` no longer removes the stored token: the confirmed erasure acts with it."""

    def setUp(self):
        _ensure_stubs()
        from app.routes import me as meroute
        from app.tests.test_hf_token_route import FakeSupabase, UID
        self.me = meroute
        self.uid = UID
        self.sb = FakeSupabase()
        p = patch.object(meroute, "get_supabase", return_value=self.sb)
        p.start()
        self.addCleanup(p.stop)

    def _ask(self, role="student"):
        return asyncio.run(self.me.delete_my_account(profile={"id": self.uid, "role": role, "workgroup_id": None}))

    def test_the_credential_row_stays_and_the_message_says_what_happens_to_it(self):
        self.sb.credentials[self.uid] = {"user_id": self.uid}
        out = self._ask()
        self.assertIn(self.uid, self.sb.credentials)
        self.assertIs(out["hf_token_removed"], False)
        self.assertIn("mit deinem gespeicherten Hugging-Face-Token", out["message"])
        self.assertIn("die EduBotics für dich angelegt hat", out["message"])
        self.assertIn("bis zu deiner Anfrage", out["message"])
        self.assertIn("anderen EduBotics-Konto", out["message"])
        self.assertNotIn("vom Server entfernt", out["message"])

    def test_without_a_stored_token_the_message_promises_no_token_action(self):
        """VP-2: a student with no stored token, and a teacher (only students store one), are told to delete in
        their own account themselves; nothing is said about a token."""
        for role, stored in (("student", False), ("teacher", True)):
            with self.subTest(role=role):
                self.sb.credentials.clear()
                if stored:
                    self.sb.credentials[self.uid] = {"user_id": self.uid}
                out = self._ask(role)
                self.assertNotIn("Token", out["message"])
                self.assertIn("musst du dort selbst löschen", out["message"])


if __name__ == "__main__":
    unittest.main()
