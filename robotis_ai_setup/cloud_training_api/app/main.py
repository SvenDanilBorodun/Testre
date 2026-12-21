import logging
import os
import pathlib
import re
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import edge as _edge
from app.auth import CodedHTTPException, coded_http_exception_handler
from app.routes.admin import router as admin_router
from app.routes.datasets import router as datasets_router
from app.routes.health import router as health_router
from app.routes.hf_token import router as hf_token_router
from app.routes.inference import router as inference_router
from app.routes.me import router as me_router
from app.routes.pi_tickets import router as pi_tickets_router
from app.routes.policies import router as policies_router
from app.routes.teacher import router as teacher_router
from app.routes.training import router as training_router
from app.routes.training_worker import router as training_worker_router
from app.routes.version import router as version_router
from app.routes.workflows import router as workflows_router
from app.routes.workgroups import router as workgroups_router
from app.services.dataset_sweep import sweep_loop as _dataset_sweep_loop
from app.services.inference_sweep import sweep_loop as _inference_sweep_loop
from app.services.rate_limiter import FailureCounter, RateLimiter
from app.services import jwt_auth as _jwt_auth
from app.services import training_dispatch as _training_dispatch
from app.services.training_sweep import active_sweep_loop as _training_active_sweep_loop
from app.services.training_sweep import sweep_loop as _training_cancel_sweep_loop

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
# Third-party loggers whose INFO and DEBUG lines name what a request touched: httpx logs every request's URL, during
# a student's erasure the student's Hugging Face account and dataset (RV2D-7). Only their warnings reach the log.
QUIET_LOGGERS = ("httpx", "httpcore")
for _quiet in QUIET_LOGGERS:
    logging.getLogger(_quiet).setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


def _api_docs_kwargs() -> dict:
    """FastAPI keyword arguments for the interactive docs and the schema.

    Off unless ``EDUBOTICS_API_DOCS=1``: FastAPI's defaults served /docs,
    /redoc and /openapi.json to anyone on the internet, listing every route,
    the admin and worker ones included. A developer turns them back on locally
    with the variable (``.env`` works, load_dotenv ran above); production
    never sets it.
    """
    if os.environ.get("EDUBOTICS_API_DOCS", "").strip() == "1":
        return {}
    return {"docs_url": None, "redoc_url": None, "openapi_url": None}


app = FastAPI(title="EduBotics Cloud Training API", **_api_docs_kwargs())


def _validate_required_secrets() -> None:
    """Fail-fast at startup if any required env var is missing or empty.

    Without this check, the FastAPI app boots fine and `/health` returns
    200, so Railway marks the deploy as healthy. The first authenticated
    student request then hits a KeyError inside get_supabase() (or the
    Modal SDK rejects our token) → bare 500 with no hint that the deploy
    is missing a secret. This raises at import time so Railway aborts the
    deploy instead — exactly what already happens for ALLOWED_ORIGINS.

    SUPABASE_SERVICE_ROLE_KEY is the privileged key used server-side to
    bypass RLS for admin/teacher operations; SUPABASE_URL is the project
    URL; MODAL_TOKEN_ID + MODAL_TOKEN_SECRET let the Modal SDK dispatch
    training jobs (Modal picks them up automatically via os.environ).
    EDUBOTICS_HF_TOKEN_KEY (migration 042) encrypts every student's own
    Hugging Face token: without it no student can store a token, so recording
    with upload is impossible for the whole fleet. That is an outage, not a
    degraded feature, and it must stop the deploy like the others (owner
    decision S2, 2026-10-04). Every place that imports app.main without the
    Railway variables (CI, the pre-deploy schema probe) sets a dummy key.
    """
    required = (
        "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY",
        "MODAL_TOKEN_ID",
        "MODAL_TOKEN_SECRET",
        "EDUBOTICS_HF_TOKEN_KEY",
    )
    missing = [k for k in required if not os.environ.get(k)]
    if missing:
        raise RuntimeError(
            "Cloud API cannot start — required Railway service variables "
            f"missing or empty: {', '.join(missing)}."
        )


_validate_required_secrets()


def _validate_hf_token_key() -> None:
    """Refuse to boot with a malformed token-encryption key.

    EDUBOTICS_HF_TOKEN_KEY (and the optional rotation key
    EDUBOTICS_HF_TOKEN_KEY_PREVIOUS) must be standard base64 of exactly 32
    bytes. An ABSENT current key already stopped the boot in
    _validate_required_secrets; this check covers a PRESENT but malformed one
    (and a PREVIOUS without a current one), which must stop the deploy rather
    than degrade into "no key". The routes keep their 503 branch for a key that
    is somehow missing at request time. The RuntimeError names the variable
    only, never the value.
    """
    from app.services import hf_credentials

    hf_credentials.load_keys()


_validate_hf_token_key()


def _validate_managed_training() -> None:
    """Managed ACT training (049, spec §3.8): a malformed setting (the ladder,
    TRAINING_SAVE_FREQ / TRAINING_MIRROR_EVERY without TRAINING_E2E=1, a
    `MANAGED_ACT_CAP_S` above the 12 h wall without the Modal rung (with it the
    cap is clamped, owner E43), a `MANAGED_MODAL_RUNG` that is not 0 or 1, an
    undigested trainer image, …) always stops the
    boot; a required variable missing stops it only under
    TRAINING_DISPATCH=managed. Messages name variables, never values."""
    _training_dispatch.validate_boot()


_validate_managed_training()


def _validate_edge_settings() -> tuple[int, str]:
    """API hardening (2026-11-10): ``AUTH_VERIFY_MODE`` must be ``local`` (the
    default: access tokens verified against the project's JWKS) or ``remote``
    (the rollback to Supabase's ``auth.get_user``), ``TRUSTED_PROXY_HOPS``
    an integer 1–5 (default 1), and ``CLIENT_IP_SOURCE`` (2026-11-11) one of
    ``x-real-ip`` (default), ``forwarded-for``, ``forwarded-for-first``
    (app/edge.py). Any malformed one stops the boot; the messages name the
    variable, never the value. Returns the hop count and the address source."""
    _jwt_auth.validate_boot()
    return _edge.trusted_proxy_hops(), _edge.client_ip_source()


_TRUSTED_PROXY_HOPS, _CLIENT_IP_SOURCE = _validate_edge_settings()
logger.info("Client address for rate limits: CLIENT_IP_SOURCE=%s, TRUSTED_PROXY_HOPS=%d",
            _CLIENT_IP_SOURCE, _TRUSTED_PROXY_HOPS)


def _validate_legal_links() -> None:
    """Launch plan step 4 (2026-11-11): LEGAL_IMPRESSUM_URL,
    LEGAL_DATENSCHUTZ_URL and LEGAL_NUTZUNGSBEDINGUNGEN_URL are each empty
    (no link) or an absolute https:// URL; anything else stops the boot, so a
    typo fails the /health gate instead of silently dropping a legally required
    link (app/services/legal_links.py). The message names the variable, never
    the value."""
    from app.services import legal_links

    legal_links.validate_boot()


_validate_legal_links()

# One id per process start, the publish/mirror lease owner (FR-4): uvicorn is
# PID 1 in every Railway container, so a process id would make two instances
# one owner. Defined in training_dispatch (its user), named here.
BOOT_ID = _training_dispatch.BOOT_ID


# A WSL client version, the only kind W6 advertises while the fleet ships from
# release/2.41 (spec C, C4-00).
_WSL_CLIENT_VERSION_RE = re.compile(r"^2\.\d+\.\d+$")


