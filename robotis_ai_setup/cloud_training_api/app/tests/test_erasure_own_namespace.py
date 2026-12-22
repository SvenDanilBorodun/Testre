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
- the request (`/me/delete`) keeps the token, and names it only when one is stored (VP-2);
- round 3 (VERIFY-RV2-P21): a workgroup recording in the own account is listed as kept, never left out (RV2D-1);
  only an observed end state is „gelöscht": every delete is followed by a read, a redirect is no delete (RV2D-3),
  and one whoami per erasure says whether a „not found" can be believed (RV2D-4); „Ohne Hugging Face fortfahren"
  tries the Hub first and goes on only when this very call failed there, with what it deleted reported deleted
  (RV2D-5, RV2D-6); no logger names a dataset (RV2D-7); the deadline is a hard total (RV2D-8); and the smaller
  findings RV2D-9 to RV2D-15.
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
from app.tests.test_gdpr_erasure_honesty import ORG, _coded_exception, _Supabase, _t, _Table, _use_the_real_hub

REPO = Path(__file__).resolve().parents[4]
PROFILES = REPO / "physical_ai_tools" / "physical_ai_server" / "physical_ai_server" / "robot_profiles.py"
NAME_CASES = REPO / "physical_ai_tools" / "physical_ai_manager" / "src" / "utils" / "__tests__" / "datasetName.cases.json"
STUDENT_TOKEN = "hf_" + "Q" * 34          # the student's own token (a synthetic one of the right shape)
PLATFORM = "hf_platform_for_tests"
KEY_ENV = {"EDUBOTICS_HF_TOKEN_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=", "HF_TOKEN": PLATFORM}
REQUESTED = "2026-12-10T08:00:00+00:00"
BEFORE = "2026-12-01T08:00:00+00:00"
AFTER = "2026-12-12T08:00:00+00:00"


def _d(repo, owner="stu1", workgroup=None, created=BEFORE, robot_type="omx_f"):
    """A datasets (registry) row with its registration time; ``robot_type`` set = the live upload registration's
    (``POST /datasets``), None = a row only the sweep or „Synchronisieren“ found."""
    return {"hf_repo_id": repo, "owner_user_id": owner, "workgroup_id": workgroup, "created_at": created,
            "robot_type": robot_type}


GONE = (404, {"X-Error-Code": "RepoNotFound"})   # the Hub's own „no such repository"
# whoami-v2 of the student's token: a classic write token sees every repository of its account.
WRITE_TOKEN = (200, {}, {"name": "alice", "auth": {"accessToken": {"role": "write"}}})


def _fine_grained(name="alice", permissions=("repo.write",), entity_type="user"):
    """whoami-v2 of a fine-grained token scoped to ``entity_type`` ``name`` with ``permissions``."""
    return (200, {}, {"name": "alice", "id": "u-alice", "auth": {"accessToken": {"role": "fineGrained", "fineGrained": {
        "scoped": [{"entity": {"type": entity_type, "name": name, "_id": "u-" + name},
                    "permissions": list(permissions)}], "global": []}}}})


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


class _Hub:
    """The Hub as the own-account erasure sees it: a REAL httpx client over a mock transport, so huggingface_hub's
    own ``hf_raise_for_status`` classifies every answer. ``answers`` maps ``(method, repo)`` to the answers its
    successive calls get (the last repeats): a status, ``(status, headers)``, ``(status, headers, json)`` or an
    exception to raise. Unlisted, a DELETE deletes (200) and a GET finds nothing (``GONE``). The erasure's one
    whoami (``("WHOAMI", None)``, recorded in ``whoami``, not in ``calls``) answers ``WRITE_TOKEN``.
    ``on_call(method, repo)`` runs first for a dataset call. ``kind="model"``: the organisation models' Hub, behind
    the REAL ``HfApi`` (``OwnNamespaceErasure._erase_models``)."""

    def __init__(self, answers=None, on_call=None, kind="dataset"):
        self.kind = kind
        self.calls = []
        self.whoami = []
        self.deleted = []
        self.clients = []
        self._answers = {k: list(v) for k, v in (answers or {}).items()}
        self._on_call = on_call

    def _answer(self, key, default):
        queue = self._answers.get(key)
        answer = (queue.pop(0) if len(queue) > 1 else queue[0]) if queue else None
        return default if answer is None else answer

    @staticmethod
    def _response(answer):
        if isinstance(answer, Exception):
            raise answer
        status, headers, body = (answer + (None,) * 2)[:3] if isinstance(answer, tuple) else (answer, {}, None)
        return httpx.Response(status, headers=headers or {}, json=body if body is not None else {"error": "x"})

    def _handle(self, request):
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if request.url.path == "/api/whoami-v2":
            self.whoami.append(token)
            return self._response(self._answer(("WHOAMI", None), WRITE_TOKEN))
        if request.method == "DELETE":
            body = json.loads(request.content)
            repo = "%s/%s" % (body["organization"], body["name"])
            assert body["type"] == self.kind, body
        else:
            repo = request.url.path.split("/api/datasets/", 1)[1]
        self.calls.append((request.method, repo, token))
        if self._on_call is not None:
            self._on_call(request.method, repo)
        answer = self._answer((request.method, repo), 200 if request.method == "DELETE" else GONE)
        response = self._response(answer)
        if request.method == "DELETE" and response.status_code == 200:
            self.deleted.append((token, repo))
        return response

    def client(self):
        client = httpx.Client(transport=httpx.MockTransport(self._handle))
        self.clients.append(client)
        return client


class _Recorder:
    """An HfApi class that records ``(token, repo_id, repo_type)`` for every delete: the PLATFORM token's
    organisation-model erasure (the own-account erasure never builds an HfApi)."""

    def __init__(self):
        self.deleted = []
        self.calls = []
        rec = self

        class _HfApi:
            def __init__(self, *a, token=None, **k):
                self._token = token

            def delete_repo(self, repo_id=None, repo_type=None, **k):
                rec.calls.append((self._token, repo_id, repo_type))
                rec.deleted.append((self._token, repo_id, repo_type))

        self.HfApi = _HfApi


