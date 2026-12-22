"""GDPR Art. 17 erasure reports what it actually did (2026-08-06).

Two defects, both of which made the platform CLAIM an erasure it had not
performed — the worst possible failure mode for a deletion right exercised on
behalf of a minor:

  1. ``teacher.py::_delete_student_hf_artifacts`` enumerated the ``trainings``
     table ONLY. A recording that was never used for training has no row there,
     so it was never even looked for. The ``datasets`` registry — where a plain
     recording lands — is now enumerated too.

  2. It authenticated with the PLATFORM ``HF_TOKEN`` against repos in STUDENT
     namespaces, where the delete 403s. That 403 was swallowed by a bare
     ``except Exception`` while ``DELETE /teacher/students/{id}`` answered a
     bare ``{"ok": true}``. Failures are now RETURNED and surfaced.

2026-11-13 (security audit SA-08): the platform token now acts ONLY inside the
platform's organisation, and erasure deletes only what is provably the
student's — an organisation MODEL published for THIS student's own trainings
that no other training and no datasets row names. Every other repo the
student's rows name (their own Hugging Face account, the organisation's
datasets, any other namespace — a forged ``users.hf_username`` equal to the
organisation included) is REPORTED with its German reason and never handed to
the Hub. The honesty contract of this file is unchanged: whatever was not
erased is named, and zero attempts is never „erasure complete".
"""

from __future__ import annotations

import importlib
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.tests.test_dataset_identity_routes import _ensure_stubs

ORG = 'EduBotics-Solutions'
OWN_MODEL = f'{ORG}/act-stu1'


def _t(model=None, dataset=None, user='stu1', workgroup=None):
    """A trainings row."""
    return {'user_id': user, 'model_name': model, 'dataset_name': dataset,
            'workgroup_id': workgroup}


def _d(repo, owner='stu1', workgroup=None):
    """A datasets (registry) row."""
    return {'hf_repo_id': repo, 'owner_user_id': owner, 'workgroup_id': workgroup}


def _cred(name, user='stu1'):
    """A user_hf_credentials row: the account Hugging Face reported for the
    student's own stored token (the PROVEN name)."""
    return {'user_id': user, 'hf_username': name}


class _Table:
    """Minimal supabase table stub: eq / in_ filters over the store's rows.

    An ``eq`` on a column a row does not carry matches (older fixtures omit
    ``user_id``); ``in_`` is strict."""

    def __init__(self, store, name):
        self._store = store
        self._name = name
        self._eq = {}
        self._in = {}

    def select(self, *_a, **_k):
        return self

    def eq(self, col, val):
        self._eq[col] = val
        return self

    def in_(self, col, vals):
        self._in[col] = list(vals)
        return self

    def limit(self, *_a, **_k):
        return self

    def execute(self):
        out = []
        for row in self._store.get(self._name, []):
            if any(col in row and str(row[col]) != str(val)
                   for col, val in self._eq.items()):
                continue
            if any(row.get(col) not in vals for col, vals in self._in.items()):
                continue
            out.append(row)
        return SimpleNamespace(data=out)


class _Supabase:
    def __init__(self, store):
        self._store = store
        self.deleted_user = None
        self.auth = SimpleNamespace(
            admin=SimpleNamespace(delete_user=self._delete_user))

    def _delete_user(self, uid):
        self.deleted_user = uid

    def table(self, name):
        return _Table(self._store, name)


def _use_the_real_hub(testcase):
    """These tests need huggingface_hub's OWN answer classification (``hf_raise_for_status``). A sibling module's
    ``_ensure_stubs`` puts a stub package into ``sys.modules`` when the real one was not imported yet; the real one
    is swapped in for the test and the stub put back after it."""
    names = [k for k in sys.modules if k == "huggingface_hub" or k.startswith("huggingface_hub.")]
    if getattr(sys.modules.get("huggingface_hub"), "__file__", None) is not None:
        return     # the real package is already the one in use
    saved = {k: sys.modules.pop(k) for k in names}
    importlib.import_module("huggingface_hub.utils")

    def restore():
        for k in [k for k in sys.modules if k == "huggingface_hub" or k.startswith("huggingface_hub.")]:
            del sys.modules[k]
        sys.modules.update(saved)
    testcase.addCleanup(restore)


def _coded_exception(testcase):
    """The 503 the teacher web reads a ``code`` from is ``app.auth.CodedHTTPException``; where a sibling module's
    stub of ``app.auth`` lacks it, a stand-in of the same shape for the test."""
    auth = sys.modules["app.auth"]
    if hasattr(auth, "CodedHTTPException"):
        return
    from fastapi import HTTPException  # noqa: PLC0415 - whichever fastapi the suite runs with

    class _Coded(HTTPException):
        def __init__(self, status_code, detail, code):
            super().__init__(status_code=status_code, detail=detail)
            self.code = code
    p = patch.object(auth, "CodedHTTPException", _Coded, create=True)
    p.start()
    testcase.addCleanup(p.stop)


def _forbidden(repo_id):
    """What the installed library raises for a 403 (the erasure asks its classifier what a failure means)."""
    import httpx
    from huggingface_hub.errors import HfHubHTTPError
    response = httpx.Response(403, request=httpx.Request('DELETE', 'https://huggingface.co/api/repos/delete'))
    return HfHubHTTPError(f'403 Forbidden: you do not have permission on {repo_id}', response=response)


class _Api:
    """HfApi stub. `fail_on` repo ids answer 403."""

    def __init__(self, fail_on=(), **_k):
        self.deleted = []
        self.fail_on = set(fail_on)

    def delete_repo(self, repo_id, repo_type, missing_ok=False):
        if repo_id in self.fail_on:
            raise _forbidden(repo_id)
        self.deleted.append((repo_id, repo_type))


def _reasons(failures):
    return {f['repo_id']: f['reason'] for f in failures}