def _version_drift_warning(gui_version: str, in_tree_version: str) -> tuple | None:
    """The drift WARNING's (message, *args), or None.

    Below VERSION 3 the API and the clients ship together, so GUI_VERSION must
    equal the in-tree VERSION. From 3.0.0 on main is the cloud's own line while
    the Windows GUIs and the Pis stay on release/2.41's 2.41.x (spec C, C4-00):
    GUI_VERSION is then right exactly when it is a WSL client version (2.x.y),
    and a 3.x there means someone advertised a cloud-only tag, which has no
    installer and no Pi tarball."""
    major = in_tree_version.split(".", 1)[0]
    if re.fullmatch(r"[0-9]+", major) and int(major) >= 3:
        if _WSL_CLIENT_VERSION_RE.fullmatch(gui_version):
            return None
        return (
            "version drift: GUI_VERSION=%r on Railway is not a WSL client version (2.x.y), and "
            "this API is the cloud line (in-tree VERSION=%r). GUI_VERSION advertises the "
            "release/2.41 clients; W6 sets it to a 2.41.x release only.",
            gui_version,
            in_tree_version,
        )
    if in_tree_version != gui_version:
        return (
            "version drift: GUI_VERSION=%r on Railway but in-tree VERSION=%r. "
            "Update the Railway env var (and gh release asset) to match.",
            gui_version,
            in_tree_version,
        )
    return None


def _warn_optional_secrets() -> None:
    """Log WARNING at boot for env vars that aren't strictly required but
    silently disable specific features when missing, so the operator sees a
    clear log line during the Railway boot rather than discovering the
    misconfiguration later.
    """
    optional_warns = (
        (
            "HF_TOKEN",
            "dataset reconciliation sweep + GDPR Art. 17 cleanup disabled.",
        ),
        # GUI_VERSION / GUI_DOWNLOAD_URL feed /version which the student
        # installer polls on every launch. When missing, the update gate
        # silently disables — existing installs never learn about new
        # releases. These are set by W6 (publish-gui-version.yml), which the
        # owner starts by hand once a release's .exe and Pi tarball have run
        # on a real PC and Pi (launch item E6); a warning here means it never
        # ran against this service (or a manual deploy bypassed it).
        (
            "GUI_VERSION",
            "/version returns version=null — student installs cannot detect updates. "
            "Normally set by W6 (publish-gui-version.yml, run by hand); matches the release's VERSION file.",
        ),
        # GUI_DOWNLOAD_URL is OPTIONAL now: /version derives the GH Release
        # asset URL from GUI_VERSION + GUI_RELEASE_REPO when it's unset. We
        # warn on GUI_RELEASE_REPO instead — without it the derive yields null,
        # and since SA-01 (2026-11-13) an explicit GUI_DOWNLOAD_URL is served
        # only as a release asset of that repository (routes/version.py).
        (
            "GUI_RELEASE_REPO",
            "/version returns download_url=null — set to 'owner/repo' so the "
            "update gate can locate the .exe (GUI_DOWNLOAD_URL is served only as "
            "a release asset of that repository).",
        ),
    )
    for key, msg in optional_warns:
        if not os.environ.get(key):
            logger.warning("env var %s not set — %s", key, msg)

    # Drift guard: GUI_VERSION (Railway env) vs VERSION file (in-tree).
    # Rule §6 calls out the 4-place agreement (VERSION file, installer
    # .iss, gui constants, Railway env). The first three are caught by
    # `git grep` at PR time; the Railway env can only be checked at
    # boot. A mismatch means existing student installs poll /version,
    # see a stale version string, and either never update or update to
    # an installer URL that 404s. Log at WARNING — don't refuse boot;
    # a maintainer rolling out a hotfix may legitimately update Railway
    # before pushing the file change. From in-tree VERSION 3.0.0 on (the
    # cloud line, spec C, C4-00) the rule is _version_drift_warning's.
    gui_version_env = os.environ.get("GUI_VERSION")
    if gui_version_env:
        here = pathlib.Path(__file__).resolve()
        # Build candidates LAZILY — in production the file resolves to
        # /app/app/main.py whose .parents has only 3 entries (parents[3]
        # would raise IndexError, crashing module import BEFORE uvicorn
        # binds, which kills every deploy with "1/1 replicas never became
        # healthy"). Use a helper that returns None for missing indices
        # and filter them out before joining the VERSION segment.
        def _safe_parent(p: pathlib.Path, n: int) -> pathlib.Path | None:
            try:
                return p.parents[n]
            except IndexError:
                return None

        version_candidates: list[pathlib.Path] = [
            pathlib.Path("/app/VERSION"),  # image root (production layout)
        ]
        for n in (4, 3, 2):  # 4=repo root w/ extra nesting, 3=repo root, 2=cloud_training_api
            parent = _safe_parent(here, n)
            if parent is not None:
                version_candidates.append(parent / "VERSION")
        in_tree_version: str | None = None
        for path in version_candidates:
            try:
                if path.is_file():
                    in_tree_version = path.read_text(encoding="utf-8").strip()
                    break
            except OSError:
                continue
        drift = _version_drift_warning(gui_version_env, in_tree_version) if in_tree_version else None
        if drift:
            logger.warning(*drift)


_warn_optional_secrets()


def _sanitize_probe_error(target: str, exc: Exception) -> RuntimeError:
    """Wrap a schema-probe failure without leaking the service-role key.

    Why this exists: supabase-py builds on httpx/postgrest-py. When a
    request fails, those libraries can chain the original Request /
    Response objects into the exception (`exc.__cause__`,
    `exc.response.request.headers`, or str(exc) embedding the request).
    The `Authorization: Bearer <SUPABASE_SERVICE_ROLE_KEY>` header we
    set in services/supabase_client.py would then surface in the
    Railway/Actions stderr log when boot fails — a service-role key in
    public CI logs is an immediate-rotation incident.

    Two protections:
      1. We construct a NEW RuntimeError WITHOUT `raise ... from exc`,
         so the original exception chain (which may hold the request
         object and its headers) is dropped before Python prints the
         traceback.
      2. We log the original str(exc) at ERROR level with a regex scrub
         that replaces any `Bearer <token>` substring — so a maintainer
         debugging a real PGRST/network error still gets the cause,
         minus the secret.
    """
    exc_class = type(exc).__name__
    scrubbed = re.sub(r"Bearer\s+[A-Za-z0-9._\-]+", "Bearer <REDACTED>", str(exc))
    # Also scrub `apikey: ...` headers if the SDK ever echoes them.
    scrubbed = re.sub(
        r"(apikey|api[-_]key)\s*[:=]\s*[A-Za-z0-9._\-]+",
        r"\1=<REDACTED>",
        scrubbed,
        flags=re.IGNORECASE,
    )
    logger.error(
        "Schema probe failure for %s — %s: %s",
        target, exc_class, scrubbed,
    )
    return RuntimeError(
        f"Schema probe failed for {target}: {exc_class} "
        "(details suppressed for secret safety — see ERROR log above)"
    )


