"""Teacher routes (``/teacher``): classrooms, students, their training hours and trainings.

Training hours (migration 052, spec §8.3) are an append-only ledger: every summary
is read from ``credit_accounts`` / ``credit_teacher_summary``, every change goes
through a SECURITY DEFINER function (``credit_assign`` / ``credit_reclaim``), which
judges ownership itself (P0066 → the German 404), and every change carries the
client's ``request_id`` (a replay answers the same, a reuse for another change is
P0071 → 409). No route here reads or writes ``users.training_credits`` (a dead
column since 052). The history and account helpers here are shared by
``routes/workgroups.py``, ``routes/admin.py`` and ``routes/me.py``.
"""

import logging
import os
import re
import threading
import time
import uuid

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from huggingface_hub import HfApi
from huggingface_hub.utils import RepositoryNotFoundError
from pydantic import BaseModel, Field

from app.auth import get_current_teacher, get_user_profile
from app.services import credit_texts_de as credit_texts
from app.services import deletion_requests
from app.services import hf_credentials
from app.services import passwords
from app.services import provisioning
from app.services.hf_identity import is_denied_author, is_org_repo, namespace_of, proven_hf_username
from app.services.supabase_client import get_supabase
from app.services.usernames import synthetic_email, validate_username
from app.validators.workflow import validate_blockly_json

DEFAULT_LIST_LIMIT = 100
MAX_LIST_LIMIT = 500

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/teacher", tags=["teacher"])


# ---------- Models ----------


class ClassroomCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


class ClassroomRename(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


class StudentCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    # Checked by hand (services/passwords.py, ≥ 8 for students since 2026-11-10):
    # pydantic's 422 is English and echoes the password back.
    password: str
    full_name: str = Field(..., min_length=1, max_length=100)
    initial_credits: int = Field(default=0, ge=0, le=1000)


class StudentPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=100)
    classroom_id: str | None = None


class PasswordReset(BaseModel):
    new_password: str  # checked by hand, see StudentCreate.password


class ClassroomSummary(BaseModel):
    id: str
    name: str
    created_at: str
    student_count: int


class StudentSummary(BaseModel):
    id: str
    username: str | None
    full_name: str | None
    # 052: the legacy fields are derived from the hour account (free + reserved +
    # spent, reserved + spent, free); the hour fields are what the dashboard shows.
    training_credits: int
    trainings_used: int
    remaining: int
    hours_free: int = 0
    hours_reserved: int = 0
    hours_spent: int = 0
    classroom_id: str | None
    # When the student is in a workgroup, surface the group so the
    # teacher dashboard can route hour edits to the group endpoint
    # (credit_assign refuses a grouped student, P0023).
    workgroup_id: str | None = None
    workgroup_name: str | None = None
    # GDPR Art. 17 (launch plan step 5): set while the student's deletion request
    # is open, so the roster can show it; the queue is GET /deletion-requests.
    deletion_requested_at: str | None = None


class TrainingSummary(BaseModel):
    id: int
    status: str
    dataset_name: str
    model_name: str
    model_type: str
    current_step: int | None
    total_steps: int | None
    current_loss: float | None
    requested_at: str
    terminated_at: str | None
    error_message: str | None
    # 028: full worker stdout in the private HF model repo (terminal
    # transitions only) — the teacher's failure-forensics artifact.
    log_url: str | None = None
    # 052 (review m8): „Reserviert/Berechnet", the lost time, „Training stoppen".
    managed: bool = False
    reserved_hours: int | None = None
    charged_hours: int | None = None
    stop_requested_by_role: str | None = None
    lost_seconds: int | None = 0


class ClassroomDetail(BaseModel):
    id: str
    name: str
    created_at: str
    students: list[StudentSummary]


class CreditsResponse(BaseModel):
    new_amount: int
    pool_available: int
    hours_free: int = 0
    hours_reserved: int = 0
    hours_spent: int = 0


class WorkflowTemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=2000)
    blockly_json: dict


class WorkflowTemplateSummary(BaseModel):
    id: str
    name: str
    description: str
    classroom_id: str
    blockly_json: dict
    created_at: str
    updated_at: str


# ---------- Helpers ----------


def _assert_classroom_owned(teacher_id: str, classroom_id: str) -> dict:
    supabase = get_supabase()
    result = (
        supabase.table("classrooms")
        .select("*")
        .eq("id", classroom_id)
        .eq("teacher_id", teacher_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Klassenzimmer nicht gefunden")
    return result.data[0]


def _assert_student_owned(teacher_id: str, student_id: str) -> dict:
    supabase = get_supabase()
    result = (
        supabase.table("users")
        .select("id, username, full_name, classroom_id, workgroup_id, role")
        .eq("id", student_id)
        .eq("role", "student")
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Schüler nicht gefunden")
    student = result.data[0]
    if not student.get("classroom_id"):
        raise HTTPException(status_code=404, detail="Schüler gehört zu keinem Klassenzimmer")
    _assert_classroom_owned(teacher_id, student["classroom_id"])
    return student


# ---------- Training hours (052, spec §8.3) ----------

ACCOUNT_COLUMNS = "kind, owner_id, parent_teacher_id, free, reserved, spent, member_hour_limit, closed_at"


def credit_accounts(kind: str, owner_ids) -> dict:
    """``credit_accounts`` rows of one kind for many owners, in one select (service-role
    SELECT; an owner without an account is simply absent: no hours yet)."""
    ids = [str(i) for i in owner_ids if i]
    if not ids:
        return {}
    rows = (
        get_supabase().table("credit_accounts").select(ACCOUNT_COLUMNS)
        .eq("kind", kind).in_("owner_id", ids).execute()
    ).data or []
    return {str(r["owner_id"]): r for r in rows}


def hours_fields(acct: dict | None) -> dict:
    """The hour fields of a summary and the legacy keys derived from them (§8.3)."""
    acct = acct or {}
    free, reserved, spent = int(acct.get("free") or 0), int(acct.get("reserved") or 0), int(acct.get("spent") or 0)
    return {"hours_free": free, "hours_reserved": reserved, "hours_spent": spent,
            "training_credits": free + reserved + spent, "trainings_used": reserved + spent, "remaining": free}


def teacher_summary(teacher_id: str, sb=None) -> dict:
    """``credit_teacher_summary`` (§4.13) as a dict (zeros for an empty answer). ``sb``: the
    caller's client (routes/me.py passes its own)."""
    data = (sb or get_supabase()).rpc("credit_teacher_summary", {"p_teacher_id": str(teacher_id)}).execute().data
    rows = data if isinstance(data, list) else ([data] if data else [])
    row = rows[0] if rows else {}
    keys = ("o_free", "o_assigned_free", "o_assigned_reserved", "o_spent", "o_compensated",
            "o_student_count", "o_group_count", "o_group_hours")
    return {k[2:]: int(row.get(k) or 0) for k in keys}


def pool_fields(summary: dict) -> dict:
    """The teacher's pool readout with its pre-052 meaning (§8.6): available = free,
    allocated = what sits in child accounts (free + reserved), total = both."""
    allocated = summary["assigned_free"] + summary["assigned_reserved"]
    return {"pool_total": summary["free"] + allocated, "allocated_total": allocated,
            "pool_available": summary["free"], "student_count": summary["student_count"],
            "group_count": summary["group_count"], "group_credits_total": summary["group_hours"],
            "hours_spent": summary["spent"], "compensated": summary["compensated"]}


def _pg_code(exc) -> str | None:
    from app.services.training_dispatch import pg_code

    return pg_code(exc)


def parse_request_id(value) -> str | None:
    """A client ``request_id`` (UUID) or None; anything else is a 400."""
    if value is None:
        return None
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=400, detail=credit_texts.CREDIT_CHANGE_FAILED_DE) from None


def parse_delta(body, max_abs: int, range_detail: str) -> tuple[int, str | None]:
    """``{delta: int, request_id?: uuid}``, validated by hand (a pydantic 422 is English)."""
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail=credit_texts.CREDIT_CHANGE_FAILED_DE)
    delta = body.get("delta")
    if type(delta) is not int:
        raise HTTPException(status_code=400, detail=range_detail)
    if delta == 0:
        raise HTTPException(status_code=400, detail=credit_texts.DELTA_ZERO_DE)
    if abs(delta) > max_abs:
        raise HTTPException(status_code=400, detail=range_detail)
    return delta, parse_request_id(body.get("request_id"))


def change_hours(teacher_id: str, kind: str, target_id: str, delta: int, request_id: str | None,
                 not_found_detail: str) -> dict:
    """``credit_assign`` (delta > 0) or ``credit_reclaim(−delta)``, then the target account,
    as the credits response (§8.3)."""
    fn = "credit_assign" if delta > 0 else "credit_reclaim"
    args = {"p_teacher_id": str(teacher_id), "p_target_kind": kind, "p_target_id": str(target_id),
            "p_hours": abs(int(delta)), "p_request_id": request_id}
    sb = get_supabase()
    try:
        call = sb.rpc("credit_assign", args) if delta > 0 else sb.rpc("credit_reclaim", args)
        data = call.execute().data
    except Exception as exc:
        code = _pg_code(exc)
        if code == "P0065":
            raise HTTPException(status_code=409, detail=credit_texts.POOL_TOO_SMALL_DE)
        if code == "P0064":
            raise HTTPException(status_code=409, detail=credit_texts.RECLAIM_TOO_MUCH_DE)
        if code == "P0023":
            raise HTTPException(status_code=409, detail=credit_texts.GROUPED_STUDENT_DE)
        if code == "P0071":
            raise HTTPException(status_code=409, detail=credit_texts.REQUEST_REUSED_DE)
        if code in ("P0066", "P0002"):
            raise HTTPException(status_code=404, detail=not_found_detail)
        logger.error("%s for %s %s failed: %s", fn, kind, target_id, type(exc).__name__)
        raise HTTPException(status_code=500, detail=credit_texts.CREDIT_CHANGE_FAILED_DE)
    row = (data or [{}])[0] if isinstance(data, list) else (data or {})
    acct = credit_accounts(kind, [target_id]).get(str(target_id))
    fields = hours_fields(acct)
    return {"new_amount": int(row.get("o_target_free") if row.get("o_target_free") is not None
                              else fields["hours_free"]),
            "pool_available": int(row.get("o_teacher_free") or 0),
            "hours_free": fields["hours_free"], "hours_reserved": fields["hours_reserved"],
            "hours_spent": fields["hours_spent"]}


def _account_side(row: dict) -> tuple[str | None, str | None]:
    """The account a ledger row is ABOUT: its child side (student/group) when it has one,
    else its teacher side (a grant/revoke of the pool)."""
    for side in ("from", "to"):
        if row.get(f"{side}_kind") in ("student", "group"):
            return row[f"{side}_kind"], row.get(f"{side}_id")
    for side in ("from", "to"):
        if row.get(f"{side}_kind"):
            return row[f"{side}_kind"], row.get(f"{side}_id")
    return None, None


def history_entry(row: dict, model_names: dict, *, admin: bool = False) -> dict:
    """One ``credit_history`` row as the history entry of §8.3. A teacher's entry never
    carries another user's id; an admin's carries the ids a compensation needs (§8.5)."""
    meta = row.get("meta") if isinstance(row.get("meta"), dict) else {}
    kind = row.get("kind")
    account_kind, account_id = _account_side(row)
    tid = row.get("training_id")
    entry = {
        "id": row.get("id"), "at": row.get("at"), "kind": kind, "hours": row.get("hours"),
        "account": account_kind, "training_id": tid,
        "model_name": model_names.get(tid) if tid is not None else None,
        "actor": row.get("actor_role"),
        "reason": row.get("reason"),
        "reason_erased": row.get("reason_id") is not None and row.get("reason") is None,
        "stopped_by": None, "status": None, "lost_seconds": None, "losses": None, "waiver": None,
        "limit_old": None, "limit_new": None,
    }
    if kind == "charge":
        entry.update(stopped_by=meta.get("stopped_by"), status=meta.get("status"),
                     lost_seconds=meta.get("lost_seconds"),
                     losses=meta.get("losses") if isinstance(meta.get("losses"), list) else None,
                     waiver=meta.get("waiver"))
    elif kind == "limit_change":
        entry.update(limit_old=meta.get("old"), limit_new=meta.get("new"))
    if admin:
        entry.update(account_kind=account_kind, account_id=account_id, member_id=row.get("member_id"),
                     reason_id=row.get("reason_id"), actor_role=row.get("actor_role"))
    return entry


def parse_history_page(before, limit) -> tuple[int | None, int]:
    """``?before=&limit=``: a ledger id and 1…200 (the database clamps too)."""
    def _int(v, default):
        if v is None or v == "":
            return default
        try:
            return int(v)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=credit_texts.HISTORY_FAILED_DE) from None

    b = _int(before, None)
    lim = max(1, min(200, _int(limit, 100)))
    return b, lim


def history_payload(scope: str, owner_id: str, before, limit, *, admin: bool = False,
                    refusals_user: str | None = None) -> dict:
    """``{entries, refusals}`` (§8.3; refusals only for a student's history). Any read
    failure is the 500 HISTORY_FAILED_DE."""
    b, lim = parse_history_page(before, limit)
    supabase = get_supabase()
    try:
        rows = supabase.rpc("credit_history", {
            "p_scope": scope, "p_id": owner_id, "p_before": b, "p_limit": lim,
        }).execute().data or []
        tids = sorted({r["training_id"] for r in rows if r.get("training_id") is not None})
        names = {}
        if tids:
            trows = supabase.table("trainings").select("id, model_name").in_("id", tids).execute().data or []
            names = {t["id"]: t.get("model_name") for t in trows}
        refusals = []
        if refusals_user is not None:
            refusals = (
                supabase.table("training_start_refusals").select("at, request_kind, code, model_type")
                .eq("user_id", str(refusals_user)).order("id", desc=True).limit(50).execute()
            ).data or []
    except Exception as exc:  # noqa: BLE001
        logger.error("credit history (%s) failed: %s", scope, type(exc).__name__)
        raise HTTPException(status_code=500, detail=credit_texts.HISTORY_FAILED_DE)
    return {"entries": [history_entry(r, names, admin=admin) for r in rows],
            "refusals": [{k: r.get(k) for k in ("at", "request_kind", "code", "model_type")} for r in refusals]}