class ErasureEnumeratesRecordingsNotJustTrainings(unittest.TestCase):

    def setUp(self):
        _ensure_stubs()
        from app.routes import teacher
        self.teacher = teacher

    def _run(self, store, fail_on=()):
        api = _Api(fail_on=fail_on)
        sb = _Supabase(store)
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, 'get_supabase', lambda: sb), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            failures, _attempted = self.teacher._delete_student_hf_artifacts('stu1')
        return api, failures

    def test_a_recording_never_used_for_training_is_now_found(self):
        """THE defect: no trainings row, so the old code looked at nothing.

        Found and NAMED — since SA-08 a repo in the student's own account is
        reported, never sent to the Hub with the platform token."""
        store = {
            'trainings': [],
            'datasets': [_d('alice/omx_f_pick')],
            'user_hf_credentials': [_cred('alice')],
        }
        api, failures = self._run(store)
        self.assertEqual(api.deleted, [])
        self.assertEqual(
            _reasons(failures),
            {'alice/omx_f_pick': self.teacher._KEEP_OWN_NAMESPACE_DE},
            'a plain recording is still invisible to erasure')

    def test_an_own_published_model_is_erased_and_the_dataset_named(self):
        store = {
            'trainings': [_t(OWN_MODEL, 'alice/ds')],
            'datasets': [],
            'user_hf_credentials': [_cred('alice')],
        }
        api, failures = self._run(store)
        self.assertEqual(api.deleted, [(OWN_MODEL, 'model')])
        self.assertEqual(_reasons(failures),
                         {'alice/ds': self.teacher._KEEP_OWN_NAMESPACE_DE})

    def test_workgroup_shared_datasets_are_still_skipped(self):
        """Siblings still depend on them — the migration-011 rule stands. Never deleted, and reported like every
        kept repo: left out, they let the answer claim completeness (RV2D-1)."""
        store = {
            'trainings': [],
            'datasets': [_d('alice/shared', workgroup='wg1')],
        }
        api, failures = self._run(store)
        self.assertEqual(api.deleted, [])
        self.assertEqual([(f['repo_id'], f['reason']) for f in failures],
                         [('alice/shared', self.teacher._KEEP_WORKGROUP_DE)])

    def test_a_pooled_training_model_is_left_alone(self):
        store = {'trainings': [_t(OWN_MODEL, workgroup='wg1')], 'datasets': []}
        api, failures = self._run(store)
        self.assertEqual(api.deleted, [])
        self.assertEqual(failures, [])

    def test_a_repo_is_named_only_once(self):
        store = {
            'trainings': [_t(None, 'alice/ds')],
            'datasets': [_d('alice/ds')],
        }
        _, failures = self._run(store)
        self.assertEqual([f['repo_id'] for f in failures].count('alice/ds'), 1)


class AlreadyGoneIsSuccessNotFailure(unittest.TestCase):
    """`RepositoryNotFoundError` is the DESIRED END STATE, not an error.

    D6 — this distinction was written into the code and fenced by nothing:
    collapsing the `except RepositoryNotFoundError: continue` into the generic
    `except Exception` handler below it left the whole suite green, while
    turning every already-erased repo into a reported failure. A teacher
    exercising the SAME Art. 17 request twice would then be told, in German,
    that data still sits on HuggingFace when it does not — the exact
    dishonesty this file exists to prevent, only inverted.

    It is a REAL possibility, not a hypothetical: `delete_repo` is called with
    `missing_ok=True` and a teacher can re-run a deletion.
    """

    def setUp(self):
        _ensure_stubs()
        from app.routes import teacher
        self.teacher = teacher
        from huggingface_hub.utils import RepositoryNotFoundError
        self.NotFound = RepositoryNotFoundError
        _use_the_real_hub(self)

    def _run(self, store, missing=(), forbidden=()):
        outer = self

        class _MixedApi(_Api):
            def delete_repo(self, repo_id, repo_type, missing_ok=False):
                if repo_id in missing:
                    raise outer.NotFound(f'404 Repo not found: {repo_id}')
                if repo_id in forbidden:
                    raise _forbidden(repo_id)
                return super().delete_repo(repo_id, repo_type, missing_ok)

        api = _MixedApi()
        sb = _Supabase(store)
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, 'get_supabase', lambda: sb), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            failures, _attempted = self.teacher._delete_student_hf_artifacts('stu1')
        return api, failures

    def test_an_already_deleted_repo_is_not_reported_as_a_failure(self):
        store = {'trainings': [_t(f'{ORG}/gone')], 'datasets': []}
        api, failures = self._run(store, missing={f'{ORG}/gone'})
        self.assertEqual(
            failures, [],
            'a repo that is already gone was reported as NOT erased, so the '
            'teacher is told data remains that does not')
        self.assertEqual(api.deleted, [])

    def test_a_real_403_beside_it_is_STILL_reported(self):
        """Not vacuous: the two outcomes must stay distinguishable."""
        store = {'trainings': [_t(f'{ORG}/gone'), _t(f'{ORG}/forbidden')],
                 'datasets': []}
        _, failures = self._run(store, missing={f'{ORG}/gone'},
                                forbidden={f'{ORG}/forbidden'})
        self.assertEqual([f['repo_id'] for f in failures], [f'{ORG}/forbidden'])

    def test_a_not_found_does_not_abort_the_repos_after_it(self):
        store = {'trainings': [_t(f'{ORG}/gone'), _t(f'{ORG}/present')],
                 'datasets': []}
        api, failures = self._run(store, missing={f'{ORG}/gone'})
        self.assertIn((f'{ORG}/present', 'model'), api.deleted)
        self.assertEqual(failures, [])


