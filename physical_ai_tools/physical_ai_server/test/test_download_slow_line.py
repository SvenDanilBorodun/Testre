# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A dataset is loaded over a slow school line, and a dead one is still found (2026-12-25).

``huggingface_hub`` writes a file in pieces of 10 MB, eight files at once, and gives up a connection that is quiet for ten
seconds together with the piece it had not written yet. The supervisor saw only the disk and ended the worker after 120 s: at
2 Mbit/s 30 MB had come and 0.2 MB were counted, every try alike, and no such dataset could ever be loaded.

The service, its worker, the library and the wire are the real ones here; only LeRobot's last look is a stand-in (CI's
Python has no LeRobot) and, where a line is slow or dead, the limit is shorter.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import types

import pytest

httpx = pytest.importorskip('httpx')
pytest.importorskip('huggingface_hub')
pytest.importorskip('av')
pytest.importorskip('pyarrow')

from child_path import with_path  # noqa: E402
import loopback_hub  # noqa: E402
from loopback_hub import LENA  # noqa: E402
from physical_ai_server.daten import download_worker  # noqa: E402
from physical_ai_server.daten import node_service as NS  # noqa: E402
from physical_ai_server.data_processing import dataset_paths as P  # noqa: E402
from physical_ai_server.data_processing import hf_token_store  # noqa: E402
from test_v3_surgery_layout import build_dataset  # noqa: E402

REPO = 'lena-schmidt/omx_f_a'
WORKER = '''
import sys, types
local = types.ModuleType('physical_ai_server.data_processing.lerobot_local')
local.LeRobotDataset = lambda repo_id, root=None, **kw: None
sys.modules[local.__name__] = local
from physical_ai_server.daten import download_worker
import huggingface_hub.file_download as library
library.time = types.SimpleNamespace(sleep=lambda _s: None)      # it waits a second before each new connection
sys.exit(download_worker.main())
'''
STALL_S = 8.0
VIDEOS = 8
PIECES = 5                                         # of the line, in a video that is just longer than one piece the worker writes


class Loading:
    """One dataset with ``VIDEOS`` more videos on a hub of its own, and its download by the service."""

    def __init__(self, hub, tmp_path, monkeypatch, video_bytes):
        self.hub, self.target = hub, tmp_path / 'datasets' / REPO
        self.source = build_dataset(tmp_path / 'made', lengths=(3, 4))
        cameras = sorted((self.source / 'videos').iterdir())
        self.videos = []
        for i in range(VIDEOS):
            video = cameras[i % len(cameras)] / 'chunk-000' / f'file-{100 + i:03d}.mp4'
            video.write_bytes(os.urandom(video_bytes))
            self.videos.append(video.relative_to(self.source).as_posix())
        self.head = hub.store.put_tree(REPO, self.source, private=True)
        (tmp_path / 'token').write_text(LENA, encoding='utf-8')
        for name in ('HF_TOKEN', 'HF_HUB_OFFLINE', 'HF_HUB_DOWNLOAD_TIMEOUT', 'HF_HUB_ETAG_TIMEOUT'):
            monkeypatch.delenv(name, raising=False)
        for name, value in {'HF_TOKEN_PATH': tmp_path / 'token', 'HF_ENDPOINT': hub.endpoint, 'HF_HOME': tmp_path / 'hf',
                            'HF_HUB_DISABLE_TELEMETRY': '1'}.items():
            monkeypatch.setenv(name, str(value))
        node = types.SimpleNamespace(on_recording=False, data_manager=None, hf_api_worker=None, robot_type='omx_f',
                                     get_logger=lambda: types.SimpleNamespace(info=print))
        self.service = NS.DatenService(node, root=tmp_path / 'datasets', ros=False, start_threads=False,
                                       token_reader=lambda: LENA, secret=b's' * 32)
        code = with_path(WORKER, Path(NS.__file__).resolve().parents[2])
        self.service._popen = lambda argv, **kw: subprocess.Popen([sys.executable, '-X', 'utf8', '-I', '-c', code], **kw)

    def load(self, stall_s=NS.C.DOWNLOAD_STALL_S):
        """The result. ``stall_s`` holds from the first word of the worker on: how long a Python starts is not the point."""
        self.target.parent.mkdir(parents=True, exist_ok=True)
        request = {'repo_id': REPO, 'revision': self.head, 'target_dir': str(self.target), 'mode': 'new', 'display_name': None,
                   'robot_type': 'omx_f', 'token_fp': hf_token_store.fingerprint(LENA), 'private': None, 'meta_digest': None}
        worker = NS.DownloadProcess(self.service, request)

        def poll(seconds, sleep=time.sleep):
            if worker.total:
                self.service.download_stall_s = stall_s
            sleep(seconds)
        self.service._sleep = poll
        return worker.run(threading.Event())

    def asked(self, video):
        """The first byte of every request for ``video``."""
        return [begin for file, begin in self.hub.sent_from if file == video]


@pytest.fixture()
def loading(tmp_path, monkeypatch, request):
    (tmp_path / 'hub').mkdir()
    with loopback_hub.server(tmp_path / 'hub') as hub:
        yield Loading(hub, tmp_path, monkeypatch, getattr(request, 'param', 320_000))