def _student_summary(
    row: dict,
    *,
    account: dict | None = None,
    group_name_lookup: dict | None = None,
) -> StudentSummary:
    """Build a StudentSummary from the users row and the student's hour account (pass the
    batched ``account``; a single-student caller reads it here). A grouped student's
    hours live in the group's account, so a grouped student reads 0 here."""
    if account is None:
        account = credit_accounts("student", [row["id"]]).get(str(row["id"]))
    workgroup_id = row.get("workgroup_id")
    workgroup_name = None
    if workgroup_id and group_name_lookup is not None:
        workgroup_name = group_name_lookup.get(workgroup_id)
    elif workgroup_id:
        try:
            g = (
                get_supabase()
                .table("workgroups")
                .select("name")
                .eq("id", workgroup_id)
                .single()
                .execute()
            )
            if g.data:
                workgroup_name = g.data.get("name")
        except Exception as e:
            logger.warning("workgroup name lookup failed: %s", e)
    return StudentSummary(
        id=row["id"],
        username=row.get("username"),
        full_name=row.get("full_name"),
        **hours_fields(account),
        classroom_id=row.get("classroom_id"),
        workgroup_id=workgroup_id,
        workgroup_name=workgroup_name,
        deletion_requested_at=row.get("deletion_requested_at"),
    )


# ---------- Classrooms ----------


@router.get("/classrooms", response_model=list[ClassroomSummary])
def list_classrooms(teacher=Depends(get_current_teacher)):
    supabase = get_supabase()
    classrooms = (
        supabase.table("classrooms")
        .select("*")
        .eq("teacher_id", teacher["id"])
        .order("created_at", desc=False)
        .execute()
    ).data or []
    if not classrooms:
        return []

    # Single batched roster query → group in Python. Replaces an N+1
    # `count="exact"` per classroom that dominated dashboard load time.
    classroom_ids = [c["id"] for c in classrooms]
    students = (
        supabase.table("users")
        .select("classroom_id")
        .in_("classroom_id", classroom_ids)
        .eq("role", "student")
        .execute()
    ).data or []
    counts: dict[str, int] = {}
    for u in students:
        cid = u.get("classroom_id")
        if cid:
            counts[cid] = counts.get(cid, 0) + 1

    return [
        ClassroomSummary(
            id=c["id"],
            name=c["name"],
            created_at=c["created_at"],
            student_count=counts.get(c["id"], 0),
        )
        for c in classrooms
    ]


@router.post("/classrooms", response_model=ClassroomSummary)
def create_classroom(req: ClassroomCreate, teacher=Depends(get_current_teacher)):
    supabase = get_supabase()
    try:
        result = (
            supabase.table("classrooms")
            .insert({"teacher_id": teacher["id"], "name": req.name.strip()})
            .execute()
        )
    except Exception as e:
        msg = str(e)
        if "duplicate" in msg.lower() or "unique" in msg.lower():
            raise HTTPException(status_code=409, detail="Klassenzimmer mit diesem Namen existiert bereits")
        logger.error("create_classroom failed: %s", e)
        raise HTTPException(status_code=500, detail="Klassenzimmer konnte nicht erstellt werden")

    c = result.data[0]
    return ClassroomSummary(
        id=c["id"], name=c["name"], created_at=c["created_at"], student_count=0
    )


@router.get("/classrooms/{classroom_id}", response_model=ClassroomDetail)
def get_classroom(classroom_id: str, teacher=Depends(get_current_teacher)):
    c = _assert_classroom_owned(teacher["id"], classroom_id)
    supabase = get_supabase()
    students_raw = (
        supabase.table("users")
        .select("id, username, full_name, classroom_id, workgroup_id, deletion_requested_at")
        .eq("classroom_id", classroom_id)
        .eq("role", "student")
        .order("full_name", desc=False)
        .execute()
    ).data or []
    # Single roundtrip for group names instead of N+1.
    group_ids = list({s["workgroup_id"] for s in students_raw if s.get("workgroup_id")})
    group_lookup: dict = {}
    if group_ids:
        groups_raw = (
            supabase.table("workgroups")
            .select("id, name")
            .in_("id", group_ids)
            .execute()
        ).data or []
        group_lookup = {g["id"]: g["name"] for g in groups_raw}
    # One select for every student's hour account (052) instead of one per student.
    accounts = credit_accounts("student", [s["id"] for s in students_raw])
    return ClassroomDetail(
        id=c["id"],
        name=c["name"],
        created_at=c["created_at"],
        students=[
            _student_summary(
                s,
                account=accounts.get(str(s["id"])) or {},
                group_name_lookup=group_lookup,
            )
            for s in students_raw
        ],
    )