class ARegistryQueryFailureIsReportedNotSwallowed(unittest.TestCase):
    """D6 — the second unfenced behaviour.

    The `datasets` registry is BOTH the shared-repo skip list and a source of
    repos to erase — and, since SA-08, the cross-reference that proves an
    organisation model belongs to this student alone. If that query fails, the
    failure has to reach the teacher; deleting the `failures.append(...)` in
    that `except` left the whole suite green while the endpoint answered
    `hf_erasure_complete: true` on a run that had enumerated nothing.
    """

    def setUp(self):
        _ensure_stubs()
        from app.routes import teacher
        self.teacher = teacher

    def _run_with_broken_registry(self, store):
        class _BrokenSupabase(_Supabase):
            def table(self, name):
                if name == 'datasets':
                    raise RuntimeError('PostgREST 503')
                return super().table(name)

        api = _Api()
        sb = _BrokenSupabase(store)
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, 'get_supabase', lambda: sb), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            failures, _attempted = self.teacher._delete_student_hf_artifacts('stu1')
        return api, failures

    def test_the_failure_is_reported(self):
        store = {'trainings': [_t(None, 'alice/ds')]}
        _, failures = self._run_with_broken_registry(store)
        self.assertTrue(
            failures,
            'the registry query failed and nothing was reported — the teacher '
            'is told the erasure completed on a run that enumerated nothing')
        self.assertEqual(failures[0]['repo_type'], 'dataset')

    def test_the_reason_is_German(self):
        store = {'trainings': []}
        _, failures = self._run_with_broken_registry(store)
        self.assertIn('Datensatz-Register', failures[0]['reason'])

    def test_a_broken_registry_never_deletes_a_DATASET(self):
        """The measured P0: a 503 turned "skip shared repos" into "delete them".

        Measured 2026-08-08 against the real route: with the datasets query
        answering 503, a workgroup-shared repo was observably passed to
        `delete_repo`. The sibling group's data is gone and unrecoverable, so
        this half must fail CLOSED.
        """
        store = {'trainings': [_t(f'{ORG}/mdl', 'group/shared-ds')]}
        api, _ = self._run_with_broken_registry(store)
        self.assertNotIn(
            ('group/shared-ds', 'dataset'), api.deleted,
            'a dataset was deleted while the shared-repo skip list was '
            'unavailable — this is the workgroup-data-destruction path')

    def test_a_broken_registry_deletes_no_MODEL_either(self):
        """SA-08 flips the old `..._still_erases_MODELS`.

        A model is erased only when no `datasets` row and no other training
        names it, and that proof READS the registry. With it unreadable even
        the student's own organisation model is kept and named (the route
        refuses the whole request with 503 before this point anyway).
        """
        store = {'trainings': [_t(f'{ORG}/mdl', 'group/shared-ds')]}
        api, failures = self._run_with_broken_registry(store)
        self.assertEqual(api.deleted, [])
        self.assertIn(f'{ORG}/mdl', [f['repo_id'] for f in failures])

    def test_every_undeleted_dataset_is_NAMED_to_the_teacher(self):
        """The generic '?' entry alone makes the data loss invisible."""
        store = {'trainings': [_t(None, 'group/shared-ds')]}
        _, failures = self._run_with_broken_registry(store)
        named = [f['repo_id'] for f in failures]
        self.assertIn('group/shared-ds', named)

    def test_the_registry_failure_reason_does_not_leak_the_raw_exception(self):
        """`f'...: {e}'` put raw English PostgREST text in a German field."""
        _, failures = self._run_with_broken_registry({'trainings': []})
        generic = [f for f in failures if f['repo_id'] == '?']
        self.assertTrue(generic)
        self.assertNotIn('PostgREST', generic[0]['reason'])
        self.assertNotIn('503', generic[0]['reason'])

    def test_it_reports_even_when_there_is_nothing_else_to_erase(self):
        """Returning a BARE `[]` there would drop the registry failure on
        exactly the run where it is the only thing there is to say."""
        _, failures = self._run_with_broken_registry({'trainings': []})
        self.assertTrue(failures)


class ErasureFailuresAreReportedNotSwallowed(unittest.TestCase):

    def setUp(self):
        _ensure_stubs()
        from app.routes import teacher
        self.teacher = teacher
        _use_the_real_hub(self)

    def _run(self, store, fail_on=()):
        api = _Api(fail_on=fail_on)
        sb = _Supabase(store)
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, 'get_supabase', lambda: sb), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            failures, attempted = self.teacher._delete_student_hf_artifacts('stu1')
        return api, failures, attempted

    def test_a_student_namespace_repo_is_REPORTED_and_never_sent_to_the_hub(self):
        """The realistic case. The platform token used to 403 on alice/*; since
        SA-08 it is not even asked — the repo is named with its reason."""
        store = {
            'trainings': [],
            'datasets': [_d('alice/omx_f_pick')],
            'user_hf_credentials': [_cred('alice')],
        }
        api, failures, attempted = self._run(store)
        self.assertEqual(len(failures), 1, 'the repo was swallowed again')
        self.assertEqual(failures[0]['repo_id'], 'alice/omx_f_pick')
        self.assertIn('Nicht gelöscht', failures[0]['reason'])
        self.assertEqual((api.deleted, attempted), ([], 0))

    def test_a_403_on_an_organisation_model_is_REPORTED(self):
        store = {'trainings': [_t(OWN_MODEL)], 'datasets': []}
        _, failures, attempted = self._run(store, fail_on={OWN_MODEL})
        self.assertEqual(len(failures), 1, 'the 403 was swallowed again')
        self.assertEqual(failures[0]['repo_id'], OWN_MODEL)
        self.assertIn('403', failures[0]['reason'])
        self.assertEqual(attempted, 1)

    def test_a_missing_HF_TOKEN_is_reported_rather_than_a_silent_noop(self):
        with patch.dict('os.environ', {'HF_TOKEN': ''}):
            failures, _attempted = self.teacher._delete_student_hf_artifacts('stu1')
        self.assertTrue(failures, 'no token used to mean a silent no-op')

    def test_one_failure_does_not_abort_the_others(self):
        store = {'trainings': [_t(f'{ORG}/a'), _t(f'{ORG}/b')], 'datasets': []}
        api, failures, _ = self._run(store, fail_on={f'{ORG}/a'})
        self.assertIn((f'{ORG}/b', 'model'), api.deleted)
        self.assertEqual([f['repo_id'] for f in failures], [f'{ORG}/a'])

    def test_nothing_to_erase_is_an_empty_failure_list(self):
        api, failures, _ = self._run({'trainings': [], 'datasets': []})
        self.assertEqual(api.deleted, [])
        self.assertEqual(failures, [])