def _validate_required_schema() -> None:
    """Fail-fast at startup if any required Supabase schema object is missing.

    Catches a class of regression that bit us once already: a migration
    file lands in `robotis_ai_setup/supabase/` but the live database is
    behind (migration applied via SQL Editor with an earlier file
    content, or never applied at all). The Cloud API then boots, /health
    returns 200, and the first workflow PATCH that triggers the
    snapshot_workflow_version trigger gets a bare 500 with no signal
    that the DB is the cause.
    By probing every schema object the code depends on at startup, the
    Railway deploy aborts with a named cause instead.
    Skip via EDUBOTICS_SKIP_SCHEMA_CHECK=1 (unit-test escape hatch).
    """
    if os.environ.get("EDUBOTICS_SKIP_SCHEMA_CHECK") == "1":
        return
    from app.services.supabase_client import get_supabase

    sb = get_supabase()
    # 1) Tables referenced from Python (.table('X').select/insert).
    #    `select('id').limit(0)` proves the table is reachable without
    #    actually reading rows.
    required_tables = (
        "users",
        "trainings",
        "classrooms",
        "workgroups",
        "workgroup_memberships",
        "workflows",
        "workflow_versions",  # 015
        "workflow_trajectories",  # 034 — Roboter Studio Batch-2b replay trajectories
        "edu6_arm_records",  # 036 — Feetech vendor-bench servo calibration records (name kept)
        "tutorial_progress",  # 016
        "datasets",
        "progress_entries",
        "workflow_submissions",  # 040 — Roboter Studio „Abgeben" snapshots
        "user_hf_credentials",  # 042 — a student's own HF token, AES-GCM encrypted
        "inference_sessions",  # 048 — Cloud-Inferenz sessions (service-role only)
        "training_attempts",  # 049 — managed training: one row per placement (service-role only)
        "training_checkpoints",  # 049 — managed training: one row per uploaded checkpoint
        "training_kept_checkpoints",  # 050 — the 7-day continuable kept checkpoint (service-role only)
        # 052 — the training-hour ledger (service-role SELECT only; every write is a
        # SECURITY DEFINER function): the accounts cache, the append-only ledger, the
        # erasable admin reasons and the refused starts.
        "credit_accounts",
        "credit_ledger",
        "credit_reasons",
        "training_start_refusals",
    )
    missing_tables: list[str] = []
    for table in required_tables:
        try:
            sb.table(table).select("*").limit(0).execute()
        except Exception as exc:  # supabase-py wraps PostgREST errors as APIError
            # PostgREST returns code PGRST205 ("Could not find the table")
            # when the relation is absent. Other failures (network, RLS)
            # are not what we're guarding against here, so re-raise.
            msg = str(exc)
            if "PGRST205" in msg or "Could not find the table" in msg or (
                "does not exist" in msg.lower() and table in msg
            ):
                missing_tables.append(table)
            else:
                raise _sanitize_probe_error(f"table {table}", exc) from None
    # Audit A3: probe specific columns the routes read/write that a
    # partial migration could leave absent even when the table exists.
    required_columns: tuple[tuple[str, str], ...] = (
        # Migration 030 — the HF-identity anchor read by auth.get_user_profile,
        # GET /me, POST /datasets/sync, and the rewritten dataset_sweep.
        # A deploy that lands the new code before the ALTER TABLE would 500 on
        # every profile read; fail the deploy fast instead.
        ("users", "hf_username"),
        # Migration 023 — trainings cancel-sweep columns (Fix #3 of the
        # 2026-05 audit). The status CHECK constraint expansion can't be
        # probed via PostgREST, but the new columns can.
        ("trainings", "cancel_attempted_at, cancel_attempts"),
        # 028: full-log pointer written by the extended
        # update_training_progress RPC on terminal transitions.
        ("trainings", "log_url"),
        # 029: compact inference run records (teacher read; the session sweep
        # writes the Cloud-Inferenz rows, old classroom-Jetson rows stay).
        ("inference_runs", "id, student_user_id, policy_repo, exit_reason"),
        # Migration 033 — Roboter Studio Phase-3 Sim-Szene. WorkflowResponse
        # round-trips this column on every read; routes/workflows.py writes it
        # on create/update/clone. A deploy that lands the new code before the
        # ALTER TABLE would 500 on the sim write — fail the deploy fast (golden
        # order: W1 migration → W2 cloud-API).
        ("workflows", "sim_scene"),
        # Migration 035 — the arm-family tag on recorded trajectories. Every
        # trajectory SELECT list + the insert now name this column; a deploy
        # landing the code before the ALTER TABLE would 500 the whole
        # record/replay surface.
        ("workflow_trajectories", "robot_profile"),
        # Migration 040 — Roboter Studio code programs. WorkflowResponse
        # round-trips the two code columns on every read; create/clone insert
        # them; the version trigger snapshots them; POST .../submit copies
        # them into workflow_submissions. A deploy landing the code before the
        # migration would 500 the first code save — fail the deploy fast.
        ("workflows", "code_files, code_language"),
        ("workflow_versions", "code_files, code_language"),
        ("workflow_submissions",
         "id, student_user_id, workflow_id, classroom_id, code_language, submitted_at"),
        # Migration 042 — the encrypted per-student HF token. routes/hf_token.py
        # selects exactly these columns; a deploy landing the code before the
        # migration would 500 every /me/hf-token call — fail the deploy fast.
        ("user_hf_credentials",
         "user_id, token_ciphertext, token_fp, token_hint, hf_username, token_role, validated_at"),
        # Migration 048 — Cloud-Inferenz. routes/inference.py and the session
        # sweep read and write these columns; the teacher's run list selects
        # inference_runs.backend. A deploy landing the code before the
        # migration would 500 every /inference call — fail the deploy fast.
        ("inference_sessions",
         "id, user_id, training_id, model_repo, model_revision, status, token_hash, "
         "modal_session_id, edge_token_enc, edge_terminated_at, session_s, reserve_until, "
         "connected_at, max_end_at, ended_at, end_reason, active_seconds, run_logged_at"),
        ("inference_runs", "backend"),
        # Migration 049 — managed ACT training. routes/training.py,
        # routes/training_worker.py and training_dispatch read and write these
        # columns; a deploy landing the code before the migration would 500
        # every managed start and every worker call — fail the deploy fast.
        ("trainings", "managed, current_attempt, train_seconds_used, status_note, step_advanced_at, "
         "dataset_fps, unplaced_since"),
        ("training_attempts",
         "training_id, attempt_no, backend, cloud_ref, gpu_type, data_center, cuda_version, cost_per_hr, "
         "state, created_at, started_at, first_heartbeat_at, ended_at, end_reason, resume_from_step, "
         "resume_from_attempt, allowed_dcs, publish_claimed_at, publish_owner, publish_first_at, publish_tries"),
        ("training_checkpoints",
         "training_id, attempt_no, step, state, manifest, created_at, ready_at, mirrored_at, mirror_tries, "
         "refused_reason, refused_by, crash_attempts, mirror_claimed_at, mirror_owner, "
         # 052 (R3-2): the attempts whose intact train_config complaint was counted
         "config_complaints"),
        # Migration 050 — the capped publish + „Fortsetzen": routes/training.py,
        # routes/training_worker.py and training_dispatch read/write these.
        ("trainings", "capped_step, continuable_until, continued_from"),
        ("training_kept_checkpoints",
         "training_id, step, manifest, state, kept_at, expires_at, refused_reason, bad_attempts"),
        # Migration 052 — the training-hour ledger: the routes, training_dispatch and the
        # stop path read these columns and tables; a deploy landing the code before the
        # migration would 500 every start, quota, history and summary — fail it fast.
        ("trainings", "credit_scheme, reserved_hours, charged_hours, settled_at, idempotency_key, "
         "stop_requested_at, stop_requested_by_role, lost_seconds, lost_reasons, charge_waiver"),
        ("credit_accounts", "kind, owner_id, parent_teacher_id, free, reserved, spent, member_hour_limit, "
         "closed_at, created_at"),
        ("credit_ledger", "id, at, kind, hours, from_kind, from_id, from_bucket, to_kind, to_id, to_bucket, "
         "training_id, member_id, actor_id, actor_role, request_id, reason_id, meta"),
        ("credit_reasons", "id, text, subject_kind, subject_id, created_at"),
        ("training_start_refusals", "id, at, user_id, role, request_kind, code, model_type"),
    )
    for table, cols in required_columns:
        try:
            sb.table(table).select(cols).limit(0).execute()
        except Exception as exc:
            msg = str(exc)
            if "PGRST204" in msg or (
                "column" in msg.lower() and "does not exist" in msg.lower()
            ):
                missing_tables.append(f"{table}.{cols}")
            else:
                raise _sanitize_probe_error(
                    f"columns {table}.{cols}", exc
                ) from None
    # 2) RPCs the code calls directly. Probe with the actual argument
    #    shape; any "user not found" / "no rows" response proves the
    #    RPC exists. We fail on PostgREST's PGRST202 (function not found
    #    in the schema cache) AND, since 052 (review B1), on 42501 /
    #    „permission denied": a function the service role cannot execute
    #    is as useless as a missing one (an INVOKER caller of a revoked
    #    internal helper answers exactly that), and it used to read as
    #    „exists" and pass the deploy gate.
    #
    #    Probes are scoped to RPCs that take a single p_*_id UUID arg
    #    so the probe shape is uniform. RPCs with complex required
    #    args (start_training_safe, adjust_student_credits, etc.) are
    #    NOT probed because PostgREST resolves functions by argument
    #    signature: `rpc('start_training_safe', {})` legitimately
    #    returns "function does not exist" for the zero-arg overload,
    #    which is indistinguishable from the function being absent.
    #    Those RPCs are covered by table-existence: if the migration
    #    that added them ran, the tables they touch exist.
    dummy = "00000000-0000-0000-0000-000000000000"
    required_rpcs = (
        # 052 dropped the four pre-052 credit RPCs from the probe (get_remaining_credits,
        # get_teacher_credit_summary, adjust_student_credits, adjust_workgroup_credits):
        # the code calls none of them. PostgREST resolves on (name, arg-name set), so
        # every probe names exactly the function's parameters (test_schema_probe_052.py).
        ("start_training_safe", {
            "p_user_id": dummy,
            "p_dataset_name": "_probe",
            "p_model_name": "_probe",
            "p_model_type": "act",
            "p_training_params": {},
            "p_total_steps": 0,
            "p_worker_token": dummy,
            # 049: the eighth argument; a database without 049 answers PGRST202.
            "p_managed": False,
            # 052: the reservation's key and ceiling; a database without 052 answers
            # PGRST202, the dummy user P0002 (the first statement locks the users row).
            "p_idempotency_key": None,
            "p_max_hours": 3,
        }),
        # Migration 018 — the SECURITY DEFINER wrappers that set
        # app.user_id GUC inside the transaction so the
        # workflow_versions trigger writes `saved_by` correctly.
        # routes/workflows.py:277 calls update_workflow_blockly on
        # every PATCH that changes blockly_json; :433 calls
        # restore_workflow_version on POST .../versions/{id}/restore.
        # Without these probes, a Railway deploy of the workflows
        # routes against a DB missing migration 018 passes /health
        # and 500s on first student save (c56c012 class).
        ("update_workflow_blockly", {
            "p_workflow_id": dummy,
            "p_user_id": dummy,
            "p_blockly_json": {},
            "p_name": None,
            "p_description": None,
        }),
        ("restore_workflow_version", {
            "p_workflow_id": dummy,
            "p_version_id": dummy,
            "p_user_id": dummy,
        }),
        # Migration 026 — atomic register_dataset upsert + HF-author
        # anchor check. Without this RPC, /datasets POST 500s on the
        # supabase-py rpc('register_dataset_safe') call (PGRST202).
        # Probe with a non-existent UUID; the RPC's first action is
        # SELECT id FROM users FOR UPDATE which raises P0002 ("Benutzer
        # nicht gefunden") for any unknown user — that proves the
        # function is registered without requiring a real row.
        ("register_dataset_safe", {
            "p_user_id": dummy,
            "p_hf_repo_id": "_probe/_probe",
            "p_hf_author": "_probe",
            "p_workgroup_id": None,
            "p_name": "_probe",
            "p_description": "",
            "p_episode_count": None,
            "p_total_frames": None,
            "p_fps": None,
            "p_robot_type": None,
        }),
        # Migration 040 — the SECURITY DEFINER code writer (owner-only, sets
        # the app.user_id GUC so the version trigger stamps saved_by) that
        # PATCH /workflows/{id} routes a code_files change through. Migration
        # 041 gave it a fifth argument, p_blockly_json (a code program's
        # Ziele), and the route always sends it: the probe names it too, so a
        # database without 041 answers PGRST202 and the deploy aborts. The
        # dummy ids answer P0002 („nicht gefunden"), which proves the RPC
        # exists.
        ("update_workflow_code", {
            "p_workflow_id": dummy,
            "p_user_id": dummy,
            "p_code_files": {},
            "p_code_language": "python",
            "p_blockly_json": None,
        }),
        # Migration 042 — the SECURITY DEFINER writer behind PUT and POST
        # /verify on /me/hf-token. Its first action is SELECT ... FROM users
        # FOR UPDATE, which raises P0002 for the dummy id BEFORE any write, so
        # the probe proves the shape exists without touching a row. Migration
        # 045 gave it a seventh argument, p_expected_fp (the atomic verify), and
        # the route always sends it: the probe names it too, so a database
        # without 045 answers PGRST202 and the deploy aborts.
        ("store_user_hf_credential", {
            "p_user_id": dummy,
            "p_ciphertext": "_probe",
            "p_fp": "_probe",
            "p_hint": "_probe",
            "p_hf_username": "_probe",
            "p_role": "_probe",
            "p_expected_fp": None,
        }),
        # Migration 048 — Cloud-Inferenz. Every call names exactly the §4.2
        # argument set (PostgREST resolves on name + argument names) and writes
        # nothing: the dummy ids answer P0002 / `missing` / `invalid` / false
        # before any write, and the sweep runs as it would anyway. The four anon
        # RPCs are what the Modal app calls; probing them here catches a
        # database without 048 before a robot does.
        ("create_inference_session_safe", {
            "p_user_id": dummy,
            "p_training_id": None,
            "p_model_repo": "_probe",
            "p_model_revision": "_probe",
            "p_policy_type": "act",
            "p_token_hash": "_probe",
            "p_max_session_s": 60,
            "p_daily_cap_s": 60,
            "p_global_cap": 1,
            "p_reserve_s": 60,
        }),
        ("attach_inference_edge", {
            "p_session_id": dummy,
            "p_modal_session_id": "sd-probe",
            "p_edge_token_enc": "e1.00000000." + "A" * 24,
        }),
        ("arm_inference_session", {"p_session_id": dummy, "p_user_id": dummy, "p_token_hash": "0" * 64}),
        ("end_inference_session", {"p_session_id": dummy, "p_user_id": dummy, "p_reason": "user_stop"}),
        ("heartbeat_inference_session_client", {"p_session_id": dummy, "p_user_id": dummy}),
        ("inference_usage", {"p_user_id": dummy, "p_daily_cap_s": 60}),
        ("sweep_inference_sessions", {}),
        ("inference_edges_due", {"p_min_age_s": 3600, "p_limit": 1}),
        ("mark_inference_edge_terminated", {"p_session_id": dummy}),
        ("inference_session_peek", {"p_token": "_probe", "p_modal_session_id": "_probe"}),
        ("inference_session_connect", {
            "p_token": "_probe", "p_modal_session_id": "_probe", "p_conn_id": "_probe",
        }),
        ("inference_session_heartbeat", {
            "p_token": "_probe", "p_modal_session_id": "_probe", "p_conn_id": "_probe", "p_stats": None,
        }),
        ("inference_session_end", {
            "p_token": "_probe", "p_modal_session_id": "_probe", "p_conn_id": "_probe",
            "p_reason": "robot_stop", "p_stats": None,
        }),
        # Migration 049 — managed training's ten compare-and-set functions.
        # Training id 0 never exists: each answers P0002, P0049 or false and
        # writes nothing (proven through PostgREST, spec §3.1).
        ("claim_training_attempt", {"p_training_id": 0, "p_expected_attempt": 0}),
        ("attach_training_attempt", {"p_training_id": 0, "p_attempt": 1, "p_backend": "modal", "p_cloud_ref": "_probe"}),
        ("release_training_attempt", {"p_training_id": 0, "p_attempt": 1, "p_note": None}),
        ("requeue_training", {"p_training_id": 0, "p_attempt": 1, "p_reason": "_probe", "p_note": None, "p_resume_step": None, "p_train_seconds": 0}),
        ("end_training_attempt", {"p_training_id": 0, "p_attempt": 1, "p_reason": "_probe", "p_note": None, "p_train_seconds": 0}),
        # 050 widened finish_training to 8 arguments (p_note/p_final_step/
        # p_continuable_until, all DEFAULT NULL); probe all eight so a database
        # without 050 fails its own /health (the 5-named-arg call still resolves).
        # 052 added the ninth, p_charge_waiver (a confirmed S19 charges 0).
        ("finish_training", {"p_training_id": 0, "p_attempt": 1, "p_status": "failed", "p_message": None,
                             "p_log_url": None, "p_note": None, "p_final_step": None, "p_continuable_until": None,
                             "p_charge_waiver": None}),
        # 052 re-created it with p_actor_role (the first stop request's role).
        ("cancel_request_training", {"p_training_id": 0, "p_user_id": dummy, "p_actor_role": None}),
        ("complete_cancel_training", {"p_training_id": 0, "p_final": "canceled", "p_message": None}),
        ("claim_training_publish", {"p_training_id": 0, "p_attempt": 1, "p_lease_s": 900, "p_owner": "_probe"}),
        ("claim_checkpoint_mirror", {"p_training_id": 0, "p_attempt": 1, "p_step": 1, "p_lease_s": 900, "p_owner": "_probe"}),
        # 052 fix round 2 (V3-M1): ckpt-done's ready write under the row lock; training 0
        # answers false and writes nothing.
        ("mark_checkpoint_ready", {"p_training_id": 0, "p_attempt": 1, "p_step": 1}),
        # Migration 050 — the capped publish + continuation. Training id 0 never
        # exists: cap answers P0049, start_continuation_safe P0002; both write nothing.
        ("cap_training_attempt", {"p_training_id": 0, "p_attempt": 1, "p_step": 1, "p_reason": "capped",
                                  "p_note": None, "p_train_seconds": 0}),
        # 052: the continuation is a new reservation, capped like a start.
        ("start_continuation_safe", {"p_user_id": dummy, "p_parent_id": 0, "p_note": None, "p_max_hours": 3}),
        # Migration 052 — the training-hour ledger's thirteen callable functions. Each
        # answers its P-code (P0002 / P0066 / P0067) or an empty result for the dummy ids
        # and writes nothing (proven through PostgREST, spec §12.1).
        ("credit_quota", {"p_user_id": dummy, "p_max_hours": 3}),
        ("credit_admin_grant", {"p_admin_id": dummy, "p_teacher_id": dummy, "p_hours": 1, "p_reason": None,
                                "p_request_id": None}),
        ("credit_admin_revoke", {"p_admin_id": dummy, "p_teacher_id": dummy, "p_hours": 1, "p_reason": None,
                                 "p_request_id": None}),
        ("credit_assign", {"p_teacher_id": dummy, "p_target_kind": "student", "p_target_id": dummy, "p_hours": 1,
                           "p_request_id": None}),
        ("credit_reclaim", {"p_teacher_id": dummy, "p_target_kind": "student", "p_target_id": dummy, "p_hours": 1,
                            "p_request_id": None}),
        ("credit_set_member_limit", {"p_teacher_id": dummy, "p_group_id": dummy, "p_hours": None}),
        ("credit_teacher_summary", {"p_teacher_id": dummy}),
        ("credit_history", {"p_scope": "student", "p_id": dummy, "p_before": None, "p_limit": 1}),
        ("stop_training", {"p_training_id": 0, "p_user_id": dummy, "p_actor_id": dummy, "p_actor_role": "student",
                           "p_note": None}),
        ("record_training_refusal", {"p_user_id": dummy, "p_request_kind": "start", "p_code": "no_hours",
                                     "p_model_type": None}),
        ("credit_reconcile", {}),
        ("credit_admin_compensate", {"p_admin_id": dummy, "p_target_kind": "student", "p_target_id": dummy,
                                     "p_hours": 1, "p_reason": "_probe", "p_training_id": None,
                                     "p_request_id": None}),
        ("credit_erase_reason", {"p_admin_id": dummy, "p_reason_id": 0}),
    )
    missing_rpcs: list[str] = []
    denied_rpcs: list[str] = []
    for name, args in required_rpcs:
        verdict = _probe_rpc_verdict(sb, name, args)
        if verdict == "missing":
            missing_rpcs.append(name)
        elif verdict == "denied":
            denied_rpcs.append(name)
    if missing_tables or missing_rpcs or denied_rpcs:
        details = []
        if missing_tables:
            details.append(f"tables: {', '.join(missing_tables)}")
        if missing_rpcs:
            details.append(f"RPCs: {', '.join(missing_rpcs)}")
        if denied_rpcs:
            details.append(f"RPCs the service role cannot execute (42501): {', '.join(denied_rpcs)}")
        raise RuntimeError(
            "Cloud API cannot start — Supabase schema is behind the deployed "
            f"code. Missing {' and '.join(details)}. Apply the on-disk "
            "migrations under robotis_ai_setup/supabase/ to the live "
            "database and redeploy. Override with "
            "EDUBOTICS_SKIP_SCHEMA_CHECK=1 only for local unit-test runs."
        )


