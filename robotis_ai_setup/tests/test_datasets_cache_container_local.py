#!/usr/bin/env python3
"""F1 follow-up: the HF ``datasets`` reader's cache lives in the server
container itself, never in the persistent ``huggingface_cache`` volume.

Every per-episode checkpoint (LeRobot's resume()) and every integrity check
loads the episode table through ``datasets.Dataset.from_parquet``, which writes
an Arrow copy into ``HF_DATASETS_CACHE`` keyed by the file set; a checkpoint
always sees a new file set, so those copies are never reused (about
1.5 KB x N^2 for a dataset grown to N episodes). In the volume they would pile
up forever; in the container's writable layer they go with the container
(``compose down`` on Windows, ``stop`` + ``rm -f`` on the Pi). The cache is
derived from the dataset's own files and a miss rebuilds it, so nothing relies
on it persisting. The path is the image's ``ENV`` — never a compose
``environment:`` key, so an older compose cannot move it back.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DOCKER = REPO / 'robotis_ai_setup' / 'docker'
THIN = DOCKER / 'physical_ai_server' / 'Dockerfile'
COMPOSES = [DOCKER / 'docker-compose.yml', DOCKER / 'docker-compose.gpu.yml', DOCKER / 'docker-compose.opi.yml',
            REPO / 'robotis_ai_setup' / 'pi_agent' / 'docker' / 'docker-compose.opi.yml']
VOLUME_MOUNT = '/root/.cache/huggingface'


def _cache_path():
    m = re.search(r'^ENV HF_DATASETS_CACHE=(\S+)\s*$', THIN.read_text(encoding='utf-8'), re.M)
    return m.group(1) if m else None


class TheDatasetsCacheIsContainerLocal(unittest.TestCase):

    def test_the_image_sets_it_outside_the_volume(self):
        path = _cache_path()
        self.assertIsNotNone(path, 'the thin Dockerfile sets no HF_DATASETS_CACHE')
        self.assertTrue(path.startswith('/'), path)
        self.assertFalse(path == VOLUME_MOUNT or path.startswith(VOLUME_MOUNT + '/'),
                         f'{path} lies in the persistent huggingface_cache volume')

    def test_no_compose_sets_it_and_no_mount_holds_it(self):
        path = _cache_path()
        self.assertIsNotNone(path, 'the thin Dockerfile sets no HF_DATASETS_CACHE')
        for compose in COMPOSES:
            text = compose.read_text(encoding='utf-8')
            self.assertNotIn('HF_DATASETS_CACHE', text, f'{compose.name} sets HF_DATASETS_CACHE')
            # neither a volume nor a tmpfs (RAM under mem_limit) may hold it
            for target in re.findall(r'^\s*-\s*[^\s:]*:?(/[^\s:]+)', text, re.M):
                self.assertFalse(path == target or path.startswith(target.rstrip('/') + '/'),
                                 f'{compose.name} mounts {target} over {path}')


if __name__ == '__main__':
    unittest.main()