class AForgedUsernameCannotReachTheOrganisation(unittest.TestCase):
    """SA-08: a forged ``users.hf_username`` (or registry row) equal to the
    organisation leads to ZERO deletions in the organisation except the
    student's own published models — and none of those that another training
    or a datasets row also names."""

    STUDENT_ROWS = [
        _t(f'{ORG}/act-own', f'{ORG}/org-ds'),      # own model; an org dataset
        _t(f'{ORG}/act-sibling'),                   # a sibling trained it too
        _t(f'{ORG}/act-registered'),                # a datasets row names it
        _t('bob/foreign-model'),                    # not in the organisation
    ]
    STORE = {
        'trainings': STUDENT_ROWS + [_t(f'{ORG}/act-sibling', user='stu2')],
        'datasets': [
            _d(f'{ORG}/private-org-data'),          # the forged registry row
            _d(f'{ORG}/act-registered', owner='stu3'),
            _d('alice/x'),
        ],
    }

    def setUp(self):
        _ensure_stubs()
        from app.routes import teacher
        self.teacher = teacher

    def _run(self, creds):
        store = dict(self.STORE, user_hf_credentials=creds)
        api = _Api()
        sb = _Supabase(store)
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, 'get_supabase', lambda: sb), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            failures, attempted = self.teacher._delete_student_hf_artifacts('stu1')
        return api, failures, attempted

    def test_only_the_students_own_model_is_deleted(self):
        for creds in ([], [_cred(ORG)], [_cred(ORG.lower())], [_cred('alice')]):
            with self.subTest(creds=creds):
                api, failures, attempted = self._run(creds)
                self.assertEqual(api.deleted, [(f'{ORG}/act-own', 'model')])
                self.assertEqual(attempted, 1)
                org_deletes = [r for r, _ in api.deleted if r.lower().startswith(ORG.lower() + '/')]
                self.assertEqual(org_deletes, [f'{ORG}/act-own'])

    def test_every_kept_repo_is_named_with_its_reason(self):
        _, failures, _ = self._run([_cred(ORG)])
        t = self.teacher
        self.assertEqual(_reasons(failures), {
            f'{ORG}/private-org-data': t._KEEP_ORG_DATASET_DE,
            f'{ORG}/org-ds': t._KEEP_ORG_DATASET_DE,
            f'{ORG}/act-sibling': t._KEEP_SHARED_MODEL_DE,
            f'{ORG}/act-registered': t._KEEP_SHARED_MODEL_DE,
            'bob/foreign-model': t._KEEP_NOT_PROVEN_DE,
            'alice/x': t._KEEP_NOT_PROVEN_DE,
        })

    def test_the_route_deletes_the_same_and_says_it_is_partial(self):
        store = dict(self.STORE, user_hf_credentials=[_cred(ORG)])
        api = _Api()
        sb = _Supabase(store)
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, '_assert_student_owned', lambda *a: {}), \
                patch.object(self.teacher, 'get_supabase', lambda: sb), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            res = self.teacher.delete_student('stu1', teacher={'id': 't1'})
        self.assertEqual(api.deleted, [(f'{ORG}/act-own', 'model')])
        self.assertEqual(sb.deleted_user, 'stu1')
        self.assertIs(res['hf_erasure_complete'], False)
        self.assertEqual(len(res['hf_failures']), 6)

    def test_the_reasons_are_german(self):
        t = self.teacher
        for text in (t._KEEP_OWN_NAMESPACE_DE, t._KEEP_NOT_PROVEN_DE,
                     t._KEEP_ORG_DATASET_DE, t._KEEP_SHARED_MODEL_DE):
            self.assertTrue(text.startswith('Nicht gelöscht'), text)
            for bad in ('geloescht', 'Schueler', 'gehoert'):
                self.assertNotIn(bad, text)


class DeleteStudentTellsTheTeacherTheTruth(unittest.TestCase):
    """`{"ok": true}` alone let a teacher believe data was erased."""

    def setUp(self):
        _ensure_stubs()
        from app.routes import teacher
        self.teacher = teacher

    def _delete(self, failures, attempted=1):
        """`attempted` defaults to 1 = "HuggingFace WAS contacted".

        It is a parameter because the erasure helper now returns
        `(failures, attempted)` and the two carry different claims: an empty
        failure list after ZERO attempts is not a completed erasure. Tests that
        are about the failure wording pass the default; the honesty of the
        zero-attempt case has its own class below.
        """
        import asyncio
        sb = _Supabase({})
        with patch.object(self.teacher, '_assert_student_owned', lambda *a: {}), \
                patch.object(self.teacher, '_delete_student_hf_artifacts',
                             lambda _sid, _enum=None, **_k: (failures, attempted)), \
                patch.object(self.teacher, 'get_supabase', lambda: sb):
            return self.teacher.delete_student('stu1', teacher={'id': 't1'}), sb

    def test_a_clean_erasure_says_so_explicitly(self):
        """Only when something was actually erased — see `attempted=1`.

        Before 2026-08-31 this passed with NOTHING attempted, which is how the
        endpoint came to answer `hf_erasure_complete: true` on a run that never
        called HuggingFace at all.
        """
        res, sb = self._delete([], attempted=1)
        self.assertTrue(res['ok'])
        self.assertIs(res['hf_erasure_complete'], True)
        self.assertEqual(sb.deleted_user, 'stu1')

    def test_a_failed_erasure_is_NOT_reported_as_complete(self):
        failures = [{'repo_id': 'alice/x', 'repo_type': 'dataset',
                     'reason': '403 Forbidden'}]
        res, sb = self._delete(failures)
        self.assertIs(
            res['hf_erasure_complete'], False,
            'the endpoint still claims a complete erasure')
        self.assertEqual(res['hf_failures'], failures)
        # The ACCOUNT deletion must still have happened — erasure being
        # best-effort is deliberate; an HF outage must not leave a dangling
        # auth user.
        self.assertTrue(res['ok'])
        self.assertEqual(sb.deleted_user, 'stu1')

    def test_the_failure_detail_is_german_with_literal_umlauts(self):
        res, _ = self._delete([{'repo_id': 'alice/x', 'repo_type': 'dataset',
                                'reason': '403'}])
        detail = res['detail']
        self.assertIn('gelöscht', detail)
        self.assertNotIn('geloescht', detail)
        # It must say the data is STILL THERE, not merely that something failed.
        self.assertIn('NICHT', detail)


class SelfServiceDeletionDoesNotOverstateWhatHappened(unittest.TestCase):
    """`/me/delete` deletes nothing and nothing drains its queue."""

    def setUp(self):
        _ensure_stubs()
        from app.routes import me
        self.me = me

    def _message_text(self):
        """The `message` VALUE, extracted by AST.

        Scanning raw source would also read the comments — and the comment
        beside this string legitimately QUOTES the old English wording to
        explain why it was replaced, which would make a naive substring
        assertion pass or fail for the wrong reason.
        """
        import ast
        import inspect
        tree = ast.parse(inspect.getsource(self.me.delete_my_account).lstrip())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == 'message':
                    # Concatenated literals + one f-string piece.
                    return ''.join(
                        n.value for n in ast.walk(value)
                        if isinstance(n, ast.Constant) and isinstance(n.value, str)
                    )
        self.fail('no `message` key found in delete_my_account')

    def test_the_message_is_german(self):
        text = self._message_text()
        self.assertIn('Löschanfrage', text)
        # Rule §1 — it used to be English on a student-facing GDPR endpoint.
        self.assertNotIn('Your deletion request was recorded', text)
        self.assertNotIn('geloescht', text)  # literal umlauts only

    def test_it_states_plainly_that_nothing_was_deleted_yet(self):
        self.assertIn('KEINE Daten gelöscht', self._message_text())

    def test_it_does_not_promise_an_automatic_30_day_process(self):
        """Nothing drains the queue — no sweeper, no cron, no admin surface."""
        text = self._message_text()
        self.assertNotIn('within 30 days', text)
        self.assertNotIn('30 Tagen', text)

    def test_it_names_what_DID_take_effect(self):
        # Honest must not mean useless: the two real side effects are named.
        text = self._message_text()
        self.assertIn('abgebrochen', text)
        self.assertIn('Arbeitsgruppen-Zuordnung', text)

    def test_the_response_carries_an_explicit_deletion_performed_flag(self):
        import ast
        import inspect
        tree = ast.parse(inspect.getsource(self.me.delete_my_account).lstrip())
        found = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if (isinstance(key, ast.Constant)
                            and key.value == 'deletion_performed'):
                        self.assertIs(value.value, False)
                        found = True
        self.assertTrue(found, 'no deletion_performed flag in the response')


