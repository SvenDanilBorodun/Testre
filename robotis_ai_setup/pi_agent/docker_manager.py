"""Docker Compose lifecycle management for the EduBotics Pi-Agent (arm64).

Port of ``robotis_ai_setup/gui/app/docker_manager.py`` shed of every WSL2
bit: every ``docker`` call is NATIVE (no ``wsl -d EduBotics -- docker …``
wrapper), because the Pi runs Docker Engine directly. The image-digest
pre-check is flipped from ``linux/amd64`` to ``linux/arm64`` in BOTH the
legacy single-digest probe (``_get_remote_manifest_digest``) and the
set-membership machinery (``_parse_digest_candidates`` /
``_get_remote_digest_candidates``), reusing the arm64 twins the retired
Jetson agent carried.

Two lifecycle laws distinguish this from the GUI:

  1. **Two tiers.** The ``physical_ai_manager`` is ALWAYS on (it serves the
     wizard + the ``/api/system`` proxy — it IS the GUI on the Pi). Only the
     robot tier (``open_manipulator`` + ``physical_ai_server``) is
     student-owned and comes up on „Umgebung starten".
  2. **NEVER ``compose down``.** ``down`` deletes the ``ros_net`` network,
     which severs the agent's gateway HTTP listener (the proxy target) and
     drops the always-on manager. Every teardown — stop, pre-scan cleanup,
     even factory reset — uses ``stop`` + ``rm -f`` on named services only.
     The graceful ``stop`` (SIGTERM) still lets ``open_manipulator``'s
     entrypoint run its torque-disable trap before exit (Rule §2 preserved).

The compose driver runs with a SCRUBBED environment (like the retired
Jetson agent) so the systemd unit's ``EDUBOTICS_AGENT_TOKEN`` / secrets never leak
into container processes; compose reads every ``${VAR}`` from ``--env-file``.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import time
from typing import Optional

from . import config_generator, robot_key
from .constants import (
    ALL_IMAGES,
    COMPOSE_FILE,
    DOCKER_STARTUP_TIMEOUT,
    ENV_FILE,
    IMAGE_CODE_RUNNER,
    IMAGE_FRESHNESS_WARN_DAYS,
    IMAGE_NAMES,
    IMAGE_OPEN_MANIPULATOR,
    IMAGE_PHYSICAL_AI_MANAGER,
    IMAGE_PHYSICAL_AI_SERVER,
    IMAGE_TAG,
    LAST_PULL_FILE,
    MANIFEST_INSPECT_TIMEOUT,
    NETWORK_PROBE_TIMEOUT,
    REGISTRY,
    REGISTRY_FALLBACK,
    SKIP_AUTO_PULL,
)

# Compose service / container names (the opi compose sets container_name to
# match, exactly like the student file). The manager is the always-on tier; the
# other three are the student-owned robot tier — the arm, the ROS node and the
# Roboter Studio code sandbox, which is started and stopped WITH the arm and
# never with the manager (it is useless without the server it talks to).
MANAGER_SERVICE = "physical_ai_manager"
_ROBOT_TIER = ("open_manipulator", "physical_ai_server", "code_runner")
_ALL_SERVICES = ("open_manipulator", "physical_ai_server", "physical_ai_manager",
                 "code_runner")

# docker-compose service name → the pinned image it runs. Lets update logic
# reason about exactly which image(s) a service touches.
_SERVICE_IMAGE = {
    "open_manipulator": IMAGE_OPEN_MANIPULATOR,
    "physical_ai_server": IMAGE_PHYSICAL_AI_SERVER,
    "physical_ai_manager": IMAGE_PHYSICAL_AI_MANAGER,
    "code_runner": IMAGE_CODE_RUNNER,
}

# The three persistent DATA volumes of the opi compose. Compose prefixes them
# with the project name at create time (e.g. edubotics_huggingface_cache), so
# factory_reset matches by suffix against `docker volume ls`.
#
# The compose declares a FOURTH volume, code_runner_ipc, which is DELIBERATELY
# not here: it holds only the two unix sockets between physical_ai_server and
# code_runner (rpc.sock, runner.sock), both unlinked before bind by their
# owners, so a stale volume is harmless and a reset that deleted it would only
# race a running stack. Nothing a student made lives in it.
EDUBOTICS_DATA_VOLUME_SUFFIXES = (
    "ai_workspace",
    "huggingface_cache",
    "edubotics_calib",
)

# Per-attempt pull timeout. Larger than the retired Jetson agent's 180 s because the
# arm64 opi server image is one ~5-6 GB layer that a slow classroom link needs
# minutes to fetch; `docker pull` resumes from cached layers on retry so a
# timeout-then-retry is cheap. Override with EDUBOTICS_PULL_ATTEMPT_TIMEOUT_S.
_PULL_ATTEMPT_TIMEOUT_S = 600


class DockerError(Exception):
    """Raised when a Docker operation fails."""


# ── subprocess plumbing (native docker, scrubbed env) ────────────────────────


def _scrubbed_env() -> dict:
    """Process env for docker/compose subprocesses with secrets removed.

    SECURITY: the systemd unit's EnvironmentFile injects EDUBOTICS_AGENT_TOKEN
    (and possibly a Supabase JWT secret) into the agent's env. Without
    scrubbing, `docker compose up` would inherit them and a container could
    exfiltrate them. Compose reads every ${VAR} it needs from `--env-file`, so
    keep only the shell essentials + any DOCKER_* (non-default socket/context/
    auth config) passthrough.

    NOT module-local despite the underscore: `agent.py::_validate_compose_file`
    (the `docker compose config -q` gate in front of the compose self-repair)
    calls it too, module-qualified. It has to — the unit's
    `EnvironmentFile=-/etc/edubotics/.env` puts the whole managed .env in the
    agent's os.environ, so an unscrubbed gate interpolates from it and one
    malformed local value (measured: EDUBOTICS_BIND_HOST='a b') refuses the
    repair for good. Keep this the ONE allowlist; a second copy could only drift.
    """
    keep = ("PATH", "HOME", "LANG", "LC_ALL")
    return {
        k: v for k, v in os.environ.items()
        if k in keep or k.startswith("DOCKER_")
    }


def _docker(*args: str) -> list[str]:
    """Build a native ``docker <args…>`` command (no WSL wrapper)."""
    return ["docker", *args]


def _compose(*args: str) -> list[str]:
    """Build ``docker compose -f <opi compose> [--env-file <.env>] <args…>``.

    The ``--env-file`` is added only when the file exists, mirroring the GUI —
    otherwise compose errors before we've had a chance to create it. Relative
    bind-mounts in the compose file resolve against the compose file's
    directory (the project dir), which setup.sh lays out under /opt/edubotics.
    """
    cmd = ["docker", "compose", "-f", COMPOSE_FILE]
    if os.path.isfile(ENV_FILE):
        cmd.extend(["--env-file", ENV_FILE])
    cmd.extend(args)
    return cmd


# ── Registry reachability + digest helpers (arm64) ───────────────────────────


def _registry_host(registry: str) -> str:
    """The DNS host to TCP-probe for a registry value. A host-bearing value
    (``ghcr.io/<owner>``) probes that host; a bare owner (``nettername``) means
    Docker Hub (``registry-1.docker.io``)."""
    first = registry.split("/", 1)[0]
    if "." in first or ":" in first or first == "localhost":
        return first.split(":", 1)[0]
    return "registry-1.docker.io"


def _host_reachable(host: str, timeout: int = NETWORK_PROBE_TIMEOUT) -> bool:
    """Plain TCP probe to ``host:443``. False on any DNS/connection/timeout."""
    try:
        with socket.create_connection((host, 443), timeout=timeout):
            return True
    except (OSError, socket.timeout):
        return False


def is_registry_reachable(timeout: int = NETWORK_PROBE_TIMEOUT) -> bool:
    """True if EITHER the primary (GHCR) or fallback (Docker Hub) host answers.
    Used to short-circuit the pull loop when the classroom is offline."""
    if _host_reachable(_registry_host(REGISTRY), timeout):
        return True
    if REGISTRY_FALLBACK and _host_reachable(_registry_host(REGISTRY_FALLBACK), timeout):
        return True
    return False


def _fallback_ref(image: str) -> Optional[str]:
    """Map a PRIMARY (GHCR) image ref to its Docker Hub twin, or None if it
    isn't a primary-registry ref. Exact prefix swap (not split('/'), which
    mis-parses a two-segment ghcr.io/<owner> registry)."""
    if not REGISTRY_FALLBACK or REGISTRY_FALLBACK == REGISTRY:
        return None
    prefix = REGISTRY + "/"
    if not image.startswith(prefix):
        return None
    return REGISTRY_FALLBACK + "/" + image[len(prefix):]


def _ref_tag(image: str) -> str:
    """The tag of a full image ref (``registry/name:tag``).

    Splits on the LAST path segment first, so neither a registry port
    (``host:5000/name:tag``) nor the two-segment ``ghcr.io/<owner>`` prefix can
    be mistaken for the tag — the same class of parsing bug ``_fallback_ref``
    avoids by prefix-swapping instead of ``split('/')``."""
    last = image.rsplit("/", 1)[-1]
    return last.split(":", 1)[1] if ":" in last else "latest"


def _get_local_repo_digest(image: str) -> Optional[str]:
    """Return the locally-cached image's RepoDigest (bare ``sha256:…``), or
    None if the image isn't present locally / has no digest attached."""
    try:
        result = subprocess.run(
            _docker("image", "inspect", image,
                    "--format", "{{range .RepoDigests}}{{.}}|{{end}}"),
            capture_output=True, text=True, timeout=10, env=_scrubbed_env(),
        )
        if result.returncode != 0:
            return None
        for entry in result.stdout.strip().rstrip("|").split("|"):
            if "@sha256:" in entry:
                return entry.split("@", 1)[1]
        return None
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None


