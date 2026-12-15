"""Datasets registry — discovery layer for HF Hub datasets.

Why this exists: nothing in Supabase tracked HF datasets before migration
011. Without it, group siblings cannot discover datasets uploaded by other
group members because the React DatasetSelector queried only their own HF
namespace via the ROS service `/training/get_dataset_list`.

This registry is purely for *discovery*. The HF repo itself is owned by
the student's HF user (`<username>/<task>` or `EduBotics-Solutions/<...>`)
and access is governed by HF's own visibility rules. The registry stores
the repo_id + display metadata so a group sibling's React app can list
peer-uploaded datasets and pass the same `repo_id` to /trainings/start.

Auto-share with the owner's current group at registration time matches
the user's mental model ("everything I upload is shared with my group").
A student can leave the group and the row's workgroup_id stays so former
members keep historical visibility (lifecycle policy, see plan).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from huggingface_hub import HfApi
from huggingface_hub.utils import RepositoryNotFoundError
from pydantic import BaseModel, Field, field_validator

from app.auth import get_current_user, get_user_profile
from app.services.hf_identity import is_denied_author, namespace_of, proven_hf_username
from app.services.supabase_client import get_supabase

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/datasets", tags=["datasets"])

DEFAULT_LIST_LIMIT = 100
MAX_LIST_LIMIT = 500


# ---------- Models ----------


class DatasetRegister(BaseModel):
    hf_repo_id: str = Field(..., min_length=3, max_length=200)
    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    episode_count: int | None = Field(default=None, ge=0, le=10_000_000)
    # Cap at PostgreSQL int4 max (2,147,483,647): the datasets.total_frames
    # column is INTEGER, so a larger value (the old le=1e10 accepted up to
    # 10e9) passed Pydantic + the BIGINT RPC arg and then raised an
    # uncaught 22003 numeric_value_out_of_range at the INSERT → HTTP 500.
    # Realistic classroom datasets are far below int4 max; reject oversized
    # values at the API boundary instead of widening the column.
    total_frames: int | None = Field(default=None, ge=0, le=2_147_483_647)
    fps: int | None = Field(default=None, ge=1, le=240)
    robot_type: str | None = Field(default=None, max_length=64)

    @field_validator("hf_repo_id")
    @classmethod
    def _shape(cls, v: str) -> str:
        if "/" not in v or v.startswith("/") or v.endswith("/"):
            raise ValueError("hf_repo_id must be in 'owner/repo' form")
        return v


class DatasetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class DatasetResponse(BaseModel):
    id: str
    owner_user_id: str
    workgroup_id: str | None
    hf_repo_id: str
    name: str
    description: str
    episode_count: int | None = None
    total_frames: int | None = None
    fps: int | None = None
    robot_type: str | None = None
    created_at: str
    updated_at: str
    is_owned: bool
    is_group_shared: bool


class DatasetSyncResult(BaseModel):
    hf_username: str
    total_found: int
    registered: int
    already_known: int


# ---------- Helpers ----------


def _serialize(row: dict, *, viewer_id: str) -> DatasetResponse:
    return DatasetResponse(
        id=row["id"],
        owner_user_id=row["owner_user_id"],
        workgroup_id=row.get("workgroup_id"),
        hf_repo_id=row["hf_repo_id"],
        name=row["name"],
        description=row.get("description", ""),
        episode_count=row.get("episode_count"),
        total_frames=row.get("total_frames"),
        fps=row.get("fps"),
        robot_type=row.get("robot_type"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        is_owned=(row["owner_user_id"] == viewer_id),
        is_group_shared=bool(row.get("workgroup_id")),
    )


def _hf_repo_author(repo_id: str) -> str | None:
    """Return the HF author (owner) of a dataset repo or None on failure.

    Used by the ownership pre-check in register_dataset: we won't let a
    student register `peer/peer-repo` against their own quota / group
    pool. Distinguish "definitely not found" (None) from transient
    errors (re-raise) so the caller can surface either a 400 or a 502.

    The author returned by dataset_info() is the actual owner namespace
    on HF Hub — what HfApi.whoami(token=<peer>) would return for the
    peer. Parsing repo_id is NOT sufficient: HF lets users set up
    org-namespaced repos and that org might not match the first slash
    component.
    """
    # SA-08: ANONYMOUS (token=False). The platform token can read repositories
    # no student owns (the organisation's private datasets, whatever its own
    # account sees); with it this lookup was an existence oracle for them. A
    # student's own private dataset was never readable by it either.
    api = HfApi(token=False)
    try:
        info = api.dataset_info(repo_id)
    except RepositoryNotFoundError:
        return None
    # huggingface_hub.DatasetInfo exposes `author` (top-level owner). On
    # private projects or older SDK versions, fall back to splitting
    # repo_id — the migration target SDK pins `author` so this is just
    # defensive coverage for older test stubs.
    author = getattr(info, "author", None)
    if author:
        return str(author)
    if "/" in repo_id:
        return repo_id.split("/", 1)[0]
    return None


_NOT_YOURS_DE = (
    "Dieses Dataset gehört nicht zu deinem HuggingFace-Konto. "
    "Du kannst nur eigene Datasets registrieren."
)


def _map_register_dataset_error(exc: Exception) -> HTTPException:
    """Convert Postgres SQLSTATEs from register_dataset_safe to HTTP.

    Migration 026 raises:
      P0034 → 403  HF-author anchor mismatch (the IDOR block)
      P0002 → 404  user row not found (auth.users / public.users skew)
    Anything else surfaces as a 500 so an operator notices.
    """
    msg = str(exc)
    if "P0034" in msg:
        return HTTPException(status_code=403, detail=_NOT_YOURS_DE)
    if "P0002" in msg:
        return HTTPException(
            status_code=404,
            detail="Benutzerkonto nicht gefunden.",
        )
    logger.error("register_dataset_safe RPC failed: %s", msg)
    return HTTPException(
        status_code=500,
        detail="Datensatz konnte nicht gespeichert werden.",
    )


# ---------- Endpoints ----------


@router.get("", response_model=list[DatasetResponse])
def list_datasets(
    user=Depends(get_current_user),
    limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT),
    offset: int = Query(0, ge=0),
) -> list[DatasetResponse]:
    """Returns own datasets + datasets shared with the caller's group(s).

    Uses workgroup_memberships so former group members keep historical
    visibility (lifecycle policy: trainings/datasets stay readable after
    a student leaves the group).
    """
    supabase = get_supabase()
    profile = get_user_profile(str(user.id))

    own_rows = (
        supabase.table("datasets")
        .select("*")
        .eq("owner_user_id", user.id)
        .order("updated_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    ).data or []

    # Group-shared rows from any group the caller is/was a member of.
    member_rows = (
        supabase.table("workgroup_memberships")
        .select("workgroup_id")
        .eq("user_id", user.id)
        .execute()
    ).data or []
    group_ids = [m["workgroup_id"] for m in member_rows]
    # Fall back to current workgroup_id if the audit table is empty (covers
    # the corner case where a row was inserted before the migration ran in
    # an integration environment).
    if not group_ids and profile.get("workgroup_id"):
        group_ids = [profile["workgroup_id"]]

    group_rows: list[dict] = []
    if group_ids:
        group_rows = (
            supabase.table("datasets")
            .select("*")
            .in_("workgroup_id", group_ids)
            .order("updated_at", desc=True)
            .range(0, MAX_LIST_LIMIT - 1)
            .execute()
        ).data or []

    seen: set[str] = set()
    merged: list[dict] = []
    for r in own_rows + group_rows:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        merged.append(r)

    viewer_id = str(user.id)
    return [_serialize(r, viewer_id=viewer_id) for r in merged]


@router.post("", response_model=DatasetResponse)
def register_dataset(
    payload: DatasetRegister, user=Depends(get_current_user)
) -> DatasetResponse:
    """Register a freshly uploaded HF dataset.

    Idempotent: the UNIQUE (owner_user_id, hf_repo_id) constraint means
    re-registering the same repo updates instead of duplicating. The
    upsert + author-anchor check is delegated to migration 026's
    register_dataset_safe RPC so that two concurrent first-time POSTs
    from the same student cannot each pass a "no prior author" check
    and create two rows with different HF authors (the V1 audit MEDIUM,
    deferred — see migration 026 header).
    """
    # SA-08: the platform's organisation, the platform token's own account and
    # the upstream example namespaces are never a student's — refused before any
    # Hub call (no oracle) and again on the canonical author below; migration
    # 059's datasets trigger is the database floor.
    if is_denied_author(namespace_of(payload.hf_repo_id)):
        raise HTTPException(status_code=403, detail=_NOT_YOURS_DE)

    # Validate the HF repo exists AND fetch its canonical author. The
    # author check is the IDOR fix: pre-check we accepted any repo a
    # student typed, so a student could register `peer-username/peer-
    # repo` and burn their workgroup's credit pool on a peer's data.
    # Now we require author == student's known HF author (trust-on-
    # first-use anchored in the datasets row; enforced atomically inside
    # the migration-026 RPC).
    try:
        repo_author = _hf_repo_author(payload.hf_repo_id)
    except Exception as e:
        logger.warning(
            "HF dataset_info check failed for %s: %s",
            payload.hf_repo_id, e,
        )
        raise HTTPException(
            status_code=502,
            detail=(
                "HuggingFace Hub ist gerade nicht erreichbar — bitte gleich "
                "noch einmal versuchen."
            ),
        )
    if repo_author is None:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Datensatz '{payload.hf_repo_id}' wurde auf HuggingFace Hub "
                "nicht gefunden."
            ),
        )
    if is_denied_author(repo_author):
        raise HTTPException(status_code=403, detail=_NOT_YOURS_DE)

    profile = get_user_profile(str(user.id))
    workgroup_id = profile.get("workgroup_id")

    supabase = get_supabase()

    # Atomic upsert + anchor-check via the SECURITY DEFINER RPC. The
    # RPC takes a row-lock on public.users for p_user_id so that two
    # concurrent first-time registrations from the same student
    # serialise — the second one observes the just-inserted anchor and
    # either confirms or raises P0034 → 403.
    try:
        result = supabase.rpc(
            "register_dataset_safe",
            {
                "p_user_id": str(user.id),
                "p_hf_repo_id": payload.hf_repo_id,
                "p_hf_author": repo_author,
                "p_workgroup_id": workgroup_id,
                "p_name": payload.name,
                "p_description": payload.description,
                "p_episode_count": payload.episode_count,
                "p_total_frames": payload.total_frames,
                "p_fps": payload.fps,
                "p_robot_type": payload.robot_type,
            },
        ).execute()
    except Exception as exc:
        if "P0034" in str(exc):
            logger.warning(
                "register_dataset IDOR-block user=%s repo=%s repo_author=%s",
                user.id, payload.hf_repo_id, repo_author,
            )
        raise _map_register_dataset_error(exc)

    # supabase-py returns the RPC's RETURNS public.datasets row as a
    # dict (RETURNS row → JSONB on PostgREST). The shape matches the
    # .select('*') output that _serialize() expects.
    row = result.data
    if isinstance(row, list):
        # supabase-py historically wraps single-row composite returns
        # in a list; tolerate both shapes for forward compatibility.
        row = row[0] if row else None
    if not row:
        raise HTTPException(
            status_code=500, detail="Datensatz konnte nicht gespeichert werden."
        )
    return _serialize(row, viewer_id=str(user.id))


@router.post("/sync", response_model=DatasetSyncResult)
def sync_datasets(user=Depends(get_current_user)) -> DatasetSyncResult:
    """Register every HF dataset under the caller's linked hf_username.

    The reliable, on-demand replacement for the old "hope the upload-success
    ROS event fired" client auto-registration (which silently dropped a
    dataset whenever the rosbridge reconnect raced or the access token wasn't
    in Redux at that instant). Self-only: enumerates ONLY the caller's own HF
    namespace (author == their hf_username) and registers each missing repo via
    register_dataset_safe — the same SECURITY DEFINER RPC the live POST uses,
    so the author anchor is set/enforced and a peer's repo can never be pulled
    in once the anchor exists.

    The namespace is the PROVEN name only (SA-08, 2026-11-13): the account
    Hugging Face reported for the student's own stored token
    (``user_hf_credentials.hf_username``, written by PUT /me/hf-token). Without
    a stored token there is nothing to sync (400), and the listing is anonymous,
    so only public datasets are found. A student with an open deletion request
    is refused (409): the erasure deletes only what was registered before the
    request (routes/teacher.py::_own_namespace_plan). Returns the discovery
    tallies so the UI can say "N neue Datensätze synchronisiert".
    """
    profile = get_user_profile(str(user.id))
    if profile.get("deletion_requested_at"):
        raise HTTPException(
            status_code=409,
            detail=(
                "Solange deine Löschanfrage offen ist, werden keine Datensätze synchronisiert. "
                "Ziehst du sie zurück, geht es wieder."
            ),
        )
    supabase = get_supabase()
    # SA-08: only the PROVEN name — the account Hugging Face reported for the
    # student's own stored token — drives discovery. users.hf_username alone may
    # be a legacy self-asserted value (PATCH /me before 2026-11-13).
    try:
        hf_username = proven_hf_username(supabase, str(user.id))
    except Exception as exc:
        logger.warning("sync_datasets: proven name lookup failed for user=%s: %s", user.id, type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Dein Hugging-Face-Konto konnte gerade nicht gelesen werden. Bitte gleich erneut versuchen.",
        ) from None
    if not hf_username:
        raise HTTPException(
            status_code=400,
            detail=(
                "Bitte speichere zuerst dein Hugging-Face-Token auf der "
                "Startseite, dann erneut synchronisieren."
            ),
        )
    if is_denied_author(hf_username):
        # Never a student's: an upstream example namespace, the platform's
        # organisation or the platform token's own account.
        raise HTTPException(
            status_code=400,
            detail=(
                "Diese Benutzer-ID ist nicht zulässig (System- oder "
                "Beispielkonto)."
            ),
        )

    # SA-08: ANONYMOUS listing — public datasets only. With the platform token
    # this listed every private dataset that token can see under that author.
    api = HfApi(token=False)
    try:
        hf_datasets = list(api.list_datasets(author=hf_username, limit=500))
    except Exception as exc:
        logger.warning(
            "sync_datasets list_datasets(author=%s) failed: %s", hf_username, exc
        )
        raise HTTPException(
            status_code=502,
            detail=(
                "HuggingFace Hub ist gerade nicht erreichbar — bitte gleich "
                "noch einmal versuchen."
            ),
        )

    already = {
        r["hf_repo_id"]
        for r in (
            supabase.table("datasets")
            .select("hf_repo_id")
            .eq("owner_user_id", str(user.id))
            .execute()
        ).data or []
        if r.get("hf_repo_id")
    }
    workgroup_id = profile.get("workgroup_id")

    total_found = 0
    registered = 0
    already_known = 0
    for ds in hf_datasets:
        repo_id = getattr(ds, "id", None) or getattr(ds, "repo_id", None)
        if not repo_id or "/" not in repo_id:
            continue
        # Defensive: only register repos actually owned by the caller's author
        # (list_datasets(author=...) should already guarantee this).
        if repo_id.split("/", 1)[0].lower() != hf_username.lower():
            continue
        total_found += 1
        if repo_id in already:
            already_known += 1
            continue
        try:
            supabase.rpc(
                "register_dataset_safe",
                {
                    "p_user_id": str(user.id),
                    "p_hf_repo_id": repo_id,
                    "p_hf_author": hf_username,
                    "p_workgroup_id": workgroup_id,
                    "p_name": repo_id.split("/", 1)[-1],
                    "p_description": "",
                    "p_episode_count": None,
                    "p_total_frames": None,
                    "p_fps": None,
                    "p_robot_type": None,
                },
            ).execute()
            registered += 1
        except Exception as exc:
            # P0034 = anchor mismatch (e.g. the student re-linked a different
            # hf_username after registering under the old one). Log + skip so
            # the remaining repos still register.
            logger.warning(
                "sync_datasets register %s for user=%s failed: %s",
                repo_id, user.id, exc,
            )
            continue

    logger.info(
        "sync_datasets user=%s hf=%s found=%d registered=%d known=%d",
        user.id, hf_username, total_found, registered, already_known,
    )
    return DatasetSyncResult(
        hf_username=hf_username,
        total_found=total_found,
        registered=registered,
        already_known=already_known,
    )


@router.patch("/{dataset_id}", response_model=DatasetResponse)
def update_dataset(
    dataset_id: str,
    payload: DatasetUpdate,
    user=Depends(get_current_user),
) -> DatasetResponse:
    supabase = get_supabase()
    existing = (
        supabase.table("datasets")
        .select("*")
        .eq("id", dataset_id)
        .eq("owner_user_id", user.id)
        .execute()
    )
    if not existing.data:
        raise HTTPException(status_code=404, detail="Datensatz nicht gefunden")

    update_fields: dict = {}
    if payload.name is not None:
        update_fields["name"] = payload.name
    if payload.description is not None:
        update_fields["description"] = payload.description
    if not update_fields:
        raise HTTPException(status_code=400, detail="Keine Änderungen")

    result = (
        supabase.table("datasets")
        .update(update_fields)
        .eq("id", dataset_id)
        .eq("owner_user_id", user.id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Datensatz nicht gefunden")
    return _serialize(result.data[0], viewer_id=str(user.id))


@router.delete("/{dataset_id}")
def delete_dataset(dataset_id: str, user=Depends(get_current_user)) -> dict:
    """Delete the registry row only.

    The HF Hub repo itself is intentionally untouched — the student
    decides via their HF account whether to drop the actual dataset.
    """
    supabase = get_supabase()
    supabase.table("datasets").delete().eq("id", dataset_id).eq(
        "owner_user_id", user.id
    ).execute()
    return {"ok": True}