class TheDestructiveEndpointIsOwnershipGated(unittest.TestCase):
    """Rule §4, on the single most destructive route in the API.

    Service-role bypasses RLS, so `_assert_student_owned` is the ONLY thing
    standing between teacher A and teacher B's student. It was live in
    production the whole time — but fenced by nothing: measured 2026-08-08,
    DELETING the assert and MOVING it after the destructive calls each left all
    253 tests green. Every other test in this file patches the assert out, so
    they are structurally incapable of noticing.

    Both properties are asserted, because they fail differently: an absent
    assert is a cross-tenant IDOR, and a late one still erases HuggingFace repos
    and deletes the auth user before raising 404.
    """

    def setUp(self):
        _ensure_stubs()
        from app.routes import teacher
        self.teacher = teacher

    def test_a_foreign_student_is_refused_before_anything_is_destroyed(self):
        import asyncio
        touched = []

        def _refuse(_tid, _sid):
            raise self.teacher.HTTPException(status_code=404,
                                             detail='Schüler nicht gefunden')

        sb = _Supabase({})
        with patch.object(self.teacher, '_assert_student_owned', _refuse), \
                patch.object(self.teacher, '_delete_student_hf_artifacts',
                             lambda sid, _enum=None, **_k: (touched.append(sid) or [], 0)), \
                patch.object(self.teacher, '_enumerate_student_hf_artifacts',
                             lambda sid: (touched.append(sid) or [], True)), \
                patch.object(self.teacher, 'get_supabase', lambda: sb):
            with self.assertRaises(self.teacher.HTTPException) as caught:
                self.teacher.delete_student(
                    'not-mine', teacher={'id': 't1'})
        self.assertEqual(caught.exception.status_code, 404)
        # Enumeration is tracked too, not just erasure: it reads the `datasets`
        # and `trainings` rows of the named student, so running it above the
        # ownership assert is a cross-tenant READ even though it destroys
        # nothing.
        self.assertEqual(
            touched, [],
            'HF enumeration/erasure ran for a student this teacher does not own')
        self.assertIsNone(
            sb.deleted_user,
            'the auth user was deleted for a student this teacher does not own')

    def test_the_assert_is_the_FIRST_statement_of_the_handler(self):
        """Ordering, read structurally.

        The behavioural test above catches a DELETED assert. It cannot catch a
        MISPLACED one on its own — a raising assert short-circuits either way —
        so the position is pinned too. Docstring stripped: `ast.unparse` keeps
        it and it names the symbol being asserted on.
        """
        import ast
        import inspect
        tree = ast.parse(inspect.getsource(self.teacher.delete_student).lstrip())
        fn = tree.body[0]
        body = list(fn.body)
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)):
            body = body[1:]
        self.assertTrue(body, 'delete_student has an empty body — test is stale')
        first = ast.unparse(body[0])
        self.assertIn(
            '_assert_student_owned', first,
            f'the ownership assert is no longer the first statement of '
            f'delete_student (found {first!r}) — anything above it runs for a '
            f'student the caller may not own')