def _get_remote_manifest_digest(
    image: str,
    timeout: int = MANIFEST_INSPECT_TIMEOUT,
) -> Optional[str]:
    """Return the registry-side platform manifest digest for the **linux/arm64**
    variant of ``image``, or None on any error.

    Flipped from the GUI's linux/amd64: the Pi pulls the arm64 child manifest.
    This is the LEGACY single-digest probe, kept only as the fallback for
    ``_remote_digest_candidates_for_ref``.
    """
    try:
        result = subprocess.run(
            _docker("manifest", "inspect", image),
            capture_output=True, text=True, timeout=timeout, env=_scrubbed_env(),
        )
        if result.returncode != 0:
            return None
        data = json.loads(result.stdout)
    except (FileNotFoundError, subprocess.TimeoutExpired, ValueError):
        return None

    manifests = data.get("manifests")
    if isinstance(manifests, list):
        for entry in manifests:
            platform = entry.get("platform", {})
            if (
                platform.get("architecture") == "arm64"
                and platform.get("os") == "linux"
            ):
                digest = entry.get("digest")
                if isinstance(digest, str) and digest.startswith("sha256:"):
                    return digest
        return None
    digest = data.get("digest")
    if isinstance(digest, str) and digest.startswith("sha256:"):
        return digest
    return None


_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")


def _parse_digest_candidates(text: str) -> set:
    """Extract every sha256 digest from ``docker buildx imagetools inspect``
    output. The set contains the manifest-LIST digest (what RepoDigests records
    for an image pulled by tag from a buildx push) AND every per-platform child
    digest, so a local RepoDigest of either shape can match. Arch-neutral (all
    digests are collected regardless of platform)."""
    return set(_DIGEST_RE.findall(text or ""))


def _remote_digest_candidates_for_ref(
    image: str,
    timeout: int = MANIFEST_INSPECT_TIMEOUT,
) -> set:
    """Probe ONE registry ref for its digest candidate set — empty on any error.

    Primary probe: ``docker buildx imagetools inspect`` (one registry
    round-trip, no layer downloads), which names BOTH the manifest-list digest
    and the per-platform child digests. This matters: a buildx-pushed image's
    local RepoDigest is the LIST digest, while the legacy probe returns the
    arm64 CHILD digest — a fixed pair never matched, so set membership is the
    only correct comparison. Falls back to the legacy single-digest probe.
    """
    try:
        result = subprocess.run(
            _docker("buildx", "imagetools", "inspect", image),
            capture_output=True, text=True, timeout=timeout, env=_scrubbed_env(),
        )
        if result.returncode == 0:
            candidates = _parse_digest_candidates(result.stdout)
            if candidates:
                return candidates
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    digest = _get_remote_manifest_digest(image, timeout=timeout)
    return {digest} if digest else set()


def _get_remote_digest_candidates(
    image: str,
    timeout: int = MANIFEST_INSPECT_TIMEOUT,
) -> set:
    """Registry-side digest candidate set for ``image``, trying the PRIMARY ref
    (GHCR) first and the digest-identical Docker Hub twin second.

    Because the images are dual-pushed via ``docker buildx imagetools create``
    (a content-addressed copy), the manifest digest is byte-identical on both
    registries — so a local RepoDigest from EITHER registry matches this set.
    """
    candidates = _remote_digest_candidates_for_ref(image, timeout)
    if candidates:
        return candidates
    fb = _fallback_ref(image)
    if fb is not None:
        return _remote_digest_candidates_for_ref(fb, timeout)
    return set()


def _image_is_current(image: str, remote_candidates: Optional[set] = None) -> bool:
    """Whether the locally-present ``image`` already matches the registry, so a
    pull would be a no-op. A missing local digest or a non-matching one → pull."""
    digest = _get_local_repo_digest(image)
    if digest is None:
        return False
    if remote_candidates is None:
        remote_candidates = _get_remote_digest_candidates(image)
    return digest in remote_candidates