@pytest.mark.parametrize('loading', [PIECES * loopback_hub.PIECE], indirect=True)
def test_a_line_on_which_nothing_is_written_in_time_loads_the_dataset(loading):
    """All eight are under way at once, and the limit is long over before one of them has a whole piece. One of the
    connections is quiet for longer than the library's ten seconds while the others bring their bytes: nobody asks for its
    file again."""
    one_line, quiet, begun, whole = threading.Lock(), loading.videos[0], time.monotonic(), 2.5 * STALL_S

    def slow(file, at):
        if file == quiet and at == loopback_hub.PIECE:
            time.sleep(12)
        if file in loading.videos:
            with one_line:
                time.sleep(whole / (VIDEOS * PIECES))
    loading.hub.line = slow
    result = loading.load(STALL_S)
    assert result['ok'], f'{result} after {time.monotonic() - begun:.0f} s'
    assert all((P.live_dir(loading.target) / video).read_bytes() == (loading.source / video).read_bytes() for video in loading.videos)
    assert {video: loading.asked(video) for video in loading.videos} == {video: [0] for video in loading.videos}


class Answer:
    """What the worker reads of an answer of the library's client."""

    def __init__(self, came, file='a.mp4', begin=None, open_for=0):
        self.num_bytes_downloaded, self.open_for = came, open_for
        self.request = types.SimpleNamespace(url=httpx.URL(f'https://hub.example/{file}?signed={id(self)}'))
        self.status_code = 200 if begin is None else 206
        self.headers = httpx.Headers({} if begin is None else {'Content-Range': f'bytes {begin}-999/1000'})

    @property
    def is_closed(self):
        self.open_for -= 1
        return self.open_for < 0


def counted(*answers):
    """The count after each of ``answers`` has begun."""
    arrivals, counts = download_worker._Arrivals(), []
    for answer in answers:
        arrivals.begins(answer)
        counts.append(arrivals.total())
    return counts


def test_an_answer_that_is_over_stays_counted():
    """One that ends while the worker counts as well: a count that falls would hide the next bytes from the watch."""
    arrivals = download_worker._Arrivals()
    arrivals.begins(Answer(7, open_for=1))
    assert [arrivals.total() for _ in range(3)] == [7, 7, 7]


def test_what_is_loaded_again_is_nothing_new():
    """A proxy that answers „the rest, please“ with the whole file, on a line that is cut again and again: every byte was
    taken for progress and the download went round for its six hours."""
    assert counted(Answer(500), Answer(300), Answer(500), Answer(600)) == [500, 500, 500, 600]


def test_the_rest_of_a_file_counts_from_where_it_begins():
    assert counted(Answer(500), Answer(100, begin=450), Answer(9, file='b.mp4')) == [500, 550, 559]


@pytest.mark.parametrize('said, count', [('Bytes 450-999/1000', 550), ('bytes */1000', 500), ('', 500)])
def test_a_proxys_own_spelling_ends_no_download(said, count):
    """The library takes such an answer; the count broke the whole download off. One it cannot read counts from the first byte."""
    rest = Answer(100, begin=450)
    rest.headers['Content-Range'] = said
    assert counted(Answer(500), rest) == [500, count]


def test_a_file_that_is_cut_hundreds_of_times_goes_on(loading):
    """The library asks for the rest by calling itself: after 486 cuts of one file Python's limit ended it and it began at its
    first byte."""
    cuts, video = [], loading.videos[0]
    (loading.source / video).write_bytes(os.urandom(600 * 80_000))
    loading.head = loading.hub.store.put_tree(REPO, loading.source, private=True)

    def line(file, at):
        if file == video and at and len(cuts) < 600 and at >= 80_000:
            cuts.append(at)
            raise ConnectionError('test')
    loading.hub.line = line
    result = loading.load()
    assert result['ok'], result
    assert len(cuts) == 600 and loading.asked(video).count(0) == 1


def test_a_line_that_brings_nothing_more_is_still_found(loading):
    """Every connection stays open and nothing comes: the same limit as before, and nothing half is left."""
    dead = threading.Event()

    def dies(file, at):
        if at >= 5 * loopback_hub.PIECE:
            dead.wait(60)
    loading.hub.line = dies
    try:
        assert loading.load(STALL_S) == {'ok': False, 'code': 'stalled'}
    finally:
        dead.set()
    assert not P.live_dir(loading.target).exists()
    left = [p for p in loading.target.parent.rglob('*') if p.is_file() and p.suffix in ('.mp4', '.parquet', '.incomplete')]
    assert left == []


@pytest.mark.parametrize('ends', [ConnectionError, ConnectionResetError])
def test_a_connection_that_ends_costs_a_moment_and_not_what_had_come(loading, ends):
    """A school's proxy closes a connection now and then, a lost network can reset every one: the library
    asks for the rest from the last piece it has written. A piece of 10 MB was the whole file, so each try lost everything;
    and after a reset it did not ask at all, that was the end of the whole download."""
    ended, video = [], loading.videos[0]

    def line(file, at):
        if file == video and at == 12 * loopback_hub.PIECE and not ended:
            time.sleep(1)                           # a reset takes what the client has not read yet
            ended.append(at)
            raise ends('test')
    loading.hub.line = line
    result = loading.load()
    assert result['ok'], result
    first, again = loading.asked(video)
    assert first == 0 and ended[0] - 4 * loopback_hub.PIECE <= again <= ended[0], (again, ended)


def test_a_file_the_library_gives_up_costs_itself_and_not_the_dataset(loading):
    """It gives up when six tries in a row bring nothing, and that ended the whole download, whatever was there."""
    refused, video = [], loading.videos[0]

    def line(file, at):
        if file == video and len(refused) < 6:
            refused.append(at)
            raise ConnectionResetError('test')
    loading.hub.line = line
    result = loading.load()
    assert result['ok'], result
    assert {v: loading.asked(v) for v in loading.videos} == {v: [0] * (7 if v == video else 1) for v in loading.videos}