@router.get("/classrooms/{classroom_id}/workflow-templates", response_model=list[WorkflowTemplateSummary])
def list_workflow_templates(
    classroom_id: str,
    teacher=Depends(get_current_teacher),
    limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT),
    offset: int = Query(0, ge=0),
):
    _assert_classroom_owned(teacher["id"], classroom_id)
    supabase = get_supabase()
    rows = (
        supabase.table("workflows")
        .select("id, name, description, classroom_id, blockly_json, created_at, updated_at")
        .eq("classroom_id", classroom_id)
        .eq("is_template", True)
        .order("updated_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    ).data or []
    return [WorkflowTemplateSummary(**r) for r in rows]


@router.post("/classrooms/{classroom_id}/workflow-templates", response_model=WorkflowTemplateSummary)
def create_workflow_template(
    classroom_id: str,
    payload: WorkflowTemplateCreate,
    teacher=Depends(get_current_teacher),
):
    _assert_classroom_owned(teacher["id"], classroom_id)
    # Audit §2.1: this endpoint used to insert without size/depth
    # validation, leaving the teacher path as a DOS hole. Use the same
    # validator the student /workflows router uses.
    validate_blockly_json(payload.blockly_json)
    supabase = get_supabase()
    insert_payload = {
        "owner_user_id": teacher["id"],
        "classroom_id": classroom_id,
        "name": payload.name,
        "description": payload.description,
        "blockly_json": payload.blockly_json,
        "is_template": True,
    }
    result = supabase.table("workflows").insert(insert_payload).execute()
    if not result.data:
        raise HTTPException(status_code=500, detail="Vorlage konnte nicht gespeichert werden")
    row = result.data[0]
    return WorkflowTemplateSummary(
        id=row["id"],
        name=row["name"],
        description=row.get("description", ""),
        classroom_id=row["classroom_id"],
        blockly_json=row["blockly_json"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.delete("/classrooms/{classroom_id}/workflow-templates/{template_id}")
def delete_workflow_template(
    classroom_id: str,
    template_id: str,
    teacher=Depends(get_current_teacher),
):
    _assert_classroom_owned(teacher["id"], classroom_id)
    supabase = get_supabase()
    supabase.table("workflows").delete().eq("id", template_id).eq("classroom_id", classroom_id).eq("is_template", True).execute()
    return {"ok": True}


@router.patch("/classrooms/{classroom_id}", response_model=ClassroomSummary)
def rename_classroom(
    classroom_id: str,
    req: ClassroomRename,
    teacher=Depends(get_current_teacher),
):
    _assert_classroom_owned(teacher["id"], classroom_id)
    supabase = get_supabase()
    try:
        result = (
            supabase.table("classrooms")
            .update({"name": req.name.strip()})
            .eq("id", classroom_id)
            .execute()
        )
    except Exception as e:
        if "duplicate" in str(e).lower() or "unique" in str(e).lower():
            raise HTTPException(status_code=409, detail="Klassenzimmer mit diesem Namen existiert bereits")
        logger.error("rename_classroom failed: %s", e)
        raise HTTPException(status_code=500, detail="Klassenzimmer konnte nicht umbenannt werden")
    c = result.data[0]
    count_res = (
        supabase.table("users")
        .select("id", count="exact")
        .eq("classroom_id", c["id"])
        .eq("role", "student")
        .execute()
    )
    return ClassroomSummary(
        id=c["id"],
        name=c["name"],
        created_at=c["created_at"],
        student_count=int(count_res.count or 0),
    )


@router.delete("/classrooms/{classroom_id}")
def delete_classroom(classroom_id: str, teacher=Depends(get_current_teacher)):
    _assert_classroom_owned(teacher["id"], classroom_id)
    supabase = get_supabase()
    count_res = (
        supabase.table("users")
        .select("id", count="exact")
        .eq("classroom_id", classroom_id)
        .eq("role", "student")
        .execute()
    )
    if (count_res.count or 0) > 0:
        raise HTTPException(
            status_code=409,
            detail="Klassenzimmer ist nicht leer - erst alle Schüler entfernen",
        )
    # Workflow templates and student workflows tied to this classroom would
    # otherwise be left with classroom_id=NULL (FK is ON DELETE SET NULL),
    # which makes them unreachable through every read path (RLS + API both
    # filter by classroom_id) but they still occupy storage and contain
    # teacher-authored content. Delete them explicitly so the GDPR /
    # cleanup story is "deleting a classroom removes its content".
    try:
        supabase.table("workflows").delete().eq("classroom_id", classroom_id).execute()
    except Exception as e:
        # Don't block classroom deletion on a workflow cleanup failure —
        # the orphan rows can be cleaned up later. Surface the issue
        # in the logs so an operator can follow up.
        logger.warning(
            "Workflow cleanup failed for classroom %s: %s", classroom_id, e
        )
    supabase.table("classrooms").delete().eq("id", classroom_id).execute()
    return {"ok": True}


# ---------- Students ----------


@router.post("/classrooms/{classroom_id}/students", response_model=StudentSummary)
def create_student(
    classroom_id: str,
    req: StudentCreate,
    teacher=Depends(get_current_teacher),
):
    _assert_classroom_owned(teacher["id"], classroom_id)
    supabase = get_supabase()

    try:
        username = validate_username(req.username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    refusal = passwords.password_error_de(req.password, "student")
    if refusal:
        raise HTTPException(status_code=400, detail=refusal)

    existing = (
        supabase.table("users").select("id").eq("username", username).execute()
    )
    if existing.data:
        raise HTTPException(status_code=409, detail="Benutzername bereits vergeben")

    email = synthetic_email(username)
    try:
        # 058: the marker only the service role can set; a new account without
        # it is refused by the database (self-registration).
        created = supabase.auth.admin.create_user(
            provisioning.new_account_attributes(email, req.password)
        )
    except Exception as e:
        if passwords.is_weak_password_error(e):
            raise HTTPException(status_code=400, detail=passwords.WEAK_PASSWORD_DE)
        msg = str(e).lower()
        if "already" in msg or "exists" in msg or "duplicate" in msg:
            raise HTTPException(status_code=409, detail="Benutzername bereits vergeben")
        logger.error("auth.admin.create_user failed: %s", e)
        raise HTTPException(status_code=500, detail="Konto konnte nicht erstellt werden")

    auth_user = getattr(created, "user", None)
    if auth_user is None:
        raise HTTPException(status_code=500, detail="Konto konnte nicht erstellt werden")
    student_id = auth_user.id

    # handle_new_user trigger has created a public.users row with role='student', credits=0.
    # Set the student's metadata now; credits stay 0 here and get allocated below.
    try:
        supabase.table("users").update(
            {
                "role": "student",
                "username": username,
                "full_name": req.full_name.strip(),
                "classroom_id": classroom_id,
                "created_by": teacher["id"],
            }
        ).eq("id", student_id).execute()
    except Exception as e:
        # Rollback the auth user on metadata failure so the account isn't orphaned.
        logger.error("Failed to set student metadata, rolling back: %s", e)
        try:
            supabase.auth.admin.delete_user(student_id)
        except Exception as del_err:
            logger.error("Rollback delete_user failed: %s", del_err)
        msg = str(e).lower()
        if "p0010" in msg or "kapazitaet" in msg:
            raise HTTPException(status_code=409, detail="Klassenzimmer voll (30 Schüler)")
        raise HTTPException(status_code=500, detail="Schüler-Profil konnte nicht gesetzt werden")

    # The start hours (052): an assign from the teacher's pool, after the creation.
    if req.initial_credits > 0:
        try:
            supabase.rpc(
                "credit_assign",
                {
                    "p_teacher_id": teacher["id"],
                    "p_target_kind": "student",
                    "p_target_id": student_id,
                    "p_hours": req.initial_credits,
                    "p_request_id": None,
                },
            ).execute()
        except Exception as e:
            if _pg_code(e) == "P0065":
                # Pool too small — the student is still created, with 0 hours.
                logger.warning("Insufficient pool when creating %s", username)
                raise HTTPException(status_code=409, detail=credit_texts.STUDENT_CREATED_POOL_SHORT_DE)
            logger.error("Initial hour assignment failed: %s", type(e).__name__)
            # Student still exists with 0 hours — return instead of failing.

    row = (
        supabase.table("users")
        .select("id, username, full_name, classroom_id, workgroup_id")
        .eq("id", student_id)
        .single()
        .execute()
    ).data
    return _student_summary(row)


@router.patch("/students/{student_id}", response_model=StudentSummary)
def patch_student(
    student_id: str,
    req: StudentPatch,
    teacher=Depends(get_current_teacher),
):
    _assert_student_owned(teacher["id"], student_id)
    supabase = get_supabase()

    updates: dict = {}
    if req.full_name is not None:
        updates["full_name"] = req.full_name.strip()
    if req.classroom_id is not None:
        # Moving to another classroom — must also be owned by teacher.
        _assert_classroom_owned(teacher["id"], req.classroom_id)
        updates["classroom_id"] = req.classroom_id
    if not updates:
        raise HTTPException(status_code=400, detail="Keine Änderungen")

    try:
        supabase.table("users").update(updates).eq("id", student_id).execute()
    except Exception as e:
        msg = str(e).lower()
        if "p0010" in msg or "kapazitaet" in msg:
            raise HTTPException(status_code=409, detail="Ziel-Klassenzimmer voll (30 Schüler)")
        logger.error("patch_student failed: %s", e)
        raise HTTPException(status_code=500, detail="Aktualisierung fehlgeschlagen")

    row = (
        supabase.table("users")
        .select("id, username, full_name, classroom_id, workgroup_id")
        .eq("id", student_id)
        .single()
        .execute()
    ).data
    return _student_summary(row)


# SA-08 (2026-11-13): why a repo the student's rows name is NOT erased. Each is
# reported to the teacher (never silently dropped): the endpoint must not claim
# an erasure it did not perform.
_KEEP_OWN_NAMESPACE_DE = (
    "Nicht gelöscht: liegt im eigenen Hugging-Face-Konto der Schülerin bzw. des "
    "Schülers. Ohne ihren bzw. seinen Löschantrag löscht EduBotics dort nichts – "
    "bitte dort löschen lassen."
)
_KEEP_NOT_PROVEN_DE = "Nicht gelöscht: gehört nicht nachweislich zu diesem Konto."
# G.2 (owner Q9, 2026-12-15; scope OQ-1/OQ-2, 2026-12-20): while the student's own deletion request is open, the
# deletion (a teacher's or the admin's confirmation, or the teacher's direct deletion) also deletes, with the
# student's own stored token, what EduBotics recorded for that student in the student's own account. Why one of the
# student's registry datasets there stays:
_OWN_SHARED_ACCOUNT_DE = (
    "Nicht gelöscht: Dieses Hugging-Face-Konto ist auch bei einem anderen EduBotics-Konto hinterlegt. Damit "
    "keine Aufnahmen anderer verloren gehen, löscht EduBotics darin nichts. Ob etwas davon gelöscht werden darf, "
    "klärt die Lehrkraft mit der Person, die das Konto verwaltet – nicht von Hand löschen: Das Konto enthält auch "
    "Aufnahmen anderer."
)
# The same, as the first sentence of the deletion's summary (RVD-1): never „delete it by hand" in a shared account.
_OWN_SHARED_SUMMARY_DE = (
    "Das Hugging-Face-Konto der Schülerin bzw. des Schülers ist auch bei einem anderen EduBotics-Konto "
    "hinterlegt: Damit keine Aufnahmen anderer verloren gehen, hat EduBotics darin nichts gelöscht. Ob dort etwas "
    "gelöscht werden darf, klärt die Lehrkraft mit der Person, die das Konto verwaltet; bitte dort nichts von Hand "
    "löschen."
)
_OWN_NOT_UPLOADED_DE = (
    "Nicht gelöscht: nicht beim Hochladen einer EduBotics-Aufnahme dieses Kontos registriert, sondern nur beim "
    "Abgleich mit Hugging Face gefunden – bitte im Hugging-Face-Konto selbst löschen lassen."
)
_OWN_ONLY_TRAINED_DE = (
    "Nicht gelöscht: nur von einem Training genannt, nicht als Aufnahme dieses Kontos registriert – bitte im "
    "Hugging-Face-Konto selbst löschen lassen."
)
_OWN_RENAMED_DE = (
    "Nicht gelöscht: unter diesem Namen nicht mehr vorhanden, aber unter einem anderen Namen weiterhin auf Hugging "
    "Face (umbenannt oder verschoben) – bitte dort löschen lassen."
)
_OWN_WITHDRAWN_DE = "Nicht gelöscht: Der Löschantrag wurde während der Löschung zurückgezogen."
# A recording in the student's own account that the student's workgroup uses: it stays, and is listed (RV2D-1).
_OWN_WORKGROUP_DE = (
    "Nicht gelöscht: Die Arbeitsgruppe nutzt diese Aufnahme noch – bitte mit der Gruppe klären und sie danach im "
    "Hugging-Face-Konto der Schülerin bzw. des Schülers löschen lassen."
)
# The same for a dataset in any other account, which the answer counts but never names.
_KEEP_WORKGROUP_DE = "Nicht gelöscht: Eine Arbeitsgruppe nutzt diesen Datensatz noch."
# Hugging Face answers „not found" for a private repository the token may not see; with a token that does not cover
# every repository of its account that is no proof of erasure (RV2D-4).
_OWN_UNCONFIRMED_DE = (
    "Nicht bestätigt: Das gespeicherte Hugging-Face-Token kann diesen Datensatz womöglich nicht sehen – bitte im "
    "Hugging-Face-Konto der Schülerin bzw. des Schülers prüfen und dort löschen lassen."
)
_OWN_LEFT_WITHOUT_HUB_DE = (
    "Nicht gelöscht: ohne Hugging Face fortgefahren – der Datensatz liegt noch im Hugging-Face-Konto der Schülerin "
    "bzw. des Schülers; bitte dort löschen lassen."
)
# „Ohne Hugging Face fortfahren“ while one dataset's delete was already sent: it may be gone or not.
_OWN_UNCHECKED_DE = (
    "Nicht bestätigt: ohne Hugging Face fortgefahren, bevor das Löschen bestätigt war – der Datensatz kann bereits "
    "gelöscht sein; bitte im Hugging-Face-Konto der Schülerin bzw. des Schülers prüfen."
)
_OWN_DELETED_DE = "Gelöscht."
_HUB_RATE_LIMITED_DE = "Hugging Face begrenzt die Anfragen gerade, bitte frühestens in %d Minuten erneut versuchen"
_OWN_NOT_RECORDED_DE = (
    "Nicht gelöscht: Der Name stammt nicht von einer EduBotics-Aufnahme (Konto/Robotertyp_Aufgabe) – bitte im "
    "Hugging-Face-Konto selbst löschen lassen."
)
_OWN_AFTER_REQUEST_DE = (
    "Nicht gelöscht: erst nach dem Löschantrag registriert – bitte im Hugging-Face-Konto selbst löschen lassen."
)
_OWN_USED_BY_OTHERS_DE = (
    "Nicht gelöscht: Ein anderes EduBotics-Konto nutzt diesen Datensatz ebenfalls – bitte im Hugging-Face-Konto "
    "selbst löschen lassen."
)
_OWN_TOKEN_UNUSABLE_DE = (
    "Nicht gelöscht: Das gespeicherte Hugging-Face-Token der Schülerin bzw. des Schülers ließ sich nicht "
    "verwenden – bitte dort löschen lassen."
)
_OWN_DELETE_REFUSED_DE = (
    "Nicht gelöscht: Hugging Face hat das Löschen mit dem Token der Schülerin bzw. des Schülers abgelehnt "
    "(Token widerrufen oder ohne Schreibrecht) – bitte dort löschen lassen."
)
_OWN_DELETE_FAILED_DE = (
    "Nicht gelöscht: Hugging Face hat das Löschen nicht ausgeführt – bitte im Hugging-Face-Konto selbst löschen "
    "lassen."
)
_KEEP_ORG_DATASET_DE = (
    "Nicht gelöscht: Datensätze der EduBotics-Organisation werden nie "
    "automatisch gelöscht."
)
_KEEP_SHARED_MODEL_DE = (
    "Nicht gelöscht: dieses Modell gehört auch zu einem anderen Training oder "
    "Datensatz."
)


def _models_named_elsewhere(supabase, org_models: list[str], student_id: str | None = None) -> set[str]:
    """Those of ``org_models`` that a training of anybody but ``student_id`` or a ``datasets`` row names too: an
    erasure never deletes them. A read that fails, or answers without a list, propagates."""
    others = (
        supabase.table("trainings")
        .select("user_id, model_name")
        .in_("model_name", org_models)
        .execute()
    ).data
    named = (
        supabase.table("datasets")
        .select("hf_repo_id")
        .in_("hf_repo_id", org_models)
        .execute()
    ).data
    if others is None or named is None:     # never "nobody else": this decides what is deleted
        raise RuntimeError("no answer about who else names a model")
    return ({o.get("model_name") for o in others if str(o.get("user_id")) != str(student_id)}
            | {n.get("hf_repo_id") for n in named})


def _enumerate_student_hf_artifacts(
    student_id: str,
) -> tuple[list[tuple[str, str, str | None]], bool]:
    """READ-ONLY: which HF repos an erasure deletes, which it keeps, and can we tell?

    Split out of ``_delete_student_hf_artifacts`` on 2026-08-31 so that
    ``delete_student`` can ask the question BEFORE it deletes the auth user.
    It reads ``user_hf_credentials``, ``trainings`` and ``datasets`` and nothing
    else — no HuggingFace call, no write — so running it first is free.

    SA-08 (2026-11-13): erasure reaches only what is PROVABLY the student's, and
    the platform ``HF_TOKEN`` acts only inside the platform's organisation:

      * DELETED (the only repos ever handed to ``delete_repo``): model repos in
        the organisation (``hf_identity.HF_ORG``) that the platform published
        for THIS student's own trainings — the ``model_name`` of a ``trainings``
        row of the student without a ``workgroup_id`` — unless any OTHER user's
        ``trainings`` row or any ``datasets`` row names the same repo;
      * KEPT and reported with ``_KEEP_OWN_NAMESPACE_DE``: repos in the student's
        own PROVEN namespace (the account Hugging Face reported for their stored
        token). The platform token may not act on a student's namespace, and
        does not own it anyway;
      * KEPT and reported: a dataset in the organisation (never deleted), a
        shared organisation model, and every repo in any other namespace —
        among them everything a self-asserted or forged ``users.hf_username``
        (``EduBotics-Solutions`` included) could have pulled into the registry.

    Returns ``(entries, registry_readable)``. ``entries`` are deduplicated
    ``(repo_id, repo_type, keep_reason)`` triples in erasure order (registry
    datasets first, then trainings-derived repos); ``keep_reason`` is None for a
    repo to delete. Workgroup-shared datasets are never deleted (migration 011:
    siblings still depend on them) and are reported like every kept repo
    (``_OWN_WORKGROUP_DE`` in the student's own account, else
    ``_KEEP_WORKGROUP_DE``; RV2D-1: leaving them out let the answer claim
    completeness).

    ``registry_readable`` is False when any of the reads failed — the
    ``datasets`` registry is the only source of the shared-repo skip list, the
    proven name decides what is the student's, and the cross-references decide
    whether a model is the student's alone. Both callers fail closed on it.
    """
    supabase = get_supabase()
    rows = (
        supabase.table("trainings")
        .select("dataset_name, model_name, workgroup_id")
        .eq("user_id", student_id)
        .execute()
    ).data or []

    shared_dataset_repos: set[str] = set()
    registry_repos: list[str] = []
    registry_readable = True
    proven: str | None = None
    try:
        ds_rows = (
            supabase.table("datasets")
            .select("hf_repo_id, owner_user_id, workgroup_id")
            .eq("owner_user_id", student_id)
            .execute()
        ).data or []
        for d in ds_rows:
            repo = d.get("hf_repo_id")
            if not repo:
                continue
            if d.get("workgroup_id"):
                shared_dataset_repos.add(repo)
            registry_repos.append(repo)
        proven = proven_hf_username(supabase, student_id)
    except Exception as e:
        registry_readable = False
        logger.warning("Dataset registry query failed during HF cleanup: %s", type(e).__name__)

    ordered: list[tuple[str, str]] = [(repo, "dataset") for repo in registry_repos]
    for row in rows:
        # Skip trainings that are part of a shared workgroup pool.
        if row.get("workgroup_id"):
            continue
        ordered.append((row.get("model_name"), "model"))
        ordered.append((row.get("dataset_name"), "dataset"))

    # The organisation models this student's own trainings name: deletable only
    # when nobody else's training and no datasets row names them too.
    org_models = sorted({r for r, t in ordered if t == "model" and r and is_org_repo(r)})
    shared_models: set[str] = set()
    if org_models:
        try:
            shared_models = _models_named_elsewhere(supabase, org_models, student_id)
        except Exception as e:
            registry_readable = False
            logger.warning("Model cross-reference query failed during HF cleanup: %s", type(e).__name__)

    proven_l = proven.lower() if proven else None
    entries: list[tuple[str, str, str | None]] = []
    seen: set[tuple[str, str]] = set()
    for repo_id, repo_type in ordered:
        if not repo_id or (repo_id, repo_type) in seen:
            continue
        seen.add((repo_id, repo_type))
        owner = (namespace_of(repo_id) or "").lower()
        if repo_type == "dataset" and repo_id in shared_dataset_repos:
            keep = _OWN_WORKGROUP_DE if proven_l and owner == proven_l else _KEEP_WORKGROUP_DE
        elif is_org_repo(repo_id):
            if repo_type != "model":
                keep = _KEEP_ORG_DATASET_DE
            elif repo_id in shared_models or not registry_readable:
                keep = _KEEP_SHARED_MODEL_DE
            else:
                keep = None
        elif proven_l and owner == proven_l:
            keep = _KEEP_OWN_NAMESPACE_DE
        else:
            keep = _KEEP_NOT_PROVEN_DE
        entries.append((repo_id, repo_type, keep))
    return entries, registry_readable


# The organisation models' deletes together (one is a single small request). With `_OWN_ERASURE_DEADLINE_S` before it,
# still inside Railway's 5-minute cut of a silent request. UNMEASURED like that one.
_ORG_ERASURE_DEADLINE_S = 120.0
_ORG_HUB_TIMEOUT_DE = "Hugging Face hat nicht rechtzeitig geantwortet."


def _by_deadline(call, deadline: float) -> None:
    """BLOCKING: run ``call``, waiting for it only until ``deadline`` (then ``TimeoutError``).

    huggingface_hub's shared client has no timeout, so a Hub that never answers would hold the deletion for ever. An
    abandoned call ends on its own daemon thread; past the deadline none is started."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError(_ORG_HUB_TIMEOUT_DE)
    box: dict = {}

    def run():
        try:
            call()
        except BaseException as exc:  # noqa: BLE001 - raised again in the caller's thread
            box["error"] = exc
    worker = threading.Thread(target=run, name="org-hub-delete", daemon=True)
    worker.start()
    worker.join(remaining)
    if worker.is_alive():
        raise TimeoutError(_ORG_HUB_TIMEOUT_DE)
    if "error" in box:
        raise box["error"]


def _delete_org_repo(api, repo_id: str, repo_type: str, deadline: float) -> tuple[str, float, Exception | None]:
    """BLOCKING: one organisation repo deleted, asked again on a transient answer like a student's own dataset
    (``_own_hub_call``). Returns ``(answer, wait_s, error)``: ``"gone"`` or that function's failure classes."""
    delays = list(_OWN_DELETE_RETRY_S)
    while True:
        try:
            _by_deadline(lambda: api.delete_repo(repo_id=repo_id, repo_type=repo_type, missing_ok=True), deadline)
            return "gone", 0.0, None
        except RepositoryNotFoundError:
            # Already gone — that is the desired end state, not a failure.
            return "gone", 0.0, None
        except Exception as exc:  # noqa: BLE001 - classified by _hub_failure
            answer, wait = _hub_failure(exc)
            pause, answer = _hub_next(answer, wait, delays, deadline)
            if pause is None:
                return answer, wait, exc
        time.sleep(pause)


def _delete_student_hf_artifacts(
    student_id: str,
    enumeration: tuple[list[tuple[str, str, str | None]], bool] | None = None,
    before_delete=None,
    hub_failed=None,
) -> tuple[list[dict], int]:
    """Best-effort deletion of HuggingFace repos owned by the student.

    SA-08 (2026-11-13): only an organisation MODEL the platform published for
    this student's own trainings is ever handed to ``delete_repo`` (the
    enumeration decides; a belt below refuses anything else). Every other repo
    the student's rows name — their own namespace, the organisation's datasets,
    any other namespace — is reported in ``failures`` with its German reason and
    no Hub call. The text below is the history of this function.

    GDPR Art. 17: when a student account is deleted, the personal data
    they generated must be erased. The Modal worker uploads trained
    models to ``EduBotics-Solutions/<...>`` and the recording stack
    pushes datasets to ``<student_username>/<robot_type>_<task>`` (or
    EduBotics-Solutions/, depending on the recording config) — both
    contain robot demonstrations that may include faces, classroom
    audio, or other identifying detail.

    Group-aware (migration 011): if a dataset row in the registry has
    a workgroup_id, deleting it would wipe content other group members
    still depend on. We skip those repos so the data remains available
    to surviving group members. The teacher can manually delete them
    from HF Hub if cleanup is needed.

    A refusal a retry cannot change (a 403, another 4xx) is reported and never
    blocks the account. A Hub that is only down for the moment (unreachable,
    a timeout, a 5xx, a 429; ``_hub_answer_class``) ends in
    ``hub_failed(deleted, answer, wait_s)``: what it raises ends the erasure
    there, with the account still in place; without it (the teacher's „Ohne
    Hugging Face fortfahren“) that model is reported too and the next one is
    tried. All the deletes together end by ``_ORG_ERASURE_DEADLINE_S``.

    ``before_delete(deleted)`` runs before each delete with the number already
    done; what it raises ends the erasure there (a withdrawn request).

    2026-08-06 — WHAT THIS STILL DOES NOT DO, and why the caller must say so.
    Erasure here is best-effort in a way that was previously INVISIBLE:

      * It enumerated the ``trainings`` table ONLY, so a recording that was
        never used for training had no row and was never found. The
        ``datasets`` registry is now enumerated too, which is where a plain
        recording lands.
      * It authenticates with the PLATFORM ``HF_TOKEN`` against repos in
        STUDENT namespaces (``<student_username>/<robot_type>_<task>``). That
        token does not own them, so the delete 403s — and the 403 was
        swallowed by a bare ``except Exception`` while the caller returned
        ``{"ok": True}``. A teacher was told the data was erased when it was
        not.

    So this now RETURNS the list of repos it could not erase, and the caller
    surfaces it. That is a patch, not a fix: making erasure actually work needs
    the org-account / per-student-sub-namespace change (see
    docs/plans/ — it touches ``_save_repo_name``, migration 026's
    ``register_dataset_safe`` HF-author anchor and ``datasets.py::sync_datasets``).

    Returns:
        ``(failures, attempted)``.

        ``failures`` is a ``{"repo_id", "repo_type", "reason"}`` entry for every
        repo that was NOT erased. ``attempted`` is how many repos were actually
        handed to ``delete_repo`` — see the note on the caller below.

    2026-08-31 — WHY ``attempted`` EXISTS. It used to return the failure list
    alone, and the caller read an empty list as "erasure complete". Those are
    different claims: a student who registered nothing produces an empty list
    after contacting HuggingFace ZERO times, and the endpoint then answered
    ``hf_erasure_complete: true`` — a positive assertion about a service it had
    never called. ``attempted == 0`` lets the caller say what actually happened.
    """
    failures: list[dict] = []
    hf_token = os.environ.get("HF_TOKEN", "")
    if not hf_token:
        logger.warning(
            "HF_TOKEN not set; skipping HF artifact cleanup for %s", student_id
        )
        return [{
            "repo_id": "*", "repo_type": "*",
            "reason": "HF_TOKEN ist nicht gesetzt — es wurde nichts gelöscht.",
        }], 0

    # The enumeration is normally handed in by `delete_student`, which runs it
    # BEFORE the auth user is deleted (see there). Enumerating here when it is
    # not is what keeps this function callable on its own.
    candidates, registry_readable = (
        enumeration if enumeration is not None
        else _enumerate_student_hf_artifacts(student_id)
    )

    if not registry_readable:
        failures.append({
            "repo_id": "?", "repo_type": "dataset",
            "reason": (
                "Datensatz-Register nicht lesbar — es ist unbekannt, welche "
                "Datensätze mit einer Arbeitsgruppe geteilt sind. Es wurde "
                "deshalb KEIN Datensatz gelöscht. Bitte später erneut versuchen."
            ),
        })

    # SA-08: every repo the enumeration KEEPS is reported, without any Hub call
    # (the platform token never acts outside the organisation).
    for repo_id, repo_type, keep in candidates:
        if keep is not None:
            failures.append({"repo_id": repo_id, "repo_type": repo_type, "reason": keep})
    candidates = [(r, t, k) for r, t, k in candidates if k is None]

    if not candidates:
        # Nothing enumerable. That is HONEST only when the student genuinely
        # registered nothing: a recording is discoverable here only if it
        # reached the `datasets` registry, so a repo pushed under an
        # unregistered name is invisible to this function and always was.
        # Reporting an unqualified `hf_erasure_complete: true` after contacting
        # HuggingFace ZERO times is the same overstatement this whole change
        # exists to remove — which is why `attempted` (0 here) is returned and
        # the caller says what was actually established.
        if registry_readable:
            logger.info(
                "No HF artifacts registered for %s — nothing to erase", student_id
            )
        return failures, 0

    api = HfApi(token=hf_token)
    attempted = deleted = 0
    deadline = time.monotonic() + _ORG_ERASURE_DEADLINE_S
    for repo_id, repo_type, _keep in candidates:
        if repo_type != "model" or not is_org_repo(repo_id):
            # Belt to the enumeration: the platform token deletes only an
            # organisation MODEL (SA-08). Never reached through the enumerator.
            failures.append({"repo_id": repo_id, "repo_type": repo_type, "reason": _KEEP_NOT_PROVEN_DE})
            continue
        if before_delete is not None:
            before_delete(deleted)
        # Counted BEFORE the call (one the deadline cut off is counted and
        # reported): a repo that was already gone
        # (RepositoryNotFoundError) and a repo that 403s were both genuinely
        # asked about, which is exactly what `attempted` claims.
        attempted += 1
        answer, wait, error = _delete_org_repo(api, repo_id, repo_type, deadline)
        if answer == "gone":
            deleted += 1
            logger.info("Deleted HF %s repo %s", repo_type, repo_id)
            continue
        # NOT swallowed any more: recording a failure as a silent log line while
        # the caller answered {"ok": true} is how a teacher came to believe data
        # had been erased that had not.
        logger.warning("HF delete %s %s failed (%s): %s", repo_type, repo_id, answer, error)
        if hub_failed is not None and answer in ("unreachable", "rate_limited"):
            hub_failed(deleted, answer, wait)
        failures.append({
            "repo_id": repo_id,
            "repo_type": repo_type,
            "reason": str(error)[:300],
        })

    return failures, attempted


# OQ-1 (owner, 2026-12-20): only what EduBotics recorded for THIS student. The recorder names a dataset
# `<account>/<robot type>_<task>` (`DataManager.__init__`'s `_save_repo_name`, mirrored by
# `datasetName.js::datasetRepoId`): the robot type is an arm profile's `data_robot_type` (`robot_profiles.py`)
# and the task part a fixed point of `safe_dataset_task_name` (`[A-Za-z0-9._-]`, no run of `-` or `.`, no `-` at
# either end). `test_erasure_own_namespace.py::TheRecorderNameRule` holds both to the recorder's own.
RECORDER_ROBOT_TYPES = ("omx_f", "v1_studio")
_RECORDED_NAME = re.compile(
    r"(?:%s)_(?!-)(?!.*--)(?!.*\.\.)[A-Za-z0-9._-]*[A-Za-z0-9._]" % "|".join(map(re.escape, RECORDER_ROBOT_TYPES)))
# The cross-reference reads of one namespace (other accounts' `datasets` and `trainings` rows); a read that fills
# this many rows may be cut short by PostgREST's row cap, so nothing in that namespace is proven the student's alone.
_OWN_XREF_LIMIT = 1000
# The own-account erasure's Hub calls go through ITS OWN client (`_own_hub_client`): huggingface_hub's shared client
# sets no timeout, so an abandoned call held a pooled connection of the whole API (RVD-3). These bound every call;
# the deadline bounds the erasure, well inside Railway's 5-minute cut of a silent request, and the teacher's retry
# finds what was deleted gone. A transient answer (no answer, a network error, a 5xx, a 429 without its reset time)
# is asked again after the delays. UNMEASURED (no erasure has run against the Hub; each call logs its duration,
# docs/KNOWN-ISSUES.md): provisional, like the numbers they replace.
_OWN_HUB_CONNECT_S = 10.0
_OWN_HUB_READ_S = 30.0
_OWN_ERASURE_DEADLINE_S = 120.0
_OWN_DELETE_RETRY_S = (2.0, 4.0)
# Only one erasure of one student at a time (RVD-11): the API runs one worker (`--workers 1`), so this in-process
# set is exact; a second confirmation while the first runs is told so instead of failing at the account delete.
_ERASING: set[str] = set()
_ERASING_LOCK = threading.Lock()
ERASURE_RUNNING_DE = "Die Löschung dieses Kontos läuft bereits. Bitte das Ergebnis abwarten."
# At least twice what an erasure may take on the Hub.
_ORPHAN_WAIT_S = 2 * (_OWN_ERASURE_DEADLINE_S + _ORG_ERASURE_DEADLINE_S)


def erase_orphaned_model(supabase, api, training: dict) -> str:
    """BLOCKING, for ``services/hf_publish.py`` after every run that wrote to ``training``'s repository with ``api``:
    a model must not outlive its deleted student.

    The erasure deletes the organisation's models BEFORE the account, so a commit that lands after that delete would
    stay for ever. While this student is being erased only the end of it tells, so that is waited for. Then the
    repository goes when the training's row is gone AND its student's account is (the cascade; a row removed by hand
    keeps its model), under the erasure's own rule: never a group's, never one that another training (a continuation
    publishes into the same repository) or a dataset names.

    Returns ``"present"`` (the row is there: the ordinary run, one read), ``"kept"``, ``"gone"`` or
    ``_delete_org_repo``'s failure class. A read that fails propagates, and nothing is deleted."""
    student_id, repo_id = str(training["user_id"]), training["model_name"]
    end = time.monotonic() + _ORPHAN_WAIT_S
    while student_id in _ERASING and time.monotonic() < end:
        time.sleep(1.0)
    for table, row_id in (("trainings", training["id"]), ("users", student_id)):
        if supabase.table(table).select("id").eq("id", row_id).execute().data != []:
            return "present" if table == "trainings" else "kept"
    if (training["workgroup_id"] or not is_org_repo(repo_id)
            or _models_named_elsewhere(supabase, [repo_id])):
        return "kept"
    return _delete_org_repo(api, repo_id, "model", time.monotonic() + _ORG_ERASURE_DEADLINE_S)[0]


def _is_recorded_name(repo_id: str) -> bool:
    """True when the repo's name part is one the recorder writes (``_RECORDED_NAME``)."""
    _, _, name = repo_id.partition("/")
    return bool(_RECORDED_NAME.fullmatch(name))


def _own_namespace_plan(supabase, student_id: str) -> dict | None:
    """BLOCKING and read-only, run before anything is deleted: what the deletion erases in the student's OWN Hugging
    Face account with the student's own stored token, or None when no deletion request is open (then nothing acts
    there at all; G.2, OQ-1, OQ-2, OQ-RV1).

    The account is the token's proven one (``proven_hf_username``), never a denied one. The candidates are the
    student's registry rows there that no workgroup shares; each one is DELETED only when (first failing reason wins,
    every one reported in German):

      * no other EduBotics account stores the same Hugging Face name (``user_hf_credentials`` or
        ``users.hf_username``, case-insensitive): otherwise nothing in that account is touched (``shared``);
      * no cross-reference read may have been cut short (``_OWN_XREF_LIMIT``);
      * its name is one the recorder writes (``_is_recorded_name``);
      * its row came from the student's own upload registration: ``datasets.robot_type`` is set only by the live
        registration (``POST /datasets``), never by the sweep or „Synchronisieren“, which find whatever the account
        holds (owner OQ-RV1);
      * its row was registered before the request (``created_at``, strictly earlier);
      * no other account's ``datasets`` or ``trainings`` row names it (case-insensitive);
      * the stored token decrypts and matches its fingerprint (``hf_credentials.decrypt_row``).

    Returns ``{"delete": [repo], "keep": [(repo, reason)], "token": str | None, "shared": bool}``; the token is
    decrypted only when something is to be deleted. Raises when a table cannot be read: the caller refuses
    retryably."""
    asked = (
        supabase.table("users").select("deletion_requested_at").eq("id", student_id).limit(1).execute()
    ).data or []
    requested_at = deletion_requests.parse_timestamp(asked[0].get("deletion_requested_at")) if asked else None
    if requested_at is None:
        return None
    plan = {"delete": [], "keep": [], "token": None, "shared": False}
    name = proven_hf_username(supabase, student_id)
    if not name or is_denied_author(name):
        return plan
    name_l = name.lower()

    def others(table, column, owner):
        found = (
            supabase.table(table).select(f"{column}, {owner}").ilike(column, name).limit(_OWN_XREF_LIMIT).execute()
        ).data or []
        return [r for r in found if str(r.get(owner)) != str(student_id)
                and (r.get(column) or "").strip().lower() == name_l]

    # Read first: the answer names a shared account even for a repo only a training names (RVD-1).
    shared = bool(others("user_hf_credentials", "hf_username", "user_id") or others("users", "hf_username", "id"))
    plan["shared"] = shared
    rows = (
        supabase.table("datasets").select("hf_repo_id, workgroup_id, created_at, robot_type")
        .eq("owner_user_id", student_id).execute()
    ).data or []
    candidates = {r["hf_repo_id"]: r for r in rows
                  if r.get("hf_repo_id") and not r.get("workgroup_id") and not is_org_repo(r["hf_repo_id"])
                  and (namespace_of(r["hf_repo_id"]) or "").lower() == name_l}
    if not candidates:
        return plan

    named, complete = set(), True
    for table, column, owner in (("datasets", "hf_repo_id", "owner_user_id"), ("trainings", "dataset_name", "user_id")):
        found = (
            supabase.table(table).select(f"{column}, {owner}").ilike(column, f"{name}/%")
            .limit(_OWN_XREF_LIMIT).execute()
        ).data or []
        complete = complete and len(found) < _OWN_XREF_LIMIT
        named |= {(r.get(column) or "").lower() for r in found if str(r.get(owner)) != str(student_id)}

    for repo in sorted(candidates):
        row = candidates[repo]
        created = deletion_requests.parse_timestamp(row.get("created_at"))
        if shared:
            plan["keep"].append((repo, _OWN_SHARED_ACCOUNT_DE))
        elif not complete:
            plan["keep"].append((repo, _KEEP_NOT_PROVEN_DE))
        elif not _is_recorded_name(repo):
            plan["keep"].append((repo, _OWN_NOT_RECORDED_DE))
        elif not row.get("robot_type"):
            plan["keep"].append((repo, _OWN_NOT_UPLOADED_DE))
        elif created is None or created >= requested_at:
            plan["keep"].append((repo, _OWN_AFTER_REQUEST_DE))
        elif repo.lower() in named:
            plan["keep"].append((repo, _OWN_USED_BY_OTHERS_DE))
        else:
            plan["delete"].append(repo)
    if plan["delete"]:
        creds = (
            supabase.table("user_hf_credentials").select("token_ciphertext, token_fp")
            .eq("user_id", str(student_id)).limit(1).execute()
        ).data or []
        try:
            plan["token"] = hf_credentials.decrypt_row(str(student_id), creds[0]) if creds else None
        except hf_credentials.HfCredentialError:
            plan["token"] = None
        if plan["token"] is None:
            plan["keep"] += [(repo, _OWN_TOKEN_UNUSABLE_DE) for repo in plan["delete"]]
            plan["delete"] = []
    return plan


def _own_hub_client() -> httpx.Client:
    """The own-account erasure's client, used by nothing else: every call ends by its own timeouts (connect, read,
    write and the pool's wait), and it is closed when the erasure ends, so nothing it opened outlives the answer and
    the shared Hub client of the rest of the API is never touched (RVD-3)."""
    return httpx.Client(timeout=httpx.Timeout(_OWN_HUB_READ_S, connect=_OWN_HUB_CONNECT_S), follow_redirects=False)


def _hub_answer_class(exc: Exception) -> str:
    """The one classifier of the erasure's failed Hub calls (the student's own datasets and the organisation's models),
    over huggingface_hub's and httpx's exception types (RVD-10; ``TheHubAnswerClasses`` pins them to the installed
    versions): ``"gone"`` only for the Hub's own repository-not-found answer (``RepositoryNotFoundError`` with a 404: a
    bare 404 from a proxy or a moved endpoint proves nothing, RVD-4); ``"refused"`` 401/403 (the token is revoked or
    cannot write there); ``"rate_limited"`` 429; ``"transient"`` a 5xx and every error without an HTTP answer (a
    timeout, a network error, anything else), which is asked again within the deadline; ``"failed"`` any other HTTP
    refusal."""
    from huggingface_hub.errors import HfHubHTTPError, RepositoryNotFoundError  # noqa: PLC0415 - as the services do

    if isinstance(exc, HfHubHTTPError):
        status = getattr(exc.response, "status_code", None)
        if isinstance(exc, RepositoryNotFoundError) and status == 404:
            return "gone"
        if status in (401, 403):
            return "refused"
        if status == 429:
            return "rate_limited"
        if status is not None and status >= 500:
            return "transient"
        return "failed" if status is not None else "transient"
    return "transient"


def _hub_failure(exc: Exception) -> tuple[str, float]:
    """``_hub_answer_class`` plus, for a 429, the seconds until the Hub's reset (0 when it names none)."""
    from huggingface_hub.utils import parse_ratelimit_headers  # noqa: PLC0415 - imported where used, as the services do

    answer = _hub_answer_class(exc)
    limit = parse_ratelimit_headers(exc.response.headers) if answer == "rate_limited" else None
    return answer, float(limit.reset_in_seconds) + 1.0 if limit is not None else 0.0


def _hub_next(answer: str, wait: float, delays: list[float], deadline: float) -> tuple[float | None, str]:
    """What follows a Hub answer: ``(pause, answer)`` to ask again after ``pause`` seconds (one of ``delays`` is used
    up), or ``(None, answer)`` when it is final: ``"rate_limited"`` only with the Hub's reset time, any other transient
    answer ``"unreachable"``, the rest as classified."""
    if answer not in ("transient", "rate_limited"):
        return None, answer
    pause = wait or (delays[0] if delays else 0.0)
    if not delays or time.monotonic() + pause >= deadline:
        return None, "rate_limited" if wait else "unreachable"
    delays.pop(0)
    return pause, answer


def _own_hub_request(client, method: str, url: str, token: str, body, deadline: float):
    """BLOCKING: one HTTP exchange that ends by ``deadline`` whatever the peer does, or None when it did not.

    httpx bounds each phase and each read, never the whole: a peer that sends a byte now and then holds a call as
    long as it likes (RV2D-8). So the exchange runs on a worker that the caller waits for only until the deadline.
    The worker uses the erasure's own client, never the shared Hub client, with phase timeouts no longer than the
    time left when the call starts. Closing that client does not wake a read the worker is blocked in: an abandoned
    worker ends at that read's own timeout, min(``_OWN_HUB_READ_S``, the time left at the start) after the last byte
    it received (measured, a peer trickling a byte every 0.2 s: 3.9 s for a 2 s deadline, 39.9 s for 20 s; a silent
    peer: at the deadline). It is one daemon thread on a closed socket and delays no answer. A call past the
    deadline stops the erasure, so the client is never used by two calls at once."""
    from huggingface_hub.utils import build_hf_headers  # noqa: PLC0415 - imported where used, as the services do

    remaining = deadline - time.monotonic()
    timeout = httpx.Timeout(min(_OWN_HUB_READ_S, remaining), connect=min(_OWN_HUB_CONNECT_S, remaining))
    headers = build_hf_headers(token=token)
    box: dict = {}

    def exchange():
        try:
            box["response"] = client.request(method, url, headers=headers, json=body, timeout=timeout,
                                             follow_redirects=method == "GET")
        except Exception as exc:  # noqa: BLE001 - classified by the caller
            box["error"] = exc
    worker = threading.Thread(target=exchange, name="own-hub-call", daemon=True)
    worker.start()
    worker.join(remaining)
    if worker.is_alive():
        return None
    if "error" in box:
        raise box["error"]
    return box["response"]


def _own_hub_call(client, method: str, repo_id: str | None, token: str, deadline: float,
                  what: str) -> tuple[str, float, dict | None]:
    """BLOCKING: one Hub call of the own-account erasure, asked again on a transient answer, never past the
    deadline. ``method`` is ``"DELETE"`` (the dataset), ``"GET"`` (the dataset's read, following the Hub's redirect
    of a renamed repo) or ``"WHOAMI"`` (the token's own description). ``what`` names the call in the log line
    (``"delete 2/5"``): its duration and answer, no repo id, no name, no token (RVD-5). Returns
    ``(answer, wait_s, info)``: ``answer`` is ``"ok"`` (no HTTP error; a 3xx passes ``hf_raise_for_status`` too, so
    an ``"ok"`` proves nothing about a delete, the caller's read decides, RV2D-3), ``"gone"``, ``"refused"``,
    ``"failed"``, ``"unreachable"`` (still transient at the last try, or the deadline) or ``"rate_limited"`` with the
    Hub's reset time when that lies beyond the deadline; ``info`` is whoami's JSON. A 429 is asked again at most as often as a transient answer (RV2D-15). A falsy token is refused
    without a call: ``build_hf_headers`` would send the machine's own token instead (RV2D-12)."""
    from huggingface_hub import constants  # noqa: PLC0415 - imported where used, as the services do
    from huggingface_hub.utils import hf_raise_for_status  # noqa: PLC0415

    if not token:
        return "refused", 0.0, None
    if method == "WHOAMI":
        method, url, body = "GET", f"{constants.ENDPOINT}/api/whoami-v2", None
    elif method == "DELETE":
        organization, _, name = repo_id.rpartition("/")
        url, body = f"{constants.ENDPOINT}/api/repos/delete", {"name": name, "organization": organization,
                                                                  "type": "dataset"}
    else:
        url, body = f"{constants.ENDPOINT}/api/datasets/{repo_id}", None
    delays = list(_OWN_DELETE_RETRY_S)
    while True:
        if deadline - time.monotonic() <= 0:
            return "unreachable", 0.0, None
        started = time.monotonic()
        info = None
        try:
            response = _own_hub_request(client, method, url, token, body, deadline)
            if response is None:
                logger.info("own-dataset erasure: %s answered unreachable at the deadline in %d ms", what,
                            round((time.monotonic() - started) * 1000))
                return "unreachable", 0.0, None
            hf_raise_for_status(response)
            answer, wait = "ok", 0.0
            if url.endswith("/api/whoami-v2") and response.is_success:
                try:
                    info = response.json()
                except ValueError:
                    info = None     # unreadable: the token proves nothing (`_token_sees_every_own_repo`)
        except Exception as exc:  # noqa: BLE001 - classified by _hub_failure
            answer, wait = _hub_failure(exc)
        logger.info("own-dataset erasure: %s answered %s in %d ms", what, answer,
                    round((time.monotonic() - started) * 1000))
        pause, answer = _hub_next(answer, wait, delays, deadline)
        if pause is None:
            return answer, wait, info
        time.sleep(pause)


def _token_sees_every_own_repo(info) -> bool:
    """Whether a token's whoami says it sees every repository of its own account, so that its „not found" proves
    a repository gone (RV2D-4): a classic write token, or a fine-grained one with a repository write on its own user
    (``repo.write`` includes reading the content). Anything else (read-only, scoped to single repositories, a shape
    nobody recognises) fails closed."""
    access = ((info or {}).get("auth") or {}).get("accessToken") if isinstance(info, dict) else None
    role = access.get("role") if isinstance(access, dict) else None
    if role == "write":
        return True
    return role == hf_credentials.FINE_GRAINED_ROLE and hf_credentials.fine_grained_repo_write(info) is True


def _erase_own_datasets(student_id: str, plan: dict | None, *, proceed_without_hub: bool) -> dict:
    """BLOCKING, run BEFORE the account delete, so the token and the registry are still there for a retry: each
    planned dataset deleted with the student's own token (G.2).

    One whoami first: whether the token sees every repository of its account (RV2D-4). Before each delete the
    request is read again: a request withdrawn meanwhile stops the erasure (RVD-6), and one that cannot be read
    stops it as ``unreadable`` (RV2D-10). Every delete is followed by a read of the same name, and only that read's
    „not found", from a token that sees every repository of its account, is „gelöscht" (the observed end state, never
    an answer code a proxy can produce, RV2D-3): found there it stays (renamed after a „not found", else not
    deleted), and with a narrower token it is „nicht bestätigt". With ``proceed_without_hub`` (the teacher's or the
    admin's explicit „Ohne Hugging Face fortfahren“, OQ-RV2) the Hub is tried all the same, and only when it fails
    in THIS call do the datasets not done yet count as left in the student's account (RV2D-5, RV2D-6).

    Returns ``{"repos": [{repo_id, outcome, reason}], "attempted": n, "stopped": None | "withdrawn" | "unreachable"
    | "rate_limited" | "unreadable", "wait_s": s, "deleted": n}``; ``outcome`` is ``deleted``, ``kept`` or ``left``.
    The token is never logged, raised or answered."""
    result = {"repos": [], "attempted": 0, "stopped": None, "wait_s": 0.0, "deleted": 0}
    if plan is None:
        return result
    result["repos"] = [{"repo_id": r, "outcome": "kept", "reason": why} for r, why in plan["keep"]]
    todo = list(plan["delete"])
    if not todo:
        return result
    token = plan["token"]
    deadline = time.monotonic() + _OWN_ERASURE_DEADLINE_S
    rest: list[str] = []         # not sent to the Hub when the erasure stopped
    in_flight = None             # its delete sent, its end state unknown when the erasure stopped
    with _own_hub_client() as client:
        answer, wait, info = _own_hub_call(client, "WHOAMI", None, token, deadline, "whoami")
        if answer in ("unreachable", "rate_limited"):
            result["stopped"], result["wait_s"], rest = answer, wait, todo
        sees_all = answer == "ok" and _token_sees_every_own_repo(info)
        for i, repo_id in enumerate(todo if not rest else [], 1):
            try:
                still_open = open_deletion_request(student_id)
            except Exception as e:  # noqa: BLE001 - the register, not the Hub: never proceeds without it
                logger.error("own-dataset erasure: the request could not be read again (%s)", type(e).__name__)
                result["stopped"], rest = "unreadable", todo[i - 1:]
                break
            if not still_open:
                result["stopped"] = "withdrawn"
                result["repos"] += [{"repo_id": r, "outcome": "kept", "reason": _OWN_WITHDRAWN_DE}
                                    for r in todo[i - 1:]]
                return result
            result["attempted"] += 1
            answer, wait, _ = _own_hub_call(client, "DELETE", repo_id, token, deadline, f"delete {i}/{len(todo)}")
            if answer in ("ok", "gone"):
                seen, wait, _ = _own_hub_call(client, "GET", repo_id, token, deadline, f"check {i}/{len(todo)}")
                if seen == "gone":
                    answer = "deleted" if sees_all else "unconfirmed"
                elif seen == "ok":
                    answer = "renamed" if answer == "gone" else "failed"
                else:
                    answer = seen
            if answer in ("unreachable", "rate_limited"):
                result["stopped"], result["wait_s"], rest, in_flight = answer, wait, todo[i:], repo_id
                break
            if answer == "deleted":
                result["deleted"] += 1
                result["repos"].append({"repo_id": repo_id, "outcome": "deleted", "reason": _OWN_DELETED_DE})
            else:
                reason = {"refused": _OWN_DELETE_REFUSED_DE, "renamed": _OWN_RENAMED_DE,
                          "unconfirmed": _OWN_UNCONFIRMED_DE}.get(answer, _OWN_DELETE_FAILED_DE)
                result["repos"].append({"repo_id": repo_id, "outcome": "kept", "reason": reason})
    if proceed_without_hub and result["stopped"] in ("unreachable", "rate_limited"):
        result["stopped"] = None
        if in_flight is not None:
            result["repos"].append({"repo_id": in_flight, "outcome": "left", "reason": _OWN_UNCHECKED_DE})
        result["repos"] += [{"repo_id": r, "outcome": "left", "reason": _OWN_LEFT_WITHOUT_HUB_DE} for r in rest]
    return result


def _erasure_detail(own_repos: list[dict], shared: bool, other_kept: int, org_deleted: int, org_left: int) -> str:
    """The German summary of a finished deletion (RVD-1): the shared-account sentence first and verbatim, then what
    happened in the student's own Hugging Face account (the list beside it names each dataset and why), then the
    organisation's models and the entries in other accounts, counted, never named."""
    parts = []
    if shared:
        parts.append(_OWN_SHARED_SUMMARY_DE)
    parts.append("Das Konto wurde gelöscht.")
    deleted = sum(1 for r in own_repos if r["outcome"] == "deleted")
    stays = len(own_repos) - deleted
    if own_repos:
        parts.append(f"Im eigenen Hugging-Face-Konto der Schülerin bzw. des Schülers: {deleted} gelöscht, {stays} "
                     "NICHT gelöscht (die Liste nennt jeden Datensatz und den Grund).")
    if org_deleted or org_left:
        parts.append(f"Modelle der EduBotics-Organisation: {org_deleted} gelöscht"
                     + (f", {org_left} NICHT gelöscht." if org_left else "."))
    if other_kept:
        parts.append(f"{other_kept} weitere Einträge (Datensätze der EduBotics-Organisation, geteilte Modelle oder "
                     "andere Hugging-Face-Konten) wurden NICHT gelöscht.")
    return " ".join(parts)


@router.delete("/students/{student_id}")
def delete_student(student_id: str, proceed_without_hub: bool = Query(default=False),
                   teacher=Depends(get_current_teacher)):
    _assert_student_owned(teacher["id"], student_id)
    return erase_student_account(student_id, proceed_without_hub=proceed_without_hub)


def _deleted_already_de(datasets: int, models: int) -> str:
    """What a refused deletion must still say: the student's own datasets (RVD-1) and the organisation's models
    already deleted."""
    gone = []
    if datasets:
        gone.append(f"{datasets} Datensatz bzw. Datensätze im eigenen Hugging-Face-Konto der Schülerin bzw. des "
                    "Schülers")
    if models:
        gone.append(f"{models} Modell bzw. Modelle der EduBotics-Organisation")
    return f" Bereits gelöscht: {' und '.join(gone)}." if gone else ""


def erase_student_account(student_id: str, *, requires_request: bool = False,
                          proceed_without_hub: bool = False) -> dict:
    """BLOCKING: delete a student's account and attempt the HuggingFace erasure.

    The whole deletion, shared by ``DELETE /teacher/students/{id}``, a teacher's
    confirmation of a deletion request (``confirm_deletion_request`` below) and the
    admin's (``routes/admin.py::confirm_deletion_request``). It asserts nothing:
    every caller has proven its right to the student first (Rule §4). With
    ``requires_request`` (the two confirmations) a request withdrawn during the
    deletion stops it before the account goes (409, naming what was already
    deleted). ``proceed_without_hub`` is the explicit „Ohne Hugging Face fortfahren“
    after the Hub kept failing (OQ-RV2). One erasure of a student at a time (409
    ``ERASURE_RUNNING_DE``, RVD-11). Answers: 503 (nothing more deleted, retryable;
    ``code`` ``hub_unreachable`` when the Hub kept failing), 409, 500 (naming what
    was already deleted), or 200 with ``hf_erasure_complete``, ``hf_failures``,
    ``hf_repos`` (each dataset of the student's own Hugging Face account the erasure
    looked at: ``repo_id``, ``outcome`` ``deleted``/``kept``/``left``, German
    ``reason``; never another account's) and a German ``detail``.
    """
    with _ERASING_LOCK:
        if student_id in _ERASING:
            raise HTTPException(status_code=409, detail=ERASURE_RUNNING_DE)
        _ERASING.add(student_id)
    try:
        return _erase_student_account(student_id, requires_request, proceed_without_hub)
    finally:
        with _ERASING_LOCK:
            _ERASING.discard(student_id)


def _erase_student_account(student_id: str, requires_request: bool, proceed_without_hub: bool) -> dict:
    # ORDER MATTERS HERE, and until 2026-08-31 it was wrong in a way that made
    # a lawful Art. 17 request destructive AND unfinishable:
    #
    #   * HF erasure ran FIRST and `auth.admin.delete_user` second. Migration
    #     038 exists because `trainings.user_id` had no ON DELETE clause, so
    #     for any student who had ever started ONE training the delete raised
    #     23503 and this handler answered 500 — AFTER the student's HuggingFace
    #     repos were already gone. The teacher was told only that the account
    #     could not be deleted, and no retry could ever succeed.
    #   * A registry outage deleted the account anyway. `public.users` cascades,
    #     the `datasets` rows go with it, and the retry then hits
    #     `_assert_student_owned` → 404. The request could never be completed.
    #
    # So: enumerate (read-only) → refuse retryably if we cannot see straight →
    # the student's own datasets (G.2) → the organisation's models → delete the
    # account. Everything on the Hub goes BEFORE the account, because the account
    # delete cascades away the only rows that name it (`trainings`, `datasets`)
    # and the student's own token: until then a retry finds it all again, and a
    # repo already deleted reads as gone. The models used to go after it, from a
    # list held only in memory: an API restarted right then left them on the Hub
    # for ever (2026-12-22). What makes this order safe where the first one was
    # not: migration 038 removed the 23503, a refusal names what is already gone,
    # and the wait for the Hub is bounded.
    candidates, registry_readable = _enumerate_student_hf_artifacts(student_id)

    if not registry_readable:
        # 503, not 500: this is transient and the student is STILL THERE, so
        # the teacher can simply try again. Nothing has been deleted.
        logger.error(
            "Refusing to delete student %s: dataset registry unreadable, so "
            "the workgroup-shared skip list is unknown", student_id,
        )
        raise HTTPException(
            status_code=503,
            detail=(
                "Das Datensatz-Register ist zurzeit nicht erreichbar. Es wurde "
                "nichts gelöscht — bitte in einigen Minuten erneut versuchen."
            ),
        )

    supabase = get_supabase()
    # G.2: what the student's own token erases in the student's own account, read (and the token decrypted) first;
    # unreadable is the same retryable refusal as the registry.
    try:
        own_plan = _own_namespace_plan(supabase, student_id)
    except Exception as e:
        logger.error("Refusing to delete student %s: the own-account erasure could not be read (%s)",
                     student_id, type(e).__name__)
        raise HTTPException(
            status_code=503,
            detail=(
                "Das Datensatz-Register ist zurzeit nicht erreichbar. Es wurde "
                "nichts gelöscht — bitte in einigen Minuten erneut versuchen."
            ),
        )
    requested = own_plan is not None
    shared = bool(own_plan and own_plan["shared"])
    planned_deletes = len(own_plan["delete"]) if own_plan else 0

    # The student's own datasets go BEFORE the account (VP-3): the account delete cascades the token row away, so
    # only now can a Hub that does not answer still be retried. Then nothing more is deleted and the teacher is told
    # to try again (or to go on without Hugging Face); what was already deleted stays deleted, and the retry finds it
    # gone.
    own = _erase_own_datasets(student_id, own_plan, proceed_without_hub=proceed_without_hub)
    own_plan = None     # the decrypted token goes no further

    def hub_unreachable(what: str, done: int, planned: int, stays: str, answer: str, wait_s: float,
                        already: str = "") -> HTTPException:
        logger.error("Student %s NOT deleted: Hugging Face stopped the erasure of %s (%s, %d of %d done)",
                     student_id, what, answer, done, planned)
        later = (_HUB_RATE_LIMITED_DE % max(1, -(-int(wait_s) // 60)) if answer == "rate_limited"
                 else "bitte in einigen Minuten erneut versuchen")
        # The class main.py renders as {"detail", "code"}: the teacher web offers „Ohne Hugging Face fortfahren“ on
        # this code. Imported here: the route tests stub app.auth.
        from app.auth import CodedHTTPException  # noqa: PLC0415
        return CodedHTTPException(
            status_code=503, code="hub_unreachable",
            detail=(
                f"Hugging Face hat beim Löschen der {what} nicht rechtzeitig geantwortet ({done} von {planned} "
                f"gelöscht). Das Konto wurde NICHT gelöscht — {later}. Oder „Ohne Hugging Face fortfahren“ wählen: "
                f"Dann wird das Konto gelöscht, und {stays}.{already}"
            ),
        )

    if own["stopped"] in ("unreachable", "rate_limited"):
        raise hub_unreachable(
            "Datensätze im eigenen Hugging-Face-Konto der Schülerin bzw. des Schülers", own["deleted"],
            planned_deletes, "die übrigen Datensätze bleiben im Hugging-Face-Konto der Schülerin bzw. des Schülers",
            own["stopped"], own["wait_s"])

    def unreadable(models: int = 0) -> HTTPException:
        return HTTPException(
            status_code=503,
            detail=(f"Das Datensatz-Register ist zurzeit nicht erreichbar ({own['deleted']} von {planned_deletes} "
                    "Datensätzen im eigenen Hugging-Face-Konto gelöscht). Das Konto wurde NICHT gelöscht — bitte in "
                    "einigen Minuten erneut versuchen." + _deleted_already_de(0, models)),
        )

    def refuse_when_withdrawn(models: int) -> None:
        """Before each organisation model and before the account: with ``requires_request``, a request withdrawn
        meanwhile stops the deletion here, naming what is already gone (``models`` of the organisation's)."""
        if not requires_request:
            return
        try:
            withdrawn = own["stopped"] == "withdrawn" or not open_deletion_request(student_id)
        except Exception as e:  # noqa: BLE001 - a register outage is the retryable refusal, never a bare 500 (RV2D-10)
            logger.error("Student %s NOT deleted: the request could not be read again (%s)", student_id,
                         type(e).__name__)
            raise unreadable(models)
        if withdrawn:
            already = _deleted_already_de(own["deleted"], models)
            raise HTTPException(status_code=409, detail=deletion_requests.NOT_OPEN_DE + already)

    if own["stopped"] == "unreadable":
        raise unreadable()

    # The organisation models the enumeration kept nothing back of: these are handed to the Hub.
    handed = {r for r, t, keep in candidates if keep is None and t == "model" and is_org_repo(r)}

    def refuse_without_hub(models: int, answer: str, wait_s: float) -> None:
        raise hub_unreachable(
            "Modelle der EduBotics-Organisation", models, len(handed),
            "die übrigen Modelle bleiben in der EduBotics-Organisation auf Hugging Face", answer, wait_s,
            _deleted_already_de(own["deleted"], 0))

    hf_failures, hf_attempted = _delete_student_hf_artifacts(
        student_id, (candidates, registry_readable), before_delete=refuse_when_withdrawn,
        hub_failed=None if proceed_without_hub else refuse_without_hub,
    )
    org_left = sum(1 for f in hf_failures if f["repo_id"] in handed)
    org_deleted = hf_attempted - org_left
    refuse_when_withdrawn(org_deleted)

    try:
        supabase.auth.admin.delete_user(student_id)
    except Exception as e:
        logger.error("delete_user failed: %s (%d own dataset(s) and %d organisation model(s) already deleted)", e,
                     own["deleted"], org_deleted)
        already = _deleted_already_de(own["deleted"], org_deleted)
        raise HTTPException(status_code=500,
                            detail="Konto konnte nicht gelöscht werden" + ("." + already if already else ""))

    own_repos = list(own["repos"])
    listed = {r["repo_id"].lower() for r in own_repos}     # one entry per dataset, in any case (RV2D-13)
    other = []
    for f in hf_failures:
        if f["reason"] in (_KEEP_OWN_NAMESPACE_DE, _OWN_WORKGROUP_DE):
            if f["repo_type"] == "dataset" and f["repo_id"].lower() in listed:
                continue    # its own outcome replaces the enumeration's "own account" report
            # A repo of the student's own account the plan did not act on: a workgroup's recording (RV2D-1), or one
            # the registry does not hold as a recording (a training's dataset).
            reason = (_OWN_SHARED_ACCOUNT_DE if shared else f["reason"] if f["reason"] == _OWN_WORKGROUP_DE
                      else _OWN_ONLY_TRAINED_DE if requested else f["reason"])
            listed.add(f["repo_id"].lower())
            own_repos.append({"repo_id": f["repo_id"], "outcome": "kept", "reason": reason})
        elif f["reason"] in (_KEEP_NOT_PROVEN_DE, _KEEP_WORKGROUP_DE):
            # Another account's repo: counted, never named (RV2D-14; OQ-RV3's list names the own account only).
            other.append(dict(f, repo_id=None))
        else:
            other.append(f)
    hf_failures = other + [{"repo_id": r["repo_id"], "repo_type": "dataset", "reason": r["reason"]}
                           for r in own_repos if r["outcome"] != "deleted"]
    hf_attempted += own["attempted"]

    # `ok` refers to the ACCOUNT deletion, which did succeed. HF erasure is
    # best-effort and must not block it — but it must also not be reported as
    # having happened when it did not. Until 2026-08-06 every failure (the
    # common one being a 403: we hold the PLATFORM token while the repo lives
    # in the STUDENT's namespace) was swallowed into a log line and this
    # endpoint answered a bare {"ok": true}, so a teacher discharging a GDPR
    # Art. 17 request was told the data was erased when it was not.
    answer = {"ok": True, "hf_erasure_complete": not hf_failures and hf_attempted > 0,
              "hf_failures": hf_failures, "hf_repos": own_repos}
    if hf_failures:
        logger.error("Student %s deleted but %d HF repo(s) NOT erased", student_id, len(hf_failures))
        answer["detail"] = _erasure_detail(own_repos, shared, len(other) - org_left, org_deleted, org_left)
    elif hf_attempted == 0 and shared:
        # A class account with nothing EduBotics may act on: the shared sentence, never „look there" (RV2D-9).
        answer["detail"] = _erasure_detail(own_repos, shared, 0, 0, 0)
    elif hf_attempted == 0:
        # Nothing failed — but nothing was tried either, because this student
        # had no registered HuggingFace dataset we are allowed to delete. That
        # is NOT the same as "erasure complete", and saying so would repeat the
        # exact overstatement this endpoint was fixed to stop making: recordings
        # pushed under a name that never reached the `datasets` registry are
        # invisible here and always were.
        logger.info(
            "Student %s deleted; no HF repos were enumerable, so HuggingFace "
            "was never contacted", student_id,
        )
        answer["detail"] = (
            "Das Konto wurde gelöscht. Für diese Schülerin/diesen Schüler "
            "waren keine HuggingFace-Datensätze registriert, die hier "
            "gelöscht werden können — es wurde deshalb nicht bei "
            "HuggingFace nachgefragt und nicht geprüft, ob dort noch Daten "
            "liegen. Bitte im HuggingFace-Konto der Schülerin/des Schülers "
            "nachsehen."
        )
    else:
        answer["detail"] = _erasure_detail(own_repos, shared, 0, org_deleted, 0)
    return answer


# ---------- Deletion requests (GDPR Art. 17, launch plan step 5) ----------


class DeletionRequestSummary(BaseModel):
    student_id: str
    username: str | None = None
    full_name: str | None = None
    classroom_id: str | None = None
    classroom_name: str | None = None
    requested_at: str
    # Art. 12(3): one calendar month after the request (services/deletion_requests.py).
    due_by: str | None = None


@router.get("/deletion-requests", response_model=list[DeletionRequestSummary])
def list_deletion_requests(teacher=Depends(get_current_teacher)):
    """The open deletion requests of the students in the caller's OWN classrooms,
    oldest (most urgent) first.

    Rule §4: no id comes from the request; both queries are scoped by the
    JWT-verified teacher (the classrooms by ``teacher_id``, the students by those
    classrooms). A student without a classroom is the admin's to confirm
    (``GET /admin/deletion-requests`` lists every open request)."""
    supabase = get_supabase()
    try:
        classrooms = (
            supabase.table("classrooms").select("id, name").eq("teacher_id", teacher["id"]).execute()
        ).data or []
        if not classrooms:
            return []
        names = {c["id"]: c.get("name") for c in classrooms}
        rows = (
            supabase.table("users")
            .select("id, username, full_name, classroom_id, deletion_requested_at")
            .in_("classroom_id", list(names))
            .eq("role", "student")
            .not_.is_("deletion_requested_at", "null")
            .order("deletion_requested_at", desc=False)
            .execute()
        ).data or []
    except Exception as exc:
        logger.warning("deletion-request list failed for teacher=%s: %s", teacher["id"], type(exc).__name__)
        raise HTTPException(status_code=500, detail=deletion_requests.LIST_FAILED_DE) from None
    return [
        DeletionRequestSummary(
            student_id=r["id"],
            username=r.get("username"),
            full_name=r.get("full_name"),
            classroom_id=r.get("classroom_id"),
            classroom_name=names.get(r.get("classroom_id")),
            requested_at=r["deletion_requested_at"],
            due_by=deletion_requests.due_by(r["deletion_requested_at"]),
        )
        for r in rows
        if r.get("deletion_requested_at") and r.get("classroom_id") in names
    ]


def open_deletion_request(user_id: str) -> str | None:
    """BLOCKING: the user's open request time, or None (no row, or no request)."""
    rows = (
        get_supabase().table("users").select("deletion_requested_at").eq("id", user_id).execute()
    ).data or []
    return rows[0].get("deletion_requested_at") if rows else None


@router.post("/deletion-requests/{student_id}/confirm")
def confirm_deletion_request(student_id: str, proceed_without_hub: bool = Query(default=False),
                             teacher=Depends(get_current_teacher)):
    """The teacher carries out a student's deletion request (owner decision
    „Teacher confirms"): the same full deletion as ``DELETE /students/{id}``, with
    its outcomes, but only while the request is still OPEN — a request the student
    withdrew while the dialog was up is refused with 409 and nothing is deleted,
    and one withdrawn while the deletion runs stops it before the next Hub call and
    before the account goes (409, naming what was already deleted; RVD-6).
    ``proceed_without_hub``: the teacher's explicit „Ohne Hugging Face fortfahren“."""
    _assert_student_owned(teacher["id"], student_id)
    if not open_deletion_request(student_id):
        raise HTTPException(status_code=409, detail=deletion_requests.NOT_OPEN_DE)
    logger.info("deletion request of student=%s confirmed by teacher=%s", student_id, teacher["id"])
    return erase_student_account(student_id, requires_request=True, proceed_without_hub=proceed_without_hub)


@router.post("/students/{student_id}/password")
def reset_student_password(
    student_id: str,
    req: PasswordReset,
    teacher=Depends(get_current_teacher),
):
    _assert_student_owned(teacher["id"], student_id)
    refusal = passwords.password_error_de(req.new_password, "student")
    if refusal:
        raise HTTPException(status_code=400, detail=refusal)
    supabase = get_supabase()
    try:
        supabase.auth.admin.update_user_by_id(
            student_id, {"password": req.new_password}
        )
    except Exception as e:
        if passwords.is_weak_password_error(e):
            raise HTTPException(status_code=400, detail=passwords.WEAK_PASSWORD_DE)
        logger.error("reset_student_password failed: %s", e)
        raise HTTPException(status_code=500, detail="Passwort konnte nicht gesetzt werden")
    return {"ok": True}


@router.post("/students/{student_id}/credits", response_model=CreditsResponse)
def adjust_credits(
    student_id: str,
    body: dict | None = Body(default=None),
    teacher=Depends(get_current_teacher),
):
    """Assign (delta > 0) or reclaim (delta < 0) a student's hours (§8.3). Only free
    hours can be reclaimed (P0064); a grouped student is managed through the group."""
    _assert_student_owned(teacher["id"], student_id)
    delta, request_id = parse_delta(body, 1000, credit_texts.TEACHER_DELTA_RANGE_DE)
    return CreditsResponse(**change_hours(teacher["id"], "student", student_id, delta, request_id,
                                          credit_texts.STUDENT_NOT_FOUND_DE))


@router.get("/students/{student_id}/credit-history")
def student_credit_history(
    student_id: str,
    before: int | None = Query(default=None),
    limit: int | None = Query(default=None),
    teacher=Depends(get_current_teacher),
):
    """The student's hour history (scope ``student``: its own account and every row about
    it as a group member) plus its newest 50 refused starts (§8.3)."""
    _assert_student_owned(teacher["id"], student_id)
    return history_payload("student", student_id, before, limit, refusals_user=student_id)


@router.get("/credit-history")
def own_credit_history(
    before: int | None = Query(default=None),
    limit: int | None = Query(default=None),
    teacher=Depends(get_current_teacher),
):
    """The teacher's own pool history (scope ``teacher``)."""
    return history_payload("teacher", teacher["id"], before, limit)


@router.post("/students/{student_id}/trainings/{training_id}/stop")
async def stop_student_training(student_id: str, training_id: int, teacher=Depends(get_current_teacher)):
    """„Training stoppen" (decision 13): the student's own „Abbrechen" path (§8.4) with
    the teacher's role. A training of another student is the same German 404 (P0002)."""
    import asyncio

    from app.services import stop_actions
    from app.services import training_texts_de as texts

    await asyncio.to_thread(_assert_student_owned, teacher["id"], student_id)
    return await stop_actions.stop(training_id, owner=student_id, actor=teacher["id"], role="teacher",
                                   note=texts.S32)


@router.get("/students/{student_id}/trainings/{training_id}/stop-preview")
async def student_training_stop_preview(student_id: str, training_id: int,
                                        teacher=Depends(get_current_teacher)):
    """The student preview's body for the teacher (same assert)."""
    import asyncio

    from app.routes.training import read_stop_preview

    await asyncio.to_thread(_assert_student_owned, teacher["id"], student_id)
    return await asyncio.to_thread(read_stop_preview, training_id, student_id)


@router.get("/students/{student_id}/trainings", response_model=list[TrainingSummary])
def list_student_trainings(
    student_id: str,
    teacher=Depends(get_current_teacher),
):
    _assert_student_owned(teacher["id"], student_id)
    supabase = get_supabase()
    result = (
        supabase.table("trainings")
        .select(
            "id, status, dataset_name, model_name, model_type, "
            "current_step, total_steps, current_loss, "
            "requested_at, terminated_at, error_message, log_url, "
            "workgroup_id, managed, reserved_hours, charged_hours, stop_requested_by_role, lost_seconds"
        )
        .eq("user_id", student_id)
        .order("requested_at", desc=True)
        .limit(100)
        .execute()
    )
    rows = result.data or []
    # Strip workgroup_id from the response model — internal only.
    return [TrainingSummary(**{k: v for k, v in t.items() if k != "workgroup_id"}) for t in rows]


# ---------- Mid-training checkpoints (leLab-comparison PR-5a) ----------
#
# The Modal worker uploads each intermediate checkpoint to the model repo
# as checkpoints/<step>/pretrained_model (watcher thread, save_freq
# default 20k). Teachers introspect them here via Hub list_repo_files —
# the same pattern leLab's jobs.py uses. TEACHER-ONLY diagnostics: the
# student flow stays one-click (no checkpoint selection).

_CKPT_PATH_RE = re.compile(r"^checkpoints/(\d+)/pretrained_model/config\.json$")
# (repo_id) -> (expires_unix, [steps]); 30 s TTL bounds Hub traffic when a
# teacher dashboard polls during a live run.
_ckpt_cache: dict[str, tuple[float, list[int]]] = {}
_CKPT_CACHE_TTL_S = 30.0


class TrainingCheckpoints(BaseModel):
    training_id: int
    model_name: str
    steps: list[int]


@router.get(
    "/students/{student_id}/trainings/{training_id}/checkpoints",
    response_model=TrainingCheckpoints,
)
def list_training_checkpoints(
    student_id: str,
    training_id: int,
    teacher=Depends(get_current_teacher),
):
    _assert_student_owned(teacher["id"], student_id)
    supabase = get_supabase()
    row = (
        supabase.table("trainings")
        .select("id, model_name, user_id")
        .eq("id", training_id)
        .limit(1)
        .execute()
    )
    if not row.data or row.data[0].get("user_id") != student_id:
        raise HTTPException(
            status_code=404,
            detail="Training nicht gefunden oder gehört nicht zu dieser "
                   "Schülerin/diesem Schüler.",
        )
    model_name = row.data[0]["model_name"]

    now = time.time()
    cached = _ckpt_cache.get(model_name)
    if cached and cached[0] > now:
        steps = cached[1]
    else:
        try:
            # SA-08: the platform token only on an organisation repo; any other
            # model name (a legacy row) is read anonymously.
            platform = (os.environ.get("HF_TOKEN") or None) if is_org_repo(model_name) else False
            files = HfApi(token=platform).list_repo_files(
                model_name, repo_type="model")
        except Exception:
            raise HTTPException(
                status_code=502,
                detail="Checkpoint-Liste konnte nicht von Hugging Face "
                       "geladen werden.",
            )
        steps = sorted(
            int(m.group(1))
            for f in files
            if (m := _CKPT_PATH_RE.match(f)) is not None
        )
        _ckpt_cache[model_name] = (now + _CKPT_CACHE_TTL_S, steps)

    return TrainingCheckpoints(
        training_id=training_id, model_name=model_name, steps=steps)


# ---------- Inference run records (leLab-comparison PR-5b, Cloud-Inferenz 048) ----------


class InferenceRunSummary(BaseModel):
    id: int
    policy_repo: str
    started_at: str | None
    duration_s: float | None
    exit_reason: str
    error_message_de: str
    created_at: str
    # Migration 048: 'cloud' (Cloud-Inferenz, written by the session sweep) or
    # 'jetson' (a run on the retired classroom Jetson, written before migration
    # 053; those rows stay readable). Teachers READ their students' cloud runs;
    # they cannot start one (students only, owner A-Q4).
    backend: str = "jetson"


@router.get(
    "/students/{student_id}/inference-runs",
    response_model=list[InferenceRunSummary],
)
def list_student_inference_runs(
    student_id: str,
    teacher=Depends(get_current_teacher),
):
    """Compact inference run records (Cloud-Inferenz; older rows from the retired classroom Jetson) for failure forensics."""
    _assert_student_owned(teacher["id"], student_id)
    supabase = get_supabase()
    result = (
        supabase.table("inference_runs")
        .select(
            "id, policy_repo, started_at, duration_s, exit_reason, "
            "error_message_de, created_at, backend"
        )
        .eq("student_user_id", student_id)
        .order("created_at", desc=True)
        .limit(50)
        .execute()
    )
    return [InferenceRunSummary(**r) for r in (result.data or [])]


# ---------- Roboter Studio: a student's programs + „Abgeben" (migration 040) ----------
#
# What a teacher sees (decision A3): (a) any of their students' CURRENT
# programs and (b) the snapshots the student deliberately submitted. Four
# reads, all German 404 (never 403 — no existence leakage), all behind
# _assert_student_owned FIRST and scoped on the row's own student column
# (workflows.owner_user_id / workflow_submissions.student_user_id).
# workflows.classroom_id is NEVER a filter here: a client sets it at create
# with no membership check, so keying on it would let one student's row show
# up under another teacher's classroom (Rule §4). A source-level test asserts
# these four bodies contain no "classroom_id" at all.


class StudentWorkflowSummary(BaseModel):
    id: str
    name: str
    description: str = ""
    code_language: str = ""
    created_at: str
    updated_at: str


class StudentWorkflowDocument(StudentWorkflowSummary):
    blockly_json: dict = Field(default_factory=dict)
    code_files: dict = Field(default_factory=dict)
    sim_scene: dict | None = None


class StudentSubmissionSummary(BaseModel):
    id: str
    workflow_id: str
    name: str
    code_language: str = ""
    note: str = ""
    submitted_at: str


class StudentSubmissionDocument(StudentSubmissionSummary):
    code_files: dict = Field(default_factory=dict)
    blockly_json: dict = Field(default_factory=dict)
    sim_scene: dict = Field(default_factory=dict)


@router.get(
    "/students/{student_id}/workflows",
    response_model=list[StudentWorkflowSummary],
)
def list_student_workflows(
    student_id: str,
    teacher=Depends(get_current_teacher),
):
    """The student's own non-template programs, newest first, summaries only."""
    _assert_student_owned(teacher["id"], student_id)
    supabase = get_supabase()
    result = (
        supabase.table("workflows")
        .select("id, name, description, code_language, created_at, updated_at")
        .eq("owner_user_id", student_id)
        .eq("is_template", False)
        .order("updated_at", desc=True)
        .limit(DEFAULT_LIST_LIMIT)
        .execute()
    )
    return [StudentWorkflowSummary(**r) for r in (result.data or [])]


@router.get(
    "/students/{student_id}/workflows/{workflow_id}",
    response_model=StudentWorkflowDocument,
)
def get_student_workflow(
    student_id: str,
    workflow_id: str,
    teacher=Depends(get_current_teacher),
):
    """One of the student's programs, with its document."""
    _assert_student_owned(teacher["id"], student_id)
    supabase = get_supabase()
    result = (
        supabase.table("workflows")
        .select("*")
        .eq("id", workflow_id)
        .eq("owner_user_id", student_id)
        .eq("is_template", False)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Programm nicht gefunden")
    return StudentWorkflowDocument(**result.data[0])


@router.get(
    "/students/{student_id}/submissions",
    response_model=list[StudentSubmissionSummary],
)
def list_student_submissions(
    student_id: str,
    teacher=Depends(get_current_teacher),
):
    """The student's „Abgaben", newest first, summaries only."""
    _assert_student_owned(teacher["id"], student_id)
    supabase = get_supabase()
    result = (
        supabase.table("workflow_submissions")
        .select("id, workflow_id, name, code_language, note, submitted_at")
        .eq("student_user_id", student_id)
        .order("submitted_at", desc=True)
        .limit(DEFAULT_LIST_LIMIT)
        .execute()
    )
    return [StudentSubmissionSummary(**r) for r in (result.data or [])]


@router.get(
    "/students/{student_id}/submissions/{submission_id}",
    response_model=StudentSubmissionDocument,
)
def get_student_submission(
    student_id: str,
    submission_id: str,
    teacher=Depends(get_current_teacher),
):
    """One „Abgabe" of the student, with its snapshot."""
    _assert_student_owned(teacher["id"], student_id)
    supabase = get_supabase()
    result = (
        supabase.table("workflow_submissions")
        .select("*")
        .eq("id", submission_id)
        .eq("student_user_id", student_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Abgabe nicht gefunden")
    return StudentSubmissionDocument(**result.data[0])


# ---------- Daily progress entries ----------
#
# Each entry is scoped to a single day (entry_date) under a classroom.
# - student_id present  -> per-student daily note
# - student_id absent   -> class-wide daily note
# UNIQUE (classroom_id, student_id, entry_date) is enforced in Postgres
# via two partial indexes (migration 004).


class ProgressEntryCreate(BaseModel):
    note: str = Field(..., min_length=1, max_length=4000)
    # ISO date string YYYY-MM-DD. Defaults to server "today" (UTC) when omitted.
    entry_date: str | None = None
    # Three mutually-exclusive scopes (CHECK constraint enforces no two
    # set simultaneously):
    #   student_id NULL, workgroup_id NULL  -> class-wide
    #   student_id set                       -> per-student
    #   workgroup_id set                     -> per-group
    student_id: str | None = None
    workgroup_id: str | None = None


class ProgressEntryPatch(BaseModel):
    note: str = Field(..., min_length=1, max_length=4000)


class ProgressEntrySummary(BaseModel):
    id: str
    classroom_id: str
    student_id: str | None = None
    workgroup_id: str | None = None
    entry_date: str
    note: str
    created_at: str
    updated_at: str


def _serialize_progress_entry(row: dict) -> ProgressEntrySummary:
    return ProgressEntrySummary(
        id=row["id"],
        classroom_id=row["classroom_id"],
        student_id=row.get("student_id"),
        workgroup_id=row.get("workgroup_id"),
        entry_date=str(row["entry_date"]),
        note=row["note"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _assert_entry_owned(teacher_id: str, entry_id: str) -> dict:
    supabase = get_supabase()
    result = (
        supabase.table("progress_entries").select("*").eq("id", entry_id).execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")
    entry = result.data[0]
    _assert_classroom_owned(teacher_id, entry["classroom_id"])
    return entry


def _assert_workgroup_in_classroom(
    teacher_id: str, classroom_id: str, workgroup_id: str
) -> None:
    """Workgroup must exist, belong to the teacher, and live in this classroom."""
    supabase = get_supabase()
    g = (
        supabase.table("workgroups")
        .select("classroom_id")
        .eq("id", workgroup_id)
        .execute()
    )
    if not g.data:
        raise HTTPException(status_code=404, detail="Arbeitsgruppe nicht gefunden")
    if g.data[0].get("classroom_id") != classroom_id:
        raise HTTPException(
            status_code=400, detail="Arbeitsgruppe gehört nicht zu dieser Klasse"
        )
    _assert_classroom_owned(teacher_id, classroom_id)


@router.get(
    "/classrooms/{classroom_id}/progress-entries",
    response_model=list[ProgressEntrySummary],
)
def list_progress_entries(
    classroom_id: str,
    student_id: str | None = None,
    workgroup_id: str | None = None,
    scope: str | None = None,  # "student" | "classroom" | "group"
    teacher=Depends(get_current_teacher),
):
    """List entries for a classroom.

    - no filter              -> all entries (student + group + class-wide)
    - student_id=<uuid>      -> only that student's entries
    - workgroup_id=<uuid>    -> only that group's entries
    - scope=classroom        -> only class-wide entries (both scope cols NULL)
    - scope=student          -> only student-scoped entries
    - scope=group            -> only group-scoped entries
    """
    _assert_classroom_owned(teacher["id"], classroom_id)
    supabase = get_supabase()
    q = supabase.table("progress_entries").select("*").eq("classroom_id", classroom_id)
    if student_id is not None:
        _assert_student_owned(teacher["id"], student_id)
        q = q.eq("student_id", student_id)
    elif workgroup_id is not None:
        _assert_workgroup_in_classroom(teacher["id"], classroom_id, workgroup_id)
        q = q.eq("workgroup_id", workgroup_id)
    elif scope == "classroom":
        q = q.is_("student_id", "null").is_("workgroup_id", "null")
    elif scope == "student":
        q = q.not_.is_("student_id", "null")
    elif scope == "group":
        q = q.not_.is_("workgroup_id", "null")
    rows = q.order("entry_date", desc=True).order("updated_at", desc=True).execute().data or []
    return [_serialize_progress_entry(r) for r in rows]


@router.post(
    "/classrooms/{classroom_id}/progress-entries",
    response_model=ProgressEntrySummary,
)
def create_progress_entry(
    classroom_id: str,
    req: ProgressEntryCreate,
    teacher=Depends(get_current_teacher),
):
    _assert_classroom_owned(teacher["id"], classroom_id)
    if req.student_id and req.workgroup_id:
        raise HTTPException(
            status_code=400,
            detail=(
                "Eintrag kann entweder einem Schüler oder einer Gruppe "
                "zugewiesen werden, aber nicht beidem."
            ),
        )
    if req.student_id:
        student = _assert_student_owned(teacher["id"], req.student_id)
        if student.get("classroom_id") != classroom_id:
            raise HTTPException(
                status_code=400,
                detail="Schüler gehört nicht zu dieser Klasse",
            )
    if req.workgroup_id:
        _assert_workgroup_in_classroom(teacher["id"], classroom_id, req.workgroup_id)

    payload: dict = {
        "classroom_id": classroom_id,
        "student_id": req.student_id,
        "workgroup_id": req.workgroup_id,
        "note": req.note.strip(),
    }
    if req.entry_date:
        payload["entry_date"] = req.entry_date

    supabase = get_supabase()
    try:
        result = supabase.table("progress_entries").insert(payload).execute()
    except Exception as e:
        msg = str(e).lower()
        if "duplicate" in msg or "unique" in msg:
            raise HTTPException(
                status_code=409,
                detail="Für diesen Tag existiert bereits ein Eintrag - bearbeite ihn stattdessen",
            )
        logger.error("create_progress_entry failed: %s", e)
        raise HTTPException(status_code=500, detail="Eintrag konnte nicht erstellt werden")
    return _serialize_progress_entry(result.data[0])


@router.patch(
    "/progress-entries/{entry_id}", response_model=ProgressEntrySummary
)
def patch_progress_entry(
    entry_id: str,
    req: ProgressEntryPatch,
    teacher=Depends(get_current_teacher),
):
    _assert_entry_owned(teacher["id"], entry_id)
    supabase = get_supabase()
    try:
        result = (
            supabase.table("progress_entries")
            .update({"note": req.note.strip()})
            .eq("id", entry_id)
            .execute()
        )
    except Exception as e:
        logger.error("patch_progress_entry failed: %s", e)
        raise HTTPException(status_code=500, detail="Eintrag konnte nicht aktualisiert werden")
    return _serialize_progress_entry(result.data[0])


@router.delete("/progress-entries/{entry_id}")
def delete_progress_entry(
    entry_id: str, teacher=Depends(get_current_teacher)
):
    _assert_entry_owned(teacher["id"], entry_id)
    supabase = get_supabase()
    supabase.table("progress_entries").delete().eq("id", entry_id).execute()
    return {"ok": True}