class OwnNamespaceErasure(unittest.TestCase):
    def setUp(self):
        _ensure_stubs()
        _use_the_real_hub(self)
        _coded_exception(self)
        self.env = patch.dict(os.environ, KEY_ENV)
        self.env.start()
        self.addCleanup(self.env.stop)
        from app.routes import teacher
        from app.services import hf_credentials
        hf_credentials._reset_for_tests()
        self.addCleanup(hf_credentials._reset_for_tests)
        self.teacher = teacher
        self.cred = hf_credentials
        self.sleeps = []
        for target, value in (("_OWN_DELETE_RETRY_S", (0.0, 0.0)),):
            p = patch.object(teacher, target, value)
            p.start()
            self.addCleanup(p.stop)
        sleep = patch.object(teacher.time, "sleep", self.sleeps.append)
        sleep.start()
        self.addCleanup(sleep.stop)

    def _cred_row(self, name="alice", token=STUDENT_TOKEN, user="stu1"):
        return {"user_id": user, "hf_username": name, "token_ciphertext": self.cred.encrypt(user, token),
                "token_fp": self.cred.fingerprint(token)}

    def _store(self, requested=True, cred=None, datasets=None, trainings=None, others=(), users=()):
        return {
            "users": [{"id": "stu1", "role": "student", "hf_username": "alice",
                       "deletion_requested_at": REQUESTED if requested else None}, *users],
            "user_hf_credentials": [cred if cred is not None else self._cred_row(), *others],
            "datasets": datasets if datasets is not None else [
                _d("alice/omx_f_a"), _d("alice/shared", workgroup="wg1"), _d("bob/x"), _d("bob/omx_f_x"),
                _d(f"{ORG}/org-ds")],
            "trainings": trainings if trainings is not None else [_t(f"{ORG}/act-stu1", "alice/only_trained")],
        }

    def _erase(self, store, answers=None, fail_account=None, route=None, hub=None, **kwargs):
        rec = _Recorder()
        hub = hub or _Hub(answers)
        sb = _LikeSupabase(store)
        if fail_account is not None:
            def failing(uid):
                raise fail_account
            sb.auth.admin.delete_user = failing
        with patch.object(self.teacher, "get_supabase", lambda: sb), \
                patch.object(self.teacher, "HfApi", rec.HfApi), \
                patch.object(self.teacher, "_own_hub_client", hub.client, create=True), \
                patch.object(self.teacher, "_assert_student_owned", lambda *a: None), \
                self.assertLogs(level="DEBUG") as logs:
            try:
                out = (route or self.teacher.erase_student_account)("stu1", **kwargs)
            except Exception as exc:          # noqa: BLE001 - the answer the caller gets
                out = exc
            self.teacher.logger.info("end of the erasure")
        self.sb, self.hub, self.rec = sb, hub, rec
        return out, hub, "\n".join(logs.output)

    def _erase_models(self, answers=None, route=None, datasets=(), models=None, **kwargs):
        """A deletion whose organisation models (three) go through the REAL ``HfApi.delete_repo`` over a mock
        transport, so huggingface_hub itself raises what the erasure classifies. Returns the answer and that Hub."""
        from huggingface_hub import HfApi, hf_api
        names = [f"{ORG}/act-{i}" for i in range(3)]
        store = self._store(datasets=list(datasets), trainings=[_t(n) for n in names])
        hub = models or _Hub({("DELETE", f"{ORG}/{r}"): a for r, a in (answers or {}).items()}, kind="model")
        rec = SimpleNamespace(HfApi=HfApi, deleted=[], calls=[])
        with hub.client() as client, patch.object(hf_api, "get_session", lambda: client), \
                patch(f"{__name__}._Recorder", lambda: rec):
            out, _, logs = self._erase(store, route=route, **kwargs)
        self.assertNotIn(PLATFORM, logs + repr(out) + repr(getattr(out, "detail", "")))
        return out, hub

    def _admin(self, student_id, **kwargs):
        """The admin's confirmation of the request (POST /admin/deletion-requests/{id}/confirm)."""
        from app.routes import admin
        with patch.object(admin, "get_supabase", self.teacher.get_supabase):
            return admin.confirm_deletion_request(student_id, admin={"id": "adm"}, **kwargs)

    def _direct(self, student_id, **kwargs):
        """The teacher's own „Schüler löschen" (DELETE /teacher/students/{id}), ownership asserted."""
        return self.teacher.delete_student(student_id, teacher={"id": "t1"}, **kwargs)

    def _confirm(self, student_id, **kwargs):
        """The teacher's confirmation of the request (POST /teacher/deletion-requests/{id}/confirm)."""
        return self.teacher.confirm_deletion_request(student_id, teacher={"id": "t1"}, **kwargs)

    def _own(self, hub):
        return [r for tok, r in hub.deleted if tok == STUDENT_TOKEN] + [
            r for tok, r, _ in self.rec.deleted if tok == STUDENT_TOKEN]

    def _reasons(self, out):
        return {f["repo_id"]: f["reason"] for f in out.get("hf_failures", [])}

    def _repos(self, out):
        return {r["repo_id"]: (r["outcome"], r["reason"]) for r in out.get("hf_repos", [])}

    def test_a_requested_deletion_erases_the_own_recorded_datasets_with_the_students_token(self):
        out, hub, _ = self._erase(self._store())
        self.assertEqual(self._own(hub), ["alice/omx_f_a"])
        self.assertEqual([(tok, r) for tok, r, _ in self.rec.deleted], [(PLATFORM, f"{ORG}/act-stu1")])
        reasons = self._reasons(out)
        self.assertNotIn("alice/omx_f_a", reasons)
        self.assertEqual(reasons["alice/shared"], self.teacher._OWN_WORKGROUP_DE)   # workgroup-shared: kept, listed
        # Another namespace: untouched (even of the recorder's shape), counted but never named (RV2D-14).
        self.assertEqual([f["reason"] for f in out["hf_failures"] if f["repo_id"] is None],
                         [self.teacher._KEEP_NOT_PROVEN_DE] * 2)
        self.assertNotIn("bob", json.dumps(out))
        self.assertEqual(reasons["alice/only_trained"], self.teacher._OWN_ONLY_TRAINED_DE)  # not a registry row

    def test_the_own_datasets_and_the_organisation_models_go_before_the_account(self):
        """What the account delete cascades away names both (the token, the registry, the trainings): only while
        it is there can a retry find what an interrupted erasure left."""
        order = []
        store = self._store()
        hub = _Hub(on_call=lambda method, repo: order.append((method, repo)))
        rec = _Recorder()
        sb = _LikeSupabase(store)
        sb.auth.admin.delete_user = lambda uid: order.append("account")
        real = rec.HfApi

        class _Ordered(real):
            def delete_repo(self, repo_id=None, **k):
                order.append(repo_id)
                return super().delete_repo(repo_id=repo_id, **k)

        with patch.object(self.teacher, "get_supabase", lambda: sb), patch.object(self.teacher, "HfApi", _Ordered), \
                patch.object(self.teacher, "_own_hub_client", hub.client), self.assertLogs(level="INFO"):
            self.teacher.erase_student_account("stu1")
        self.assertEqual(order, [("DELETE", "alice/omx_f_a"), ("GET", "alice/omx_f_a"), f"{ORG}/act-stu1",
                                 "account"])

    def test_a_direct_deletion_without_a_request_never_acts_in_the_students_account(self):
        out, hub, _ = self._erase(self._store(requested=False), route=self._direct)
        self.assertEqual(hub.calls, [])
        self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._KEEP_OWN_NAMESPACE_DE)
        self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._KEEP_OWN_NAMESPACE_DE))

    def test_a_direct_deletion_while_the_request_is_open_acts_there_with_the_same_scope(self):
        """OQ-2: the open request is the student's instruction, whichever button carries it out."""
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/my-music-lyrics")])
        out, hub, _ = self._erase(store, route=self._direct)
        self.assertEqual(self._own(hub), ["alice/omx_f_a"])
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
        out, hub, _ = self._erase(store)
        self.assertEqual(hub.calls, [])
        reasons = self._reasons(out)
        self.assertEqual(reasons["klasse7/omx_f_stu1-turm"], self.teacher._OWN_SHARED_ACCOUNT_DE)
        self.assertEqual(reasons["klasse7/omx_f_stu2-greifen"], self.teacher._OWN_SHARED_ACCOUNT_DE)
        self.assertIs(out["hf_erasure_complete"], False)

    def test_an_account_another_users_profile_still_names_is_shared_too(self):
        store = self._store(users=[{"id": "stu9", "hf_username": "ALICE", "deletion_requested_at": None}])
        out, hub, _ = self._erase(store)
        self.assertEqual(self._own(hub), [])
        self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._OWN_SHARED_ACCOUNT_DE)

    def test_a_dataset_that_is_not_an_edubotics_recording_is_never_deleted(self):
        """VP-1, scenario 2: the sweep registered every PUBLIC dataset of the account."""
        store = self._store(datasets=[_d("alice/omx_f_turm"), _d("alice/my-music-lyrics"), _d("alice/so100_x"),
                                      _d("alice/omx_f_a--b"), _d("alice/omx_f_")])
        out, hub, _ = self._erase(store)
        self.assertEqual(self._own(hub), ["alice/omx_f_turm"])
        reasons = self._reasons(out)
        for repo in ("alice/my-music-lyrics", "alice/so100_x", "alice/omx_f_a--b", "alice/omx_f_"):
            with self.subTest(repo=repo):
                self.assertEqual(reasons[repo], self.teacher._OWN_NOT_RECORDED_DE)

    def test_a_dataset_registered_after_the_request_stays(self):
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_later", created=AFTER),
                                      _d("alice/omx_f_unknown", created=None)])
        out, hub, _ = self._erase(store)
        self.assertEqual(self._own(hub), ["alice/omx_f_a"])
        reasons = self._reasons(out)
        self.assertEqual(reasons["alice/omx_f_later"], self.teacher._OWN_AFTER_REQUEST_DE)
        self.assertEqual(reasons["alice/omx_f_unknown"], self.teacher._OWN_AFTER_REQUEST_DE)

    def test_a_dataset_another_account_names_stays(self):
        store = self._store(
            datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_group"), _d("alice/omx_f_reg"),
                      _d("Alice/OMX_F_REG", owner="stu5")],
            trainings=[_t(dataset="ALICE/omx_f_group", user="stu4"), _t(dataset="alice/omx_f_a", user="stu1")])
        out, hub, _ = self._erase(store)
        self.assertEqual(self._own(hub), ["alice/omx_f_a"])
        reasons = self._reasons(out)
        self.assertEqual(reasons["alice/omx_f_group"], self.teacher._OWN_USED_BY_OTHERS_DE)
        self.assertEqual(reasons["alice/omx_f_reg"], self.teacher._OWN_USED_BY_OTHERS_DE)

    def test_a_cross_reference_read_that_may_be_cut_short_proves_nothing(self):
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b", owner="stu5")])
        with patch.object(self.teacher, "_OWN_XREF_LIMIT", 1):
            out, hub, _ = self._erase(store)
        self.assertEqual(self._own(hub), [])
        self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._KEEP_NOT_PROVEN_DE)

    def test_an_unreadable_table_refuses_retryably_before_anything_is_deleted(self):
        class _Broken(_LikeTable):
            def ilike(self, col, pattern):
                raise RuntimeError("PostgREST down")

        class _BrokenSupabase(_LikeSupabase):
            def table(self, name):
                return _Broken(self._store, name)

        hub = _Hub()
        sb = _BrokenSupabase(self._store())
        with patch.object(self.teacher, "get_supabase", lambda: sb), \
                patch.object(self.teacher, "_own_hub_client", hub.client):
            with self.assertRaises(Exception) as caught, self.assertLogs(level="ERROR"):
                self.teacher.erase_student_account("stu1")
        self.assertEqual(getattr(caught.exception, "status_code", None), 503)
        self.assertEqual((hub.calls, sb.deleted_user), ([], None))

    def test_a_denied_account_is_never_acted_in(self):
        store = self._store(cred=self._cred_row(name="lerobot"), datasets=[_d("lerobot/omx_f_a")])
        out, hub, _ = self._erase(store)
        self.assertEqual(hub.calls, [])

    def test_the_names_compare_case_insensitively(self):
        store = self._store(cred=self._cred_row(name="Alice"), datasets=[_d("aLiCe/omx_f_a")])
        out, hub, _ = self._erase(store)
        self.assertEqual(self._own(hub), ["aLiCe/omx_f_a"])

    def test_a_token_that_does_not_decrypt_erases_nothing_there_and_says_why(self):
        bad = self._cred_row()
        bad["token_fp"] = "0" * 16
        out, hub, _ = self._erase(self._store(cred=bad))
        self.assertEqual(hub.calls, [])
        self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._OWN_TOKEN_UNUSABLE_DE)
        self.assertIs(out["hf_erasure_complete"], False)

    def test_a_refused_delete_is_reported_and_the_account_deletion_stands(self):
        for status in (401, 403):
            with self.subTest(status=status):
                out, hub, _ = self._erase(self._store(), answers={("DELETE", "alice/omx_f_a"): [status]})
                self.assertIs(out["ok"], True)
                self.assertEqual(self.sb.deleted_user, "stu1")
                self.assertIs(out["hf_erasure_complete"], False)
                self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._OWN_DELETE_REFUSED_DE)
                self.assertEqual(len(hub.calls), 1, "never retried")

    def test_another_refusal_is_reported_without_blaming_the_token(self):
        out, hub, _ = self._erase(self._store(), answers={("DELETE", "alice/omx_f_a"): [400]})
        self.assertEqual(self._reasons(out)["alice/omx_f_a"], self.teacher._OWN_DELETE_FAILED_DE)
        self.assertEqual(self.sb.deleted_user, "stu1")

    def test_an_already_gone_dataset_is_settled_once_a_read_finds_nothing_either(self):
        """RVD-4: only the Hub's own repository-not-found counts as gone, then confirmed by one read."""
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[_t(f"{ORG}/act-stu1")]),
                                  answers={("DELETE", "alice/omx_f_a"): [GONE]})
        self.assertIs(out["hf_erasure_complete"], True)
        self.assertEqual([m for m, _r, _t in hub.calls], ["DELETE", "GET"])
        self.assertEqual(self._repos(out)["alice/omx_f_a"], ("deleted", self.teacher._OWN_DELETED_DE))

    def test_a_bare_404_proves_nothing(self):
        """A 404 without the Hub's RepoNotFound code (a proxy, a moved endpoint) is no proof of erasure."""
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                  answers={("DELETE", "alice/omx_f_a"): [404]})
        self.assertIs(out["hf_erasure_complete"], False)
        self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._OWN_DELETE_FAILED_DE))

    def test_a_dataset_the_read_still_finds_under_another_name_stays(self):
        """A renamed repo: the delete of the old name answers „not found", the read follows the Hub's redirect."""
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                  answers={("DELETE", "alice/omx_f_a"): [GONE], ("GET", "alice/omx_f_a"): [200]})
        self.assertIs(out["hf_erasure_complete"], False)
        self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._OWN_RENAMED_DE))

    def test_a_student_whose_only_repos_are_own_datasets_is_told_it_is_complete(self):
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]))
        self.assertIs(out["hf_erasure_complete"], True)
        self.assertEqual(self._own(hub), ["alice/omx_f_a"])

    def test_a_transient_answer_is_asked_again(self):
        for first in (502, 500, httpx.ConnectError("down"), httpx.ReadTimeout("slow"), OSError("reset"),
                      RuntimeError("anything else")):
            with self.subTest(first=first):
                out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                          answers={("DELETE", "alice/omx_f_a"): [first, 200]})
                self.assertIs(out["hf_erasure_complete"], True)
                self.assertEqual([m for m, _r, _t in hub.calls], ["DELETE", "DELETE", "GET"])

    def test_a_hub_that_never_answers_leaves_the_account_and_the_token_for_the_retry(self):
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b")], trainings=[])
        out, hub, logs = self._erase(store, answers={("DELETE", "alice/omx_f_b"): [503]})
        self.assertEqual(getattr(out, "status_code", None), 503)
        self.assertEqual(getattr(out, "code", None), "hub_unreachable")
        self.assertIn("NICHT gelöscht", out.detail)
        self.assertIn("1 von 2", out.detail)
        self.assertIn("Ohne Hugging Face fortfahren", out.detail)
        self.assertIsNone(self.sb.deleted_user, "the account stays")
        self.assertEqual(len([c for c in hub.calls if c[1] == "alice/omx_f_b"]), 3, "one try and two retries")
        self.assertTrue(store["user_hf_credentials"], "the token stays for the retry")
        self.assertTrue(all(c.is_closed for c in hub.clients), "nothing the erasure opened outlives the answer")
        # The retry: the first dataset is gone by now, the Hub answers again.
        out, hub, _ = self._erase(store, answers={("DELETE", "alice/omx_f_a"): [GONE]})
        self.assertIs(out["hf_erasure_complete"], True)

    def test_the_retries_wait_their_delays(self):
        with patch.object(self.teacher, "_OWN_DELETE_RETRY_S", (2.0, 4.0)):
            out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                      answers={("DELETE", "alice/omx_f_a"): [500]})
        self.assertEqual(getattr(out, "status_code", None), 503)
        self.assertEqual(self.sleeps, [2.0, 4.0])

    def test_no_hub_call_with_the_students_token_after_the_account_deletion_fails(self):
        out, hub, _ = self._erase(self._store(), fail_account=RuntimeError("auth down"))
        self.assertEqual(getattr(out, "status_code", None), 500)
        self.assertEqual([token for token, _, _ in self.rec.calls if token == STUDENT_TOKEN], [])
        self.assertIn("Bereits gelöscht: 1 Datensatz", out.detail, "the refusal names what was already deleted (RVD-1)")
        self.assertIn("und 1 Modell", out.detail, "the organisation's models went before the account too")

    def test_a_complete_erasure_says_so(self):
        store = self._store(datasets=[_d("alice/omx_f_a")], trainings=[_t(f"{ORG}/act-stu1")])
        out, hub, _ = self._erase(store)
        self.assertIs(out["hf_erasure_complete"], True)
        self.assertEqual(out["hf_failures"], [])
        self.assertEqual(out["hf_repos"], [{"repo_id": "alice/omx_f_a", "outcome": "deleted",
                                            "reason": self.teacher._OWN_DELETED_DE}])
        self.assertIn("1 gelöscht", out["detail"])
        self.assertIn((STUDENT_TOKEN, "alice/omx_f_a"), hub.deleted)

    # -- re-verification RV-P21 (2026-12-20) ---------------------------------------------------------------------

    def test_a_row_only_the_sweep_or_synchronisieren_found_is_never_deleted(self):
        """OQ-RV1 / RVD-2: only the student's own upload registration sets ``robot_type``. The P03 scenario: the
        sweep registered a classmate's recording of the shared class account under stu1; the classmate's account is
        gone (so the account no longer reads as shared); stu1 asks for erasure: the classmate's recording stays."""
        store = self._store(cred=self._cred_row(name="klasse7"),
                            datasets=[_d("klasse7/omx_f_stu1-turm"),
                                      _d("klasse7/omx_f_stu2-greifen", robot_type=None)],
                            trainings=[])
        out, hub, _ = self._erase(store)
        self.assertEqual(self._own(hub), ["klasse7/omx_f_stu1-turm"])
        self.assertEqual(self._repos(out)["klasse7/omx_f_stu2-greifen"],
                         ("kept", self.teacher._OWN_NOT_UPLOADED_DE))

    def test_the_answer_lists_every_own_dataset_with_its_reason_and_names_no_other_account(self):
        """OQ-RV3 / RVD-1: ``hf_repos`` is the teacher web's list: each dataset of the student's own account the
        erasure looked at, ``gelöscht`` or ``behalten`` and why; never a repo of another account or the
        organisation, which the summary counts."""
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_late", created=AFTER), _d("bob/x"),
                                      _d("Eve/omx_f_y"), _d(f"{ORG}/org-ds")])
        out, hub, _ = self._erase(store)
        repos = self._repos(out)
        self.assertEqual(repos["alice/omx_f_a"], ("deleted", self.teacher._OWN_DELETED_DE))
        self.assertEqual(repos["alice/omx_f_late"], ("kept", self.teacher._OWN_AFTER_REQUEST_DE))
        self.assertEqual(repos["alice/only_trained"], ("kept", self.teacher._OWN_ONLY_TRAINED_DE))
        self.assertTrue(all(r.lower().startswith("alice/") for r in repos), sorted(repos))
        self.assertIn("1 gelöscht, 2 NICHT gelöscht", out["detail"])
        self.assertIn("weitere Einträge", out["detail"])
        for name in ("bob", "Eve", ORG):
            self.assertNotIn(name, out["detail"])

    def test_another_accounts_workgroup_dataset_is_counted_but_never_named(self):
        """FVM-3 (RV2D-14): a workgroup dataset in another account keeps its reason but not its id."""
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a"), _d("bob/omx_f_grp", workgroup="wg1")],
                                              trainings=[]))
        self.assertEqual([(f["repo_id"], f["reason"]) for f in out["hf_failures"]],
                         [(None, self.teacher._KEEP_WORKGROUP_DE)])
        self.assertNotIn("bob", json.dumps(out))

    def test_a_shared_account_is_said_first_and_never_sent_to_be_deleted_by_hand(self):
        store = self._store(others=[{"user_id": "stu2", "hf_username": "alice"}])
        out, hub, _ = self._erase(store)
        self.assertTrue(out["detail"].startswith(self.teacher._OWN_SHARED_SUMMARY_DE), out["detail"])
        self.assertNotIn("manuell", out["detail"])
        self.assertNotIn("von Hand löschen lassen", self.teacher._OWN_SHARED_ACCOUNT_DE)
        self.assertEqual(hub.calls, [])

    def test_a_repo_only_a_training_names_in_a_shared_account_gets_the_shared_reason(self):
        store = self._store(others=[{"user_id": "stu2", "hf_username": "alice"}], datasets=[],
                            trainings=[_t(dataset="alice/only_trained")])
        out, hub, _ = self._erase(store)
        self.assertEqual(self._repos(out)["alice/only_trained"], ("kept", self.teacher._OWN_SHARED_ACCOUNT_DE))
        self.assertTrue(out["detail"].startswith(self.teacher._OWN_SHARED_SUMMARY_DE), out["detail"])

    def test_without_a_request_the_own_account_is_said_to_be_left_alone_for_that_reason(self):
        out, hub, _ = self._erase(self._store(requested=False), route=self._direct)
        self.assertEqual(self._repos(out)["alice/only_trained"], ("kept", self.teacher._KEEP_OWN_NAMESPACE_DE))
        self.assertIn("Ohne ihren bzw. seinen Löschantrag", self.teacher._KEEP_OWN_NAMESPACE_DE)

    def test_the_erasure_uses_its_own_bounded_client_and_closes_it(self):
        """RVD-3: every call ends by the client's own timeouts; the shared Hub client is never touched; nothing
        the erasure opened outlives the answer."""
        client = self.teacher._own_hub_client()
        self.addCleanup(client.close)
        self.assertEqual((client.timeout.connect, client.timeout.read), (self.teacher._OWN_HUB_CONNECT_S,
                                                                          self.teacher._OWN_HUB_READ_S))
        self.assertIsNotNone(client.timeout.write)
        self.assertIsNotNone(client.timeout.pool)
        self.assertFalse(client.follow_redirects)
        import huggingface_hub.utils._http as hub_http
        with patch.object(hub_http, "get_session", lambda *a, **k: self.fail("the shared client was used")):
            out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]))
        self.assertIs(out["hf_erasure_complete"], True)
        self.assertEqual(len(hub.clients), 1)
        self.assertTrue(hub.clients[0].is_closed)

    def test_the_deadline_ends_the_erasure_retryably(self):
        """RVD-5: past the deadline no further dataset is started; the answer is the retryable 503 (the first
        dataset's delete and its read take the clock past it)."""
        clock = [1000.0]
        with patch.object(self.teacher.time, "monotonic", lambda: clock[0]), \
                patch.object(self.teacher, "_OWN_ERASURE_DEADLINE_S", 60.0):
            hub = _Hub(on_call=lambda method, repo: clock.__setitem__(0, clock[0] + 35.0))
            store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b"), _d("alice/omx_f_c")],
                                trainings=[])
            out, hub, _ = self._erase(store, hub=hub)
        self.assertEqual(getattr(out, "status_code", None), 503)
        self.assertEqual([(m, r) for m, r, _t in hub.calls], [("DELETE", "alice/omx_f_a"), ("GET", "alice/omx_f_a")],
                         "no further dataset is started after the deadline")
        self.assertIsNone(self.sb.deleted_user)

    def test_each_hub_call_logs_its_duration_and_no_name(self):
        out, hub, logs = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                     answers={("DELETE", "alice/omx_f_a"): [GONE]})
        lines = [ln for ln in logs.splitlines() if "own-dataset erasure:" in ln]
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertRegex(line, r"(whoami|(delete|check) 1/1) answered \w+ in \d+ ms$")
            self.assertNotIn("alice", line)
            self.assertNotIn("omx_f", line)

    def test_a_withdrawal_during_the_erasure_stops_the_confirmation(self):
        """RVD-6: the request is read again before each delete and before the account delete."""
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b")], trainings=[])

        def withdraw(method, repo):
            store["users"][0]["deletion_requested_at"] = None
        out, hub, _ = self._erase(store, route=self._confirm, hub=_Hub(on_call=withdraw))
        self.assertEqual(getattr(out, "status_code", None), 409)
        self.assertIn("Bereits gelöscht: 1", out.detail)
        self.assertEqual(self._own(hub), ["alice/omx_f_a"], "nothing after the withdrawal")
        self.assertIsNone(self.sb.deleted_user, "the account stays")

    def test_a_withdrawal_just_before_the_account_delete_stops_the_confirmation(self):
        store = self._store(datasets=[_d("alice/omx_f_a")], trainings=[])

        def withdraw(method, repo):
            store["users"][0]["deletion_requested_at"] = None
        out, hub, _ = self._erase(store, route=self._confirm, hub=_Hub(on_call=withdraw))
        self.assertEqual(getattr(out, "status_code", None), 409)
        self.assertIsNone(self.sb.deleted_user)

    def _confirm_while_models_go(self, on_model):
        """The confirmation of a student with three organisation models; ``on_model(store)`` runs as the first of
        them is deleted."""
        store = self._store(datasets=[_d("alice/omx_f_a")], trainings=[_t(f"{ORG}/act-{i}") for i in range(3)])
        real = _Recorder.__init__

        def init(rec):
            real(rec)

            class _Api(rec.HfApi):
                def delete_repo(self, repo_id=None, **k):
                    super().delete_repo(repo_id=repo_id, **k)
                    on_model(store)
            rec.HfApi = _Api
        with patch.object(_Recorder, "__init__", init):
            return self._erase(store, route=self._confirm)[0]

    def test_a_withdrawal_while_the_organisation_models_go_stops_the_confirmation(self):
        def withdraw(store):
            store["users"][0]["deletion_requested_at"] = None
        out = self._confirm_while_models_go(withdraw)
        self.assertEqual(getattr(out, "status_code", None), 409)
        self.assertIsNone(self.sb.deleted_user, "the account stays")
        self.assertEqual([r for _, r, _ in self.rec.deleted], [f"{ORG}/act-0"], "nothing after the withdrawal")
        self.assertIn("Bereits gelöscht: 1 Datensatz", out.detail)
        self.assertIn("1 Modell", out.detail)

    def test_a_request_that_cannot_be_read_while_the_models_go_is_a_retryable_503(self):
        def outage(store):
            store["users"] = None       # the next read of the request raises
        out = self._confirm_while_models_go(outage)
        self.assertEqual(getattr(out, "status_code", None), 503)
        self.assertIsNone(self.sb.deleted_user, "the account stays")
        self.assertEqual(len(self.rec.deleted), 1)
        self.assertIn("Konto wurde NICHT gelöscht", out.detail)
        self.assertIn("1 Modell", out.detail)

    # -- the organisation's models and a Hub that does not answer (VP-3's policy, 2026-12-22) ----------------------

    def test_a_hub_that_fails_on_an_organisation_model_leaves_the_account_for_the_retry(self):
        """The account delete cascades away the only rows that name the models: while Hugging Face is only down for
        the moment the account stays, whichever route the deletion came through."""
        for answer in (503, 500, 502, httpx.ConnectError("down"), httpx.ReadTimeout("slow"), 429):
            for route in (self._direct, self._confirm, self._admin):
                with self.subTest(answer=answer, route=route.__name__):
                    out, hub = self._erase_models({"act-1": [answer]}, route=route, datasets=[_d("alice/omx_f_a")])
                    self.assertEqual(getattr(out, "status_code", None), 503, out)
                    self.assertEqual(getattr(out, "code", None), "hub_unreachable")
                    self.assertIsNone(self.sb.deleted_user, "the account stays")
                    self.assertEqual([r for _, r in hub.deleted], [f"{ORG}/act-0"])
                    self.assertEqual([r for _, r, _ in hub.calls], [f"{ORG}/act-0"] + [f"{ORG}/act-1"] * 3,
                                     "asked again like an own dataset, and nothing after it")
                    self.assertIn("Modelle der EduBotics-Organisation", out.detail)
                    self.assertIn("1 von 3", out.detail)
                    self.assertIn("Konto wurde NICHT gelöscht", out.detail)
                    self.assertIn("Ohne Hugging Face fortfahren", out.detail)
                    self.assertIn("Bereits gelöscht: 1 Datensatz", out.detail)
        # The retry: what is gone reads as gone, the rest is deleted, then the account.
        out, hub = self._erase_models({"act-0": [GONE]})
        self.assertEqual((out["ok"], out["hf_erasure_complete"], self.sb.deleted_user), (True, True, "stu1"))

    def test_a_short_failure_on_an_organisation_model_is_asked_again(self):
        out, hub = self._erase_models({"act-1": [502, httpx.ConnectError("reset"), 200]})
        self.assertIs(out["hf_erasure_complete"], True)
        self.assertEqual(len(hub.deleted), 3)

    def test_a_permanent_refusal_on_an_organisation_model_never_blocks_the_account(self):
        for answer in (403, 401, 400, 404, 409):
            with self.subTest(answer=answer):
                out, hub = self._erase_models({"act-1": [answer]}, route=self._confirm)
                self.assertEqual(self.sb.deleted_user, "stu1", out)
                self.assertEqual([r for _, r, _ in hub.calls], [f"{ORG}/act-{i}" for i in range(3)], "asked once each")
                self.assertEqual([f["repo_id"] for f in out["hf_failures"]], [f"{ORG}/act-1"])
                self.assertIs(out["hf_erasure_complete"], False)

    def test_without_hugging_face_the_account_goes_and_the_models_that_stay_are_counted(self):
        for route in (self._direct, self._confirm, self._admin):
            with self.subTest(route=route.__name__):
                out, hub = self._erase_models({"act-1": [503]}, route=route, proceed_without_hub=True)
                self.assertEqual(self.sb.deleted_user, "stu1", out)
                self.assertEqual([r for _, r in hub.deleted], [f"{ORG}/act-0", f"{ORG}/act-2"], "the Hub is still tried")
                self.assertEqual([f["repo_id"] for f in out["hf_failures"]], [f"{ORG}/act-1"])
                self.assertIn("Modelle der EduBotics-Organisation: 2 gelöscht, 1 NICHT gelöscht.", out["detail"])
                self.assertNotIn("weitere Einträge", out["detail"], "a model that stays is no shared or foreign one")

    def test_a_rate_limit_on_a_model_waits_or_names_the_time(self):
        out, _ = self._erase_models({"act-1": [(429, {"RateLimit": '"api";r=0;t=7'}), 200]})
        self.assertIs(out["hf_erasure_complete"], True)
        self.assertEqual(self.sleeps, [8.0])
        out, _ = self._erase_models({"act-1": [(429, {"RateLimit": '"api";r=0;t=240'})]})
        self.assertEqual(getattr(out, "code", None), "hub_unreachable")
        self.assertIn("frühestens in 5 Minuten", out.detail)
        self.assertIsNone(self.sb.deleted_user)

    def test_a_withdrawal_during_a_direct_deletion_stops_the_own_deletes_only(self):
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b")], trainings=[])

        def withdraw(method, repo):
            store["users"][0]["deletion_requested_at"] = None
        out, hub, _ = self._erase(store, route=self._direct, hub=_Hub(on_call=withdraw))
        self.assertEqual(self.sb.deleted_user, "stu1", "the teacher's own deletion goes on")
        self.assertEqual(self._own(hub), ["alice/omx_f_a"])
        self.assertEqual(self._repos(out)["alice/omx_f_b"], ("kept", self.teacher._OWN_WITHDRAWN_DE))

    def test_proceed_without_hugging_face_goes_on_only_after_this_call_failed_there(self):
        """OQ-RV2, RV2D-5, RV2D-6: the teacher's or the admin's explicit „Ohne Hugging Face fortfahren“ tries the
        Hub as every deletion does, and only when the Hub fails in THIS call is the account deleted without it:
        what this call deleted is reported deleted, the dataset whose delete was already sent as not confirmed
        (it may be gone), the rest as left there."""
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b"), _d("alice/omx_f_c")], trainings=[])
        for route in (self._confirm, self._direct):
            with self.subTest(route=route.__name__):
                out, hub, _ = self._erase(dict(store, users=[dict(store["users"][0])]), route=route,
                                          answers={("DELETE", "alice/omx_f_b"): [503]}, proceed_without_hub=True)
                self.assertEqual(self._own(hub), ["alice/omx_f_a"], "the Hub is tried first")
                self.assertEqual(self.sb.deleted_user, "stu1")
                self.assertIs(out["hf_erasure_complete"], False)
                self.assertEqual(self._repos(out), {
                    "alice/omx_f_a": ("deleted", self.teacher._OWN_DELETED_DE),
                    "alice/omx_f_b": ("left", self.teacher._OWN_UNCHECKED_DE),
                    "alice/omx_f_c": ("left", self.teacher._OWN_LEFT_WITHOUT_HUB_DE)})

    def test_proceed_without_hugging_face_never_skips_a_hub_that_answers(self):
        """RV2D-6: a hand-made first request with the flag deletes as every deletion does."""
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b")], trainings=[])
        out, hub, _ = self._erase(store, route=self._direct, proceed_without_hub=True)
        self.assertEqual(self._own(hub), ["alice/omx_f_a", "alice/omx_f_b"])
        self.assertIs(out["hf_erasure_complete"], True)

    def test_proceed_without_hugging_face_never_goes_on_after_a_database_failure(self):
        """The flag is about the Hub: a request that cannot be read again stops the deletion all the same."""
        store = self._store(datasets=[_d("alice/omx_f_a")], trainings=[])
        with patch.object(self.teacher, "open_deletion_request", side_effect=RuntimeError("PostgREST down")):
            out, hub, _ = self._erase(store, route=self._direct, proceed_without_hub=True)
        self.assertEqual(getattr(out, "status_code", None), 503)
        self.assertIsNone(self.sb.deleted_user)

    def test_a_rate_limit_waits_for_the_hubs_reset_inside_the_deadline(self):
        limited = (429, {"RateLimit": '"api";r=0;t=7', "RateLimit-Policy": '"fixed window";"api";q=500;w=300'})
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                  answers={("DELETE", "alice/omx_f_a"): [limited, 200]})
        self.assertIs(out["hf_erasure_complete"], True)
        self.assertEqual(self.sleeps, [8.0], "the reset time plus a second, not the short retry delays")

    def test_a_rate_limit_beyond_the_deadline_answers_with_the_time(self):
        limited = (429, {"RateLimit": '"api";r=0;t=240'})
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                  answers={("DELETE", "alice/omx_f_a"): [limited]})
        self.assertEqual(getattr(out, "status_code", None), 503)
        self.assertEqual(getattr(out, "code", None), "hub_unreachable")
        self.assertIn("frühestens in 5 Minuten", out.detail)
        self.assertEqual(self.sleeps, [])
        self.assertIsNone(self.sb.deleted_user)

    def test_a_second_confirmation_while_one_runs_is_told_so(self):
        """RVD-11: one erasure of a student at a time; the second gets an honest 409, never a false 500."""
        entered, release = threading.Event(), threading.Event()

        def hold(method, repo):
            entered.set()
            release.wait(10)
        store = self._store(datasets=[_d("alice/omx_f_a")], trainings=[])
        results = {}
        first = threading.Thread(target=lambda: results.setdefault("first", self._erase(
            store, route=self._confirm, hub=_Hub(on_call=hold))[0]))
        first.start()
        self.assertTrue(entered.wait(10))
        with self.assertRaises(Exception) as second:
            self.teacher.erase_student_account("stu1", requires_request=True)
        release.set()
        first.join(10)
        self.assertEqual(getattr(second.exception, "status_code", None), 409)
        self.assertEqual(second.exception.detail, self.teacher.ERASURE_RUNNING_DE)
        self.assertIs(results["first"]["ok"], True)
        self.assertEqual(self.teacher._ERASING, set())

    def test_the_summary_counts_the_organisations_models_that_were_deleted(self):
        store = self._store(datasets=[_d("alice/omx_f_a")],
                            trainings=[_t(f"{ORG}/act-stu1"), _t(f"{ORG}/act-stu1-b"), _t(f"{ORG}/shared", user="stu1"),
                                       _t(f"{ORG}/shared", user="stu7")])
        out, hub, _ = self._erase(store)
        self.assertIn("Modelle der EduBotics-Organisation: 2 gelöscht.", out["detail"])
        self.assertIn("1 weitere Einträge", out["detail"])

    def test_a_row_registered_at_the_request_instant_is_not_before_it(self):
        """RVD-9 (V1): „registered before the request“ is strict."""
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a", created=REQUESTED)], trainings=[]))
        self.assertEqual(self._own(hub), [])
        self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._OWN_AFTER_REQUEST_DE))

    def test_a_read_that_fills_exactly_the_limit_proves_nothing(self):
        """RVD-9 (V2): exactly ``_OWN_XREF_LIMIT`` rows may be PostgREST's cap."""
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b", owner="stu5")], trainings=[])
        with patch.object(self.teacher, "_OWN_XREF_LIMIT", 2):    # the namespace's datasets read finds 2 rows
            out, hub, _ = self._erase(store)
        self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._KEEP_NOT_PROVEN_DE))
        with patch.object(self.teacher, "_OWN_XREF_LIMIT", 3):
            out, hub, _ = self._erase(store)
        self.assertEqual(self._own(hub), ["alice/omx_f_a"])

    def test_another_accounts_row_is_found_in_any_case(self):
        """RVD-9 (V5): the student's own row in mixed case, another account's in lower case, and the reverse."""
        for mine, theirs in (("Alice/omx_f_X", "alice/omx_f_x"), ("alice/omx_f_x", "ALICE/OMX_F_X")):
            with self.subTest(mine=mine, theirs=theirs):
                store = self._store(datasets=[_d(mine), _d(theirs, owner="stu5")], trainings=[])
                out, hub, _ = self._erase(store)
                self.assertEqual(self._own(hub), [])
                self.assertEqual(self._repos(out)[mine], ("kept", self.teacher._OWN_USED_BY_OTHERS_DE))

    # -- re-verification RV2-P21 (2026-12-20, fix round 3) ------------------------------------------------------

    def test_a_workgroup_recording_in_the_own_account_is_listed_as_kept_and_the_answer_is_not_complete(self):
        """RV2D-1: the group still uses it, so it stays, but the teacher is told so; the answer never says
        complete while it stays."""
        datasets = [_d("alice/omx_f_a"), _d("alice/omx_f_group", workgroup="wg1")]
        for requested, route in ((True, None), (False, self._direct)):
            with self.subTest(requested=requested):
                out, hub, _ = self._erase(self._store(requested=requested, datasets=datasets, trainings=[]),
                                          route=route)
                self.assertEqual(self._repos(out)["alice/omx_f_group"], ("kept", self.teacher._OWN_WORKGROUP_DE))
                self.assertIs(out["hf_erasure_complete"], False)
                self.assertNotIn(("DELETE", "alice/omx_f_group"), [(m, r) for m, r, _t in hub.calls])
        out, hub, _ = self._erase(self._store(datasets=datasets, trainings=[],
                                              others=[{"user_id": "stu2", "hf_username": "alice"}]))
        self.assertEqual(self._repos(out)["alice/omx_f_group"], ("kept", self.teacher._OWN_SHARED_ACCOUNT_DE))

    def test_a_delete_the_hub_answers_with_a_redirect_is_never_deleted(self):
        """RV2D-3: ``hf_raise_for_status`` passes every 3xx; only the observed end state counts."""
        for status in (302, 307, 308):
            with self.subTest(status=status):
                out, hub, _ = self._erase(
                    self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                    answers={("DELETE", "alice/omx_f_a"): [(status, {"Location": "https://huggingface.co/x"})],
                             ("GET", "alice/omx_f_a"): [200]})
                self.assertIs(out["hf_erasure_complete"], False)
                self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._OWN_DELETE_FAILED_DE))

    def test_every_delete_is_followed_by_a_read_and_a_dataset_still_there_stays(self):
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                  answers={("GET", "alice/omx_f_a"): [200]})
        self.assertEqual([m for m, _r, _t in hub.calls], ["DELETE", "GET"])
        self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._OWN_DELETE_FAILED_DE))

    def test_a_not_found_the_token_cannot_see_past_is_not_confirmed(self):
        """RV2D-4: one whoami per erasure: a token whose role does not cover every repository of its account (a
        fine-grained token scoped to some repositories, or without write on its user) may simply not see a private
        dataset, so its „not found" is never „gelöscht"."""
        for whoami in (_fine_grained(permissions=("repo.content.read",)),
                       _fine_grained(entity_type="repo", name="alice/omx_f_a"),
                       (200, {}, {"name": "alice", "auth": {"accessToken": {"role": "read"}}}),
                       (200, {}, {"name": "alice"}), 401, 404):
            with self.subTest(whoami=whoami):
                out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b")],
                                                      trainings=[]),
                                          answers={("WHOAMI", None): [whoami],
                                                   ("DELETE", "alice/omx_f_a"): [GONE]})
                self.assertEqual(len(hub.whoami), 1, "one whoami per erasure")
                self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._OWN_UNCONFIRMED_DE))
                self.assertIs(out["hf_erasure_complete"], False)
        for whoami in (WRITE_TOKEN, _fine_grained()):
            with self.subTest(whoami=whoami):
                out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                          answers={("WHOAMI", None): [whoami]})
                self.assertEqual(self._repos(out)["alice/omx_f_a"], ("deleted", self.teacher._OWN_DELETED_DE))
                self.assertEqual(hub.whoami, [STUDENT_TOKEN])

    def test_a_fine_grained_token_of_an_unknown_shape_proves_nothing(self):
        """FVM-2: ``fine_grained_repo_write`` answers None for a fine-grained block it does not recognise (it fails
        open for the token save); the erasure reads None as „cannot tell“, so a „not found“ is never „gelöscht“
        when Hugging Face reshapes that block."""
        for info in ({"name": "alice", "auth": {"accessToken": {"role": "fineGrained"}}},
                     {"name": "alice", "auth": {"accessToken": {"role": "fineGrained", "fineGrained": {
                         "scoped": [{"entity": {"type": "user"}, "permissions": ["repo.write"]}]}}}}):
            with self.subTest(info=info):
                out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                          answers={("WHOAMI", None): [(200, {}, info)]})
                self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._OWN_UNCONFIRMED_DE))
                self.assertIs(out["hf_erasure_complete"], False)

    def test_a_whoami_the_hub_does_not_answer_stops_retryably(self):
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                  answers={("WHOAMI", None): [503]})
        self.assertEqual(getattr(out, "code", None), "hub_unreachable")
        self.assertEqual(hub.calls, [], "no dataset is touched before the token is understood")
        self.assertIsNone(self.sb.deleted_user)

    def test_a_confirming_read_that_is_refused_or_unreachable_is_never_deleted(self):
        """RV2D-11 (G3, G4)."""
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                  answers={("DELETE", "alice/omx_f_a"): [GONE], ("GET", "alice/omx_f_a"): [403]})
        self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._OWN_DELETE_REFUSED_DE))
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                  answers={("DELETE", "alice/omx_f_a"): [GONE], ("GET", "alice/omx_f_a"): [503]})
        self.assertEqual(getattr(out, "code", None), "hub_unreachable")
        self.assertIsNone(self.sb.deleted_user)

    def test_a_bare_404_on_the_confirming_read_is_no_proof(self):
        """FVM-1: after a 2xx DELETE, a confirming GET answered 404, 410 or 400 WITHOUT the Hub's RepoNotFound code
        (a proxy, a moved endpoint: RVD-4's rule, on the read that decides) is no proof that the dataset is gone."""
        for answer in (404, 410, 400):
            with self.subTest(answer=answer):
                out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                          answers={("GET", "alice/omx_f_a"): [answer]})
                self.assertEqual([m for m, _r, _t in hub.calls], ["DELETE", "GET"])
                self.assertEqual(self._repos(out)["alice/omx_f_a"], ("kept", self.teacher._OWN_DELETE_FAILED_DE))
                self.assertIs(out["hf_erasure_complete"], False)

    def test_left_datasets_keep_the_answer_from_being_complete(self):
        """RV2D-11 (B10): with every other repo erased, a dataset left in the account still says incomplete."""
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[_t(f"{ORG}/act-stu1")]),
                                  answers={("DELETE", "alice/omx_f_a"): [503]}, proceed_without_hub=True)
        self.assertEqual([(t, r) for t, r, _ in self.rec.deleted], [(PLATFORM, f"{ORG}/act-stu1")])
        self.assertIs(out["hf_erasure_complete"], False)
        self.assertEqual([f["repo_id"] for f in out["hf_failures"]], ["alice/omx_f_a"])

    def test_the_admins_confirmation_carries_the_flag(self):
        """RV2D-11 (P2): the admin's „Ohne Hugging Face fortfahren“ reaches the erasure."""
        from app.routes import admin
        seen = {}
        store = self._store()
        store["users"][0]["role"] = "student"
        sb = _LikeSupabase(store)
        with patch.object(admin, "get_supabase", lambda: sb), \
                patch.object(admin, "erase_student_account", lambda uid, **kw: seen.update(kw) or {"ok": True}):
            admin.confirm_deletion_request("stu1", proceed_without_hub=True, admin={"id": "a1"})
        self.assertEqual(seen, {"requires_request": True, "proceed_without_hub": True})

    def test_no_logger_names_a_dataset_or_an_account(self):
        """RV2D-7: httpx's own INFO line named the account and the dataset; main.py quiets it (and httpcore), and
        the erasure's own lines name neither."""
        import ast
        main = ast.parse((Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8"))
        quiet = [n for n in main.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == "QUIET_LOGGERS" for t in n.targets)]
        self.assertEqual(len(quiet), 1)
        names = ast.literal_eval(quiet[0].value)
        self.assertIn("httpx", names)
        self.assertIn("httpcore", names)
        calls = [n for n in ast.walk(main) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "setLevel"]
        self.assertTrue(calls, "main.py sets the level of QUIET_LOGGERS")
        import logging
        saved = {n: logging.getLogger(n).level for n in names}
        for n in names:
            logging.getLogger(n).setLevel(logging.WARNING)
        self.addCleanup(lambda: [logging.getLogger(n).setLevel(v) for n, v in saved.items()])
        out, hub, logs = self._erase(self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b")], trainings=[]),
                                     answers={("DELETE", "alice/omx_f_b"): [GONE]})
        self.assertTrue(hub.calls)
        for name in ("omx_f_a", "omx_f_b", "alice/"):
            self.assertNotIn(name, logs)

    def test_a_shared_account_with_nothing_registered_still_says_shared_first(self):
        """RV2D-9: no „nachsehen" in a class account; the shared sentence leads every 200."""
        out, hub, _ = self._erase(self._store(datasets=[], trainings=[],
                                              others=[{"user_id": "stu2", "hf_username": "alice"}]))
        self.assertTrue(out["detail"].startswith(self.teacher._OWN_SHARED_SUMMARY_DE), out["detail"])
        self.assertNotIn("nachsehen", out["detail"])

    def test_a_request_that_cannot_be_read_again_stops_in_german(self):
        """RV2D-10: a failed re-read is a German 503 naming what was already deleted, never a bare 500."""
        store = self._store(datasets=[_d("alice/omx_f_a"), _d("alice/omx_f_b")], trainings=[])
        reads = []

        def flaky(uid):
            reads.append(uid)
            if len(reads) > 2:          # the route's own read, then the one before the first dataset
                raise RuntimeError("PostgREST down")
            return REQUESTED
        with patch.object(self.teacher, "open_deletion_request", flaky):
            out, hub, _ = self._erase(store, route=self._confirm)
        self.assertEqual(getattr(out, "status_code", None), 503)
        self.assertIn("NICHT gelöscht", out.detail)
        self.assertIn("1 von 2", out.detail)
        self.assertIsNone(self.sb.deleted_user)

    def test_a_falsy_token_never_reaches_the_hub(self):
        """RV2D-12: ``build_hf_headers`` would send the machine's token (the platform's) for a falsy one."""
        hub = _Hub()
        with hub.client() as client:
            self.assertEqual(self.teacher._own_hub_call(client, "DELETE", "alice/omx_f_a", "", 1e12, "x")[0],
                             "refused")
        self.assertEqual(hub.calls, [])

    def test_a_training_naming_the_dataset_in_another_case_lists_it_once(self):
        """RV2D-13."""
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")],
                                              trainings=[_t(dataset="ALICE/OMX_F_A", user="stu1")]))
        self.assertEqual([r["repo_id"].lower() for r in out["hf_repos"]], ["alice/omx_f_a"])
        self.assertIs(out["hf_erasure_complete"], True)

    def test_a_rate_limit_without_a_wait_is_not_asked_without_end(self):
        """RV2D-15: a 429 whose reset is 0 is asked again at most as often as any transient answer."""
        limited = (429, {"RateLimit": '"api";r=0;t=0'})
        out, hub, _ = self._erase(self._store(datasets=[_d("alice/omx_f_a")], trainings=[]),
                                  answers={("DELETE", "alice/omx_f_a"): [limited]})
        self.assertEqual(getattr(out, "code", None), "hub_unreachable")
        self.assertEqual(len(hub.calls), 1 + len(self.teacher._OWN_DELETE_RETRY_S))

    def test_the_plaintext_token_is_in_no_log_answer_or_reason(self):
        for answers in ({}, {("DELETE", "alice/omx_f_a"): [403]}, {("DELETE", "alice/omx_f_a"): [503]}):
            with self.subTest(answers=answers):
                out, _, logs = self._erase(self._store(), answers=answers)
                answer = repr(out) + repr(getattr(out, "detail", ""))
                self.assertNotIn(STUDENT_TOKEN, logs)
                self.assertNotIn(STUDENT_TOKEN, answer)
                self.assertNotIn(STUDENT_TOKEN[:12], logs + answer)