class TheRouteIsWiredEndToEnd(unittest.TestCase):
    """Route-level harness: the REAL enumerate + erase helpers, stubbed edges.

    Every other `delete_student` test in this file patches the erasure helper
    out, which is what let the ORDER of the handler's steps go unfenced for so
    long. These drive `delete_student` with only `get_supabase` and `HfApi`
    replaced, so enumeration, the 503 gate, the account delete and the HF loop
    all really run, in the order the handler puts them in.
    """

    def setUp(self):
        _ensure_stubs()
        from app.routes import teacher
        self.teacher = teacher
        _use_the_real_hub(self)
        _coded_exception(self)

    def _route(self, store, broken_registry=False, delete_user_raises=False,
               fail_on=(), token='hf_platform'):
        class _Sb(_Supabase):
            def table(self, name):
                if broken_registry and name == 'datasets':
                    raise RuntimeError('PostgREST 503')
                return super().table(name)

            def _delete_user(self, uid):
                if delete_user_raises:
                    # The measured production shape: migration 038 exists
                    # because `trainings.user_id` had no ON DELETE clause, so
                    # Postgres raised 23503 here for any student who had ever
                    # trained.
                    raise RuntimeError(
                        'foreign key violation 23503 trainings_user_id_fkey')
                return super()._delete_user(uid)

        api = _Api(fail_on=fail_on)
        sb = _Sb(store)
        with patch.dict('os.environ', {'HF_TOKEN': token}), \
                patch.object(self.teacher, '_assert_student_owned', lambda *a: {}), \
                patch.object(self.teacher, 'get_supabase', lambda: sb), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            try:
                res = self.teacher.delete_student('stu1', teacher={'id': 't1'})
            except self.teacher.HTTPException as exc:
                return exc, sb, api
        return res, sb, api

    # ---- the registry outage is now RETRYABLE ---------------------------

    def test_a_registry_outage_refuses_with_503_and_deletes_nothing(self):
        """The unfinishable-request path.

        Before 2026-08-31 an unreadable `datasets` registry deleted the account
        anyway. `public.users` cascades, the `datasets` rows go with it, and the
        retry then hits `_assert_student_owned` -> 404: a lawful Art. 17 request
        that met a registry outage could NEVER be completed. Refusing while the
        student is still there is the whole fix, so all three properties are
        asserted together.
        """
        store = {'trainings': [_t(f'{ORG}/mdl', 'group/shared-ds')]}
        res, sb, api = self._route(store, broken_registry=True)
        self.assertIsInstance(res, self.teacher.HTTPException)
        self.assertEqual(res.status_code, 503)
        self.assertIsNone(
            sb.deleted_user,
            'the account was deleted during a registry outage — the retry '
            'now 404s and the erasure can never be completed')
        self.assertEqual(
            api.deleted, [],
            'HuggingFace repos were erased during a registry outage')

    def test_an_unreadable_proven_name_also_refuses_with_503(self):
        """SA-08: the proven name decides what is the student's own; without it
        nothing can be classified, so the request is refused like an outage."""
        class _Sb(_Supabase):
            def table(self, name):
                if name == 'user_hf_credentials':
                    raise RuntimeError('PostgREST 503')
                return super().table(name)

        sb = _Sb({'trainings': [_t(OWN_MODEL)], 'datasets': []})
        api = _Api()
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, '_assert_student_owned', lambda *a: {}), \
                patch.object(self.teacher, 'get_supabase', lambda: sb), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            with self.assertRaises(self.teacher.HTTPException) as caught:
                self.teacher.delete_student('stu1', teacher={'id': 't1'})
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIsNone(sb.deleted_user)
        self.assertEqual(api.deleted, [])

    def test_the_503_detail_is_german_and_tells_the_teacher_to_retry(self):
        res, _, _ = self._route({'trainings': []}, broken_registry=True)
        detail = res.detail
        self.assertIn('gelöscht', detail)
        self.assertNotIn('geloescht', detail)
        # It must say BOTH halves: nothing happened, and trying again helps.
        self.assertIn('nichts', detail)
        self.assertIn('erneut', detail)
        # Rule §6 — no repo id / path / raw driver text echoed back.
        self.assertNotIn('PostgREST', detail)
        self.assertNotIn('stu1', detail)

    # ---- the models go while a retry can still find them ----------------

    def test_an_account_delete_failure_names_the_models_already_gone_and_a_retry_finishes(self):
        """The models go BEFORE the account (D6, 2026-12-22), so a failed account delete must not say
        only „Konto konnte nicht gelöscht werden" (the 2026-08-31 defect), and the retry must succeed."""
        store = {'trainings': [_t(OWN_MODEL)], 'datasets': [_d('alice/omx_f_pick')]}
        res, sb, api = self._route(store, delete_user_raises=True)
        self.assertIsInstance(res, self.teacher.HTTPException)
        self.assertEqual(res.status_code, 500)
        self.assertEqual(api.deleted, [(OWN_MODEL, 'model')])
        self.assertIn('Konto konnte nicht gelöscht werden', res.detail)
        self.assertIn('Bereits gelöscht: 1 Modell', res.detail)
        res, sb, api = self._route(store)
        self.assertEqual((res['ok'], sb.deleted_user, api.deleted), (True, 'stu1', [(OWN_MODEL, 'model')]))

    def test_a_restart_during_the_erasure_never_loses_a_model(self):
        """D6: the list of the organisation's models lives in memory, and the account delete cascades the
        rows it comes from away. Whenever the process dies, either the account (and with it the list) is
        still there for a retry, or every model is gone."""
        models = [f'{ORG}/act-{i}' for i in range(3)]
        store = {'trainings': [_t(m) for m in models], 'datasets': []}

        class _Killed(BaseException):
            """The container is stopped (a deploy, a crash)."""

        for dies_at in ['account', *models]:
            with self.subTest(dies_at=dies_at):
                sb, api = _Supabase(store), _Api()
                delete_user, delete_repo = sb.auth.admin.delete_user, api.delete_repo

                def account(uid, delete_user=delete_user, dies_at=dies_at):
                    delete_user(uid)
                    if dies_at == 'account':
                        raise _Killed

                def repo(repo_id, delete_repo=delete_repo, dies_at=dies_at, **k):
                    if repo_id == dies_at:
                        raise _Killed
                    delete_repo(repo_id, **k)

                sb.auth.admin.delete_user, api.delete_repo = account, repo
                with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                        patch.object(self.teacher, '_assert_student_owned', lambda *a: {}), \
                        patch.object(self.teacher, 'get_supabase', lambda: sb), \
                        patch.object(self.teacher, 'HfApi', lambda **k: api):
                    try:
                        self.teacher.delete_student('stu1', teacher={'id': 't1'})
                    except _Killed:
                        pass
                left = set(models) - {r for r, _ in api.deleted}
                self.assertFalse(sb.deleted_user and left,
                                 f'the account is gone and nothing names {sorted(left)} any more')

    def test_a_hugging_face_that_never_answers_is_a_bounded_retryable_refusal(self):
        """The shared Hub client has no timeout (`httpx.Client(timeout=None)`): the wait is bounded here. Then
        the account stays for the retry, and goes only with „Ohne Hugging Face fortfahren“."""
        store = {'trainings': [_t(f'{ORG}/act-a'), _t(f'{ORG}/act-b'), _t(f'{ORG}/act-c')], 'datasets': []}
        answer = threading.Event()
        self.addCleanup(answer.set)

        def deletion(**flags):
            asked = []

            def delete_repo(repo_id, repo_type=None, missing_ok=False):
                asked.append(repo_id)
                if repo_id != f'{ORG}/act-a':
                    answer.wait(30)

            api, sb = SimpleNamespace(delete_repo=delete_repo), _Supabase(store)
            with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                    patch.object(self.teacher, '_ORG_ERASURE_DEADLINE_S', 0.3), \
                    patch.object(self.teacher, '_assert_student_owned', lambda *a: {}), \
                    patch.object(self.teacher, 'get_supabase', lambda: sb), \
                    patch.object(self.teacher, 'HfApi', lambda **k: api):
                started = time.monotonic()
                try:
                    res = self.teacher.delete_student('stu1', teacher={'id': 't1'}, **flags)
                except self.teacher.HTTPException as exc:
                    res = exc
            self.assertLess(time.monotonic() - started, 20)
            self.assertEqual(asked, [f'{ORG}/act-a', f'{ORG}/act-b'], 'nothing is started after the deadline')
            return res, sb

        res, sb = deletion(proceed_without_hub=False)
        self.assertEqual((getattr(res, 'status_code', None), getattr(res, 'code', None)), (503, 'hub_unreachable'))
        self.assertIsNone(sb.deleted_user)
        res, sb = deletion(proceed_without_hub=True)
        self.assertEqual(sb.deleted_user, 'stu1')
        self.assertIs(res['hf_erasure_complete'], False)
        self.assertEqual([f['repo_id'] for f in res['hf_failures']], [f'{ORG}/act-b', f'{ORG}/act-c'])
        self.assertIn('Modelle der EduBotics-Organisation: 1 gelöscht, 2 NICHT gelöscht.', res['detail'])

    def test_the_account_delete_failure_message_is_unchanged_german(self):
        res, _, _ = self._route({'trainings': []}, delete_user_raises=True)
        self.assertEqual(res.detail, 'Konto konnte nicht gelöscht werden')

    # ---- zero attempts is not a completed erasure ------------------------

    def test_a_student_with_nothing_registered_is_NOT_told_erasure_completed(self):
        """`{"ok": true, "hf_erasure_complete": true}` after contacting
        HuggingFace zero times is a positive claim about a service that was
        never called."""
        res, sb, api = self._route({'trainings': [], 'datasets': []})
        self.assertEqual(sb.deleted_user, 'stu1')
        self.assertEqual(api.deleted, [])
        self.assertTrue(res['ok'])
        self.assertIs(res['hf_erasure_complete'], False)
        self.assertEqual(res['hf_failures'], [])

    def test_that_detail_is_german_and_says_what_was_and_was_not_established(self):
        res, _, _ = self._route({'trainings': [], 'datasets': []})
        detail = res['detail']
        self.assertIn('gelöscht', detail)          # the account WAS
        self.assertIn('nicht', detail)             # HF was NOT contacted
        self.assertIn('HuggingFace', detail)
        for bad in ('geloescht', 'ueberprueft', 'geprueft', 'Schueler'):
            self.assertNotIn(bad, detail)

    def test_hf_failures_is_present_and_empty_so_the_SPA_renders_sensibly(self):
        res, _, _ = self._route({'trainings': [], 'datasets': []})
        self.assertIn('hf_failures', res)
        self.assertIsInstance(res['hf_failures'], list)

    def test_a_workgroup_only_student_is_also_not_told_erasure_completed(self):
        store = {'trainings': [], 'datasets': [_d('alice/shared', workgroup='wg1')]}
        res, sb, api = self._route(store)
        self.assertEqual(sb.deleted_user, 'stu1')
        self.assertEqual(api.deleted, [])
        self.assertIs(res['hf_erasure_complete'], False)

    def test_an_own_account_recording_is_named_never_claimed(self):
        """SA-08: the student's own Hugging Face account is never touched by the
        platform token; the teacher is told the data is still there."""
        store = {'trainings': [], 'datasets': [_d('alice/omx_f_pick')],
                 'user_hf_credentials': [_cred('alice')]}
        res, sb, api = self._route(store)
        self.assertEqual(sb.deleted_user, 'stu1')
        self.assertEqual(api.deleted, [])
        self.assertIs(res['hf_erasure_complete'], False)
        self.assertEqual([f['repo_id'] for f in res['hf_failures']], ['alice/omx_f_pick'])
        self.assertIn('NICHT', res['detail'])

    # ---- the ordinary flows ----------------------------------------------

    def test_a_real_erasure_still_reports_complete(self):
        store = {'trainings': [_t(OWN_MODEL)], 'datasets': []}
        res, sb, api = self._route(store)
        self.assertEqual(api.deleted, [(OWN_MODEL, 'model')])
        self.assertEqual(sb.deleted_user, 'stu1')
        self.assertIs(res['hf_erasure_complete'], True)
        # Since the re-verification (OQ-RV3) a complete answer carries the (empty) failure list, the student's own
        # datasets (none here) and the German summary too.
        self.assertEqual((res['hf_failures'], res['hf_repos']), ([], []))
        self.assertIn('Modelle der EduBotics-Organisation: 1 gelöscht', res['detail'])

    def test_a_403_still_reports_the_partial_outcome(self):
        store = {'trainings': [_t(OWN_MODEL)], 'datasets': []}
        res, sb, _ = self._route(store, fail_on={OWN_MODEL})
        self.assertEqual(sb.deleted_user, 'stu1')
        self.assertIs(res['hf_erasure_complete'], False)
        self.assertEqual([f['repo_id'] for f in res['hf_failures']], [OWN_MODEL])

    def test_nothing_is_read_after_the_account_delete(self):
        """One read, handed down — not a second query after the cascade.

        The handler enumerates BEFORE `auth.admin.delete_user`, which cascades
        `public.users` and takes the `trainings`, `datasets` and
        `user_hf_credentials` rows with it. A read after it would run against
        rows that no longer exist and quietly erase nothing.
        """
        store = {'trainings': [_t(OWN_MODEL)], 'datasets': [_d('alice/omx_f_pick')],
                 'user_hf_credentials': [_cred('alice')]}
        reads = []

        class _CountingSb(_Supabase):
            def table(self, name):
                reads.append((name, self.deleted_user is not None))
                return super().table(name)

        api = _Api()
        sb = _CountingSb(store)
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, '_assert_student_owned', lambda *a: {}), \
                patch.object(self.teacher, 'get_supabase', lambda: sb), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            self.teacher.delete_student('stu1', teacher={'id': 't1'})
        self.assertEqual([r for r in reads if r[1]], [], reads)
        self.assertEqual([r for r, _ in reads].count('user_hf_credentials'), 1, reads)
        self.assertEqual(api.deleted, [(OWN_MODEL, 'model')])