def _image_present_locally(image: str) -> bool:
    """True if ``image`` exists in the local Docker store."""
    try:
        result = subprocess.run(
            _docker("image", "inspect", image, "--format", "{{.Id}}"),
            capture_output=True, text=True, timeout=10, env=_scrubbed_env(),
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


# ── Pull with GHCR→Docker Hub fallback ───────────────────────────────────────


def _pull_one_image(
    image: str,
    idx: int,
    total: int,
    log=None,
    max_attempts: int = 3,
    retry_gate=None,
) -> bool:
    """Pull a single image with per-attempt timeout + exponential backoff.

    Deviation from the GUI's disk-growth stall watchdog (which called
    ``_reset_dockerd`` on stall): on the Pi dockerd is a systemd service SHARED
    with the always-on manager, so restarting it would drop the wizard the
    student is looking at. Instead we rely on ``docker pull`` resuming from
    cached layers on retry (cheap) — the retired Jetson agent's proven native approach.

    ``retry_gate``: optional predicate consulted BEFORE every retry (never before
    the first attempt). Returning False ends the loop immediately — the caller's
    way of saying "the host is down, the remaining attempts cannot succeed".
    Checked ahead of the backoff sleep so a dead host costs no wait either.
    """
    log = log or (lambda _m: None)
    short = image.split("/")[-1]
    timeout_s = int(os.environ.get("EDUBOTICS_PULL_ATTEMPT_TIMEOUT_S", _PULL_ATTEMPT_TIMEOUT_S))
    backoff = (0, 5, 15)
    made = 0  # attempts ACTUALLY made — retry_gate can end the loop early
    for attempt in range(max_attempts):
        if attempt > 0 and retry_gate is not None and not retry_gate():
            break
        made += 1
        delay = backoff[attempt] if attempt < len(backoff) else backoff[-1]
        if delay > 0:
            time.sleep(delay)
        suffix = f" (Versuch {attempt + 1}/{max_attempts})" if attempt > 0 else ""
        log(f"  [{idx + 1}/{total}] Lade {short}{suffix} …")
        try:
            result = subprocess.run(
                _docker("pull", image),
                capture_output=True, text=True, timeout=timeout_s, env=_scrubbed_env(),
            )
            if result.returncode == 0:
                return True
            tail = (result.stderr or "").strip().splitlines()
            log(f"    Pull fehlgeschlagen: {tail[-1][:140] if tail else 'unbekannt'}")
        except subprocess.TimeoutExpired:
            log(f"    Zeitüberschreitung nach {timeout_s}s.")
        except (FileNotFoundError, OSError) as e:
            log(f"    Fehler: {e}")
            return False
    # `made`, not `max_attempts`: when the retry gate cut the loop short, naming
    # the budget would tell the student we tried three times when we tried once.
    log(f"    FEHLER: {short} konnte nach {made} Versuch(en) nicht geladen werden.")
    return False


def _pull_fallback_and_retag(
    image: str, idx: int, total: int, log=None, attempts: int = 3,
) -> bool:
    """Pull the Docker Hub twin of ``image`` and re-tag it to the primary name.

    The twin is dual-pushed (digest-identical), so re-tagging it to the primary
    ``${REGISTRY}`` ref lets compose find it with no ``manifest unknown``.
    Returns True iff the primary-named image is present afterwards.

    ``attempts`` is the caller's PRIMARY budget; the Hub twin gets one less
    (min 1) — preserving the historical 3→2 split while letting an interactive
    caller (``attempts=1``) hold the whole path to one shot per registry."""
    fb = _fallback_ref(image)
    if fb is None:
        return False
    if not _pull_one_image(fb, idx, total, log=log, max_attempts=max(1, attempts - 1)):
        return False
    try:
        result = subprocess.run(
            _docker("tag", fb, image),
            capture_output=True, text=True, timeout=15, env=_scrubbed_env(),
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


# _pull_image_with_fallback outcomes. Three states, not a bool, because after
# the agent started pinning IMAGE_TAG to its own release a failed pull stopped
# having ONE meaning. TRANSIENT (registry unreachable) must stay non-fatal —
# that is what keeps a Wi-Fi blip from turning into a red error while the
# student works on the images already on disk. MISSING (both registries answer
# "not found" while at least one is reachable) is NOT recoverable by waiting:
# the release's `-opi` images were never published, and on a freshly flashed Pi
# there are no local images to fall back to, so "keep the existing version" is
# a lie. Only the caller knows which of those it can tolerate, so classify here
# and let it decide.
PULL_OK = "ok"
PULL_TRANSIENT = "transient"
PULL_MISSING = "missing"


def _pull_image_with_fallback(
    image: str, idx: int, total: int, log=None, attempts: int = 3,
) -> str:
    """Pull ``image`` from GHCR; on an unreachable host or a failed pull, fall
    back to the digest-identical Docker Hub twin and re-tag it to the primary
    name. Returns PULL_OK / PULL_TRANSIENT / PULL_MISSING (see above).

    ``attempts`` caps the PRIMARY pull's retries (the Hub twin gets one less).
    The default 3 is the patient update/boot budget; an interactive caller
    holding a lock a student is waiting behind passes 1 — see ``_compose_pull``.
    """
    log = log or (lambda _m: None)
    short = image.split("/")[-1]
    # Memoised so the ONE TCP probe below serves both jobs (retry gate +
    # classifier) instead of costing NETWORK_PROBE_TIMEOUT twice per image.
    reach: dict = {}

    def _primary_up() -> bool:
        if "up" not in reach:
            reach["up"] = _host_reachable(_registry_host(REGISTRY))
        return reach["up"]

    # Attempt the GHCR pull UNCONDITIONALLY — no host-reachability pre-gate. The
    # old `if primary_up:` gate probed ghcr.io:443 from THIS host first and
    # skipped the pull on any blip, which — behind one classroom NAT — diverts
    # the WHOLE fleet onto Docker Hub's anonymous rate wall the instant the probe
    # flaps (the GUI deliberately de-gated this for the same reason, see
    # gui/app/docker_manager.py). `_pull_one_image` already fails fast on a dead
    # host (DNS) and retries transient 5xx, so the unconditional attempt is both
    # faster (no probe on the happy path) and keeps students on GHCR.
    #
    # The probe survives for TWO jobs, both strictly AFTER a failed first
    # attempt, so the happy path still pays for no probe at all:
    #   1. As the RETRY GATE. De-gating the first attempt was right; burning
    #      attempts 2-3 against a host that provably does not answer is not. On a
    #      school that silently DROPs ghcr.io, docker can hang each attempt to
    #      the 600 s cap — up to ~30 min per image before the Hub fallback is
    #      even tried, on every pull path including „Umgebung starten". A
    #      REACHABILITY failure ends the primary loop immediately; a transient
    #      failure on a REACHABLE host still gets all `attempts` tries, which is
    #      the case the de-gating exists to protect.
    #   2. To CLASSIFY the failure (TRANSIENT vs MISSING — the 3-state
    #      distinction the GUI does not need but the opi-decoupled Pi does).
    if _pull_one_image(image, idx, total, log=log,
                       max_attempts=attempts, retry_gate=_primary_up):
        return PULL_OK
    primary_up = _primary_up()
    if _fallback_ref(image) is None:
        return PULL_TRANSIENT if not primary_up else PULL_MISSING
    # Word this by the ACTUAL cause. The old text always blamed an unreachable
    # GHCR, but the pin makes "GHCR is up, the tag simply is not there" the
    # common case — and blaming the network sends the teacher to the wrong
    # problem (and now, with the classification below, contradicts our own
    # verdict two lines later).
    log(
        f"  [{idx + 1}/{total}] {short}: "
        + ("Primär-Registry (GHCR) nicht erreichbar" if not primary_up
           else "bei GHCR nicht gefunden")
        + " — wechsle zu Docker Hub …"
    )
    fallback_up = _host_reachable(_registry_host(REGISTRY_FALLBACK))
    if fallback_up and _pull_fallback_and_retag(image, idx, total, log=log,
                                                attempts=attempts):
        return PULL_OK
    # MISSING is a claim about a REGISTRY'S CONTENTS, and only GHCR can settle
    # it: GHCR is the consumption primary, while the Docker Hub retag is
    # explicitly best-effort — docker-publish.yml downgrades a failed Hub retag
    # to a ::warning ("the Docker Hub fallback for this tag may be stale until
    # the next release"). Hub may therefore legitimately 404 a tag GHCR serves.
    #
    # So if GHCR was never reachable we never got the authoritative answer, and
    # accusing the release of never having published would (a) contradict the
    # "GHCR nicht erreichbar" line logged three lines above and (b) misfire on
    # exactly the network this product is built for — a school that blocks
    # ghcr.io would hit it on any release whose Hub retag happened to 429.
    # Unreachable primary ⇒ TRANSIENT, whatever Hub said.
    if not primary_up:
        reason = ("keine Registry erreichbar" if not fallback_up else
                  "GHCR nicht erreichbar und über Docker Hub nicht beziehbar")
        log(
            f"  [{idx + 1}/{total}] {short}: {reason} — "
            "vorhandene Images werden weiter verwendet."
        )
        return PULL_TRANSIENT
    # GHCR was reachable and did not serve the tag, and Hub did not provide it
    # either. Since the agent started pinning IMAGE_TAG to its own release (the
    # docker/versions.env baked into the tarball by release.yml), the
    # overwhelmingly likely cause is a release whose `-opi` images never
    # published: the opi build leg is continue-on-error in docker-publish.yml,
    # so it can skip silently and leave the `:X.Y.Z` tag non-existent while the
    # agent tarball ships anyway.
    #
    # This failure is NEW and it is the intended trade: before the pin, a Pi in
    # that situation quietly ran :latest — whatever main HEAD happened to be —
    # and nobody found out. Failing loudly is better, but only if the message
    # names the VERSION; a bare "manifest unknown" from docker reads like a
    # network fault and sends the teacher to the wrong problem entirely.
    #
    # The wording claims only what we established: GHCR answered and lacks it,
    # and Hub did not yield it (refused, or unreachable — either way we asked
    # and did not get it). It deliberately does not assert Hub's contents.
    log(
        f"    [FEHLER] {short}: Version {_ref_tag(image)} ist bei GHCR nicht "
        "vorhanden und war auch über Docker Hub nicht zu beziehen. Vermutlich "
        "wurden die Orange-Pi-Images für dieses Release nicht veröffentlicht — "
        "das ist kein Netzwerkfehler. Bitte die Version dem EduBotics-Team melden."
    )
    return PULL_MISSING


# ── Last-pull persistence (freshness banner) ─────────────────────────────────


def _load_last_pull_info() -> Optional[dict]:
    """Read the persisted last-pull state, or None if absent/unreadable."""
    try:
        with open(LAST_PULL_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "timestamp" in data:
            return data
    except (OSError, ValueError):
        pass
    return None


def _save_last_pull_info(per_image_digests: dict) -> None:
    """Persist the current pull's per-image digests + timestamp. Best-effort."""
    payload = {
        "timestamp": int(time.time()),
        "digests": {
            img: digest for img, digest in per_image_digests.items()
            if digest is not None
        },
    }
    try:
        os.makedirs(os.path.dirname(LAST_PULL_FILE), exist_ok=True)
        with open(LAST_PULL_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f)
    except OSError:
        pass


def get_last_pull_status() -> dict:
    """Return a summary the System window can show: age + per-image digests.

    Shape: {"age_days": float|None, "is_stale": bool, "digests": {...},
    "timestamp": unix|None}. age_days None == never pulled.
    """
    info = _load_last_pull_info()
    if not info:
        return {"age_days": None, "is_stale": True, "digests": {}, "timestamp": None}
    ts = info.get("timestamp")
    age_seconds = max(0, time.time() - ts) if isinstance(ts, (int, float)) else None
    age_days = (age_seconds / 86400.0) if age_seconds is not None else None
    is_stale = age_days is None or age_days > IMAGE_FRESHNESS_WARN_DAYS
    return {
        "age_days": age_days,
        "is_stale": is_stale,
        "digests": info.get("digests", {}),
        "timestamp": ts,
    }


def check_for_updates(log=None, missing_out: Optional[list] = None) -> bool:
    """Refresh the opi images to the pinned tag on GHCR (Docker Hub fallback).

    Same three-layer defence as the GUI: offline short-circuit, arm64
    manifest-digest pre-check (set membership — skip a pull when the local
    RepoDigest is already in the registry's candidate set), and last-pull
    persistence for the freshness banner. Per-image failures are non-fatal.
    Returns True iff at least one image's local bytes changed.

    ``missing_out``: pass a list to collect the short names of images whose
    PINNED TAG does not exist on either registry (PULL_MISSING). Non-fatal
    per-image handling is unchanged — this function still never raises and its
    return value still means "did any bytes change" — but a caller that cannot
    honestly report success over a non-existent release (the update job) needs
    to tell that case apart from a transient network failure, and only this
    loop knows the difference. Left None, behaviour is exactly as before.

    Set ``EDUBOTICS_SKIP_AUTO_PULL=1`` to disable entirely.
    """
    log = log or (lambda _m: None)
    if SKIP_AUTO_PULL:
        log("  Auto-Pull deaktiviert (EDUBOTICS_SKIP_AUTO_PULL=1).")
        return False

    if not is_registry_reachable():
        log(
            "  Registry (GHCR/Docker Hub) nicht erreichbar — vorhandene Images "
            "werden verwendet. Bitte Internetverbindung prüfen."
        )
        return False

    any_updated = False
    # Tracks whether ANY image failed to reach the pinned tag this run. It gates
    # the prune below — see the `any_updated and not any_failed` comment there.
    # Both non-PULL_OK branches must set it: PULL_MISSING and PULL_TRANSIENT are
    # different diagnoses but identical here (the new bytes did not arrive).
    any_failed = False
    pulled_digests: dict = {}
    total = len(ALL_IMAGES)

    for i, image in enumerate(ALL_IMAGES):
        short = image.split("/")[-1]
        local_digest = _get_local_repo_digest(image)
        remote_candidates = _get_remote_digest_candidates(image)

        # Layer 2: digest pre-check (set membership, arm64 candidates).
        if local_digest is not None and local_digest in remote_candidates:
            log(f"  [{i + 1}/{total}] {short}: bereits aktuell ({local_digest[7:19]}).")
            pulled_digests[image] = local_digest
            continue

        reason = (
            "lokal nicht vorhanden" if local_digest is None
            else "Update verfügbar" if remote_candidates
            else "Manifest-Probe fehlgeschlagen"
        )
        log(f"  [{i + 1}/{total}] {short}: {reason}, ziehe …")

        try:
            before = subprocess.run(
                _docker("images", "-q", image),
                capture_output=True, text=True, timeout=10, env=_scrubbed_env(),
            )
            old_id = before.stdout.strip()
        except (FileNotFoundError, subprocess.TimeoutExpired):
            old_id = ""

        outcome = _pull_image_with_fallback(image, i, total, log=log)
        if outcome != PULL_OK:
            any_failed = True
            if outcome == PULL_MISSING:
                if missing_out is not None:
                    missing_out.append(short)
                # Deliberately NOT the "aktuelle Version wird weiter verwendet"
                # line below: on a freshly flashed Pi local_digest is None, so
                # there IS no current version to keep — saying so contradicts
                # the [FEHLER] we just logged. The caller decides what a missing
                # release means; here we only stop claiming a graceful fallback
                # that did not happen.
                pulled_digests[image] = local_digest
                continue
            log(f"  Übersprungen: {short} (aktuelle Version wird weiter verwendet).")
            pulled_digests[image] = local_digest
            continue

        new_digest = _get_local_repo_digest(image) or (
            sorted(remote_candidates)[0] if remote_candidates else None
        )
        pulled_digests[image] = new_digest

        try:
            after = subprocess.run(
                _docker("images", "-q", image),
                capture_output=True, text=True, timeout=10, env=_scrubbed_env(),
            )
            new_id = after.stdout.strip()
            # old_id == "" means the image wasn't present before this run (a
            # first-time pull) — that IS an update; the old `old_id and …` guard
            # dropped it, so any_updated stayed False, the prune was skipped, and
            # the log claimed nothing changed after a real pull. This bites
            # hardest on the post-self-update boot pull (fix C1): the NEW
            # `:X.Y.Z` tag is absent before the pull, so EVERY image is a
            # first-time pull and the superseded-tag prune below would never
            # fire. Match the GUI (gui/app/docker_manager.py).
            if new_id and old_id != new_id:
                log(f"  Aktualisiert: {short} → {(new_digest or '')[7:19]}")
                any_updated = True
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

    if any_updated and not any_failed:
        # Reclaim disk: first drop superseded TAGGED versions (`image prune -f`
        # is dangling-ONLY, so it can't remove e.g. a leftover :2.12.0 after
        # :2.13.0 lands — on the Pi's soldered eMMC, which also holds the OS and
        # the student's datasets, that grows a full ~5-6 GB -opi image set per
        # release), then dangling layers.
        #
        # ONLY when EVERY image reached the pinned tag. Pruning after a PARTIAL
        # upgrade is the C1 hazard, and on the Pi it is worse than on Windows:
        # _run_update_job's first step is stop_robot_tier (`stop` + `rm -f`), so
        # NOTHING references the previous physical-ai-server-opi image any more
        # and `image rm` (which normally refuses an in-use image — the safety net
        # prune_superseded_tags leans on) succeeds. A 5-6 GB server pull that
        # times out on a school link would therefore delete the still-working
        # :2.13.0 AND its layers while the job reports „Aktualisierung
        # abgeschlossen." — leaving no physical-ai-server image at ANY tag and no
        # EDUBOTICS_IMAGE_TAG rollback. The superseded tags are reclaimed on the
        # next fully-successful run. Mirrors gui/app/docker_manager.py.
        prune_superseded_tags(log=log)
        try:
            subprocess.run(
                _docker("image", "prune", "-f"),
                capture_output=True, text=True, timeout=30, env=_scrubbed_env(),
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

    _save_last_pull_info(pulled_digests)
    return any_updated


def prune_superseded_tags(log=None) -> int:
    """Remove local image tags that aren't the current ``IMAGE_TAG``.

    ``docker image prune -f`` is dangling-ONLY, so after an update pulls
    ``:X.Y.Z`` the previously-installed ``:X.Y-1`` TAGGED images survive. On the
    Pi that is acute: the compose file itself warns the board runs a soldered
    8 GB-class eMMC that ALSO holds the OS, the image set AND the student's
    datasets, so a full ~5-6 GB ``-opi`` server image left per release fills the
    disk within a few updates and takes dockerd + the always-on manager down
    with it. Port of the GUI's ``prune_superseded_tags``
    (gui/app/docker_manager.py): untag every ``{REGISTRY,REGISTRY_FALLBACK}/
    {name}:tag`` where ``tag != IMAGE_TAG``, across BOTH registries × all short
    names. Untag-by-tag is layer-safe — only layers NOT shared with the kept
    ``:IMAGE_TAG`` are dropped — and ``image rm`` (no ``-f``) refuses an image a
    running container still uses, so the always-on manager / a live robot tier
    is never yanked out from under itself (a still-in-use OLD tag simply lingers
    one more cycle). Returns the number of tags removed. Best-effort; never
    raises.

    NO-OP under an explicit ``EDUBOTICS_IMAGE_TAG`` pin: that env var is the
    one-variable rollback an operator sets in ``/etc/edubotics/.env`` (which is
    also the unit's ``EnvironmentFile``) to hold a rig on a known-good release.
    Under a pin, every OTHER tag on disk — including the one the operator is
    rolling back FROM and will want to roll forward TO — is exactly what must be
    preserved; untagging it turns a reversible pin into a one-way trip over a
    5-6 GB re-pull. An operator managing tags by hand owns the disk too.
    """
    if os.environ.get("EDUBOTICS_IMAGE_TAG", "").strip():
        return 0
    repos = []
    for name in IMAGE_NAMES:
        repos.append(f"{REGISTRY}/{name}")
        if REGISTRY_FALLBACK and REGISTRY_FALLBACK != REGISTRY:
            repos.append(f"{REGISTRY_FALLBACK}/{name}")
    removed = 0
    for repo in repos:
        try:
            listed = subprocess.run(
                _docker("images", repo, "--format", "{{.Tag}}"),
                capture_output=True, text=True, timeout=15, env=_scrubbed_env(),
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue
        if listed.returncode != 0:
            continue
        for tag in listed.stdout.splitlines():
            tag = tag.strip()
            if not tag or tag == "<none>" or tag == IMAGE_TAG:
                continue
            try:
                rm = subprocess.run(
                    _docker("image", "rm", f"{repo}:{tag}"),
                    capture_output=True, text=True, timeout=20, env=_scrubbed_env(),
                )
                if rm.returncode == 0:
                    removed += 1
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass
    if removed and log:
        log(f"  {removed} veraltete Image-Version(en) entfernt (Speicher freigegeben).")
    return removed


def pull_images(callback=None, log=None) -> bool:
    """Pull all required opi images (GHCR→Hub fallback). Used at agent boot for
    a fresh Pi that has no images yet. Skips images already present. Returns
    True iff ALL images are present afterwards."""
    log = log or (lambda _m: None)
    total = len(ALL_IMAGES)
    for i, image in enumerate(ALL_IMAGES):
        if callback:
            callback(image, i, total)
        if _image_present_locally(image):
            log(f"  [{i + 1}/{total}] {image.split('/')[-1]}: bereits vorhanden, überspringen.")
            continue
        # Compare against PULL_OK explicitly. `not <outcome>` was correct while
        # _pull_image_with_fallback returned a bool, but every one of its three
        # outcomes is now a non-empty (truthy) string — `not PULL_MISSING` is
        # False, so the bool form reported "all images present" after a pull
        # that failed outright. setup.sh's pull_images step reports on this value: the bench
        # operator would be told „Images pulled." and image a golden SD card
        # with no images on it.
        if _pull_image_with_fallback(image, i, total, log=log) != PULL_OK:
            return False
    # Reclaim disk from superseded tags a prior version left behind (the GUI's
    # pull_images + pull_images.ps1 do the same). `image prune -f` is
    # dangling-only, so without this the pinned per-release tags accumulate on
    # the eMMC.
    prune_superseded_tags(log=log)
    return True


# ── Daemon / container status ────────────────────────────────────────────────


def is_docker_running() -> bool:
    """Check whether the Docker engine is reachable."""
    try:
        result = subprocess.run(
            _docker("info"),
            capture_output=True, text=True, timeout=10, env=_scrubbed_env(),
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def images_exist() -> dict:
    """Check which opi images are already pulled locally."""
    status = {}
    for image in ALL_IMAGES:
        status[image] = _image_present_locally(image)
    return status


def get_container_status() -> dict:
    """Status of all project containers → {name: "running"|"exited"|"not found"},
    or "error" when Docker gave no answer about it."""
    status = {}
    for name in _ALL_SERVICES:
        try:
            result = subprocess.run(
                _docker("inspect", "-f", "{{.State.Status}}", name),
                capture_output=True, text=True, timeout=10, env=_scrubbed_env(),
            )
            if result.returncode == 0:
                status[name] = result.stdout.strip()
            else:           # a daemon that refuses the connection fails too, and says nothing about the container
                status[name] = "not found" if "no such object" in (result.stderr or "").lower() else "error"
        except (OSError, subprocess.TimeoutExpired):
            status[name] = "error"
    return status


def manager_running() -> bool:
    """True iff the always-on physical_ai_manager is running."""
    return get_container_status().get(MANAGER_SERVICE) == "running"


def robot_tier_running() -> bool:
    """True iff every robot-tier container (arm, server, code sandbox) is running."""
    st = get_container_status()
    return all(st.get(n) == "running" for n in _ROBOT_TIER)


def get_container_logs(container_name: str, lines: int = 50) -> str:
    """Recent logs from a container (for the Protokoll panel)."""
    try:
        result = subprocess.run(
            _docker("logs", "--tail", str(lines), container_name),
            capture_output=True, text=True, timeout=10, env=_scrubbed_env(),
        )
        return result.stdout + result.stderr
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""


# ── Lifecycle: two tiers, NEVER `compose down` ───────────────────────────────


def _compose_up(*services: str, log=None, timeout: int = 180) -> bool:
    """``docker compose up -d --force-recreate --no-deps <services…>``.

    ``--no-deps`` keeps compose's dependency resolution away from services we
    aren't naming (so recreating the robot tier never touches the running
    manager, and vice-versa). The health-gated ``depends_on`` BETWEEN the two
    robot-tier services still applies when both are named.

    Before physical_ai_server comes up, the host directory its compose
    bind-mounts for the token key is created (VB-03, ``robot_key.ensure_dir``):
    /run is a tmpfs, and a fielded Pi that self-updated has none yet."""
    log = log or (lambda _m: None)
    if "physical_ai_server" in services:
        robot_key.ensure_dir(log=log)
    cmd = _compose("up", "-d", "--force-recreate", "--no-deps", *services)
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, env=_scrubbed_env(),
        )
        if result.returncode != 0:
            log(f"Docker Compose Fehler: {result.stderr.strip()}")
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        log(f"Docker Compose Fehler: {e}")
        return False


def _compose_pull(*services: str, log=None, only_if_missing: bool = False,
                  attempts: int = 3) -> bool:
    """Resiliently refresh the pinned images for ``services`` BEFORE a bare
    ``_compose_up`` recreates onto them — the Pi parity of the GUI's
    ``start_containers`` → ``_compose_pull``.

    ``only_if_missing=True`` narrows the job to ACQUISITION: pull only images
    that are absent locally, decided by a purely local ``docker images`` lookup
    with no registry round-trip. That is the boot/manager mode — see
    ``start_cloud_only``.

    ``_compose_up`` runs ``docker compose up --force-recreate``, whose default
    ``pull_policy: missing`` only fetches an ABSENT image and does so from
    ``${REGISTRY}`` (GHCR) ONLY: no Docker Hub twin, no retry/backoff, bounded by
    the ``up`` wall-clock. On „Umgebung starten" that leaves the ~5-6 GB
    ``physical-ai-server-opi`` pull GHCR-only inside the ``up`` timeout — a
    GHCR-degraded / Hub-only school cannot fall back, and a slow link can time
    out the whole ``up`` with no resumable retry. Pull each service's pinned
    image through ``_pull_image_with_fallback`` first (GHCR → digest-identical
    Hub twin → retag) so the recreate lands on a present image.

    Best-effort, mirroring the GUI: a transient failure still lets an offline
    classroom recreate on the images already on disk, and the return value is
    advisory (the caller runs ``_compose_up`` regardless). Cheap short-circuits:
    SKIP_AUTO_PULL, offline, and an all-current arm64 digest pre-check. No prune
    here — this is a refresh-before-start, not an update (the prune fires from
    the update/boot pull paths, so it never fights the OLD manager image that is
    still in use when the robot tier comes up).

    ``attempts`` is forwarded to ``_pull_image_with_fallback``; ``start_robot_tier``
    lowers it because that path runs on an HTTP request thread holding
    ``_lifecycle_lock`` (see there)."""
    log = log or (lambda _m: None)
    relevant = [_SERVICE_IMAGE[s] for s in services if s in _SERVICE_IMAGE]
    if not relevant:
        return True
    if only_if_missing:
        # LOCAL check first, before any network call: on the overwhelmingly
        # common healthy boot every image is present, so this returns without a
        # single socket — which is what preserves start_manager's "boot stays
        # fast" property while still self-healing an absent image.
        relevant = [img for img in relevant if not _image_present_locally(img)]
        if not relevant:
            return True
    if SKIP_AUTO_PULL:
        log("  Auto-Pull deaktiviert — vorhandene Images werden verwendet.")
        return True
    if not is_registry_reachable():
        log("  Registry (GHCR/Docker Hub) nicht erreichbar — vorhandene Images "
            "werden verwendet.")
        return True
    if all(_image_is_current(img) for img in relevant):
        log("  Images bereits aktuell — Aktualisierung übersprungen.")
        return True
    ok = True
    total = len(relevant)
    for i, image in enumerate(relevant):
        # A genuinely-current image was filtered out above; pull the rest
        # resiliently. TRANSIENT/MISSING stay best-effort here — `up` below
        # self-heals a still-missing image (or fails clearly if offline).
        if _pull_image_with_fallback(image, i, total, log=log,
                                     attempts=attempts) != PULL_OK:
            ok = False
    return ok


def start_manager(log=None) -> bool:
    """Bring up the ALWAYS-ON physical_ai_manager (the wizard/SPA + the
    ``/api/system`` proxy). Brought up by the agent at boot so a freshly booted
    Pi serves the wizard with the robot tier intentionally down (the two-tier
    carve-out). The opi compose additionally marks it ``restart: unless-stopped``
    — a sanctioned exception to the ``restart: "no"`` invariant, because the
    manager IS the GUI on the Pi. Deliberately no image REFRESH here (boot stays
    fast on the provisioned image; refresh is the /update path) — but an ABSENT
    manager image is acquired resiliently first, see ``start_cloud_only``."""
    return start_cloud_only(log=log)


def start_cloud_only(log=None) -> bool:
    """Alias of ``start_manager`` — the System window's cloud-only mode reduces
    to "manager up, skip the robot tier". Kept under the GUI's name so the
    agent's cloud-only path reads the same as the Windows GUI's.

    The pre-pull is ``only_if_missing`` — acquisition, not refresh (H3's manager
    half). The asymmetry with ``start_robot_tier``'s full freshness pull is
    deliberate and load-bearing in both directions:

    - It must not become a freshness check. This runs on EVERY boot, before the
      wizard serves; a full check adds a registry probe + a manifest inspect to
      the path a teacher is watching, and on a school link that flaps it would
      make the UI's arrival hostage to the network. „Boot stays fast on the
      provisioned image" is the existing contract, and refresh already has an
      owner: the /update job and the post-self-update boot pull.
    - It must not stay a bare ``up`` either. If the image is ABSENT, compose's
      lazy ``pull_policy: missing`` fetches it from ``${REGISTRY}`` (GHCR) ONLY,
      inside the ``up`` wall-clock, with no Hub twin and no retry. That is
      exactly the state a Pi is left in when bench provisioning's ``pull_images``
      hit a blip (setup.sh warns but ships anyway) — and it is UNRECOVERABLE in
      the field, because the only repair trigger (/update) lives in the wizard
      the missing manager image is supposed to serve. Pulling the absent image
      through ``_pull_image_with_fallback`` breaks that chicken-and-egg: the Pi
      self-heals on the next boot over Hub if GHCR is blocked, and if the tag
      genuinely does not exist it says so in German instead of a bare compose
      ``manifest unknown``.

    The local-presence test costs one ``docker image inspect`` and no socket on
    the healthy path, so the fast-boot contract survives intact."""
    _compose_pull(MANAGER_SERVICE, log=log, only_if_missing=True)
    return _compose_up(MANAGER_SERVICE, log=log, timeout=120)


def start_robot_tier(log=None) -> bool:
    """„Umgebung starten": bring up open_manipulator + physical_ai_server. Both
    named explicitly so the health-gated ``depends_on`` between THEM applies,
    while ``--no-deps`` leaves the running manager untouched. ``up -d`` honours
    the ``service_healthy`` gate, so this can block up to open_manipulator's
    120 s start_period — the generous timeout covers a slow cold boot.

    A resilient pre-pull (``_compose_pull``: GHCR → digest-identical Hub twin →
    retag) refreshes the pinned robot-tier images FIRST so the
    ``--force-recreate`` never lands on a stale/absent image via compose's
    GHCR-only lazy ``pull_policy`` — the ~5-6 GB server image otherwise has no
    Hub fallback and only the ``up`` wall-clock (H3 parity with the GUI's
    start_containers). Best-effort: ``_compose_up`` still self-heals / fails
    clearly on its own.

    ``attempts=1`` — ONE shot per registry, unlike the patient default the update
    and boot paths use. This runs on the HTTP request thread of „Umgebung
    starten", holding ``_lifecycle_lock`` the whole time: at the default budget a
    GHCR-degraded school could burn 3×600 s on GHCR plus 2×600 s on Hub PER image
    before ``up`` even starts, i.e. tens of minutes during which „Stoppen" and
    every other wizard control could only answer 503. A refresh is also the
    cheapest thing to give up on — the images are usually already current (the
    digest pre-check returns before any pull), ``_compose_up`` still self-heals a
    genuinely absent image, and pressing „Umgebung starten" again retries. The
    UPDATE path keeps the full budget: there, patience is the correct trade."""
    _compose_pull(*_ROBOT_TIER, log=log, attempts=1)
    return _compose_up(*_ROBOT_TIER, log=log, timeout=DOCKER_STARTUP_TIMEOUT + 180)


# How long the graceful `compose stop` of the robot tier may take. Compose stops
# physical_ai_server before open_manipulator, each within its stop_grace_period;
# physical_ai_server's is 50 s since launch plan step 8 (2026-11-10), because it
# finalizes a running recording before it exits. A timed-out `stop` counts as
# failed (the `rm -f` after it leaves a running container alone), so this must
# never be the shorter bound. tests/test_recording_stop_budget.py holds it above
# the graces.
ROBOT_TIER_STOP_TIMEOUT_S = 120


def stop_robot_tier(log=None) -> bool:
    """Stop + remove ONLY the robot-tier containers. NEVER ``compose down`` —
    the ros_net network + the always-on manager must survive (``down`` deletes
    ros_net and severs the agent's gateway listener). The graceful ``stop``
    (SIGTERM) lets open_manipulator's entrypoint run its torque-disable trap
    before exit (Rule §2) and physical_ai_server finalize a running recording
    (launch plan step 8). Idempotent — a no-op when nothing is present. False
    when either command failed: `rm -f` leaves a running container alone and
    still answers 0, so only the `stop` before it says whether the arm let go."""
    log = log or (lambda _m: None)
    ok = True
    for action, timeout in ((["stop", *_ROBOT_TIER], ROBOT_TIER_STOP_TIMEOUT_S),
                            (["rm", "-f", *_ROBOT_TIER], 60)):
        try:
            result = subprocess.run(
                _compose(*action),
                capture_output=True, text=True, timeout=timeout, env=_scrubbed_env(),
            )
            if result.returncode != 0:
                log(f"Docker Compose Fehler: {result.stderr.strip()}")
                ok = False
        except (OSError, subprocess.TimeoutExpired) as e:
            log(f"Docker Compose Fehler: {e}")
            ok = False
    return ok


class StackStillUpError(DockerError):
    """A teardown failed or ran out of time: the arm's container may still run."""


def ensure_environment_stopped(log=None) -> bool:
    """Tear down any robot-tier containers left over from a previous session
    BEFORE a hardware scan or env start.

    The Dynamixel serial bus must be free before every arm scan: identify_arm.py
    opens the same /dev/serial ports a live 100 Hz controller holds, so a
    running robot tier makes BOTH arms fail to identify. TARGETED (robot tier
    only) — the always-on manager keeps serving the wizard the student is in.

    FAIL-SAFE on an unknowable status: a ``docker inspect`` failure/timeout maps
    a container to "error", and treating that as ABSENT would fail-OPEN this
    mandatory pre-scan stop (a live controller could keep the bus). The probe is
    retried once; a persistent "error" triggers the idempotent stop anyway.
    Returns True iff the stop path ran (a container was present or its status
    could not be determined). Raises StackStillUpError when that stop failed."""
    log = log or (lambda _m: None)
    status = get_container_status()
    if any(status.get(name) == "error" for name in _ROBOT_TIER):
        # Transient daemon hiccup? One retry before assuming the worst.
        status = get_container_status()
    present = [
        name for name in _ROBOT_TIER
        if status.get(name, "not found") != "not found"
    ]
    if not present:
        return False
    errored = [name for name in present if status.get(name) == "error"]
    if errored:
        log("Container-Status konnte nicht ermittelt werden — Roboter-Container "
            "werden vorsorglich gestoppt …")
    else:
        log(f"Vorherige Roboter-Container gefunden ({', '.join(present)}) — werden gestoppt …")
    if not stop_robot_tier(log=log):
        raise StackStillUpError("compose stop failed")
    return True


def restart_open_manipulator(log=None) -> bool:
    """Recreate ONLY open_manipulator in place (the Roboter-Studio leader
    toggle). ``--no-deps`` leaves physical_ai_server + the manager running, so
    the student's session stays connected — only the arm topics blip for ~15-20 s
    while the arm restarts (it no longer re-homes — see the activation gate;
    the student re-activates from the Startseite). Compose reads the
    freshly-written .env via
    ``--env-file``, so a new FOLLOWER_ONLY value takes effect. No image pull."""
    return _compose_up("open_manipulator", log=log, timeout=DOCKER_STARTUP_TIMEOUT + 60)


def set_leader_mode(config, follower_only: bool, log=None) -> tuple:
    """Switch the arm to follower-only (leader off) or both-arms (leader on) and
    recreate ONLY open_manipulator. Returns (ok, german_message).

    Port of ``gui_app.py::_rs_set_leader_mode``: regenerate the .env in the
    target mode, recreate the arm container, and on a restart FAILURE ROLL THE
    .env BACK to the previous mode so the badge + a later „Umgebung starten"
    don't lie about a dead arm. LAN/subnet keys are carried forward untouched.

    The busy-lock, the readiness gate and the Host/Origin check live in the
    agent's HTTP layer (roboter_studio_control) — this is the docker+.env core.
    """
    log = log or (lambda _m: None)
    if config is None or config.follower is None:
        return False, "Kein Follower-Arm konfiguriert."
    if not follower_only and config.leader is None:
        return False, "Kein Leader-Arm konfiguriert — bitte beide Arme scannen."

    prev_val = config_generator.read_env_var("EDUBOTICS_FOLLOWER_ONLY", ENV_FILE)
    prev_follower_only = str(prev_val).strip() == "1"
    # Carry the managed robot type through BOTH the forward and the rollback
    # write — omitting it would silently rewrite EDUBOTICS_ROBOT_TYPE to the
    # default on every toggle (the GUI's _rs_set_leader_mode scar).
    robot_type = config_generator.read_env_var(
        "EDUBOTICS_ROBOT_TYPE", ENV_FILE) or "omx_full"
    try:
        config_generator.generate_env_file(config, ENV_FILE, follower_only=follower_only,
                                           robot_type=robot_type)
    except Exception as e:  # noqa: BLE001 — surfaced to the student in German
        return False, f"Konfiguration konnte nicht erstellt werden: {e}"

    if follower_only:
        log("Leader-Arm wird abgeschaltet — Roboter Studio wird vorbereitet …")
    else:
        log("Leader-Arm wird wieder verbunden — Teleoperation wird vorbereitet …")

    ok = restart_open_manipulator(log=log)
    if not ok:
        # Roll the .env back to the mode that was actually running before, so
        # the badge + the next env-start reflect reality.
        try:
            config_generator.generate_env_file(config, ENV_FILE,
                                               follower_only=prev_follower_only,
                                               robot_type=robot_type)
            log("Moduswechsel fehlgeschlagen — Konfiguration zurückgesetzt.")
        except Exception as e:  # noqa: BLE001
            log(f"Rücksetzen der Konfiguration fehlgeschlagen: {e}")
        return False, ("Der Arm-Container konnte nicht neu gestartet werden — "
                       "der vorherige Modus bleibt aktiv.")

    msg = ("Roboter Studio bereit — der Leader-Arm ist abgeschaltet."
           if follower_only else
           "Leader-Arm verbunden — Teleoperation ist wieder verfügbar.")
    return True, msg


def factory_reset(log=None) -> tuple:
    """Delete the persistent EduBotics data volumes (Factory Reset). Returns
    (ok, german_message).

    Wipes datasets, the HF cache and the Roboter-Studio calibration. NEVER
    ``compose down`` (that would delete ros_net + drop the manager). Only
    ``physical_ai_server`` references the data volumes, so stopping the robot
    tier releases them; ``docker volume rm`` then succeeds.

    DEVIATION FROM THE PLAN'S LITERAL SEQUENCE (documented): the plan lists
    "stop robot tier → stop+rm manager → volume rm → recreate manager". The
    always-on manager declares NO data volumes (nginx serves baked files), so
    stopping it is unnecessary for the rm — and it would drop the very
    wizard/Protokoll the student is clicking in, mid-reset. We therefore leave
    the manager UP: the end state (manager serving, volumes wiped) is identical
    with less disruption. The critical invariant (never ``down``) is preserved.
    """
    log = log or (lambda _m: None)
    log("Daten zurücksetzen: Roboter-Container werden gestoppt …")
    stop_robot_tier(log=log)

    try:
        result = subprocess.run(
            _docker("volume", "ls", "--format", "{{.Name}}"),
            capture_output=True, text=True, timeout=30, env=_scrubbed_env(),
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return False, f"Docker ist nicht erreichbar: {e}"
    if result.returncode != 0:
        return False, (
            "Die Volume-Liste konnte nicht gelesen werden: " + result.stderr.strip()
        )

    targets = [
        name for name in result.stdout.split()
        if any(
            name == suffix or name.endswith(f"_{suffix}")
            for suffix in EDUBOTICS_DATA_VOLUME_SUFFIXES
        )
    ]
    if not targets:
        return True, "Keine EduBotics-Daten-Volumes vorhanden — nichts zu löschen."

    log(f"Daten zurücksetzen: lösche {', '.join(sorted(targets))} …")
    rm = subprocess.run(
        _docker("volume", "rm", *targets),
        capture_output=True, text=True, timeout=60, env=_scrubbed_env(),
    )
    if rm.returncode != 0:
        return False, (
            "Die Daten-Volumes konnten nicht gelöscht werden: " + rm.stderr.strip()
        )
    return True, (
        f"{len(targets)} Daten-Volume(s) gelöscht: {', '.join(sorted(targets))}"
    )