def _probe_rpc_verdict(sb, name: str, args: dict) -> str:
    """One schema-probe call: 'missing' (PostgREST PGRST202, or „function … does not
    exist" — we probe with the right signature, so only an absent function answers it),
    'denied' (42501 / „permission denied", review B1: an RPC the service role cannot
    execute stops the boot like a missing one), else 'ok' (P0001 token mismatch, P0002
    not found, P0049, P0066, P0067 and every other answer prove it exists and runs)."""
    try:
        sb.rpc(name, args).execute()
    except Exception as exc:
        msg = str(exc)
        if "PGRST202" in msg or ("function" in msg.lower() and "does not exist" in msg.lower()):
            return "missing"
        code = getattr(exc, "code", None)
        if code == "42501" or "42501" in msg or "permission denied" in msg.lower():
            return "denied"
    return "ok"


def _parse_and_validate_origins() -> list[str]:
    """Parse ALLOWED_ORIGINS and refuse to start with dangerous values.

    Three classes of mistake we've seen in real deployments and want to
    catch at startup rather than in production: (1) a literal `*` with
    `allow_credentials=True` (browsers reject the combo, but FastAPI
    doesn't — confusing silent failures), (2) a typo like
    `https://*.vercel.app` which CORSMiddleware treats as a literal
    string and silently blocks every origin, and (3) URLs without a
    scheme that parse as if the whole string were a path.
    """
    raw = os.environ.get("ALLOWED_ORIGINS", "http://localhost")
    origins: list[str] = []
    for part in raw.split(","):
        origin = part.strip()
        if not origin:
            continue
        if origin == "*":
            raise RuntimeError(
                "ALLOWED_ORIGINS='*' is incompatible with allow_credentials=True. "
                "List explicit origins instead."
            )
        if "*" in origin:
            raise RuntimeError(
                f"ALLOWED_ORIGINS entry {origin!r} contains a wildcard. "
                "CORSMiddleware treats this as a literal string and will "
                "block every real origin. Use explicit URLs."
            )
        parsed = urlparse(origin)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise RuntimeError(
                f"ALLOWED_ORIGINS entry {origin!r} is not a valid absolute URL "
                f"(expected http[s]://host[:port])."
            )
        origins.append(origin)
    if not origins:
        raise RuntimeError("ALLOWED_ORIGINS is empty.")
    return origins


