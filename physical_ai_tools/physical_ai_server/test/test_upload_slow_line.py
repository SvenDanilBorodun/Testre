# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A video goes up over a slow school line (2026-12-25; ``test_download_slow_line.py`` is the way down).

``hf_xet`` sends up to 64 MB in one request and ends it after 300 s, however well it goes: 5 MB at a classroom's share of 2
Mbit/s, so every video that was longer started over until its tries were used up. And the worker's watch heard of a file when
it was whole. The library and the wire are the real ones here; the storage takes every piece and keeps none.
"""

import os
import queue
import threading

import pytest

pytest.importorskip('huggingface_hub')
pytest.importorskip('hf_xet')

import loopback_hub  # noqa: E402
from physical_ai_server.data_processing import progress_tracker as tracker  # noqa: E402

REPO = 'lena-schmidt/omx_f_a'


def test_the_bytes_of_a_video_are_told_while_they_leave(tmp_path, monkeypatch):
    """The line stands still in the middle of the video until a part of it was told."""
    from huggingface_hub import CommitOperationAdd, HfApi
    from huggingface_hub.utils import _detect_agent, _xet_progress_reporting as reporting
    monkeypatch.setattr(_detect_agent, '_registry', {})         # else asked of huggingface.co, once a day
    monkeypatch.setattr(reporting, 'XetUploadProgressReporter', reporting.XetUploadProgressReporter)
    (tmp_path / 'hub').mkdir()
    video = tmp_path / 'file-000.mp4'
    video.write_bytes(os.urandom(4_000_000))
    told, half = queue.Queue(), threading.Event()
    tracker.install_upload_bytes_forwarder(told)
    with loopback_hub.server(tmp_path / 'hub') as hub:
        hub.xet_cas = hub.endpoint
        hub.line = lambda path, at: at < 2_000_000 or half.wait(60)
        api = HfApi(endpoint=hub.endpoint, token=loopback_hub.LENA)
        api.create_repo(REPO, repo_type='dataset')
        upload = threading.Thread(target=lambda: api.preupload_lfs_files(
            REPO, additions=[CommitOperationAdd(video.name, str(video))], repo_type='dataset'))
        upload.start()
        try:
            first = told.get(timeout=60)
            assert upload.is_alive()
        finally:
            half.set()
            upload.join(60)
    assert first['type'] == tracker.UPLOAD_BYTES_ITEM_TYPE and 0 < first['bytes'] < 4_000_000
    last = first
    while not told.empty():
        now = told.get()
        assert now['bytes'] > last['bytes'], 'only what is new is told'
        last = now
    assert last['bytes'] >= 4_000_000


def test_a_request_has_the_time_its_bytes_need_on_a_slow_line(monkeypatch):
    """The largest one, 64 MB, at a fifteenth of 1 Mbit/s. The library reads its limit from the environment when the first
    upload begins; a line that is dead is the worker's own watch's to find, now that it is told the bytes."""
    from huggingface_hub.utils import _xet_progress_reporting as reporting
    import hf_xet
    monkeypatch.setattr(reporting, 'XetUploadProgressReporter', reporting.XetUploadProgressReporter)
    monkeypatch.setenv('HF_XET_CLIENT_READ_TIMEOUT', 'the test puts it back')
    monkeypatch.delenv('HF_XET_CLIENT_READ_TIMEOUT')
    before = dict(hf_xet.XetConfig())['client.read_timeout'].total_seconds()
    tracker.install_upload_bytes_forwarder(queue.Queue())
    after = dict(hf_xet.XetConfig())['client.read_timeout'].total_seconds()
    assert before == 300 and after >= 2 * 64e6 / (1e6 / 15 / 8)
