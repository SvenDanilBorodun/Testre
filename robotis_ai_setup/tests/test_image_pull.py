# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``image_pull``: one image is loaded, judged by the bytes that come.

The engine is a real child process that speaks the protocol of ``docker system dial-stdio`` (what Docker 27.5.1 says was
recorded from a real one); the clock is made up, so that an hour takes no time.
"""

import json
import os
import re
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gui.app import image_pull as ip  # noqa: E402

DIGEST = 'sha256:' + 'a' * 64
IMAGE = 'ghcr.io/o/server:1.2.3'

ENGINE = textwrap.dedent('''
    import json, sys, time
    plan = json.load(open(sys.argv[1])); args = sys.argv[2:]
    if args[:2] == ['image', 'inspect']:
        if plan.get('here') is None: sys.exit(1)
        print('ghcr.io/o/server@' + plan['here'] + '|'); sys.exit(0)
    assert args == ['system', 'dial-stdio'], args
    if plan.get('dead'): sys.stderr.write(plan['dead']); sys.exit(1)
    ask = b''
    while not ask.endswith(b'\\r\\n\\r\\n'): ask += sys.stdin.buffer.read(1)
    open(sys.argv[1] + '.asked', 'ab').write(ask)
    out = sys.stdout.buffer
    def say(line):
        line = (json.dumps(line) + '\\r\\n').encode(); out.write(b'%x\\r\\n%s\\r\\n' % (len(line), line)); out.flush()
    out.write(('HTTP/1.1 ' + plan.get('status', '200 OK') + '\\r\\nTransfer-Encoding: chunked\\r\\n\\r\\n').encode()); out.flush()
    for step in plan['say']:
        if step == 'hang': time.sleep(60)
        elif step == 'gone': sys.exit(0)
        else: say(step)
    out.write(b'0\\r\\n\\r\\n'); out.flush()
''')


def down(now, total, layer='l1'):
    return {'status': 'Downloading', 'id': layer, 'progressDetail': {'current': now, 'total': total}}


DONE = [down(50, 100), {'status': 'Download complete', 'id': 'l1'},
        {'status': 'Extracting', 'id': 'l1', 'progressDetail': {'current': 100, 'total': 100}},
        {'status': 'Pull complete', 'id': 'l1'}, {'status': f'Digest: {DIGEST}'},
        {'status': f'Status: Downloaded newer image for {IMAGE}'}]


class _Engine(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.plan, self.engine = Path(d.name) / 'plan.json', Path(d.name) / 'engine.py'
        self.engine.write_text(ENGINE, encoding='utf-8')
        self.said, self.now, self.step = [], 0.0, 1.0

    def docker(self, *args):
        return [sys.executable, '-I', str(self.engine), str(self.plan), *args]

    def tick(self, _seconds):
        import time
        time.sleep(0.02)                     # the engine's process needs real time to speak
        self.now += self.step

    def pull(self, say, here=DIGEST, **how):
        plan = {'say': say, 'here': here, **how.pop('plan', {})}
        self.plan.write_text(json.dumps(plan), encoding='utf-8')
        how.setdefault('clock', lambda: self.now)
        how.setdefault('sleep', self.tick)
        return ip.pull(self.docker, IMAGE, self.said.append, **how)

    def asked(self):
        return Path(str(self.plan) + '.asked').read_bytes().count(b'POST ')


class OnePull(_Engine):
    def test_an_image_that_came(self):
        got = self.pull(DONE)
        self.assertEqual((bool(got), got.why, got.came), (True, '', 100))
        self.assertIn(b'fromImage=ghcr.io%2Fo%2Fserver%3A1.2.3 HTTP/1.1', Path(str(self.plan) + '.asked').read_bytes())

    def test_the_last_line_is_no_proof(self):
        """Only the image, here, with the digest the registry gave."""
        for here in (None, 'sha256:' + 'b' * 64):
            self.assertFalse(self.pull(DONE, here=here), here)
        self.assertFalse(self.pull(DONE[:-2]))                                     # it never named a digest

    def test_an_error_in_the_middle_of_a_good_answer(self):
        """Docker answers 200 first and tells the error as one of the lines; an older image of that name is no success."""
        for words, why in ((f'filesystem layer verification failed for digest {DIGEST}', ip.DAMAGED),
                           ('failed to register layer: write /x: no space left on device', ip.FULL),
                           ('unexpected EOF', ip.LINE)):
            got = self.pull([down(50, 100), {'errorDetail': {'message': words}, 'error': words}])
            self.assertEqual((bool(got), got.why, got.error, got.came), (False, why, words, 50))

    def test_what_a_registry_refuses(self):
        for status, words, why in (
                ('404 Not Found', 'manifest for x not found: manifest unknown', ip.NOT_THERE),
                ('500 Internal Server Error', 'toomanyrequests: You have reached your pull rate limit.', ip.RATE),
                ('404 Not Found', "pull access denied for x, repository does not exist or may require 'docker login': denied", ip.REFUSED),
                ('500 Internal Server Error', 'unauthorized: authentication required', ip.REFUSED),
                ('500 Internal Server Error', 'received unexpected HTTP status: 403 Forbidden', ip.REFUSED),
                ('500 Internal Server Error', 'received unexpected HTTP status: 500 Internal Server Error', ip.LINE)):
            got = self.pull([{'message': words}], plan={'status': status})
            self.assertEqual((bool(got), got.why), (False, why))

    def test_an_engine_that_ends_in_the_middle_or_never_answers(self):
        self.assertEqual(self.pull([down(50, 100), 'gone']).why, ip.LINE)
        got = self.pull([], plan={'dead': 'Cannot connect to the Docker daemon'})
        self.assertEqual((got.why, got.error), (ip.NO_DOCKER, 'Cannot connect to the Docker daemon'))
        self.assertEqual(ip.pull(lambda *a: ['/no/such/docker'], IMAGE, self.said.append).why, ip.NO_DOCKER)

    def test_silence_ends_it_and_only_after_twice_what_docker_needs(self):
        self.assertGreaterEqual(ip.SILENCE_S, 2 * 300)
        got = self.pull([down(50, 100), 'hang'])
        self.assertEqual((got.why, got.came), (ip.SILENT, 50))
        self.assertGreater(self.now, ip.SILENCE_S)
        self.assertLess(self.now, ip.SILENCE_S + 30)

    def test_a_pc_that_slept_was_not_silent(self):
        self.step = 3 * ip.SILENCE_S                                               # one look, and hours have gone by
        self.assertTrue(self.pull(DONE))
        stop = iter([''] * 50 + [ip.STOPPED] * 9)
        self.assertEqual(self.pull([down(50, 100), 'hang'], stop=lambda: next(stop)).why, ip.STOPPED)

    def silent_after(self, *minutes):
        """How long the watch takes the line for dead after a list of events a minute."""
        told, watch, silent = ip._Told(), ip._Watch(), 0
        for events in minutes:
            for event in events:
                told.note(event)
            silent = watch.look(told, 60)
        return silent

    def test_what_is_worth_something(self):
        """Unpacking 1.6 GB takes minutes in which nothing is loaded; a line that is only being tried again is silent, and
        so is one that brings a crumb now and then."""
        big, mb = 10**9, 10**6
        self.assertEqual(self.silent_after(*[[down(n * mb, big)] for n in range(1, 30)]), 0)
        self.assertEqual(self.silent_after([{'status': 'Download complete', 'id': 'l1'}], *[
            [{'status': 'Extracting', 'id': 'l1', 'progressDetail': {'current': n * mb, 'total': big}}] for n in range(1, 30)]), 0)
        self.assertEqual(self.silent_after([down(mb, big)], *[[down(mb + n, big)] for n in range(1, 10)]), 9 * 60)
        self.assertEqual(self.silent_after([down(mb, big)], *[
            [{'status': f'{what} 5 seconds', 'id': 'l1'}] for what in ('Retrying in', 'Waiting', 'Pulling fs layer')]), 3 * 60)
        self.assertEqual(self.silent_after(*[[{'status': 'Pull complete', 'id': f'l{n}'}] for n in range(9)]), 0)      # small ones

    def test_a_pupils_share_of_a_slow_line_is_far_above_the_least(self):
        self.assertLess(ip.LEAST_BYTES_PER_S * 4, 1e6 / 8 / 15)

    def test_a_layer_that_begins_again_is_nothing_new(self):
        again = [[down(n * 10**6, 10**8)] for n in (30, 10, 20, 29)]
        self.assertEqual(self.silent_after(*again), 3 * 60)

    def test_a_connection_that_was_lost_is_no_whole_layer(self):
        """What Docker 27.5.1 said when one of 43 MB was cut after 11.5 (2026-12-25): its last word before „Retrying“ is the
        whole layer, and the reader was told „Alles geladen, wird entpackt“."""
        told, seen = ip._Told(), []
        for event in (down(458752, 43004915), down(11436032, 43004915), down(43004915, 43004915),
                      {'status': 'Retrying in 5 seconds', 'id': 'l1', 'progressDetail': {}},
                      down(327680, 31568883), down(31568883, 31568883), {'status': 'Verifying Checksum', 'id': 'l1'}):
            told.note(event)
            seen.append(told.sums()[0])
        self.assertEqual(seen, [458752, 11436032, 11436032, 11436032, 11763712, 11763712, 43004915])

    def test_the_callers_own_ends(self):
        self.assertEqual(self.pull([down(1, 100), 'hang'], limit_s=30).why, ip.LIMIT)
        self.assertEqual(self.pull([down(1, 100), 'hang'], stop=lambda: ip.FULL).why, ip.FULL)

    def test_the_room_is_asked_for_as_soon_as_the_size_is_known(self):
        """Not after 1.25 GB, and not again every second."""
        asked = []
        got = self.pull([down(1, 100), down(2, 100), down(1, 50, layer='l2'), 'hang'],
                        room=lambda size, came: asked.append(size) or (ip.FULL if size > 100 else ''))
        self.assertEqual((got.why, asked[-1]), (ip.FULL, 150))
        asked.clear()
        self.pull([down(1, 100), 'hang'], room=lambda size, came: asked.append(size) or '', limit_s=20)
        self.assertEqual(asked, [100])

    def test_a_connection_that_goes_on_counts_from_where_it_was(self):
        told = ip._Told()
        for event in (down(40, 100), {'status': 'Downloading', 'id': 'l1', 'progressDetail': {}}, down(10, 60)):
            told.note(event)
        self.assertEqual(told.sums()[:2], (50, 100))


class Tries(_Engine):
    def load(self, say, tries=3, **how):
        plan = {'say': say, 'here': DIGEST, **how.pop('plan', {})}
        self.plan.write_text(json.dumps(plan), encoding='utf-8')
        return ip.load(self.docker, IMAGE, self.said.append, tries=tries, clock=lambda: self.now, sleep=self.tick, **how)

    def test_a_line_that_broke_is_tried_again(self):
        self.assertFalse(self.load([down(50, 100), 'gone']))
        self.assertEqual(self.asked(), 3)

    def test_what_would_end_the_same_way_is_not(self):
        for words in ('manifest unknown', 'toomanyrequests: x', 'no space left on device'):
            Path(str(self.plan) + '.asked').unlink(missing_ok=True)
            self.load([{'error': words}])
            self.assertEqual(self.asked(), 1, words)

    def test_a_line_that_stayed_silent_from_the_first_byte_is_not_tried_again(self):
        for came, tries in ((0, 1), (5, 3)):
            with mock.patch.object(ip, 'pull', return_value=ip.Pulled(why=ip.SILENT, came=came)) as one:
                self.assertFalse(ip.load(self.docker, IMAGE, self.said.append, sleep=lambda _s: None))
            self.assertEqual(one.call_count, tries, came)

    def test_the_caller_is_asked_with_what_became_of_the_last(self):
        heard = []
        self.load([down(50, 100), 'gone'], again=lambda got: heard.append(got.came) or False)
        self.assertEqual((heard, self.asked()), ([50], 1))


class Words(unittest.TestCase):
    def test_every_end_has_its_german_sentence(self):
        for why in (ip.NOT_THERE, ip.REFUSED, ip.RATE, ip.FULL, ip.DAMAGED, ip.LINE, ip.SILENT, ip.LIMIT, ip.STOPPED, ip.NO_DOCKER):
            self.assertRegex(ip.failure_de(ip.Pulled(why=why)), r'^[A-ZÄÖÜ].*\.$')
        # What to do about it is the program's to say: on the Pi nobody can make room without the image that is missing.
        self.assertNotIn('Bitte', ip.failure_de(ip.Pulled(why=ip.FULL)))

    def test_progress(self):
        self.assertEqual(ip.progress_de(640_000_000, 1_594_000_000, 0, True, 640),
                         'Geladen: 640 MB von 1.594 MB (40 %), bei diesem Tempo noch etwa 16 Minuten')
        self.assertNotIn('Tempo', ip.progress_de(1, 100, 0, True, 2))               # too early to say
        self.assertEqual(ip.progress_de(100, 100, 100, True, 9), 'Alles geladen (0 MB), wird entpackt: 99 %')


class Twins(unittest.TestCase):
    def test_both_programs_have_the_same_file(self):
        gui, pi = (ROOT / p / 'image_pull.py' for p in ('gui/app', 'pi_agent'))
        self.assertEqual(gui.read_bytes(), pi.read_bytes())

    def test_nobody_loads_an_image_another_way(self):
        """``docker pull`` tells a program nothing, and a program that waits for it ends what was coming."""
        for d in ('gui', 'pi_agent'):
            for f in sorted((ROOT / d).rglob('*.py')):
                if 'tests' in f.parts or os.sep + 'dist' + os.sep in str(f):
                    continue
                self.assertIsNone(re.search(r'''(?:_docker(?:_cmd)?|_compose)\(\s*["']pull["']''',
                                            f.read_text(encoding='utf-8')), f)


if __name__ == '__main__':
    unittest.main()