class TheDeadlineIsAHardTotal(unittest.TestCase):
    """RV2D-8: httpx's read timeout counts per chunk, so a peer that sends a byte now and then held a call past the
    deadline (9.7 s against a 2 s deadline, measured by the verifier). The erasure's Hub call ends by the deadline
    whatever the peer does, and the deadline itself stays well inside the edge's 5-minute cut."""

    def setUp(self):
        _ensure_stubs()
        _use_the_real_hub(self)
        from app.routes import teacher
        self.teacher = teacher

    def test_a_trickling_peer_cannot_hold_a_call_past_the_deadline(self):
        import socket
        import time
        stop = threading.Event()
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        self.addCleanup(server.close)

        def trickle():
            conn, _ = server.accept()
            with conn:
                conn.settimeout(5)
                seen = b""
                while b"\r\n\r\n" not in seen:
                    seen += conn.recv(4096)
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 1000\r\n\r\n")
                for _ in range(1000):
                    if stop.wait(0.2):
                        return
                    try:
                        conn.sendall(b" ")
                    except OSError:
                        return
        worker = threading.Thread(target=trickle, daemon=True)
        worker.start()
        self.addCleanup(stop.set)
        from huggingface_hub import constants
        with patch.object(constants, "ENDPOINT", "http://127.0.0.1:%d" % server.getsockname()[1]), \
                patch.object(self.teacher, "_OWN_HUB_READ_S", 1.0), patch.object(self.teacher, "_OWN_HUB_CONNECT_S", 1.0), \
                patch.object(self.teacher, "_OWN_DELETE_RETRY_S", ()), self.assertLogs(level="INFO"):
            started = time.monotonic()
            with self.teacher._own_hub_client() as client:
                answer, _wait, _info = self.teacher._own_hub_call(client, "DELETE", "alice/omx_f_a", STUDENT_TOKEN,
                                                                  started + 2.0, "delete 1/1")
            elapsed = time.monotonic() - started
        self.assertEqual(answer, "unreachable")
        # 2 s deadline; the bound allows 2x for a loaded runner, the old per-chunk read ran for ~200 s here.
        self.assertLess(elapsed, 4.0)

    def test_an_abandoned_worker_reads_no_longer_than_the_time_left(self):
        """FVM-10: closing the erasure's client does not wake a read its abandoned worker is blocked in, so that
        worker ends at its read's own timeout; each phase timeout is therefore capped by the time left when the call
        starts, never httpx's full 30 s (measured with a trickling peer: alive 3.9 s for a 2 s deadline)."""
        import time
        seen = {}

        class _Client:
            def request(self, method, url, **kwargs):
                seen.update(kwargs["timeout"].as_dict())
                return "answered"
        self.assertEqual(self.teacher._own_hub_request(_Client(), "GET", "http://hub.test/x", STUDENT_TOKEN, None,
                                                       time.monotonic() + 2.0), "answered")
        self.assertLessEqual(max(seen["read"], seen["connect"], seen["write"], seen["pool"]), 2.0, seen)

    def test_the_deadline_leaves_the_edge_room(self):
        """Railway closes a request that sends nothing for 5 minutes; the erasure's hard total is at most half."""
        self.assertLessEqual(2 * self.teacher._OWN_ERASURE_DEADLINE_S, 300.0)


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

    def test_a_task_part_passes_exactly_when_the_recorder_writes_it_unchanged(self):
        """Soundness and completeness: over every task string of ``a Z 0 . - _ ä`` up to 5 characters, the rule
        accepts a task part exactly when it is a fixed point of the recorder's ``safe_dataset_task_name`` (read
        from ``data_manager.py``; a leading or trailing ``-`` or a run of ``.`` is no recorder name)."""
        import itertools
        import unicodedata
        source = (REPO / "physical_ai_tools" / "physical_ai_server" / "physical_ai_server" / "data_processing"
                  / "data_manager.py").read_text(encoding="utf-8")
        import ast
        tree = ast.parse(source)
        wanted = {"_DE_TRANSLITERATION", "_UNSAFE_NAME_CHARS", "_DASH_RUN", "_DOT_RUN", "safe_dataset_task_name"}
        nodes = [n for n in tree.body if (isinstance(n, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in wanted for t in n.targets)) or (
            isinstance(n, ast.FunctionDef) and n.name in wanted)]
        ns = {"re": re, "unicodedata": unicodedata}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "data_manager.py", "exec"), ns)  # noqa: S102
        sanitise = ns["safe_dataset_task_name"]
        checked = 0
        for n in range(1, 6):
            for chars in itertools.product("aZ0.-_ä", repeat=n):
                task = "".join(chars)
                written = sanitise(task) == task and task != ""
                with self.subTest(task=task):
                    self.assertEqual(self.teacher._is_recorded_name("alice/omx_f_" + task), written)
                checked += 1
        self.assertGreater(checked, 19000)

    def test_every_name_the_recorder_writes_passes(self):
        cases = json.loads(NAME_CASES.read_text(encoding="utf-8"))["cases"]
        tasks = [c["task"] for c in cases if c["task"]]
        self.assertGreater(len(tasks), 30)
        for robot_type in self.teacher.RECORDER_ROBOT_TYPES:
            for task in tasks:
                with self.subTest(name=f"{robot_type}_{task}"):
                    self.assertTrue(self.teacher._is_recorded_name(f"alice/{robot_type}_{task}"))


