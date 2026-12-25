"""Cross-platform unit tests for the 2.2.4 auto-pull-on-GUI-start hardening.

Covers the three layers in `docker_manager.check_for_updates`:
  1. Offline short-circuit via `is_registry_reachable` (GHCR then Docker Hub).
  2. Manifest-digest pre-check (skip pull when local == remote).
  3. Last-pull persistence + freshness banner.

Plus the GHCR→Docker Hub registry fallback (`_pull_image_with_fallback`,
`_fallback_ref`, `_registry_host`) added in the GHCR migration, the
`EDUBOTICS_IMAGE_TAG` rollback protection in `prune_superseded_tags`, and
`pull_images`'s own offline short-circuit.

These tests intentionally don't depend on Windows-specific argv shapes (the
existing `test_docker_manager_wsl.py` covers that for the Windows runner) so
they run on the same Linux/macOS CI host as the rest of the host-side suite.
"""

from __future__ import annotations

import json
import os
import re
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


# Make the `gui` package importable from the repo-root layout used by CI.
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from gui.app import docker_manager  # noqa: E402
from gui.app import image_pull  # noqa: E402
from gui.app.constants import ALL_IMAGES, IMAGE_FRESHNESS_WARN_DAYS  # noqa: E402


class TestRegistryHelpers(unittest.TestCase):
    """Registry host extraction + fallback-ref derivation."""

    def test_registry_host_for_ghcr(self):
        self.assertEqual(
            docker_manager._registry_host("ghcr.io/svendanilborodun"), "ghcr.io"
        )

    def test_registry_host_for_bare_owner_is_docker_hub(self):
        self.assertEqual(
            docker_manager._registry_host("nettername"), "registry-1.docker.io"
        )

    def test_registry_host_strips_port(self):
        self.assertEqual(docker_manager._registry_host("localhost:5000"), "localhost")

    def test_fallback_ref_swaps_primary_for_fallback(self):
        with patch.object(docker_manager, "REGISTRY", "ghcr.io/svendanilborodun"), \
             patch.object(docker_manager, "REGISTRY_FALLBACK", "nettername"):
            self.assertEqual(
                docker_manager._fallback_ref(
                    "ghcr.io/svendanilborodun/physical-ai-server:2.8.1"
                ),
                "nettername/physical-ai-server:2.8.1",
            )

    def test_fallback_ref_none_for_non_primary_ref(self):
        with patch.object(docker_manager, "REGISTRY", "ghcr.io/svendanilborodun"), \
             patch.object(docker_manager, "REGISTRY_FALLBACK", "nettername"):
            self.assertIsNone(docker_manager._fallback_ref("nettername/foo:1"))

    def test_fallback_ref_none_when_fallback_equals_primary(self):
        with patch.object(docker_manager, "REGISTRY", "nettername"), \
             patch.object(docker_manager, "REGISTRY_FALLBACK", "nettername"):
            self.assertIsNone(docker_manager._fallback_ref("nettername/foo:1"))


class TestIsRegistryReachable(unittest.TestCase):
    """Layer 1: offline short-circuit. Probes the primary (GHCR) host, then the
    fallback (Docker Hub) host; offline only when NEITHER answers."""

    def setUp(self):
        self._p1 = patch.object(docker_manager, "REGISTRY", "ghcr.io/svendanilborodun")
        self._p2 = patch.object(docker_manager, "REGISTRY_FALLBACK", "nettername")
        self._p1.start()
        self._p2.start()
        self.addCleanup(self._p1.stop)
        self.addCleanup(self._p2.stop)

    @patch("gui.app.docker_manager.socket.create_connection")
    def test_true_when_primary_opens(self, mock_conn):
        # MagicMock supports the context-manager protocol used by _host_reachable.
        self.assertTrue(docker_manager.is_registry_reachable())
        # First probe targets the primary (GHCR) host.
        self.assertEqual(mock_conn.call_args_list[0][0][0], ("ghcr.io", 443))

    @patch("gui.app.docker_manager.socket.create_connection")
    def test_falls_back_to_hub_when_primary_down(self, mock_conn):
        def _side(addr, timeout):
            if addr == ("ghcr.io", 443):
                raise OSError("ghcr down")
            return MagicMock()
        mock_conn.side_effect = _side
        self.assertTrue(docker_manager.is_registry_reachable())
        # Probed both the primary and the fallback host.
        probed = [c[0][0] for c in mock_conn.call_args_list]
        self.assertIn(("ghcr.io", 443), probed)
        self.assertIn(("registry-1.docker.io", 443), probed)

    @patch("gui.app.docker_manager.socket.create_connection")
    def test_false_when_both_down(self, mock_conn):
        mock_conn.side_effect = OSError("all down")
        self.assertFalse(docker_manager.is_registry_reachable())

    @patch("gui.app.docker_manager.socket.create_connection")
    def test_false_on_timeout_both(self, mock_conn):
        mock_conn.side_effect = socket.timeout()
        self.assertFalse(docker_manager.is_registry_reachable())


