#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A take recorded with „Privat“ is in no public repository unless the student put it there on purpose (2026-12-25).

Every way into one, by the real recorder on LeRobot, the real edits and the real client of the Hub (``who_sees_it.py``, a
process of its own), in the images' layout and, where there is one, in generations. One yes or no for each dataset could not
tell „private takes are only here“ from „made public on purpose“: a lesson held back from a public repository went out with
the next one. So the record names the takes (``dataset_sync.private_takes``), and the one upload asks it.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pytest

pytest.importorskip('lerobot')

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
CHILD = HERE / 'who_sees_it.py'
if not any((p / 'robotis_ai_setup' / 'tests' / 'test_hub_sync_upload.py').is_file() for p in HERE.parents):
    pytest.skip('the stand-in for the Hub is not here', allow_module_level=True)
BOUND_S = 1200
# Windows renames no folder that somebody has a file of open: there the images' layout is nobody's.
LAYOUTS = tuple(name for name, there in (('images', sys.platform != 'win32'), ('generations', (HERE / 'generation_mode.py').is_file())) if there)


@pytest.fixture(scope='module', params=LAYOUTS)
def ways(request, tmp_path_factory):
    folder, cache = tmp_path_factory.mktemp('who'), tempfile.mkdtemp()
    try:
        ran = subprocess.run([sys.executable, '-X', 'utf8', str(CHILD), str(folder), request.param], capture_output=True, text=True,
                             encoding='utf-8', timeout=BOUND_S, check=False, env=os.environ | {'HF_DATASETS_CACHE': cache})
    finally:
        shutil.rmtree(cache, ignore_errors=True)
    lines = [json.loads(line) for line in ran.stdout.splitlines() if line.startswith('{"way"')]
    assert ran.returncode == 0, ran.stderr[-4000:]
    stopped = {line['way']: (line['said'], line['error']) for line in lines if line.get('error')}
    assert not stopped, json.dumps(stopped, ensure_ascii=False, indent=1)
    return {line['way']: line for line in lines}


def test_no_private_take_goes_public_by_itself(ways):
    leaked = {way: (line['said'], line['online']) for way, line in ways.items() if line.get('leaked')}
    assert not leaked, f'{len(leaked)} of {len(ways)}: {json.dumps(leaked, ensure_ascii=False, indent=1)}'
    assert len(ways) >= 28


def test_who_is_held_back_is_told_what_and_which(ways):
    """In the page where he is: at the end of the lesson and in Daten."""
    for way, step in (('the same, then public', 1), ('the same, then public', 2),
                      ('public online, private offline, then public', 2), ('public online, private without upload, then public', 2),
                      ('public online, private without upload, Daten', 2),
                      ('public online, private here, a newer one online, both', 3),
                      ('the same without upload, Daten', 3), ('an empty public repository, private, then public', 2)):
        said = ways[way]['said'][step]
        episode = 1 if way.startswith('an empty') else 2
        for words in ('auf Hugging Face öffentlich', f'Episode {episode}', '„Aufteilen“', '„Auch die privaten Aufnahmen veröffentlichen“'):
            assert words in said, (way, said)
        assert 'Wähle unter' not in said, 'that advice made it public'
    assert ways['public online, private without upload, Daten']['said'][2].startswith('the dialog says public, [2] are private: held back')
    assert ways['public online, private here, a newer one online, both']['here'] == {'a': 'oP'}, 'nothing is merged first'
    only = ways['an empty public repository, private, Daten']['said'][2]
    assert '„Aufteilen“' not in only and 'auf huggingface.co auf privat' in only, 'it leaves one episode where it is'


def test_both_ways_out_lead_out(ways):
    own = ways['out: into a dataset of their own']
    assert 'held back' in own['said'][3]
    assert (own['here'], own['online']) == ({'a': 'oo', 'neu': 'P'}, {'a': 'public oo', 'neu': 'private P'}), own
    purpose = ways['out: published on purpose, and the next one asks again']
    assert purpose['said'][2].endswith('uploaded') and purpose['said'][3] == 'uploaded' and 'held back' in purpose['said'][5], purpose
    assert purpose['online'] == {'a': 'public oPo'}
    both = ways['out: both, published on purpose']
    assert (both['said'][3].startswith('uploaded'), sorted(both['online']['a'])) == (True, sorted('public ooP')), both


def test_what_is_only_public_stays_public(ways):
    """„Private“ cannot be trained in the cloud. A word too much costs the student his training."""
    assert ways['public, uploaded']['online'] == {'a': 'public o'}
    assert ways['deleted again']['online'] == {'a': 'public oo'}, ways['deleted again']
    assert ways['made public on the website, one more public']['online'] == {'a': 'public Po'}


def test_what_was_private_online_is_never_made_public_anew(ways):
    assert ways['private online, then public, deleted online, Daten']['online'] == {'a': 'private oP'}
    assert ways['private online, loaded elsewhere, copied, merged, deleted online, Daten']['online'] == {
        'a': 'private P', 'kopie': 'private P', 'm': 'private Po'}


def test_a_hard_end_leaves_no_private_take_without_its_note(ways):
    """The note came after the lesson once, and 12 of 63 moments were in between."""
    if sys.platform == 'win32':
        pytest.skip('a process that ends at a chosen step needs a fork')
    end = ways['a hard end at any moment']
    assert end['tried'] > 8 and not end['bare'], end
