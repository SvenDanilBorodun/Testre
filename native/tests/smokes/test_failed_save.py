# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A save that fails in the recorder itself: the DataManager on LeRobot, driven by the recorder smoke's ``Session``.

One call of LeRobot's save, or of the close after it, is refused in the second take, in the dataset's folder as the image
stores it and as Windows does. Then the session ends as the node ends it, the files are the ones the first take left,
nothing is uploaded and the crash marker is gone; the next Start records on. Every step, half done too, on both LeRobots:
the server suite's ``test_failed_save_lerobot.py``; every way a session goes on after it:
``robotis_ai_setup/tests/test_data_manager_failed_save.py``. ``stack``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "native" / "engine"))
from edubotics_proc import spawn  # noqa: E402

sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

BOUND_S = 300      # measured 10 s for the longer child on a workstation (Apple M5 Pro)

CHILD = r"""
import gc, importlib.util, json, sys
script = sys.argv[1]
spec = importlib.util.spec_from_file_location('record_fsm_smoke', script)
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)
smoke.PERIOD_S = 0.004                      # a take is as long as its frames; nothing here needs their real time
from pyarrow.parquet import core
from lerobot.datasets import dataset_metadata, dataset_writer
from physical_ai_server.data_processing import dataset_paths, dataset_sync, v3_surgery

# The two „begun“: pyarrow has made the file and cannot write its first bytes, as on a full disk. Only the error knows that
# file then, it is still open, and Windows removes no open file.
STEPS = {'data': (dataset_writer.DatasetWriter, '_save_episode_data', 1),
         'the data file begun': (core._parquet, 'ParquetWriter', 1),
         'video': (dataset_writer.DatasetWriter, '_save_episode_video', 1),
         'info': (dataset_metadata, 'write_info', 1),
         'close': (dataset_writer.DatasetWriter, 'close_writer', 1),
         'the row begun': (core._parquet, 'ParquetWriter', 2)}

def session(name, n):
    return smoke.Session(smoke.ROOT, name, warmup=0, episode=1, reset=0, n=n)

for step, (owner, name, nth) in STEPS.items():
    recording = session(step, 5)
    dm, uploads = recording.dm, []
    dm._task_info.push_to_hub, dm._upload_dataset = True, lambda *a: dm._upload_enqueued or uploads.append(a)
    recording.run_while(lambda: dm._record_episode_count < 1 or dm.get_status() != 'run' or dm._buffer_size() < 20)
    root = dataset_paths.live_dir(dm._save_path)

    def content():
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*')
                if p.is_file() and not p.name.endswith('_streaming.mp4')}
    before, real, calls = content(), getattr(owner, name), []
    gc.collect()                            # the script's Session keeps every dataset in a ring: freed later, one of them
                                            # closes its writer and takes the failure that is meant for this one

    def refused(*args, **kwargs):
        calls.append(1)
        if len(calls) < nth:
            return real(*args, **kwargs)
        setattr(owner, name, real)
        raise PermissionError(13, 'held by another program')
    setattr(owner, name, refused)
    try:
        recording.run_while(lambda: True)
        raised, safe = None, dm._dataset_finalized
    except PermissionError as e:            # as the node's _end_record_with_error does
        raised, safe = type(e).__name__, dm.end_after_error()
    marker = dataset_sync.session_marker_path(dm._save_path)
    said = {'step': step, 'raised': raised, 'safe': safe, 'count': dm.saved_episode_count(), 'uploads': len(uploads),
            'marker': marker.exists(), 'as_before': content() == before, 'left': [p.name for p in root.glob('tmp*')],
            'reason': dm._upload_blocked_reason_de}
    on = session(step, 1)
    on.run_while(lambda: True)
    v3_surgery.integrity(root)
    said.update(goes_on=on.completed, episodes=on.on_disk()['episodes'])
    print('SAID ' + json.dumps(said))
"""


@pytest.mark.stack
@pytest.mark.parametrize("layout", ["", "--generations"], ids=["today", "generations"])
def test_the_recorder_takes_a_failed_save_back_and_records_on(tmp_path, layout):
    script = reference_paths.abspath(reference_paths.RECORD_FSM_SMOKE)
    result = subprocess.run(
        spawn.python_argv("-c", CHILD, script, *filter(None, [layout])), stdin=subprocess.DEVNULL, capture_output=True,
        text=True, encoding="utf-8", errors="replace", timeout=BOUND_S,
        env=dict(os.environ, HF_HUB_OFFLINE="1", HF_HOME=str(tmp_path / "hf"), EDUBOTICS_SMOKE_RUNTIME="native",
                 EDUBOTICS_SMOKE_ROOT=str(tmp_path / "datasets")))
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-4000:]
    said = [json.loads(line.removeprefix("SAID ")) for line in result.stdout.splitlines() if line.startswith("SAID ")]
    lost = ("Episode 2 wurde nicht gespeichert. Prüfe, ob noch genug Speicher frei ist, und nimm sie neu auf. Alle Episoden "
            "davor sind gesichert; du kannst sie im Tab Daten hochladen.")
    assert said == [{"step": step, "raised": None if step in ("close", "the row begun") else "PermissionError", "safe": True, "count": 1,
                     "uploads": 0, "marker": False, "as_before": True, "left": [], "reason": lost, "goes_on": True,
                     "episodes": 2} for step in ("data", "the data file begun", "video", "info", "close", "the row begun")]