class TheHubAnswerClasses(unittest.TestCase):
    """RVD-10: the one classifier over huggingface_hub's and httpx's exception types, on exceptions the INSTALLED
    versions make (``hf_raise_for_status`` on real responses), pinned to the versions requirements.txt names: a bump
    changes this test first."""

    def setUp(self):
        _ensure_stubs()
        _use_the_real_hub(self)
        from app.routes import teacher
        self.teacher = teacher

    def _raised(self, status, headers=None, path="/api/repos/delete"):
        from huggingface_hub.utils import hf_raise_for_status
        request = httpx.Request("DELETE", "https://huggingface.co" + path)
        try:
            hf_raise_for_status(httpx.Response(status, headers=headers or {}, request=request, json={}))
        except Exception as exc:  # noqa: BLE001 - the exception under test
            return exc
        self.fail("no exception for %d" % status)

    def test_the_installed_versions_are_the_pinned_ones(self):
        import huggingface_hub
        pins = dict(line.split("==", 1) for line in (REPO / "robotis_ai_setup" / "cloud_training_api" /
                    "requirements.txt").read_text(encoding="utf-8").split() if "==" in line)
        self.assertEqual(huggingface_hub.__version__, pins["huggingface_hub"])
        self.assertEqual(httpx.__version__, pins["httpx"])

    def test_each_answer_lands_in_its_class(self):
        cls = self.teacher._hub_answer_class
        self.assertEqual(cls(self._raised(404, {"X-Error-Code": "RepoNotFound"})), "gone")
        self.assertEqual(cls(self._raised(404)), "failed", "a bare 404 proves nothing")
        self.assertEqual(cls(self._raised(401, path="/api/datasets/alice/x")), "refused",
                         "a 401 the library reads as not-found is no 404")
        for status, want in ((401, "refused"), (403, "refused"), (429, "rate_limited"), (500, "transient"),
                             (502, "transient"), (503, "transient"), (400, "failed"), (409, "failed")):
            with self.subTest(status=status):
                self.assertEqual(cls(self._raised(status)), want)
        for exc in (httpx.ConnectError("x"), httpx.ReadTimeout("x"), httpx.RemoteProtocolError("x"),
                    httpx.PoolTimeout("x"), OSError("x"), ValueError("x")):
            with self.subTest(exc=type(exc).__name__):
                self.assertEqual(cls(exc), "transient")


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