allowed_origins = _parse_and_validate_origins()
logger.info("CORS allowed origins: %s", allowed_origins)

# ─── The edge: rate limits, body limits, failed-authentication cap ──────
# The middleware classes live in app/edge.py (testable without every router);
# the tables stay literals HERE because several tests read them from this file.
# State lives in-process, so this only behaves correctly at
# uvicorn --workers 1 (Railway default). If we ever scale out, swap to
# Redis-backed slowapi.
_rate_limiter = RateLimiter()
_auth_failures = FailureCounter()

# (method, path prefix, limit, window seconds). Method "*" matches any.
# Method-aware so each verb under one prefix gets its own budget: POST
# /workflows (creation, clone, restore, trajectory upload) is held at
# 10/min, PATCH /workflows (explicit saves + recording renames) at 30/min.
# The Blockly editor's debounced autosave is local IndexedDB and never
# reaches this API.
_RATE_LIMIT_RULES: list[tuple[str, str, int, float]] = [
    ("*", "/trainings/start", 10, 60.0),
    ("*", "/trainings/cancel", 20, 60.0),
    ("*", "/trainings/continue", 10, 60.0),
    # 049 — the managed-training worker API (/trainings/worker/{id}/{attempt}/
    # {action}). Per worker TOKEN (the /trainings/ prefix is per-user keyed and
    # the worker authenticates with Bearer <worker_token>): start + an upload
    # pair per checkpoint every 15 s + finish fit easily.
    ("POST", "/trainings/worker", 120, 60.0),
    ("POST", "/workflows", 10, 60.0),
    # Recording renames + explicit workflow saves; per-user keyed via the
    # `/workflows` prefix. Autosave is local IndexedDB and never PATCHes.
    ("PATCH", "/workflows", 30, 60.0),
    # Teacher classroom + template creation. Audit §2.1: the v1 ship
    # left teacher template POST unrate-limited, leaving a DOS hole
    # next to the student-side guarded path. The prefix covers both
    # "POST /teacher/classrooms" (new classroom) and
    # "POST /teacher/classrooms/{id}/workflow-templates" — both are
    # legitimately bursty when a teacher is setting up a classroom but
    # 10/min is plenty. Also covers
    # "POST /teacher/classrooms/{id}/workgroups" (new workgroup).
    ("POST", "/teacher/classrooms", 10, 60.0),
    # Workgroup detail-level POSTs: members + credit adjustments. A
    # teacher legitimately bursts a few member-adds back-to-back when
    # setting up a group but 20/min is comfortable.
    ("POST", "/teacher/workgroups", 20, 60.0),
    # 052 — hour assign/reclaim, „Training stoppen" and password resets under
    # /teacher/students. After the reset (D9) every teacher re-assigns hours to
    # every student, one POST each: 60/min per teacher (per-user keyed below)
    # covers a class of 30 twice. Not appended last on purpose (review 3 m2:
    # the middleware sorts by prefix length, the position changes nothing, and
    # test_inference_routes.py pins the literal's last two entries).
    ("POST", "/teacher/students", 60, 60.0),
    # Datasets registry: students POST after every recording upload —
    # 20/min is more than enough for any classroom while stopping a
    # broken recording loop from spamming.
    ("POST", "/datasets", 20, 60.0),
    # Tutorial progress upsert — a Blockly editor that auto-saves on
    # every step transition can burst a few requests per minute per
    # student; 30/60s easily absorbs that while stopping a runaway
    # loop from spamming the row's history.
    ("PATCH", "/me/tutorial-progress", 30, 60.0),
    # GDPR export — large response (full per-user JSON bundle), no
    # reason to allow more than a couple per hour.
    ("GET", "/me/export", 3, 3600.0),
    # Per-student Hugging Face token (042). Method-pinned so each verb has its
    # own budget: /reveal is what the Startseite calls on every login and
    # rosbridge reconnect; PUT and /verify call the Hub, so they are the
    # tightest. Per-user keyed (_PER_USER_RATE_LIMIT_PREFIXES): a classroom
    # shares one NAT IP.
    ("GET", "/me/hf-token", 60, 60.0),
    ("PUT", "/me/hf-token", 6, 60.0),
    ("DELETE", "/me/hf-token", 10, 60.0),
    ("POST", "/me/hf-token/reveal", 20, 60.0),
    ("POST", "/me/hf-token/verify", 6, 60.0),
    # Daten 2.0 (spec §E6): the SPA asks once per session; per-user keyed
    # (_PER_USER_RATE_LIMIT_PREFIXES) because a classroom shares one NAT IP.
    ("GET", "/me/group-members", 30, 60.0),
    # The Orange Pi's one-time login tickets (SA-06, 2026-11-13). Minting is
    # per user (_PER_USER_RATE_LIMIT_PREFIXES): the SPA mints at each exchange
    # (≈ every 9 min, on a token refresh, after a 401). Redeeming is per client
    # address — the Pi agents of a whole school share ONE NAT address towards
    # the cloud, so it is generous; a ticket is 256 random bits and cannot be
    # guessed at any rate. Inserted before the 048 rules (test_inference_routes
    # pins them as the table's last two).
    ("POST", "/pi/tickets", 30, 60.0),
    ("POST", "/pi/tickets/redeem", 600, 60.0),
    # Cloud-Inferenz (048). Reserve, arm, the 15 s heartbeat and end share the
    # POST budget: ≤ 6/min in normal use, and a student clicking through ten
    # models in a minute stays under 30 (R-16). Per-user keyed
    # (_PER_USER_RATE_LIMIT_PREFIXES): a classroom shares one NAT IP.
    ("POST", "/inference/sessions", 30, 60.0),
    ("GET", "/inference/usage", 30, 60.0),
]