class TestLocalRepoDigest(unittest.TestCase):
    """Helper: parse `docker image inspect` output for the RepoDigest sha."""

    @patch("gui.app.docker_manager.subprocess.run")
    def test_extracts_first_digest(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="nettername/physical-ai-server@sha256:abc123def456|\n",
        )
        digest = docker_manager._get_local_repo_digest("nettername/physical-ai-server:latest")
        self.assertEqual(digest, "sha256:abc123def456")

    @patch("gui.app.docker_manager.subprocess.run")
    def test_returns_none_for_local_only_image(self, mock_run):
        # An image built locally (never pulled) has no RepoDigest.
        mock_run.return_value = MagicMock(returncode=0, stdout="")
        self.assertIsNone(
            docker_manager._get_local_repo_digest("nettername/x:latest")
        )

    @patch("gui.app.docker_manager.subprocess.run")
    def test_returns_none_when_image_absent(self, mock_run):
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="No such image")
        self.assertIsNone(
            docker_manager._get_local_repo_digest("nettername/x:latest")
        )


class TestRemoteManifestDigest(unittest.TestCase):
    """Helper: pick the linux/amd64 entry from a multi-platform manifest list."""

    @patch("gui.app.docker_manager.subprocess.run")
    def test_picks_linux_amd64_from_manifest_list(self, mock_run):
        manifest_list = {
            "manifests": [
                {
                    "digest": "sha256:amd64aaaaaaaaa",
                    "platform": {"architecture": "amd64", "os": "linux"},
                },
                {
                    "digest": "sha256:unknown",
                    "platform": {"architecture": "unknown", "os": "unknown"},
                },
            ],
        }
        mock_run.return_value = MagicMock(
            returncode=0, stdout=json.dumps(manifest_list)
        )
        digest = docker_manager._get_remote_manifest_digest("nettername/x:latest")
        self.assertEqual(digest, "sha256:amd64aaaaaaaaa")

    @patch("gui.app.docker_manager.subprocess.run")
    def test_returns_none_when_no_amd64_variant(self, mock_run):
        manifest_list = {
            "manifests": [
                {
                    "digest": "sha256:arm64x",
                    "platform": {"architecture": "arm64", "os": "linux"},
                },
            ],
        }
        mock_run.return_value = MagicMock(
            returncode=0, stdout=json.dumps(manifest_list)
        )
        self.assertIsNone(docker_manager._get_remote_manifest_digest("any:latest"))

    @patch("gui.app.docker_manager.subprocess.run")
    def test_returns_none_on_manifest_inspect_failure(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=1, stdout="", stderr="not found"
        )
        self.assertIsNone(docker_manager._get_remote_manifest_digest("any:latest"))

    @patch("gui.app.docker_manager.subprocess.run")
    def test_returns_none_on_invalid_json(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout="not json")
        self.assertIsNone(docker_manager._get_remote_manifest_digest("any:latest"))


class TestDigestCandidates(unittest.TestCase):
    """The 2026-06-05 fix: layer 2 compares the local RepoDigest against a
    SET of registry digests (manifest-list digest + per-platform children),
    because the list-vs-child mismatch made the old single-digest equality
    check never fire (every GUI launch: false "Update verfügbar" + no-op
    pull)."""

    _IMAGETOOLS_SAMPLE = (
        "Name:      docker.io/nettername/physical-ai-server:2.6.0\n"
        "MediaType: application/vnd.oci.image.index.v1+json\n"
        "Digest:    sha256:"
        + "a" * 64
        + "\n\n"
        "Manifests:\n"
        "  Name:        docker.io/nettername/physical-ai-server:2.6.0@sha256:"
        + "b" * 64
        + "\n"
        "  MediaType:   application/vnd.oci.image.manifest.v1+json\n"
        "  Platform:    linux/amd64\n"
    )

    def test_parse_extracts_list_and_child_digests(self):
        from gui.app.docker_manager import _parse_digest_candidates
        candidates = _parse_digest_candidates(self._IMAGETOOLS_SAMPLE)
        self.assertIn("sha256:" + "a" * 64, candidates)  # list digest
        self.assertIn("sha256:" + "b" * 64, candidates)  # amd64 child
        self.assertEqual(len(candidates), 2)

    def test_parse_empty_and_garbage(self):
        from gui.app.docker_manager import _parse_digest_candidates
        self.assertEqual(_parse_digest_candidates(""), set())
        self.assertEqual(_parse_digest_candidates(None), set())
        self.assertEqual(_parse_digest_candidates("sha256:tooshort"), set())

    @patch("gui.app.docker_manager.subprocess.run")
    def test_local_list_digest_matches_candidates(self, mock_run):
        # THE regression: RepoDigest == manifest-list digest must count as
        # current even though the legacy probe would have returned the
        # (different) amd64 child digest.
        mock_run.return_value = MagicMock(
            returncode=0, stdout=self._IMAGETOOLS_SAMPLE
        )
        candidates = docker_manager._get_remote_digest_candidates("any:tag")
        self.assertIn("sha256:" + "a" * 64, candidates)

    @patch(
        "gui.app.docker_manager._get_remote_manifest_digest",
        return_value="sha256:" + "c" * 64,
    )
    @patch("gui.app.docker_manager.subprocess.run")
    def test_falls_back_to_legacy_probe_when_buildx_fails(
        self, mock_run, _legacy
    ):
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="no buildx")
        candidates = docker_manager._get_remote_digest_candidates("any:tag")
        self.assertEqual(candidates, {"sha256:" + "c" * 64})

    @patch(
        "gui.app.docker_manager._get_remote_manifest_digest",
        return_value=None,
    )
    @patch("gui.app.docker_manager.subprocess.run")
    def test_returns_empty_set_when_everything_fails(self, mock_run, _legacy):
        mock_run.return_value = MagicMock(returncode=1, stdout="")
        self.assertEqual(
            docker_manager._get_remote_digest_candidates("any:tag"), set()
        )


