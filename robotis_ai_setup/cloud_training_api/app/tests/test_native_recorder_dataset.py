# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The API's start checks accept what the native recorder writes (spec C, C5-00; Rule §5's fence, half a).

The native engine records with LeRobot 0.6.1 while the cloud trains with 0.5.1. This is a dataset the native recorder
wrote (``native/tests/fixtures/v1_dataset_061``, held to the recorder by ``native/tests/test_v1_dataset_fixture.py``),
read from disk through the REAL preflight and the REAL feature rules a start runs; only the Hub is a folder. The other
half, LeRobot 0.5.1 training it, is ``native/tests/fence/``.
"""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.services import artifact_validation as A
from app.services import dataset_preflight as P

FIXTURE = Path(__file__).resolve().parents[4] / "native" / "tests" / "fixtures" / "v1_dataset_061"
NAME, REVISION = "schule/v1_studio_wuerfel", "a" * 40


class _NoHubError(Exception):
    """Stands for every huggingface_hub error: a folder raises none."""


def _hub(root):
    """huggingface_hub over a folder, answering only for the dataset and the commit it was asked for."""
    def download(repo_id, filename, repo_type, revision, token):
        assert (repo_id, repo_type, revision, token) == (NAME, "dataset", REVISION, False)
        return str(root / filename)

    def files(repo_id, repo_type, revision):
        assert (repo_id, repo_type, revision) == (NAME, "dataset", REVISION)
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())

    return lambda: SimpleNamespace(
        HfApi=lambda token: SimpleNamespace(list_repo_files=files), hf_hub_download=download,
        HfHubHTTPError=_NoHubError, RepositoryNotFoundError=_NoHubError, RevisionNotFoundError=_NoHubError,
        GatedRepoError=_NoHubError)


def _preflight(root):
    with patch.object(P, "_hub", _hub(root)):
        return P.preflight_dataset(NAME, False, "act", revision=REVISION)


class TheNativeRecordersDataset(unittest.TestCase):

    def test_the_preflight_and_the_feature_rules_accept_it(self):
        info = _preflight(FIXTURE)
        self.assertEqual((info["codebase_version"], info["robot_type"], info["total_frames"]), ("v3.0", "v1_studio", 25))
        self.assertIn("edubotics.timing", info["features"])         # a column of the V1's that no policy is given
        inputs, outputs = A.dataset_policy_features(info["features"])
        A.act_feature_rules(inputs, outputs)
        self.assertEqual((sorted(inputs), list(outputs)), (
            ["observation.images.gripper", "observation.images.scene", "observation.state"], ["action"]))

    def test_it_was_really_judged(self):
        """The same calls refuse the fixture once its codebase is another, a statistic is gone or a picture is flat."""
        def broken(name, change):
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            root = Path(folder.name)
            for path in FIXTURE.rglob("*"):
                if path.is_file():
                    (root / path.relative_to(FIXTURE)).parent.mkdir(parents=True, exist_ok=True)
                    (root / path.relative_to(FIXTURE)).write_bytes(path.read_bytes())
            doc = json.loads((root / "meta" / name).read_text(encoding="utf-8"))
            change(doc)
            (root / "meta" / name).write_text(json.dumps(doc), encoding="utf-8")
            return root

        for name, change in (("info.json", lambda d: d.update(codebase_version="v3.1")),
                             ("stats.json", lambda d: d["action"].pop("q99"))):
            with self.subTest(name), self.assertRaises(P.DatasetRefused):
                _preflight(broken(name, change))
        features = copy.deepcopy(json.loads((FIXTURE / "meta" / "info.json").read_text(encoding="utf-8"))["features"])
        features["observation.images.scene"]["shape"] = [480, 640]
        with self.assertRaises(A.ArtifactRefused):
            A.act_feature_rules(*A.dataset_policy_features(features))


if __name__ == "__main__":
    unittest.main()