# Sort rules longest-prefix-first so a more-specific prefix always wins
# over a broader one for the same verb. Without
# this, a newly-added narrow rule listed AFTER a broad rule in the
# literal becomes dead code on the first-match-wins middleware path.
# Done in code so future additions can't regress by accidental ordering.
_RATE_LIMIT_RULES.sort(key=lambda rule: len(rule[1]), reverse=True)


# Every IP-keyed bucket (and the failed-authentication cap) keys on
# app/edge.py::client_ip, chosen by CLIENT_IP_SOURCE: by default the X-Real-IP
# header Railway's edge writes (2026-11-11: the right-most X-Forwarded-For entry
# turned out to be the edge server's own, per-connection address on Railway),
# falling back to the TRUSTED_PROXY_HOPS-th X-Forwarded-For entry from the RIGHT.
#
# Routes that rate-limit per AUTHENTICATED USER rather than per IP. Since the
# API hardening (2026-11-10) the key is the VERIFIED `sub` of the access token
# (app/edge.py::rate_limit_key: the cached signing keys only, never a fetch), so
# a forged token can neither claim another user's bucket nor get a fresh bucket
# per rotation: an unverifiable bearer falls back to the client address. A UUID
# worker token on /trainings/worker keeps its hashed key; under
# AUTH_VERIFY_MODE=remote the old hashed-token key comes back.
#
# /trainings/ (covers the rate-limited /trainings/start + /trainings/cancel
# rules) is per-user because IP keying meant 30 students behind one school NAT
# shared the 10/min start bucket — the 11th student got a spurious 429 even
# though nobody individually exceeded the limit.
#
# /workflows (no trailing slash so it covers the bare `POST /workflows`
# create path AS WELL AS `POST /workflows/{id}/{clone,versions/.../restore,
# trajectories,submit}`) is per-user for the identical NAT reason: the single
# ("POST", "/workflows", 10, 60.0) rule matches by prefix, so every workflow
# POST shares one bucket. Every /workflows route requires
# Depends(get_current_user), so a token is always present.
#
# /me/hf-token (042), /me/group-members (Daten 2.0) and /inference/ (048) are
# per-user for the same NAT reason: every route under them requires
# Depends(get_current_profile).
#
# /teacher/ and /admin/ (052, review m9) likewise: every route requires
# get_current_teacher / get_current_admin. Several teachers behind one school
# NAT must not share one bucket when they re-assign hours after the reset; this
# also keys the existing POST /teacher/classrooms and /teacher/workgroups rules
# per teacher, which is what those limits meant anyway.
#
# /datasets, /me/tutorial-progress and /me/export joined on 2026-11-15: since
# the per-address limits count the real client (X-Real-IP, #55), a class
# uploading recordings or stepping through a Lernpfad together shared ONE bucket
# per school NAT (20/min registrations, 30/min progress saves, 3/h exports for
# the whole school). Keyed by the verified subject they mean what they say.
_PER_USER_RATE_LIMIT_PREFIXES = (
    "/trainings/", "/workflows", "/me/hf-token", "/me/group-members", "/inference/",
    "/teacher/", "/admin/", "/pi/tickets",
    "/datasets", "/me/tutorial-progress", "/me/export",
)