class AttemptedCountsWhatHuggingFaceWasActuallyAsked(unittest.TestCase):
    """The second return value, fenced on its own.

    `attempted` is the only thing separating „nothing failed" from „erasure
    complete", so a version of it that is always 0 or always len(candidates)
    would re-open the exact overstatement. Both edges are pinned.
    """

    def setUp(self):
        _ensure_stubs()
        from app.routes import teacher
        self.teacher = teacher
        _use_the_real_hub(self)

    def _run(self, store, fail_on=(), broken_registry=False):
        class _Sb(_Supabase):
            def table(self, name):
                if broken_registry and name == 'datasets':
                    raise RuntimeError('PostgREST 503')
                return super().table(name)

        api = _Api(fail_on=fail_on)
        sb = _Sb(store)
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, 'get_supabase', lambda: sb), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            return self.teacher._delete_student_hf_artifacts('stu1')

    def test_nothing_registered_means_zero_attempts(self):
        _, attempted = self._run({'trainings': [], 'datasets': []})
        self.assertEqual(attempted, 0)

    def test_a_deleted_repo_counts_as_one_attempt(self):
        _, attempted = self._run({'trainings': [_t(OWN_MODEL)], 'datasets': []})
        self.assertEqual(attempted, 1)

    def test_a_403_still_counts_as_an_attempt(self):
        """We DID ask HuggingFace — it said no. That is a different claim from
        never asking, and the failure list already carries the refusal."""
        failures, attempted = self._run({'trainings': [_t(OWN_MODEL)], 'datasets': []},
                                        fail_on={OWN_MODEL})
        self.assertEqual(attempted, 1)
        self.assertEqual(len(failures), 1)

    def test_a_missing_token_is_zero_attempts(self):
        with patch.dict('os.environ', {'HF_TOKEN': ''}):
            failures, attempted = self.teacher._delete_student_hf_artifacts('stu1')
        self.assertEqual(attempted, 0)
        self.assertTrue(failures)

    def test_a_broken_registry_attempts_nothing(self):
        """Refused locally; HuggingFace never heard about any of it."""
        store = {'trainings': [_t(f'{ORG}/mdl', 'group/shared-ds')]}
        _, attempted = self._run(store, broken_registry=True)
        self.assertEqual(attempted, 0)

    def test_a_workgroup_shared_dataset_is_NOT_counted_as_attempted(self):
        _, attempted = self._run({'trainings': [],
                                  'datasets': [_d('alice/shared', workgroup='wg1')]})
        self.assertEqual(attempted, 0)

    def test_an_own_account_repo_is_NOT_counted_as_attempted(self):
        _, attempted = self._run({'trainings': [], 'datasets': [_d('alice/a')],
                                  'user_hf_credentials': [_cred('alice')]})
        self.assertEqual(attempted, 0)

    def test_the_caller_hands_its_enumeration_down_unchanged(self):
        """The `enumeration` parameter is what makes enumerate-then-delete
        possible; a version that ignored it would silently re-query after the
        account (and its rows) were gone."""
        api = _Api()
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, 'HfApi', lambda **k: api), \
                patch.object(self.teacher, 'get_supabase',
                             lambda: self.fail('the enumeration was re-queried')):
            failures, attempted = self.teacher._delete_student_hf_artifacts(
                'stu1', ([(f'{ORG}/handed-in', 'model', None)], True))
        self.assertEqual(api.deleted, [(f'{ORG}/handed-in', 'model')])
        self.assertEqual((failures, attempted), ([], 1))

    def test_the_belt_refuses_anything_but_an_organisation_model(self):
        """SA-08: even a handed-in entry the enumeration did not keep never
        reaches `delete_repo` unless it is an organisation MODEL."""
        api = _Api()
        handed = [('alice/x', 'dataset', None), (f'{ORG}/ds', 'dataset', None),
                  ('bob/m', 'model', None)]
        with patch.dict('os.environ', {'HF_TOKEN': 'hf_platform'}), \
                patch.object(self.teacher, 'HfApi', lambda **k: api):
            failures, attempted = self.teacher._delete_student_hf_artifacts(
                'stu1', (handed, True))
        self.assertEqual((api.deleted, attempted), ([], 0))
        self.assertEqual([f['repo_id'] for f in failures], ['alice/x', f'{ORG}/ds', 'bob/m'])