class TestLastPullPersistence(unittest.TestCase):
    """Layer 3: persist + load + expose freshness for the GUI banner."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        )
        self._tmp.close()
        os.unlink(self._tmp.name)  # delete so save creates it fresh
        self._patcher = patch.object(docker_manager, "LAST_PULL_FILE", self._tmp.name)
        self._patcher.start()

    def tearDown(self):
        self._patcher.stop()
        try:
            os.unlink(self._tmp.name)
        except OSError:
            pass

    def test_save_then_load_roundtrip(self):
        digests = {
            ALL_IMAGES[0]: "sha256:aaaaaaaaaaaaaaaa",
            ALL_IMAGES[1]: "sha256:bbbbbbbbbbbbbbbb",
            ALL_IMAGES[2]: None,  # one image without a digest is OK
        }
        docker_manager._save_last_pull_info(digests)
        info = docker_manager._load_last_pull_info()
        self.assertIsNotNone(info)
        self.assertIn("timestamp", info)
        self.assertIsInstance(info["timestamp"], int)
        # None values are filtered out on save
        self.assertEqual(
            set(info["digests"].keys()), set(ALL_IMAGES[:2])
        )

    def test_load_returns_none_when_file_missing(self):
        # No file at the patched path → None
        self.assertIsNone(docker_manager._load_last_pull_info())

    def test_status_when_never_pulled(self):
        status = docker_manager.get_last_pull_status()
        self.assertIsNone(status["age_days"])
        self.assertTrue(status["is_stale"])
        self.assertEqual(status["digests"], {})

    def test_status_fresh_after_save(self):
        docker_manager._save_last_pull_info(
            {ALL_IMAGES[0]: "sha256:freshdigest12345"}
        )
        status = docker_manager.get_last_pull_status()
        self.assertIsNotNone(status["age_days"])
        self.assertLess(status["age_days"], 1.0)
        self.assertFalse(status["is_stale"])

    def test_status_stale_when_older_than_threshold(self):
        # Write a timestamp from > IMAGE_FRESHNESS_WARN_DAYS days ago
        with open(self._tmp.name, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "timestamp": int(time.time())
                    - (IMAGE_FRESHNESS_WARN_DAYS + 1) * 86400,
                    "digests": {},
                },
                f,
            )
        status = docker_manager.get_last_pull_status()
        self.assertGreater(status["age_days"], IMAGE_FRESHNESS_WARN_DAYS)
        self.assertTrue(status["is_stale"])


class TestCheckForUpdatesOrchestration(unittest.TestCase):
    """Top-level: the hardened `check_for_updates` short-circuits the right
    paths in the right order."""

    @patch("gui.app.docker_manager.is_registry_reachable")
    @patch.object(docker_manager, "SKIP_AUTO_PULL", True)
    def test_skip_env_var_short_circuits(self, mock_reach):
        logs: list[str] = []
        result = docker_manager.check_for_updates(log=logs.append)
        self.assertFalse(result)
        mock_reach.assert_not_called()
        self.assertTrue(any("Auto-Pull deaktiviert" in line for line in logs))

    @patch("gui.app.docker_manager._save_last_pull_info")
    @patch("gui.app.docker_manager._pull_image_with_fallback")
    @patch("gui.app.docker_manager.is_registry_reachable", return_value=False)
    def test_offline_skips_all_pulls(self, _reach, mock_pull, mock_save):
        logs: list[str] = []
        result = docker_manager.check_for_updates(log=logs.append)
        self.assertFalse(result)
        mock_pull.assert_not_called()
        mock_save.assert_not_called()
        self.assertTrue(
            any("Registry (GHCR/Docker Hub) nicht erreichbar" in line for line in logs)
        )

    @patch("gui.app.docker_manager._save_last_pull_info")
    @patch("gui.app.docker_manager._pull_image_with_fallback")
    @patch(
        "gui.app.docker_manager._get_remote_digest_candidates",
        return_value={"sha256:samedigestforall"},
    )
    @patch(
        "gui.app.docker_manager._get_local_repo_digest",
        return_value="sha256:samedigestforall",
    )
    @patch("gui.app.docker_manager.is_registry_reachable", return_value=True)
    def test_digest_match_skips_pull(
        self, _reach, _local, _remote, mock_pull, mock_save
    ):
        logs: list[str] = []
        result = docker_manager.check_for_updates(log=logs.append)
        self.assertFalse(result)
        mock_pull.assert_not_called()
        # Save must happen even on a no-op so the freshness timestamp resets
        mock_save.assert_called_once()
        # Every image should log "bereits aktuell"
        bereits_count = sum(1 for l in logs if "bereits aktuell" in l)
        self.assertEqual(bereits_count, len(ALL_IMAGES))

    @patch("gui.app.docker_manager._save_last_pull_info")
    @patch("gui.app.docker_manager._pull_image_with_fallback", return_value=True)
    @patch(
        "gui.app.docker_manager._get_remote_digest_candidates",
        return_value={"sha256:newremoteversion"},
    )
    @patch(
        "gui.app.docker_manager._get_local_repo_digest",
        return_value="sha256:oldlocalversion",
    )
    @patch("gui.app.docker_manager.is_registry_reachable", return_value=True)
    def test_digest_mismatch_triggers_pull(
        self, _reach, _local, _remote, mock_pull, _save
    ):
        # subprocess.run for the `docker images -q` ID-before/after probes
        with patch("gui.app.docker_manager.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="oldid\n")
            docker_manager.check_for_updates(log=lambda *_: None)
        # the fallback-aware pull is called once per image
        self.assertEqual(mock_pull.call_count, len(ALL_IMAGES))


class TestPullWithFallback(unittest.TestCase):
    """Primary→fallback pull: GHCR first, Docker Hub twin + retag on failure."""

    def setUp(self):
        for attr, val in (("REGISTRY", "ghcr.io/svendanilborodun"),
                          ("REGISTRY_FALLBACK", "nettername")):
            p = patch.object(docker_manager, attr, val)
            p.start()
            self.addCleanup(p.stop)

    @patch("gui.app.docker_manager._pull_one_image", return_value=image_pull.Pulled(True))
    @patch("gui.app.docker_manager._host_reachable", return_value=True)
    def test_primary_success_no_fallback(self, _reach, mock_pull):
        ok = docker_manager._pull_image_with_fallback(
            "ghcr.io/svendanilborodun/physical-ai-server:latest", 0, 1
        )
        self.assertTrue(ok)
        mock_pull.assert_called_once()
        self.assertEqual(
            mock_pull.call_args[0][0],
            "ghcr.io/svendanilborodun/physical-ai-server:latest",
        )

    @patch("gui.app.docker_manager.subprocess.run")
    @patch("gui.app.docker_manager._pull_one_image")
    @patch("gui.app.docker_manager._host_reachable", return_value=True)
    def test_fallback_pull_and_retag_on_primary_failure(self, _reach, mock_pull, mock_run):
        # GHCR pull fails, the Docker Hub twin succeeds; `docker tag` returns 0.
        mock_pull.side_effect = lambda image, *a, **k: image_pull.Pulled(
            image.startswith("nettername/"), why=image_pull.NOT_THERE)
        mock_run.return_value = MagicMock(returncode=0)
        ok = docker_manager._pull_image_with_fallback(
            "ghcr.io/svendanilborodun/physical-ai-server:latest", 0, 1
        )
        self.assertTrue(ok)
        pulled = [c[0][0] for c in mock_pull.call_args_list]
        self.assertIn("ghcr.io/svendanilborodun/physical-ai-server:latest", pulled)
        self.assertIn("nettername/physical-ai-server:latest", pulled)
        # A `docker tag nettername/... ghcr.io/...` was issued, then the
        # redundant fallback tag was removed (de-clutters `docker image ls`).
        run_cmds = [c[0][0] for c in mock_run.call_args_list]
        self.assertTrue(any("tag" in cmd for cmd in run_cmds),
                        f"expected a `docker tag` call, got {run_cmds}")
        self.assertTrue(any("rm" in cmd for cmd in run_cmds),
                        f"expected the fallback tag to be removed, got {run_cmds}")

    @patch("gui.app.docker_manager.subprocess.run")
    @patch("gui.app.docker_manager._pull_one_image", return_value=image_pull.Pulled(why=image_pull.NOT_THERE))
    @patch("gui.app.docker_manager._host_reachable", return_value=True)
    def test_both_fail_returns_false(self, _reach, _pull, _run):
        ok = docker_manager._pull_image_with_fallback(
            "ghcr.io/svendanilborodun/physical-ai-server:latest", 0, 1
        )
        self.assertFalse(ok)

    def test_a_line_that_broke_or_a_full_disk_never_goes_to_docker_hub(self):
        """Hub begins at the first byte, over the same line, onto the same disk, and
        counts the try against the whole school. One look there is left for an image
        that is not here at all."""
        broke = image_pull.Pulled(why=image_pull.SILENT, came=5)
        for got, here, asked in ((broke, True, 0), (broke, False, 1), (image_pull.Pulled(why=image_pull.FULL), False, 0),
                                 (image_pull.Pulled(why=image_pull.LIMIT), False, 0)):
            with self.subTest(why=got.why, here=here), \
                    patch.object(docker_manager, "_image_present_locally", return_value=here), \
                    patch.object(docker_manager, "_pull_one_image", return_value=got), \
                    patch.object(docker_manager, "_pull_fallback_and_retag", return_value=True) as hub:
                self.assertEqual(docker_manager._pull_image_with_fallback(
                    "ghcr.io/svendanilborodun/physical-ai-server:latest", 0, 1), bool(asked))
                self.assertEqual(hub.call_count, asked)

    def test_a_full_disk_comes_with_what_to_do_about_it(self):
        # The twin only states it: here somebody can make room, on the Pi nobody can.
        said = []
        with patch.object(image_pull, "load", return_value=image_pull.Pulled(why=image_pull.FULL)):
            self.assertFalse(docker_manager._pull_one_image("ghcr.io/o/x:1", 0, 1, log=said.append))
        self.assertIn("Bitte Platz schaffen und noch einmal versuchen.", said[-1])

    def test_docker_hub_is_asked_again_only_when_it_brought_bytes(self):
        for came, tries in ((0, 1), (5, 2)):
            with self.subTest(came=came), \
                    patch.object(image_pull, "pull", return_value=image_pull.Pulled(why=image_pull.LINE, came=came)) as one, \
                    patch.object(image_pull.time, "sleep"):
                self.assertFalse(docker_manager._pull_fallback_and_retag(
                    "ghcr.io/svendanilborodun/physical-ai-server:latest", 0, 1))
                self.assertEqual(one.call_count, tries)

    def test_dockerd_is_restarted_only_when_it_seems_stuck(self):
        """The restart ends every container of the distro."""
        for why, resets in ((image_pull.LINE, 0), (image_pull.NOT_THERE, 0), (image_pull.FULL, 0),
                            (image_pull.SILENT, 1), (image_pull.NO_DOCKER, 3)):
            with self.subTest(why=why), \
                    patch.object(image_pull, "pull", return_value=image_pull.Pulled(why=why)), \
                    patch.object(image_pull.time, "sleep"), \
                    patch.object(docker_manager, "_reset_dockerd") as reset:
                self.assertFalse(docker_manager._pull_one_image("ghcr.io/o/x:1", 0, 1))
                self.assertEqual(reset.call_count, resets)


class TestComposePull(unittest.TestCase):
    """The refresh before a start: bounded for an image that is here, patient for one that is not."""

    def test_the_limit_is_for_a_refresh_alone(self):
        for here, limit in ((True, docker_manager._REFRESH_LIMIT_S), (False, None)):
            with self.subTest(here=here), \
                    patch.object(docker_manager, "SKIP_AUTO_PULL", False), \
                    patch.object(docker_manager, "is_registry_reachable", return_value=True), \
                    patch.object(docker_manager, "_image_is_current", return_value=False), \
                    patch.object(docker_manager, "_image_present_locally", return_value=here), \
                    patch.object(docker_manager, "_pull_image_with_fallback", return_value=True) as pull:
                self.assertTrue(docker_manager._compose_pull(service="physical_ai_manager"))
                pull.assert_called_once()
                got = pull.call_args.kwargs["limit_s"]
                self.assertTrue(got is None if limit is None else 0 < got <= limit, got)

    def test_it_is_one_limit_for_all_of_them(self):
        clock, limits = [0.0], []

        def slow(img, i, n, log=None, limit_s=None):
            limits.append(limit_s)
            clock[0] += 1000
            return False
        with patch.object(docker_manager, "SKIP_AUTO_PULL", False), \
                patch.object(docker_manager, "is_registry_reachable", return_value=True), \
                patch.object(docker_manager, "_image_is_current", return_value=False), \
                patch.object(docker_manager, "_image_present_locally", return_value=True), \
                patch.object(docker_manager.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(docker_manager, "_pull_image_with_fallback", side_effect=slow):
            docker_manager._compose_pull()
        self.assertEqual(limits[:3], [1800, 800, 1.0])


class TestTheHonestEnd(unittest.TestCase):
    """„Images sind aktuell“ needs that every image was asked for."""

    def _kept(self, reachable, pulled, remote=("sha256:" + "b" * 64,)):
        kept = []
        with patch.object(docker_manager, "SKIP_AUTO_PULL", False), \
                patch.object(docker_manager, "is_registry_reachable", return_value=reachable), \
                patch.object(docker_manager, "_get_local_repo_digest", return_value="sha256:" + "a" * 64), \
                patch.object(docker_manager, "_get_remote_digest_candidates", return_value=set(remote)), \
                patch.object(docker_manager, "_pull_image_with_fallback", return_value=pulled) as self.pull, \
                patch.object(docker_manager, "prune_superseded_tags"), \
                patch.object(docker_manager, "_save_last_pull_info"), \
                patch.object(docker_manager.subprocess, "run", return_value=MagicMock(returncode=0, stdout="id")):
            docker_manager.check_for_updates(kept_out=kept)
        return kept

    def test_what_could_not_be_checked_or_loaded_is_named(self):
        self.assertEqual(self._kept(False, True), docker_manager.ALL_IMAGES)
        self.assertEqual(self._kept(True, False), docker_manager.ALL_IMAGES)
        self.assertEqual(self._kept(True, True), [])

    def test_an_image_that_is_here_and_could_not_be_checked_is_named_and_not_loaded(self):
        """A registry that takes the connection and stays silent held the start for over an hour, with every image here."""
        self.assertEqual(self._kept(True, True, remote=()), docker_manager.ALL_IMAGES)
        self.pull.assert_not_called()

    def test_the_window_says_ok_only_then(self):
        src = (Path(docker_manager.__file__).parent / "gui_app.py").read_text(encoding="utf-8")
        i = src.index("docker_manager.check_for_updates(")
        after = src[i:i + 1200]
        self.assertLess(after.index("if kept:"), after.index("[OK] Images auf neueste Version"))
        self.assertIn("kept_out=kept", after)


class TestPruneSupersededTags(unittest.TestCase):
    """prune_superseded_tags removes local tags != IMAGE_TAG across both
    registries (the GUI-path equivalent of pull_images.ps1's tag sweep — the
    disk leak that bloated the v2.13.0 incident VHDX)."""

    def setUp(self):
        for attr, val in (("REGISTRY", "ghcr.io/svendanilborodun"),
                          ("REGISTRY_FALLBACK", "nettername"),
                          ("IMAGE_TAG", "2.13.0"),
                          ("IMAGE_NAMES", ["open-manipulator"])):
            p = patch.object(docker_manager, attr, val)
            p.start()
            self.addCleanup(p.stop)

    @patch("gui.app.docker_manager.subprocess.run")
    def test_removes_superseded_keeps_current(self, mock_run):
        def _run(cmd, *a, **k):
            if "images" in cmd:  # the `docker images <repo> --format {{.Tag}}` probe
                return MagicMock(returncode=0, stdout="2.13.0\n2.11.0\n<none>\n")
            return MagicMock(returncode=0, stdout="")  # the rm calls
        mock_run.side_effect = _run
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("EDUBOTICS_IMAGE_TAG", None)
            removed = docker_manager.prune_superseded_tags()
        rm_targets = [c[0][0][-1] for c in mock_run.call_args_list if "rm" in c[0][0]]
        # Superseded :2.11.0 removed on BOTH registries; :2.13.0 and <none> kept.
        self.assertIn("ghcr.io/svendanilborodun/open-manipulator:2.11.0", rm_targets)
        self.assertIn("nettername/open-manipulator:2.11.0", rm_targets)
        self.assertNotIn("ghcr.io/svendanilborodun/open-manipulator:2.13.0", rm_targets)
        self.assertNotIn("ghcr.io/svendanilborodun/open-manipulator:<none>", rm_targets)
        self.assertEqual(removed, 2)

    @patch("gui.app.docker_manager.subprocess.run")
    def test_explicit_image_tag_pin_disables_the_prune(self, mock_run):
        """EDUBOTICS_IMAGE_TAG is the documented per-rig ROLLBACK override.

        A teacher pins a broken rig back to 2.12.1 and launches the GUI: the
        auto-pull fetches 2.12.1, reports a clean update (any_updated and not
        any_failed), and the prune would then delete every :2.13.0 tag on BOTH
        registries — so removing the override later forces a fresh ~6 GB pull
        (15-30 min on a school link). An explicit pin means the operator is
        managing tags deliberately; reclaiming disk is not worth destroying
        their way back."""
        logs: list[str] = []
        with patch.dict(os.environ, {"EDUBOTICS_IMAGE_TAG": "2.12.1"}):
            removed = docker_manager.prune_superseded_tags(log=logs.append)
        self.assertEqual(removed, 0)
        mock_run.assert_not_called()
        self.assertTrue(any("EDUBOTICS_IMAGE_TAG" in line for line in logs), logs)


class TestPullImagesOfflineShortCircuit(unittest.TestCase):
    """pull_images must short-circuit offline like check_for_updates does.

    Without it a first install with no internet burns the full retry ladder per
    MISSING image: 3 primary attempts + 3 Hub attempts, with _pull_one_image
    calling _reset_dockerd on every attempt >= 2 — 4 dockerd restarts per image,
    x3 images. Two 5 s TCP probes settle it instead."""

    @patch("gui.app.docker_manager.prune_superseded_tags")
    @patch("gui.app.docker_manager._pull_image_with_fallback")
    @patch("gui.app.docker_manager.is_registry_reachable", return_value=False)
    @patch("gui.app.docker_manager.images_exist")
    def test_offline_with_missing_images_fails_fast(
        self, mock_present, _reach, mock_pull, mock_prune
    ):
        mock_present.return_value = {img: False for img in ALL_IMAGES}
        logs: list[str] = []
        # False, not True: the caller's German "Internetverbindung prüfen" is
        # the honest outcome — a silent success over absent images would let
        # startup continue as if the stack could run.
        self.assertFalse(docker_manager.pull_images(log=logs.append))
        mock_pull.assert_not_called()
        mock_prune.assert_not_called()
        self.assertTrue(
            any("nicht erreichbar" in line for line in logs), logs)

    @patch("gui.app.docker_manager.prune_superseded_tags")
    @patch("gui.app.docker_manager._pull_image_with_fallback")
    @patch("gui.app.docker_manager.is_registry_reachable", return_value=False)
    @patch("gui.app.docker_manager.images_exist")
    def test_offline_with_all_images_present_still_succeeds(
        self, mock_present, mock_reach, mock_pull, _prune
    ):
        # Nothing to pull -> the offline state is irrelevant; returning False
        # here would fail a perfectly healthy offline classroom at startup.
        mock_present.return_value = {img: True for img in ALL_IMAGES}
        self.assertTrue(docker_manager.pull_images())
        mock_pull.assert_not_called()
        mock_reach.assert_not_called()

    @patch("gui.app.docker_manager.prune_superseded_tags")
    @patch("gui.app.docker_manager._pull_image_with_fallback", return_value=True)
    @patch("gui.app.docker_manager.is_registry_reachable", return_value=True)
    @patch("gui.app.docker_manager.images_exist")
    def test_online_still_pulls_the_missing_images(
        self, mock_present, _reach, mock_pull, _prune
    ):
        mock_present.return_value = {img: False for img in ALL_IMAGES}
        self.assertTrue(docker_manager.pull_images())
        self.assertEqual(mock_pull.call_count, len(ALL_IMAGES))


class TestRegistryResolution(unittest.TestCase):
    """constants.py resolves REGISTRY / REGISTRY_FALLBACK / IMAGE_TAG via
    env → docker/versions.env → hardcoded default (GHCR primary)."""

    def test_resolve_setting_env_override(self):
        from gui.app import constants
        with patch.dict(os.environ, {"EDUBOTICS_TEST_REG": "myreg"}):
            self.assertEqual(
                constants._resolve_setting("EDUBOTICS_TEST_REG", "TEST_REG", "default"),
                "myreg",
            )

    def test_resolve_setting_default_when_absent(self):
        from gui.app import constants
        self.assertEqual(
            constants._resolve_setting(
                "EDUBOTICS_DEFINITELY_UNSET_XYZ", "UNSET_KEY_XYZ", "thedefault"
            ),
            "thedefault",
        )

    @unittest.skipIf(os.environ.get("EDUBOTICS_REGISTRY"), "registry overridden in env")
    def test_default_registry_is_ghcr_with_hub_fallback(self):
        from gui.app import constants
        self.assertTrue(constants.REGISTRY.startswith("ghcr.io/"))
        self.assertEqual(constants.REGISTRY_FALLBACK, "nettername")
        self.assertTrue(all(img.startswith("ghcr.io/") for img in constants.ALL_IMAGES))


class TestFleetEnumerationsCarryTheRunner(unittest.TestCase):
    """The `code_runner` container (2026-09-21) is a FOURTH image and a fourth
    project container. Every place the Windows side enumerates the stack must
    say so, or the runner is silently never pulled, never pruned, never torn
    down, and a stack with only the runner alive reads as "nothing running".
    """

    _FOUR_IMAGES = ["open-manipulator", "physical-ai-server", "physical-ai-manager",
                    "code-runner"]
    _FOUR_CONTAINERS = ("open_manipulator", "physical_ai_server", "physical_ai_manager",
                        "code_runner")
    _PS1 = os.path.join(_REPO_ROOT, "installer", "scripts", "pull_images.ps1")
    _DM_SRC = os.path.join(_REPO_ROOT, "gui", "app", "docker_manager.py")
    # Every installer script that carries its OWN image list, and the regex
    # whose group 1 is that list's body. pull_images.ps1 pulls it,
    # finalize_install.ps1::Test-ImagesPresent is both finalize's skip gate and
    # its post-pull verification, verify_system.ps1 reports it.
    _INSTALLER_IMAGE_LISTS = {
        "pull_images.ps1": r"^\$repoNames = @\(([^\r\n]*)\)\r?$",
        "finalize_install.ps1": r"foreach \(\$name in @\(([^\r\n]*?)\)\) \{",
        "verify_system.ps1": r"^\$images = @\(\r?\n([\s\S]*?)\r?\n\)\r?$",
    }
    # A short name as pull_images/finalize spell it, or inside verify_system's
    # full "${registry}/<name>:${imageTag}" ref.
    _IMAGE_NAME_IN_LIST = re.compile(r'"(?:\$\{registry\}/)?([a-z0-9-]+)(?::\$\{imageTag\})?"')

    def test_image_names_has_four_names_with_the_runner_last(self):
        from gui.app import constants
        self.assertEqual(constants.IMAGE_NAMES, self._FOUR_IMAGES)
        self.assertEqual(constants.IMAGE_CODE_RUNNER, constants.image_ref("code-runner"))
        self.assertEqual(len(constants.ALL_IMAGES), 4)
        self.assertIn(constants.IMAGE_CODE_RUNNER, constants.ALL_IMAGES)

    def test_the_service_image_map_names_the_runner(self):
        from gui.app import constants
        self.assertEqual(docker_manager._SERVICE_IMAGE["code_runner"],
                         constants.IMAGE_CODE_RUNNER)
        self.assertEqual(set(docker_manager._SERVICE_IMAGE), set(self._FOUR_CONTAINERS))

    def test_project_containers_and_the_status_probe_carry_the_runner(self):
        self.assertEqual(docker_manager.PROJECT_CONTAINERS, self._FOUR_CONTAINERS)
        inspected = []

        def _run(cmd, *a, **k):
            inspected.append(cmd[-1])
            return MagicMock(returncode=0, stdout="running\n")

        with patch("gui.app.docker_manager.subprocess.run", side_effect=_run):
            status = docker_manager.get_container_status()
        self.assertEqual(set(inspected), set(self._FOUR_CONTAINERS))
        self.assertEqual(set(status), set(self._FOUR_CONTAINERS))

    def test_the_data_volume_suffixes_stay_three_and_say_why_the_ipc_volume_is_excluded(self):
        # code_runner_ipc holds two socket files, both unlinked-before-bind by
        # their owners; a factory reset that deleted it would only race a
        # running stack. DELIBERATELY not in the set — and the tuple says so.
        self.assertEqual(docker_manager.EDUBOTICS_DATA_VOLUME_SUFFIXES,
                         ("ai_workspace", "huggingface_cache", "edubotics_calib"))
        with open(self._DM_SRC, encoding="utf-8") as handle:
            src = handle.read()
        idx = src.index("EDUBOTICS_DATA_VOLUME_SUFFIXES = (")
        preamble = src[max(0, idx - 1200):idx]
        self.assertIn("code_runner_ipc", preamble,
                      "the exclusion of code_runner_ipc must be written beside the tuple")

    def test_pull_images_ps1_pulls_four_repos_and_keeps_its_encoding(self):
        with open(self._PS1, "rb") as handle:
            raw = handle.read()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "pull_images.ps1 lost its UTF-8 BOM")
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), "pull_images.ps1 is no longer CRLF")
        text = raw.decode("utf-8-sig")
        self.assertIn('$repoNames = @("open-manipulator", "physical-ai-server", '
                      '"physical-ai-manager", "code-runner")', text)
        # The runner is a HARD install dependency by design: a release whose
        # code-runner never published fails every install loudly here, not at
        # the first „Umgebung starten".
        self.assertRegex(text, r'Failed to pull \$primary \(GHCR and Docker Hub fallback\)"'
                               r' -ForegroundColor Red\r\n\s+exit 1')

    def test_every_installer_ps1_enumerates_exactly_the_image_names(self):
        """Three installer scripts each carry their own image list; a name
        missing from one of them is invisible THERE. finalize_install.ps1 once
        kept three names after pull_images.ps1 gained the fourth: its
        Test-ImagesPresent skipped the pull over an install whose code-runner
        was absent, printed „Images bereitgestellt (Zustand verifiziert)" and
        exited 0 — and never retried on any later run. The lists are compared
        to IMAGE_NAMES exactly, so a stale fifth name fails here too."""
        from gui.app import constants
        scripts = os.path.join(_REPO_ROOT, "installer", "scripts")
        for name, pattern in self._INSTALLER_IMAGE_LISTS.items():
            with self.subTest(script=name):
                with open(os.path.join(scripts, name), "rb") as handle:
                    raw = handle.read()
                self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), f"{name} lost its UTF-8 BOM")
                self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"{name} is no longer CRLF")
                text = raw.decode("utf-8-sig")
                match = re.search(pattern, text, re.MULTILINE)
                self.assertIsNotNone(match, f"{name}: the image list moved; update the pattern")
                self.assertEqual(self._IMAGE_NAME_IN_LIST.findall(match.group(1)),
                                 constants.IMAGE_NAMES)

    def test_no_prose_still_counts_three_containers(self):
        with open(self._DM_SRC, encoding="utf-8") as handle:
            src = handle.read()
        for stale in ("all 3 containers", "The three project containers",
                      "three `docker inspect`", "three 10 s timeouts",
                      "take down all three containers"):
            self.assertFalse(stale in src, f"docker_manager.py still says {stale!r}")


if __name__ == "__main__":
    unittest.main()