# Audit A2: hard upper bound on workflow-write request bodies.
# validate_blockly_json's 256 KB cap fires AFTER json.dumps has already
# materialised the entire payload — useless as a DoS guard. Reject at the
# Content-Length header level for the affected paths so an attacker can't
# force a multi-MB allocation. Give 50% headroom over the validator cap
# so an oversized-but-legitimate payload still gets the German 413 from
# the validator (which includes the limit in the message) rather than
# the generic middleware 413. Every OTHER route is capped at
# app/edge.py::MAX_BODY_BYTES (1 MB, 2026-11-10), and a chunked body is refused
# on every body method.
# Paths ANY browser origin may read without credentials (launch plan step 4):
# /version carries the legal links, and a Pi's SPA runs at a LAN address
# ALLOWED_ORIGINS cannot list. Only public, token-free GET routes belong here.
_PUBLIC_READ_PATHS = ("/version",)
# Bearer-authenticated routes ANY browser origin may call, without credentials
# (app/edge.py::AnyOriginBearerCorsMiddleware): exactly the cloud calls the
# student SPA makes, because a Pi serves that SPA at a LAN origin
# (http://192.168.x.y, http://edubotics.local) ALLOWED_ORIGINS cannot list
# (SA-06, 2026-11-13: the login ticket; 2026-11-14: every student route — before,
# each of them failed its CORS preflight on a Pi). (method, FastAPI path
# template) pairs, each matched WHOLE, never a prefix. Only a route
# authenticated by an Authorization header belongs here (the API reads no
# cookie anywhere); never a /teacher, /admin or /trainings/worker route (the
# middleware refuses to construct with one). /version is public and has its own
# rule above. robotis_ai_setup/tests/test_pi_cloud_cors_lockstep.py holds this
# list equal to the student build's calls and to the declared routes.
_ANY_ORIGIN_BEARER_ROUTES = (
    # The account (routes/me.py, routes/hf_token.py)
    ("GET", "/me"),
    ("GET", "/me/group-members"),
    ("POST", "/me/delete/withdraw"),
    ("GET", "/me/tutorial-progress"),
    ("PATCH", "/me/tutorial-progress/{tutorial_id}"),
    ("GET", "/me/hf-token"),
    ("PUT", "/me/hf-token"),
    ("DELETE", "/me/hf-token"),
    ("POST", "/me/hf-token/reveal"),
    ("POST", "/me/hf-token/verify"),
    # The Orange Pi's one-time login ticket (routes/pi_tickets.py, SA-06)
    ("POST", "/pi/tickets"),
    # Training (routes/training.py, routes/policies.py)
    ("GET", "/policies"),
    ("GET", "/trainings/quota"),
    ("GET", "/trainings/list"),
    ("POST", "/trainings/start"),
    ("POST", "/trainings/cancel"),
    ("POST", "/trainings/continue"),
    ("GET", "/trainings/{training_id}/stop-preview"),
    # Datasets (routes/datasets.py)
    ("GET", "/datasets"),
    ("POST", "/datasets"),
    ("POST", "/datasets/sync"),
    # Roboter Studio (routes/workflows.py)
    ("GET", "/workflows"),
    ("POST", "/workflows"),
    ("GET", "/workflows/{workflow_id}"),
    ("PATCH", "/workflows/{workflow_id}"),
    ("POST", "/workflows/{workflow_id}/clone"),
    ("POST", "/workflows/{workflow_id}/submit"),
    ("GET", "/workflows/{workflow_id}/versions"),
    ("POST", "/workflows/{workflow_id}/versions/{version_id}/restore"),
    ("GET", "/workflows/{workflow_id}/trajectories"),
    ("POST", "/workflows/{workflow_id}/trajectories"),
    ("GET", "/workflows/{workflow_id}/trajectories/by-name/{name}"),
    ("GET", "/workflows/{workflow_id}/trajectories/{trajectory_id}"),
    ("PATCH", "/workflows/{workflow_id}/trajectories/{trajectory_id}"),
    ("DELETE", "/workflows/{workflow_id}/trajectories/{trajectory_id}"),
    # Cloud-Inferenz (routes/inference.py)
    ("POST", "/inference/sessions"),
    ("POST", "/inference/sessions/{session_id}/arm"),
    ("POST", "/inference/sessions/{session_id}/heartbeat"),
    ("POST", "/inference/sessions/{session_id}/end"),
    ("GET", "/inference/usage"),
)

_MAX_WRITE_BODY_BYTES = 384 * 1024
_BODY_SIZE_LIMITED_PREFIXES: tuple[tuple[str, str], ...] = (
    ("POST", "/workflows"),
    ("PATCH", "/workflows"),
    ("POST", "/teacher/classrooms"),  # covers workflow-templates path too
    ("PUT", "/me/hf-token"),  # 042 — a token is 256 chars at most; this stops a huge body being read
    ("POST", "/trainings/worker"),  # 049 — every worker frame is hostile; the route reads ≤ 384 KB
)


# Middleware ordering: Starlette wraps in reverse of add_middleware calls
# (last-added becomes outermost): any-origin bearer CORS → CORS →
# failed-authentication cap → body limits → rate limits → public-read CORS →
# the app. CORS outermost so a
# 429/411/413 still carries Access-Control-* headers (the browser would
# otherwise see a generic CORS failure); the failed-authentication cap next, so
# an address over its budget is refused before anything else runs — every
# bearer of it that does not verify against the cached keys; a verified one
# passes (VA-02: one school NAT is one address). The
# public-read star (/version only, 2026-11-11) sits INSIDE CORSMiddleware so an
# allowed origin still gets its own echo; any other origin keeps the star.
app.add_middleware(_edge.PublicReadCorsMiddleware, paths=_PUBLIC_READ_PATHS)
app.add_middleware(
    _edge.RateLimitMiddleware,
    rules=_RATE_LIMIT_RULES,
    per_user_prefixes=_PER_USER_RATE_LIMIT_PREFIXES,
    limiter=_rate_limiter,
    hops=_TRUSTED_PROXY_HOPS,
    source=_CLIENT_IP_SOURCE,
)
app.add_middleware(
    _edge.BodySizeLimitMiddleware,
    limited_prefixes=_BODY_SIZE_LIMITED_PREFIXES,
    limited_max_bytes=_MAX_WRITE_BODY_BYTES,
)
app.add_middleware(_edge.AuthFailureLimitMiddleware, counter=_auth_failures, hops=_TRUSTED_PROXY_HOPS,
                   source=_CLIENT_IP_SOURCE)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)
# Outermost: CORSMiddleware refuses an unlisted origin's preflight itself. A
# listed origin (and a request without Origin) passes through untouched; no
# answer to an unlisted origin carries Access-Control-Allow-Credentials.
app.add_middleware(
    _edge.AnyOriginBearerCorsMiddleware,
    routes=_ANY_ORIGIN_BEARER_ROUTES,
    listed_origins=allowed_origins,
)


# An auth refusal the client must tell apart by more than its status (the
# teacher web's TOTP screen on `mfa_required`, a retry on `auth_unavailable`):
# `{"detail": <German>, "code": <code>}`.
app.add_exception_handler(CodedHTTPException, coded_http_exception_handler)


app.include_router(health_router)
app.include_router(version_router)
app.include_router(training_router)
app.include_router(training_worker_router)
app.include_router(me_router)
app.include_router(hf_token_router)
app.include_router(teacher_router)
app.include_router(workgroups_router)
app.include_router(datasets_router)
app.include_router(policies_router)
app.include_router(admin_router)
app.include_router(workflows_router)
app.include_router(inference_router)
app.include_router(pi_tickets_router)


# ─── Background tasks ───────────────────────────────────────────────────
# The dataset reconciliation sweep is the safety net for the rare case
# where a successful HF upload is followed by a failed POST /datasets
# from the React app — without it, group siblings would never see the
# upload. Single-tenant on purpose: Cloud API runs uvicorn --workers 1,
# so spawning the loop once at startup is correct. Disable by setting
# DATASET_SWEEP_DISABLED=1 (e.g. for unit tests).
@app.on_event("startup")
async def _start_dataset_sweep() -> None:
    import asyncio as _asyncio  # local import keeps the module-load graph clean

    if os.environ.get("DATASET_SWEEP_DISABLED") == "1":
        logger.info("dataset_sweep: disabled via env")
        return
    if not os.environ.get("HF_TOKEN"):
        # Sweep is a no-op without HF_TOKEN; don't even start the loop
        # so the Railway log doesn't show "skipping tick" forever.
        logger.info("dataset_sweep: HF_TOKEN not set, loop not started")
        return
    _asyncio.create_task(_dataset_sweep_loop())