class TheTrainingsForeignKeyNoLongerBlocksAnErasure(unittest.TestCase):
    """Migration 038, fenced as a file-level invariant.

    `public.trainings.user_id` was the ONLY foreign key to `public.users` in
    the schema with no ON DELETE clause (baseline.sql:62), so Postgres defaulted
    it to NO ACTION and a student who had ever started one training could not be
    deleted AT ALL: `auth.admin.delete_user` cascaded `auth.users` ->
    `public.users` and then raised 23503.

    Verified against a real `postgres:16-alpine` on 2026-08-31: constraint name
    `trainings_user_id_fkey`, `confdeltype='a'` before, `'c'` after, DELETE
    blocked before and cascading after. That verification cannot live in this
    suite (no database), so what IS pinned here is that the migration and its
    rollback twin exist and say the right thing — deleting either file turns
    this red.
    """

    MIGRATIONS = Path(__file__).resolve().parents[3] / 'supabase' / 'migrations'
    ROLLBACK = Path(__file__).resolve().parents[3] / 'supabase' / 'rollback'
    CONSTRAINT = 'trainings_user_id_fkey'

    def _forward_files(self):
        return [p for p in sorted(self.MIGRATIONS.glob('*.sql'))
                if p.name != '00000000000000_baseline.sql'
                and self.CONSTRAINT in p.read_text(encoding='utf-8')]

    def test_a_migration_gives_the_constraint_ON_DELETE_CASCADE(self):
        files = self._forward_files()
        self.assertEqual(
            len(files), 1,
            f'expected exactly one migration touching {self.CONSTRAINT}, '
            f'found {[p.name for p in files]}')
        text = files[0].read_text(encoding='utf-8')
        self.assertIn(f'DROP CONSTRAINT {self.CONSTRAINT}', text)
        self.assertRegex(
            text,
            r'ADD CONSTRAINT trainings_user_id_fkey\s+FOREIGN KEY \(user_id\)\s+'
            r'REFERENCES public\.users\(id\) ON DELETE CASCADE')

    def test_the_baseline_is_left_alone(self):
        """The delta is a migration, not an edit to already-applied SQL.

        `baseline.sql` describes what production ALREADY has. "Fixing" the FK
        there would make the repo disagree with the live schema and the new
        constraint would never actually be applied anywhere.
        """
        baseline = (self.MIGRATIONS / '00000000000000_baseline.sql').read_text(
            encoding='utf-8')
        self.assertIn('user_id UUID NOT NULL REFERENCES public.users(id),',
                      baseline)

    def test_the_migration_has_a_rollback_twin(self):
        stem = self._forward_files()[0].stem
        twin = self.ROLLBACK / f'{stem}_rollback.sql'
        self.assertTrue(twin.is_file(), f'no rollback twin at {twin}')
        text = twin.read_text(encoding='utf-8')
        self.assertIn(f'DROP CONSTRAINT {self.CONSTRAINT}', text)
        # It must restore the NO ACTION spelling, i.e. NOT re-add the cascade.
        self.assertNotIn('ON DELETE CASCADE', text)


if __name__ == '__main__':
    unittest.main()