@app.on_event("startup")
async def _start_training_cancel_sweep() -> None:
    """Migration 023: retry Modal cancel for rows stuck in
    `cancel_requested`. /trainings/cancel only flips to `canceled` on a
    successful Modal cancel — otherwise the row sits in cancel_requested
    and this sweep retries every 30 s until success or MAX_CANCEL_ATTEMPTS.

    Disable via TRAINING_CANCEL_SWEEPER_DISABLED=1 for unit tests."""
    import asyncio as _asyncio

    if os.environ.get("TRAINING_CANCEL_SWEEPER_DISABLED") == "1":
        logger.info("training_cancel_sweep: disabled via env")
        return
    _asyncio.create_task(_training_cancel_sweep_loop())


@app.on_event("startup")
async def _start_credit_reconcile() -> None:
    """052 (§4.12, review 3 m7): the report-only ``credit_reconcile()`` every RECHECK_S
    in its OWN periodic task — independent of TRAINING_DISPATCH and of the managed
    supervisor (which returns once the managed loops run). It logs one ERROR naming the
    four counts when any is above 0 and writes nothing. Disable via
    CREDIT_RECONCILE_DISABLED=1 for unit tests."""
    import asyncio as _asyncio

    if os.environ.get("CREDIT_RECONCILE_DISABLED") == "1":
        logger.info("credit reconcile: disabled via env")
        return
    from app.services import training_dispatch as _training_dispatch

    _keep_task(_asyncio.create_task(_training_dispatch._forever(
        "credit reconcile", _training_dispatch.reconcile_tick, _training_dispatch.RECHECK_S, initial_delay=60)))


@app.on_event("startup")
async def _start_managed_training() -> None:
    """049 (spec §3.8, FR-3): the managed loops (dispatcher, sweep, reaper, HF
    write check, RunPod boot probe) start whenever TRAINING_DISPATCH=managed or
    a managed row is non-terminal (re-checked every 10 min, so a rollback to
    legacy keeps driving the rows it left behind). The supervisor itself never
    blocks boot. Disable via TRAINING_DISPATCH_DISABLED=1 for unit tests."""
    import asyncio as _asyncio

    if os.environ.get("TRAINING_DISPATCH_DISABLED") == "1":
        logger.info("managed training: disabled via env")
        return
    _keep_task(_asyncio.create_task(_training_dispatch.managed_supervisor()))


@app.on_event("startup")
async def _start_training_active_sweep() -> None:
    """§4.4: the legacy reconciler on every legacy row, every 60 s. Disable via
    TRAINING_ACTIVE_SWEEP_DISABLED=1 for unit tests."""
    import asyncio as _asyncio

    if os.environ.get("TRAINING_ACTIVE_SWEEP_DISABLED") == "1":
        logger.info("training_active_sweep: disabled via env")
        return
    _keep_task(_asyncio.create_task(_training_active_sweep_loop()))


# Cloud-Inferenz (048): two SEPARATE startup tasks (F-2). The session sweep
# (15 s: the sweep RPC + the teacher's run rows) never waits for Modal; the
# terminate loop (inference_edge.py) ends the ended sessions' Modal sessions on
# its own clock and on every kick. Both are disabled with
# INFERENCE_SWEEPER_DISABLED=1 (unit tests). Held in a module set: the event
# loop keeps only weak references to tasks.
_BACKGROUND_TASKS: set = set()


def _keep_task(task) -> None:
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)


@app.on_event("startup")
async def _start_platform_identity() -> None:
    """SA-08 (2026-11-13): the platform HF_TOKEN's own account is a reserved
    namespace no student may claim. Resolved by the Hub's whoami (and read back
    from migration 059's table) off the event loop; a task nothing awaits.
    PLATFORM_IDENTITY_DISABLED=1 for unit tests."""
    import asyncio as _asyncio

    if os.environ.get("PLATFORM_IDENTITY_DISABLED") == "1":
        return
    from app.services import platform_identity as _platform_identity

    _keep_task(_asyncio.create_task(_platform_identity.platform_identity_loop()))


@app.on_event("startup")
async def _start_jwks_refresh() -> None:
    """API hardening (2026-11-10): the signing keys of the access tokens are
    fetched off the event loop at boot and every ``jwt_auth.JWKS_REFRESH_S``, so
    the first request finds them cached. A task nothing awaits: neither the
    startup nor ``/health`` waits for Supabase. Not started under
    ``AUTH_VERIFY_MODE=remote`` (Supabase checks every token itself then)."""
    import asyncio as _asyncio

    if _jwt_auth.verify_mode() != "local":
        logger.warning("AUTH_VERIFY_MODE=remote: every access token is checked by Supabase Auth (rollback)")
        return
    _keep_task(_asyncio.create_task(_jwt_auth.refresh_loop()))


@app.on_event("startup")
async def _start_inference_sweep() -> None:
    import asyncio as _asyncio

    if os.environ.get("INFERENCE_SWEEPER_DISABLED") == "1":
        logger.info("inference_sweep: disabled via env")
        return
    _keep_task(_asyncio.create_task(_inference_sweep_loop()))


@app.on_event("startup")
async def _start_inference_terminate_loop() -> None:
    import asyncio as _asyncio

    if os.environ.get("INFERENCE_SWEEPER_DISABLED") == "1":
        logger.info("inference terminate loop: disabled via env")
        return
    from app.services import inference_edge as _inference_edge

    _keep_task(_asyncio.create_task(_inference_edge.terminate_loop()))


# V1-9: the inference server's URL (Modal `get_url()`, in inference_edge's
# CONTROL_POOL) is resolved once at boot, so the first prefetch of this process
# does not lose the race with a quick Start. A task of its own that nothing
# awaits: neither the lifespan startup nor /health ever waits for Modal, and a
# Modal that does not answer leaves today's lazy path. Off with
# INFERENCE_SWEEPER_DISABLED=1 like the other two inference tasks.
@app.on_event("startup")
async def _start_inference_url_warmup() -> None:
    import asyncio as _asyncio

    if os.environ.get("INFERENCE_SWEEPER_DISABLED") == "1":
        logger.info("inference url warm-up: disabled via env")
        return
    from app.services import inference_edge as _inference_edge

    _keep_task(_asyncio.create_task(_inference_edge.warm_url()))


# Schema probe lives in a BACKGROUND task scheduled here, NOT at module
# import. Without this split, _validate_required_schema() (32+ sequential
# Supabase round-trips) blocks the FastAPI lifespan startup phase, which
# in turn blocks uvicorn from binding the socket — Railway's healthcheck
# then polls connection-refused for 5-15s and times out the deploy. By
# scheduling the probe as a fire-and-forget asyncio task, uvicorn binds
# immediately; /health serves 503 with status="starting" via the
# STARTUP_SCHEMA_OK gate until the probe flips it. Failure raises SIGTERM
# so Railway sees the process exit and marks the deploy failed (instead
# of "Healthcheck failed" masking a real schema-drift cause).
@app.on_event("startup")
async def _start_schema_probe() -> None:
    import asyncio as _asyncio

    async def _run_and_flip() -> None:
        try:
            loop = _asyncio.get_event_loop()
            await loop.run_in_executor(None, _validate_required_schema)
        except Exception:
            logger.exception(
                "Schema probe failed at startup — Cloud API exiting so Railway "
                "marks the deploy failed."
            )
            import signal
            os.kill(os.getpid(), signal.SIGTERM)
            return
        from app.routes import health as _health_route
        _health_route.STARTUP_SCHEMA_OK = True
        logger.info("Cloud API boot complete — /health will report status=ok")

    _asyncio.create_task(_run_and_flip())
